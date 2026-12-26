//! A local server that imitates OpenAI (chat, embeddings, files, batches) and TEI.
//! Words such as `FAKE_HANG` in the request text choose its behaviour.

use std::convert::Infallible;
use std::path::PathBuf;
use std::sync::atomic::{AtomicUsize, Ordering};
use std::sync::{Arc, Mutex};
use std::time::Duration;

use axum::Router;
use axum::body::{Body, Bytes};
use axum::extract::{Path, State};
use axum::http::{HeaderMap, StatusCode, header};
use axum::response::{IntoResponse, Response};
use axum::routing::{get, post};
use futures_util::{StreamExt, stream};
use serde_json::{Value, json};

pub const RAW_BODY: &str = "RAW-PROVIDER-BODY-MARKER";
/// How long a rerank whose query says `FAKE_SLOW` takes.
pub const SLOW_MS: u64 = 400;

#[derive(Default)]
pub struct Recorded {
    /// Method path and JSON body of every request.
    pub requests: Vec<(String, Value)>,
    pub authorisations: Vec<String>,
    pub files: Vec<String>,
    /// Metadata marker of each batch.
    pub batches: Vec<String>,
    pub batch_create_fails: bool,
    pub batch_hidden: bool,
    pub batch_status: &'static str,
    /// A status to refuse batch creation with.
    pub batch_create_status: Option<u16>,
    /// The ledger as it was when a chat request arrived.
    pub ledger_seen: Option<String>,
    pub ledger_path: Option<PathBuf>,
}

#[derive(Default)]
pub struct Fake {
    pub state: Mutex<Recorded>,
    pub cancelled: AtomicUsize,
    limited: AtomicUsize,
    ranking: AtomicUsize,
    /// The most reranks that were ever being worked on at once.
    pub most_ranking: AtomicUsize,
}

impl Fake {
    pub fn count(&self, path: &str) -> usize {
        let s = self.state.lock().unwrap();
        s.requests.iter().filter(|r| r.0 == path).count()
    }
    pub fn body(&self, path: &str) -> Value {
        let s = self.state.lock().unwrap();
        s.requests.iter().rfind(|r| r.0 == path).unwrap().1.clone()
    }
    fn log(&self, path: &str, body: Value, headers: &HeaderMap) {
        let mut s = self.state.lock().unwrap();
        s.requests.push((path.to_owned(), body));
        let auth = headers.get("authorization").and_then(|v| v.to_str().ok());
        s.authorisations.push(auth.unwrap_or_default().to_owned());
    }
}

type S = State<Arc<Fake>>;

/// Counts a request whose caller went away before it was answered.
struct Watch(Arc<Fake>);
impl Drop for Watch {
    fn drop(&mut self) {
        self.0.cancelled.fetch_add(1, Ordering::SeqCst);
    }
}

pub async fn start() -> (Arc<Fake>, String) {
    let fake = Arc::new(Fake::default());
    fake.state.lock().unwrap().batch_status = "completed";
    let app = Router::new()
        .route("/v1/chat/completions", post(chat))
        .route("/v1/embeddings", post(embeddings))
        .route("/rerank", post(rerank))
        .route("/v1/files", post(upload))
        .route("/v1/files/{id}/content", get(content))
        .route("/v1/batches", post(create).get(list))
        .route("/v1/batches/{id}", get(retrieve))
        .with_state(fake.clone());
    let listener = tokio::net::TcpListener::bind("127.0.0.1:0").await.unwrap();
    let url = format!("http://{}", listener.local_addr().unwrap());
    tokio::spawn(async move { axum::serve(listener, app).await.unwrap() });
    (fake, url)
}

fn error(status: u16, code: &str) -> Response {
    let body = json!({ "error": { "code": code, "message": RAW_BODY } });
    (StatusCode::from_u16(status).unwrap(), axum::Json(body)).into_response()
}

fn usage() -> Value {
    json!({
        "prompt_tokens": 40,
        "completion_tokens": 10,
        "prompt_tokens_details": { "cached_tokens": 10, "cache_write_tokens": 4 },
        "completion_tokens_details": { "reasoning_tokens": 6 },
    })
}

fn completion(text: &str, with_usage: bool) -> Value {
    let mut body = json!({
        "model": "gpt-6-luna-reported",
        "choices": [{ "message": { "content": "hello there" }, "finish_reason": "stop" }],
    });
    if text.contains("FAKE_REFUSE") {
        body["choices"][0]["message"] = json!({ "refusal": "no" });
    }
    if with_usage {
        body["usage"] = usage();
    }
    if text.contains("FAKE_HUGEUSAGE") {
        body["usage"] = json!({ "prompt_tokens": 9000, "completion_tokens": 900 });
    }
    body
}

