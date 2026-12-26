//! Routing, access checks, and the attempt loop that wraps every provider call in a reservation.

use std::collections::{BTreeMap, HashMap};
use std::future::Future;
use std::path::PathBuf;
use std::pin::Pin;
use std::sync::Arc;
use std::sync::atomic::{AtomicBool, Ordering};
use std::time::Duration;

use tokio::sync::{OwnedSemaphorePermit, Semaphore};
use tokio::time::Instant;
use uuid::Uuid;

use crate::adapters::openai::OpenAi;
use crate::adapters::stub::Stub;
use crate::adapters::tei::Tei;
use crate::adapters::{Adapter, AdapterError, Chunk, Secret, Target, TokenStream};
use crate::api::{
    ApiError, Attempt, Call, Code, Embed, Embedded, Generate, Generated, Purpose, Reasoning,
    Rerank, Reranked, Shared, Source, Timing, Tokens, Usage,
};
use crate::batch::Batches;
use crate::config::{AdapterKind, Connection, Feature, Job, Price, Settings};
use crate::ledger::{Entry, Ledger, LedgerError, Reservation};
use crate::tokens;

/// OpenAI's limit on the total input of one embeddings request.
const EMBED_REQUEST_TOKENS: u64 = 300_000;
/// How long a reranker that no longer has anyone waiting may still hold its turn. It can't be
/// told to stop, so its turn is free only when it answers; this is for one that never does.
const LONGEST_RERANK: Duration = Duration::from_secs(60);

pub struct Tunables {
    pub max_attempts: u32,
    pub retry_base: Duration,
    pub default_deadline: Duration,
    pub batch_poll: Duration,
    /// After this long, a batch submit that was never confirmed is given up.
    pub batch_lost_after: Duration,
}

pub struct App {
    pub settings: Settings,
    pub token: Secret,
    pub paid_calls_on: bool,
    pub keys: HashMap<String, Secret>,
    pub ledger: Arc<Ledger>,
    pub batches: Arc<Batches>,
    pub tunables: Tunables,
    /// One queue for each connection that has `at_once`. Tokio's is first come, first served.
    turns: HashMap<String, Arc<Semaphore>>,
    openai: OpenAi,
    tei: Tei,
    stub: Stub,
}

/// Every send is deliberate and accounted for: no redirects with the key, no hidden retries,
/// no proxy picked up from the environment.
fn client() -> Result<reqwest::Client, String> {
    reqwest::Client::builder()
        .redirect(reqwest::redirect::Policy::none())
        .retry(reqwest::retry::never())
        .no_proxy()
        .connect_timeout(Duration::from_secs(10))
        .build()
        .map_err(|_| "cannot start the HTTP client".to_owned())
}

/// The bearer token from `MODELS_TOKEN` or from the file `MODELS_TOKEN_FILE` names.
/// Error messages never show the value or the file's content.
fn token(env: &HashMap<String, String>) -> Result<Secret, String> {
    let value = match (env.get("MODELS_TOKEN"), env.get("MODELS_TOKEN_FILE")) {
        (Some(_), Some(_)) => {
            return Err("set MODELS_TOKEN or MODELS_TOKEN_FILE, not both".to_owned());
        }
        (Some(value), None) => value.clone(),
        (None, Some(path)) => std::fs::read_to_string(path)
            .map_err(|e| format!("cannot read the file in MODELS_TOKEN_FILE: {}", e.kind()))?,
        (None, None) => return Err("MODELS_TOKEN or MODELS_TOKEN_FILE must be set".to_owned()),
    };
    let value = value.trim();
    if value.is_empty() {
        return Err("the models token is empty".to_owned());
    }
    Ok(Secret::new(value.to_owned()))
}

