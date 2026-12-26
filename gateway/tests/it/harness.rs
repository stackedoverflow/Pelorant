//! One gateway per test on its own database, collection and bucket, with a scripted model layer.

use std::path::PathBuf;
use std::sync::atomic::Ordering;
use std::sync::{Arc, LazyLock, Mutex, Once};
use std::time::{Duration, Instant};

use aws_lc_rs::signature::{Ed25519KeyPair, KeyPair};
use futures_util::StreamExt;
use jsonwebtoken::{Algorithm, EncodingKey, Header};
use qdrant_client::Qdrant;
use rusty_s3::S3Action;
use serde_json::{Value, json};
use sqlx::postgres::{PgConnectOptions, PgPool, PgPoolOptions};
use sqlx::{AssertSqlSafe, Connection, PgConnection};
use uuid::Uuid;

use pelorant_gateway::app::{App, Budgets, Settings};
use pelorant_gateway::files::Files;
use pelorant_gateway::http;

use crate::cross_service::Platform;
use crate::stub::Stub;
use crate::world::{self, Doc, Org, Services};

const SCHEMA: &str = include_str!("../../../contracts/schema.sql");
const TRACE_SCHEMA: &str = include_str!("../../../contracts/trace.schema.json");
const MASTER_KEY: [u8; 32] = [3; 32];
const PG: &str = "127.0.0.1:55432";
pub const QDRANT: &str = "http://127.0.0.1:56334";
const S3: &str = "http://127.0.0.1:58333";

pub fn secrets_dir() -> PathBuf {
    std::env::var("PELORANT_SECRETS_DIR")
        .map(PathBuf::from)
        .unwrap_or_else(|_| {
            PathBuf::from(env!("CARGO_MANIFEST_DIR"))
                .ancestors()
                .map(|a| a.join(".data/secrets"))
                .find(|p| p.is_dir())
                .expect("run `make dev` first, or set PELORANT_SECRETS_DIR")
        })
}

pub fn secret(name: &str) -> String {
    std::fs::read_to_string(secrets_dir().join(name))
        .unwrap()
        .trim()
        .to_owned()
}

/// The platform's signing key, made up for each test run.
pub struct Signer {
    encoding: EncodingKey,
    pub public: Vec<u8>,
}

impl Signer {
    pub fn new() -> Self {
        let rng = aws_lc_rs::rand::SystemRandom::new();
        let pkcs8 = Ed25519KeyPair::generate_pkcs8(&rng).unwrap();
        let pair = Ed25519KeyPair::from_pkcs8(pkcs8.as_ref()).unwrap();
        Self {
            encoding: EncodingKey::from_ed_der(pkcs8.as_ref()),
            public: pair.public_key().as_ref().to_vec(),
        }
    }

    pub fn sign(&self, claims: &Value) -> String {
        jsonwebtoken::encode(&Header::new(Algorithm::EdDSA), claims, &self.encoding).unwrap()
    }
}

pub fn claims(org: Uuid, user: Uuid) -> Value {
    let now = jsonwebtoken::get_current_timestamp();
    json!({
        "sub": user, "org": org, "sid": user, "iat": now, "exp": now + 600,
        "iss": "pelorant", "aud": "gateway",
    })
}

/// Everything the gateway logged, across all tests in this process.
pub static LOGS: LazyLock<Arc<Mutex<Vec<u8>>>> = LazyLock::new(Default::default);

struct Capture;

impl std::io::Write for Capture {
    fn write(&mut self, bytes: &[u8]) -> std::io::Result<usize> {
        LOGS.lock().unwrap().extend_from_slice(bytes);
        Ok(bytes.len())
    }
    fn flush(&mut self) -> std::io::Result<()> {
        Ok(())
    }
}

fn capture_logs() {
    static ONCE: Once = Once::new();
    ONCE.call_once(|| {
        tracing_subscriber::fmt()
            .json()
            .with_max_level(tracing::Level::DEBUG)
            .with_writer(|| Capture)
            .init();
    });
}

/// One bucket for the whole run: the local store gives each bucket its own volumes, and runs
/// out after a few. The last test to finish empties and removes it.
static BUCKET: LazyLock<String> =
    LazyLock::new(|| format!("test-gateway-{}", Uuid::now_v7().simple()));
static USERS: LazyLock<tokio::sync::Mutex<usize>> = LazyLock::new(Default::default);

pub const FILES: &str = S3;

fn files(bucket: &str) -> Files {
    Files::new(
        S3,
        bucket,
        &secret("s3_access"),
        &secret("s3_secret"),
        &MASTER_KEY,
    )
    .unwrap()
}

