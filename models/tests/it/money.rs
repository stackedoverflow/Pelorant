//! One or more tests for every numbered spending rule in the contract.

use pelorant_models::api::{Code, Generate, parse_request};
use pelorant_models::tokens;
use serde_json::json;

use crate::harness::{self, Harness, TIGHT, ask, code, on, with};

/// Worst case on `luna` for one user message and 100 output tokens.
fn worst(text: &str) -> u64 {
    tokens::worst_case_chat([text].into_iter(), None) * 125 + 100 * 500
}

/// `usage()` of the fake: 26 ordinary, 10 cached, 4 written and 10 output tokens.
const ACTUAL: u64 = 26 * 100 + 10 * 10 + 4 * 125 + 10 * 500;

#[tokio::test]
async fn rule_1_paid_connections_are_refused_unless_paid_calls_are_on() {
    let h = Harness::with(false, |_| {}).await;
    let r = h.post("/v1/generate", &ask("hi")).await;
    assert_eq!(code(&r), (402, "paid_calls_off".into()));
    assert_eq!(h.fake.count("chat"), 0);
    assert!(h.money().0.is_empty());
    // Free connections are unaffected.
    assert_eq!(h.post("/v1/generate", &on(ask("hi"), "stub")).await.0, 200);
}

#[tokio::test]
async fn rule_2_the_worst_case_is_reserved_and_reserved_again_for_a_retry() {
    let h = Harness::new().await;
    let text = "FAKE_429_ONCE please answer this question about pelorants";
    let (status, body) = h.post("/v1/generate", &ask(text)).await;
    assert_eq!(status, 200, "{body}");
    let (reserved, settled, released) = h.money();
    assert_eq!(reserved, vec![worst(text); 2]);
    // The refused try was not billed, so its money came back.
    assert_eq!((settled, released), (vec![ACTUAL], 1));
    assert_eq!(body["call"]["cost_nano"], ACTUAL);
    assert_eq!(body["call"]["attempts"][0]["outcome"], "rate_limited");
    assert_eq!(body["call"]["attempts"][1]["outcome"], "ok");
}

#[tokio::test]
async fn rule_3_budget_and_lifetime_limits_are_enforced() {
    let h = Harness::new().await;
    let tight = with(
        ask("hi"),
        json!({ "budget": "tight", "max_output_tokens": 1000 }),
    );
    let r = h.post("/v1/generate", &tight).await;
    assert_eq!(code(&r), (402, "over_budget".into()));
    assert_eq!(h.fake.count("chat"), 0);
    // `huge` allows more than the lifetime limit, which still wins.
    let r = h
        .post(
            "/v1/generate",
            &with(ask("hi"), json!({ "budget": "huge" })),
        )
        .await;
    assert_eq!(r.0, 200);
    let spend = h.get("/v1/spend").await.1;
    assert_eq!(spend["spent"], ACTUAL);
    assert_eq!(spend["remaining"], 900_000_000 - ACTUAL);
    assert_eq!(spend["by_budget"]["huge"]["spent"], ACTUAL);
    assert_eq!(spend["by_purpose"]["live"]["spent"], ACTUAL);
    assert_eq!(spend["by_model"]["gpt-6-luna"]["spent"], ACTUAL);
    for _ in 0..3 {
        let entry = pelorant_models::ledger::Entry {
            call_id: uuid::Uuid::now_v7(),
            request_id: "r".into(),
            purpose: pelorant_models::api::Purpose::Live,
            budget: Some("huge".into()),
            org_id: None,
            release_id: None,
            connection: "luna".into(),
            model: "gpt-6-luna".into(),
        };
        let held = h.app.ledger.reserve(entry, 299_000_000, true).unwrap();
        held.keep();
    }
    let big = with(
        ask("hi"),
        json!({ "budget": "huge", "max_output_tokens": 1000 }),
    );
    for _ in 0..3 {
        h.post("/v1/generate", &big).await;
    }
    let spend = h.get("/v1/spend").await.1;
    let used = spend["spent"].as_u64().unwrap() + spend["reserved"].as_u64().unwrap();
    assert!(used <= 900_000_000);
}

