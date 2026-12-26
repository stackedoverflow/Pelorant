//! A free, deterministic stand-in for any model, for tests in this and other parts.
//!
//! Markers in the model name or in any message, text or query change its behaviour:
//! `[[stub:delay_ms=N]]`, `[[stub:rate_limit]]` (always), `[[stub:rate_limit=N]]` (first N tries),
//! `[[stub:server_error]]`, `[[stub:broken_stream]]`, `[[stub:no_usage]]`, `[[stub:refuse]]`.
//! `[[stub:rerank_late]]` makes the rerank call alone run out of time, without the wait.

use std::collections::HashSet;
use std::time::Duration;

use async_trait::async_trait;
use serde_json::{Map, Value, json};
use sha2::{Digest, Sha256};

use super::{
    Adapter, AdapterError, BatchPoll, BatchState, Chunk, EmbedOut, GenerateOut, ItemResult, Target,
    TokenStream,
};
use crate::api::{Code, EmbedKind, Finish, Generate, Tokens};
use crate::tokens;

pub struct Stub;

/// The value of a marker: `Some(0)` when it has none.
fn marker<'a>(name: &str, mut texts: impl Iterator<Item = &'a str>) -> Option<u64> {
    let open = format!("[[stub:{name}");
    texts.find_map(|t| {
        let rest = &t[t.find(&open)? + open.len()..];
        let inner = &rest[..rest.find("]]")?];
        match inner.strip_prefix('=') {
            Some(n) => n.parse().ok(),
            None => inner.is_empty().then_some(0),
        }
    })
}

struct Script {
    no_usage: bool,
    broken: bool,
    refuse: bool,
}

/// Applies delays and failures before "sending".
async fn script<'a>(
    target: &Target<'_>,
    texts: impl Iterator<Item = &'a str>,
) -> Result<Script, AdapterError> {
    let mut all: Vec<&str> = texts.collect();
    all.push(&target.conn.model);
    let get = |name| marker(name, all.iter().copied());
    if let Some(ms) = get("delay_ms") {
        tokio::time::sleep(Duration::from_millis(ms)).await;
    }
    let error = |code, message| AdapterError {
        code,
        message,
        reached: true,
        // As a real provider: a 429 is not billed, a server error may be.
        rejected: code == Code::RateLimited,
        retryable: true,
        retry_after: None,
    };
    if get("rate_limit").is_some_and(|n| n == 0 || u64::from(target.attempt) <= n) {
        return Err(error(Code::RateLimited, "the provider is rate limiting"));
    }
    if get("server_error").is_some() {
        return Err(error(Code::ProviderError, "the provider returned an error"));
    }
    Ok(Script {
        no_usage: get("no_usage").is_some(),
        broken: get("broken_stream").is_some(),
        refuse: get("refuse").is_some(),
    })
}

/// The smallest value that fits a JSON Schema.
fn example(schema: &Value, depth: u8) -> Value {
    if let Some(first) = schema["enum"].as_array().and_then(|a| a.first()) {
        return first.clone();
    }
    match schema["type"].as_str() {
        Some("object") if depth < 8 => {
            let fields = schema["properties"].as_object();
            let fields = fields.into_iter().flatten();
            let object: Map<String, Value> = fields
                .map(|(k, v)| (k.clone(), example(v, depth + 1)))
                .collect();
            Value::Object(object)
        }
        Some("array") => json!([]),
        Some("integer" | "number") => json!(0),
        Some("boolean") => json!(false),
        Some("string") => json!("stub"),
        _ => Value::Null,
    }
}

fn answer(r: &Generate, refuse: bool) -> (String, Finish, Tokens) {
    let mut hash = Sha256::new();
    for m in &r.messages {
        hash.update([m.role as u8]);
        hash.update(&m.content);
    }
    let digest = hash.finalize();
    let tag: String = digest.iter().take(4).map(|b| format!("{b:02x}")).collect();
    let last = r.messages.last().map_or("", |m| m.content.as_str());
    let (mut text, mut finish) = match &r.response_schema {
        _ if refuse => ("The stub declines to answer.".to_owned(), Finish::Refused),
        Some(schema) => (example(schema, 0).to_string(), Finish::Stop),
        None => {
            let words: Vec<&str> = last.split_whitespace().take(24).collect();
            (
                format!("Stub answer {tag}: {}", words.join(" ")),
                Finish::Stop,
            )
        }
    };
    let words = text.split(' ').count() as u64;
    if words > r.max_output_tokens {
        let keep = text.split(' ').take(r.max_output_tokens as usize);
        text = keep.collect::<Vec<_>>().join(" ");
        finish = Finish::Length;
    }
    let usage = Tokens {
        input: r.messages.iter().map(|m| tokens::count(&m.content)).sum(),
        output: tokens::count(&text).min(r.max_output_tokens),
        ..Tokens::default()
    };
    (text, finish, usage)
}

fn words(text: &str) -> impl Iterator<Item = String> + '_ {
    text.split(|c: char| !c.is_alphanumeric())
        .filter(|w| !w.is_empty())
        .map(str::to_lowercase)
}

/// A hashed bag of words, so texts that share words get similar vectors.
fn vector(text: &str, dimensions: u32) -> Vec<f32> {
    let mut v = vec![0f32; dimensions as usize];
    for word in words(text).chain(std::iter::once(String::new())) {
        let d = Sha256::digest(word.as_bytes());
        let slot = u32::from_le_bytes([d[0], d[1], d[2], d[3]]) % dimensions.max(1);
        if let Some(x) = v.get_mut(slot as usize) {
            *x += if word.is_empty() { 0.1 } else { 1.0 };
        }
    }
    let norm = v.iter().map(|x| x * x).sum::<f32>().sqrt();
    v.iter_mut().for_each(|x| *x /= norm.max(f32::EPSILON));
    v
}