async fn chat(State(fake): S, headers: HeaderMap, axum::Json(body): axum::Json<Value>) -> Response {
    fake.log("chat", body.clone(), &headers);
    {
        let mut s = fake.state.lock().unwrap();
        s.ledger_seen = s
            .ledger_path
            .as_ref()
            .and_then(|p| std::fs::read_to_string(p).ok());
    }
    let text = body["messages"].to_string();
    let with_usage = !text.contains("FAKE_NOUSAGE");
    if text.contains("FAKE_429_ALWAYS") {
        return error(429, "rate_limit_exceeded");
    }
    if text.contains("FAKE_429_ONCE") && fake.limited.fetch_add(1, Ordering::SeqCst) == 0 {
        return (
            [(header::RETRY_AFTER, "0")],
            error(429, "rate_limit_exceeded"),
        )
            .into_response();
    }
    if text.contains("FAKE_ONCE_500") && fake.limited.fetch_add(1, Ordering::SeqCst) == 0 {
        return error(500, "nope");
    }
    if text.contains("FAKE_429_LONG") {
        return (
            [(header::RETRY_AFTER, "3600")],
            error(429, "rate_limit_exceeded"),
        )
            .into_response();
    }
    let statuses = [400, 401, 403, 404, 408, 409, 413, 422, 500, 503];
    for (marker, status) in statuses.map(|s| (format!("FAKE_{s}"), s)) {
        if text.contains(&marker) {
            return error(status, "nope");
        }
    }
    if text.contains("FAKE_CONTEXT") {
        return error(400, "context_length_exceeded");
    }
    if text.contains("FAKE_REDIRECT") {
        return (
            StatusCode::TEMPORARY_REDIRECT,
            [(header::LOCATION, "/v1/embeddings")],
        )
            .into_response();
    }
    if text.contains("FAKE_GARBAGE") {
        return RAW_BODY.into_response();
    }
    if body["stream"] != json!(true) {
        if text.contains("FAKE_HANG") {
            let _watch = Watch(fake.clone());
            tokio::time::sleep(Duration::from_secs(30)).await;
        }
        return axum::Json(completion(&text, with_usage)).into_response();
    }
    let chunk = |v: Value| format!("data: {v}\n\n");
    let delta =
        |t: &str| chunk(json!({ "model": "m", "choices": [{ "delta": { "content": t } }] }));
    let mut events = vec![delta("hel"), delta("lo")];
    let hang = text.contains("FAKE_HANG");
    let broken = text.contains("FAKE_BROKEN");
    if !hang && !broken {
        events.push(chunk(
            json!({ "choices": [{ "delta": {}, "finish_reason": "stop" }] }),
        ));
        if with_usage {
            events.push(chunk(json!({ "choices": [], "usage": usage() })));
        }
        events.push("data: [DONE]\n\n".to_owned());
    }
    let watch = hang.then(|| Watch(fake.clone()));
    let tail = stream::once(async move {
        if let Some(_watch) = watch {
            tokio::time::sleep(Duration::from_secs(30)).await;
        }
        String::new()
    });
    let all = stream::iter(events).chain(tail).map(Ok::<_, Infallible>);
    (
        [(header::CONTENT_TYPE, "text/event-stream")],
        Body::from_stream(all),
    )
        .into_response()
}

async fn embeddings(
    State(fake): S,
    headers: HeaderMap,
    axum::Json(body): axum::Json<Value>,
) -> Response {
    fake.log("embeddings", body.clone(), &headers);
    let inputs = body["input"].as_array().unwrap();
    let text = body["input"].to_string();
    let width = if text.contains("FAKE_SHORT_VECTOR") {
        3
    } else {
        4
    };
    // Returned in reverse to prove that the order comes from `index`.
    let data: Vec<Value> = (0..inputs.len())
        .rev()
        .map(|i| {
            let mut v = vec![0.0; width];
            v[0] = inputs[i].as_str().unwrap().len() as f64;
            json!({ "index": i, "embedding": v })
        })
        .collect();
    let tokens = 3 * inputs.len();
    axum::Json(json!({ "model": "emb", "data": data, "usage": { "prompt_tokens": tokens } }))
        .into_response()
}

