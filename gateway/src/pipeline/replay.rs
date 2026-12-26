//! Serving a stored answer. The cache key covers the organisation, domain, release, groups,
//! removals, date and question; this checks the rest for the person asking now, and writes a
//! record that says what was reused and from where.

use std::collections::HashMap;

use tokio::time::timeout_at;

use super::generate::{may_start, send_sources};
use super::{End, Plan, Run};
use crate::app::App;
use crate::cache::Entry;
use crate::store::db::Chunk;
use crate::trace::{Outcome, StageName, Status};
use crate::writer::{Blob, Source};

/// Every passage the stored answer read, loaded again under row security for this caller.
/// `Err` says why the entry can't be used.
async fn read_again(
    app: &App,
    run: &mut Run,
    plan: &Plan,
    entry: &Entry,
    mark: &str,
) -> Result<HashMap<String, Chunk>, &'static str> {
    if entry.mark != mark {
        return Err("the documents the asker may read have changed");
    }
    if plan.scope.local_models_only() && !entry.local_only {
        return Err("the organisation now allows only local models");
    }
    let ids: Vec<String> = entry
        .trace
        .passages
        .iter()
        .filter(|p| !p.text_ref.is_empty())
        .map(|p| p.chunk_id.clone())
        .collect();
    let until = run.open(StageName::AccessFilter, app.settings.budgets.load);
    let call = run.call_starts();
    let loaded = timeout_at(until, app.db.chunks(&plan.scope, &ids)).await;
    run.call_over(call);
    let Ok(Ok(chunks)) = loaded else {
        return Err("its sources could not be checked");
    };
    let gone = |c: &Chunk| {
        plan.scope.tombstones().iter().any(|t| {
            t.document_id == c.document_id && t.version.as_ref().is_none_or(|v| *v == c.version)
        })
    };
    if chunks.len() != ids.len() || chunks.values().any(gone) {
        return Err("a source it read is no longer readable");
    }
    Ok(chunks)
}

/// Stages whose work is taken from the stored answer.
const REUSED: [StageName; 9] = [
    StageName::Embed,
    StageName::Dense,
    StageName::Keyword,
    StageName::Fusion,
    StageName::Rerank,
    StageName::Pack,
    StageName::Refusal,
    StageName::Generate,
    StageName::Citations,
];

/// Returns false when there is nothing usable stored, and the question is to be answered.
pub async fn replay(app: &App, run: &mut Run, plan: &Plan, key: &str, mark: &str) -> bool {
    let Some(entry) = app.answers.get(key) else {
        run.decide("cache_miss", "no_entry", "nothing is stored for it", None);
        return false;
    };
    let mut chunks = match read_again(app, run, plan, &entry, mark).await {
        Ok(chunks) => chunks,
        Err(why) => {
            app.answers.forget(key);
            run.decide("cache_miss", "not_usable", why, None);
            return false;
        }
    };
    let source = &entry.trace;
    run.decide(
        "cache_hit",
        source.trace_id.clone(),
        format!(
            "same organisation, domain, release, groups, removals, date and question; \
             all {} passages it read were checked again",
            chunks.len()
        ),
        None,
    );
    run.trace.cached_from = Some(source.trace_id.clone());
    run.titles.cached_at = Some(source.started_at.clone());
    run.trace.used = source.used.clone();
    run.trace.best_score = source.best_score;
    run.trace.passages = source.passages.clone();
    let filtered = chunks.len();
    for p in &run.trace.passages {
        let Some(chunk) = chunks.get(&p.chunk_id) else {
            continue;
        };
        run.titles
            .by_chunk
            .insert(p.chunk_id.clone(), (chunk.title.clone(), chunk.superseded));
        run.blobs.push(Blob {
            kind: "passage",
            document: Some(Source {
                document_id: p.document_id.clone(),
                version: p.version.clone(),
            }),
            text: chunk.text.clone(),
        });
    }
    run.close(StageName::AccessFilter, End::ok(filtered, filtered))
        .await;

    let mut packed: Vec<(u32, String)> = run
        .trace
        .passages
        .iter()
        .filter_map(|p| Some((p.prompt_position?, p.chunk_id.clone())))
        .collect();
    packed.sort();
    run.packed_chunks = packed.iter().map(|p| p.1.clone()).collect();
    let sources: Vec<Chunk> = packed.iter().filter_map(|p| chunks.remove(&p.1)).collect();
    send_sources(run, &sources).await;
    if !may_start(app, run, plan).await {
        return true;
    }
    run.trace.prompt = source.prompt.clone();
    // What the stored request decided along the way still explains this answer.
    let theirs = source
        .decisions
        .iter()
        .filter(|d| d.stage.is_some_and(|s| REUSED.contains(&s)));
    run.trace.decisions.extend(theirs.cloned());
    for name in REUSED {
        let before = source.stages.iter().find(|s| s.name == name);
        let count = |n: Option<u64>| n.and_then(|n| usize::try_from(n).ok());
        let now = tokio::time::Instant::now();
        let end = End {
            status: Status::Cached,
            in_count: count(before.and_then(|s| s.in_count)),
            out_count: count(before.and_then(|s| s.out_count)),
            ..End::default()
        };
        run.close_at(name, now, now, end).await;
    }
    run.blobs.push(Blob {
        kind: "prompt",
        document: None,
        text: entry.prompt.clone(),
    });
    run.blobs.push(Blob {
        kind: "answer",
        document: None,
        text: entry.answer.clone(),
    });
    run.trace.answer = source.answer.clone();
    run.trace.claims = source.claims.clone();
    run.trace.outcome = Outcome::Answered;
    for (name, data) in &entry.events {
        run.show(name, data.clone()).await;
    }
    true
}
