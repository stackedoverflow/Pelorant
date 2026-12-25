//! Answers already given, kept in memory for a while (`contracts/retrieval.md`, "Cache key").
//!
//! An entry is only a starting point. `pipeline/replay.rs` checks again, for the person asking,
//! everything the key can't say before any of it is shown.

use std::sync::Arc;
use std::time::Duration;

use moka::sync::Cache;
use serde_json::Value;

use crate::trace::Trace;

pub struct Entry {
    /// The record of the request that produced the answer.
    pub trace: Trace,
    /// The `delta` and `citation` events, as sent.
    pub events: Vec<(&'static str, Value)>,
    pub prompt: String,
    pub answer: String,
    /// `Db::readable_mark` as it was before retrieval.
    pub mark: String,
    /// Whether only local models were allowed to see the text when it was answered.
    pub local_only: bool,
}

impl Entry {
    /// Roughly what the entry holds in memory: its texts and its record as JSON.
    fn size(&self) -> u32 {
        let record = serde_json::to_string(&self.trace).map_or(0, |s| s.len());
        let events: usize = self.events.iter().map(|e| e.1.to_string().len()).sum();
        u32::try_from(record + events + self.prompt.len() + self.answer.len()).unwrap_or(u32::MAX)
    }
}

pub struct Answers(Cache<String, Arc<Entry>>);

impl Answers {
    /// `bytes` of 0 keeps nothing.
    pub fn new(bytes: u64, keep: Duration) -> Self {
        Self(
            Cache::builder()
                .max_capacity(bytes)
                .time_to_live(keep)
                .weigher(|_, entry: &Arc<Entry>| entry.size())
                .build(),
        )
    }

    pub fn enabled(&self) -> bool {
        self.0.policy().max_capacity() > Some(0)
    }

    pub fn get(&self, key: &str) -> Option<Arc<Entry>> {
        self.0.get(key)
    }

    pub fn put(&self, key: String, entry: Entry) {
        // The store evicts in the background, so an entry too big for it would be served until
        // it did.
        if Some(u64::from(entry.size())) <= self.0.policy().max_capacity() {
            self.0.insert(key, Arc::new(entry));
        }
    }

    pub fn forget(&self, key: &str) {
        self.0.invalidate(key);
    }

    /// Bytes held, once pending housekeeping is done.
    pub fn held(&self) -> u64 {
        self.0.run_pending_tasks();
        self.0.weighted_size()
    }
}