#[tokio::test(flavor = "multi_thread", worker_threads = 4)]
async fn rule_3_two_hundred_parallel_calls_cannot_pass_a_budget_that_fits_ten() {
    let h = Harness::new().await;
    // No usage comes back, so each call settles in full and never frees room for another.
    let text = "FAKE_NOUSAGE x";
    let output = (TIGHT / 10 - tokens::worst_case_chat([text].into_iter(), None) * 125) / 500;
    let body = with(
        ask(text),
        json!({ "budget": "tight", "max_output_tokens": output }),
    );
    // The service is called directly: 200 sockets at once would test macOS's accept queue.
    let calls: Vec<_> = (0..200)
        .map(|_| {
            let (app, body) = (h.app.clone(), body.to_string());
            tokio::spawn(async move {
                let (shared, request) = parse_request::<Generate>(body.as_bytes()).ok().unwrap();
                let received = tokio::time::Instant::now();
                app.generate(shared, request, received).await.map(|_| ())
            })
        })
        .collect();
    let mut passed = 0;
    for call in calls {
        match call.await.unwrap() {
            Ok(()) => passed += 1,
            Err(e) => assert_eq!(e.code, Code::OverBudget),
        }
    }
    assert!((9..=10).contains(&passed), "{passed} passed");
    assert_eq!(h.fake.count("chat"), passed);
    assert!(h.money().0.iter().sum::<u64>() <= TIGHT);
}

#[tokio::test]
async fn rule_4_settles_from_reported_usage_and_counts_reasoning_as_output() {
    let h = Harness::new().await;
    let (_, body) = h.post("/v1/generate", &ask("hi")).await;
    assert_eq!(body["call"]["cost_nano"], ACTUAL);
    assert_eq!(body["call"]["usage"]["output"], 10);
    assert_eq!(body["call"]["usage"]["reasoning"], 6);
    assert_eq!(body["call"]["usage"]["source"], "provider");
    assert_eq!(h.money().1, vec![ACTUAL]);
}

#[tokio::test]
async fn rule_4_missing_usage_timeouts_and_broken_streams_settle_in_full() {
    let h = Harness::new().await;
    let (_, body) = h.post("/v1/generate", &ask("FAKE_NOUSAGE")).await;
    assert_eq!(body["call"]["cost_nano"], worst("FAKE_NOUSAGE"));
    assert_eq!(body["call"]["usage"]["source"], "estimate");

    let slow = with(ask("FAKE_HANG"), json!({ "deadline_ms": 100 }));
    let r = h.post("/v1/generate", &slow).await;
    assert_eq!(code(&r), (504, "deadline".into()));
    assert_eq!(r.1["error"]["call"]["cost_nano"], worst("FAKE_HANG"));

    let broken = with(ask("FAKE_BROKEN"), json!({ "stream": true }));
    let text = h
        .client
        .post(format!("{}/v1/generate", h.url))
        .bearer_auth(harness::TOKEN)
        .json(&broken)
        .send()
        .await
        .unwrap()
        .text()
        .await
        .unwrap();
    assert!(
        text.contains("event: error") && text.contains("provider_error"),
        "{text}"
    );
    assert!(!text.contains("event: done"));
    assert_eq!(h.fake.count("chat"), 3, "a broken stream is never retried");
    let (reserved, settled, _) = h.money();
    assert_eq!(reserved, settled);
}

#[tokio::test]
async fn rule_4_usage_above_the_reservation_is_recorded_as_reported() {
    let h = Harness::new().await;
    let (_, body) = h.post("/v1/generate", &ask("FAKE_HUGEUSAGE")).await;
    let real = 9000 * 100 + 900 * 500;
    assert_eq!(body["call"]["cost_nano"], real);
    assert_eq!(h.money().1, vec![real]);
    assert!(harness::logs().contains("above the reservation"));
}

