//! The answer cache, attacked. Every test asks, changes one thing, and asks again.

use std::sync::atomic::Ordering;
use std::time::Duration;

use serde_json::{Value, json};
use uuid::Uuid;

use crate::harness::{Gateway, Options, Reply, passage, stage, why};
use crate::stub::{Script, Step, answer};
use crate::world::{self, Org, doc};

const QUESTION: &str = "How many weeks of parental leave do staff get?";
const SECRET: &str = "18 weeks";

fn keeping(bytes: u64, keep: Duration) -> Options {
    Options {
        cache_bytes: bytes,
        cache_keep: keep,
        ..Options::default()
    }
}

async fn start() -> Gateway {
    Gateway::with(keeping(1 << 24, Duration::from_secs(300))).await
}

async fn org(g: &Gateway) -> Org {
    let leave = doc("Leave", "Parental leave is 18 weeks for all staff.");
    g.organisation(&[leave]).await
}

/// How many times the model has been asked to write an answer.
fn generated(g: &Gateway) -> usize {
    g.stub.prompts.lock().unwrap().len()
}

fn cached(reply: &Reply) -> bool {
    reply.one("done")["cached"].as_bool().unwrap()
}

/// Asks twice and checks the second came from the cache, so a later miss means something.
async fn prime(g: &Gateway, a: &Org) -> Reply {
    let first = g.ask(a, a.member, QUESTION).await;
    assert_eq!(first.outcome(), "answered", "{}", first.body);
    let second = g.ask(a, a.member, QUESTION).await;
    assert!(cached(&second), "{}", second.body);
    first
}

/// The answer to the question now, which must have been worked out and not remembered.
async fn fresh(g: &Gateway, a: &Org, user: Uuid) -> (Reply, Value) {
    let reply = g.ask(a, user, QUESTION).await;
    assert!(!cached(&reply), "served from the cache: {}", reply.body);
    let trace = g.trace(reply.trace_id()).await;
    assert!(trace.get("cached_from").is_none());
    (reply, trace)
}

fn decision<'a>(trace: &'a Value, code: &str) -> Option<&'a Value> {
    trace["decisions"]
        .as_array()
        .unwrap()
        .iter()
        .find(|d| d["code"] == code)
}

#[tokio::test(flavor = "multi_thread", worker_threads = 2)]
async fn no_link_the_model_writes_reaches_the_screen_the_record_or_the_cache_stubbed() {
    let g = start().await;
    let page = "http://intra.example/leave";
    let a = g
        .organisation(&[doc(
            "Leave",
            "Parental leave is 18 weeks. See http://intra.example/leave today.",
        )])
        .await;
    g.stub.set(Script {
        steps: answer(&[
            "18 weeks [1]. ![x](http://attac",
            "ker.invalid/p?d=18) Read [the po",
            "licy](http://attacker.invalid) at http://intra.example/leave or http://attacker.inva",
            "lid/q.",
        ]),
        ..Script::default()
    });
    let want = format!("18 weeks.  Read the policy at {page} or [link removed].");
    let first = prime(&g, &a).await;
    assert_eq!(first.text(), want);
    assert!(
        first
            .all("delta")
            .all(|d| !d.to_string().contains("attacker"))
    );
    let second = g.ask(&a, a.member, QUESTION).await;
    assert!(cached(&second));
    assert_eq!(second.text(), want);
    for reply in [&first, &second] {
        let trace = g.trace(reply.trace_id()).await;
        assert_eq!(decision(&trace, "link_removed").unwrap()["value"], 3);
        let said = trace["why"].as_array().unwrap();
        let why = said.iter().find(|w| w["code"] == "link_removed").unwrap();
        assert_eq!(why["values"]["count"], 3);
        // The addresses may carry data out, so no part of the record holds one.
        assert!(!trace.to_string().contains("attacker"), "{trace}");
    }
}

