//! Calls to the model layer (`contracts/model-layer.md`). Callers name a job, never a provider.
//! Dropping any of these futures or streams closes the connection, which cancels the call.

use std::time::Duration;

use futures_util::StreamExt;
use futures_util::stream::BoxStream;
use serde::Deserialize;
use serde_json::{Value, json};

use crate::trace::CallRecord;

#[derive(Deserialize)]
struct Usage {
    input: u64,
    cached_input: u64,
    output: u64,
    reasoning: u64,
    source: String,
}

#[derive(Deserialize)]
struct Timing {
    #[serde(default)]
    queued_ms: u64,
    total_ms: u64,
}

#[derive(Deserialize)]
pub struct Call {
    pub call_id: String,
    pub provider: String,
    pub model: String,
    pub model_reported: Option<String>,
    pub pinned: bool,
    usage: Usage,
    pub cost_nano: u64,
    attempts: Vec<Value>,
    timing: Timing,
}

impl Call {
    pub fn record(&self, job: &'static str) -> CallRecord {
        CallRecord {
            call_id: self.call_id.clone(),
            job,
            provider: self.provider.clone(),
            model: self.model.clone(),
            model_reported: self.model_reported.clone(),
            input_tokens: self.usage.input,
            cached_tokens: self.usage.cached_input,
            output_tokens: self.usage.output,
            reasoning_tokens: self.usage.reasoning,
            usage_source: self.usage.source.clone(),
            cost_nano: self.cost_nano,
            attempts: self.attempts.len() as u64,
            total_ms: self.timing.total_ms,
            queued_ms: self.timing.queued_ms,
        }
    }

    /// How long it waited for a turn before anything was sent.
    pub fn waited_ms(&self) -> u64 {
        self.timing.queued_ms
    }

    /// Whether anything was sent. A request that gave up in the queue has a call with no attempt.
    pub fn sent(&self) -> bool {
        !self.attempts.is_empty()
    }

    /// The provider never gave a count; the figures are the model layer's guess.
    pub fn estimated(&self) -> bool {
        self.usage.source != "provider"
    }

    /// Whether this is the model the release pins. A revision may be part of the model name.
    pub fn is(&self, provider: &str, model: &str, revision: &str) -> bool {
        self.provider == provider
            && (self.model == model
                || self
                    .model
                    .strip_prefix(model)
                    .and_then(|r| r.strip_prefix('@'))
                    .is_some_and(|r| {
                        !r.is_empty() && (revision.starts_with(r) || r.starts_with(revision))
                    }))
    }
}

#[derive(Default)]
pub struct ModelError {
    /// The model layer's error code, or `unreachable`, or `bad_reply`.
    pub code: String,
    pub call: Option<Box<Call>>,
    /// The request may have reached a provider and nothing said what it used.
    pub unreported: bool,
}

impl ModelError {
    /// The reply was lost or unreadable, so what the call did is unknown.
    fn new(code: &str) -> Self {
        Self {
            code: code.to_owned(),
            call: None,
            unreported: true,
        }
    }
}

#[derive(Deserialize)]
struct ErrorBody {
    error: ErrorDetail,
}

#[derive(Deserialize)]
struct ErrorDetail {
    code: String,
    call: Option<Box<Call>>,
}

impl From<ErrorBody> for ModelError {
    fn from(b: ErrorBody) -> Self {
        Self {
            code: b.error.code,
            call: b.error.call,
            // The layer attaches `call` whenever it tried a provider, so without one it
            // refused before sending anything.
            unreported: false,
        }
    }
}

/// The fields every request carries.
pub struct Ask<'a> {
    pub request_id: &'a str,
    /// `live` or `eval`, so eval spending can be told apart.
    pub purpose: &'static str,
    pub org_id: &'a str,
    pub release_id: &'a str,
    pub local_only: bool,
    pub budget: &'a str,
    pub deadline: Duration,
}

impl Ask<'_> {
    fn body(&self, mut own: Value) -> Value {
        let shared = json!({
            "request_id": self.request_id, "purpose": self.purpose, "budget": self.budget,
            "org_id": self.org_id, "release_id": self.release_id, "local_only": self.local_only,
            "deadline_ms": u64::try_from(self.deadline.as_millis()).unwrap_or(u64::MAX),
        });
        if let (Value::Object(own), Value::Object(shared)) = (&mut own, shared) {
            own.extend(shared);
        }
        own
    }
}

pub enum Generated {
    Delta(String),
    Done { finish: String, call: Box<Call> },
}

pub struct ModelClient {
    base: String,
    token: String,
    http: reqwest::Client,
}

impl ModelClient {
    pub fn new(base: &str, token: &str) -> Result<Self, String> {
        Ok(Self {
            base: base.trim_end_matches('/').to_owned(),
            token: token.to_owned(),
            http: reqwest::Client::builder()
                .build()
                .map_err(|_| "cannot set up the model client".to_owned())?,
        })
    }

    pub async fn healthy(&self) -> bool {
        let get = self.http.get(format!("{}/healthz", self.base));
        matches!(get.timeout(Duration::from_secs(2)).send().await, Ok(r) if r.status().is_success())
    }

