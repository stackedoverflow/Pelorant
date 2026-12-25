//! Request limits, release changes under load, and each search falling back.

use std::collections::HashMap;
use std::sync::atomic::{AtomicBool, Ordering};
use std::time::Duration;

use futures_util::StreamExt;
use serde_json::json;

use crate::harness::{Gateway, Options, stage};
use crate::stub::{Script, answer};
use crate::world::{self, doc};

const QUESTION: &str = "How many weeks of parental leave do staff get?";

#[tokio::test(flavor = "multi_thread", worker_threads = 2)]
async fn too_many_requests_from_a_person_or_an_organisation_are_told_to_wait_stubbed() {
    let g = Gateway::with(Options {
        user_requests_per_minute: 2,
        org_requests_per_minute: 3,
        ..Options::default()
    })
    .await;
    let leave = [doc("Leave", "Parental leave is 18 weeks.")];
    let a = g.organisation(&leave).await;
    let b = g.organisation(&leave).await;
    let send = |org: &world::Org, user| {
        let token = g.token(org, user);
        let body = json!({ "domain_id": org.domain_id, "question": QUESTION });
        let g = &g;
        async move { g.send(&token, &body).await }
    };
    for _ in 0..2 {
        assert_eq!(send(&a, a.member).await.status(), 200);
    }
    let refused = send(&a, a.member).await;
    assert_eq!(refused.status(), 429);
    let wait: u64 = refused.headers()["retry-after"]
        .to_str()
        .unwrap()
        .parse()
        .unwrap();
    assert!((1..=30).contains(&wait), "{wait}");
    let body: serde_json::Value = refused.json().await.unwrap();
    assert_eq!(body["error"]["code"], "rate_limited");
    // The organisation has one left, then nobody in it does. Another organisation does.
    assert_eq!(send(&a, a.admin).await.status(), 200);
    assert_eq!(send(&a, a.admin).await.status(), 429);
    assert_eq!(send(&b, b.member).await.status(), 200);
}

/// What each release's record must show, all from the same release.
struct Settings {
    k: u64,
    budget: u64,
    keep: u64,
    threshold: i64,
    output: u64,
}

#[tokio::test(flavor = "multi_thread", worker_threads = 4)]
async fn releases_swapped_under_load_drop_nothing_and_mix_nothing_stubbed() {
    let g = Gateway::with(Options {
        cache_bytes: 1 << 24,
        database_connections: 8,
        ..Options::default()
    })
    .await;
    let a = g
        .organisation(&[doc("Leave", "Parental leave is 18 weeks.")])
        .await;
    let mut other = world::manifest(400_000, 900, 7, "answer");
    other["fusion"]["k"] = 61.into();
    other["generation"]["max_output_tokens"] = 201.into();
    let second = world::add_release(&g.services(), &a, 2, &other).await;
    let releases = HashMap::from([
        (
            a.release_id.clone(),
            Settings {
                k: 60,
                budget: 1_000,
                keep: 8,
                threshold: 500_000,
                output: 200,
            },
        ),
        (
            second.clone(),
            Settings {
                k: 61,
                budget: 900,
                keep: 7,
                threshold: 400_000,
                output: 201,
            },
        ),
    ]);
    g.stub.set(Script {
        rerank_delay_ms: 5,
        steps: answer(&["18 weeks [1]."]),
        ..Script::default()
    });
    let done = AtomicBool::new(false);
    let swapping = async {
        let mut swaps = 0u32;
        while !done.load(Ordering::SeqCst) {
            let next = if swaps.is_multiple_of(2) {
                &second
            } else {
                &a.release_id
            };
            g.sql(format!(
                "UPDATE domain_traffic SET live_release = '{next}' WHERE org_id = '{}'",
                a.org_id
            ))
            .await;
            swaps += 1;
            tokio::time::sleep(Duration::from_millis(15)).await;
        }
        swaps
    };
    let asking = async {
        // Half are new questions and half repeat, so stored answers are swapped under too.
        let replies: Vec<_> = futures_util::stream::iter(0..300)
            .map(|n| {
                let question = format!("{QUESTION} {}", if n % 2 == 0 { n } else { 0 });
                let (g, a) = (&g, &a);
                async move { g.ask(a, a.member, &question).await }
            })
            .buffer_unordered(16)
            .collect()
            .await;
        done.store(true, Ordering::SeqCst);
        replies
    };
    let (swaps, replies) = tokio::join!(swapping, asking);
    assert_eq!(replies.len(), 300);
    let mut used = HashMap::<String, usize>::new();
    let mut hits = 0;
    for reply in &replies {
        assert_eq!(reply.outcome(), "answered", "{}", reply.body);
        hits += usize::from(reply.one("done")["cached"] == true);
        let trace = g.trace(reply.trace_id()).await;
        let id = reply.one("accepted")["release"]["id"].as_str().unwrap();
        *used.entry(id.to_owned()).or_default() += 1;
        let want = &releases[id];
        assert_eq!(trace["used"]["release_id"], id);
        assert_eq!(trace["used"]["threshold"], want.threshold);
        assert_eq!(trace["used"]["token_budget"], want.budget);
        let line = trace["decisions"]
            .as_array()
            .unwrap()
            .iter()
            .find(|d| d["code"] == "answer_or_refuse")
            .unwrap();
        assert_eq!(line["line"], want.threshold);
        if trace.get("cached_from").is_none() {
            assert_eq!(stage(&trace, "fusion")["settings"]["k"], want.k);
            assert_eq!(stage(&trace, "pack")["settings"]["keep"], want.keep);
            assert_eq!(
                stage(&trace, "generate")["settings"]["max_output_tokens"],
                want.output
            );
        } else {
            // A stored answer is one made under the same release.
            let source = g.trace(trace["cached_from"].as_str().unwrap()).await;
            assert_eq!(source["used"]["release_id"], id);
        }
    }
    assert!(swaps > 4, "{swaps} swaps");
    assert_eq!(used.len(), 2, "both releases answered: {used:?}");
    assert!(hits > 0, "stored answers were used too");
}

#[tokio::test(flavor = "multi_thread", worker_threads = 2)]
async fn either_search_failing_leaves_the_other_and_says_so_stubbed() {
    let g = Gateway::start().await;
    let leave = [doc("Leave", "Parental leave is 18 weeks.")];
    // An index that lost its keyword vectors: every point is there for meaning search only.
    let a = g.organisation(&leave).await;
    let bare = format!("{}_meaning_only", g.collection);
    world::meaning_only(&g.services(), &a, &bare, &leave[0]).await;
    let reply = g.ask(&a, a.member, QUESTION).await;
    g.qdrant.delete_collection(bare).await.unwrap();
    assert_eq!(reply.outcome(), "answered", "{}", reply.body);
    assert_eq!(reply.one("done")["degraded"], true);
    let trace = g.trace(reply.trace_id()).await;
    assert_eq!(trace["degraded"], json!(["keyword"]));
    assert_eq!(stage(&trace, "keyword")["status"], "failed");

    // A vector of the wrong size for the index.
    let b = g.organisation(&leave).await;
    g.stub.set(Script {
        embed_short: true,
        ..Script::default()
    });
    let reply = g.ask(&b, b.member, QUESTION).await;
    assert_eq!(reply.outcome(), "answered", "{}", reply.body);
    let trace = g.trace(reply.trace_id()).await;
    assert_eq!(trace["degraded"], json!(["dense"]));
    assert_eq!(stage(&trace, "dense")["status"], "failed");
}
