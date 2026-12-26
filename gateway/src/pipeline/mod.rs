//! The query path (SPEC 3): search, fuse, check access, rerank, pack, decide, generate, cite.

mod generate;
mod prompt;
mod replay;
mod retrieve;
mod run;

use std::collections::HashSet;
use std::sync::Arc;
use std::time::Duration;

use tokio::sync::mpsc;
use tokio::time::Instant;

use crate::app::App;
use crate::auth::VerifiedScope;
use crate::cache::Entry;
use crate::trace::{Fate, Outcome, StageName};
use crate::writer::Job;

pub use run::{End, Event, Run, message};

/// The longest an access check may take, and the time kept back from generation for the last
/// one. An answer whose check doesn't finish is not shown, so a busy database needs some room.
const RECHECK: Duration = Duration::from_secs(2);
/// The backstop fires just after the deadline, so a stage's own timeout reports first.
const GRACE: Duration = Duration::from_millis(50);

/// The release manifest, as far as answering needs it.
#[derive(serde::Deserialize)]
pub struct Manifest {
    pub embedding: Model,
    pub sparse: SparseSettings,
    pub index_settings: IndexSettings,
    pub fusion: Fusion,
    pub reranker: Reranker,
    pub prompt: PromptRef,
    pub generation: Generation,
    pub refusal_threshold: i64,
    pub token_budget: u64,
}

#[derive(serde::Deserialize)]
pub struct Model {
    pub provider: String,
    pub model: String,
    pub revision: String,
}

#[derive(serde::Deserialize)]
pub struct SparseSettings {
    pub k1_milli: u32,
    pub b_milli: u32,
    pub language: String,
}

#[derive(serde::Deserialize)]
pub struct IndexSettings {
    pub dense_limit: u64,
    pub keyword_limit: u64,
    pub hnsw_ef: u64,
}

#[derive(serde::Deserialize)]
pub struct Fusion {
    pub dense_weight_bp: u32,
    pub keyword_weight_bp: u32,
    pub k: u32,
}

#[derive(serde::Deserialize)]
pub struct Reranker {
    pub provider: String,
    pub model: String,
    pub revision: String,
    pub keep: usize,
    /// How many passages are sent to be ranked. Releases made before the field send them all.
    #[serde(default)]
    pub candidates: Option<usize>,
    pub degraded_policy: String,
}

#[derive(serde::Deserialize)]
pub struct PromptRef {
    pub prompt_id: String,
    pub sha256: String,
}

#[derive(serde::Deserialize)]
pub struct Generation {
    pub provider: String,
    pub model: String,
    pub revision: String,
    pub reasoning: String,
    pub max_output_tokens: u64,
    pub temperature_milli: Option<u32>,
}

/// Everything settled before `accepted`.
pub struct Plan {
    pub scope: VerifiedScope,
    pub manifest: Manifest,
    pub collection: String,
    pub prompt_body: String,
    pub question: String,
    /// Whole days since 1970-01-01.
    pub as_of_day: i64,
    /// Set for the requests that may use and fill the answer cache.
    pub cache: Option<Cacheable>,
}

pub struct Cacheable {
    pub key: String,
    /// `Db::readable_mark` from before retrieval. Without it nothing is read or stored.
    pub mark: Option<String>,
}

/// The document versions whose text the caller has been given.
fn used(run: &Run) -> Vec<(uuid::Uuid, String)> {
    run.trace.used_documents()
}

/// Asks the database again whether every used document is still readable. `None` when it could
/// not be asked, which callers treat as a refusal.
async fn recheck(app: &App, run: &mut Run, plan: &Plan, when: &'static str) -> Option<bool> {
    let used = used(run);
    let until = run.deadline.min(Instant::now() + RECHECK);
    let scope = &plan.scope;
    let call = run.call_starts();
    let asked = app
        .db
        .still_readable(scope.org_id(), scope.user_id(), scope.domain_id(), &used);
    let readable: Option<HashSet<String>> = tokio::time::timeout_at(until, asked)
        .await
        .ok()
        .and_then(Result::ok);
    run.call_over(call);
    let Some(readable) = readable else {
        run.decide(
            "access_recheck",
            "unverifiable",
            format!("{when}: the check did not finish"),
            None,
        );
        return None;
    };
    let mut lost = 0;
    for p in &mut run.trace.passages {
        if !p.text_ref.is_empty() && !readable.contains(&p.document_id) {
            if p.prompt_position.is_some() {
                lost += 1;
            }
            p.fate = Fate::Removed;
        }
    }
    let result = if lost == 0 { "unchanged" } else { "removed" };
    run.decide(
        "access_recheck",
        result,
        format!("{when}: {lost} used passages out of reach"),
        None,
    );
    if let Some(d) = run.trace.decisions.last_mut() {
        d.value = Some(lost);
    }
    Some(lost == 0)
}

