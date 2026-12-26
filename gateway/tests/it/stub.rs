//! A stand-in model layer speaking `contracts/model-layer.md`, scripted per test.

use std::sync::atomic::{AtomicUsize, Ordering};
use std::sync::{Arc, Mutex};
use std::time::Duration;

use axum::body::{Body, Bytes};
use axum::extract::State;
use axum::http::StatusCode;
use axum::response::{IntoResponse, Response};
use axum::routing::{get, post};
use axum::{Json, Router};
use serde_json::{Value, json};
use tokio::sync::{Notify, mpsc};

pub const DIMENSIONS: usize = 16;

/// One step of a scripted answer stream.
#[derive(Clone)]
pub enum Step {
    Delta(String),
    /// Waits until the test calls `resume`.
    Pause,
    Sleep(u64),
    Done(&'static str),
    Error(&'static str),
    /// The connection just ends.
    Cut,
}

#[derive(Clone)]
pub struct Script {
    pub steps: Vec<Step>,
    pub embed_delay_ms: u64,
    pub embed_error: Option<&'static str>,
    /// Vectors one number short of the index's.
    pub embed_short: bool,
    pub rerank_delay_ms: u64,
    pub rerank_error: Option<&'static str>,
    /// How long the model layer says the call waited for its turn.
    pub rerank_queued_ms: u64,
    /// The deadline passes while the call still waits, so nothing is ever sent.
    pub rerank_never_gets_a_turn: bool,
    /// Score by a word found in the passage; others get `rerank_default`.
    pub rerank_scores: Vec<(&'static str, u32)>,
    pub rerank_default: u32,
    pub generate_error: Option<&'static str>,
    /// The provider and model a reply claims, when they aren't the release's.
    pub embed_reports: Option<(&'static str, &'static str)>,
    pub rerank_reports: Option<(&'static str, &'static str)>,
    /// `provider`, or `estimate` as the model layer says when the provider never counted.
    pub usage_source: &'static str,
}

impl Default for Script {
    fn default() -> Self {
        Self {
            steps: answer(&["18 weeks ", "[1].", "\n\nIt applies to all staff [1]."]),
            embed_delay_ms: 0,
            embed_error: None,
            embed_short: false,
            rerank_delay_ms: 0,
            rerank_error: None,
            rerank_queued_ms: 0,
            rerank_never_gets_a_turn: false,
            rerank_scores: Vec::new(),
            rerank_default: 900_000,
            generate_error: None,
            embed_reports: None,
            rerank_reports: None,
            usage_source: "provider",
        }
    }
}

pub fn answer(parts: &[&str]) -> Vec<Step> {
    let mut steps: Vec<Step> = parts.iter().map(|p| Step::Delta((*p).to_owned())).collect();
    steps.push(Step::Done("stop"));
    steps
}

#[derive(Default)]
pub struct Stub {
    pub script: Mutex<Script>,
    pub resume: Notify,
    pub paused: Notify,
    /// Bodies of every generate request.
    pub prompts: Mutex<Vec<Value>>,
    pub searches: AtomicUsize,
    /// The job, purpose and budget of every call, as they arrived.
    pub billed: Mutex<Vec<(&'static str, String, String)>>,
    /// Set when the gateway dropped an answer stream before it finished.
    pub cancelled: Notify,
}

pub fn vector(text: &str) -> Vec<f32> {
    let mut v = vec![0.05f32; DIMENSIONS];
    for word in text
        .split(|c: char| !c.is_alphanumeric())
        .filter(|w| !w.is_empty())
    {
        let hash = word
            .to_lowercase()
            .bytes()
            .fold(7u64, |h, b| h.wrapping_mul(31).wrapping_add(u64::from(b)));
        v[(hash % DIMENSIONS as u64) as usize] += 1.0;
    }
    v
}

fn call(job: &str, script: &Script, reports: Option<(&str, &str)>) -> Value {
    let (provider, model) = reports.map_or_else(
        || ("stub", format!("stub-{job}")),
        |(provider, model)| (provider, model.to_owned()),
    );
    json!({
        "call_id": uuid::Uuid::now_v7(), "provider": provider, "model": model,
        "model_reported": format!("stub-{job}"), "family": "stub", "pinned": true, "hosted": false,
        "usage": { "input": 11, "cached_input": 0, "cache_write": 0, "output": 7, "reasoning": 0, "source": script.usage_source },
        "cost_nano": 0, "attempts": [{ "started_at": "2026-12-25T00:00:00Z", "ms": 1, "outcome": "ok" }],
        "timing": { "queued_ms": 0, "total_ms": 1 },
    })
}

fn error(code: &str) -> Response {
    let body = json!({ "error": { "code": code, "message": "scripted", "retryable": false } });
    (StatusCode::BAD_GATEWAY, Json(body)).into_response()
}

impl Stub {
    pub fn set(&self, script: Script) {
        *self.script.lock().unwrap() = script;
    }
    fn now(&self) -> Script {
        self.script.lock().unwrap().clone()
    }

    pub async fn serve(self: &Arc<Self>) -> String {
        let router = Router::new()
            .route("/healthz", get(|| async { "ok" }))
            .route("/v1/embed", post(embed))
            .route("/v1/rerank", post(rerank))
            .route("/v1/generate", post(generate))
            .with_state(self.clone());
        let listener = tokio::net::TcpListener::bind("127.0.0.1:0").await.unwrap();
        let address = listener.local_addr().unwrap();
        tokio::spawn(async move { axum::serve(listener, router).await.unwrap() });
        format!("http://{address}")
    }
}

impl Stub {
    fn bill(&self, job: &'static str, body: &Value) {
        let field = |name: &str| body[name].as_str().unwrap().to_owned();
        let billed = (job, field("purpose"), field("budget"));
        self.billed.lock().unwrap().push(billed);
    }
}

async fn embed(State(stub): State<Arc<Stub>>, Json(body): Json<Value>) -> Response {
    stub.bill("embed", &body);
    let script = stub.now();
    stub.searches.fetch_add(1, Ordering::SeqCst);
    tokio::time::sleep(Duration::from_millis(script.embed_delay_ms)).await;
    if let Some(code) = script.embed_error {
        return error(code);
    }
    let vectors: Vec<Vec<f32>> = body["texts"]
        .as_array()
        .unwrap()
        .iter()
        .map(|t| vector(t.as_str().unwrap()))
        .map(|mut v| {
            v.truncate(DIMENSIONS - usize::from(script.embed_short));
            v
        })
        .collect();
    Json(json!({ "vectors": vectors, "dimensions": DIMENSIONS, "call": call("embed", &script, script.embed_reports) }))
        .into_response()
}

async fn rerank(State(stub): State<Arc<Stub>>, Json(body): Json<Value>) -> Response {
    stub.bill("rerank", &body);
    let script = stub.now();
    tokio::time::sleep(Duration::from_millis(script.rerank_delay_ms)).await;
    if script.rerank_never_gets_a_turn {
        let mut unsent = call("rerank", &script, None);
        unsent["attempts"] = json!([]);
        unsent["usage"]["source"] = "estimate".into();
        unsent["timing"]["queued_ms"] = script.rerank_queued_ms.into();
        let error = json!({ "code": "deadline", "message": "scripted", "retryable": false, "call": unsent });
        return (StatusCode::GATEWAY_TIMEOUT, Json(json!({ "error": error }))).into_response();
    }
    if let Some(code) = script.rerank_error {
        return error(code);
    }
    let scores: Vec<u32> = body["texts"]
        .as_array()
        .unwrap()
        .iter()
        .map(|t| {
            let text = t.as_str().unwrap();
            let found = script.rerank_scores.iter().find(|(w, _)| text.contains(w));
            found.map_or(script.rerank_default, |f| f.1)
        })
        .collect();
    let mut made = call("rerank", &script, script.rerank_reports);
    made["timing"]["queued_ms"] = script.rerank_queued_ms.into();
    Json(json!({ "scores": scores, "call": made })).into_response()
}

fn event(name: &str, data: Value) -> Bytes {
    Bytes::from(format!("event: {name}\ndata: {data}\n\n"))
}

async fn generate(State(stub): State<Arc<Stub>>, Json(body): Json<Value>) -> Response {
    let script = stub.now();
    stub.bill("answer", &body);
    stub.prompts.lock().unwrap().push(body);
    if let Some(code) = script.generate_error {
        return error(code);
    }
    let (sender, receiver) = mpsc::channel::<Bytes>(8);
    let done = call("answer", &script, None);
    tokio::spawn(async move {
        let _ = sender
            .send(event("start", json!({ "call_id": "stub" })))
            .await;
        for step in script.steps {
            let bytes = match step {
                Step::Delta(text) => event("delta", json!({ "text": text })),
                Step::Done(finish) => event(
                    "done",
                    json!({ "text": "", "finish": finish, "call": done.clone() }),
                ),
                Step::Error(code) => event(
                    "error",
                    json!({ "error": { "code": code, "message": "scripted", "retryable": false } }),
                ),
                Step::Cut => return,
                Step::Pause => {
                    stub.paused.notify_one();
                    tokio::select! {
                        () = stub.resume.notified() => continue,
                        () = sender.closed() => { stub.cancelled.notify_one(); return; }
                    }
                }
                Step::Sleep(ms) => {
                    tokio::select! {
                        () = tokio::time::sleep(Duration::from_millis(ms)) => continue,
                        () = sender.closed() => { stub.cancelled.notify_one(); return; }
                    }
                }
            };
            // Split every event in two, so the reader must join chunks.
            let half = bytes.len() / 2;
            for piece in [bytes.slice(..half), bytes.slice(half..)] {
                if sender.send(piece).await.is_err() {
                    stub.cancelled.notify_one();
                    return;
                }
            }
        }
    });
    let stream = futures_util::stream::unfold(receiver, |mut r| async move {
        let bytes = r.recv().await?;
        Some((Ok::<_, std::convert::Infallible>(bytes), r))
    });
    Response::builder()
        .header("content-type", "text/event-stream")
        .body(Body::from_stream(stream))
        .unwrap()
}
