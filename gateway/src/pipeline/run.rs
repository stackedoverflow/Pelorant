//! The state of one request: its record, its open stages and its event stream. It outlives the
//! pipeline future, so a disconnect or a deadline still leaves a complete record behind.

use std::time::Duration;

use serde_json::{Value, json};
use tokio::sync::mpsc;
use tokio::time::Instant;

use crate::answer::{self, Claim};
use crate::canonical::sha256_hex;
use crate::trace::{
    AnswerRecord, Check, ClaimRecord, Decision, Dropped, Fate, Outcome, Span, Stage, StageName,
    Status, Titles, Trace,
};
use crate::writer::Blob;

pub struct Event {
    pub name: &'static str,
    pub data: Value,
}

/// How a stage ended.
#[derive(Default)]
pub struct End {
    pub status: Status,
    pub in_count: Option<usize>,
    pub out_count: Option<usize>,
    pub dropped: Vec<(&'static str, usize)>,
    pub cost_nano: u64,
    pub error_code: Option<String>,
    pub skip_reason: Option<&'static str>,
    pub settings: Option<Value>,
    pub retries: Option<u64>,
}

impl End {
    pub fn ok(in_count: usize, out_count: usize) -> Self {
        Self {
            in_count: Some(in_count),
            out_count: Some(out_count),
            ..Self::default()
        }
    }
    pub fn skipped(reason: &'static str) -> Self {
        Self {
            status: Status::Skipped,
            skip_reason: Some(reason),
            ..Self::default()
        }
    }
    pub fn failed(status: Status, code: &str) -> Self {
        Self {
            status,
            error_code: Some(code.to_owned()),
            ..Self::default()
        }
    }
    pub fn with(mut self, settings: Value) -> Self {
        self.settings = Some(settings);
        self
    }
}

pub struct Run {
    pub t0: Instant,
    pub deadline: Instant,
    pub trace: Trace,
    pub titles: Titles,
    pub blobs: Vec<Blob>,
    /// Text of each passage in the prompt, by prompt position.
    pub packed_texts: Vec<String>,
    pub packed_chunks: Vec<String>,
    pub answer: Option<answer::Answer>,
    pub finish: &'static str,
    pub answer_tokens: Option<u64>,
    /// Model calls sent and not yet heard from, and whether any ended without saying its usage.
    awaiting: u32,
    usage_unknown: bool,
    pub shown: bool,
    /// The answer events sent so far, kept so the answer can be stored and sent again.
    pub sent: Vec<(&'static str, Value)>,
    /// Every call to a model, Qdrant, Postgres or file storage: when it left and when it was
    /// over. No end means it was still outstanding.
    calls: Vec<(Instant, Option<Instant>)>,
    open: Vec<(StageName, Instant, Option<u64>)>,
    events: mpsc::Sender<Event>,
    seq: u64,
}

pub fn micros(d: Duration) -> u64 {
    u64::try_from(d.as_micros()).unwrap_or(u64::MAX)
}

impl Run {
    pub fn new(t0: Instant, deadline: Instant, trace: Trace, events: mpsc::Sender<Event>) -> Self {
        Self {
            t0,
            deadline,
            trace,
            titles: Titles::default(),
            blobs: Vec::new(),
            packed_texts: Vec::new(),
            packed_chunks: Vec::new(),
            answer: None,
            finish: "broken",
            answer_tokens: None,
            awaiting: 0,
            usage_unknown: false,
            shown: false,
            sent: Vec::new(),
            calls: Vec::new(),
            open: Vec::new(),
            events,
            seq: 0,
        }
    }

    /// Notes that a call has left, returning what to hand to [`Run::call_over`].
    pub fn call_starts(&mut self) -> usize {
        self.calls.push((Instant::now(), None));
        self.calls.len() - 1
    }

    pub fn call_over(&mut self, call: usize) {
        if let Some((_, end @ None)) = self.calls.get_mut(call) {
            *end = Some(Instant::now());
        }
    }

    pub fn model_sent(&mut self) {
        self.awaiting += 1;
    }

    /// `unreported` is a call that ended without saying what it used.
    pub fn model_heard(&mut self, unreported: bool) {
        self.awaiting = self.awaiting.saturating_sub(1);
        self.usage_unknown |= unreported;
    }

    /// Adds a wait that has already ended.
    pub fn waited(&mut self, start: Instant, end: Instant) {
        self.calls.push((start, Some(end)));
    }

    /// Opens a stage and returns the moment it must have finished by.
    pub fn open(&mut self, name: StageName, budget: Duration) -> Instant {
        let now = Instant::now();
        let until = self.deadline.min(now + budget);
        let ms = u64::try_from((until - now.min(until)).as_millis()).unwrap_or(u64::MAX);
        self.open.push((name, now, Some(ms)));
        until
    }

