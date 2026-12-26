//! OpenAI and anything that copies its API.
//! Field names: developers.openai.com/api/docs (Chat Completions, Embeddings, Files, Batch).

use std::time::Duration;

use async_trait::async_trait;
use reqwest::{Client, RequestBuilder, Response, StatusCode, multipart};
use serde::Deserialize;
use serde_json::{Value, json};

use super::{
    Adapter, AdapterError, BatchPoll, BatchState, Chunk, EmbedOut, GenerateOut, ItemResult, Target,
    TokenStream,
};
use crate::api::{Code, EmbedKind, Finish, Generate, Reasoning, Tokens};
use crate::config::Feature;

pub struct OpenAi {
    pub client: Client,
}

/// Sends once. Turns transport failures and error statuses into codes without keeping any body.
pub(super) async fn send(
    mut request: RequestBuilder,
    target: &Target<'_>,
) -> Result<Response, AdapterError> {
    if let Some(key) = target.key {
        request = request.bearer_auth(key.expose());
    }
    let response = request.send().await.map_err(|e| {
        // Only a failure to build or to connect proves that nothing was sent.
        let unsent = e.is_connect() || e.is_builder();
        AdapterError {
            code: Code::ProviderError,
            message: "the provider could not be reached or did not answer",
            reached: !unsent,
            rejected: false,
            retryable: e.is_connect(),
            retry_after: None,
        }
    })?;
    let status = response.status();
    if status.is_success() {
        return Ok(response);
    }
    let retry_after = retry_after(&response);
    // The body is only searched for these markers, then discarded.
    let body = response.json::<Value>().await.unwrap_or_default();
    let kind = body["error"]["code"].as_str().unwrap_or_default();
    // text-embeddings-inference reports an over-long input as a validation error.
    let over_long = body["error_type"] == "Validation"
        && body["error"]
            .as_str()
            .is_some_and(|m| m.contains("must have less than") && m.contains("tokens"));
    let transient = status.is_server_error()
        || matches!(status, StatusCode::REQUEST_TIMEOUT | StatusCode::CONFLICT);
    let (code, message, retryable) = match status.as_u16() {
        401 | 403 => (Code::ProviderAuth, "the provider rejected the key", false),
        429 if kind == "insufficient_quota" => (
            Code::RateLimited,
            "the provider account has no quota left",
            false,
        ),
        429 => (Code::RateLimited, "the provider is rate limiting", true),
        400 if kind == "context_length_exceeded" => {
            (Code::TooLong, "the input is over the model's limit", false)
        }
        413 => (Code::TooLong, "the input is over the model's limit", false),
        422 if over_long => (Code::TooLong, "the input is over the model's limit", false),
        _ => (
            Code::ProviderError,
            "the provider returned an error",
            transient,
        ),
    };
    let rejected = rejects(status.as_u16());
    Err(AdapterError {
        code,
        message,
        reached: true,
        rejected,
        retryable,
        retry_after,
    })
}

/// Statuses that mean the provider did no billable work (spending rules 7 and 8).
fn rejects(status: u16) -> bool {
    matches!(status, 400 | 401 | 403 | 404 | 413 | 422 | 429)
}

fn retry_after(response: &Response) -> Option<Duration> {
    let header = |name: &str| -> Option<f64> {
        response
            .headers()
            .get(name)?
            .to_str()
            .ok()?
            .trim()
            .parse()
            .ok()
    };
    let seconds = header("retry-after-ms")
        .map(|ms| ms / 1000.0)
        .or_else(|| header("retry-after"))?;
    Duration::try_from_secs_f64(seconds).ok()
}

pub(super) async fn read_json<T: serde::de::DeserializeOwned>(
    response: Response,
) -> Result<T, AdapterError> {
    response
        .json()
        .await
        .map_err(|_| AdapterError::bad_answer("the provider's answer could not be read"))
}

#[derive(Deserialize, Default)]
struct PromptDetails {
    cached_tokens: Option<u64>,
    cache_write_tokens: Option<u64>,
}

#[derive(Deserialize, Default)]
struct OutputDetails {
    reasoning_tokens: Option<u64>,
}

#[derive(Deserialize)]
struct WireUsage {
    prompt_tokens: u64,
    completion_tokens: Option<u64>,
    prompt_tokens_details: Option<PromptDetails>,
    completion_tokens_details: Option<OutputDetails>,
}