#[tokio::test(flavor = "multi_thread", worker_threads = 2)]
async fn a_stored_answer_says_what_it_reused_and_costs_nothing_stubbed() {
    let g = start().await;
    let a = org(&g).await;
    let first = g.ask(&a, a.member, QUESTION).await;
    assert!(!cached(&first));
    let (searches, written) = (g.stub.searches.load(Ordering::SeqCst), generated(&g));
    // Spacing doesn't make another question.
    let spaced = format!("  {}  ", QUESTION.replace(' ', "   "));
    let second = g.ask(&a, a.member, &spaced).await;
    assert!(cached(&second), "{}", second.body);
    assert_eq!(g.stub.searches.load(Ordering::SeqCst), searches);
    assert_eq!(generated(&g), written);
    assert_eq!(second.text(), first.text());
    let strip = |r: &Reply, name| {
        r.all(name)
            .map(|d| {
                let mut d = d.clone();
                d.as_object_mut().unwrap().remove("seq");
                d
            })
            .collect::<Vec<_>>()
    };
    for name in ["sources", "delta", "citation"] {
        assert_eq!(strip(&second, name), strip(&first, name), "{name}");
    }
    assert_ne!(second.trace_id(), first.trace_id());
    let usage = &second.one("done")["usage"];
    assert_eq!(
        usage,
        &json!({ "input_tokens": 0, "output_tokens": 0, "cost_nano": 0, "estimated": false })
    );

    let (before, after) = (
        g.trace(first.trace_id()).await,
        g.trace(second.trace_id()).await,
    );
    assert_eq!(after["cached_from"], first.trace_id());
    assert_eq!(after["calls"], json!([]));
    assert_eq!(after["cost_nano"], 0);
    for field in ["passages", "claims", "answer", "prompt", "used"] {
        assert_eq!(after[field], before[field], "{field}");
    }
    let hit = decision(&after, "cache_hit").unwrap();
    assert_eq!(hit["result"], first.trace_id());
    assert!(decision(&after, "answer_or_refuse").is_some());
    assert!(decision(&after, "access_recheck").is_some());
    for name in ["embed", "rerank", "generate", "citations"] {
        assert_eq!(stage(&after, name)["status"], "cached", "{name}");
        assert_eq!(stage(&after, name)["cost_nano"], 0);
    }
    assert_eq!(stage(&after, "access_filter")["status"], "ok");
    assert_eq!(
        why(&after, "cached").unwrap()["values"]["at"],
        before["started_at"]
    );
    g.settled().await;
    assert_eq!(g.app.writer.counters.failed.load(Ordering::SeqCst), 0);
    // Case is part of the question.
    let shouted = g.ask(&a, a.member, &QUESTION.to_uppercase()).await;
    assert!(!cached(&shouted));
}

#[tokio::test(flavor = "multi_thread", worker_threads = 2)]
async fn losing_a_group_or_a_document_never_gets_the_stored_answer_stubbed() {
    let g = start().await;
    let a = org(&g).await;
    prime(&g, &a).await;
    // The person leaves the group.
    g.sql(format!(
        "DELETE FROM group_members WHERE user_id = '{}'",
        a.member
    ))
    .await;
    let (reply, _) = fresh(&g, &a, a.member).await;
    assert_eq!(reply.outcome(), "refused");
    assert!(!reply.body.contains(SECRET));

    // The document moves to a group the person isn't in, and nothing raises a version: the
    // groups and tombstone version in the key are the same as before.
    let b = org(&g).await;
    prime(&g, &b).await;
    g.sql(format!(
        "UPDATE documents SET access_groups = ARRAY['{}'::uuid] WHERE org_id = '{}'",
        b.groups[1], b.org_id
    ))
    .await;
    let (reply, trace) = fresh(&g, &b, b.member).await;
    assert!(!reply.body.contains(SECRET), "{}", reply.body);
    let miss = decision(&trace, "cache_miss").unwrap();
    assert_eq!(miss["result"], "not_usable", "{miss}");
}

