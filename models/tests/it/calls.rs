//! The endpoints, every error code, cancellation and secrecy.

use std::sync::atomic::Ordering;

use serde_json::{Value, json};

use crate::fake::RAW_BODY;
use crate::harness::{self, Harness, KEY, TOKEN, ask, code, on, until, with};

fn is(r: &(u16, Value), status: u16, name: &str) {
    assert_eq!(code(r), (status, name.to_owned()), "{}", r.1);
}

#[tokio::test]
async fn error_unauthorised_and_healthz_is_open() {
    let h = Harness::new().await;
    for auth in [
        None,
        Some("Bearer wrong"),
        Some(TOKEN),
        Some("Bearer test-token-and-more"),
    ] {
        let mut request = h.client.get(format!("{}/v1/connections", h.url));
        if let Some(value) = auth {
            request = request.header("authorization", value);
        }
        let response = request.send().await.unwrap();
        assert_eq!(response.status(), 401);
        assert!(response.text().await.unwrap().contains("unauthorised"));
    }
    let health = h
        .client
        .get(format!("{}/healthz", h.url))
        .send()
        .await
        .unwrap();
    assert_eq!(health.status(), 200);
    let (status, body) = h.get("/v1/connections").await;
    assert_eq!(status, 200);
    assert_eq!(body["jobs"]["answer"], "luna");
    let text = body.to_string();
    assert!(!text.contains("key_env") && !text.contains("FAKE_KEY") && !text.contains(KEY));
}

#[tokio::test]
async fn error_bad_request() {
    let h = Harness::new().await;
    let cases = [
        with(ask("hi"), json!({ "surprise": 1 })),
        with(ask("hi"), json!({ "purpose": "fun" })),
        with(ask("hi"), json!({ "request_id": "" })),
        with(ask("hi"), json!({ "job": "embed" })),
        with(ask("hi"), json!({ "messages": [] })),
        with(ask("hi"), json!({ "max_output_tokens": 0 })),
        with(ask("hi"), json!({ "max_output_tokens": 1001 })),
        with(ask("hi"), json!({ "temperature_milli": 2001 })),
        with(ask("hi"), json!({ "reasoning": null })),
        with(ask("hi"), json!({ "budget": "unknown" })),
        with(ask("hi"), json!({ "budget": null })),
        with(ask("hi"), json!({ "connection": "stub" })),
    ];
    for body in cases {
        is(&h.post("/v1/generate", &body).await, 400, "bad_request");
    }
    let embed = json!({ "request_id": "e", "purpose": "live", "budget": "trial", "kind": "query" });
    let r = h
        .post(
            "/v1/embed",
            &with(embed.clone(), json!({ "texts": ["a", ""] })),
        )
        .await;
    is(&r, 400, "bad_request");
    assert_eq!(r.1["error"]["position"], 1);
    for texts in [json!([]), json!(vec!["a"; 257])] {
        is(
            &h.post("/v1/embed", &with(embed.clone(), json!({ "texts": texts })))
                .await,
            400,
            "bad_request",
        );
    }
    assert_eq!(h.fake.count("chat") + h.fake.count("embeddings"), 0);
}

#[tokio::test]
async fn error_unsupported_option() {
    let h = Harness::new().await;
    let warm = with(
        ask("hi"),
        json!({ "temperature_milli": 500, "reasoning": "low" }),
    );
    is(
        &h.post("/v1/generate", &warm).await,
        400,
        "unsupported_option",
    );
    for body in [
        with(ask("hi"), json!({ "reasoning": "low" })),
        with(
            ask("hi"),
            json!({ "response_schema": { "type": "object" } }),
        ),
    ] {
        is(
            &h.post("/v1/generate", &on(body, "local")).await,
            400,
            "unsupported_option",
        );
    }
    let warm = with(ask("hi"), json!({ "temperature_milli": 500 }));
    assert_eq!(h.post("/v1/generate", &warm).await.0, 200);
    assert_eq!(h.fake.body("chat")["temperature"], 0.5);
}