impl App {
    pub fn new(config: &str, env: HashMap<String, String>) -> Result<Arc<Self>, String> {
        let settings = Settings::parse(config)?;
        // Load the tokenizer tables now, not inside the first call's deadline.
        tokens::count("");
        let get = |name: &str| env.get(name).map(|v| v.trim()).filter(|v| !v.is_empty());
        let token = token(&env)?;
        let number = |name: &str, default: u64| match get(name) {
            None => Ok(default),
            Some(v) => v
                .parse()
                .map_err(|_| format!("{name} must be a whole number")),
        };
        let millis = |name, default| number(name, default).map(Duration::from_millis);
        let tunables = Tunables {
            max_attempts: number("PELORANT_MAX_ATTEMPTS", 3)?.clamp(1, 10) as u32,
            retry_base: millis("PELORANT_RETRY_BASE_MS", 500)?,
            default_deadline: millis("PELORANT_DEFAULT_DEADLINE_MS", 60_000)?,
            batch_poll: millis("PELORANT_BATCH_POLL_MS", 15_000)?,
            batch_lost_after: millis("PELORANT_BATCH_LOST_AFTER_MS", 25 * 3_600_000)?,
        };
        let keys = settings
            .connections
            .iter()
            .filter_map(|(name, c)| {
                let key = get(c.key_env.as_deref()?)?;
                Some((name.clone(), Secret::new(key.to_owned())))
            })
            .collect();
        let spend_dir = get("PELORANT_SPEND_DIR").map(PathBuf::from);
        let ledger = Ledger::open(
            spend_dir.as_deref(),
            get("PELORANT_SPEND_INIT") == Some("yes"),
            settings.lifetime_limit,
            settings.budgets.clone(),
        );
        // The batch folder is only trusted when this process holds the record's lock.
        let batch_dir = spend_dir
            .filter(|_| ledger.available())
            .map(|d| d.join("batches"));
        let batches = Batches::open(batch_dir, &ledger);
        let turns = settings
            .connections
            .iter()
            .filter_map(|(name, c)| {
                let room = Semaphore::new(c.at_once? as usize);
                Some((name.clone(), Arc::new(room)))
            })
            .collect();
        Ok(Arc::new(Self {
            turns,
            token,
            paid_calls_on: get("PELORANT_PAID_CALLS") == Some("on"),
            keys,
            ledger,
            batches,
            tunables,
            openai: OpenAi { client: client()? },
            tei: Tei { client: client()? },
            stub: Stub,
            settings,
        }))
    }

    pub fn adapter(&self, kind: AdapterKind) -> &dyn Adapter {
        match kind {
            AdapterKind::Openai => &self.openai,
            AdapterKind::TeiRerank => &self.tei,
            AdapterKind::Stub => &self.stub,
        }
    }

    pub fn route(&self, job: Job, shared: &Shared) -> Result<(&str, &Connection), ApiError> {
        let name = match &shared.connection {
            Some(name) => {
                if !matches!(
                    shared.purpose,
                    Purpose::Eval | Purpose::Replay | Purpose::Trial
                ) {
                    return Err(ApiError::bad(
                        "a connection can only be chosen for eval, replay and trial calls",
                    ));
                }
                name
            }
            None => self.settings.jobs.get(&job).ok_or_else(|| {
                ApiError::new(Code::NotConfigured, "no connection is set for this job")
            })?,
        };
        let (name, conn) = self
            .settings
            .connections
            .get_key_value(name)
            .ok_or_else(|| ApiError::new(Code::NotConfigured, "there is no such connection"))?;
        if !conn.serves(job) {
            return Err(ApiError::new(
                Code::NotConfigured,
                "that connection cannot do this job",
            ));
        }
        if shared.local_only && conn.hosted {
            return Err(ApiError::new(
                Code::LocalOnlyViolation,
                "this call must stay local, but the connection is hosted",
            ));
        }
        Ok((name, conn))
    }

