//! Search, fusion, the second access check, reranking, packing and the refusal check.

use std::sync::atomic::Ordering;
use std::time::Duration;

use serde_json::json;
use tokio::time::{Instant, timeout_at};

use super::{End, Plan, Run};
use crate::app::App;
use crate::canonical::sha256_hex;
use crate::model::{Ask, ModelError};
use crate::retrieval::{self, Candidate, Packed, Verdict, Weights};
use crate::store::db::Chunk;
use crate::store::{Hit, IndexRef, SearchError, Sparse};
use crate::trace::{Fate, Outcome, Passage, Span, StageName, Status};
use crate::writer::{Blob, Source};

/// `contracts/model-layer.md`: a rerank call takes at most this many texts.
const RERANK_LIMIT: usize = 200;
/// How much earlier than the gateway the model layer's rerank deadline falls.
const QUEUE_REPLY: Duration = Duration::from_millis(100);
/// How many passages a refusal shows when none was packed.
const NEAREST: usize = 3;

/// A passage that may be read, with its text, in fused order.
pub struct Found {
    /// Index into the trace's passages.
    at: usize,
    chunk: Chunk,
}

/// What generation is to do.
pub struct Selection {
    pub answer: bool,
    /// The passages to show: those in the prompt, or the nearest ones for a refusal.
    pub sources: Vec<Chunk>,
}

type Search = Option<Result<Vec<Hit>, SearchError>>;

impl<'a> Ask<'a> {
    pub(super) fn of(app: &'a App, run: &'a Run, plan: &Plan, until: Instant) -> Self {
        let (purpose, budget) = if run.trace.kind == "eval" {
            ("eval", &app.settings.eval_budget)
        } else {
            ("live", &app.settings.budget)
        };
        Self {
            request_id: &run.trace.trace_id,
            purpose,
            org_id: &run.trace.org_id,
            release_id: &run.trace.used.release_id,
            local_only: plan.scope.local_models_only(),
            budget,
            deadline: until.saturating_duration_since(Instant::now()),
        }
    }
}

fn search_end(result: &Search, limit: u64) -> End {
    let settings = json!({ "limit": limit });
    match result {
        Some(Ok(hits)) => End::ok(1, hits.len()).with(settings),
        Some(Err(_)) => End::failed(Status::Failed, "search_failed").with(settings),
        None => End::failed(Status::TimedOut, "deadline").with(settings),
    }
}

/// A stage that can be done without gets at most half the time left, so that giving up on it
/// still leaves time to answer.
fn share(run: &Run, budget: Duration) -> Duration {
    budget.min(run.deadline.saturating_duration_since(Instant::now()) / 2)
}

/// Records that a stage fell back, so the answer is marked degraded.
fn fell_back(run: &mut Run, stage: StageName, status: Status, to: &'static str) {
    if status == Status::TimedOut {
        run.decide(
            "stage_timeout",
            "timed_out",
            "the stage passed its budget",
            Some(stage),
        );
    }
    run.decide(
        "fallback_used",
        to,
        "the stage did not return a result",
        Some(stage),
    );
    run.trace.degraded.push(stage.as_str());
    run.titles.instead.push((stage.as_str(), to));
}

fn fail(run: &mut Run, code: &'static str) {
    // Whatever gave up, running out of time is the reason the caller needs.
    let code = if Instant::now() >= run.deadline {
        "deadline"
    } else {
        code
    };
    run.trace.outcome = Outcome::Error;
    run.trace.error_code = Some(code.to_owned());
    run.titles.stopped = Some(code);
}

