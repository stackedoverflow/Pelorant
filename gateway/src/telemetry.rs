//! Sends each finished request to an OpenTelemetry collector under OpenInference names.
//!
//! Spans are built from the finished record, from a fixed list of its fields: IDs, times,
//! counts, scores and costs. No question, answer, title, passage, version name or free-text
//! reason is on that list, and strings that come from another service must look like a name.

use std::time::{Duration, SystemTime};

use opentelemetry::trace::{Span, SpanKind, TraceContextExt, Tracer, TracerProvider};
use opentelemetry::{Context, KeyValue, Value};
use opentelemetry_otlp::{Protocol, SpanExporter, WithExportConfig};
use opentelemetry_sdk::Resource;
use opentelemetry_sdk::trace::{SdkTracer, SdkTracerProvider};
use time::OffsetDateTime;
use time::format_description::well_known::Rfc3339;

use crate::trace::{Passage, Stage, StageName, Trace};

/// How long one export may take. It runs on its own thread; past a full queue spans are dropped.
const SEND_LIMIT: Duration = Duration::from_secs(5);
/// Passages listed on one span.
const DOCUMENTS: usize = 50;

pub struct Telemetry {
    provider: SdkTracerProvider,
    tracer: SdkTracer,
}

/// A name from a model or a service: kept only if it is shaped like one.
fn name(text: &str) -> String {
    let fits = text.len() <= 128
        && text
            .chars()
            .all(|c| c.is_ascii_alphanumeric() || "._-@:/+".contains(c));
    if fits { text } else { "other" }.to_owned()
}

fn attribute(key: impl Into<opentelemetry::Key>, value: impl Into<Value>) -> KeyValue {
    KeyValue::new(key, value)
}

fn int(n: u64) -> i64 {
    i64::try_from(n).unwrap_or(i64::MAX)
}

/// OpenInference counts cost in US dollars.
fn dollars(nano: u64) -> f64 {
    nano as f64 / 1e9
}

fn documents<'a>(
    out: &mut Vec<KeyValue>,
    prefix: &str,
    passages: impl Iterator<Item = (&'a Passage, i64)>,
) {
    for (i, (p, score)) in passages.take(DOCUMENTS).enumerate() {
        out.push(attribute(
            format!("{prefix}.{i}.document.id"),
            name(&p.chunk_id),
        ));
        out.push(attribute(
            format!("{prefix}.{i}.document.score"),
            score as f64 / 1e6,
        ));
    }
}

fn ranked(
    t: &Trace,
    by: impl Fn(&Passage) -> Option<(u32, i64)>,
) -> impl Iterator<Item = (&Passage, i64)> {
    let mut found: Vec<(u32, &Passage, i64)> = t
        .passages
        .iter()
        .filter_map(|p| by(p).map(|(rank, score)| (rank, p, score)))
        .collect();
    found.sort_by_key(|f| f.0);
    found.into_iter().map(|f| (f.1, f.2))
}

fn kind(stage: StageName) -> &'static str {
    match stage {
        StageName::Embed => "EMBEDDING",
        StageName::Dense | StageName::Keyword => "RETRIEVER",
        StageName::Rerank => "RERANKER",
        StageName::Refusal => "GUARDRAIL",
        StageName::Generate => "LLM",
        _ => "CHAIN",
    }
}

fn of_stage(t: &Trace, s: &Stage) -> Vec<KeyValue> {
    let mut a = vec![
        attribute("openinference.span.kind", kind(s.name)),
        attribute("pelorant.trace_id", t.trace_id.clone()),
        attribute("pelorant.status", format!("{:?}", s.status)),
        attribute("pelorant.cost_nano", int(s.cost_nano)),
    ];
    for (key, count) in [
        ("pelorant.in_count", s.in_count),
        ("pelorant.out_count", s.out_count),
        ("pelorant.budget_ms", s.budget_ms),
        ("pelorant.retries", s.retries),
        ("pelorant.waiting_us", s.waiting_us),
    ] {
        a.extend(count.map(|c| attribute(key, int(c))));
    }
    for d in &s.dropped {
        a.push(attribute(
            format!("pelorant.dropped.{}", d.reason),
            int(d.count),
        ));
    }
    a.extend(
        s.error_code
            .as_deref()
            .map(|c| attribute("pelorant.error_code", name(c))),
    );
    a.extend(s.skip_reason.map(|r| attribute("pelorant.skip_reason", r)));
    let call = |job| t.calls.iter().find(|c| c.job == job);
    match s.name {
        StageName::Embed => {
            if let Some(c) = call("embed") {
                a.push(attribute("embedding.model_name", name(&c.model)));
            }
        }
        StageName::Dense => documents(
            &mut a,
            "retrieval.documents",
            ranked(t, |p| Some((p.dense_rank?, p.dense_score?))),
        ),
        StageName::Keyword => documents(
            &mut a,
            "retrieval.documents",
            ranked(t, |p| Some((p.keyword_rank?, p.keyword_score?))),
        ),
        StageName::Rerank => {
            if let Some(c) = call("rerank") {
                a.push(attribute("reranker.model_name", name(&c.model)));
            }
            documents(
                &mut a,
                "reranker.output_documents",
                ranked(t, |p| Some((p.rerank_rank?, i64::from(p.rerank_score?)))),
            );
        }
        StageName::Refusal => {
            a.push(attribute("pelorant.threshold", t.used.threshold));
            let best = t
                .passages
                .iter()
                .filter(|p| p.prompt_position.is_some())
                .filter_map(|p| p.rerank_score)
                .max();
            a.extend(best.map(|b| attribute("pelorant.score", i64::from(b))));
        }
        StageName::Generate => {
            if let Some(c) = call("answer") {
                a.extend([
                    attribute("llm.model_name", name(&c.model)),
                    attribute("llm.provider", name(&c.provider)),
                    attribute("llm.token_count.prompt", int(c.input_tokens)),
                    attribute("llm.token_count.completion", int(c.output_tokens)),
                    attribute(
                        "llm.token_count.total",
                        int(c.input_tokens.saturating_add(c.output_tokens)),
                    ),
                    attribute("llm.cost.total", dollars(c.cost_nano)),
                    attribute("pelorant.usage_source", name(&c.usage_source)),
                ]);
            }
        }
        _ => {}
    }
    a
}