    /// Everything that must be true before money is reserved or a key is used.
    pub fn check_access(
        &self,
        name: &str,
        conn: &Connection,
        shared: &Shared,
    ) -> Result<(), ApiError> {
        if conn.paid() {
            if !self.paid_calls_on {
                return Err(ApiError::new(
                    Code::PaidCallsOff,
                    "paid calls are off (PELORANT_PAID_CALLS is not on)",
                ));
            }
            let budget = shared.budget.as_ref();
            if !budget.is_some_and(|b| self.settings.budgets.contains_key(b)) {
                return Err(ApiError::bad(
                    "a paid call needs the name of a known budget",
                ));
            }
            if !self.ledger.available() {
                return Err(ledger_error(LedgerError::Unavailable));
            }
        }
        if conn.key_env.is_some() && !self.keys.contains_key(name) {
            return Err(ApiError::new(
                Code::NotConfigured,
                "the key for this connection is not set",
            ));
        }
        Ok(())
    }

    fn meter(&self, name: &str, conn: &Connection, shared: &Shared, received: Instant) -> Meter {
        let call_id = Uuid::now_v7();
        let left = shared
            .deadline_ms
            .map_or(self.tunables.default_deadline, Duration::from_millis);
        Meter {
            name: name.to_owned(),
            price: conn.price,
            paid: conn.paid(),
            entry: entry(call_id, name, conn, shared),
            received,
            deadline: received.checked_add(left).unwrap_or(received),
            call: new_call(call_id, conn),
            outcome: "cancelled",
            hold_until: None,
            gone: Arc::default(),
        }
    }

    /// Waits for a turn on a connection that limits them. A caller that disconnects drops this
    /// future and so leaves the queue; one whose deadline passes is refused. Either way nothing
    /// is sent for it and nothing is charged.
    async fn turn(&self, meter: &mut Meter) -> Result<Option<OwnedSemaphorePermit>, ApiError> {
        let Some(room) = self.turns.get(&meter.name) else {
            return Ok(None);
        };
        let waited = tokio::time::timeout_at(meter.deadline, room.clone().acquire_owned()).await;
        match waited {
            // The turn and the deadline can fall due together.
            Ok(Ok(permit)) if Instant::now() < meter.deadline => Ok(Some(permit)),
            _ => {
                // The reply says how long it waited. No attempt is listed: nothing was sent.
                meter.call.timing.queued_ms = meter.elapsed();
                let mut error = meter.fail(deadline_error());
                error.call = Some(Box::new(meter.snapshot()));
                Err(error)
            }
        }
    }

