//! Starts the service in this process against the fake provider, with a temporary ledger.

use std::collections::{BTreeMap, HashMap};
use std::io::Write;
use std::sync::{Arc, Mutex, OnceLock};
use std::time::Duration;

use pelorant_models::{http, service::App};
use serde_json::{Value, json};
use tempfile::TempDir;

use crate::fake::{self, Fake};

pub const TOKEN: &str = "test-token";
pub const KEY: &str = "sk-SECRET-KEY-MARKER";
/// Budget `tight` holds this many nano-dollars.
pub const TIGHT: u64 = 150_000;

pub fn config(url: &str) -> String {
    format!(
        r#"
[jobs]
answer = "luna"
draft = "luna"
embed = "emb"
rerank = "tei"

[spend]
lifetime_limit = 900_000_000

[budgets]
trial = 500_000_000
tight = {TIGHT}
huge = 2_000_000_000

[connections.luna]
provider = "openai"
adapter = "openai"
base_url = "{url}/v1"
key_env = "FAKE_KEY"
model = "gpt-6-luna"
family = "openai-gpt"
hosted = true
pinned = false
max_input_tokens = 2_000
max_output_tokens = 1_000
features = ["stream", "schema", "temperature_without_reasoning", "reasoning", "batch"]
price = {{ input = 100, cached_input = 10, cache_write = 125, output = 500 }}
batch_price = {{ input = 50, cached_input = 5, cache_write = 63, output = 250 }}

[connections.emb]
provider = "openai"
adapter = "openai"
base_url = "{url}/v1"
key_env = "FAKE_KEY"
model = "text-embedding-3-small"
family = "openai-embedding"
hosted = true
pinned = false
max_input_tokens = 100
dimensions = 4
price = {{ input = 20 }}

# The same settings as `luna`, but local and free: used to prove a swap is settings only.
[connections.twin]
provider = "local"
adapter = "openai"
base_url = "{url}/v1"
model = "twin"
family = "granite"
hosted = false
pinned = true
max_input_tokens = 2_000
max_output_tokens = 1_000
features = ["stream", "schema", "temperature_without_reasoning", "reasoning"]

[connections.local-llama]
provider = "local"
adapter = "openai"
base_url = "{url}/v1"
model = "granite-4.2-3b"
family = "granite"
hosted = false
pinned = true
features = ["stream", "schema", "temperature"]

[connections.twin-emb]
provider = "local"
adapter = "openai"
base_url = "{url}/v1"
model = "twin-emb"
family = "granite"
hosted = false
pinned = true
max_input_tokens = 100
dimensions = 4

[connections.tei]
provider = "local"
adapter = "tei_rerank"
base_url = "{url}"
model = "reranker"
family = "gte"
hosted = false
pinned = true

# The same reranker, taking one call at a time.
[connections.one-at-a-time]
provider = "local"
adapter = "tei_rerank"
base_url = "{url}"
model = "reranker"
family = "gte"
hosted = false
pinned = true
at_once = 1

[connections.local]
provider = "local"
adapter = "openai"
base_url = "{url}/v1"
model = "local"
family = "granite"
hosted = false
pinned = true
features = ["stream", "temperature"]

[connections.dead]
provider = "openai"
adapter = "openai"
base_url = "http://127.0.0.1:1/v1"
key_env = "FAKE_KEY"
model = "gone"
family = "openai-gpt"
hosted = true
pinned = false
max_input_tokens = 2_000
max_output_tokens = 1_000
price = {{ input = 100, output = 500 }}

[connections.stub]
provider = "stub"
adapter = "stub"
model = "stub-1"
family = "stub"
hosted = false
pinned = true
features = ["stream", "schema", "temperature", "reasoning", "batch"]
dimensions = 16
"#
    )
}

#[derive(Clone, Default)]
struct Buffer(Arc<Mutex<Vec<u8>>>);

impl Write for Buffer {
    fn write(&mut self, data: &[u8]) -> std::io::Result<usize> {
        self.0.lock().unwrap().extend_from_slice(data);
        Ok(data.len())
    }
    fn flush(&mut self) -> std::io::Result<()> {
        Ok(())
    }
}

/// Everything logged by any test, at the most talkative level.
pub fn logs() -> String {
    String::from_utf8_lossy(&log_buffer().0.lock().unwrap()).into_owned()
}

fn log_buffer() -> &'static Buffer {
    static LOGS: OnceLock<Buffer> = OnceLock::new();
    LOGS.get_or_init(|| {
        let buffer = Buffer::default();
        let writer = buffer.clone();
        tracing_subscriber::fmt()
            .with_env_filter("trace")
            .with_ansi(false)
            .with_writer(move || writer.clone())
            .init();
        buffer
    })
}