impl WireUsage {
    fn tokens(self) -> Tokens {
        let input = self.prompt_tokens_details.unwrap_or_default();
        let reasoning = self
            .completion_tokens_details
            .unwrap_or_default()
            .reasoning_tokens
            .unwrap_or(0);
        let completion = self.completion_tokens.unwrap_or(0);
        Tokens {
            input: self.prompt_tokens,
            cached_input: input.cached_tokens.unwrap_or(0),
            cache_write: input.cache_write_tokens.unwrap_or(0),
            // `completion_tokens` includes reasoning. A copycat server that reports more
            // reasoning than completion has left it out, so add it.
            output: if reasoning > completion {
                completion + reasoning
            } else {
                completion
            },
            reasoning,
        }
    }
}

#[derive(Deserialize, Default)]
struct WireMessage {
    content: Option<String>,
    refusal: Option<String>,
}

#[derive(Deserialize)]
struct Choice {
    message: Option<WireMessage>,
    delta: Option<WireMessage>,
    finish_reason: Option<String>,
}

#[derive(Deserialize)]
struct Completion {
    model: Option<String>,
    #[serde(default)]
    choices: Vec<Choice>,
    usage: Option<WireUsage>,
    error: Option<Value>,
}

fn finish(reason: &str, refused: bool) -> Finish {
    match reason {
        _ if refused => Finish::Refused,
        "content_filter" => Finish::Refused,
        "length" => Finish::Length,
        _ => Finish::Stop,
    }
}

fn completion_out(c: Completion) -> Result<GenerateOut, AdapterError> {
    let choice = c
        .choices
        .into_iter()
        .next()
        .ok_or_else(|| AdapterError::bad_answer("the provider returned no choice"))?;
    let message = choice.message.unwrap_or_default();
    let refused = message.refusal.is_some();
    let text = message.content.or(message.refusal).unwrap_or_default();
    Ok(GenerateOut {
        text,
        finish: finish(choice.finish_reason.as_deref().unwrap_or("stop"), refused),
        usage: c.usage.map(WireUsage::tokens),
        model_reported: c.model,
    })
}

fn chat_body(target: &Target<'_>, r: &Generate) -> Value {
    let conn = target.conn;
    let mut body = json!({
        "model": conn.model,
        "messages": r.messages,
        "max_completion_tokens": r.max_output_tokens,
    });
    // Sent even when `none`: the provider's default is `medium`, which costs more.
    // A local server without the feature is never asked to reason (the service refuses it).
    if conn.hosted || conn.has(Feature::Reasoning) || r.reasoning != Reasoning::None {
        body["reasoning_effort"] = json!(r.reasoning);
    }
    if let Some(t) = r.temperature_milli {
        body["temperature"] = json!(f64::from(t) / 1000.0);
    }
    if let Some(schema) = &r.response_schema {
        body["response_format"] = json!({
            "type": "json_schema",
            "json_schema": { "name": "response", "strict": true, "schema": schema },
        });
    }
    if conn.hosted {
        // A project default could otherwise pick a tier that costs twice as much.
        body["service_tier"] = json!("default");
        body["store"] = json!(false);
    }
    body
}

struct SseStream {
    response: Response,
    buffer: Vec<u8>,
    finish: Option<Finish>,
    refused: bool,
    usage: Option<Tokens>,
    model: Option<String>,
}

impl SseStream {
    fn done(&mut self) -> Result<Chunk, AdapterError> {
        let reason = self
            .finish
            .ok_or_else(|| AdapterError::bad_answer("the stream ended early"))?;
        Ok(Chunk::Done {
            finish: if self.refused {
                Finish::Refused
            } else {
                reason
            },
            usage: self.usage.take(),
            model_reported: self.model.take(),
        })
    }
}