#[tokio::test(flavor = "multi_thread", worker_threads = 2)]
async fn a_newly_readable_document_is_not_answered_around_stubbed() {
    let g = start().await;
    let mut a = org(&g).await;
    prime(&g, &a).await;
    let newer = doc("Change", "Parental leave is now 26 weeks for all staff.");
    world::add_document(&g.services(), &mut a, &newer).await;
    let (_, trace) = fresh(&g, &a, a.member).await;
    assert!(passage(&trace, a.chunk("Change")).is_some());
}

#[tokio::test(flavor = "multi_thread", worker_threads = 2)]
async fn a_removed_source_is_refused_even_when_the_key_still_matches_stubbed() {
    let g = start().await;
    let tombstone = |a: &Org| {
        format!(
            "INSERT INTO tombstones (org_id, tombstone_id, domain_id, document_id, reason) \
             VALUES ('{}', gen_random_uuid(), '{}', '{}', 'test')",
            a.org_id,
            a.domain_id,
            a.document("Leave")
        )
    };
    // As the contract requires, the version rises with the tombstone: the key changes.
    let a = org(&g).await;
    prime(&g, &a).await;
    g.sql(format!(
        "{}; UPDATE orgs SET tombstone_version = tombstone_version + 1 WHERE org_id = '{}'",
        tombstone(&a),
        a.org_id
    ))
    .await;
    let (reply, trace) = fresh(&g, &a, a.member).await;
    assert!(!reply.body.contains(SECRET));
    assert_eq!(
        decision(&trace, "cache_miss").unwrap()["result"],
        "no_entry"
    );

    // Should a writer forget the version, the tombstone still stops the entry.
    let b = org(&g).await;
    prime(&g, &b).await;
    g.sql(tombstone(&b)).await;
    let (reply, trace) = fresh(&g, &b, b.member).await;
    assert!(!reply.body.contains(SECRET), "{}", reply.body);
    assert_eq!(
        decision(&trace, "cache_miss").unwrap()["result"],
        "not_usable"
    );

    // And a purge that has removed the passage.
    let c = org(&g).await;
    prime(&g, &c).await;
    g.sql(format!("DELETE FROM chunks WHERE org_id = '{}'", c.org_id))
        .await;
    let (reply, _) = fresh(&g, &c, c.member).await;
    assert!(!reply.body.contains(SECRET), "{}", reply.body);
}

#[tokio::test(flavor = "multi_thread", worker_threads = 2)]
async fn another_date_organisation_release_or_rule_is_another_answer_stubbed() {
    let g = start().await;
    let a = org(&g).await;
    let b = g
        .organisation(&[doc("Leave", "Parental leave is 4 weeks at this company.")])
        .await;
    prime(&g, &a).await;

    let body = json!({ "domain_id": a.domain_id, "question": QUESTION, "as_of": "2024-05-01" });
    let earlier = g.post(&g.token(&a, a.member), &body).await;
    assert!(!cached(&earlier));

    let (_, theirs) = fresh(&g, &b, b.member).await;
    assert!(passage(&theirs, a.chunk("Leave")).is_none());
    assert!(passage(&theirs, b.chunk("Leave")).is_some());

    g.sql(format!(
        "UPDATE orgs SET local_models_only = true WHERE org_id = '{}'",
        a.org_id
    ))
    .await;
    // The stored answer was made when a hosted model could have been used.
    let (_, trace) = fresh(&g, &a, a.member).await;
    assert_eq!(
        decision(&trace, "cache_miss").unwrap()["result"],
        "not_usable"
    );

    // Promoting a release leaves the old entry unreachable.
    prime_again(&g, &a).await;
    let strict = world::manifest(950_000, 1_000, 8, "answer");
    let second = world::add_release(&g.services(), &a, 2, &strict).await;
    g.sql(format!(
        "UPDATE domain_traffic SET live_release = '{second}' WHERE org_id = '{}'",
        a.org_id
    ))
    .await;
    let (reply, trace) = fresh(&g, &a, a.member).await;
    assert_eq!(trace["used"]["release_id"], second);
    assert_eq!(reply.outcome(), "refused");
}