/// Answers from the cache when it can, otherwise from the sources. False when the run already
/// has its final outcome.
async fn respond(app: &App, run: &mut Run, plan: &Plan) -> bool {
    match &plan.cache {
        Some(Cacheable {
            key,
            mark: Some(mark),
        }) => {
            if replay::replay(app, run, plan, key, mark).await {
                return true;
            }
        }
        Some(_) => run.decide(
            "cache_miss",
            "not_checked",
            "the readable documents could not be listed",
            None,
        ),
        None => {}
    }
    let Some(found) = retrieve::retrieve(app, run, plan).await else {
        return false;
    };
    let decision = retrieve::select(app, run, plan, found).await;
    generate::answer(app, run, plan, decision).await
}

/// Keeps a whole, sound answer for the next person who may have it. Refusals are not kept:
/// access granted a moment later should be able to answer them.
fn store(app: &App, run: &Run, plan: &Plan) {
    let t = &run.trace;
    let sound = t.outcome == Outcome::Answered
        && t.complete
        && t.degraded.is_empty()
        && t.cached_from.is_none()
        && !t.passages.iter().any(|p| p.fate == Fate::AccessBlocked);
    let (
        Some(Cacheable {
            key,
            mark: Some(mark),
        }),
        true,
    ) = (&plan.cache, sound)
    else {
        return;
    };
    let text = |kind| run.blobs.iter().find(|b| b.kind == kind);
    let (Some(prompt), Some(answer)) = (text("prompt"), text("answer")) else {
        return;
    };
    app.answers.put(
        key.clone(),
        Entry {
            trace: t.clone(),
            events: run.sent.clone(),
            prompt: prompt.text.clone(),
            answer: answer.text.clone(),
            mark: mark.clone(),
            local_only: plan.scope.local_models_only(),
        },
    );
}

async fn steps(app: &App, run: &mut Run, plan: &Plan) {
    if !respond(app, run, plan).await {
        return;
    }
    // The end check: whatever was shown must still be the caller's to see.
    if !used(run).is_empty() && run.trace.outcome != Outcome::AccessRemoved {
        match recheck(app, run, plan, "at the end").await {
            Some(true) => {}
            found => {
                run.titles.unconfirmed = found.is_none();
                run.trace.outcome = Outcome::AccessRemoved;
            }
        }
    }
}

/// Runs one accepted request to its record and its last event.
pub async fn execute(app: Arc<App>, mut run: Run, plan: Plan, events: mpsc::Sender<Event>) {
    let backstop = run.deadline + GRACE;
    let stopped = tokio::select! {
        () = steps(&app, &mut run, &plan) => None,
        // Dropping the pipeline closes every upstream connection, which cancels the work there.
        () = events.closed() => Some("client_disconnected"),
        () = tokio::time::sleep_until(backstop) => Some("deadline"),
    };
    run.finalise(stopped);
    // Before `done`, so the same question asked on reading it finds the answer.
    store(&app, &run, &plan);
    app.writer.submit(Job {
        org: plan.scope.org_id(),
        user: plan.scope.user_id(),
        trace: run.trace.clone(),
        blobs: std::mem::take(&mut run.blobs),
    });
    tracing::info!(
        trace_id = run.trace.trace_id,
        outcome = run.trace.outcome.as_str(),
        total_us = run.trace.total_us,
        slowest = run
            .trace
            .slowest_stage()
            .unwrap_or(StageName::Auth.as_str()),
        "answered a request"
    );
    run.finish_stream().await;
    // Last, and only queues: a collector can't hold up an answer.
    if let Some(telemetry) = &app.telemetry {
        telemetry.export(&run.trace);
    }
}
