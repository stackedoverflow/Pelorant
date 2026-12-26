//! The real binary: killed mid-call, restarted, and checked.

use std::io::{BufRead, BufReader};
use std::path::Path;
use std::process::{Child, Command, Stdio};

use serde_json::json;
use tempfile::TempDir;

use crate::batch::batch;
use crate::fake;
use crate::harness::{self, TOKEN, ask, until};

struct Service {
    child: Child,
    url: String,
}

impl Service {
    fn start(dir: &Path, config: &Path, paid: bool) -> Self {
        let mut env = harness::env(dir, paid);
        env.insert("PELORANT_MODELS_ADDR".into(), "127.0.0.1:0".into());
        env.insert(
            "PELORANT_MODELS_CONFIG".into(),
            config.display().to_string(),
        );
        let mut child = Command::new(env!("CARGO_BIN_EXE_pelorant-models"))
            .env_clear()
            .envs(env)
            .stdout(Stdio::piped())
            .spawn()
            .unwrap();
        let mut lines = BufReader::new(child.stdout.take().unwrap()).lines();
        let port = loop {
            let line = lines.next().expect("the service stopped").unwrap();
            if let Some((_, address)) = line.split_once("listening address=") {
                break address.trim().to_owned();
            }
        };
        // Keep draining so the service never blocks on a full pipe.
        std::thread::spawn(move || lines.for_each(drop));
        Self {
            child,
            url: format!("http://{port}"),
        }
    }

    fn kill(mut self) {
        self.child.kill().unwrap();
        self.child.wait().unwrap();
    }
}

impl Drop for Service {
    fn drop(&mut self) {
        let _ = self.child.kill();
        let _ = self.child.wait();
    }
}

#[tokio::test(flavor = "multi_thread")]
async fn money_reserved_before_a_crash_counts_as_spent() {
    let (fake, fake_url) = fake::start().await;
    let dir = TempDir::new().unwrap();
    let config = dir.path().join("models.toml");
    std::fs::write(&config, harness::config(&fake_url)).unwrap();
    let client = reqwest::Client::new();
    let service = Service::start(dir.path(), &config, true);
    let request = client
        .post(format!("{}/v1/generate", service.url))
        .bearer_auth(TOKEN);
    let call = tokio::spawn(request.json(&ask("FAKE_HANG")).send());
    until(|| fake.count("chat") == 1).await;
    service.kill();
    assert!(call.await.unwrap().is_err());
    let events = harness::events(dir.path());
    assert_eq!(events.len(), 1);
    assert_eq!(events[0]["event"], "reserve");

    let service = Service::start(dir.path(), &config, true);
    let (status, spend) = harness::get(&client, &service.url, "/v1/spend").await;
    assert_eq!(status, 200);
    assert_eq!(spend["spent"], events[0]["amount_nano"]);
    assert_eq!(spend["reserved"], 0);
}

#[tokio::test(flavor = "multi_thread")]
async fn a_batch_survives_a_restart_and_is_paid_once() {
    let (fake, fake_url) = fake::start().await;
    fake.state.lock().unwrap().batch_status = "in_progress";
    let dir = TempDir::new().unwrap();
    let config = dir.path().join("models.toml");
    std::fs::write(&config, harness::config(&fake_url)).unwrap();
    let client = reqwest::Client::new();
    let body = batch("restart", &["one"]);
    let service = Service::start(dir.path(), &config, true);
    let (_, first) = harness::post(&client, &service.url, "/v1/batches", &body).await;
    let id = first["batch_id"].as_str().unwrap().to_owned();
    until(|| fake.count("batch_create") == 1).await;
    tokio::time::sleep(std::time::Duration::from_millis(100)).await;
    service.kill();

    // With paid calls off the batch waits, and nothing new is sent.
    let service = Service::start(dir.path(), &config, false);
    let (_, again) = harness::post(&client, &service.url, "/v1/batches", &body).await;
    assert_eq!(again["batch_id"], id.as_str());
    service.kill();

    fake.state.lock().unwrap().batch_status = "completed";
    let service = Service::start(dir.path(), &config, true);
    let (_, spend) = harness::get(&client, &service.url, "/v1/spend").await;
    assert!(spend["reserved"].as_u64().unwrap() > 0 || spend["spent"].as_u64().unwrap() > 0);
    let (_, again) = harness::post(&client, &service.url, "/v1/batches", &body).await;
    assert_eq!(again["batch_id"], id.as_str());
    for _ in 0..500 {
        let (_, s) = harness::get(&client, &service.url, &format!("/v1/batches/{id}")).await;
        if s["state"] == json!("done") {
            break;
        }
        tokio::time::sleep(std::time::Duration::from_millis(10)).await;
    }
    let events = harness::events(dir.path());
    let kinds: Vec<&str> = events
        .iter()
        .map(|e| e["event"].as_str().unwrap())
        .collect();
    assert_eq!(kinds, ["reserve", "settle"]);
    assert_eq!(fake.count("batch_create"), 1);
    assert_eq!(fake.count("upload"), 1);
}