#[tokio::test]
async fn error_too_long_names_the_position_and_nothing_is_cut() {
    let h = Harness::new().await;
    let long = "word ".repeat(3000);
    is(&h.post("/v1/generate", &ask(&long)).await, 400, "too_long");
    let embed = json!({
        "request_id": "e", "purpose": "live", "budget": "trial", "kind": "document",
        "texts": ["short", "word ".repeat(200)],
    });
    let r = h.post("/v1/embed", &embed).await;
    is(&r, 400, "too_long");
    assert_eq!(r.1["error"]["position"], 1);
    is(
        &h.post("/v1/generate", &ask("FAKE_CONTEXT")).await,
        400,
        "too_long",
    );
    let rerank = json!({
        "request_id": "r", "purpose": "live", "query": "q",
        "texts": ["short", "word ".repeat(600)],
    });
    let r = h.post("/v1/rerank", &rerank).await;
    is(&r, 400, "too_long");
    assert!(r.1["error"].get("position").is_none());
    assert_eq!(h.fake.body("rerank")["truncate"], false);
}

#[tokio::test]
async fn error_local_only_violation_and_not_configured() {
    let h = Harness::new().await;
    let local = with(ask("hi"), json!({ "local_only": true }));
    is(
        &h.post("/v1/generate", &local).await,
        400,
        "local_only_violation",
    );
    assert_eq!(h.post("/v1/generate", &on(local, "local")).await.0, 200);
    is(
        &h.post("/v1/generate", &with(ask("hi"), json!({ "job": "judge" })))
            .await,
        409,
        "not_configured",
    );
    is(
        &h.post("/v1/generate", &on(ask("hi"), "nope")).await,
        409,
        "not_configured",
    );
    is(
        &h.post("/v1/generate", &on(ask("hi"), "tei")).await,
        409,
        "not_configured",
    );
    let keyless = Harness::with(true, |env| {
        env.remove("FAKE_KEY");
    })
    .await;
    is(
        &keyless.post("/v1/generate", &ask("hi")).await,
        409,
        "not_configured",
    );
    assert!(keyless.money().0.is_empty());
}

#[tokio::test]
async fn error_rate_limited_provider_error_and_provider_auth() {
    let h = Harness::new().await;
    let r = h.post("/v1/generate", &ask("FAKE_429_ALWAYS")).await;
    is(&r, 429, "rate_limited");
    assert_eq!(r.1["error"]["retryable"], true);
    assert_eq!(h.fake.count("chat"), 3);
    // A wait that would pass the deadline is not taken.
    let patient = with(ask("FAKE_429_LONG"), json!({ "deadline_ms": 2000 }));
    is(&h.post("/v1/generate", &patient).await, 429, "rate_limited");
    assert_eq!(h.fake.count("chat"), 4);
    for (marker, name) in [
        ("FAKE_401", "provider_auth"),
        ("FAKE_400", "provider_error"),
        ("FAKE_GARBAGE", "provider_error"),
        ("FAKE_REDIRECT", "provider_error"),
    ] {
        is(&h.post("/v1/generate", &ask(marker)).await, 502, name);
    }
    assert_eq!(h.fake.count("chat"), 8, "none of those is retried");
    assert_eq!(
        h.fake.count("embeddings"),
        0,
        "the redirect is not followed with the key"
    );
    is(
        &h.post("/v1/generate", &ask("FAKE_500")).await,
        502,
        "provider_error",
    );
    assert_eq!(h.fake.count("chat"), 11);
}

#[tokio::test]
async fn the_provider_request_is_exactly_what_was_asked() {
    let h = Harness::new().await;
    let body = with(
        ask("hi"),
        json!({ "response_schema": { "type": "object" } }),
    );
    let (_, reply) = h.post("/v1/generate", &body).await;
    let sent = h.fake.body("chat");
    assert_eq!(sent["reasoning_effort"], "none");
    assert_eq!(sent["max_completion_tokens"], 100);
    assert_eq!(sent["service_tier"], "default");
    assert_eq!(sent["store"], false);
    assert_eq!(
        sent["response_format"]["json_schema"]["schema"]["type"],
        "object"
    );
    assert!(sent.get("max_tokens").is_none() && sent.get("temperature").is_none());
    assert_eq!(
        h.fake.state.lock().unwrap().authorisations[0],
        format!("Bearer {KEY}")
    );
    let call = &reply["call"];
    assert_eq!(call["model"], "gpt-6-luna");
    assert_eq!(call["model_reported"], "gpt-6-luna-reported");
    assert_eq!(
        (call["provider"].as_str(), call["hosted"].as_bool()),
        (Some("openai"), Some(true))
    );
    let (_, refused) = h.post("/v1/generate", &ask("FAKE_REFUSE")).await;
    assert_eq!(refused["finish"], "refused");
}

async fn stream_text(h: &Harness, body: &Value) -> String {
    let request = h
        .client
        .post(format!("{}/v1/generate", h.url))
        .bearer_auth(TOKEN);
    let response = request.json(body).send().await.unwrap();
    assert_eq!(response.status(), 200);
    response.text().await.unwrap()
}