async fn remove_bucket(files: &Files) {
    let endpoint = S3.parse().unwrap();
    let bucket = rusty_s3::Bucket::new(
        endpoint,
        rusty_s3::UrlStyle::Path,
        BUCKET.clone(),
        "us-east-1",
    )
    .unwrap();
    let credentials = rusty_s3::Credentials::new(secret("s3_access"), secret("s3_secret"));
    let http = reqwest::Client::new();
    loop {
        let list = bucket.list_objects_v2(Some(&credentials));
        let url = list.sign(Duration::from_secs(60));
        let body = http.get(url).send().await.unwrap().text().await.unwrap();
        let listed = rusty_s3::actions::ListObjectsV2::parse_response(&body).unwrap();
        if listed.contents.is_empty() {
            break;
        }
        for object in listed.contents {
            files.delete(&object.key).await.unwrap();
        }
    }
    if files.delete_bucket().await.is_err() {
        eprintln!("could not remove the test bucket {}", BUCKET.as_str());
    }
}

/// Removes the test's database, collection and files, also when the test fails.
struct Cleanup {
    database: String,
    collection: String,
}

impl Drop for Cleanup {
    fn drop(&mut self) {
        let (database, collection) = (self.database.clone(), self.collection.clone());
        std::thread::spawn(move || {
            let runtime = tokio::runtime::Builder::new_current_thread()
                .enable_all()
                .build()
                .unwrap();
            runtime.block_on(async move {
                let mut admin = PgConnection::connect_with(&owner_options("postgres"))
                    .await
                    .unwrap();
                let drop = format!("DROP DATABASE IF EXISTS {database} WITH (FORCE)");
                sqlx::raw_sql(AssertSqlSafe(drop))
                    .execute(&mut admin)
                    .await
                    .unwrap();
                qdrant().delete_collection(collection).await.unwrap();
                // Held so no test can start using the bucket while it is being removed.
                let mut users = USERS.lock().await;
                *users -= 1;
                if *users == 0 {
                    // A new client: the test's one holds connections of a runtime that is gone.
                    remove_bucket(&files(&BUCKET)).await;
                }
            });
        })
        .join()
        .unwrap();
    }
}

fn owner_options(database: &str) -> PgConnectOptions {
    let url = format!("postgres://pelorant_owner@{PG}/{database}");
    url.parse::<PgConnectOptions>()
        .unwrap()
        .password(&secret("postgres_owner"))
}

pub fn qdrant() -> Qdrant {
    Qdrant::from_url(QDRANT)
        .api_key(secret("qdrant_key"))
        .skip_compatibility_check()
        // The stack is shared; making a collection on a busy machine can take a while.
        .timeout(Duration::from_secs(60))
        .build()
        .unwrap()
}

/// Limits far above anything a healthy call takes, so a busy machine can't turn a test of
/// behaviour into a test of speed. Tests of a limit set that limit themselves.
pub fn patient() -> Budgets {
    let long = Duration::from_secs(60);
    Budgets {
        scope: long,
        release: long,
        embed: long,
        search: long,
        load: long,
        rerank: long,
        generate: long,
    }
}

pub struct Options {
    /// The stack is shared, and Postgres has few connections.
    pub database_connections: u32,
    pub deadline_ms: u64,
    pub budgets: Budgets,
    /// Use this model layer in place of the scripted stub.
    pub models: Option<(String, String)>,
    /// Stored answers are off unless a test is about them, so each question runs every stage.
    pub cache_bytes: u64,
    pub cache_keep: Duration,
    pub user_requests_per_minute: u32,
    pub org_requests_per_minute: u32,
    pub telemetry_url: Option<String>,
    /// Where the gateway sends files, when not straight to the file store.
    pub files_url: Option<String>,
    /// Where the gateway searches, when not straight to the vector store.
    pub vectors_url: Option<String>,
    /// Let the platform make the database and hold the keys, in place of the fixtures.
    pub platform: Option<Platform>,
}

impl Default for Options {
    fn default() -> Self {
        Self {
            database_connections: 4,
            deadline_ms: 180_000,
            budgets: patient(),
            models: None,
            cache_bytes: 0,
            cache_keep: Duration::from_secs(300),
            user_requests_per_minute: 100_000,
            org_requests_per_minute: 100_000,
            telemetry_url: None,
            files_url: None,
            vectors_url: None,
            platform: None,
        }
    }
}

pub struct Gateway {
    pub app: Arc<App>,
    pub url: String,
    pub stub: Arc<Stub>,
    pub owner: PgPool,
    pub qdrant: Qdrant,
    pub files: Arc<Files>,
    pub collection: String,
    pub signer: Signer,
    pub http: reqwest::Client,
    pub database: String,
    pub bucket: String,
    pub platform: Option<Platform>,
    _cleanup: Cleanup,
}

/// The events of one response, or the error before `accepted`.
pub struct Reply {
    pub status: u16,
    pub body: String,
    pub events: Vec<(String, Value)>,
}