#[async_trait]
impl TokenStream for SseStream {
    async fn next(&mut self) -> Result<Chunk, AdapterError> {
        loop {
            while let Some(end) = self.buffer.iter().position(|b| *b == b'\n') {
                let line: Vec<u8> = self.buffer.drain(..=end).collect();
                let Some(data) = line.strip_prefix(b"data:") else {
                    continue;
                };
                let data = data.trim_ascii();
                if data == b"[DONE]" {
                    return self.done();
                }
                let chunk: Completion = serde_json::from_slice(data)
                    .map_err(|_| AdapterError::bad_answer("the stream could not be read"))?;
                if chunk.error.is_some() {
                    return Err(AdapterError::bad_answer("the provider failed mid-stream"));
                }
                self.model = chunk.model.or(self.model.take());
                self.usage = chunk.usage.map(WireUsage::tokens).or(self.usage.take());
                let Some(choice) = chunk.choices.into_iter().next() else {
                    continue;
                };
                if let Some(reason) = choice.finish_reason {
                    self.finish = Some(finish(&reason, false));
                }
                let delta = choice.delta.unwrap_or_default();
                self.refused |= delta.refusal.is_some();
                if let Some(text) = delta.content.or(delta.refusal).filter(|t| !t.is_empty()) {
                    return Ok(Chunk::Delta(text));
                }
            }
            match self.response.chunk().await {
                Ok(Some(bytes)) => self.buffer.extend_from_slice(&bytes),
                // Without `[DONE]` the usage chunk may be missing, but a finished answer is whole.
                Ok(None) => return self.done(),
                Err(_) => return Err(AdapterError::bad_answer("the stream broke")),
            }
        }
    }
}

#[derive(Deserialize)]
struct WireEmbedding {
    index: usize,
    embedding: Vec<f32>,
}

#[derive(Deserialize)]
struct Embeddings {
    model: Option<String>,
    data: Vec<WireEmbedding>,
    usage: Option<WireUsage>,
}

#[derive(Deserialize)]
struct Id {
    id: String,
}

#[derive(Deserialize)]
struct WireBatch {
    id: String,
    status: String,
    output_file_id: Option<String>,
    error_file_id: Option<String>,
    metadata: Option<Value>,
}

#[derive(Deserialize)]
struct WireBatches {
    data: Vec<WireBatch>,
    #[serde(default)]
    has_more: bool,
}

#[derive(Deserialize)]
struct BatchResponse {
    status_code: u16,
    #[serde(default)]
    body: Value,
}

#[derive(Deserialize)]
struct BatchLine {
    custom_id: String,
    response: Option<BatchResponse>,
    error: Option<Value>,
}

fn batch_item(line: &str) -> Option<(String, ItemResult)> {
    let line: BatchLine = serde_json::from_str(line).ok()?;
    let expired = line
        .error
        .as_ref()
        .is_some_and(|e| e["code"] == "batch_expired");
    let result = match line.response {
        Some(r) if r.status_code == 200 => serde_json::from_value::<Completion>(r.body)
            .ok()
            .and_then(|c| completion_out(c).ok())
            .map_or(ItemResult::Unreadable, ItemResult::Answered),
        Some(r) if rejects(r.status_code) => ItemResult::Rejected(match r.status_code {
            401 | 403 => Code::ProviderAuth,
            413 => Code::TooLong,
            429 => Code::RateLimited,
            _ => Code::ProviderError,
        }),
        None if expired => ItemResult::Expired,
        _ => ItemResult::Unreadable,
    };
    Some((line.custom_id, result))
}

impl OpenAi {
    fn url(target: &Target<'_>, path: &str) -> String {
        format!("{}{path}", target.conn.base_url.trim_end_matches('/'))
    }

    async fn get(&self, target: &Target<'_>, path: &str) -> Result<Response, AdapterError> {
        send(self.client.get(Self::url(target, path)), target).await
    }
}

#[async_trait]
impl Adapter for OpenAi {
    async fn generate(
        &self,
        target: &Target<'_>,
        r: &Generate,
    ) -> Result<GenerateOut, AdapterError> {
        let url = Self::url(target, "/chat/completions");
        let response = send(self.client.post(url).json(&chat_body(target, r)), target).await?;
        completion_out(read_json(response).await?)
    }

    async fn stream(
        &self,
        target: &Target<'_>,
        r: &Generate,
    ) -> Result<Box<dyn TokenStream>, AdapterError> {
        let mut body = chat_body(target, r);
        body["stream"] = json!(true);
        body["stream_options"] = json!({ "include_usage": true });
        let url = Self::url(target, "/chat/completions");
        let response = send(self.client.post(url).json(&body), target).await?;
        Ok(Box::new(SseStream {
            response,
            buffer: Vec::new(),
            finish: None,
            refused: false,
            usage: None,
            model: None,
        }))
    }

