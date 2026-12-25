//! Writes traces after the answer has gone, so recording never delays it. A record that can't
//! be written is logged with its ID, counted and shown by readiness: never dropped quietly.

use std::sync::Arc;
use std::sync::atomic::{AtomicBool, AtomicU64, Ordering};
use std::time::Duration;

use tokio::sync::{Semaphore, mpsc};
use uuid::Uuid;

use crate::canonical::sha256_hex;
use crate::files::{Files, object_key};
use crate::store::db::Db;
use crate::trace::Trace;

const QUEUE: usize = 1024;
const AT_ONCE: usize = 8;
const TRIES: u32 = 3;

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
    last_failed: AtomicBool,
}

impl Counters {
    pub fn healthy(&self) -> bool {
        !self.last_failed.load(Ordering::Relaxed)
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
        tokio::spawn(async move {
            let slots = Arc::new(Semaphore::new(AT_ONCE));
            while let Some(job) = jobs.recv().await {
                let Ok(slot) = slots.clone().acquire_owned().await else {
                    break;
                };
                let (db, files, counters) = (db.clone(), files.clone(), shared.clone());
                tokio::spawn(async move {
                    write(&db, &files, &counters, job).await;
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
    counters.failed.fetch_add(1, Ordering::SeqCst);
    counters.last_failed.store(true, Ordering::Relaxed);
    tracing::error!(trace_id, why, "a trace could not be written");
}

async fn write(db: &Db, files: &Files, counters: &Counters, mut job: Job) {
    let trace_id = job.trace.trace_id.clone();
    for attempt in 1..=TRIES {
        match once(db, files, counters, &mut job).await {
            Ok(()) => {
                counters.written.fetch_add(1, Ordering::SeqCst);
                counters.last_failed.store(false, Ordering::Relaxed);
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
            for blob in &job.blobs {
                let kind = if blob.kind == "prompt" {
                    "prompt"
                } else {
                    "artifact"
                };
                let name = object_key(&org, kind, &sha256_hex(blob.text.as_bytes()));
                if files.put(&key, &name, blob.text.as_bytes()).await.is_err() {
                    counters.failed_files.fetch_add(1, Ordering::SeqCst);
                    tracing::error!(trace_id = job.trace.trace_id, "a trace file was not stored");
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
