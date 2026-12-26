//! Batches: results, cost, resubmission and unconfirmed submits.

use std::time::Duration;

use serde_json::{Value, json};

use crate::harness::{Harness, code, until, with};

pub fn batch(request_id: &str, texts: &[&str]) -> Value {
    let items: Vec<Value> = texts
        .iter()
        .enumerate()
        .map(|(i, t)| {
            json!({
                "item_id": format!("i{i}"), "job": "answer",
                "messages": [{ "role": "user", "content": t }],
                "max_output_tokens": 100, "reasoning": "none",
            })
        })
        .collect();
    json!({ "request_id": request_id, "purpose": "eval", "budget": "trial", "items": items })
}

/// The fake's usage at batch prices.
const ITEM: u64 = 26 * 50 + 10 * 5 + 4 * 63 + 10 * 250;

async fn finished(h: &Harness, id: &str) -> Value {
    for _ in 0..500 {
        let (_, status) = h.get(&format!("/v1/batches/{id}")).await;
        if !["queued", "running"].contains(&status["state"].as_str().unwrap()) {
            return status;
        }
        tokio::time::sleep(Duration::from_millis(10)).await;
    }
    panic!("batch did not finish");
}

#[tokio::test]
async fn a_batch_returns_every_item_and_settles_at_batch_prices() {
    let h = Harness::new().await;
    let body = batch("b1", &["one", "two FAKE_ITEM_500", "three"]);
    let (status, first) = h.post("/v1/batches", &body).await;
    assert_eq!(status, 200, "{first}");
    let id = first["batch_id"].as_str().unwrap().to_owned();
    let again = h.post("/v1/batches", &body).await.1;
    assert_eq!(again["batch_id"], id.as_str());
    let state = finished(&h, &id).await;
    assert_eq!(state["state"], "done");
    assert_eq!(
        state["counts"],
        json!({ "total": 3, "completed": 2, "failed": 1 })
    );
    let (_, results) = h.get(&format!("/v1/batches/{id}/results")).await;
    let results = results["results"].as_array().unwrap();
    assert_eq!(results.len(), 3);
    assert_eq!(results[0]["call"]["cost_nano"], ITEM);
    assert_eq!(results[0]["text"], "hello there");
    assert_eq!(results[1]["error"]["code"], "provider_error");
    let (reserved, settled, _) = h.money();
    assert_eq!(reserved.len(), 1);
    // The failed item reports no usage, so it is charged its own worst case.
    let failed = pelorant_models::tokens::worst_case_chat(["two FAKE_ITEM_500"].into_iter(), None)
        * 63
        + 100 * 250;
    assert_eq!(settled, vec![2 * ITEM + failed]);
    assert_eq!(h.fake.count("batch_create"), 1);
    let line: Value = serde_json::from_str(
        h.fake.state.lock().unwrap().files[0]
            .lines()
            .next()
            .unwrap(),
    )
    .unwrap();
    assert_eq!(line["url"], "/v1/chat/completions");
    assert_eq!(line["body"]["reasoning_effort"], "none");
    assert!(line["body"].get("service_tier").is_none());
    let input = h.dir.path().join(format!("batches/{id}.input.jsonl"));
    until(|| !input.exists()).await;
    assert_eq!(
        h.post("/v1/batches", &body).await.1["batch_id"],
        id.as_str()
    );
    assert_eq!(h.money().0.len(), 1);
}

#[tokio::test]
async fn an_unconfirmed_submit_is_found_again_and_never_sent_twice() {
    let h = Harness::new().await;
    {
        let mut s = h.fake.state.lock().unwrap();
        s.batch_create_fails = true;
        s.batch_hidden = true;
    }
    let (_, first) = h.post("/v1/batches", &batch("b2", &["one"])).await;
    let id = first["batch_id"].as_str().unwrap().to_owned();
    until(|| h.fake.count("batch_list") > 3).await;
    assert_eq!(
        h.get(&format!("/v1/batches/{id}")).await.1["state"],
        "queued"
    );
    assert_eq!(h.money().1.len(), 0, "the money stays reserved");
    assert!(h.get("/v1/spend").await.1["reserved"].as_u64().unwrap() > 0);
    h.fake.state.lock().unwrap().batch_hidden = false;
    assert_eq!(finished(&h, &id).await["state"], "done");
    assert_eq!(h.fake.count("batch_create"), 1);
    assert_eq!(h.money().1, vec![ITEM]);
}

#[tokio::test]
async fn a_submit_that_never_appears_is_given_up_at_full_cost() {
    let h = Harness::with(true, |env| {
        env.insert("PELORANT_BATCH_LOST_AFTER_MS".into(), "100".into());
    })
    .await;
    {
        let mut s = h.fake.state.lock().unwrap();
        s.batch_create_fails = true;
        s.batch_hidden = true;
    }
    let (_, first) = h.post("/v1/batches", &batch("b3", &["one"])).await;
    let id = first["batch_id"].as_str().unwrap().to_owned();
    assert_eq!(finished(&h, &id).await["state"], "failed");
    let (reserved, settled, _) = h.money();
    assert_eq!(reserved, settled);
    assert_eq!(h.fake.count("batch_create"), 1);
}

