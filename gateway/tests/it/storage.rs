//! A file store that refuses uploads, in front of the real one. The record must be written
//! anyway, and say what it could not keep.

use std::collections::HashMap;
use std::sync::atomic::Ordering;
use std::sync::{Arc, Mutex};

use axum::Router;
use axum::body::Bytes;
use axum::extract::{Request, State};
use axum::http::{Method, StatusCode};
use axum::response::{IntoResponse, Response};
use serde_json::{Value, json};

use pelorant_gateway::canonical::sha256_hex;
use pelorant_gateway::files::object_key;

use crate::harness::{FILES, Gateway, Options, valid_trace};
use crate::world::{Org, doc};

const QUESTION: &str = "How many weeks of parental leave do staff get?";
const TEXT: &str = "Parental leave is 18 weeks.";

#[derive(Default)]
struct Rules {
    /// Refuse uploads whose path holds this: all of them for an empty string.
    refuse: String,
    /// How many refusals each path gets.
    times: usize,
    /// For each uploaded path, how often it was refused and accepted.
    seen: HashMap<String, (usize, usize)>,
}

type Shared = Arc<Mutex<Rules>>;

async fn forward(State(rules): State<Shared>, request: Request) -> Response {
    let (parts, body) = request.into_parts();
    let path = parts.uri.path().to_owned();
    let body: Bytes = axum::body::to_bytes(body, 1 << 24).await.unwrap();
    if parts.method == Method::PUT {
        let mut rules = rules.lock().unwrap();
        let refuse = path.contains(&rules.refuse);
        let times = rules.times;
        let seen = rules.seen.entry(path).or_default();
        if refuse && seen.0 < times {
            seen.0 += 1;
            return StatusCode::INTERNAL_SERVER_ERROR.into_response();
        }
        seen.1 += 1;
    }
    // The signature covers the host, so it goes on as it arrived.
    let reply = reqwest::Client::new()
        .request(parts.method, format!("{FILES}{}", parts.uri))
        .headers(parts.headers)
        .body(body)
        .send()
        .await
        .unwrap();
    let status = reply.status();
    (status, reply.bytes().await.unwrap()).into_response()
}

async fn start(refuse: &str, times: usize) -> (Gateway, Org, Shared) {
    let rules = Shared::default();
    {
        let mut set = rules.lock().unwrap();
        set.refuse = refuse.to_owned();
        set.times = times;
    }
    let router = Router::new().fallback(forward).with_state(rules.clone());
    let listener = tokio::net::TcpListener::bind("127.0.0.1:0").await.unwrap();
    let url = format!("http://{}", listener.local_addr().unwrap());
    tokio::spawn(async move { axum::serve(listener, router).await.unwrap() });
    let g = Gateway::with(Options {
        files_url: Some(url),
        ..Options::default()
    })
    .await;
    let a = g.organisation(&[doc("Leave", TEXT)]).await;
    (g, a, rules)
}

/// Asks once and returns the stored record, the `documents` column and whether it is complete.
async fn record(g: &Gateway, a: &Org) -> (Value, usize, bool) {
    let reply = g.ask(a, a.member, QUESTION).await;
    assert_eq!(reply.outcome(), "answered", "{}", reply.body);
    g.settled().await;
    let (record, documents, complete): (sqlx::types::Json<Value>, i32, bool) = sqlx::query_as(
        "SELECT record, cardinality(documents), complete FROM traces WHERE trace_id = $1::uuid",
    )
    .bind(reply.trace_id())
    .fetch_one(&g.owner)
    .await
    .unwrap();
    (record.0, documents as usize, complete)
}

fn references(trace: &Value) -> [&Value; 4] {
    [
        &trace["question_ref"],
        &trace["passages"][0]["text_ref"],
        &trace["prompt"]["text_ref"],
        &trace["answer"]["text_ref"],
    ]
}

/// The record still meets its contract.
fn meets_contract(trace: &Value) {
    let mut whole = trace.clone();
    whole["missing"] = json!([]);
    whole["complete"] = true.into();
    valid_trace(&whole);
}

