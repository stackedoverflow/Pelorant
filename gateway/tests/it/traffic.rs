//! Request limits, release changes under load, and each search falling back.

use std::collections::HashMap;
use std::sync::atomic::{AtomicBool, Ordering};
use std::time::Duration;

use futures_util::StreamExt;
use serde_json::json;

use pelorant_gateway::canonical::sha256_hex;
use pelorant_gateway::files::object_key;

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

/// Passage files are remembered so they aren't sent again for every answer. A record must still
/// never point at a file that isn't there, also after the same text returns as a new document.
#[tokio::test(flavor = "multi_thread", worker_threads = 2)]
async fn every_file_a_record_points_to_is_stored_stubbed() {
    let g = Gateway::start().await;
    let text = "Parental leave is 18 weeks.";
    let mut a = g.organisation(&[doc("Leave", text)]).await;
    let org = a.org_id.to_string();
    let wrapped: Vec<u8> =
        sqlx::query_scalar("SELECT data_key_wrapped FROM orgs WHERE org_id = $1")
            .bind(a.org_id)
            .fetch_one(&g.owner)
            .await
            .unwrap();
    let key = g.files.data_key(&org, &wrapped).unwrap();
    let passage_file = object_key(&org, "artifact", &sha256_hex(text.as_bytes()));
    let stored = || async { g.files.get(&key, &passage_file).await.is_ok() };
    let ask = |question: &'static str| async {
        let reply = g.ask(&a, a.member, question).await;
        let trace = g.trace(reply.trace_id()).await;
        g.settled().await;
        trace
    };
    for question in [QUESTION, "How long is leave?"] {
        let trace = ask(question).await;
        for (kind, reference) in [
            ("artifact", &trace["question_ref"]),
            ("artifact", &trace["passages"][0]["text_ref"]),
            ("artifact", &trace["answer"]["text_ref"]),
            ("prompt", &trace["prompt"]["text_ref"]),
        ] {
            let name = object_key(&org, kind, reference.as_str().unwrap());
            assert!(g.files.get(&key, &name).await.is_ok(), "{kind} {reference}");
        }
    }
    // A purge removes the document and its file, and the same text arrives again.
    g.sql(format!(
        "UPDATE documents SET deleted_at = now() WHERE org_id = '{org}'"
    ))
    .await;
    g.files.delete(&passage_file).await.unwrap();
    assert!(!stored().await);
    world::add_document(&g.services(), &mut a, &doc("Again", text)).await;
    let reply = g.ask(&a, a.member, QUESTION).await;
    g.trace(reply.trace_id()).await;
    g.settled().await;
    assert!(stored().await, "the new document's file was not sent");
}

/// The column lists are sorted by, against what the record itself holds.
#[tokio::test(flavor = "multi_thread", worker_threads = 2)]
async fn the_stored_best_score_is_the_one_the_refusal_check_compared_stubbed() {
    let g = Gateway::with(Options {
        cache_bytes: 1 << 24,
        ..Options::default()
    })
    .await;
    let a = g
        .organisation(&[
            doc("Alpha", "Parental leave alpha: 18 weeks."),
            doc("Bravo", "Parental leave bravo: book early."),
        ])
        .await;
    let scored = |best| Script {
        rerank_scores: vec![("bravo", best)],
        rerank_default: 100_000,
        ..Script::default()
    };
    let degraded = Script {
        rerank_error: Some("provider_error"),
        ..Script::default()
    };
    // Script, question, the score expected, outcome.
    let cases = [
        (scored(812_345), "first", Some(812_345), "answered"),
        (scored(1), "first", Some(812_345), "answered"),
        (scored(499_999), "second", Some(499_999), "refused"),
        (degraded, "third", None, "answered"),
    ];
    for (n, (script, question, expected, outcome)) in cases.into_iter().enumerate() {
        g.stub.set(script);
        let reply = g.ask(&a, a.member, &format!("{QUESTION} {question}")).await;
        assert_eq!(reply.outcome(), outcome, "{}", reply.body);
        assert_eq!(reply.one("done")["cached"], n == 1);
        let trace = g.trace(reply.trace_id()).await;
        let recorded = trace["passages"]
            .as_array()
            .unwrap()
            .iter()
            .filter(|p| !p["prompt_position"].is_null())
            .filter_map(|p| p["rerank_score"].as_i64())
            .max();
        let column: Option<i32> =
            sqlx::query_scalar("SELECT best_score FROM traces WHERE trace_id = $1::uuid")
                .bind(reply.trace_id())
                .fetch_one(&g.owner)
                .await
                .unwrap();
        assert_eq!(column.map(i64::from), expected, "case {n}");
        assert_eq!(recorded, expected, "case {n}");
    }
}

/// Each stage's own waiting, which tells its time apart from the gateway's.
#[tokio::test(flavor = "multi_thread", worker_threads = 2)]
async fn stage_waiting_fits_inside_each_stage_and_agrees_with_the_total_stubbed() {
    let g = Gateway::with(Options {
        cache_bytes: 1 << 24,
        ..Options::default()
    })
    .await;
    let a = g
        .organisation(&[doc("Leave", "Parental leave is 18 weeks.")])
        .await;
    g.stub.set(Script {
        embed_delay_ms: 200,
        rerank_delay_ms: 100,
        ..Script::default()
    });
    let reply = g.ask(&a, a.member, QUESTION).await;
    let trace = g.trace(reply.trace_id()).await;
    let number = |v: &serde_json::Value| v.as_u64().unwrap();
    let waiting = |name| number(&stage(&trace, name)["waiting_us"]);
    let length = |name| number(&stage(&trace, name)["duration_us"]);
    for s in trace["stages"].as_array().unwrap() {
        assert!(number(&s["waiting_us"]) <= number(&s["duration_us"]), "{s}");
    }
    // No call is out while the gateway packs and decides.
    for name in ["auth", "fusion", "pack", "refusal"] {
        assert_eq!(waiting(name), 0, "{name}");
    }
    assert!(waiting("embed") >= 200_000 && waiting("rerank") >= 100_000);
    // Keyword search ran while the question was being embedded: that embedding was
    // outstanding for all of it.
    assert!(waiting("keyword") + 1_000 >= length("keyword"));
    // These follow one another, so their waiting adds up to the total, less what was spent
    // outside any stage (the last access check).
    let apart = [
        "scope",
        "release",
        "embed",
        "dense",
        "access_filter",
        "rerank",
        "generate",
    ];
    let staged: u64 = apart.iter().map(|n| waiting(n)).sum();
    let outside = number(&trace["total_us"]) - apart.iter().map(|n| length(n)).sum::<u64>();
    let total = number(&trace["upstream_wait_us"]);
    assert!(staged <= total + 100, "{staged} of {total}");
    assert!(total <= staged + outside, "{total}: {staged} and {outside}");
    // A reused stage did no work, so there is nothing to report about it.
    let again = g.ask(&a, a.member, QUESTION).await;
    let trace = g.trace(again.trace_id()).await;
    assert!(stage(&trace, "embed").get("waiting_us").is_none());
    assert!(stage(&trace, "scope")["waiting_us"].as_u64() > Some(0));
    let shown = &again.one("sources")["passages"][0];
    assert_eq!(shown["chunk_id"], a.chunk("Leave"));
    assert_eq!(
        reply.one("sources")["passages"][0]["chunk_id"],
        a.chunk("Leave")
    );
}