#[tokio::test]
async fn streams_send_start_deltas_and_one_done() {
    let h = Harness::new().await;
    let body = with(ask("hi"), json!({ "stream": true }));
    let text = stream_text(&h, &body).await;
    let names: Vec<&str> = text
        .lines()
        .filter_map(|l| l.strip_prefix("event: "))
        .collect();
    assert_eq!(names, ["start", "delta", "delta", "done"], "{text}");
    let done: Value = serde_json::from_str(
        text.lines()
            .rfind(|l| l.starts_with("data: "))
            .unwrap()
            .trim_start_matches("data: "),
    )
    .unwrap();
    assert_eq!(done["text"], "hello");
    assert_eq!(done["finish"], "stop");
    assert!(done["call"]["timing"]["first_token_ms"].is_u64());
    assert_eq!(done["call"]["usage"]["source"], "provider");
    assert_eq!(h.fake.body("chat")["stream_options"]["include_usage"], true);
    // Errors before the stream opens are ordinary HTTP errors.
    is(
        &h.post(
            "/v1/generate",
            &with(ask("FAKE_401"), json!({ "stream": true })),
        )
        .await,
        502,
        "provider_auth",
    );
    let slow = with(
        ask("FAKE_HANG"),
        json!({ "stream": true, "deadline_ms": 150 }),
    );
    let text = stream_text(&h, &slow).await;
    assert!(
        text.contains("event: error") && text.contains("deadline"),
        "{text}"
    );
}

#[tokio::test]
async fn a_caller_that_leaves_cancels_the_provider_call_and_pays_the_worst_case() {
    for stream in [false, true] {
        let h = Harness::new().await;
        let body = with(ask("FAKE_HANG"), json!({ "stream": stream }));
        let request = h
            .client
            .post(format!("{}/v1/generate", h.url))
            .bearer_auth(TOKEN);
        let send = tokio::spawn(request.json(&body).send());
        if stream {
            let mut response = send.await.unwrap().unwrap();
            response.chunk().await.unwrap();
            drop(response);
        } else {
            until(|| h.fake.count("chat") == 1).await;
            send.abort();
        }
        until(|| h.fake.cancelled.load(Ordering::SeqCst) == 1).await;
        until(|| h.money().1.len() == 1).await;
        let (reserved, settled, _) = h.money();
        assert_eq!(reserved, settled, "stream={stream}");
    }
}

#[tokio::test]
async fn embeddings_keep_order_and_check_dimensions() {
    let h = Harness::new().await;
    let body = json!({
        "request_id": "e", "purpose": "live", "budget": "trial", "kind": "document",
        "texts": ["a", "abc", "ab"],
    });
    let (status, reply) = h.post("/v1/embed", &body).await;
    assert_eq!(status, 200, "{reply}");
    let firsts: Vec<f64> = reply["vectors"]
        .as_array()
        .unwrap()
        .iter()
        .map(|v| v[0].as_f64().unwrap())
        .collect();
    assert_eq!(firsts, [1.0, 3.0, 2.0]);
    assert_eq!(reply["dimensions"], 4);
    assert_eq!(reply["call"]["cost_nano"], 9 * 20);
    assert_eq!(h.fake.body("embeddings")["dimensions"], 4);
    let short = with(body, json!({ "texts": ["FAKE_SHORT_VECTOR"] }));
    is(&h.post("/v1/embed", &short).await, 502, "provider_error");
}

#[tokio::test]
async fn rerank_returns_millionths_in_input_order() {
    let h = Harness::new().await;
    let texts: Vec<String> = (1..=200).map(|n| "x".repeat(n)).collect();
    let body = json!({ "request_id": "r", "purpose": "live", "query": "q", "texts": texts });
    let (status, reply) = h.post("/v1/rerank", &body).await;
    assert_eq!(status, 200, "{reply}");
    assert_eq!(h.fake.count("rerank"), 1);
    let scores = reply["scores"].as_array().unwrap();
    assert_eq!(scores.len(), 200);
    assert_eq!(
        (scores[0].as_u64(), scores[199].as_u64()),
        (Some(1000), Some(200_000))
    );
    assert_eq!(reply["call"]["cost_nano"], 0);
    let many = with(body, json!({ "texts": vec!["a"; 201] }));
    is(&h.post("/v1/rerank", &many).await, 400, "bad_request");
}