    /// Reserves, sends and retries. On success the caller gets the open reservation to settle.
    async fn attempts<'a, T>(
        &'a self,
        meter: &mut Meter,
        worst: u64,
        send: impl Fn(u32) -> Pin<Box<dyn Future<Output = Result<T, AdapterError>> + Send + 'a>>,
    ) -> Result<(T, Option<Reservation>), ApiError> {
        let mut attempt = 1;
        loop {
            if Instant::now() >= meter.deadline || meter.gone.load(Ordering::Relaxed) {
                return Err(meter.fail(deadline_error()));
            }
            let reservation = match self.ledger.reserve(meter.entry.clone(), worst, meter.paid) {
                Ok(r) => Some(r),
                Err(e) if meter.paid => return Err(meter.fail(ledger_error(e))),
                Err(_) => None,
            };
            if attempt == 1 {
                meter.call.timing.queued_ms = meter.elapsed();
            }
            let started = Instant::now();
            meter.call.attempts.push(Attempt {
                started_at: rfc3339_now(),
                ms: 0,
                outcome: "cancelled".to_owned(),
            });
            let until = meter.hold_until.unwrap_or(meter.deadline);
            let result = tokio::time::timeout_at(until, send(attempt)).await;
            let outcome = match &result {
                Ok(Ok(_)) => "ok",
                Ok(Err(e)) if !e.reached => "connect_failed",
                Ok(Err(e)) => e.code.as_str(),
                Err(_) => "deadline",
            };
            meter.attempt_ended(started, outcome);
            let error = match result {
                Ok(Ok(value)) => return Ok((value, reservation)),
                Ok(Err(e)) => e,
                Err(_) => {
                    meter.charge(reservation);
                    return Err(meter.fail(deadline_error()));
                }
            };
            // Free only if it was never sent or was turned away. Anything else may have been billed.
            match reservation {
                Some(r) if !error.reached || error.rejected => r.release(),
                other => meter.charge(other),
            }
            let api = ApiError {
                retryable: error.retryable,
                ..ApiError::new(error.code, error.message)
            };
            if !error.retryable || attempt >= self.tunables.max_attempts {
                return Err(meter.fail(api));
            }
            let base = self.tunables.retry_base.saturating_mul(1 << (attempt - 1));
            // Jitter between half and all of the step; the random bits of a UUID are enough.
            let random = u64::from(Uuid::now_v7().as_bytes()[15]);
            let jittered = base / 2 + base.saturating_mul(random as u32) / 512;
            let wait = error
                .retry_after
                .map_or(jittered, |after| after.max(jittered));
            if Instant::now()
                .checked_add(wait)
                .is_none_or(|t| t >= meter.deadline)
            {
                return Err(meter.fail(api));
            }
            tokio::time::sleep(wait).await;
            attempt += 1;
        }
    }

    fn target<'a>(&'a self, name: &str, conn: &'a Connection, attempt: u32) -> Target<'a> {
        Target {
            conn,
            key: self.keys.get(name),
            attempt,
        }
    }

    fn prepare_generate<'a>(
        &'a self,
        shared: &Shared,
        r: &Generate,
        received: Instant,
    ) -> Result<(&'a Connection, Meter, u64, u64), ApiError> {
        if matches!(r.job, Job::Embed | Job::Rerank) {
            return Err(ApiError::bad("job must be answer, judge or draft"));
        }
        let (name, conn) = self.route(r.job, shared)?;
        let input = check_generate(conn, r)?;
        self.check_access(name, conn, shared)?;
        let meter = self.meter(name, conn, shared, received);
        let worst = worst_cost(&conn.price, input, r.max_output_tokens);
        Ok((conn, meter, input, worst))
    }

    pub async fn generate(
        &self,
        shared: Shared,
        r: Generate,
        received: Instant,
    ) -> Result<Generated, ApiError> {
        let (conn, mut meter, input, worst) = self.prepare_generate(&shared, &r, received)?;
        let _turn = self.turn(&mut meter).await?;
        let adapter = self.adapter(conn.adapter);
        let name = meter.name.clone();
        let (out, reservation) = self
            .attempts(&mut meter, worst, |n| {
                let (name, r) = (name.clone(), &r);
                Box::pin(async move { adapter.generate(&self.target(&name, conn, n), r).await })
            })
            .await?;
        meter.call.model_reported = out.model_reported;
        meter.settle(reservation, out.usage, estimate(input, r.max_output_tokens));
        Ok(Generated {
            text: out.text,
            finish: out.finish,
            call: meter.finish(),
        })
    }

    /// Opens the upstream stream. Errors up to here are ordinary HTTP errors.
    pub async fn open_stream(
        &self,
        shared: Shared,
        r: Generate,
        received: Instant,
    ) -> Result<OpenStream, ApiError> {
        let (conn, mut meter, input, worst) = self.prepare_generate(&shared, &r, received)?;
        let turn = self.turn(&mut meter).await?;
        let adapter = self.adapter(conn.adapter);
        let name = meter.name.clone();
        let (stream, reservation) = self
            .attempts(&mut meter, worst, |n| {
                let (name, r) = (name.clone(), &r);
                Box::pin(async move { adapter.stream(&self.target(&name, conn, n), r).await })
            })
            .await?;
        let estimate = estimate(input, r.max_output_tokens);
        Ok(OpenStream {
            stream,
            reservation,
            meter,
            estimate,
            _turn: turn,
        })
    }

    pub async fn embed(
        &self,
        shared: Shared,
        r: Embed,
        received: Instant,
    ) -> Result<Embedded, ApiError> {
        let (name, conn) = self.route(Job::Embed, &shared)?;
        if r.texts.is_empty() || r.texts.len() > 256 {
            return Err(ApiError::bad("texts must hold 1 to 256 entries"));
        }
        // Split into requests the provider accepts, keeping the order.
        let mut groups: Vec<(std::ops::Range<usize>, u64)> = Vec::new();
        for (i, text) in r.texts.iter().enumerate() {
            if text.is_empty() {
                return Err(ApiError::bad("a text is empty").at(i));
            }
            if conn
                .max_input_tokens
                .is_some_and(|max| tokens::count(text) > max)
            {
                return Err(
                    ApiError::new(Code::TooLong, "a text is over the model's input limit").at(i),
                );
            }
            let size = tokens::worst_case(text);
            match groups.last_mut() {
                Some((range, total)) if *total + size <= EMBED_REQUEST_TOKENS => {
                    range.end = i + 1;
                    *total += size;
                }
                _ => groups.push((i..i + 1, size)),
            }
        }
        self.check_access(name, conn, &shared)?;
        let mut meter = self.meter(name, conn, &shared, received);
        let _turn = self.turn(&mut meter).await?;
        let adapter = self.adapter(conn.adapter);
        let dimensions = conn.dimensions.unwrap_or(0);
        let mut vectors = Vec::with_capacity(r.texts.len());
        for (range, size) in groups {
            let texts = &r.texts[range];
            // Per-message overhead has no meaning here; a few tokens per input are allowed for.
            let input = size + texts.len() as u64;
            let worst = worst_cost(&conn.price, input, 0);
            let (out, reservation) = self
                .attempts(&mut meter, worst, |n| {
                    let kind = r.kind;
                    Box::pin(async move {
                        adapter
                            .embed(&self.target(name, conn, n), texts, kind)
                            .await
                    })
                })
                .await?;
            meter.call.model_reported = out.model_reported;
            meter.settle(reservation, out.usage, estimate(input, 0));
            let fits =
                |v: &Vec<f32>| v.len() == dimensions as usize && v.iter().all(|x| x.is_finite());
            if out.vectors.len() != texts.len() || !out.vectors.iter().all(fits) {
                return Err(meter.fail(ApiError::new(
                    Code::ProviderError,
                    "the provider's vectors do not match the request",
                )));
            }
            vectors.extend(out.vectors);
        }
        Ok(Embedded {
            vectors,
            dimensions,
            call: meter.finish(),
        })
    }

    /// The call runs apart from whoever asked for it. A reranker goes on working when its
    /// caller hangs up, so the turn is held until it really answers, or the next call would be
    /// ranked alongside it and both would be slow.
    pub async fn rerank(
        self: Arc<Self>,
        shared: Shared,
        r: Rerank,
        received: Instant,
    ) -> Result<Reranked, ApiError> {
        let (name, conn) = self.route(Job::Rerank, &shared)?;
        if r.texts.is_empty() || r.texts.len() > 200 {
            return Err(ApiError::bad("texts must hold 1 to 200 entries"));
        }
        if r.query.is_empty() {
            return Err(ApiError::bad("query is empty"));
        }
        if let Some(i) = r.texts.iter().position(String::is_empty) {
            return Err(ApiError::bad("a text is empty").at(i));
        }
        self.check_access(name, conn, &shared)?;
        let mut meter = self.meter(name, conn, &shared, received);
        let turn = self.turn(&mut meter).await?;
        if turn.is_some() {
            meter.hold_until = Instant::now().checked_add(LONGEST_RERANK);
        }
        let input: u64 = if meter.paid {
            let query = tokens::worst_case(&r.query);
            r.texts
                .iter()
                .map(|t| query + tokens::worst_case(t) + 4)
                .sum()
        } else {
            0
        };
        let worst = worst_cost(&conn.price, input, 0);
        let (deadline, gone) = (meter.deadline, Gone(meter.gone.clone()));
        // What the reply says if the deadline passes while the reranker is still at work.
        let mut unfinished = meter.call.clone();
        unfinished.timing.queued_ms = meter.elapsed();
        unfinished.attempts.push(Attempt {
            started_at: rfc3339_now(),
            ms: 0,
            outcome: "deadline".to_owned(),
        });
        let (name, app) = (name.to_owned(), self.clone());
        let call = tokio::spawn(async move {
            let _turn = turn;
            let (_, conn) = app
                .settings
                .connections
                .get_key_value(&name)
                .ok_or_else(|| ApiError::new(Code::NotConfigured, "there is no such connection"))?;
            let adapter = app.adapter(conn.adapter);
            let (scores, reservation) = app
                .attempts(&mut meter, worst, |n| {
                    let (app, name, r) = (&app, &name, &r);
                    Box::pin(async move {
                        adapter
                            .rerank(&app.target(name, conn, n), &r.query, &r.texts)
                            .await
                    })
                })
                .await?;
            meter.settle(reservation, None, estimate(input, 0));
            Ok::<_, ApiError>(Reranked {
                scores,
                call: meter.finish(),
            })
        });
        let reply = tokio::time::timeout_at(deadline, call).await;
        drop(gone);
        match reply {
            Ok(Ok(reply)) => reply,
            Ok(Err(_)) => Err(ApiError::new(
                Code::ProviderError,
                "the reranker call failed",
            )),
            Err(_) => {
                unfinished.timing.total_ms = received.elapsed().as_millis() as u64;
                let mut error = deadline_error();
                error.call = Some(Box::new(unfinished));
                Err(error)
            }
        }
    }

    /// How many calls hold a turn or wait for one. For tests.
    pub fn turns_taken(&self, connection: &str) -> usize {
        let Some(room) = self.turns.get(connection) else {
            return 0;
        };
        Arc::strong_count(room).saturating_sub(1)
    }

    pub fn connections(&self) -> serde_json::Value {
        let connections: &BTreeMap<String, Connection> = &self.settings.connections;
        serde_json::json!({ "jobs": self.settings.jobs, "connections": connections })
    }
}