    pub async fn close(&mut self, name: StageName, end: End) {
        let now = Instant::now();
        let start = self.open.iter().find(|o| o.0 == name).map_or(now, |o| o.1);
        self.close_at(name, start, now, end).await;
    }

    pub async fn close_at(&mut self, name: StageName, start: Instant, stop: Instant, end: End) {
        let stage = self.record(name, start, stop, end);
        let data = json!({
            "name": stage.name, "status": stage.status, "ms": stage.duration_us / 1000,
        });
        self.send("stage", data).await;
    }

    pub async fn skip(&mut self, name: StageName, reason: &'static str) {
        let now = Instant::now();
        self.close_at(name, now, now, End::skipped(reason)).await;
    }

    /// Adds a stage to the record without telling the client.
    pub fn record(&mut self, name: StageName, start: Instant, stop: Instant, end: End) -> Stage {
        let budget_ms = self.open.iter().find(|o| o.0 == name).and_then(|o| o.2);
        self.open.retain(|o| o.0 != name);
        let duration_us = micros(stop.saturating_duration_since(start));
        let stage = Stage {
            name,
            status: end.status,
            start_us: micros(start.saturating_duration_since(self.t0)),
            duration_us,
            budget_ms,
            in_count: end.in_count.map(|n| n as u64),
            out_count: end.out_count.map(|n| n as u64),
            dropped: end
                .dropped
                .into_iter()
                .filter(|d| d.1 > 0)
                .map(|(reason, count)| Dropped {
                    reason,
                    count: count as u64,
                })
                .collect(),
            cost_nano: end.cost_nano,
            error_code: end.error_code,
            skip_reason: end.skip_reason,
            settings: end.settings,
            retries: end.retries,
            waiting_us: None,
        };
        self.trace.stages.push(stage.clone());
        stage
    }

    pub fn decide(
        &mut self,
        code: &'static str,
        result: impl Into<String>,
        reason: impl Into<String>,
        stage: Option<StageName>,
    ) {
        self.trace.decisions.push(Decision {
            code,
            result: result.into(),
            reason: reason.into(),
            value: None,
            line: None,
            stage,
        });
    }

    /// Sends answer text or a citation, noting when the first text left.
    pub async fn show(&mut self, name: &'static str, data: Value) {
        if name == "delta" && !self.shown {
            self.shown = true;
            self.trace.first_token_us = Some(micros(self.t0.elapsed()));
        }
        self.sent.push((name, data.clone()));
        self.send(name, data).await;
    }

    /// A slow client can't hold the request open past its deadline.
    pub async fn send(&mut self, name: &'static str, mut data: Value) {
        self.seq += 1;
        if let Value::Object(map) = &mut data {
            map.insert("seq".to_owned(), self.seq.into());
        }
        let until = self
            .deadline
            .max(Instant::now() + Duration::from_millis(100));
        let _ = tokio::time::timeout_at(until, self.events.send(Event { name, data })).await;
    }

    /// The citation checks code can make: the passage exists, and every number in the claim has
    /// an origin (`contracts/answer-format.md`, "Numbers in a claim"). `whole` is false while the
    /// answer is still arriving, when the sum behind a number may not have been written yet.
    pub fn checks(&self, claim: &Claim, text: &[char], whole: bool) -> Vec<Check> {
        let said = |from: usize, to: usize| -> Vec<String> {
            let words: String = text.get(from..to).unwrap_or_default().iter().collect();
            answer::numbers(&words)
        };
        let cited: Vec<String> = claim
            .passages
            .iter()
            .filter_map(|n| self.packed_texts.get((*n as usize).wrapping_sub(1)))
            .flat_map(|t| answer::numbers(t))
            .collect();
        let question = self.blobs.iter().find(|b| b.kind == "question");
        let asked = question.map_or_else(Vec::new, |b| answer::numbers(&b.text));
        let shown = said(0, text.len());
        let mut parts: Vec<&String> = cited
            .iter()
            .filter(|n| !whole || shown.contains(n))
            .chain(&asked)
            .collect();
        parts.sort();
        parts.dedup();
        let (mut sums, mut missing) = (Vec::new(), Vec::new());
        for n in said(claim.start, claim.end) {
            if cited.contains(&n) || asked.contains(&n) {
                continue;
            }
            match answer::worked_out(&n, &parts) {
                Some(sum) => sums.push(sum),
                None => missing.push(n),
            }
        }
        let check = |check, result, detail| Check {
            check,
            result,
            detail,
        };
        let numbers = if !missing.is_empty() {
            let detail = format!("not in the cited passages: {}", missing.join(", "));
            check("numbers_match", "fail", Some(detail))
        } else if sums.is_empty() {
            check("numbers_match", "pass", None)
        } else {
            let detail = format!("worked out: {}", sums.join(", "));
            check("numbers_match", "pass", Some(detail))
        };
        vec![
            check("source_exists", "pass", None),
            numbers,
            check("quote_found", "not_run", None),
            check("dates_match", "not_run", None),
            check("support_judged", "not_run", None),
        ]
    }

