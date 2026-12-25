//! Batches. Their state lives beside the spending record and survives a restart.
//! The order of writes means a crash can lose a result for a while, but never pay twice.

use std::collections::HashMap;
use std::io::Write;
use std::os::unix::fs::OpenOptionsExt;
use std::path::{Path, PathBuf};
use std::sync::Arc;
use std::time::Duration;

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value, json};
use tokio::sync::Mutex;
use uuid::Uuid;

use crate::adapters::{AdapterError, BatchPoll, BatchState, ItemResult, Target};
use crate::api::{ApiError, Code, Generate, Shared, Source, Usage, parse_request};
use crate::config::{Feature, Price};
use crate::ledger::{Ledger, LedgerError, now_ms};
use crate::service::{
    App, check_generate, cost, entry, estimate, ledger_error, new_call, worst_cost,
};

const MAX_ITEMS: usize = 5_000;
/// Time allowed for one provider request while following a batch.
const STEP: Duration = Duration::from_secs(60);

#[derive(Clone, Serialize, Deserialize, PartialEq, Eq)]
#[serde(rename_all = "snake_case")]
enum Phase {
    Prepared,
    Uploaded(String),
    /// A create was sent, or is about to be. It is never sent again from here.
    Submitting,
    Submitted(String),
    Finished,
}

#[derive(Clone, Serialize, Deserialize)]
struct Item {
    id: String,
    worst: u64,
    input: u64,
    max_output: u64,
}

#[derive(Clone, Serialize, Deserialize)]
struct Record {
    id: Uuid,
    request_id: String,
    connection: String,
    phase: Phase,
    state: BatchState,
    reservation: Option<Uuid>,
    price: Price,
    submitted_ms: u64,
    completed: usize,
    failed: usize,
    items: Vec<Item>,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Submit {
    items: Vec<Map<String, Value>>,
}

#[derive(Default)]
struct Index {
    records: HashMap<Uuid, Record>,
    by_request: HashMap<String, Uuid>,
}

pub struct Batches {
    /// `None` when there is nowhere trustworthy to keep state.
    dir: Option<PathBuf>,
    index: Mutex<Index>,
    wake: tokio::sync::Notify,
}

/// Write, flush, rename, flush the folder: the file is either old or new, never half.
fn write_atomic(dir: &Path, name: &str, data: &[u8]) -> std::io::Result<()> {
    let temp = dir.join(format!("{name}.tmp"));
    let mut file = std::fs::OpenOptions::new()
        .write(true)
        .create(true)
        .truncate(true)
        .mode(0o600)
        .open(&temp)?;
    file.write_all(data)?;
    file.sync_all()?;
    std::fs::rename(&temp, dir.join(name))?;
    std::fs::File::open(dir)?.sync_all()
}

fn load(dir: &Path) -> Option<Index> {
    std::fs::create_dir_all(dir).ok()?;
    let mut index = Index::default();
    for file in std::fs::read_dir(dir).ok()? {
        let path = file.ok()?.path();
        let name = path.file_name()?.to_str()?;
        if name.ends_with(".json") && !name.ends_with(".results.json") {
            let record: Record = serde_json::from_slice(&std::fs::read(&path).ok()?).ok()?;
            index
                .by_request
                .insert(record.request_id.clone(), record.id);
            index.records.insert(record.id, record);
        }
    }
    Some(index)
}

fn unavailable() -> ApiError {
    ledger_error(LedgerError::Unavailable)
}

impl Batches {
    pub fn open(dir: Option<PathBuf>, ledger: &Arc<Ledger>) -> Arc<Self> {
        // One unreadable record disables batches: skipping it could let it be paid for again.
        let loaded = dir.and_then(|d| match load(&d) {
            Some(index) => Some((d, index)),
            None => {
                tracing::error!("batch state cannot be read: batches are refused");
                None
            }
        });
        let (dir, index) = match loaded {
            Some((d, i)) => (Some(d), i),
            None => (None, Index::default()),
        };
        for record in index.records.values().filter(|r| !r.state.finished()) {
            if let Some(id) = record.reservation {
                ledger.adopt(id);
            }
        }
        Arc::new(Self {
            dir,
            index: Mutex::new(index),
            wake: tokio::sync::Notify::new(),
        })
    }

    fn save(dir: &Path, record: &Record) -> Result<(), ApiError> {
        let data = serde_json::to_vec(record).map_err(|_| unavailable())?;
        write_atomic(dir, &format!("{}.json", record.id), &data).map_err(|_| {
            tracing::error!(batch_id = %record.id, "cannot write batch state");
            unavailable()
        })
    }