/// Validates a generate request against its connection and returns the worst-case input tokens.
pub fn check_generate(conn: &Connection, r: &Generate) -> Result<u64, ApiError> {
    let unsupported = |m| Err(ApiError::new(Code::UnsupportedOption, m));
    if r.messages.is_empty() {
        return Err(ApiError::bad("messages is empty"));
    }
    if r.max_output_tokens == 0 {
        return Err(ApiError::bad("max_output_tokens must be above zero"));
    }
    if r.max_output_tokens > conn.max_output_tokens.unwrap_or(1_000_000) {
        return Err(ApiError::bad(
            "max_output_tokens is above this connection's limit",
        ));
    }
    if let Some(t) = r.temperature_milli {
        if t > 2000 {
            return Err(ApiError::bad("temperature_milli must be 0 to 2000"));
        }
        let free = conn.has(Feature::Temperature);
        let without = conn.has(Feature::TemperatureWithoutReasoning);
        if !(free || without && r.reasoning == Reasoning::None) {
            return unsupported("this connection does not accept a temperature here");
        }
    }
    if r.reasoning != Reasoning::None && !conn.has(Feature::Reasoning) {
        return unsupported("this connection cannot reason");
    }
    if r.response_schema.is_some() && !conn.has(Feature::Schema) {
        return unsupported("this connection does not accept a response schema");
    }
    if r.stream && !conn.has(Feature::Stream) {
        return unsupported("this connection cannot stream");
    }
    let contents = || r.messages.iter().map(|m| m.content.as_str());
    if conn
        .max_input_tokens
        .is_some_and(|max| contents().map(tokens::count).sum::<u64>() > max)
    {
        return Err(ApiError::new(
            Code::TooLong,
            "the input is over the model's limit",
        ));
    }
    let schema = r.response_schema.as_ref().map(ToString::to_string);
    Ok(tokens::worst_case_chat(contents(), schema.as_deref()))
}

