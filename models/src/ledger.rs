//! The spending record: `$PELORANT_SPEND_DIR/ledger.jsonl`, one event per line.
//! Check and reserve happen under one lock. A paid reservation is flushed to disk before
//! the caller gets it back, so money is recorded before any byte reaches a provider.

use std::collections::{BTreeMap, HashMap};
use std::fs::{File, OpenOptions};
use std::io::{Read, Write};
use std::os::unix::fs::MetadataExt;
use std::path::{Path, PathBuf};
use std::sync::{Arc, Mutex, MutexGuard, PoisonError};

use serde::{Deserialize, Serialize};
use uuid::Uuid;

use crate::api::{Purpose, Usage};

/// What a reservation is for. Holds IDs and names only.
#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct Entry {
    pub call_id: Uuid,
    pub request_id: String,
    pub purpose: Purpose,
    pub budget: Option<String>,
    pub org_id: Option<String>,
    pub release_id: Option<String>,
    pub connection: String,
    pub model: String,
}

#[derive(Serialize, Deserialize)]
#[serde(tag = "event", rename_all = "snake_case")]
enum Event {
    Reserve {
        id: Uuid,
        at_ms: u64,
        amount_nano: u64,
        #[serde(flatten)]
        entry: Entry,
    },
    Settle {
        id: Uuid,
        at_ms: u64,
        amount_nano: u64,
        usage: Option<Usage>,
    },
    Release {
        id: Uuid,
        at_ms: u64,
    },
}

#[derive(Debug, PartialEq, Eq)]
pub enum LedgerError {
    OverBudget,
    Unavailable,
}

#[derive(Clone, Copy, Debug, Default, Serialize)]
pub struct Totals {
    pub spent: u64,
    pub reserved: u64,
}

struct Open {
    amount: u64,
    entry: Entry,
    /// Left over from an earlier run with no settlement, so it counts as spent.
    orphan: bool,
}

#[derive(Default)]
struct Book {
    open: HashMap<Uuid, Open>,
    settled: BTreeMap<(Option<String>, String, String), u64>,
}

impl Book {
    fn apply(&mut self, event: &Event, orphan: bool) -> bool {
        match event {
            Event::Reserve {
                id,
                amount_nano,
                entry,
                ..
            } => {
                let open = Open {
                    amount: *amount_nano,
                    entry: entry.clone(),
                    orphan,
                };
                self.open.insert(*id, open).is_none()
            }
            Event::Settle {
                id, amount_nano, ..
            } => self.open.remove(id).is_some_and(|o| {
                let e = o.entry;
                let purpose = format!("{:?}", e.purpose).to_lowercase();
                let slot = self
                    .settled
                    .entry((e.budget, purpose, e.model))
                    .or_default();
                *slot = slot.saturating_add(*amount_nano);
                true
            }),
            Event::Release { id, .. } => self.open.remove(id).is_some(),
        }
    }

    /// Spent plus reserved, for one budget or for everything.
    fn used(&self, budget: Option<&str>) -> u64 {
        let matches = |b: &Option<String>| budget.is_none() || b.as_deref() == budget;
        let settled = self
            .settled
            .iter()
            .filter(|(k, _)| matches(&k.0))
            .map(|(_, v)| *v);
        let open = self
            .open
            .values()
            .filter(|o| matches(&o.entry.budget))
            .map(|o| o.amount);
        settled.chain(open).fold(0, u64::saturating_add)
    }
}

/// Removes a half-written last line, keeping a copy of the file as it was.
fn cut_tail(file: &File, dir: &Path, data: &[u8], keep: usize) -> Result<(), &'static str> {
    let copy = dir.join(format!("ledger.jsonl.damaged-{}", now_ms()));
    OpenOptions::new()
        .write(true)
        .create_new(true)
        .open(&copy)
        .and_then(|mut out| out.write_all(data).and_then(|()| out.sync_all()))
        .and_then(|()| File::open(dir)?.sync_all())
        .map_err(|_| "cannot copy the damaged record")?;
    file.set_len(keep as u64)
        .and_then(|()| file.sync_all())
        .map_err(|_| "cannot cut the half-written line")?;
    tracing::warn!(
        copy = %copy.display(),
        bytes = data.len() - keep,
        "cut a half-written last line from the spending record"
    );
    Ok(())
}

struct Store {
    file: File,
    path: PathBuf,
    ino: u64,
    len: u64,
    book: Book,
}