/// Embeds the question and runs both searches side by side, then reads what was found from
/// Postgres under row security. `None` when the request has already failed.
pub async fn retrieve(app: &App, run: &mut Run, plan: &Plan) -> Option<Vec<Found>> {
    let index = IndexRef {
        collection: plan.collection.clone(),
        index_id: run.trace.used.index_id.clone(),
    };
    let limits = &plan.manifest.index_settings;
    let (dense, keyword) = match app.vectors.scoped(&plan.scope, &index, plan.as_of_day) {
        None => {
            for stage in [StageName::Embed, StageName::Dense, StageName::Keyword] {
                run.skip(stage, "no_groups").await;
            }
            (Vec::new(), Vec::new())
        }
        Some(search) => {
            let embed_until = run.open(StageName::Embed, share(run, app.settings.budgets.embed));
            let keyword_until = run.open(StageName::Keyword, app.settings.budgets.search);
            run.open(StageName::Dense, app.settings.budgets.search);
            let started = Instant::now();
            // Until both branches are done, one of them always has a call outstanding.
            let searching = run.call_starts();
            run.model_sent();
            let ask = Ask::of(app, run, plan, embed_until);
            let pinned = &plan.manifest.embedding;
            let sparse = &plan.manifest.sparse;
            let sparse = Sparse {
                k1_milli: sparse.k1_milli,
                b_milli: sparse.b_milli,
                language: sparse.language.clone(),
            };
            let search_budget = app.settings.budgets.search;
            let deadline = run.deadline;
            let by_meaning = async {
                let embedded =
                    timeout_at(embed_until, app.models.embed(&ask, &plan.question)).await;
                let at = Instant::now();
                let embedded = match embedded {
                    Ok(Ok((v, call)))
                        if call.is(&pinned.provider, &pinned.model, &pinned.revision) =>
                    {
                        Ok((v, call))
                    }
                    // Vectors from another model can't be compared with the index.
                    Ok(Ok((_, call))) => Err((
                        Status::Failed,
                        "model_mismatch".to_owned(),
                        Some(Box::new(call)),
                        false,
                    )),
                    Ok(Err(ModelError {
                        code,
                        call,
                        unreported,
                    })) => {
                        let status = if code == "deadline" {
                            Status::TimedOut
                        } else {
                            Status::Failed
                        };
                        // A failed call that only has an estimate was cut off.
                        let unreported = unreported || call.as_ref().is_some_and(|c| c.estimated());
                        Err((status, code, call, unreported))
                    }
                    Err(_) => Err((Status::TimedOut, "deadline".to_owned(), None, true)),
                };
                match embedded {
                    Ok((vector, call)) => {
                        let until = deadline.min(at + search_budget);
                        let found = timeout_at(
                            until,
                            search.dense(vector, limits.dense_limit, limits.hnsw_ef),
                        )
                        .await
                        .ok();
                        (Ok(call), at, found, Instant::now())
                    }
                    Err(e) => (Err(e), at, None, at),
                }
            };
            let by_words = async {
                let found = timeout_at(
                    keyword_until,
                    search.keyword(&plan.question, &sparse, limits.keyword_limit),
                )
                .await
                .ok();
                (found, Instant::now())
            };
            let ((embedded, embedded_at, dense, dense_at), (keyword, keyword_at)) =
                tokio::join!(by_meaning, by_words);
            run.call_over(searching);

            run.model_heard(matches!(&embedded, Err((.., true))));
            let embed_ok = embedded.is_ok();
            let end = match &embedded {
                Ok(call) => {
                    let record = call.record("embed");
                    let mut end = End::ok(1, 1);
                    end.cost_nano = record.cost_nano;
                    end.retries = Some(record.attempts.saturating_sub(1));
                    run.trace.calls.push(record);
                    end
                }
                Err((status, code, call, _)) => {
                    if let Some(call) = call {
                        run.trace.calls.push(call.record("embed"));
                    }
                    End::failed(*status, code)
                }
            };
            let embed_status = end.status;
            // Judged by the clock, not by what came back: the vector client has a timeout of its
            // own, and its error can arrive instead of ours. Without a vector, meaning search ran
            // out of time if the embedding did.
            let dense_out_of_time = if embed_ok {
                dense_at >= deadline.min(embedded_at + search_budget)
            } else {
                embed_status == Status::TimedOut
            };
            let out_of_time = dense_out_of_time && keyword_at >= keyword_until;
            run.close_at(StageName::Embed, started, embedded_at, end)
                .await;
            if !embed_ok {
                run.close_at(
                    StageName::Dense,
                    embedded_at,
                    embedded_at,
                    End::skipped("no_vector"),
                )
                .await;
                fell_back(run, StageName::Embed, embed_status, "keyword search only");
            } else {
                let end = search_end(&dense, limits.dense_limit);
                let status = end.status;
                run.close_at(StageName::Dense, embedded_at, dense_at, end)
                    .await;
                if status != Status::Ok {
                    fell_back(run, StageName::Dense, status, "keyword search only");
                }
            }
            let end = search_end(&keyword, limits.keyword_limit);
            let status = end.status;
            run.close_at(StageName::Keyword, started, keyword_at, end)
                .await;
            if status != Status::Ok {
                fell_back(run, StageName::Keyword, status, "meaning search only");
            }
            let dense = dense.and_then(Result::ok);
            let keyword = keyword.and_then(Result::ok);
            if dense.is_none() && keyword.is_none() {
                let code = if out_of_time {
                    "deadline"
                } else if embed_ok {
                    "internal"
                } else {
                    "models_unavailable"
                };
                fail(run, code);
                return None;
            }
            (dense.unwrap_or_default(), keyword.unwrap_or_default())
        }
    };
    fuse_and_load(app, run, plan, dense, keyword).await
}