#[tokio::test]
async fn rule_5_the_reservation_is_on_disk_before_the_provider_is_called() {
    let h = Harness::new().await;
    h.post("/v1/generate", &ask("hi")).await;
    let seen = h.fake.state.lock().unwrap().ledger_seen.clone().unwrap();
    assert!(seen.ends_with('\n'));
    assert!(seen.contains(r#""event":"reserve""#) && !seen.contains(r#""event":"settle""#));
}

#[tokio::test]
async fn rule_6_an_unusable_record_refuses_every_paid_call() {
    // Missing, and not asked to create it.
    let h = Harness::with(true, |env| {
        env.remove("PELORANT_SPEND_INIT");
    })
    .await;
    let unavailable = (402, "ledger_unavailable".to_string());
    assert_eq!(code(&h.post("/v1/generate", &ask("hi")).await), unavailable);
    assert_eq!(code(&h.get("/v1/spend").await), unavailable);
    assert!(!h.dir.path().join("ledger.jsonl").exists());
    assert_eq!(h.post("/v1/generate", &on(ask("hi"), "stub")).await.0, 200);

    // Removed or edited while running.
    let h = Harness::new().await;
    assert_eq!(h.post("/v1/generate", &ask("hi")).await.0, 200);
    std::fs::remove_file(h.dir.path().join("ledger.jsonl")).unwrap();
    assert_eq!(code(&h.post("/v1/generate", &ask("hi")).await), unavailable);
    assert_eq!(h.fake.count("chat"), 1);

    // A lock held elsewhere. Damaged records are covered under rule 9.
    let held = Harness::new().await;
    assert!(!open(held.dir.path()).available());
}

fn open(dir: &std::path::Path) -> std::sync::Arc<pelorant_models::ledger::Ledger> {
    pelorant_models::ledger::Ledger::open(Some(dir), true, 1000, Default::default())
}

#[tokio::test]
async fn rule_7_money_is_released_when_nothing_was_sent() {
    let h = Harness::new().await;
    let r = h.post("/v1/generate", &on(ask("hi"), "dead")).await;
    assert_eq!(code(&r), (502, "provider_error".into()));
    assert_eq!(r.1["error"]["call"]["cost_nano"], 0);
    assert_eq!(
        r.1["error"]["call"]["attempts"].as_array().unwrap().len(),
        3
    );
    assert_eq!(
        r.1["error"]["call"]["attempts"][0]["outcome"],
        "connect_failed"
    );
    let (reserved, settled, released) = h.money();
    assert_eq!((reserved.len(), settled.len(), released), (3, 0, 3));
}

#[tokio::test]
async fn rule_7_a_rejection_releases_on_every_try() {
    for marker in ["400", "401", "403", "404", "413", "422", "429_ALWAYS"] {
        let h = Harness::new().await;
        let (status, body) = h
            .post("/v1/generate", &ask(&format!("FAKE_{marker}")))
            .await;
        assert_ne!(status, 200);
        assert_eq!(body["error"]["call"]["cost_nano"], 0, "{marker}");
        let (reserved, settled, released) = h.money();
        assert_eq!((settled.len(), released), (0, reserved.len()), "{marker}");
        assert_eq!(reserved.len(), if marker == "429_ALWAYS" { 3 } else { 1 });
        assert_ne!(
            body["error"]["call"]["attempts"][0]["outcome"],
            "connect_failed"
        );
        assert_eq!(h.get("/v1/spend").await.1["spent"], 0);
    }
}

#[tokio::test]
async fn rule_4_server_errors_timeouts_and_unreadable_successes_settle_in_full() {
    for marker in ["500", "503", "408", "409", "GARBAGE"] {
        let h = Harness::new().await;
        h.post("/v1/generate", &ask(&format!("FAKE_{marker}")))
            .await;
        let (reserved, settled, released) = h.money();
        assert_eq!(released, 0, "{marker}");
        assert_eq!(reserved, settled, "{marker}");
    }
    let h = Harness::new().await;
    let (_, body) = h.post("/v1/generate", &ask("FAKE_ONCE_500")).await;
    assert_eq!(body["call"]["cost_nano"], worst("FAKE_ONCE_500") + ACTUAL);
}

#[tokio::test]
async fn cache_counts_above_the_input_are_charged_on_top() {
    let price = pelorant_models::config::Price {
        input: 100,
        cached_input: Some(10),
        cache_write: Some(125),
        output: 500,
    };
    let tokens = pelorant_models::api::Tokens {
        input: 40,
        cached_input: 30,
        cache_write: 20,
        output: 1,
        reasoning: 0,
    };
    harness::logs();
    let h = Harness::new().await;
    assert_eq!(
        pelorant_models::service::cost(&price, &tokens),
        40 * 100 + 30 * 10 + 20 * 125 + 500
    );
    assert!(harness::logs().contains("charging them on top"));
    let (_, body) = h.post("/v1/generate", &ask("hi")).await;
    assert_eq!(body["call"]["usage"]["cache_write"], 4);
}

#[test]
fn rule_9_a_half_written_last_line_is_cut_after_copying_the_record() {
    let line = |event: &str, id: u8| {
        let id = format!("01a2ad2e-0000-7000-8000-0000000000{id:02}");
        match event {
            "reserve" => format!(
                r#"{{"event":"reserve","id":"{id}","at_ms":1,"amount_nano":700,"call_id":"{id}","request_id":"r","purpose":"live","budget":"trial","org_id":null,"release_id":null,"connection":"c","model":"m"}}"#
            ),
            _ => format!(r#"{{"event":"release","id":"{id}","at_ms":1}}"#),
        }
    };
    let good = line("reserve", 1) + "\n";
    let torn = good.clone() + &line("reserve", 2)[..40];
    let dir = tempfile::TempDir::new().unwrap();
    std::fs::write(dir.path().join("ledger.jsonl"), &torn).unwrap();
    {
        let ledger = open(dir.path());
        assert!(ledger.available());
        assert_eq!(ledger.summary().ok().unwrap().spent, 700);
    }
    let read = |name: &str| std::fs::read_to_string(dir.path().join(name)).unwrap();
    assert_eq!(read("ledger.jsonl"), good);
    let copies: Vec<String> = std::fs::read_dir(dir.path())
        .unwrap()
        .map(|f| f.unwrap().file_name().into_string().unwrap())
        .filter(|n| n.starts_with("ledger.jsonl.damaged-"))
        .collect();
    assert_eq!(copies.len(), 1);
    assert_eq!(read(&copies[0]), torn);

    // Damage anywhere else is left exactly as it was, and refuses.
    let damaged = [
        "not json\n".to_owned(),
        "junk with no line ending".to_owned(),
        good.clone() + "junk",
        good.clone() + "not json\n",
        "not json\n".to_owned() + &good,
        "not json\n".to_owned() + "half",
        good.clone() + &good + "half",
        line("release", 9) + "\nhalf",
        good.clone() + &line("release", 1),
        "{\"event\":\"mystery\"}\n".to_owned(),
    ];
    for bad in damaged {
        let dir = tempfile::TempDir::new().unwrap();
        std::fs::write(dir.path().join("ledger.jsonl"), &bad).unwrap();
        assert!(!open(dir.path()).available(), "{bad}");
        assert_eq!(
            std::fs::read_to_string(dir.path().join("ledger.jsonl")).unwrap(),
            bad
        );
        assert_eq!(std::fs::read_dir(dir.path()).unwrap().count(), 1);
    }
}