    fn claims(&mut self) {
        let Some(a) = &self.answer else {
            return;
        };
        let text: Vec<char> = a.text().chars().collect();
        let mut claims = a.claims.clone();
        claims.extend(
            answer::uncited(&a.text(), &a.claims)
                .into_iter()
                .map(|(start, end)| Claim {
                    start,
                    end,
                    passages: Vec::new(),
                }),
        );
        claims.sort_by_key(|c| (c.start, c.end));
        let records: Vec<ClaimRecord> = (0u64..)
            .zip(&claims)
            .map(|(index, c)| ClaimRecord {
                index,
                span: Span {
                    start: c.start as u64,
                    end: c.end as u64,
                },
                passages: c
                    .passages
                    .iter()
                    .filter_map(|n| {
                        self.packed_chunks
                            .get((*n as usize).wrapping_sub(1))
                            .cloned()
                    })
                    .collect(),
                checks: if c.passages.is_empty() {
                    vec![Check {
                        check: "source_exists",
                        result: "fail",
                        detail: Some("no passage is cited for this sentence".to_owned()),
                    }]
                } else {
                    self.checks(c, &text, true)
                },
            })
            .collect();
        for passage in &mut self.trace.passages {
            if records
                .iter()
                .any(|c| c.passages.contains(&passage.chunk_id))
                && passage.fate == Fate::InPrompt
            {
                passage.fate = Fate::Cited;
            }
        }
        self.trace.claims = records;
    }

    /// Closes the record whatever happened. `stopped` is set when the run was cut off.
    pub fn finalise(&mut self, stopped: Option<&'static str>) {
        if let Some(reason) = stopped {
            self.titles.stopped = Some(reason);
            self.decide("stopped_early", "stopped", reason, None);
            if reason == "client_disconnected" || self.shown {
                self.trace.outcome = Outcome::Incomplete;
            } else {
                self.trace.outcome = Outcome::Error;
                self.trace.error_code = Some("deadline".to_owned());
            }
        }
        let now = Instant::now();
        for (name, start, _) in self.open.clone() {
            let status = if stopped == Some("deadline") {
                Status::TimedOut
            } else {
                Status::Failed
            };
            let code = stopped.unwrap_or("internal");
            self.record(name, start, now, End::failed(status, code));
        }
        let generated = self
            .trace
            .stages
            .iter()
            .any(|s| s.name == StageName::Generate && s.status != Status::Skipped);
        if generated && let Some(a) = &mut self.answer {
            let _ = a.finish();
            let text = a.text();
            let invented = a.invented.clone();
            let links = a.links_removed();
            if links > 0 {
                self.decide(
                    "link_removed",
                    "removed",
                    "no passage in the prompt has these",
                    Some(StageName::Generate),
                );
                if let Some(d) = self.trace.decisions.last_mut() {
                    d.value = i64::try_from(links).ok();
                }
            }
            for n in invented {
                self.decide(
                    "citation_dropped",
                    "invented_source",
                    format!("passage {n} was not in the prompt"),
                    Some(StageName::Citations),
                );
            }
            self.claims();
            if !text.is_empty() {
                self.trace.answer = Some(AnswerRecord {
                    text_ref: sha256_hex(text.as_bytes()),
                    finish: self.finish,
                    tokens: self.answer_tokens,
                    lead_missing: answer::lead_missing(&text),
                });
                self.blobs.push(Blob {
                    kind: "answer",
                    document: None,
                    text,
                });
            }
            let cited = self.trace.claims.iter().filter(|c| !c.passages.is_empty());
            let end = End::ok(self.trace.claims.len(), cited.count());
            self.record(StageName::Citations, now, Instant::now(), end);
        }
        // A stage nothing reported on is expected only when the run stopped before reaching it.
        for name in StageName::ALL {
            if self.trace.stages.iter().any(|s| s.name == name) {
                continue;
            }
            if self.trace.outcome == Outcome::Answered {
                self.trace.missing.push(name.as_str());
            } else {
                self.record(name, now, now, End::skipped("not_reached"));
            }
        }
        let order = |s: &Stage| StageName::ALL.iter().position(|n| *n == s.name);
        self.trace.stages.sort_by_key(order);
        // A call still out, or one that never said what it used, leaves the cost too low.
        if self.awaiting > 0 || self.usage_unknown {
            self.trace.missing.push("usage");
        }
        self.trace.complete = self.trace.missing.is_empty();
        self.trace.cost_nano = self.trace.calls.iter().map(|c| c.cost_nano).sum();
        let over = Instant::now();
        self.trace.total_us = micros(over.saturating_duration_since(self.t0));
        let since = |at: Instant| micros(at.saturating_duration_since(self.t0));
        let calls: Vec<(u64, u64)> = self
            .calls
            .iter()
            .map(|&(a, b)| (since(a), since(b.unwrap_or(over))))
            .collect();
        for stage in &mut self.trace.stages {
            // A skipped or reused stage did no work, so nothing about it was measured.
            if !matches!(stage.status, Status::Skipped | Status::Cached) {
                let (from, to) = (stage.start_us, stage.start_us + stage.duration_us);
                let within = calls.iter().map(|&(a, b)| (a.max(from), b.min(to)));
                stage.waiting_us = Some(union(within.filter(|(a, b)| a < b).collect()));
            }
        }
        self.trace.upstream_wait_us = Some(union(calls));
        self.trace.explain(&self.titles);
    }