async fn fuse_and_load(
    app: &App,
    run: &mut Run,
    plan: &Plan,
    dense: Vec<Hit>,
    keyword: Vec<Hit>,
) -> Option<Vec<Found>> {
    run.open(StageName::Fusion, Duration::from_secs(1));
    let f = &plan.manifest.fusion;
    let weights = Weights {
        dense_bp: f.dense_weight_bp,
        keyword_bp: f.keyword_weight_bp,
        k: f.k,
    };
    let ids = |hits: &[Hit]| hits.iter().map(|h| h.chunk_id.clone()).collect::<Vec<_>>();
    let fused = retrieval::fuse(&ids(&dense), &ids(&keyword), weights);
    for (rank, item) in (1u32..).zip(&fused) {
        let by = |hits: &[Hit]| hits.iter().find(|h| h.chunk_id == item.chunk_id).cloned();
        let (d, k) = (by(&dense), by(&keyword));
        run.trace.passages.push(Passage {
            chunk_id: item.chunk_id.clone(),
            dense_rank: item.dense_rank,
            dense_score: d.map(|h| h.score),
            keyword_rank: item.keyword_rank,
            keyword_score: k.map(|h| h.score),
            fused_rank: Some(rank),
            fused_points: Some(item.score),
            ..Passage::default()
        });
    }
    let end = End::ok(dense.len() + keyword.len(), fused.len()).with(json!({
        "dense_weight_bp": f.dense_weight_bp, "keyword_weight_bp": f.keyword_weight_bp, "k": f.k,
    }));
    run.close(StageName::Fusion, end).await;

    let until = run.open(StageName::AccessFilter, app.settings.budgets.load);
    let wanted: Vec<String> = fused.iter().map(|f| f.chunk_id.clone()).collect();
    let loaded = if wanted.is_empty() {
        Ok(Ok(Default::default()))
    } else {
        let call = run.call_starts();
        let loaded = timeout_at(until, app.db.chunks(&plan.scope, &wanted)).await;
        run.call_over(call);
        loaded
    };
    // Without the second check nothing may be shown.
    let Ok(Ok(mut chunks)) = loaded else {
        run.close(
            StageName::AccessFilter,
            End::failed(Status::Failed, "load_failed"),
        )
        .await;
        fail(run, "internal");
        return None;
    };
    let mut found = Vec::new();
    let (mut blocked, mut removed) = (Vec::new(), 0);
    for (at, passage) in run.trace.passages.iter_mut().enumerate() {
        let Some(chunk) = chunks.remove(&passage.chunk_id) else {
            passage.fate = Fate::AccessBlocked;
            blocked.push(passage.chunk_id.clone());
            continue;
        };
        let tombstoned = plan.scope.tombstones().iter().any(|t| {
            t.document_id == chunk.document_id
                && t.version.as_ref().is_none_or(|v| *v == chunk.version)
        });
        passage.document_id = chunk.document_id.to_string();
        passage.version = chunk.version.clone();
        if tombstoned {
            passage.fate = Fate::Removed;
            removed += 1;
            continue;
        }
        passage.text_ref = sha256_hex(chunk.text.as_bytes());
        passage.spans = chunk
            .spans
            .iter()
            .map(|&(start, end)| Span { start, end })
            .collect();
        passage.tokens = chunk.tokens;
        passage.matched_words = retrieval::matched_words(&plan.question, &chunk.text);
        passage.page = chunk.page;
        passage.boxes = (!chunk.boxes.is_empty()).then(|| chunk.boxes.clone());
        run.titles.by_chunk.insert(
            chunk.chunk_id.clone(),
            (chunk.title.clone(), chunk.superseded),
        );
        run.blobs.push(Blob {
            kind: "passage",
            document: Some(Source {
                document_id: passage.document_id.clone(),
                version: passage.version.clone(),
            }),
            text: chunk.text.clone(),
        });
        found.push(Found { at, chunk });
    }
    if !blocked.is_empty() {
        // The vector filter and row security should always agree.
        app.access_blocked
            .fetch_add(blocked.len() as u64, Ordering::SeqCst);
        // The record can't name the document, so the chunk IDs here are how to find it.
        tracing::error!(
            trace_id = run.trace.trace_id,
            chunk_ids = blocked.join(","),
            "row security refused passages the search returned"
        );
    }
    let mut end = End::ok(wanted.len(), found.len()).with(json!({
        "groups": plan.scope.groups().len(),
        "tombstones": plan.scope.tombstones().len(),
    }));
    end.dropped = vec![("access_blocked", blocked.len()), ("removed", removed)];
    run.close(StageName::AccessFilter, end).await;
    Some(found)
}