fn of_request(t: &Trace) -> Vec<KeyValue> {
    let mut a = vec![
        attribute("openinference.span.kind", "CHAIN"),
        attribute("session.id", t.session_id.clone()),
        attribute("pelorant.trace_id", t.trace_id.clone()),
        attribute("pelorant.org_id", t.org_id.clone()),
        attribute("pelorant.domain_id", t.domain_id.clone()),
        attribute("pelorant.release_id", name(&t.used.release_id)),
        attribute("pelorant.config_id", name(&t.used.config_id)),
        attribute("pelorant.kind", t.kind),
        attribute("pelorant.traffic", t.traffic),
        attribute("pelorant.role", t.role),
        attribute("pelorant.outcome", t.outcome.as_str()),
        attribute("pelorant.complete", t.complete),
        attribute("pelorant.degraded", t.degraded.join(",")),
        attribute("pelorant.total_us", int(t.total_us)),
        attribute("pelorant.cost_nano", int(t.cost_nano)),
        attribute("llm.cost.total", dollars(t.cost_nano)),
    ];
    a.extend(t.user_id.clone().map(|u| attribute("user.id", u)));
    a.extend(t.run_id.clone().map(|r| attribute("pelorant.run_id", r)));
    a.extend(
        t.cached_from
            .clone()
            .map(|c| attribute("pelorant.cached_from", c)),
    );
    a.extend(
        t.upstream_wait_us
            .map(|u| attribute("pelorant.upstream_wait_us", int(u))),
    );
    a.extend(
        t.first_token_us
            .map(|u| attribute("pelorant.first_token_us", int(u))),
    );
    a.extend(
        t.error_code
            .as_deref()
            .map(|c| attribute("pelorant.error_code", name(c))),
    );
    a
}

impl Telemetry {
    pub fn start(url: &str) -> Result<Self, String> {
        let exporter = SpanExporter::builder()
            .with_http()
            .with_protocol(Protocol::HttpBinary)
            .with_endpoint(format!("{}/v1/traces", url.trim_end_matches('/')))
            .with_timeout(SEND_LIMIT)
            .build()
            .map_err(|_| "the telemetry address is not valid")?;
        let provider = SdkTracerProvider::builder()
            .with_batch_exporter(exporter)
            .with_resource(
                Resource::builder_empty()
                    .with_attribute(attribute("service.name", "pelorant-gateway"))
                    .build(),
            )
            .build();
        let tracer = provider.tracer("pelorant-gateway");
        Ok(Self { provider, tracer })
    }

    /// Queues the spans of one request. Never waits for the collector.
    pub fn export(&self, t: &Trace) {
        let started = OffsetDateTime::parse(&t.started_at, &Rfc3339)
            .map_or_else(|_| SystemTime::now(), SystemTime::from);
        let at = |us| started + Duration::from_micros(us);
        let root = self
            .tracer
            .span_builder("ask")
            .with_kind(SpanKind::Server)
            .with_start_time(started)
            .with_attributes(of_request(t))
            .start(&self.tracer);
        let parent = Context::new().with_span(root);
        for s in &t.stages {
            let mut span = self
                .tracer
                .span_builder(s.name.as_str())
                .with_start_time(at(s.start_us))
                .with_attributes(of_stage(t, s))
                .start_with_context(&self.tracer, &parent);
            span.end_with_timestamp(at(s.start_us.saturating_add(s.duration_us)));
        }
        parent.span().end_with_timestamp(at(t.total_us));
    }

    /// Sends what is queued before the process ends, giving up after `limit`.
    pub async fn close(&self, limit: Duration) {
        let provider = self.provider.clone();
        let _ = tokio::task::spawn_blocking(move || provider.shutdown_with_timeout(limit)).await;
    }
}

#[cfg(test)]
mod tests {
    #[test]
    fn only_strings_shaped_like_names_leave_the_service() {
        let kept = "cross-encoder/ms-marco-MiniLM-L6-v2@233902d25c44";
        assert_eq!(super::name(kept), kept);
        assert_eq!(super::name("How long is leave?"), "other");
        assert_eq!(super::name(&"a".repeat(129)), "other");
    }
}