#[tokio::test]
async fn the_stub_answers_every_job_and_follows_its_markers() {
    let h = Harness::new().await;
    let stub = |text: &str| on(ask(text), "stub");
    let (_, a) = h.post("/v1/generate", &stub("what is an pelorant")).await;
    let (_, b) = h.post("/v1/generate", &stub("what is an pelorant")).await;
    assert_eq!(a["text"], b["text"]);
    assert_eq!(a["call"]["cost_nano"], 0);
    let schema = json!({ "type": "object", "properties": { "verdict": { "enum": ["pass"] }, "n": { "type": "integer" } } });
    let (_, s) = h
        .post(
            "/v1/generate",
            &with(stub("judge"), json!({ "response_schema": schema })),
        )
        .await;
    let verdict: Value = serde_json::from_str(s["text"].as_str().unwrap()).unwrap();
    assert_eq!(verdict, json!({ "verdict": "pass", "n": 0 }));
    is(
        &h.post("/v1/generate", &stub("[[stub:rate_limit]]")).await,
        429,
        "rate_limited",
    );
    let (status, once) = h.post("/v1/generate", &stub("[[stub:rate_limit=1]]")).await;
    assert_eq!(
        (status, once["call"]["attempts"].as_array().unwrap().len()),
        (200, 2)
    );
    is(
        &h.post("/v1/generate", &stub("[[stub:server_error]]")).await,
        502,
        "provider_error",
    );
    let (_, n) = h.post("/v1/generate", &stub("[[stub:no_usage]]")).await;
    assert_eq!(n["call"]["usage"]["source"], "estimate");
    let late = with(stub("[[stub:delay_ms=500]]"), json!({ "deadline_ms": 50 }));
    is(&h.post("/v1/generate", &late).await, 504, "deadline");
    let broken = with(stub("[[stub:broken_stream]]"), json!({ "stream": true }));
    let text = stream_text(&h, &broken).await;
    assert!(
        text.contains("event: delta") && text.contains("event: error"),
        "{text}"
    );
    let embed = json!({
        "request_id": "e", "purpose": "eval", "connection": "stub", "kind": "query",
        "texts": ["red apple", "red apple pie", "diesel engine"],
    });
    let (_, e) = h.post("/v1/embed", &embed).await;
    let v: Vec<Vec<f64>> = serde_json::from_value(e["vectors"].clone()).unwrap();
    let dot = |a: &[f64], b: &[f64]| a.iter().zip(b).map(|(x, y)| x * y).sum::<f64>();
    assert_eq!(v[0].len(), 16);
    assert!(dot(&v[0], &v[1]) > dot(&v[0], &v[2]));
    let rerank = json!({
        "request_id": "r", "purpose": "eval", "connection": "stub",
        "query": "red apple", "texts": ["diesel", "a red apple"],
    });
    assert_eq!(
        h.post("/v1/rerank", &rerank).await.1["scores"],
        json!([0, 1_000_000])
    );
}

#[tokio::test]
async fn keys_request_text_and_provider_bodies_stay_out_of_logs_and_errors() {
    let h = Harness::new().await;
    let secret_text = "PRIVATE-QUESTION-MARKER";
    let mut replies = String::new();
    for marker in [
        "FAKE_400",
        "FAKE_401",
        "FAKE_500",
        "FAKE_GARBAGE",
        "FAKE_429_ALWAYS",
        "FAKE_REDIRECT",
    ] {
        let r = h
            .post("/v1/generate", &ask(&format!("{secret_text} {marker}")))
            .await;
        replies += &r.1.to_string();
    }
    for body in [
        with(ask("x"), json!({ "max_output_tokens": secret_text })),
        with(ask("x"), json!({ secret_text: 1 })),
    ] {
        replies += &h.post("/v1/generate", &body).await.1.to_string();
    }
    let logs = harness::logs();
    assert!(logs.contains("call_id"), "calls are logged");
    for secret in [KEY, secret_text, RAW_BODY] {
        assert!(!replies.contains(secret), "{secret} in a response");
        assert!(!logs.contains(secret), "{secret} in the logs");
    }
    let ledger = std::fs::read_to_string(h.dir.path().join("ledger.jsonl")).unwrap();
    assert!(!ledger.contains(secret_text) && !ledger.contains(KEY));
    let key = pelorant_models::adapters::Secret::new(KEY.into());
    assert_eq!(format!("{key:?}"), "");
}