    async fn embed(
        &self,
        target: &Target<'_>,
        texts: &[String],
        _: EmbedKind,
    ) -> Result<EmbedOut, AdapterError> {
        let body = json!({
            "model": target.conn.model,
            "input": texts,
            "dimensions": target.conn.dimensions,
            "encoding_format": "float",
        });
        let url = Self::url(target, "/embeddings");
        let response = send(self.client.post(url).json(&body), target).await?;
        let mut out: Embeddings = read_json(response).await?;
        out.data.sort_by_key(|e| e.index);
        if out.data.iter().enumerate().any(|(i, e)| e.index != i) {
            return Err(AdapterError::bad_answer(
                "the provider's vectors are out of order",
            ));
        }
        Ok(EmbedOut {
            vectors: out.data.into_iter().map(|e| e.embedding).collect(),
            usage: out.usage.map(WireUsage::tokens),
            model_reported: out.model,
        })
    }

    fn batch_line(&self, target: &Target<'_>, item_id: &str, r: &Generate) -> Value {
        let mut body = chat_body(target, r);
        // Batch has its own price; a service tier does not apply.
        if let Some(map) = body.as_object_mut() {
            map.remove("service_tier");
        }
        json!({ "custom_id": item_id, "method": "POST", "url": "/v1/chat/completions", "body": body })
    }

    async fn batch_upload(
        &self,
        target: &Target<'_>,
        lines: String,
    ) -> Result<String, AdapterError> {
        let file = multipart::Part::text(lines).file_name("batch.jsonl");
        let form = multipart::Form::new()
            .text("purpose", "batch")
            .part("file", file);
        let request = self
            .client
            .post(Self::url(target, "/files"))
            .multipart(form);
        Ok(read_json::<Id>(send(request, target).await?).await?.id)
    }

    async fn batch_create(
        &self,
        target: &Target<'_>,
        file: &str,
        marker: &str,
    ) -> Result<String, AdapterError> {
        let body = json!({
            "input_file_id": file,
            "endpoint": "/v1/chat/completions",
            "completion_window": "24h",
            "metadata": { "pelorant_batch": marker },
        });
        let request = self.client.post(Self::url(target, "/batches")).json(&body);
        Ok(read_json::<Id>(send(request, target).await?).await?.id)
    }

    async fn batch_find(
        &self,
        target: &Target<'_>,
        marker: &str,
    ) -> Result<Option<String>, AdapterError> {
        let mut after = String::new();
        for _ in 0..50 {
            let path = format!("/batches?limit=100{after}");
            let page: WireBatches = read_json(self.get(target, &path).await?).await?;
            let found = page.data.iter().find(|b| {
                b.metadata
                    .as_ref()
                    .and_then(|m| m["pelorant_batch"].as_str())
                    == Some(marker)
            });
            if let Some(batch) = found {
                return Ok(Some(batch.id.clone()));
            }
            match page.data.last() {
                Some(last) if page.has_more => after = format!("&after={}", last.id),
                _ => break,
            }
        }
        Ok(None)
    }

    async fn batch_poll(
        &self,
        target: &Target<'_>,
        id: &str,
        _: &str,
    ) -> Result<BatchPoll, AdapterError> {
        let batch: WireBatch =
            read_json(self.get(target, &format!("/batches/{id}")).await?).await?;
        let state = match batch.status.as_str() {
            "completed" => BatchState::Done,
            "expired" => BatchState::Expired,
            "failed" | "cancelled" => BatchState::Failed,
            _ => return Ok(BatchPoll::Pending),
        };
        let mut items = Vec::new();
        for file in [batch.output_file_id, batch.error_file_id]
            .into_iter()
            .flatten()
        {
            let response = self.get(target, &format!("/files/{file}/content")).await?;
            let text = response
                .text()
                .await
                .map_err(|_| AdapterError::bad_answer("the results file could not be read"))?;
            items.extend(text.lines().filter_map(batch_item));
        }
        Ok(BatchPoll::Finished {
            state,
            nothing_ran: batch.status == "failed",
            items,
        })
    }
}