pub fn worst_cost(price: &Price, input: u64, output: u64) -> u64 {
    input
        .saturating_mul(price.dearest_input())
        .saturating_add(output.saturating_mul(price.output))
}

/// Cost from the provider's reported usage.
pub fn cost(price: &Price, t: &Tokens) -> u64 {
    let cache = t.cached_input.saturating_add(t.cache_write);
    // More cache tokens than prompt tokens cannot be a part of them, so charge all three.
    let ordinary = if cache > t.input {
        tracing::warn!(
            input = t.input,
            cached_input = t.cached_input,
            cache_write = t.cache_write,
            "cache counts are above the input count: charging them on top"
        );
        t.input
    } else {
        t.input - cache
    };
    [
        ordinary.saturating_mul(price.input),
        t.cached_input.saturating_mul(price.cached()),
        t.cache_write.saturating_mul(price.write()),
        t.output.saturating_mul(price.output),
    ]
    .into_iter()
    .fold(0, u64::saturating_add)
}

pub fn estimate(input: u64, output: u64) -> Tokens {
    Tokens {
        input,
        output,
        ..Tokens::default()
    }
}

pub fn entry(call_id: Uuid, name: &str, conn: &Connection, shared: &Shared) -> Entry {
    Entry {
        call_id,
        request_id: shared.request_id.clone(),
        purpose: shared.purpose,
        budget: shared.budget.clone(),
        org_id: shared.org_id.clone(),
        release_id: shared.release_id.clone(),
        connection: name.to_owned(),
        model: conn.model.clone(),
    }
}

