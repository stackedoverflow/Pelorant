//! The parts of a running gateway and where they are configured.

use std::sync::Arc;
use std::sync::atomic::AtomicU64;
use std::time::Duration;

use crate::auth::Verifier;
use crate::cache::Answers;
use crate::files::Files;
use crate::limit::Limits;
use crate::model::ModelClient;
use crate::store::Vectors;
use crate::store::db::Db;
use crate::telemetry::Telemetry;
use crate::writer::Writer;

/// Time allowed per stage. No stage also outlives the request deadline.
#[derive(Debug, Clone)]
pub struct Budgets {
    pub scope: Duration,
    pub release: Duration,
    pub embed: Duration,
    pub search: Duration,
    pub load: Duration,
    pub rerank: Duration,
    pub generate: Duration,
}

impl Default for Budgets {
    fn default() -> Self {
        let ms = Duration::from_millis;
        Self {
            scope: ms(2_000),
            release: ms(2_000),
            embed: ms(5_000),
            search: ms(3_000),
            load: ms(2_000),
            // Long enough to wait for a turn: a quick refusal is worse than a slower answer.
            rerank: ms(8_000),
            generate: ms(60_000),
        }
    }
}

pub struct Settings {
    /// Postgres URL without the password, naming the `pelorant_app` role.
    pub database_url: String,
    pub database_password: String,
    pub database_connections: u32,
    pub qdrant_url: String,
    pub qdrant_key: String,
    pub files_url: String,
    pub files_bucket: String,
    pub files_access: String,
    pub files_secret: String,
    pub master_key: Vec<u8>,
    pub models_url: String,
    pub models_token: String,
    /// The platform's Ed25519 public key.
    pub token_public: Vec<u8>,
    pub deadline: Duration,
    pub budgets: Budgets,
    /// The spending budget the model layer charges live questions to.
    pub budget: String,
    /// And the one it charges eval runs to, so their spending is counted and capped apart.
    pub eval_budget: String,
    /// Room for stored answers, and how long each is kept.
    pub cache_bytes: u64,
    pub cache_keep: Duration,
    pub user_requests_per_minute: u32,
    pub org_requests_per_minute: u32,
    /// Base address of an OpenTelemetry collector. Nothing is sent without one.
    pub telemetry_url: Option<String>,
}

pub struct RequestSettings {
    pub deadline: Duration,
    pub budgets: Budgets,
    pub budget: String,
    pub eval_budget: String,
}

pub struct App {
    pub db: Db,
    pub vectors: Vectors,
    pub models: ModelClient,
    pub verifier: Verifier,
    pub writer: Writer,
    pub answers: Answers,
    pub limits: Limits,
    pub telemetry: Option<Telemetry>,
    pub settings: RequestSettings,
    /// Passages the vector filter returned and row security refused. Should stay 0.
    pub access_blocked: AtomicU64,
}

impl App {
    pub async fn start(s: Settings) -> Result<Arc<Self>, String> {
        let db = Db::connect(&s.database_url, &s.database_password, s.database_connections, crate::writer::AT_ONCE)
            .await
            .map_err(|_| "cannot use the database: it must be reachable and the role must not bypass row security")?;
        let files = Files::new(
            &s.files_url,
            &s.files_bucket,
            &s.files_access,
            &s.files_secret,
            &s.master_key,
        )
        .map_err(|_| "the file storage settings are not valid")?;
        Ok(Arc::new(Self {
            writer: Writer::start(db.clone(), Arc::new(files)),
            db,
            vectors: Vectors::connect(&s.qdrant_url, &s.qdrant_key, s.budgets.search)?,
            models: ModelClient::new(&s.models_url, &s.models_token)?,
            verifier: Verifier::new(&s.token_public)?,
            answers: Answers::new(s.cache_bytes, s.cache_keep),
            limits: Limits::new(s.user_requests_per_minute, s.org_requests_per_minute)?,
            telemetry: s
                .telemetry_url
                .as_deref()
                .map(Telemetry::start)
                .transpose()?,
            settings: RequestSettings {
                deadline: s.deadline,
                budgets: s.budgets,
                budget: s.budget,
                eval_budget: s.eval_budget,
            },
            access_blocked: AtomicU64::new(0),
        }))
    }
}