/// Reranks, packs and applies the refusal check.
pub async fn select(app: &App, run: &mut Run, plan: &Plan, mut found: Vec<Found>) -> Selection {
    let m = &plan.manifest;
    let reranked = rerank(app, run, plan, &mut found).await;
    let kept = found.len().min(m.reranker.keep);
    for f in found.iter().skip(kept) {
        if let Some(p) = run.trace.passages.get_mut(f.at) {
            // One that was never ranked wasn't dropped by the reranker: its fused rank was too low.
            p.fate = if reranked && p.rerank_score.is_some() {
                Fate::DroppedByReranker
            } else {
                Fate::NotRetrievedFarEnough
            };
        }
    }
    let beyond_keep = found.len() - kept;
    let rest = found.split_off(kept);

    run.open(StageName::Pack, Duration::from_secs(1));
    let spans: Vec<Vec<(u64, u64)>> = found.iter().map(|f| f.chunk.spans.clone()).collect();
    let ids: Vec<String> = found
        .iter()
        .map(|f| f.chunk.document_id.to_string())
        .collect();
    let candidates: Vec<Candidate<'_>> = found
        .iter()
        .zip(&spans)
        .zip(&ids)
        .map(|((f, spans), document_id)| Candidate {
            document_id,
            version: &f.chunk.version,
            spans,
            tokens: f.chunk.tokens,
        })
        .collect();
    let packing = retrieval::pack(&candidates, m.token_budget);
    let mut packed = Vec::new();
    let mut others = Vec::new();
    let (mut over, mut duplicate) = (0, 0);
    let mut best: Option<u32> = None;
    for (f, how) in found.into_iter().zip(packing) {
        let Some(p) = run.trace.passages.get_mut(f.at) else {
            continue;
        };
        match how {
            Packed::At(position) => {
                p.fate = Fate::InPrompt;
                p.prompt_position = Some(position);
                best = best.max(p.rerank_score);
                run.packed_texts
                    .push(format!("{}\n{}", f.chunk.context, f.chunk.text));
                run.packed_chunks.push(f.chunk.chunk_id.clone());
                packed.push(f.chunk);
            }
            Packed::OverBudget => {
                p.fate = Fate::OverBudget;
                over += 1;
                others.push(f.chunk);
            }
            Packed::Duplicate => {
                p.fate = Fate::Duplicate;
                duplicate += 1;
            }
        }
    }
    let mut end = End::ok(kept + beyond_keep, packed.len()).with(json!({
        "token_budget": m.token_budget, "keep": m.reranker.keep,
        "evidence_tokens": packed.iter().map(|c| c.tokens).sum::<u64>(),
    }));
    end.dropped = vec![
        (
            if reranked {
                "dropped_by_reranker"
            } else {
                "beyond_keep"
            },
            beyond_keep,
        ),
        ("over_budget", over),
        ("duplicate", duplicate),
    ];
    run.close(StageName::Pack, end).await;

    run.open(StageName::Refusal, Duration::from_secs(1));
    run.trace.best_score = best;
    let line = m.refusal_threshold;
    let verdict = retrieval::refusal(
        packed.len(),
        best,
        line,
        m.reranker.degraded_policy == "answer",
    );
    let (result, reason, why) = match verdict {
        Verdict::Answer if best.is_some() => ("answer", "the best score reaches the line", None),
        Verdict::Answer => ("answer", "no reranker score; the release says answer", None),
        Verdict::LowScore => (
            "refuse",
            "the best score is under the line",
            Some("refused_low_score"),
        ),
        Verdict::DegradedPolicy => (
            "refuse",
            "no reranker score; the release says refuse",
            Some("refused_degraded"),
        ),
        Verdict::NothingPacked => (
            "refuse",
            "no passage reached the prompt",
            Some("refused_nothing_found"),
        ),
    };
    run.decide("answer_or_refuse", result, reason, Some(StageName::Refusal));
    if let Some(d) = run.trace.decisions.last_mut() {
        d.value = best.map(i64::from);
        d.line = Some(line);
    }
    run.titles.refused_because = why;
    let count = packed.len();
    run.close(
        StageName::Refusal,
        End::ok(count, usize::from(why.is_none())),
    )
    .await;

    let answer = why.is_none();
    if !answer {
        others.extend(rest.into_iter().map(|f| f.chunk));
        if packed.is_empty() {
            packed = others;
        }
        packed.truncate(NEAREST);
    }
    Selection {
        answer,
        sources: packed,
    }
}