/// Behaves like text-embeddings-inference 1.10.1 run with `--auto-truncate true`: long input
/// is cut silently unless the request says `"truncate": false`.
async fn rerank(
    State(fake): S,
    headers: HeaderMap,
    axum::Json(body): axum::Json<Value>,
) -> Response {
    fake.log("rerank", body.clone(), &headers);
    // Like the real server, this goes on working after whoever asked has hung up.
    if body["query"].as_str().unwrap().contains("FAKE_SLOW") {
        let busy = fake.clone();
        let work = tokio::spawn(async move {
            let now = busy.ranking.fetch_add(1, Ordering::SeqCst) + 1;
            busy.most_ranking.fetch_max(now, Ordering::SeqCst);
            tokio::time::sleep(Duration::from_millis(SLOW_MS)).await;
            busy.ranking.fetch_sub(1, Ordering::SeqCst);
        });
        work.await.unwrap();
    }
    let texts: Vec<&str> = body["texts"]
        .as_array()
        .unwrap()
        .iter()
        .map(|t| t.as_str().unwrap())
        .collect();
    if texts.len() > 200 {
        return (StatusCode::PAYLOAD_TOO_LARGE, "too many texts").into_response();
    }
    let query = body["query"].as_str().unwrap().split_whitespace().count();
    let longest = texts
        .iter()
        .map(|t| t.split_whitespace().count())
        .max()
        .unwrap_or(0)
        + query;
    if longest >= 512 && body["truncate"] == json!(false) {
        let error = format!(
            "Input validation error: `inputs` must have less than 512 tokens. Given: {longest}"
        );
        let reply = json!({ "error": error, "error_type": "Validation" });
        return (StatusCode::UNPROCESSABLE_ENTITY, axum::Json(reply)).into_response();
    }
    let mut ranks: Vec<(usize, f64)> = texts
        .iter()
        .enumerate()
        .map(|(i, t)| (i, t.len().min(1000) as f64 / 1000.0))
        .collect();
    ranks.sort_by(|a, b| b.1.total_cmp(&a.1));
    let ranks: Vec<Value> = ranks
        .into_iter()
        .map(|(i, s)| json!({ "index": i, "score": s }))
        .collect();
    axum::Json(ranks).into_response()
}

async fn upload(State(fake): S, headers: HeaderMap, body: Bytes) -> Response {
    let text = String::from_utf8_lossy(&body).into_owned();
    fake.log("upload", Value::Null, &headers);
    let mut s = fake.state.lock().unwrap();
    let lines: Vec<&str> = text.lines().filter(|l| l.starts_with('{')).collect();
    s.files.push(lines.join("\n"));
    axum::Json(json!({ "id": format!("file-{}", s.files.len() - 1) })).into_response()
}

async fn create(
    State(fake): S,
    headers: HeaderMap,
    axum::Json(body): axum::Json<Value>,
) -> Response {
    fake.log("batch_create", body.clone(), &headers);
    let mut s = fake.state.lock().unwrap();
    if let Some(status) = s.batch_create_status {
        return error(status, "refused");
    }
    s.batches.push(
        body["metadata"]["pelorant_batch"]
            .as_str()
            .unwrap()
            .to_owned(),
    );
    if s.batch_create_fails {
        return error(500, "lost");
    }
    axum::Json(json!({ "id": format!("batch-{}", s.batches.len() - 1), "status": "validating" }))
        .into_response()
}

fn batch_object(s: &Recorded, i: usize) -> Value {
    let mut batch = json!({
        "id": format!("batch-{i}"),
        "status": s.batch_status,
        "metadata": { "pelorant_batch": s.batches[i] },
    });
    // A batch that failed validation has no result files.
    if s.batch_status != "failed" {
        batch["output_file_id"] = json!(format!("out-{i}"));
        batch["error_file_id"] = json!(format!("err-{i}"));
    }
    batch
}

async fn list(State(fake): S, headers: HeaderMap) -> Response {
    fake.log("batch_list", Value::Null, &headers);
    let s = fake.state.lock().unwrap();
    let shown = if s.batch_hidden { 0 } else { s.batches.len() };
    let data: Vec<Value> = (0..shown).map(|i| batch_object(&s, i)).collect();
    axum::Json(json!({ "data": data, "has_more": false })).into_response()
}

async fn retrieve(State(fake): S, Path(id): Path<String>) -> Response {
    let s = fake.state.lock().unwrap();
    let i: usize = id.trim_start_matches("batch-").parse().unwrap();
    axum::Json(batch_object(&s, i)).into_response()
}

/// Answers every uploaded line, last first. Words in an item choose its fate:
/// `FAKE_ITEM_429` or `_500` (that status), `_EXPIRED` (listed in the error file),
/// `_MISSING` (not listed) and `_GARBLED` (a success that cannot be read).
async fn content(State(fake): S, Path(id): Path<String>) -> Response {
    let s = fake.state.lock().unwrap();
    let (kind, i) = id.split_once('-').unwrap();
    let errors = kind == "err";
    let out: Vec<String> = s.files[i.parse::<usize>().unwrap()]
        .lines()
        .rev()
        .filter_map(|line| {
            let line: Value = serde_json::from_str(line).unwrap();
            let text = line["body"]["messages"].to_string();
            let has = |m: &str| text.contains(&format!("FAKE_ITEM_{m}"));
            let status = [429, 500].into_iter().find(|s| has(&s.to_string()));
            if has("MISSING") || errors != (status.is_some() || has("EXPIRED")) {
                return None;
            }
            let entry = if has("EXPIRED") {
                json!({ "response": null, "error": { "code": "batch_expired" } })
            } else if has("GARBLED") {
                json!({ "response": { "status_code": 200, "body": RAW_BODY } })
            } else {
                let body = completion(&text, true);
                json!({ "response": { "status_code": status.unwrap_or(200), "body": body } })
            };
            let mut entry = entry;
            entry["custom_id"] = line["custom_id"].clone();
            Some(entry.to_string())
        })
        .collect();
    out.join("\n").into_response()
}