impl Store {
    fn open(dir: &Path, init: bool) -> Result<Self, &'static str> {
        let path = dir.join("ledger.jsonl");
        if init {
            std::fs::create_dir_all(dir).map_err(|_| "cannot create the spend folder")?;
        }
        let created = init && !path.exists();
        let mut file = OpenOptions::new()
            .read(true)
            .append(true)
            .create(init)
            .open(&path)
            .map_err(|_| "cannot open the record (PELORANT_SPEND_INIT=yes creates a new one)")?;
        file.try_lock()
            .map_err(|_| "the record is locked by another process")?;
        if created {
            File::open(dir)
                .and_then(|d| d.sync_all())
                .map_err(|_| "cannot flush the spend folder")?;
        }
        let mut data = Vec::new();
        file.read_to_end(&mut data)
            .map_err(|_| "cannot read the record")?;
        let whole = data.iter().rposition(|b| *b == b'\n').map_or(0, |i| i + 1);
        let mut book = Book::default();
        for line in data[..whole].split_inclusive(|b| *b == b'\n') {
            let event: Event =
                serde_json::from_slice(line).map_err(|_| "a line cannot be parsed")?;
            if !book.apply(&event, true) {
                return Err("the record contradicts itself");
            }
        }
        // Every line before the tail is good. A tail that parses is not half-written.
        let tail = &data[whole..];
        if !tail.is_empty() {
            if serde_json::from_slice::<serde_json::Value>(tail).is_ok() {
                return Err("the last line has no line ending");
            }
            // Only the start of one of our own lines is half-written. Anything else is
            // damage, and cutting a file that is nothing but junk would reset the spending.
            const START: &[u8] = br#"{"event":""#;
            if !(tail.starts_with(START) || START.starts_with(tail)) {
                return Err("the record ends in something that is not a half-written line");
            }
            cut_tail(&file, dir, &data, whole)?;
        }
        let meta = file.metadata().map_err(|_| "cannot inspect the record")?;
        Ok(Self {
            file,
            ino: meta.ino(),
            len: meta.len(),
            path,
            book,
        })
    }

    fn append(&mut self, event: &Event, flush: bool) -> Result<(), &'static str> {
        // A record replaced or edited underneath us can no longer be trusted.
        let meta = std::fs::metadata(&self.path).map_err(|_| "the record has gone")?;
        if meta.ino() != self.ino || meta.len() != self.len {
            return Err("the record was changed by someone else");
        }
        let mut line = serde_json::to_vec(event).map_err(|_| "cannot encode an event")?;
        line.push(b'\n');
        self.file
            .write_all(&line)
            .map_err(|_| "cannot write the record")?;
        if flush {
            self.file
                .sync_data()
                .map_err(|_| "cannot flush the record")?;
        }
        self.len += line.len() as u64;
        self.book.apply(event, false);
        Ok(())
    }
}

#[derive(Serialize)]
pub struct Summary {
    pub lifetime_limit: u64,
    pub spent: u64,
    pub reserved: u64,
    pub remaining: u64,
    pub by_budget: BTreeMap<String, BudgetTotals>,
    pub by_purpose: BTreeMap<String, Totals>,
    pub by_model: BTreeMap<String, Totals>,
}

#[derive(Default, Serialize)]
pub struct BudgetTotals {
    pub limit: u64,
    pub spent: u64,
    pub reserved: u64,
}

pub struct Ledger {
    store: Mutex<Option<Store>>,
    lifetime: u64,
    budgets: BTreeMap<String, u64>,
}

pub fn now_ms() -> u64 {
    std::time::SystemTime::now()
        .duration_since(std::time::UNIX_EPOCH)
        .map_or(0, |d| d.as_millis() as u64)
}

impl Ledger {
    pub fn open(
        dir: Option<&Path>,
        init: bool,
        lifetime: u64,
        budgets: BTreeMap<String, u64>,
    ) -> Arc<Self> {
        let store = match dir.map(|d| Store::open(d, init)) {
            Some(Ok(store)) => Some(store),
            Some(Err(reason)) => {
                tracing::error!(
                    reason,
                    "spending record unavailable: paid calls are refused"
                );
                None
            }
            None => {
                tracing::warn!("PELORANT_SPEND_DIR is not set: paid calls are refused");
                None
            }
        };
        Arc::new(Self {
            store: Mutex::new(store),
            lifetime,
            budgets,
        })
    }