/// Orders `found` by the reranker. On failure the fused order stays and the answer is degraded.
async fn rerank(app: &App, run: &mut Run, plan: &Plan, found: &mut [Found]) -> bool {
    let pinned = &plan.manifest.reranker;
    if pinned.provider == "none" || pinned.model == "none" {
        let mut end = End::skipped("release_has_no_reranker");
        end.out_count = Some(found.len().min(pinned.keep));
        let now = Instant::now();
        run.close_at(StageName::Rerank, now, now, end).await;
        return false;
    }
    if found.is_empty() {
        run.skip(StageName::Rerank, "no_candidates").await;
        return false;
    }
    let until = run.open(StageName::Rerank, share(run, app.settings.budgets.rerank));
    let wanted = pinned.candidates.unwrap_or(RERANK_LIMIT);
    let sent = found.len().min(wanted.clamp(1, RERANK_LIMIT));
    let texts: Vec<String> = found
        .iter()
        .take(sent)
        .map(|f| match f.chunk.context.as_str() {
            "" => f.chunk.text.clone(),
            context => format!("{context}\n{}", f.chunk.text),
        })
        .collect();
    let texts: Vec<&str> = texts.iter().map(String::as_str).collect();
    let call = run.call_starts();
    run.model_sent();
    let mut ask = Ask::of(app, run, plan, until);
    // The model layer gives up a moment first, so its reply can still say how long the wait was.
    ask.deadline = ask.deadline.saturating_sub(QUEUE_REPLY);
    let outcome = timeout_at(until, app.models.rerank(&ask, &plan.question, &texts)).await;
    run.call_over(call);
    run.model_heard(match &outcome {
        Ok(Ok(_)) => false,
        Ok(Err(e)) => e.unreported || e.call.as_ref().is_some_and(|c| c.sent() && c.estimated()),
        Err(_) => true,
    });
    let waited = match &outcome {
        Ok(Ok((_, call))) => Some(call.waited_ms()),
        Ok(Err(e)) => e.call.as_ref().map(|c| c.waited_ms()),
        Err(_) => None,
    };
    let mut settings = json!({ "model": pinned.model, "keep": pinned.keep, "candidates": sent });
    if let (Some(ms), Some(map)) = (waited, settings.as_object_mut()) {
        map.insert("waited_ms".to_owned(), ms.into());
    }
    let failed = match outcome {
        Ok(Ok((scores, call))) if call.is(&pinned.provider, &pinned.model, &pinned.revision) => {
            for (f, score) in found.iter().zip(&scores) {
                if let Some(p) = run.trace.passages.get_mut(f.at) {
                    p.rerank_score = Some(*score);
                }
            }
            let passages = &run.trace.passages;
            let key = |f: &Found| {
                let p = passages.get(f.at);
                let score = p.and_then(|p| p.rerank_score);
                (std::cmp::Reverse(score), p.and_then(|p| p.fused_rank))
            };
            // Passages past the limit have no score and so sort last.
            found.sort_by_key(key);
            for (rank, f) in (1u32..).zip(found.iter().take(sent)) {
                if let Some(p) = run.trace.passages.get_mut(f.at) {
                    p.rerank_rank = Some(rank);
                }
            }
            let record = call.record("rerank");
            // The metrics replay packing from this count, so it must be exact.
            let mut end = End::ok(sent, found.len().min(pinned.keep)).with(settings);
            end.cost_nano = record.cost_nano;
            end.retries = Some(record.attempts.saturating_sub(1));
            run.trace.calls.push(record);
            run.close(StageName::Rerank, end).await;
            return true;
        }
        Ok(Ok((_, call))) => {
            run.trace.calls.push(call.record("rerank"));
            (Status::Failed, "model_mismatch".to_owned())
        }
        Ok(Err(e)) => {
            if let Some(call) = e.call.as_ref().filter(|c| c.sent()) {
                run.trace.calls.push(call.record("rerank"));
            }
            let status = if e.code == "deadline" {
                Status::TimedOut
            } else {
                Status::Failed
            };
            (status, e.code)
        }
        Err(_) => (Status::TimedOut, "deadline".to_owned()),
    };
    let (status, code) = failed;
    let mut end = End::failed(status, &code).with(settings);
    end.in_count = Some(sent);
    end.out_count = Some(found.len().min(pinned.keep));
    run.close(StageName::Rerank, end).await;
    fell_back(run, StageName::Rerank, status, "the order before reranking");
    false
}