    async fn send(&self, path: &str, body: &Value) -> Result<reqwest::Response, ModelError> {
        let response = self
            .http
            .post(format!("{}{path}", self.base))
            .bearer_auth(&self.token)
            .json(body)
            .send()
            .await
            .map_err(|e| ModelError {
                // A connection never made sent nothing.
                unreported: !e.is_connect(),
                ..ModelError::new("unreachable")
            })?;
        if response.status().is_success() {
            return Ok(response);
        }
        Err(response
            .json::<ErrorBody>()
            .await
            .map_or_else(|_| ModelError::new("bad_reply"), ModelError::from))
    }

    pub async fn embed(&self, ask: &Ask<'_>, text: &str) -> Result<(Vec<f32>, Call), ModelError> {
        #[derive(Deserialize)]
        struct Reply {
            vectors: Vec<Vec<f32>>,
            call: Call,
        }
        let body = ask.body(json!({ "texts": [text], "kind": "query" }));
        let reply: Reply = self.json("/v1/embed", &body).await?;
        match reply.vectors.into_iter().next() {
            Some(vector) => Ok((vector, reply.call)),
            None => Err(ModelError::new("bad_reply")),
        }
    }

    /// One score per text, in input order, in millionths.
    pub async fn rerank(
        &self,
        ask: &Ask<'_>,
        query: &str,
        texts: &[&str],
    ) -> Result<(Vec<u32>, Call), ModelError> {
        #[derive(Deserialize)]
        struct Reply {
            scores: Vec<u32>,
            call: Call,
        }
        let body = ask.body(json!({ "query": query, "texts": texts }));
        let reply: Reply = self.json("/v1/rerank", &body).await?;
        if reply.scores.len() != texts.len() {
            return Err(ModelError::new("bad_reply"));
        }
        Ok((reply.scores, reply.call))
    }

    async fn json<T: for<'de> Deserialize<'de>>(
        &self,
        path: &str,
        body: &Value,
    ) -> Result<T, ModelError> {
        let response = self.send(path, body).await?;
        response
            .json()
            .await
            .map_err(|_| ModelError::new("bad_reply"))
    }

    /// `own` holds `messages`, `max_output_tokens`, `reasoning` and optionally temperature.
    pub async fn generate(
        &self,
        ask: &Ask<'_>,
        mut own: Value,
    ) -> Result<BoxStream<'static, Result<Generated, ModelError>>, ModelError> {
        if let Value::Object(map) = &mut own {
            map.insert("job".to_owned(), "answer".into());
            map.insert("stream".to_owned(), true.into());
        }
        let response = self.send("/v1/generate", &ask.body(own)).await?;
        let bytes = response.bytes_stream().boxed();
        let state = (bytes, Vec::<u8>::new(), false);
        Ok(
            futures_util::stream::unfold(state, |(mut bytes, mut buffer, ended)| async move {
                if ended {
                    return None;
                }
                loop {
                    // Events end at a blank line; a chunk may split one anywhere, even inside a character.
                    if let Some(end) = buffer.windows(2).position(|w| w == b"\n\n") {
                        let event: Vec<u8> = buffer.drain(..end + 2).collect();
                        let Some(item) = parse_event(&String::from_utf8_lossy(&event)) else {
                            continue;
                        };
                        let ended = !matches!(item, Ok(Generated::Delta(_)));
                        return Some((item, (bytes, buffer, ended)));
                    }
                    match bytes.next().await {
                        Some(Ok(chunk)) => buffer.extend_from_slice(&chunk),
                        _ => {
                            return Some((
                                Err(ModelError::new("broken_stream")),
                                (bytes, buffer, true),
                            ));
                        }
                    }
                }
            })
            .boxed(),
        )
    }
}

/// `None` for events that carry nothing for the gateway, such as `start` and keep-alives.
fn parse_event(event: &str) -> Option<Result<Generated, ModelError>> {
    let mut name = "";
    let mut data = String::new();
    for line in event.lines() {
        if let Some(v) = line.strip_prefix("event:") {
            name = v.trim();
        } else if let Some(v) = line.strip_prefix("data:") {
            data.push_str(v.strip_prefix(' ').unwrap_or(v));
        }
    }
    let bad = || Err(ModelError::new("bad_reply"));
    match name {
        "delta" => {
            let value: Value = serde_json::from_str(&data).unwrap_or_default();
            Some(match value["text"].as_str() {
                Some(text) => Ok(Generated::Delta(text.to_owned())),
                None => bad(),
            })
        }
        "done" => {
            #[derive(Deserialize)]
            struct Done {
                finish: String,
                call: Call,
            }
            Some(match serde_json::from_str::<Done>(&data) {
                Ok(d) => Ok(Generated::Done {
                    finish: d.finish,
                    call: Box::new(d.call),
                }),
                Err(_) => bad(),
            })
        }
        "error" => Some(match serde_json::from_str::<ErrorBody>(&data) {
            Ok(b) => Err(b.into()),
            Err(_) => bad(),
        }),
        _ => None,
    }
}