    fn lock(&self) -> MutexGuard<'_, Option<Store>> {
        self.store.lock().unwrap_or_else(PoisonError::into_inner)
    }

    /// Appends, and on any failure stops trusting the record for the rest of this run.
    fn write(slot: &mut Option<Store>, event: &Event, flush: bool) -> Result<(), LedgerError> {
        let store = slot.as_mut().ok_or(LedgerError::Unavailable)?;
        store.append(event, flush).map_err(|reason| {
            tracing::error!(
                reason,
                "spending record unavailable: paid calls are refused"
            );
            *slot = None;
            LedgerError::Unavailable
        })
    }

    pub fn available(&self) -> bool {
        let mut slot = self.lock();
        let healthy = slot.as_ref().is_some_and(|s| {
            std::fs::metadata(&s.path).is_ok_and(|m| m.ino() == s.ino && m.len() == s.len)
        });
        if !healthy {
            *slot = None;
        }
        healthy
    }

    /// Records the worst case of one call. `paid` calls are limit-checked and flushed to disk.
    pub fn reserve(
        self: &Arc<Self>,
        entry: Entry,
        amount: u64,
        paid: bool,
    ) -> Result<Reservation, LedgerError> {
        let mut slot = self.lock();
        let store = slot.as_ref().ok_or(LedgerError::Unavailable)?;
        if paid {
            let budget = entry.budget.as_deref().ok_or(LedgerError::OverBudget)?;
            let limit = *self.budgets.get(budget).ok_or(LedgerError::OverBudget)?;
            if store.book.used(None).saturating_add(amount) > self.lifetime
                || store.book.used(Some(budget)).saturating_add(amount) > limit
            {
                return Err(LedgerError::OverBudget);
            }
        }
        let id = Uuid::now_v7();
        let event = Event::Reserve {
            id,
            at_ms: now_ms(),
            amount_nano: amount,
            entry,
        };
        Self::write(&mut slot, &event, paid)?;
        drop(slot);
        Ok(Reservation {
            ledger: self.clone(),
            id,
            amount,
            open: true,
        })
    }

    /// Settles an open reservation. Settling twice does nothing.
    pub fn settle(&self, id: Uuid, amount: u64, usage: Option<Usage>) -> Result<(), LedgerError> {
        let mut slot = self.lock();
        let store = slot.as_ref().ok_or(LedgerError::Unavailable)?;
        let Some(open) = store.book.open.get(&id) else {
            return Ok(());
        };
        if amount > open.amount {
            tracing::warn!(
                reservation = %id, reserved = open.amount, actual = amount,
                "reported usage is above the reservation: recording the real amount"
            );
        }
        let flush = amount > 0 || open.amount > 0;
        let event = Event::Settle {
            id,
            at_ms: now_ms(),
            amount_nano: amount,
            usage,
        };
        Self::write(&mut slot, &event, flush)
    }

    /// Only for requests that certainly never reached the provider.
    /// Releasing a reservation that is no longer open does nothing.
    pub fn release(&self, id: Uuid) -> Result<(), LedgerError> {
        let mut slot = self.lock();
        let store = slot.as_ref().ok_or(LedgerError::Unavailable)?;
        let Some(open) = store.book.open.get(&id) else {
            return Ok(());
        };
        let flush = open.amount > 0;
        Self::write(
            &mut slot,
            &Event::Release {
                id,
                at_ms: now_ms(),
            },
            flush,
        )
    }

    /// A batch from an earlier run is being followed again, so its money is reserved, not spent.
    pub fn adopt(&self, id: Uuid) {
        if let Some(open) = self.lock().as_mut().and_then(|s| s.book.open.get_mut(&id)) {
            open.orphan = false;
        }
    }

    pub fn is_open(&self, id: Uuid) -> bool {
        self.lock()
            .as_ref()
            .is_some_and(|s| s.book.open.contains_key(&id))
    }

    pub fn summary(&self) -> Result<Summary, LedgerError> {
        if !self.available() {
            return Err(LedgerError::Unavailable);
        }
        let slot = self.lock();
        let book = &slot.as_ref().ok_or(LedgerError::Unavailable)?.book;
        let mut s = Summary {
            lifetime_limit: self.lifetime,
            spent: 0,
            reserved: 0,
            remaining: self.lifetime.saturating_sub(book.used(None)),
            by_budget: self
                .budgets
                .iter()
                .map(|(k, v)| {
                    (
                        k.clone(),
                        BudgetTotals {
                            limit: *v,
                            ..Default::default()
                        },
                    )
                })
                .collect(),
            by_purpose: BTreeMap::new(),
            by_model: BTreeMap::new(),
        };
        let settled = book
            .settled
            .iter()
            .map(|((b, p, m), v)| (b.clone(), p.clone(), m.clone(), *v, 0));
        let open = book.open.values().map(|o| {
            let e = &o.entry;
            let purpose = format!("{:?}", e.purpose).to_lowercase();
            let (spent, held) = if o.orphan {
                (o.amount, 0)
            } else {
                (0, o.amount)
            };
            (e.budget.clone(), purpose, e.model.clone(), spent, held)
        });
        for (budget, purpose, model, spent, reserved) in settled.chain(open) {
            s.spent += spent;
            s.reserved += reserved;
            if let Some(name) = budget {
                let t = s.by_budget.entry(name).or_default();
                t.spent += spent;
                t.reserved += reserved;
            }
            for t in [
                s.by_purpose.entry(purpose).or_default(),
                s.by_model.entry(model).or_default(),
            ] {
                t.spent += spent;
                t.reserved += reserved;
            }
        }
        Ok(s)
    }
}

/// Money set aside for one call. Dropping it (cancellation, timeout, panic) settles the
/// full amount, because the outcome is then unknown.
pub struct Reservation {
    ledger: Arc<Ledger>,
    pub id: Uuid,
    pub amount: u64,
    open: bool,
}

impl Reservation {
    pub fn settle(mut self, amount: u64, usage: Option<Usage>) {
        self.open = false;
        // A failed write leaves the reservation open, which already counts as spent.
        let _ = self.ledger.settle(self.id, amount, usage);
    }
    pub fn release(mut self) {
        self.open = false;
        let _ = self.ledger.release(self.id);
    }
    /// Leaves the reservation open for a batch to settle later.
    pub fn keep(mut self) -> Uuid {
        self.open = false;
        self.id
    }
}

impl Drop for Reservation {
    fn drop(&mut self) {
        if self.open {
            let _ = self.ledger.settle(self.id, self.amount, None);
        }
    }
}
