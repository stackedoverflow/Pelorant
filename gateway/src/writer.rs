//! Writes traces after the answer has gone, so recording never delays it. A record that can't
//! be written is logged with its ID, counted and shown by readiness: never dropped quietly.

use std::collections::{BTreeMap, HashSet};
use std::sync::atomic::{AtomicU64, Ordering};
use std::sync::{Arc, Mutex, PoisonError};
use std::time::{Duration, Instant};

use futures_util::StreamExt;
use moka::sync::Cache;
use tokio::sync::{Semaphore, mpsc};
use uuid::Uuid;

use crate::canonical::sha256_hex;
use crate::files::{Files, object_key};
use crate::store::db::Db;
use crate::trace::Trace;

const QUEUE: usize = 1024;
/// Each holds a database connection from a pool of this size.
pub const AT_ONCE: u32 = 16;
const FILES_AT_ONCE: usize = 8;
/// Every answer reads much the same passages, so a passage's file is not sent again for a while.
/// Deleting a document, or one version of it, may remove a text that another still holds, so what
/// is remembered holds only for that version and only until the organisation's next deletion.
const REMEMBERED: u64 = 50_000;
const REMEMBER_FOR: Duration = Duration::from_secs(300);
const TRIES: u32 = 3;
/// How long a lost record keeps readiness failing. It passes on its own, so a gateway that is
/// sent no traffic while unready still comes back.
const UNHEALTHY_FOR: Duration = Duration::from_secs(30);

/// The document version a passage came from.
pub struct Source {
    pub document_id: String,
    pub version: String,
}

/// A piece of text the record refers to by hash.
pub struct Blob {
    pub kind: &'static str,
    /// The document it came from, so it is not stored once that document is out of reach.
    pub document: Option<Source>,
    pub text: String,
}

pub struct Job {
    pub org: Uuid,
    pub user: Uuid,
    pub trace: Trace,
    pub blobs: Vec<Blob>,
}

#[derive(Default)]
pub struct Counters {
    pub written: AtomicU64,
    /// Records that could not be written at all.
    pub failed: AtomicU64,
    /// Text files that could not be stored; their record was still written.
    pub failed_files: AtomicU64,
    pub pending: AtomicU64,
    last_failed: Mutex<Option<Instant>>,
}

impl Counters {
    pub fn healthy(&self) -> bool {
        self.healthy_at(Instant::now())
    }

    fn healthy_at(&self, now: Instant) -> bool {
        let last = self
            .last_failed
            .lock()
            .unwrap_or_else(PoisonError::into_inner);
        last.is_none_or(|at| now.saturating_duration_since(at) >= UNHEALTHY_FOR)
    }

    fn failed_at(&self, at: Instant) {
        self.failed.fetch_add(1, Ordering::SeqCst);
        *self
            .last_failed
            .lock()
            .unwrap_or_else(PoisonError::into_inner) = Some(at);
    }
}

pub struct Writer {
    queue: mpsc::Sender<Job>,
    pub counters: Arc<Counters>,
}

impl Writer {
    pub fn start(db: Db, files: Arc<Files>) -> Self {
        let (queue, mut jobs) = mpsc::channel::<Job>(QUEUE);
        let counters = Arc::new(Counters::default());
        let shared = counters.clone();
        let stored: Stored = Cache::builder()
            .max_capacity(REMEMBERED)
            .time_to_live(REMEMBER_FOR)
            .build();
        tokio::spawn(async move {
            let slots = Arc::new(Semaphore::new(AT_ONCE as usize));
            while let Some(job) = jobs.recv().await {
                let Ok(slot) = slots.clone().acquire_owned().await else {
                    break;
                };
                let (db, files, counters) = (db.clone(), files.clone(), shared.clone());
                let stored = stored.clone();
                tokio::spawn(async move {
                    write(&db, &files, &stored, &counters, job).await;
                    counters.pending.fetch_sub(1, Ordering::SeqCst);
                    drop(slot);
                });
            }
        });
        Self { queue, counters }
    }

    pub fn submit(&self, job: Job) {
        self.counters.pending.fetch_add(1, Ordering::SeqCst);
        if let Err(full) = self.queue.try_send(job) {
            let job = full.into_inner();
            self.counters.pending.fetch_sub(1, Ordering::SeqCst);
            lost(&self.counters, &job.trace.trace_id, "the queue is full");
        }
    }