    pub async fn submit(&self, app: &App, body: &[u8]) -> Result<Uuid, ApiError> {
        let (shared, request) = parse_request::<Submit>(body)?;
        let dir = self.dir.as_deref().ok_or_else(unavailable)?;
        // Held to the end, so two submits of one request_id cannot both reserve.
        let mut index = self.index.lock().await;
        if let Some(id) = index.by_request.get(&shared.request_id) {
            return Ok(*id);
        }
        if request.items.is_empty() || request.items.len() > MAX_ITEMS {
            return Err(ApiError::bad("items must hold 1 to 5,000 requests"));
        }
        let (record, lines) = self.prepare(app, &shared, request.items)?;
        let reserved = record
            .items
            .iter()
            .fold(0u64, |sum, i| sum.saturating_add(i.worst));
        let conn = app
            .settings
            .connections
            .get(&record.connection)
            .ok_or_else(unavailable)?;
        let mut record = record;
        let paid = conn.paid();
        let owner = entry(record.id, &record.connection, conn, &shared);
        let reservation = match app.ledger.reserve(owner, reserved, paid) {
            Ok(r) => Some(r),
            Err(e) if paid => return Err(ledger_error(e)),
            Err(_) => None,
        };
        record.reservation = reservation.as_ref().map(|r| r.id);
        let written = write_atomic(dir, &format!("{}.input.jsonl", record.id), lines.as_bytes())
            .map_err(|_| unavailable())
            .and_then(|()| Self::save(dir, &record));
        if let Err(error) = written {
            // Nothing was sent, so the money can be given back.
            if let Some(r) = reservation {
                r.release();
            }
            return Err(error);
        }
        if let Some(r) = reservation {
            r.keep();
        }
        let id = record.id;
        index.by_request.insert(shared.request_id.clone(), id);
        index.records.insert(id, record);
        self.wake.notify_one();
        Ok(id)
    }

    fn prepare(
        &self,
        app: &App,
        shared: &Shared,
        raw: Vec<Map<String, Value>>,
    ) -> Result<(Record, String), ApiError> {
        let mut items = Vec::with_capacity(raw.len());
        let mut lines = String::new();
        let mut seen = std::collections::HashSet::new();
        let mut chosen: Option<String> = None;
        let mut price = Price::default();
        for (position, mut fields) in raw.into_iter().enumerate() {
            let bad = |m| ApiError::bad(m).at(position);
            let id = match fields.remove("item_id") {
                Some(Value::String(s)) if !s.is_empty() && s.len() <= 64 => s,
                _ => return Err(bad("each item needs an item_id of 1 to 64 bytes")),
            };
            if !seen.insert(id.clone()) {
                return Err(bad("item_id is repeated"));
            }
            let r: Generate = serde_json::from_value(Value::Object(fields))
                .map_err(|_| bad("an item does not match the contract"))?;
            if r.stream
                || matches!(
                    r.job,
                    crate::config::Job::Embed | crate::config::Job::Rerank
                )
            {
                return Err(bad("batch items are non-streamed generate requests"));
            }
            let (name, conn) = app.route(r.job, shared).map_err(|e| e.at(position))?;
            if chosen.get_or_insert_with(|| name.to_owned()) != name {
                return Err(bad("all items of a batch must use one connection"));
            }
            if !conn.has(Feature::Batch) {
                return Err(ApiError::new(
                    Code::UnsupportedOption,
                    "this connection does not take batches",
                ));
            }
            let input = check_generate(conn, &r).map_err(|e| e.at(position))?;
            app.check_access(name, conn, shared)?;
            price = conn.batch_price.unwrap_or(conn.price);
            let target = Target {
                conn,
                key: None,
                attempt: 1,
            };
            let line = app.adapter(conn.adapter).batch_line(&target, &id, &r);
            lines.push_str(&line.to_string());
            lines.push('\n');
            items.push(Item {
                id,
                worst: worst_cost(&price, input, r.max_output_tokens),
                input,
                max_output: r.max_output_tokens,
            });
        }
        let record = Record {
            id: Uuid::now_v7(),
            request_id: shared.request_id.clone(),
            connection: chosen.unwrap_or_default(),
            phase: Phase::Prepared,
            state: BatchState::Queued,
            reservation: None,
            price,
            submitted_ms: 0,
            completed: 0,
            failed: 0,
            items,
        };
        Ok((record, lines))
    }

    async fn record(&self, id: Uuid) -> Result<Record, ApiError> {
        if self.dir.is_none() {
            return Err(unavailable());
        }
        let index = self.index.lock().await;
        index
            .records
            .get(&id)
            .cloned()
            .ok_or_else(|| ApiError::bad("there is no such batch"))
    }