struct Words {
    parts: std::vec::IntoIter<String>,
    broken: bool,
    finish: Finish,
    usage: Option<Tokens>,
    model: String,
    sent: u32,
}

#[async_trait]
impl TokenStream for Words {
    async fn next(&mut self) -> Result<Chunk, AdapterError> {
        if self.broken && self.sent == 1 {
            return Err(AdapterError::bad_answer("the stream broke"));
        }
        self.sent += 1;
        Ok(match self.parts.next() {
            Some(part) => Chunk::Delta(part),
            None => Chunk::Done {
                finish: self.finish,
                usage: self.usage.take(),
                model_reported: Some(self.model.clone()),
            },
        })
    }
}

fn contents(r: &Generate) -> impl Iterator<Item = &str> {
    r.messages.iter().map(|m| m.content.as_str())
}

#[async_trait]
impl Adapter for Stub {
    async fn generate(
        &self,
        target: &Target<'_>,
        r: &Generate,
    ) -> Result<GenerateOut, AdapterError> {
        let s = script(target, contents(r)).await?;
        if s.broken {
            return Err(AdapterError::bad_answer("the answer broke off"));
        }
        let (text, finish, usage) = answer(r, s.refuse);
        Ok(GenerateOut {
            text,
            finish,
            usage: (!s.no_usage).then_some(usage),
            model_reported: Some(target.conn.model.clone()),
        })
    }

    async fn stream(
        &self,
        target: &Target<'_>,
        r: &Generate,
    ) -> Result<Box<dyn TokenStream>, AdapterError> {
        let s = script(target, contents(r)).await?;
        let (text, finish, usage) = answer(r, s.refuse);
        let parts: Vec<String> = text.split_inclusive(' ').map(str::to_owned).collect();
        Ok(Box::new(Words {
            parts: parts.into_iter(),
            broken: s.broken,
            finish,
            usage: (!s.no_usage).then_some(usage),
            model: target.conn.model.clone(),
            sent: 0,
        }))
    }

    async fn embed(
        &self,
        target: &Target<'_>,
        texts: &[String],
        _: EmbedKind,
    ) -> Result<EmbedOut, AdapterError> {
        let s = script(target, texts.iter().map(String::as_str)).await?;
        let dimensions = target.conn.dimensions.unwrap_or(0);
        let usage = Tokens {
            input: texts.iter().map(|t| tokens::count(t)).sum(),
            ..Tokens::default()
        };
        Ok(EmbedOut {
            vectors: texts.iter().map(|t| vector(t, dimensions)).collect(),
            usage: (!s.no_usage).then_some(usage),
            model_reported: Some(target.conn.model.clone()),
        })
    }

    async fn rerank(
        &self,
        target: &Target<'_>,
        query: &str,
        texts: &[String],
    ) -> Result<Vec<u32>, AdapterError> {
        script(target, texts.iter().map(String::as_str).chain([query])).await?;
        if marker("rerank_late", [query].into_iter()).is_some() {
            return Err(AdapterError {
                code: Code::Deadline,
                message: "the reranker ran out of time",
                reached: true,
                rejected: false,
                retryable: false,
                retry_after: None,
            });
        }
        let wanted: HashSet<String> = words(query).collect();
        let score = |text: &String| {
            let found: HashSet<String> = words(text).filter(|w| wanted.contains(w)).collect();
            (found.len() * 1_000_000 / wanted.len().max(1)) as u32
        };
        Ok(texts.iter().map(score).collect())
    }

    fn batch_line(&self, _: &Target<'_>, item_id: &str, r: &Generate) -> Value {
        json!({ "custom_id": item_id, "body": r })
    }

    async fn batch_upload(&self, _: &Target<'_>, _: String) -> Result<String, AdapterError> {
        Ok("stub-file".to_owned())
    }

    async fn batch_create(
        &self,
        _: &Target<'_>,
        _: &str,
        marker: &str,
    ) -> Result<String, AdapterError> {
        Ok(format!("stub-batch-{marker}"))
    }

    async fn batch_find(&self, _: &Target<'_>, m: &str) -> Result<Option<String>, AdapterError> {
        Ok(Some(format!("stub-batch-{m}")))
    }

    async fn batch_poll(
        &self,
        target: &Target<'_>,
        _: &str,
        input: &str,
    ) -> Result<BatchPoll, AdapterError> {
        let mut items = Vec::new();
        for line in input.lines() {
            let mut line: Value = serde_json::from_str(line)
                .map_err(|_| AdapterError::bad_answer("bad batch line"))?;
            let id = line["custom_id"].as_str().unwrap_or_default().to_owned();
            let out = match serde_json::from_value::<Generate>(line["body"].take()) {
                Ok(r) => match self.generate(target, &r).await {
                    Ok(out) => ItemResult::Answered(out),
                    Err(e) if e.rejected => ItemResult::Rejected(e.code),
                    Err(_) => ItemResult::Unreadable,
                },
                Err(_) => ItemResult::Unreadable,
            };
            items.push((id, out));
        }
        Ok(BatchPoll::Finished {
            state: BatchState::Done,
            nothing_ran: false,
            items,
        })
    }
}