    /// Waits for queued records, for shutdown.
    pub async fn drain(&self, limit: Duration) {
        let done = async {
            while self.counters.pending.load(Ordering::SeqCst) > 0 {
                tokio::time::sleep(Duration::from_millis(10)).await;
            }
        };
        if tokio::time::timeout(limit, done).await.is_err() {
            let left = self.counters.pending.load(Ordering::SeqCst);
            tracing::error!(left, "stopped with traces still unwritten");
        }
    }
}

fn lost(counters: &Counters, trace_id: &str, why: &str) {
    counters.failed_at(Instant::now());
    tracing::error!(trace_id, why, "a trace could not be written");
}

/// Passage files sent lately, by `remembered`.
type Stored = Cache<String, ()>;

fn remembered(deletions: i64, from: &Source, object: &str) -> String {
    format!("{deletions}/{}/{}/{object}", from.document_id, from.version)
}

async fn write(db: &Db, files: &Files, stored: &Stored, counters: &Counters, mut job: Job) {
    let trace_id = job.trace.trace_id.clone();
    // Files already sent, so a later try sends only what is still missing.
    let mut sent = HashSet::new();
    for attempt in 1..=TRIES {
        let last = attempt == TRIES;
        match once(db, files, stored, counters, &mut job, &mut sent, last).await {
            Ok(()) => {
                counters.written.fetch_add(1, Ordering::SeqCst);
                return;
            }
            Err(why) if last => lost(counters, &trace_id, why),
            Err(why) => {
                tracing::warn!(trace_id, why, attempt, "retrying a trace write");
                tokio::time::sleep(Duration::from_millis(100 * u64::from(attempt))).await;
            }
        }
    }
}

/// The kind of file a text is stored as.
fn file_kind(blob: &Blob) -> &'static str {
    if blob.kind == "prompt" {
        "prompt"
    } else {
        "artifact"
    }
}

/// Sends the texts not yet in storage. Returns those still missing, each as its kind and hash.
async fn upload(
    files: &Files,
    stored: &Stored,
    org: &str,
    wrapped: &[u8],
    deletions: i64,
    blobs: &[Blob],
    sent: &mut HashSet<String>,
) -> Vec<(&'static str, String)> {
    let key = files.data_key(org, wrapped).ok();
    // One file per distinct text.
    let wanted: BTreeMap<String, (&Blob, String, Option<String>)> = blobs
        .iter()
        .map(|blob| {
            let hash = sha256_hex(blob.text.as_bytes());
            let name = object_key(org, file_kind(blob), &hash);
            let seen = blob
                .document
                .as_ref()
                .map(|from| remembered(deletions, from, &name));
            (name, (blob, hash, seen))
        })
        .filter(|(name, (_, _, seen))| {
            !sent.contains(name) && !seen.as_ref().is_some_and(|k| stored.contains_key(k))
        })
        .collect();
    let Some(key) = key else {
        tracing::error!("the organisation's key does not open");
        return wanted
            .into_values()
            .map(|(blob, hash, _)| (file_kind(blob), hash))
            .collect();
    };
    // Several at a time: one after another, the files of a record took longer than requests
    // arrived, and records were lost to a full queue.
    let uploads: Vec<_> = wanted
        .iter()
        .map(|(name, what)| {
            let put = files.put(&key, name, what.0.text.as_bytes());
            async move { (put.await, name, what) }
        })
        .collect();
    let mut puts = futures_util::stream::iter(uploads).buffer_unordered(FILES_AT_ONCE);
    let mut missing = Vec::new();
    while let Some((put, name, (blob, hash, seen))) = puts.next().await {
        if put.is_ok() {
            sent.insert(name.clone());
            if let Some(seen) = seen {
                stored.insert(seen.clone(), ());
            }
        } else {
            missing.push((file_kind(blob), hash.clone()));
        }
    }
    missing
}