pub fn env(dir: &std::path::Path, paid: bool) -> HashMap<String, String> {
    let mut env: HashMap<String, String> = [
        ("MODELS_TOKEN", TOKEN),
        ("FAKE_KEY", KEY),
        ("PELORANT_SPEND_INIT", "yes"),
        ("PELORANT_RETRY_BASE_MS", "5"),
        ("PELORANT_BATCH_POLL_MS", "20"),
    ]
    .into_iter()
    .map(|(k, v)| (k.to_owned(), v.to_owned()))
    .collect();
    env.insert("PELORANT_SPEND_DIR".into(), dir.display().to_string());
    // Allowed here only because every address in these settings is on 127.0.0.1.
    if paid {
        env.insert("PELORANT_PAID_CALLS".into(), "on".into());
    }
    env
}

pub struct Harness {
    pub url: String,
    pub fake: Arc<Fake>,
    pub dir: TempDir,
    pub app: Arc<App>,
    pub client: reqwest::Client,
}

impl Harness {
    pub async fn new() -> Self {
        Self::with(true, |_| {}).await
    }

    pub async fn with(paid: bool, change: impl FnOnce(&mut HashMap<String, String>)) -> Self {
        Self::configured(paid, change, |c| c).await
    }

    pub async fn configured(
        paid: bool,
        change: impl FnOnce(&mut HashMap<String, String>),
        settings: impl FnOnce(String) -> String,
    ) -> Self {
        log_buffer();
        let (fake, fake_url) = fake::start().await;
        assert!(fake_url.starts_with("http://127.0.0.1:"));
        let dir = TempDir::new().unwrap();
        fake.state.lock().unwrap().ledger_path = Some(dir.path().join("ledger.jsonl"));
        let mut env = env(dir.path(), paid);
        change(&mut env);
        let app = App::new(&settings(config(&fake_url)), env).unwrap();
        app.batches.clone().spawn_poller(app.clone());
        let listener = tokio::net::TcpListener::bind("127.0.0.1:0").await.unwrap();
        let url = format!("http://{}", listener.local_addr().unwrap());
        let router = http::router(app.clone());
        tokio::spawn(async move { axum::serve(listener, router).await.unwrap() });
        Self {
            url,
            fake,
            dir,
            app,
            client: reqwest::Client::new(),
        }
    }

    pub async fn post(&self, path: &str, body: &Value) -> (u16, Value) {
        post(&self.client, &self.url, path, body).await
    }

    pub async fn get(&self, path: &str) -> (u16, Value) {
        get(&self.client, &self.url, path).await
    }

    pub fn events(&self) -> Vec<Value> {
        events(self.dir.path())
    }

    /// (reserved amounts, settled amounts, releases) in the order written.
    pub fn money(&self) -> (Vec<u64>, Vec<u64>, usize) {
        let mut by_kind: BTreeMap<String, Vec<u64>> = BTreeMap::new();
        for e in self.events() {
            let kind = e["event"].as_str().unwrap().to_owned();
            by_kind
                .entry(kind)
                .or_default()
                .push(e["amount_nano"].as_u64().unwrap_or(0));
        }
        let take = |k: &str| by_kind.get(k).cloned().unwrap_or_default();
        (take("reserve"), take("settle"), take("release").len())
    }
}

pub fn events(dir: &std::path::Path) -> Vec<Value> {
    std::fs::read_to_string(dir.join("ledger.jsonl"))
        .unwrap()
        .lines()
        .map(|l| serde_json::from_str(l).unwrap())
        .collect()
}

pub async fn post(client: &reqwest::Client, url: &str, path: &str, body: &Value) -> (u16, Value) {
    let request = client.post(format!("{url}{path}")).bearer_auth(TOKEN);
    let response = request.json(body).send().await.unwrap();
    (response.status().as_u16(), response.json().await.unwrap())
}

pub async fn get(client: &reqwest::Client, url: &str, path: &str) -> (u16, Value) {
    let request = client.get(format!("{url}{path}")).bearer_auth(TOKEN);
    let response = request.send().await.unwrap();
    (response.status().as_u16(), response.json().await.unwrap())
}

/// A generate request on the default paid connection.
pub fn ask(text: &str) -> Value {
    json!({
        "request_id": "req-1", "purpose": "live", "budget": "trial", "job": "answer",
        "messages": [{ "role": "user", "content": text }],
        "max_output_tokens": 100, "reasoning": "none",
    })
}

pub fn with(mut body: Value, extra: Value) -> Value {
    let map = body.as_object_mut().unwrap();
    for (k, v) in extra.as_object().unwrap() {
        map.insert(k.clone(), v.clone());
    }
    body
}

/// An override that is allowed to pick a connection.
pub fn on(body: Value, connection: &str) -> Value {
    with(body, json!({ "purpose": "eval", "connection": connection }))
}

pub fn code(response: &(u16, Value)) -> (u16, String) {
    let code = response.1["error"]["code"].as_str().unwrap_or("none");
    (response.0, code.to_owned())
}

pub async fn until(mut done: impl FnMut() -> bool) {
    for _ in 0..500 {
        if done() {
            return;
        }
        tokio::time::sleep(Duration::from_millis(10)).await;
    }
    panic!("timed out waiting");
}