    pub async fn status(&self, id: Uuid) -> Result<Value, ApiError> {
        let r = self.record(id).await?;
        Ok(json!({
            "batch_id": r.id,
            "state": r.state,
            "counts": { "total": r.items.len(), "completed": r.completed, "failed": r.failed },
        }))
    }

    pub async fn results(&self, id: Uuid) -> Result<Value, ApiError> {
        let r = self.record(id).await?;
        let results = match &self.dir {
            Some(dir) if r.state.finished() => {
                std::fs::read(dir.join(format!("{id}.results.json")))
                    .ok()
                    .and_then(|d| serde_json::from_slice(&d).ok())
                    .ok_or_else(unavailable)?
            }
            _ => json!([]),
        };
        Ok(json!({ "batch_id": id, "state": r.state, "results": results }))
    }

    pub fn spawn_poller(self: Arc<Self>, app: Arc<App>) {
        tokio::spawn(async move {
            loop {
                let open: Vec<Record> = {
                    let index = self.index.lock().await;
                    index
                        .records
                        .values()
                        .filter(|r| !r.state.finished())
                        .cloned()
                        .collect()
                };
                for record in open {
                    self.advance(&app, record).await;
                }
                tokio::select! {
                    () = tokio::time::sleep(app.tunables.batch_poll) => {}
                    () = self.wake.notified() => {}
                }
            }
        });
    }

    async fn commit(&self, record: &Record) -> bool {
        let Some(dir) = &self.dir else { return false };
        if Self::save(dir, record).is_err() {
            return false;
        }
        self.index
            .lock()
            .await
            .records
            .insert(record.id, record.clone());
        true
    }

    /// Takes one batch as far as it will go right now. Only the poller calls this.
    async fn advance(&self, app: &App, mut record: Record) {
        let Some(dir) = self.dir.clone() else { return };
        let Some(conn) = app.settings.connections.get(&record.connection) else {
            return;
        };
        // With paid calls off or no record, a paid batch waits and the provider is not contacted.
        if conn.paid() && (!app.paid_calls_on || !app.ledger.available()) {
            return;
        }
        // Nothing is sent without its money on record, for example after the record was replaced.
        let unsent = matches!(record.phase, Phase::Prepared | Phase::Uploaded(_));
        if conn.paid() && unsent && !record.reservation.is_some_and(|r| app.ledger.is_open(r)) {
            tracing::error!(batch_id = %record.id, "no open reservation: the batch is not sent");
            return self.fail(app, record, false).await;
        }
        let key = app.keys.get(&record.connection);
        if conn.key_env.is_some() && key.is_none() {
            return;
        }
        let adapter = app.adapter(conn.adapter);
        let target = Target {
            conn,
            key,
            attempt: 1,
        };
        let marker = record.id.to_string();
        let input_path = dir.join(format!("{}.input.jsonl", record.id));
        loop {
            match record.phase.clone() {
                Phase::Prepared => {
                    let Ok(lines) = std::fs::read_to_string(&input_path) else {
                        return;
                    };
                    match timed(adapter.batch_upload(&target, lines)).await {
                        Ok(file) => record.phase = Phase::Uploaded(file),
                        Err(e) if e.retryable || !e.reached => return,
                        // The batch itself was never created, so nothing can be billed.
                        Err(_) => return self.abandon(app, record).await,
                    }
                }
                Phase::Uploaded(file) => {
                    record.phase = Phase::Submitting;
                    record.submitted_ms = now_ms();
                    if !self.commit(&record).await {
                        return;
                    }
                    match timed(adapter.batch_create(&target, &file, &marker)).await {
                        Ok(id) => {
                            record.phase = Phase::Submitted(id);
                            record.state = BatchState::Running;
                        }
                        // A clear refusal: it does not exist. Final, and nothing is billed.
                        Err(e) if e.rejected => return self.abandon(app, record).await,
                        // Never connected: safe to send again next time.
                        Err(e) if !e.reached => {
                            record.phase = Phase::Uploaded(file);
                            self.commit(&record).await;
                            return;
                        }
                        // It may exist. Look for it later; never create it again.
                        Err(_) => return,
                    }
                }
                Phase::Submitting => match timed(adapter.batch_find(&target, &marker)).await {
                    Ok(Some(id)) => {
                        record.phase = Phase::Submitted(id);
                        record.state = BatchState::Running;
                    }
                    Ok(None) => {
                        let age =
                            Duration::from_millis(now_ms().saturating_sub(record.submitted_ms));
                        if age > app.tunables.batch_lost_after {
                            self.fail(app, record, true).await;
                        }
                        return;
                    }
                    Err(_) => return,
                },
                Phase::Submitted(id) => {
                    let Ok(lines) = std::fs::read_to_string(&input_path) else {
                        return;
                    };
                    if let Ok(BatchPoll::Finished {
                        state,
                        nothing_ran,
                        items,
                    }) = timed(adapter.batch_poll(&target, &id, &lines)).await
                    {
                        self.finish(app, record, state, !nothing_ran, items).await;
                    }
                    return;
                }
                Phase::Finished => return,
            }
            if !self.commit(&record).await {
                return;
            }
        }
    }