    /// The last event: `done`, or `error` when no answer can be shown.
    pub async fn finish_stream(&mut self) {
        let t = &self.trace;
        if t.outcome == Outcome::Error {
            let code = t
                .error_code
                .clone()
                .unwrap_or_else(|| "internal".to_owned());
            let refused = (code == "models_unavailable")
                .then(|| spending_refused(&t.stages))
                .flatten();
            let said = refused.unwrap_or_else(|| message(&code));
            let data = json!({
                "code": code, "message": said, "trace_id": t.trace_id,
            });
            self.send("error", data).await;
            return;
        }
        let sum = |f: fn(&crate::trace::CallRecord) -> u64| t.calls.iter().map(f).sum::<u64>();
        let data = json!({
            "outcome": t.outcome, "degraded": !t.degraded.is_empty(), "why": t.why,
            "cached": t.cached_from.is_some(),
            "usage": {
                "input_tokens": sum(|c| c.input_tokens),
                "output_tokens": sum(|c| c.output_tokens),
                "cost_nano": t.cost_nano,
                // True when a provider never gave its own count for some call. An estimate of
                // nothing, as a local model gives, changes no total.
                "estimated": self.usage_unknown || t.calls.iter().any(|c| {
                    c.usage_source != "provider" && c.cost_nano + c.input_tokens + c.output_tokens > 0
                }),
            },
            "timing": {
                "total_ms": t.total_us / 1000,
                "first_token_ms": t.first_token_us.map(|v| v / 1000),
            },
        });
        self.send("done", data).await;
    }
}

/// The model layer refused to spend. Trying again can't help, so the reader is told who can.
fn spending_refused(stages: &[Stage]) -> Option<&'static str> {
    stages
        .iter()
        .find_map(|stage| match stage.error_code.as_deref()? {
            "paid_calls_off" => Some(
                "New answers are switched off, because they cost money. Ask whoever runs this app to turn on paid calls.",
            ),
            "over_budget" => Some(
                "The spending limit is reached, so no new answer was written. Ask whoever runs this app to raise it.",
            ),
            "ledger_unavailable" => Some(
                "Spending can't be recorded just now, so no new answer was written. Tell whoever runs this app.",
            ),
            _ => None,
        })
}

/// What happened and what to do next, in plain words.
pub fn message(code: &str) -> &'static str {
    match code {
        "bad_request" => "The request is not valid. Check the fields and send it again.",
        "unauthorised" => "You are not signed in, or your sign-in has expired. Sign in again.",
        "not_found" => "There is nothing here by that name. Check the ID you sent.",
        "rate_limited" => "Too many requests just now. Wait a moment and ask again.",
        "no_release" => "This domain has no release to answer from. Ask its owner to publish one.",
        "models_unavailable" => "A model service did not respond. Try again shortly.",
        "deadline" => "The answer took too long. Ask again.",
        _ => "Something went wrong on our side. Try again; quote the trace ID if it repeats.",
    }
}

/// Time covered by at least one of the intervals, so calls made side by side count once.
fn union(mut intervals: Vec<(u64, u64)>) -> u64 {
    intervals.sort_unstable();
    let mut total = 0;
    let mut covered = 0;
    for (start, end) in intervals {
        total += end.saturating_sub(start.max(covered));
        covered = covered.max(end);
    }
    total
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn calls_made_side_by_side_are_counted_once() {
        // Overlapping, nested, touching and separate calls, out of order.
        let calls = vec![(40, 50), (0, 10), (5, 20), (6, 8), (20, 25), (45, 47)];
        assert_eq!(union(calls), 35);
        assert_eq!(union(Vec::new()), 0);
    }
}