impl Reply {
    pub fn names(&self) -> Vec<&str> {
        self.events.iter().map(|e| e.0.as_str()).collect()
    }
    pub fn all<'a>(&'a self, name: &'a str) -> impl Iterator<Item = &'a Value> {
        self.events
            .iter()
            .filter(move |e| e.0 == name)
            .map(|e| &e.1)
    }
    pub fn one<'a>(&'a self, name: &'a str) -> &'a Value {
        self.all(name)
            .next()
            .unwrap_or_else(|| panic!("no {name} event in {}", self.body))
    }
    pub fn text(&self) -> String {
        self.all("delta")
            .map(|d| d["text"].as_str().unwrap())
            .collect()
    }
    pub fn trace_id(&self) -> &str {
        self.one("accepted")["trace_id"].as_str().unwrap()
    }
    pub fn outcome(&self) -> &str {
        self.one("done")["outcome"].as_str().unwrap()
    }
}

pub fn parse_events(body: &str) -> Vec<(String, Value)> {
    body.split("\n\n")
        .filter_map(|block| {
            let name = block.lines().find_map(|l| l.strip_prefix("event: "))?;
            let data = block.lines().find_map(|l| l.strip_prefix("data: "))?;
            Some((name.to_owned(), serde_json::from_str(data).unwrap()))
        })
        .collect()
}

impl Gateway {
    pub async fn start() -> Self {
        Self::with(Options::default()).await
    }

    pub async fn with(options: Options) -> Self {
        capture_logs();
        let unique = Uuid::now_v7().simple().to_string();
        let database = format!("test_gateway_{unique}");
        let collection = database.clone();
        let bucket = BUCKET.clone();
        let files = Arc::new(files(&bucket));
        let mut admin = PgConnection::connect_with(&owner_options("postgres"))
            .await
            .unwrap();
        let create = format!("CREATE DATABASE {database}");
        sqlx::raw_sql(AssertSqlSafe(create))
            .execute(&mut admin)
            .await
            .unwrap();
        // Counted before the guard exists: it uncounts, also when set-up fails half way.
        *USERS.lock().await += 1;
        let cleanup = Cleanup {
            database: database.clone(),
            collection: collection.clone(),
        };
        let owner = PgPoolOptions::new()
            .max_connections(3)
            .connect_with(owner_options(&database))
            .await
            .unwrap();
        match &options.platform {
            Some(platform) => platform.migrate(&database, &bucket),
            None => {
                sqlx::raw_sql(SCHEMA).execute(&owner).await.unwrap();
            }
        }
        let qdrant = qdrant();
        world::collection(&qdrant, &collection).await;
        {
            // Held so no other test can be removing the bucket meanwhile.
            let _users = USERS.lock().await;
            files.create_bucket().await.unwrap();
        }

        let stub = Arc::new(Stub::default());
        let (models_url, models_token) = match options.models {
            Some(m) => m,
            None => (stub.serve().await, "stub-token".to_owned()),
        };
        let signer = Signer::new();
        let (token_public, master_key) = match &options.platform {
            Some(p) => (p.key("token_public"), p.key("object_master_key")),
            None => (signer.public.clone(), MASTER_KEY.to_vec()),
        };
        let app = App::start(Settings {
            database_url: format!("postgres://pelorant_app@{PG}/{database}"),
            database_password: secret("postgres_app"),
            database_connections: options.database_connections,
            qdrant_url: options.vectors_url.unwrap_or_else(|| QDRANT.to_owned()),
            qdrant_key: secret("qdrant_key"),
            files_url: options.files_url.unwrap_or_else(|| S3.to_owned()),
            files_bucket: bucket.clone(),
            files_access: secret("s3_access"),
            files_secret: secret("s3_secret"),
            master_key,
            models_url,
            models_token,
            token_public,
            deadline: Duration::from_millis(options.deadline_ms),
            budgets: options.budgets,
            budget: "other".to_owned(),
            eval_budget: "eval-runs".to_owned(),
            cache_bytes: options.cache_bytes,
            cache_keep: options.cache_keep,
            user_requests_per_minute: options.user_requests_per_minute,
            org_requests_per_minute: options.org_requests_per_minute,
            telemetry_url: options.telemetry_url,
        })
        .await
        .unwrap();
        let listener = tokio::net::TcpListener::bind("127.0.0.1:0").await.unwrap();
        let url = format!("http://{}", listener.local_addr().unwrap());
        let router = http::router(app.clone());
        tokio::spawn(async move { axum::serve(listener, router).await.unwrap() });
        Self {
            app,
            url,
            stub,
            owner,
            qdrant,
            files,
            collection,
            signer,
            http: reqwest::Client::new(),
            database,
            bucket,
            platform: options.platform,
            _cleanup: cleanup,
        }
    }

