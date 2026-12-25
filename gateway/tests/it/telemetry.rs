//! What leaves for a collector: IDs and figures, never text or keys, and never at the cost of
//! a slow answer.

use std::sync::{Arc, Mutex};
use std::time::{Duration, Instant};

use axum::Router;
use axum::body::Bytes;
use axum::extract::State;
use axum::routing::post;
use serde_json::{Value, json};
use uuid::Uuid;

use crate::harness::{Gateway, Options, secret};
use crate::stub::{Script, answer};
use crate::world::doc;

/// Long and unlike anything else, so it can't turn up by chance.
const QUESTION_MARK: &str = "zqquestionmarkerzq";
const ANSWER_MARK: &str = "zqanswermarkerzq";
const TITLE_MARK: &str = "zqtitlemarkerzq";
const TEXT_MARK: &str = "zqdocumentmarkerzq";
const VERSION_MARK: &str = "zqversionmarkerzq";
const QUESTION_ID_MARK: &str = "zqquestionidmarkerzq";

type Received = Arc<Mutex<Vec<u8>>>;

async fn serve(router: Router) -> String {
    let listener = tokio::net::TcpListener::bind("127.0.0.1:0").await.unwrap();
    let url = format!("http://{}", listener.local_addr().unwrap());
    tokio::spawn(async move { axum::serve(listener, router).await.unwrap() });
    url
}

async fn collector() -> (String, Received) {
    let received = Received::default();
    let router = Router::new()
        .route(
            "/v1/traces",
            post(|State(r): State<Received>, body: Bytes| async move {
                r.lock().unwrap().extend_from_slice(&body);
            }),
        )
        .with_state(received.clone());
    (serve(router).await, received)
}

fn sending_to(url: String) -> Options {
    Options {
        telemetry_url: Some(url),
        ..Options::default()
    }
}

fn holds(bytes: &[u8], text: &str) -> bool {
    bytes.windows(text.len()).any(|w| w == text.as_bytes())
}

#[tokio::test(flavor = "multi_thread", worker_threads = 2)]
async fn telemetry_carries_ids_and_figures_and_no_text_or_key_stubbed() {
    let (url, received) = collector().await;
    let g = Gateway::with(sending_to(url)).await;
    let text = format!("Parental leave is 18 weeks. {TEXT_MARK}");
    let a = g.organisation(&[doc(TITLE_MARK, &text)]).await;
    g.sql(format!(
        "INSERT INTO document_versions (org_id, document_id, version, content_sha256, media_type, \
         bytes, effective_from) SELECT org_id, document_id, '{VERSION_MARK}', content_sha256, \
         media_type, bytes, effective_from FROM document_versions WHERE org_id = '{o}'; \
         UPDATE chunks SET version = '{VERSION_MARK}' WHERE org_id = '{o}'",
        o = a.org_id
    ))
    .await;
    g.stub.set(Script {
        steps: answer(&[ANSWER_MARK, " 18 weeks [1]."]),
        ..Script::default()
    });
    let question = format!("How long is parental leave? {QUESTION_MARK}");
    let token = g.token(&a, a.admin);
    let run = Uuid::now_v7();
    g.sql(format!(
        "INSERT INTO eval_runs (org_id, run_id, domain_id, kind, state, test_set, \
         test_set_version, record) VALUES ('{}','{run}','{}','compare','running','dev','1','{{}}')",
        a.org_id, a.domain_id
    ))
    .await;
    let body = json!({
        "domain_id": a.domain_id, "question": question, "release_id": a.release_id,
        "eval": { "run_id": run, "question_id": QUESTION_ID_MARK, "role": "live" },
    });
    let reply = g.post(&token, &body).await;
    assert!(reply.body.contains(ANSWER_MARK) && reply.body.contains(TEXT_MARK));
    let trace = g.trace(reply.trace_id()).await;
    assert_eq!(trace["passages"][0]["version"], VERSION_MARK);
    g.app
        .telemetry
        .as_ref()
        .unwrap()
        .close(Duration::from_secs(10))
        .await;

    let sent = received.lock().unwrap().clone();
    for expected in [
        reply.trace_id(),
        &a.release_id,
        a.chunk(TITLE_MARK),
        "openinference.span.kind",
        "RETRIEVER",
        "RERANKER",
        "llm.token_count.prompt",
        "retrieval.documents.0.document.id",
        "assay.upstream_wait_us",
        "generate",
    ] {
        assert!(holds(&sent, expected), "{expected} is missing");
    }
    for mark in [
        QUESTION_MARK,
        ANSWER_MARK,
        TITLE_MARK,
        TEXT_MARK,
        VERSION_MARK,
        QUESTION_ID_MARK,
        "parental",
        "18 weeks",
        "stub-token",
        &token,
        &secret("qdrant_key"),
        &secret("postgres_app"),
        &secret("s3_secret"),
    ] {
        assert!(!holds(&sent, mark), "text or a key was sent");
    }
}

#[tokio::test(flavor = "multi_thread", worker_threads = 2)]
async fn a_slow_or_missing_collector_does_not_slow_an_answer_stubbed() {
    // Takes the request and never replies.
    let stuck = serve(Router::new().route(
        "/v1/traces",
        post(|| async { std::future::pending::<()>().await }),
    ))
    .await;
    let nobody = "http://127.0.0.1:1".to_owned();
    for url in [stuck, nobody] {
        let g = Gateway::with(sending_to(url.clone())).await;
        let a = g
            .organisation(&[doc("Leave", "Parental leave is 18 weeks.")])
            .await;
        // Across the exporter's first scheduled send, five seconds in.
        let start = Instant::now();
        while start.elapsed() < Duration::from_secs(7) {
            let asked = Instant::now();
            let reply = g.ask(&a, a.member, "How long is parental leave?").await;
            assert_eq!(reply.outcome(), "answered");
            let trace: Value = g.trace(reply.trace_id()).await;
            assert!(
                asked.elapsed() < Duration::from_secs(3),
                "{url}: {:?}, {trace}",
                asked.elapsed()
            );
            tokio::time::sleep(Duration::from_millis(100)).await;
        }
    }
}