pub fn new_call(call_id: Uuid, conn: &Connection) -> Call {
    Call {
        call_id,
        provider: conn.provider.clone(),
        model: conn.model.clone(),
        model_reported: None,
        family: conn.family.clone(),
        pinned: conn.pinned,
        hosted: conn.hosted,
        usage: Usage::default(),
        cost_nano: 0,
        attempts: Vec::new(),
        timing: Timing::default(),
    }
}

pub fn ledger_error(e: LedgerError) -> ApiError {
    match e {
        LedgerError::OverBudget => ApiError::new(
            Code::OverBudget,
            "this call could pass the budget or the lifetime limit",
        ),
        LedgerError::Unavailable => ApiError::new(
            Code::LedgerUnavailable,
            "the spending record is unavailable, so paid calls are refused",
        ),
    }
}

fn deadline_error() -> ApiError {
    ApiError::new(Code::Deadline, "the deadline passed")
}

fn rfc3339_now() -> String {
    time::OffsetDateTime::now_utc()
        .format(&time::format_description::well_known::Rfc3339)
        .unwrap_or_default()
}

/// The running record of one call. Dropping it writes the one log line, even on cancellation.
pub struct Meter {
    name: String,
    price: Price,
    paid: bool,
    entry: Entry,
    received: Instant,
    deadline: Instant,
    call: Call,
    outcome: &'static str,
    /// When a call that can't be stopped is given up, if later than the caller's deadline.
    hold_until: Option<Instant>,
    /// Set when nobody is waiting any more, so nothing further is sent.
    gone: Arc<AtomicBool>,
}

/// Marks the caller as gone when dropped, however the request ended.
struct Gone(Arc<AtomicBool>);

impl Drop for Gone {
    fn drop(&mut self) {
        self.0.store(true, Ordering::Relaxed);
    }
}

impl Meter {
    fn elapsed(&self) -> u64 {
        self.received.elapsed().as_millis() as u64
    }

    fn attempt_ended(&mut self, started: Instant, outcome: &str) {
        if let Some(a) = self.call.attempts.last_mut() {
            a.ms = started.elapsed().as_millis() as u64;
            outcome.clone_into(&mut a.outcome);
        }
    }

    /// Settles at the full reservation: the outcome or the usage is unknown.
    fn charge(&mut self, reservation: Option<Reservation>) {
        if let Some(r) = reservation {
            let amount = r.amount;
            self.call.cost_nano = self.call.cost_nano.saturating_add(amount);
            r.settle(amount, None);
        }
    }

