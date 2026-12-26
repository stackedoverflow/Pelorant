//! Sends the sources, streams the answer through the citation processor and applies the
//! access check before the first token.

use futures_util::StreamExt;
use serde_json::{Value, json};
use tokio::time::timeout_at;

use super::retrieve::Selection;
use super::{End, Plan, RECHECK, Run, prompt, recheck};
use crate::answer::{Answer, Out};
use crate::app::App;
use crate::canonical::sha256_hex;
use crate::model::{Ask, Generated, ModelError};
use crate::store::db::Chunk;
use crate::trace::{Outcome, Prompt, StageName, Status};
use crate::writer::Blob;

pub(super) async fn send_sources(run: &mut Run, sources: &[Chunk]) {
    let passages: Vec<Value> = (1u32..)
        .zip(sources)
        .map(|(n, c)| {
            json!({
                "passage": n, "chunk_id": c.chunk_id, "document_id": c.document_id, "title": c.title,
                "version": c.version, "page": c.page, "text": c.text,
            })
        })
        .collect();
    run.send("sources", json!({ "passages": passages })).await;
}

/// Before the first token: a source removed since the search must not be answered from.
pub(super) async fn may_start(app: &App, run: &mut Run, plan: &Plan) -> bool {
    match recheck(app, run, plan, "before the first token").await {
        Some(true) => true,
        Some(false) => {
            run.trace.outcome = Outcome::AccessRemoved;
            false
        }
        None => {
            run.trace.outcome = Outcome::Error;
            run.trace.error_code = Some("internal".to_owned());
            run.titles.stopped = Some("internal");
            false
        }
    }
}

async fn show(run: &mut Run, out: Vec<Out>) {
    for item in out {
        match item {
            Out::Text(text) => run.show("delta", json!({ "text": text })).await,
            Out::Cite(claim) => {
                let text: Vec<char> = run
                    .answer
                    .as_ref()
                    .map(Answer::text)
                    .unwrap_or_default()
                    .chars()
                    .collect();
                let failed = run
                    .checks(&claim, &text, false)
                    .iter()
                    .any(|c| c.result == "fail");
                // Support is judged elsewhere; code can only say when a number has no source.
                let check = if failed { "unsupported" } else { "not_checked" };
                let data = json!({
                    "start": claim.start, "end": claim.end,
                    "passages": claim.passages, "check": check,
                });
                run.show("citation", data).await;
            }
        }
    }
}

/// How generation ended.
enum Ended {
    /// `finish` from the model layer.
    Finished(String),
    Failed(Status, String),
    /// Withdrawn or refused by the check before the first token; the outcome is set.
    Withheld,
}

