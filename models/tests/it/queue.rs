//! `at_once`: a connection that takes one call at a time, and who is left out of its queue.

use std::sync::atomic::Ordering;
use std::time::Duration;

use serde_json::{Value, json};
use tokio::time::Instant;

use crate::fake::SLOW_MS;
use crate::harness::{Harness, TOKEN, code, on, until};

fn rank(query: &str) -> Value {
    let body = json!({ "request_id": "r", "query": query, "texts": ["a", "bb"] });
    on(body, "one-at-a-time")
}

/// Sends a request and returns at once; the reply is awaited by the caller.
fn send(h: &Harness, body: Value) -> tokio::task::JoinHandle<(u16, Value)> {
    let (client, url) = (h.client.clone(), h.url.clone());
    tokio::spawn(async move { crate::harness::post(&client, &url, "/v1/rerank", &body).await })
}

fn most(h: &Harness) -> usize {
    h.fake.most_ranking.load(Ordering::SeqCst)
}

#[tokio::test]
async fn calls_wait_their_turn_in_the_order_they_came() {
    let h = Harness::new().await;
    let mut calls = Vec::new();
    for n in 0..4 {
        calls.push(send(&h, rank(&format!("FAKE_SLOW {n}"))));
        until(|| h.app.turns_taken("one-at-a-time") > n).await;
    }
    let mut waited = Vec::new();
    for call in calls {
        let (status, reply) = call.await.unwrap();
        assert_eq!(status, 200, "{reply}");
        waited.push(reply["call"]["timing"]["queued_ms"].as_u64().unwrap());
    }
    assert_eq!(most(&h), 1, "two were ranked at once");
    assert!(waited.is_sorted(), "out of order: {waited:?}");
    assert!(waited[3] >= 2 * SLOW_MS, "{waited:?}");
}

#[tokio::test]
async fn a_caller_that_hangs_up_while_waiting_never_reaches_the_reranker() {
    let h = Harness::new().await;
    let first = send(&h, rank("FAKE_SLOW first"));
    until(|| h.fake.count("rerank") == 1).await;
    let gone = h
        .client
        .post(format!("{}/v1/rerank", h.url))
        .bearer_auth(TOKEN)
        .json(&rank("FAKE_SLOW gave up"))
        .timeout(Duration::from_millis(SLOW_MS / 4))
        .send()
        .await;
    assert!(gone.is_err());
    let next = send(&h, rank("FAKE_SLOW next"));
    assert_eq!(first.await.unwrap().0, 200);
    assert_eq!(next.await.unwrap().0, 200);
    assert_eq!(h.fake.count("rerank"), 2, "the one that left was ranked");
    assert_eq!(h.fake.body("rerank")["query"], "FAKE_SLOW next");
}

#[tokio::test]
async fn a_deadline_passed_in_the_queue_sends_nothing_and_charges_nothing() {
    let h = Harness::new().await;
    let first = send(&h, rank("FAKE_SLOW first"));
    until(|| h.fake.count("rerank") == 1).await;
    let mut late = rank("FAKE_SLOW late");
    late["deadline_ms"] = json!(SLOW_MS / 4);
    let started = Instant::now();
    let reply = h.post("/v1/rerank", &late).await;
    assert_eq!(code(&reply), (504, "deadline".to_owned()));
    assert!(started.elapsed() < Duration::from_millis(SLOW_MS * 3 / 4));
    let call = &reply.1["error"]["call"];
    assert_eq!(call["attempts"], json!([]), "{call}");
    assert!(call["timing"]["queued_ms"].as_u64().unwrap() >= SLOW_MS / 4 - 20);
    assert_eq!(call["cost_nano"], 0);
    assert_eq!(first.await.unwrap().0, 200);
    assert_eq!(h.fake.count("rerank"), 1);
    assert_eq!(
        h.money().1.len(),
        1,
        "only the call that was sent is settled"
    );
}

#[tokio::test]
async fn a_running_call_keeps_its_turn_until_the_reranker_has_finished() {
    for hang_up in [true, false] {
        let h = Harness::new().await;
        let request = h
            .client
            .post(format!("{}/v1/rerank", h.url))
            .bearer_auth(TOKEN);
        let mut first = rank("FAKE_SLOW first");
        let started = Instant::now();
        if hang_up {
            let request = request
                .json(&first)
                .timeout(Duration::from_millis(SLOW_MS / 4));
            assert!(request.send().await.is_err());
        } else {
            first["deadline_ms"] = json!(SLOW_MS / 4);
            let reply = request.json(&first).send().await.unwrap();
            assert_eq!(reply.status().as_u16(), 504);
        }
        let (status, reply) = h.post("/v1/rerank", &rank("FAKE_SLOW next")).await;
        assert_eq!(status, 200, "{reply}");
        assert!(
            started.elapsed() >= Duration::from_millis(2 * SLOW_MS),
            "the second was not kept waiting: {:?}",
            started.elapsed()
        );
        assert_eq!(most(&h), 1, "hang up: {hang_up}");
    }
}