#[tokio::test]
async fn a_local_server_is_reported_as_local_not_as_the_api_it_copies() {
    let h = Harness::new().await;
    let (status, body) = h.post("/v1/generate", &on(ask("hi"), "local-llama")).await;
    assert_eq!(status, 200, "{body}");
    assert_eq!(body["call"]["provider"], "local");
    let (_, listed) = h.get("/v1/connections").await;
    assert_eq!(listed["connections"]["local-llama"]["provider"], "local");
    assert_eq!(listed["connections"]["local-llama"]["adapter"], "openai");
}

/// What a caller can observe, leaving out who answered and what it cost.
async fn suite(h: &Harness) -> Vec<Value> {
    let requests = [
        ask("hi"),
        with(
            ask("hi"),
            json!({ "response_schema": { "type": "object" } }),
        ),
        with(ask("hi"), json!({ "temperature_milli": 200 })),
        with(
            ask("hi"),
            json!({ "temperature_milli": 200, "reasoning": "low" }),
        ),
        ask("FAKE_REFUSE"),
        ask("FAKE_429_ONCE"),
        ask("FAKE_500"),
        ask("FAKE_401"),
        ask("FAKE_400"),
        ask("FAKE_CONTEXT"),
        with(ask("FAKE_HANG"), json!({ "deadline_ms": 150 })),
    ];
    let mut seen = Vec::new();
    for request in requests {
        let (status, body) = h.post("/v1/generate", &request).await;
        let call = if status == 200 {
            &body["call"]
        } else {
            &body["error"]["call"]
        };
        let outcomes: Vec<Value> = call["attempts"]
            .as_array()
            .map(|a| a.iter().map(|x| x["outcome"].clone()).collect())
            .unwrap_or_default();
        seen.push(json!([
            status,
            body["error"]["code"],
            body["text"],
            body["finish"],
            outcomes
        ]));
    }
    let streamed = stream_text(h, &with(ask("hi"), json!({ "stream": true }))).await;
    let deltas: Vec<&str> = streamed
        .lines()
        .filter(|l| l.starts_with("event: ") || l.starts_with("data: {\"text\""))
        .collect();
    seen.push(json!(deltas));
    let embed = json!({
        "request_id": "e", "purpose": "live", "budget": "trial", "kind": "query",
        "texts": ["a", "abc"],
    });
    let (status, body) = h.post("/v1/embed", &embed).await;
    seen.push(json!([status, body["vectors"]]));
    seen
}

#[tokio::test]
async fn the_same_requests_behave_the_same_on_a_hosted_and_a_local_connection() {
    let hosted = Harness::new().await;
    // Only settings differ: which connection does each job. Paid calls stay off.
    let local = Harness::configured(
        false,
        |_| {},
        |c| {
            c.replace("answer = \"luna\"", "answer = \"twin\"")
                .replace("embed = \"emb\"", "embed = \"twin-emb\"")
        },
    )
    .await;
    assert_eq!(suite(&hosted).await, suite(&local).await);
    assert_eq!(local.fake.body("chat")["model"], "twin");
    assert!(local.get("/v1/spend").await.1["spent"] == 0);
    assert!(hosted.get("/v1/spend").await.1["spent"].as_u64() > Some(0));
}

#[test]
fn the_token_may_come_from_a_file_and_bad_setups_stop_startup() {
    let dir = tempfile::TempDir::new().unwrap();
    let file = dir.path().join("models_token");
    let empty = dir.path().join("empty");
    std::fs::write(&file, "  from-a-file-SECRET\n").unwrap();
    std::fs::write(&empty, " \n").unwrap();
    let start = |pairs: &[(&str, &str)]| {
        let env = pairs
            .iter()
            .map(|(k, v)| ((*k).into(), (*v).into()))
            .collect();
        pelorant_models::service::App::new(&harness::config("http://127.0.0.1:1"), env)
    };
    let path = file.to_str().unwrap();
    let app = start(&[("MODELS_TOKEN_FILE", path)]).unwrap();
    assert_eq!(app.token.expose(), "from-a-file-SECRET");
    let both: &[_] = &[("MODELS_TOKEN", "env-SECRET"), ("MODELS_TOKEN_FILE", path)];
    for (env, expected) in [
        (both, "not both"),
        (&[("MODELS_TOKEN_FILE", "/no/such/file")], "cannot read"),
        (&[("MODELS_TOKEN_FILE", empty.to_str().unwrap())], "empty"),
        (&[("MODELS_TOKEN", "")], "empty"),
        (&[], "must be set"),
    ] {
        let message = start(env).err().unwrap();
        assert!(
            message.contains(expected) && !message.contains("SECRET"),
            "{message}"
        );
    }
}