    /// Adds to the call's totals. One estimated part makes the whole usage an estimate.
    fn settle(&mut self, reservation: Option<Reservation>, usage: Option<Tokens>, guess: Tokens) {
        let first = self.call.usage.tokens.input == 0;
        let source = match usage {
            Some(_) if first || self.call.usage.source == Source::Provider => Source::Provider,
            _ => Source::Estimate,
        };
        let t = usage.unwrap_or(guess);
        let total = &mut self.call.usage.tokens;
        total.input += t.input;
        total.cached_input += t.cached_input;
        total.cache_write += t.cache_write;
        total.output += t.output;
        total.reasoning += t.reasoning;
        self.call.usage.source = source;
        match (reservation, usage) {
            (Some(r), Some(t)) => {
                let amount = if self.paid { cost(&self.price, &t) } else { 0 };
                self.call.cost_nano = self.call.cost_nano.saturating_add(amount);
                r.settle(amount, Some(Usage { tokens: t, source }));
            }
            (r, _) => self.charge(r),
        }
    }

    fn snapshot(&mut self) -> Call {
        self.call.timing.total_ms = self.elapsed();
        self.call.clone()
    }

    fn fail(&mut self, mut error: ApiError) -> ApiError {
        self.outcome = error.code.as_str();
        if !self.call.attempts.is_empty() {
            error.call = Some(Box::new(self.snapshot()));
        }
        error
    }

    fn finish(mut self) -> Call {
        self.outcome = "ok";
        self.snapshot()
    }
}

impl Drop for Meter {
    fn drop(&mut self) {
        tracing::info!(
            call_id = %self.call.call_id,
            connection = %self.name,
            outcome = self.outcome,
            input = self.call.usage.tokens.input,
            output = self.call.usage.tokens.output,
            cost_nano = self.call.cost_nano,
            attempts = self.call.attempts.len(),
            ms = self.elapsed(),
            "call"
        );
    }
}

pub struct OpenStream {
    stream: Box<dyn TokenStream>,
    reservation: Option<Reservation>,
    meter: Meter,
    estimate: Tokens,
    _turn: Option<OwnedSemaphorePermit>,
}

pub enum StreamEvent {
    Start(Uuid),
    Delta(String),
    Done(Box<Generated>),
    Error(Box<ApiError>),
}

impl OpenStream {
    /// Runs to the end, or until the caller stops listening. Cancelling drops the upstream
    /// request and, with the reservation, settles the worst case.
    pub async fn forward(self, out: tokio::sync::mpsc::Sender<StreamEvent>) {
        let gone = out.clone();
        // A caller that stops reading must not hold the provider call past the deadline.
        // The grace lets the deadline error itself be delivered.
        let limit = self.meter.deadline + Duration::from_secs(1);
        tokio::select! {
            () = gone.closed() => {}
            _ = tokio::time::timeout_at(limit, self.pump(out)) => {}
        }
    }

    async fn pump(mut self, out: tokio::sync::mpsc::Sender<StreamEvent>) {
        let opened = Instant::now();
        if out
            .send(StreamEvent::Start(self.meter.call.call_id))
            .await
            .is_err()
        {
            return;
        }
        let mut text = String::new();
        let error = loop {
            match tokio::time::timeout_at(self.meter.deadline, self.stream.next()).await {
                Ok(Ok(Chunk::Delta(part))) => {
                    let elapsed = self.meter.elapsed();
                    self.meter.call.timing.first_token_ms.get_or_insert(elapsed);
                    text.push_str(&part);
                    if out.send(StreamEvent::Delta(part)).await.is_err() {
                        return;
                    }
                }
                Ok(Ok(Chunk::Done {
                    finish,
                    usage,
                    model_reported,
                })) => {
                    self.meter.call.model_reported = model_reported;
                    self.meter
                        .settle(self.reservation.take(), usage, self.estimate);
                    let call = self.meter.finish();
                    let done = Generated { text, finish, call };
                    let _ = out.send(StreamEvent::Done(Box::new(done))).await;
                    return;
                }
                Ok(Err(e)) => break ApiError::new(e.code, e.message),
                Err(_) => break deadline_error(),
            }
        };
        self.meter.attempt_ended(opened, error.code.as_str());
        self.meter
            .settle(self.reservation.take(), None, self.estimate);
        let error = self.meter.fail(error);
        let _ = out.send(StreamEvent::Error(Box::new(error))).await;
    }
}