/// Returns false when the run already has its final outcome and needs no end check.
pub async fn answer(app: &App, run: &mut Run, plan: &Plan, selection: Selection) -> bool {
    let sources = selection.sources;
    send_sources(run, &sources).await;
    if !selection.answer {
        // The sources of a refusal are shown text, so the end check covers them too.
        run.trace.outcome = Outcome::Refused;
        run.skip(StageName::Generate, "refused").await;
        run.skip(StageName::Citations, "refused").await;
        return true;
    }
    let m = &plan.manifest.generation;
    let keep_back = RECHECK.min(run.deadline.saturating_duration_since(run.t0) / 4);
    let until = run.open(StageName::Generate, app.settings.budgets.generate);
    let until = until.min(run.deadline - keep_back);
    let messages = prompt::messages(
        &plan.prompt_body,
        &plan.question,
        &run.trace.as_of,
        &sources,
    );
    let prompt_text: String = messages
        .iter()
        .filter_map(|v| v["content"].as_str())
        .collect::<Vec<_>>()
        .join("\n\n");
    let evidence: u64 = sources.iter().map(|c| c.tokens).sum();
    run.trace.prompt = Some(Prompt {
        text_ref: sha256_hex(prompt_text.as_bytes()),
        // Replaced by the provider's count once it reports one.
        tokens: None,
        evidence_tokens: evidence,
        passage_order: run.packed_chunks.clone(),
    });
    run.blobs.push(Blob {
        kind: "prompt",
        document: None,
        text: prompt_text,
    });
    let mut body = json!({
        "messages": messages, "max_output_tokens": m.max_output_tokens, "reasoning": m.reasoning,
    });
    if let Some(t) = m.temperature_milli {
        body["temperature_milli"] = t.into();
    }
    let in_prompt = sources
        .iter()
        .flat_map(|c| [c.context.as_str(), c.text.as_str()]);
    let count = u32::try_from(sources.len()).unwrap_or(u32::MAX);
    run.answer = Some(Answer::new(count).allowing(in_prompt));
    // Outstanding from here until the reply ends, however long it streams.
    let generating = run.call_starts();
    run.model_sent();
    // Until the reply says otherwise: cancelling it, or losing it, leaves the usage unknown.
    let mut unreported = true;
    let ask = Ask::of(app, run, plan, until);
    let opened = timeout_at(until, app.models.generate(&ask, body)).await;
    let mut checked = false;
    let mut call = None;
    let ended = match opened {
        Err(_) => Ended::Failed(Status::TimedOut, "deadline".to_owned()),
        Ok(Err(ModelError {
            code,
            call: c,
            unreported: lost,
        })) => {
            unreported = lost;
            call = c.map(|c| *c);
            Ended::Failed(Status::Failed, code)
        }
        Ok(Ok(mut stream)) => loop {
            let next = timeout_at(until, stream.next()).await;
            if !matches!(next, Ok(Some(Ok(Generated::Delta(_))))) {
                run.call_over(generating);
            }
            let next = match next {
                Ok(next) => next,
                Err(_) => break Ended::Failed(Status::TimedOut, "deadline".to_owned()),
            };
            let (out, finish) = match next {
                Some(Ok(Generated::Delta(text))) => (
                    run.answer
                        .as_mut()
                        .map(|a| a.push(&text))
                        .unwrap_or_default(),
                    None,
                ),
                Some(Ok(Generated::Done { finish, call: c })) => {
                    call = Some(*c);
                    (
                        run.answer.as_mut().map(Answer::finish).unwrap_or_default(),
                        Some(finish),
                    )
                }
                Some(Err(e)) => {
                    unreported = e.unreported;
                    call = e.call.map(|c| *c);
                    let status = if e.code == "deadline" {
                        Status::TimedOut
                    } else {
                        Status::Failed
                    };
                    break Ended::Failed(status, e.code);
                }
                None => break Ended::Failed(Status::Failed, "broken_stream".to_owned()),
            };
            if !out.is_empty() && !checked {
                if !may_start(app, run, plan).await {
                    break Ended::Withheld;
                }
                checked = true;
            }
            show(run, out).await;
            if let Some(finish) = finish {
                break Ended::Finished(finish);
            }
        },
    };
    run.call_over(generating);
    // A reply that broke off may have a last word still held: it is shown, as it is recorded.
    let mut ended = ended;
    if matches!(ended, Ended::Failed(..)) {
        let rest = run.answer.as_mut().map(Answer::finish).unwrap_or_default();
        if !rest.is_empty() && !checked && !may_start(app, run, plan).await {
            ended = Ended::Withheld;
        } else {
            show(run, rest).await;
        }
    }
    let mut end = End::ok(sources.len(), usize::from(run.shown)).with(json!({
        "model": m.model, "reasoning": m.reasoning, "max_output_tokens": m.max_output_tokens,
    }));
    // A failed call that only has an estimate was cut off.
    let failed = !matches!(ended, Ended::Finished(_));
    run.model_heard(match &call {
        Some(c) => failed && c.estimated(),
        None => unreported,
    });
    if let Some(call) = call {
        let record = call.record("answer");
        // The record never holds an estimate as a count.
        let counted = !call.estimated();
        end.cost_nano = record.cost_nano;
        end.retries = Some(record.attempts.saturating_sub(1));
        run.answer_tokens = counted.then_some(record.output_tokens);
        if let Some(p) = &mut run.trace.prompt {
            p.tokens = counted.then_some(record.input_tokens);
        }
        run.trace.used.model_reported = record.model_reported.clone();
        run.trace.used.pinned = call.pinned;
        if !call.is(&m.provider, &m.model, &m.revision) {
            let reason = format!(
                "the model layer answered with {}/{}, not the release's {}/{}",
                record.provider, record.model, m.provider, m.model
            );
            run.decide(
                "fallback_used",
                "other_model",
                reason,
                Some(StageName::Generate),
            );
            run.trace.degraded.push(StageName::Generate.as_str());
            run.titles
                .instead
                .push((StageName::Generate.as_str(), "another model"));
        }
        run.trace.calls.push(record);
    }
    let refused = run.answer.as_ref().is_some_and(Answer::not_in_sources);
    let stop = |run: &mut Run, reason: &'static str| {
        run.titles.stopped = Some(reason);
        run.decide(
            "stopped_early",
            "stopped",
            reason,
            Some(StageName::Generate),
        );
    };
    match ended {
        Ended::Withheld => {
            run.close(StageName::Generate, end).await;
            return false;
        }
        Ended::Finished(finish) => {
            let by_model = refused || (finish == "refused" && !run.shown);
            run.finish = match finish.as_str() {
                "stop" => "stop",
                "length" => "length",
                "refused" => "refused",
                _ => "broken",
            };
            if by_model {
                run.finish = "refused";
                run.trace.outcome = Outcome::Refused;
                run.titles.refused_because = Some("refused_by_model");
            } else if !run.shown {
                stop(run, "empty_answer");
                run.trace.outcome = Outcome::Error;
                run.trace.error_code = Some("models_unavailable".to_owned());
                end = End {
                    status: Status::Failed,
                    error_code: Some("empty_answer".to_owned()),
                    ..end
                };
            } else if finish == "stop" {
                run.trace.outcome = Outcome::Answered;
                // Nothing shown yet would have skipped the check before the first token.
            } else {
                stop(
                    run,
                    if finish == "length" {
                        "length"
                    } else {
                        "refused"
                    },
                );
                run.trace.outcome = Outcome::Incomplete;
            }
        }
        Ended::Failed(status, code) => {
            end.status = status;
            end.error_code = Some(code.clone());
            if status == Status::TimedOut {
                run.decide(
                    "stage_timeout",
                    "timed_out",
                    "generation passed its budget",
                    Some(StageName::Generate),
                );
            }
            let reason = match code.as_str() {
                "deadline" => "deadline",
                "rate_limited" => "rate_limited",
                "broken_stream" | "provider_error" => "broken_stream",
                _ => "models_unavailable",
            };
            stop(run, reason);
            if run.shown {
                run.trace.outcome = Outcome::Incomplete;
            } else {
                run.trace.outcome = Outcome::Error;
                let code = match reason {
                    "deadline" | "rate_limited" => reason,
                    _ => "models_unavailable",
                };
                run.trace.error_code = Some(code.to_owned());
            }
        }
    }
    run.close(StageName::Generate, end).await;
    run.trace.outcome != Outcome::Error
}