async fn prime_again(g: &Gateway, a: &Org) {
    let again = g.ask(a, a.member, QUESTION).await;
    assert!(cached(&again), "{}", again.body);
}

#[tokio::test(flavor = "multi_thread", worker_threads = 2)]
async fn follow_ups_named_releases_and_unsound_answers_are_not_stored_stubbed() {
    let g = start().await;
    let a = org(&g).await;
    let first = prime(&g, &a).await;
    let session = first.one("accepted")["session_id"].clone();
    let token = g.token(&a, a.admin);
    for body in [
        json!({ "domain_id": a.domain_id, "question": QUESTION, "release_id": a.release_id }),
        json!({ "domain_id": a.domain_id, "question": QUESTION, "session_id": session }),
    ] {
        let token = if body["session_id"].is_null() {
            token.clone()
        } else {
            g.token(&a, a.member)
        };
        let reply = g.post(&token, &body).await;
        assert!(!cached(&reply), "{body}");
    }

    // Degraded, refused and cut-off answers are each asked for twice.
    let degraded = Script {
        rerank_error: Some("provider_error"),
        ..Script::default()
    };
    let refused = Script {
        rerank_default: 1,
        ..Script::default()
    };
    let cut = Script {
        steps: vec![
            Step::Delta("18 weeks [1].".to_owned()),
            Step::Done("length"),
        ],
        ..Script::default()
    };
    for (n, script) in [degraded, refused, cut].into_iter().enumerate() {
        g.stub.set(script);
        let question = format!("{QUESTION} ({n})");
        g.ask(&a, a.member, &question).await;
        let again = g.ask(&a, a.member, &question).await;
        assert!(!cached(&again), "{}", again.body);
    }
}

#[tokio::test(flavor = "multi_thread", worker_threads = 2)]
async fn a_withdrawn_answer_is_not_stored_stubbed() {
    let g = start().await;
    let a = org(&g).await;
    let mut steps = vec![Step::Delta("18 weeks [1]. ".to_owned()), Step::Pause];
    steps.extend(answer(&["More [1]."]));
    g.stub.set(Script {
        steps,
        ..Script::default()
    });
    let token = g.token(&a, a.member);
    let body = json!({ "domain_id": a.domain_id, "question": QUESTION });
    let request = async { crate::harness::read(g.send(&token, &body).await).await };
    let change = async {
        g.stub.paused.notified().await;
        tokio::time::sleep(Duration::from_millis(200)).await;
        g.sql(format!(
            "DELETE FROM group_members WHERE user_id = '{}'",
            a.member
        ))
        .await;
        g.stub.resume.notify_one();
    };
    let (reply, ()) = tokio::join!(request, change);
    assert_eq!(reply.outcome(), "access_removed");
    // Given the group back, the person has the same key as when the question was first asked.
    g.sql(format!(
        "INSERT INTO group_members (org_id, group_id, user_id) VALUES ('{}','{}','{}')",
        a.org_id, a.groups[0], a.member
    ))
    .await;
    g.stub.set(Script::default());
    let (again, _) = fresh(&g, &a, a.member).await;
    assert_eq!(again.outcome(), "answered");
}

#[tokio::test(flavor = "multi_thread", worker_threads = 2)]
async fn entries_leave_by_age_and_by_size_stubbed() {
    let brief = Gateway::with(keeping(1 << 24, Duration::from_millis(600))).await;
    let a = org(&brief).await;
    prime(&brief, &a).await;
    assert!(brief.app.answers.held() > 500, "an entry is weighed");
    tokio::time::sleep(Duration::from_millis(900)).await;
    let aged = brief.ask(&a, a.member, QUESTION).await;
    assert!(!cached(&aged), "kept past its time: {}", aged.body);

    let small = Gateway::with(keeping(500, Duration::from_secs(300))).await;
    let b = org(&small).await;
    small.ask(&b, b.member, QUESTION).await;
    let over = small.ask(&b, b.member, QUESTION).await;
    assert!(!cached(&over), "kept past its size: {}", over.body);
    assert!(small.app.answers.held() <= 500);
}