    /// The provider has no such batch and never will: release the money and fail it.
    async fn abandon(&self, app: &App, record: Record) {
        if record
            .reservation
            .is_some_and(|r| app.ledger.release(r).is_err())
        {
            return;
        }
        self.fail(app, record, false).await;
    }

    async fn fail(&self, app: &App, record: Record, billable: bool) {
        self.finish(app, record, BatchState::Failed, billable, Vec::new())
            .await;
    }

    /// Results, then money, then state. Repeating any of it after a crash changes nothing.
    /// `billable` says whether an item the provider says nothing about costs its worst case.
    async fn finish(
        &self,
        app: &App,
        mut record: Record,
        state: BatchState,
        billable: bool,
        items: Vec<(String, ItemResult)>,
    ) {
        let Some(dir) = self.dir.clone() else { return };
        let Some(conn) = app.settings.connections.get(&record.connection) else {
            return;
        };
        let mut found: HashMap<String, ItemResult> = HashMap::new();
        for (id, result) in items {
            // If an item is listed twice, an answer (which carries usage) wins.
            if matches!(result, ItemResult::Answered(_)) || !found.contains_key(&id) {
                found.insert(id, result);
            }
        }
        let mut total = 0u64;
        let mut results = Vec::with_capacity(record.items.len());
        (record.completed, record.failed) = (0, 0);
        for item in &record.items {
            let (out, unanswered) = match found.remove(&item.id) {
                Some(ItemResult::Answered(o)) => (Ok(o), 0),
                Some(ItemResult::Rejected(code)) => (Err(code), 0),
                Some(ItemResult::Expired) => (Err(Code::Deadline), 0),
                Some(ItemResult::Unreadable) => (Err(Code::ProviderError), item.worst),
                None => (
                    Err(Code::ProviderError),
                    if billable { item.worst } else { 0 },
                ),
            };
            let usage = out.as_ref().ok().and_then(|o| o.usage);
            // An answer without reported usage is charged its worst case.
            let spent = match &out {
                Ok(_) => usage.map_or(item.worst, |t| cost(&record.price, &t)),
                Err(_) => unanswered,
            };
            total = total.saturating_add(spent);
            results.push(match out {
                Ok(o) => {
                    record.completed += 1;
                    let mut call = new_call(record.id, conn);
                    call.model_reported = o.model_reported;
                    call.cost_nano = spent;
                    call.usage = Usage {
                        tokens: usage.unwrap_or_else(|| estimate(item.input, item.max_output)),
                        source: usage.map_or(Source::Estimate, |_| Source::Provider),
                    };
                    json!({ "item_id": item.id, "text": o.text, "finish": o.finish, "call": call })
                }
                Err(code) => {
                    record.failed += 1;
                    let error = ApiError::new(code, "this item has no result");
                    json!({ "item_id": item.id, "error": error })
                }
            });
        }
        let data = Value::Array(results).to_string();
        if write_atomic(
            &dir,
            &format!("{}.results.json", record.id),
            data.as_bytes(),
        )
        .is_err()
        {
            return;
        }
        // A reservation already released is left alone: settling is a no-op.
        if let Some(id) = record.reservation
            && app.ledger.settle(id, total, None).is_err()
            && conn.paid()
        {
            return;
        }
        record.phase = Phase::Finished;
        record.state = state;
        if self.commit(&record).await {
            tracing::info!(batch_id = %record.id, completed = record.completed, failed = record.failed, cost_nano = total, "batch finished");
            // Request text is not kept once it is no longer needed.
            let _ = std::fs::remove_file(dir.join(format!("{}.input.jsonl", record.id)));
        }
    }
}

async fn timed<T>(step: impl Future<Output = Result<T, AdapterError>>) -> Result<T, AdapterError> {
    tokio::time::timeout(STEP, step).await.unwrap_or_else(|_| {
        Err(AdapterError::bad_answer(
            "the provider did not answer in time",
        ))
    })
}