    pub fn services(&self) -> Services<'_> {
        Services {
            owner: &self.owner,
            qdrant: &self.qdrant,
            files: &self.files,
            collection: &self.collection,
        }
    }

    pub async fn organisation(&self, docs: &[Doc]) -> Org {
        world::organisation(&self.services(), docs, &world::default_manifest()).await
    }

    pub async fn organisation_with(&self, docs: &[Doc], manifest: &Value) -> Org {
        world::organisation(&self.services(), docs, manifest).await
    }

    pub fn token(&self, org: &Org, user: Uuid) -> String {
        self.signer.sign(&claims(org.org_id, user))
    }

    pub async fn send(&self, token: &str, body: &Value) -> reqwest::Response {
        self.http
            .post(format!("{}/v1/ask", self.url))
            .bearer_auth(token)
            .json(body)
            .send()
            .await
            .unwrap()
    }

    pub async fn post(&self, token: &str, body: &Value) -> Reply {
        read(self.send(token, body).await).await
    }

    pub async fn ask(&self, org: &Org, user: Uuid, question: &str) -> Reply {
        let body = json!({ "domain_id": org.domain_id, "question": question });
        self.post(&self.token(org, user), &body).await
    }

    pub async fn sql(&self, sql: String) {
        sqlx::raw_sql(AssertSqlSafe(sql))
            .execute(&self.owner)
            .await
            .unwrap();
    }

    /// Waits until the writer has nothing left to do.
    pub async fn settled(&self) {
        let start = Instant::now();
        while self.app.writer.counters.pending.load(Ordering::SeqCst) > 0 {
            assert!(
                start.elapsed() < Duration::from_secs(60),
                "traces were not written"
            );
            tokio::time::sleep(Duration::from_millis(10)).await;
        }
    }

    /// The stored record, checked against the trace contract.
    pub async fn trace(&self, trace_id: &str) -> Value {
        let start = Instant::now();
        let record: Value = loop {
            let found: Option<sqlx::types::Json<Value>> =
                sqlx::query_scalar("SELECT record FROM traces WHERE trace_id = $1::uuid")
                    .bind(trace_id)
                    .fetch_optional(&self.owner)
                    .await
                    .unwrap();
            if let Some(found) = found {
                break found.0;
            }
            assert!(
                start.elapsed() < Duration::from_secs(60),
                "no trace for {trace_id}"
            );
            tokio::time::sleep(Duration::from_millis(10)).await;
        };
        valid_trace(&record);
        record
    }
}

pub async fn read(response: reqwest::Response) -> Reply {
    let status = response.status().as_u16();
    let mut body = Vec::new();
    let mut stream = response.bytes_stream();
    while let Some(chunk) = stream.next().await {
        body.extend_from_slice(&chunk.unwrap());
    }
    let body = String::from_utf8(body).unwrap();
    let events = parse_events(&body);
    for (n, (name, data)) in events.iter().enumerate() {
        assert_eq!(
            data["seq"],
            n as u64 + 1,
            "sequence numbers have no gaps: {name}"
        );
    }
    if let Some((name, _)) = events.first() {
        assert_eq!(name, "accepted");
        assert!(matches!(
            events.last().unwrap().0.as_str(),
            "done" | "error"
        ));
    }
    Reply {
        status,
        body,
        events,
    }
}

pub fn valid_trace(record: &Value) {
    static VALIDATOR: LazyLock<jsonschema::Validator> = LazyLock::new(|| {
        jsonschema::validator_for(&serde_json::from_str(TRACE_SCHEMA).unwrap()).unwrap()
    });
    let errors: Vec<String> = VALIDATOR
        .iter_errors(record)
        .map(|e| format!("{} at {}", e, e.instance_path()))
        .collect();
    assert!(
        errors.is_empty(),
        "the trace breaks its contract: {errors:#?}"
    );
    // The one thing a record may lack is what a cut-off model call never said.
    let missing = &record["missing"];
    assert!(
        *missing == json!([]) || *missing == json!(["usage"]),
        "incomplete: {missing}"
    );
    assert_eq!(record["complete"], *missing == json!([]));
    assert_eq!(record["stages"].as_array().unwrap().len(), 13);
}

pub fn stage<'a>(trace: &'a Value, name: &str) -> &'a Value {
    trace["stages"]
        .as_array()
        .unwrap()
        .iter()
        .find(|s| s["name"] == name)
        .unwrap()
}

pub fn passage<'a>(trace: &'a Value, chunk: &str) -> Option<&'a Value> {
    trace["passages"]
        .as_array()
        .unwrap()
        .iter()
        .find(|p| p["chunk_id"] == chunk)
}

pub fn why<'a>(trace: &'a Value, code: &str) -> Option<&'a Value> {
    trace["why"]
        .as_array()
        .unwrap()
        .iter()
        .find(|w| w["code"] == code)
}
