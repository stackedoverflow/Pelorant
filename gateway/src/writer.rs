//! Writes traces after the answer has gone, so recording never delays it. A record that can't
//! be written is logged with its ID, counted and shown by readiness: never dropped quietly.

use std::collections::BTreeMap;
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
const AT_ONCE: usize = 16;
const FILES_AT_ONCE: usize = 8;
/// Every answer reads much the same passages, so a passage's file is not sent again for a while.
/// Remembered per document: a text that returns under a new document, after the old one was
/// purged, is uploaded again.
const REMEMBERED: u64 = 50_000;
const REMEMBER_FOR: Duration = Duration::from_secs(300);
const TRIES: u32 = 3;
/// How long a lost record keeps readiness failing. It passes on its own, so a gateway that is
/// sent no traffic while unready still comes back.
const UNHEALTHY_FOR: Duration = Duration::from_secs(30);

/// A piece of text the record refers to by hash.
pub struct Blob {
    pub kind: &'static str,
    /// The document it came from, so it is not stored once that document is out of reach.
    pub document: Option<String>,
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
            let slots = Arc::new(Semaphore::new(AT_ONCE));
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

/// Passage files sent lately, as `document/object`.
type Stored = Cache<String, ()>;

async fn write(db: &Db, files: &Files, stored: &Stored, counters: &Counters, mut job: Job) {
    let trace_id = job.trace.trace_id.clone();
    for attempt in 1..=TRIES {
        match once(db, files, stored, counters, &mut job).await {
            Ok(()) => {
                counters.written.fetch_add(1, Ordering::SeqCst);
                return;
            }
            Err(why) if attempt == TRIES => lost(counters, &trace_id, why),
            Err(why) => {
                tracing::warn!(trace_id, why, attempt, "retrying a trace write");
                tokio::time::sleep(Duration::from_millis(100 * u64::from(attempt))).await;
            }
        }
    }
}

async fn once(
    db: &Db,
    files: &Files,
    stored: &Stored,
    counters: &Counters,
    job: &mut Job,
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
    let readable = db
        .still_readable(job.org, job.user, domain, &used)
        .await
        .map_err(|_| "cannot check what the asker may still read")?;
    if job.trace.scrub(&readable) {
        // Only the question and text from documents still in reach are kept.
        job.blobs.retain(|b| match &b.document {
            Some(d) => readable.contains(d),
            None => b.kind == "question",
        });
    }
    let org = job.org.to_string();
    match files.data_key(&org, &wrapped) {
        Ok(key) => {
            // One file per distinct text, several at a time: one after another, the files of a
            // record took longer than requests arrived, and records were lost to a full queue.
            let named: BTreeMap<String, (&str, Option<String>)> = job
                .blobs
                .iter()
                .map(|blob| {
                    let kind = if blob.kind == "prompt" {
                        "prompt"
                    } else {
                        "artifact"
                    };
                    let name = object_key(&org, kind, &sha256_hex(blob.text.as_bytes()));
                    let seen = blob.document.as_ref().map(|d| format!("{d}/{name}"));
                    (name, (blob.text.as_str(), seen))
                })
                .filter(|(_, (_, seen))| !seen.as_ref().is_some_and(|k| stored.contains_key(k)))
                .collect();
            let uploads: Vec<_> = named
                .iter()
                .map(|(name, (text, seen))| {
                    let put = files.put(&key, name, text.as_bytes());
                    async move { (put.await, seen) }
                })
                .collect();
            let mut puts = futures_util::stream::iter(uploads).buffer_unordered(FILES_AT_ONCE);
            while let Some((put, seen)) = puts.next().await {
                if put.is_err() {
                    counters.failed_files.fetch_add(1, Ordering::SeqCst);
                    tracing::error!(trace_id = job.trace.trace_id, "a trace file was not stored");
                } else if let Some(seen) = seen {
                    stored.insert(seen.clone(), ());
                }
            }
        }
        Err(_) => {
            counters.failed_files.fetch_add(1, Ordering::SeqCst);
            tracing::error!(
                trace_id = job.trace.trace_id,
                "the organisation's key does not open"
            );
        }
    }
    db.insert_trace(job.org, job.user, &job.trace)
        .await
        .map_err(|_| "the database refused the record")
}

#[cfg(test)]
mod tests {
    use super::*;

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