#[tokio::test(flavor = "multi_thread", worker_threads = 2)]
async fn a_refused_upload_is_tried_again_and_only_what_is_missing_stubbed() {
    let (g, a, rules) = start("", 1).await;
    let (trace, _, complete) = record(&g, &a).await;
    assert!(complete);
    valid_trace(&trace);
    assert!(references(&trace).iter().all(|r| r.as_str() != Some("")));
    let seen = rules.lock().unwrap().seen.clone();
    assert_eq!(seen.len(), 4, "question, passage, prompt, answer");
    assert!(seen.values().all(|s| *s == (1, 1)), "{seen:?}");
    assert_eq!(g.app.writer.counters.failed_files.load(Ordering::SeqCst), 0);
}

#[tokio::test(flavor = "multi_thread", worker_threads = 2)]
async fn texts_that_cannot_be_stored_are_said_to_be_missing_stubbed() {
    let (g, a, rules) = start("", usize::MAX).await;
    let (trace, documents, complete) = record(&g, &a).await;
    assert!(!complete);
    assert_eq!(trace["complete"], false);
    assert_eq!(trace["missing"], json!(["texts"]));
    for reference in references(&trace) {
        assert_eq!(reference, "");
    }
    meets_contract(&trace);
    // Who may read the record does not depend on whether its texts were kept.
    assert_eq!(documents, 1);
    let seen = rules.lock().unwrap().seen.clone();
    assert!(seen.values().all(|s| *s == (3, 0)), "{seen:?}");
    let counters = &g.app.writer.counters;
    assert_eq!(counters.failed_files.load(Ordering::SeqCst), 4);
    assert_eq!(counters.written.load(Ordering::SeqCst), 1);
}

#[tokio::test(flavor = "multi_thread", worker_threads = 2)]
async fn one_missing_text_leaves_the_others_referred_to_stubbed() {
    // Only the passage's file is refused. Its name is not known until the organisation is.
    let hash = sha256_hex(TEXT.as_bytes());
    let (g, a, _rules) = start(&hash, usize::MAX).await;
    let (trace, _, _) = record(&g, &a).await;
    let [question, passage, prompt, answer] = references(&trace);
    assert_eq!(passage, "");
    assert!(question != "" && prompt != "" && answer != "");
    assert_eq!(trace["missing"], json!(["texts"]));
    let name = object_key(&a.org_id.to_string(), "artifact", &hash);
    assert!(
        _rules
            .lock()
            .unwrap()
            .seen
            .keys()
            .any(|p| p.ends_with(&name))
    );
}

#[tokio::test(flavor = "multi_thread", worker_threads = 2)]
async fn a_key_that_does_not_open_is_said_on_the_record_stubbed() {
    let (g, a, rules) = start("nothing is refused", 0).await;
    g.sql(format!(
        "UPDATE orgs SET data_key_wrapped = decode(repeat('00', 60), 'hex') WHERE org_id = '{}'",
        a.org_id
    ))
    .await;
    let (trace, _, complete) = record(&g, &a).await;
    assert!(!complete);
    assert_eq!(trace["missing"], json!(["texts"]));
    for reference in references(&trace) {
        assert_eq!(reference, "");
    }
    assert!(rules.lock().unwrap().seen.is_empty());
}

/// A deletion may have removed the file, so the next answer sends the passage again.
#[tokio::test(flavor = "multi_thread", worker_threads = 2)]
async fn a_passage_is_stored_again_after_a_deletion_stubbed() {
    let (g, a, rules) = start("nothing is refused", 0).await;
    let name = object_key(
        &a.org_id.to_string(),
        "artifact",
        &sha256_hex(TEXT.as_bytes()),
    );
    let sent = || {
        let rules = rules.lock().unwrap();
        let found = rules.seen.iter().find(|(path, _)| path.ends_with(&name));
        found.map_or(0, |(_, counts)| counts.1)
    };
    record(&g, &a).await;
    let again = g.ask(&a, a.member, "How long is parental leave?").await;
    assert_eq!(again.outcome(), "answered");
    g.settled().await;
    assert_eq!(sent(), 1, "remembered while nothing is deleted");
    g.sql(format!(
        "UPDATE orgs SET tombstone_version = tombstone_version + 1 WHERE org_id = '{}'",
        a.org_id
    ))
    .await;
    record(&g, &a).await;
    assert_eq!(sent(), 2);
}
