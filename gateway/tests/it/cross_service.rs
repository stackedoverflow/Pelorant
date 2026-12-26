//! The platform and the gateway together, with nothing faked but the model connection: the
//! platform's own code migrates the database, creates the organisation and signs a person in
//! and out; the real model layer answers with its stub connection.
//!
//! Needs `uv` and Docker, so it is run by name:
//! `cargo test -p pelorant-gateway --test it cross_service -- --ignored`

use std::io::Write;
use std::path::{Path, PathBuf};
use std::process::{Child, Command, Stdio};
use std::time::{Duration, Instant};

use pelorant_gateway::files::object_key;
use serde_json::{Value, json};
use uuid::Uuid;

use crate::harness::{Gateway, Options, secrets_dir};
use crate::lifecycle::real_model_layer;
use crate::world::{self, Org, doc};

const PASSWORD: &str = "a long test password, made up";

fn root() -> PathBuf {
    Path::new(env!("CARGO_MANIFEST_DIR"))
        .parent()
        .unwrap()
        .to_owned()
}

/// A secrets folder made the way the stack makes one, by `secrets.sh` in the same image. The
/// signing and file keys are new; the passwords of the running services are linked, not copied.
fn secrets() -> tempfile::TempDir {
    let dir = tempfile::tempdir().unwrap();
    let init = format!("{}:/init:ro", root().join("infra/init").display());
    let made = format!("{}:/secrets", dir.path().display());
    let status = Command::new("docker")
        .args(["run", "--rm", "--network", "none", "-v", &init, "-v", &made])
        .args(["--entrypoint", "/bin/sh", "postgres:19.0"])
        .args(["/init/secrets.sh", "/secrets"])
        .status()
        .unwrap();
    assert!(status.success(), "secrets.sh failed");
    for name in ["postgres_owner", "postgres_app", "s3_access", "s3_secret"] {
        std::fs::remove_file(dir.path().join(name)).unwrap();
        std::os::unix::fs::symlink(secrets_dir().join(name), dir.path().join(name)).unwrap();
    }
    dir
}

/// The platform's programs, pointed at this test's database, bucket and secrets.
pub struct Platform {
    pub secrets: tempfile::TempDir,
}

impl Platform {
    fn prepare() -> Self {
        let synced = Command::new("uv")
            .args(["sync", "--frozen", "--all-packages", "--quiet"])
            .current_dir(root())
            .status()
            .unwrap();
        assert!(synced.success(), "uv sync failed");
        Self { secrets: secrets() }
    }

    pub fn key(&self, name: &str) -> Vec<u8> {
        let hex = std::fs::read_to_string(self.secrets.path().join(name)).unwrap();
        pelorant_gateway::canonical::unhex(hex.trim()).unwrap()
    }

    fn command(&self, program: &str, database: &str, bucket: &str) -> Command {
        let mut command = Command::new(root().join(".venv/bin").join(program));
        // Nothing from this shell but what a program needs to run.
        command
            .env_clear()
            .env("PATH", std::env::var("PATH").unwrap())
            .env("PELORANT_SECRETS_DIR", self.secrets.path())
            .env("PELORANT_DB_NAME", database)
            .env("PELORANT_S3_BUCKET", bucket)
            .current_dir(root());
        command
    }

    pub fn migrate(&self, database: &str, bucket: &str) {
        let status = self
            .command("pelorant-platform", database, bucket)
            .arg("migrate")
            .status()
            .unwrap();
        assert!(status.success(), "the platform's migration failed");
    }

    fn create_admin(&self, database: &str, bucket: &str, email: &str) {
        let mut child = self
            .command("pelorant-platform", database, bucket)
            .args(["create-admin", "--email", email, "--name", "Root"])
            .arg("--password-stdin")
            .stdin(Stdio::piped())
            .spawn()
            .unwrap();
        writeln!(child.stdin.take().unwrap(), "{PASSWORD}").unwrap();
        assert!(child.wait().unwrap().success());
    }

    fn serve(&self, database: &str, bucket: &str) -> (Server, String) {
        let port = std::net::TcpListener::bind("127.0.0.1:0")
            .unwrap()
            .local_addr()
            .unwrap()
            .port();
        let child = self
            .command("python", database, bucket)
            .args(["-m", "uvicorn", "--factory"])
            .arg("pelorant_platform.core.app:create_app")
            .args(["--host", "127.0.0.1", "--log-level", "warning"])
            .args(["--port", &port.to_string()])
            .spawn()
            .unwrap();
        (Server(child), format!("http://127.0.0.1:{port}"))
    }

    fn read_file(&self, database: &str, bucket: &str, org: Uuid, key: &str) -> String {
        let out = self
            .command("python", database, bucket)
            .arg("gateway/tests/read_platform_file.py")
            .args([&org.to_string(), key])
            .output()
            .unwrap();
        let errors = String::from_utf8_lossy(&out.stderr);
        assert!(
            out.status.success(),
            "the platform could not read {key}: {errors}"
        );
        String::from_utf8(out.stdout).unwrap()
    }
}

struct Server(Child);

impl Drop for Server {
    fn drop(&mut self) {
        let _ = self.0.kill();
        let _ = self.0.wait();
    }
}

struct Api {
    base: String,
    http: reqwest::Client,
}