/// Says on the record which texts it could not keep, instead of pointing at files that aren't
/// there.
fn without(trace: &mut Trace, missing: &[(&'static str, String)]) {
    let gone = |kind: &str, reference: &mut String| {
        if missing
            .iter()
            .any(|(k, hash)| *k == kind && hash == reference)
        {
            reference.clear();
        }
    };
    gone("artifact", &mut trace.question_ref);
    for p in &mut trace.passages {
        gone("artifact", &mut p.text_ref);
    }
    if let Some(p) = &mut trace.prompt {
        gone("prompt", &mut p.text_ref);
    }
    if let Some(a) = &mut trace.answer {
        gone("artifact", &mut a.text_ref);
    }
    trace.missing.push("texts");
    trace.complete = false;
}

async fn once(
    db: &Db,
    files: &Files,
    stored: &Stored,
    counters: &Counters,
    job: &mut Job,
    sent: &mut HashSet<String>,
    last: bool,
) -> Result<(), &'static str> {
    let wrapped = db
        .data_key(job.org, job.user)
        .await
        .map_err(|_| "cannot read the organisation's key")?;
    let domain = job
        .trace
        .domain_id
        .parse()
        .map_err(|_| "the domain ID is not an ID")?;
    let used = job.trace.used_documents();
    // Held until the record is in, so no purge can look between this check and the insert.
    let mut tx = db
        .begin_record(job.org, job.user)
        .await
        .map_err(|_| "cannot reach the database")?;
    let readable = db
        .readable_in(&mut tx, domain, &used)
        .await
        .map_err(|_| "cannot check what the asker may still read")?;
    if job.trace.scrub(&readable) {
        // Only the question and text from documents still in reach are kept.
        job.blobs.retain(|b| match &b.document {
            Some(from) => readable.contains(&from.document_id),
            None => b.kind == "question",
        });
    }
    let org = job.org.to_string();
    let deletions = job.trace.access.tombstone_version;
    let missing = upload(files, stored, &org, &wrapped, deletions, &job.blobs, sent).await;
    // Who may read the record follows from the texts it used, stored or not.
    let documents = job.trace.documents();
    let mut record = job.trace.clone();
    if !missing.is_empty() {
        if !last {
            return Err("a text could not be stored");
        }
        counters
            .failed_files
            .fetch_add(missing.len() as u64, Ordering::SeqCst);
        tracing::error!(
            trace_id = record.trace_id,
            files = missing.len(),
            "texts could not be stored; the record says so"
        );
        without(&mut record, &missing);
    }
    db.insert_trace(tx, job.org, job.user, &record, &documents)
        .await
        .map_err(|_| "the database refused the record")
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn a_stored_text_is_remembered_for_one_version_and_until_the_next_deletion() {
        let from = |version: &str| Source {
            document_id: "d".to_owned(),
            version: version.to_owned(),
        };
        let first = remembered(4, &from("1"), "text");
        assert_eq!(first, remembered(4, &from("1"), "text"));
        assert_ne!(first, remembered(4, &from("2"), "text"));
        assert_ne!(first, remembered(5, &from("1"), "text"));
    }

    #[test]
    fn a_record_the_queue_has_no_room_for_is_counted_and_fails_readiness() {
        // Nothing takes from the queue, as when storage has stalled.
        let (queue, _jobs) = mpsc::channel(1);
        let counters = Arc::new(Counters::default());
        let writer = Writer {
            queue,
            counters: counters.clone(),
        };
        let job = || Job {
            org: Uuid::nil(),
            user: Uuid::nil(),
            trace: Trace::default(),
            blobs: Vec::new(),
        };
        writer.submit(job());
        assert!(counters.healthy());
        writer.submit(job());
        assert_eq!(counters.failed.load(Ordering::SeqCst), 1);
        assert_eq!(counters.pending.load(Ordering::SeqCst), 1);
        assert!(!counters.healthy(), "readiness says so");
    }

    #[test]
    fn a_lost_record_fails_readiness_for_thirty_seconds_and_no_longer() {
        let counters = Counters::default();
        let lost = Instant::now();
        assert!(counters.healthy_at(lost));
        counters.failed_at(lost);
        assert!(!counters.healthy_at(lost + Duration::from_secs(29)));
        assert!(counters.healthy_at(lost + Duration::from_secs(30)));
        assert_eq!(counters.failed.load(Ordering::SeqCst), 1, "the count stays");
    }
}