#[tokio::test]
async fn an_expired_batch_says_so_and_a_stub_batch_needs_no_provider() {
    let h = Harness::new().await;
    h.fake.state.lock().unwrap().batch_status = "expired";
    let (_, first) = h.post("/v1/batches", &batch("b4", &["one"])).await;
    assert_eq!(
        finished(&h, first["batch_id"].as_str().unwrap()).await["state"],
        "expired"
    );

    let free = with(
        batch("b5", &["hello"]),
        json!({ "connection": "stub", "budget": null }),
    );
    let (_, second) = h.post("/v1/batches", &free).await;
    let id = second["batch_id"].as_str().unwrap().to_owned();
    assert_eq!(finished(&h, &id).await["state"], "done");
    let (_, results) = h.get(&format!("/v1/batches/{id}/results")).await;
    assert!(
        results["results"][0]["text"]
            .as_str()
            .unwrap()
            .starts_with("Stub answer")
    );
}

#[tokio::test]
async fn bad_batches_are_refused_before_any_money_moves() {
    let h = Harness::new().await;
    let good = batch("b6", &["a", "b"]);
    let mut repeated = good.clone();
    repeated["items"][1]["item_id"] = json!("i0");
    let mut streamed = good.clone();
    streamed["items"][0]["stream"] = json!(true);
    for body in [
        repeated,
        streamed,
        with(good.clone(), json!({ "items": [] })),
    ] {
        assert_eq!(code(&h.post("/v1/batches", &body).await).1, "bad_request");
    }
    let mut tight = with(good.clone(), json!({ "budget": "tight" }));
    tight["items"][0]["max_output_tokens"] = json!(400);
    tight["items"][1]["max_output_tokens"] = json!(400);
    assert_eq!(
        code(&h.post("/v1/batches", &tight).await),
        (402, "over_budget".into())
    );
    let off = Harness::with(false, |_| {}).await;
    assert_eq!(
        code(&off.post("/v1/batches", &good).await),
        (402, "paid_calls_off".into())
    );
    let local = with(good, json!({ "connection": "local" }));
    assert_eq!(
        code(&h.post("/v1/batches", &local).await).1,
        "unsupported_option"
    );
    assert_eq!(code(&h.get("/v1/batches/not-an-id").await).1, "bad_request");
    assert!(h.money().0.is_empty());
    assert_eq!(h.fake.count("upload"), 0);
}

#[tokio::test]
async fn rule_8_each_item_is_charged_by_what_the_provider_says_about_it() {
    let h = Harness::new().await;
    let texts = [
        "ok",
        "FAKE_ITEM_429",
        "FAKE_ITEM_EXPIRED",
        "FAKE_ITEM_MISSING",
        "FAKE_ITEM_GARBLED",
        "FAKE_ITEM_500",
    ];
    let (_, first) = h.post("/v1/batches", &batch("r8", &texts)).await;
    let id = first["batch_id"].as_str().unwrap().to_owned();
    finished(&h, &id).await;
    let worst: u64 = ["FAKE_ITEM_MISSING", "FAKE_ITEM_GARBLED", "FAKE_ITEM_500"]
        .iter()
        .map(|t| worst(t))
        .sum();
    assert_eq!(h.money().1, vec![ITEM + worst]);
    let (_, results) = h.get(&format!("/v1/batches/{id}/results")).await;
    assert_eq!(results["results"][1]["error"]["code"], "rate_limited");
    assert_eq!(results["results"][2]["error"]["code"], "deadline");
}

#[tokio::test]
async fn rule_8_a_failed_validation_is_free_and_a_cancelled_batch_is_not() {
    for (status, cost) in [
        ("failed", 0),
        ("cancelled", worst("FAKE_ITEM_MISSING") + ITEM),
    ] {
        let h = Harness::new().await;
        h.fake.state.lock().unwrap().batch_status = status;
        let (_, first) = h
            .post("/v1/batches", &batch("v", &["ok", "FAKE_ITEM_MISSING"]))
            .await;
        let state = finished(&h, first["batch_id"].as_str().unwrap()).await;
        assert_eq!(state["state"], "failed");
        assert_eq!(h.get("/v1/spend").await.1["spent"], cost, "{status}");
    }
}

#[tokio::test]
async fn a_refused_batch_create_fails_at_once_releases_and_is_not_sent_again() {
    for status in [400, 401, 403, 404, 413, 422, 429] {
        let h = Harness::new().await;
        h.fake.state.lock().unwrap().batch_create_status = Some(status);
        let (_, first) = h.post("/v1/batches", &batch("no", &["one"])).await;
        let id = first["batch_id"].as_str().unwrap().to_owned();
        assert_eq!(finished(&h, &id).await["state"], "failed", "{status}");
        tokio::time::sleep(Duration::from_millis(80)).await;
        assert_eq!(h.fake.count("batch_create"), 1);
        assert_eq!(h.fake.count("batch_list"), 0);
        let (reserved, settled, released) = h.money();
        assert_eq!(
            (reserved.len(), settled.len(), released),
            (1, 0, 1),
            "{status}"
        );
    }
}

fn worst(text: &str) -> u64 {
    pelorant_models::tokens::worst_case_chat([text].into_iter(), None) * 63 + 100 * 250
}