impl Api {
    async fn ready(&self) {
        let start = Instant::now();
        while self
            .http
            .get(format!("{}/health", self.base))
            .send()
            .await
            .is_err()
        {
            assert!(start.elapsed() < Duration::from_secs(60), "no platform");
            tokio::time::sleep(Duration::from_millis(100)).await;
        }
    }

    async fn call(&self, method: reqwest::Method, path: &str, token: &str, body: Value) -> Value {
        let mut request = self.http.request(method, format!("{}{path}", self.base));
        if !token.is_empty() {
            request = request.bearer_auth(token);
        }
        let reply = request.json(&body).send().await.unwrap();
        let status = reply.status();
        let text = reply.text().await.unwrap();
        assert!(status.is_success(), "{path}: {status} {text}");
        serde_json::from_str(&text).unwrap_or(Value::Null)
    }

    async fn post(&self, path: &str, token: &str, body: Value) -> Value {
        self.call(reqwest::Method::POST, path, token, body).await
    }

    async fn put(&self, path: &str, token: &str, body: Value) -> Value {
        self.call(reqwest::Method::PUT, path, token, body).await
    }

    async fn sign_in(&self, email: &str) -> Value {
        let body = json!({ "email": email, "password": PASSWORD });
        self.post("/auth/sign-in", "", body).await
    }
}

fn id(created: &Value) -> Uuid {
    created["id"].as_str().unwrap().parse().unwrap()
}

#[tokio::test(flavor = "multi_thread", worker_threads = 4)]
#[ignore = "needs uv and Docker; listed in scripts/evidence.d/gateway-core"]
async fn a_platform_sign_in_asks_the_gateway_and_signing_out_stops_it_stubbed() {
    let (models, _spend) = real_model_layer().await;
    let g = Gateway::with(Options {
        models: Some(models),
        platform: Some(Platform::prepare()),
        ..Options::default()
    })
    .await;
    let platform = g.platform.as_ref().unwrap();
    let (database, bucket) = (&g.database, &g.bucket);
    platform.create_admin(database, bucket, "root@example.invalid");
    let (_server, base) = platform.serve(database, bucket);
    let api = Api {
        base,
        http: reqwest::Client::new(),
    };
    api.ready().await;

    let root = api.sign_in("root@example.invalid").await;
    let org_id = id(&api
        .post(
            "/organisations",
            root["access_token"].as_str().unwrap(),
            json!({ "slug": "acme", "name": "Acme", "admin_email": "boss@example.invalid",
                    "admin_name": "Boss", "admin_password": PASSWORD }),
        )
        .await);
    let boss = api.sign_in("boss@example.invalid").await;
    let boss = boss["access_token"].as_str().unwrap();
    let org = format!("/organisations/{org_id}");
    let domain_id = id(&api
        .post(
            &format!("{org}/domains"),
            boss,
            json!({ "slug": "hr", "name": "HR" }),
        )
        .await);
    let person = id(&api
        .post(
            &format!("{org}/members"),
            boss,
            json!({ "email": "staff@example.invalid", "name": "Staff", "password": PASSWORD }),
        )
        .await);
    let role = json!({ "user_id": person, "role": "member", "domain_id": domain_id });
    api.put(&format!("{org}/roles"), boss, role).await;
    let group = id(&api
        .post(
            &format!("{org}/groups"),
            boss,
            json!({ "name": "All staff" }),
        )
        .await);
    let membership = format!("{org}/groups/{group}/members/{person}");
    api.put(&membership, boss, Value::Null).await;

    // Publishing and indexing are not built in the platform yet, so the test writes them.
    let mut manifest = world::manifest(100_000, 1_000, 8, "answer");
    for job in ["embedding", "reranker", "generation"] {
        manifest[job]["model"] = "stub-1".into();
    }
    let mut published = Org {
        org_id,
        domain_id,
        groups: vec![group],
        admin: person,
        member: person,
        release_id: String::new(),
        docs: Vec::new(),
    };
    let text = "How many weeks of parental leave do staff get? 18.";
    world::publish(
        &g.services(),
        &mut published,
        &[doc("Leave", text)],
        &manifest,
    )
    .await;

    let signed_in = api.sign_in("staff@example.invalid").await;
    let token = signed_in["gateway_token"].as_str().unwrap();
    let body = json!({ "domain_id": domain_id,
                       "question": "How many weeks of parental leave do staff get?" });
    let reply = g.post(token, &body).await;
    assert_eq!(reply.outcome(), "answered", "{}", reply.body);
    let trace = g.trace(reply.trace_id()).await;
    assert_eq!(trace["user_id"], person.to_string());
    assert_eq!(trace["access"]["groups"], json!([group]));

    // Written by the gateway under the platform's data key, read back by the platform.
    g.settled().await;
    let counters = &g.app.writer.counters;
    assert_eq!(
        counters
            .failed_files
            .load(std::sync::atomic::Ordering::SeqCst),
        0
    );
    let stored = |kind, reference: &Value| {
        let key = object_key(&org_id.to_string(), kind, reference.as_str().unwrap());
        platform.read_file(database, bucket, org_id, &key)
    };
    assert_eq!(
        stored("artifact", &trace["answer"]["text_ref"]),
        reply.text()
    );
    assert!(stored("prompt", &trace["prompt"]["text_ref"]).contains("<<passage 1 "));

    let refresh = json!({ "refresh_token": signed_in["refresh_token"] });
    api.post("/auth/sign-out", "", refresh).await;
    assert_eq!(g.post(token, &body).await.status, 401);
}
