//! Removals during an answer, release changes, canaries and the real model layer.

use std::collections::HashMap;
use std::sync::Arc;
use std::sync::atomic::Ordering;
use std::time::Duration;

use pelorant_gateway::canonical::sha256_hex;
use pelorant_gateway::files::object_key;
use pelorant_gateway::retrieval;
use serde_json::{Value, json};
use uuid::Uuid;

use crate::harness::{Gateway, Options, Reply, passage, read, why};
use crate::stub::{Script, Step};
use crate::world::{self, Org, doc};

const QUESTION: &str = "How many weeks of parental leave do staff get?";

async fn org(g: &Gateway) -> Org {
    let leave = doc("Leave", "Parental leave is 18 weeks for all staff.");
    g.organisation(&[leave]).await
}

fn paused(before: &[&str], after: &[&str]) -> Script {
    let mut steps: Vec<Step> = before
        .iter()
        .map(|t| Step::Delta((*t).to_owned()))
        .collect();
    steps.push(Step::Pause);
    steps.extend(crate::stub::answer(after));
    Script {
        steps,
        ..Script::default()
    }
}

/// Asks, and runs `change` while the model is paused.
async fn during(g: &Gateway, a: &Org, user: Uuid, change: String) -> Reply {
    let body = json!({ "domain_id": a.domain_id, "question": QUESTION });
    let token = g.token(a, user);
    let request = async { read(g.send(&token, &body).await).await };
    let change = async {
        g.stub.paused.notified().await;
        // Give the gateway time to take what was sent before the pause.
        tokio::time::sleep(Duration::from_millis(200)).await;
        g.sql(change).await;
        g.stub.resume.notify_one();
    };
    let (reply, ()) = tokio::join!(request, change);
    reply
}

fn tombstone(a: &Org) -> String {
    format!(
        "INSERT INTO tombstones (org_id, tombstone_id, domain_id, document_id, reason) VALUES \
         ('{o}', gen_random_uuid(), '{d}', '{doc}', 'test'); \
         UPDATE orgs SET tombstone_version = tombstone_version + 1 WHERE org_id = '{o}'",
        o = a.org_id,
        d = a.domain_id,
        doc = a.document("Leave"),
    )
}

fn scrubbed(trace: &Value, a: &Org) {
    let p = passage(trace, a.chunk("Leave")).unwrap();
    assert_eq!(p["fate"], "removed");
    assert_eq!(p["text_ref"], "");
    assert_eq!(p["matched_words"], json!([]));
    assert!(why(trace, "access_removed").is_some());
    assert!(why(trace, "top_source").is_none());
    for field in ["answer", "prompt"] {
        assert!(
            trace[field].is_null() || trace[field]["text_ref"] == "",
            "{field}"
        );
    }
    for claim in trace["claims"].as_array().unwrap() {
        for check in claim["checks"].as_array().unwrap() {
            assert!(check.get("detail").is_none(), "{check}");
        }
    }
}

#[tokio::test(flavor = "multi_thread", worker_threads = 2)]
async fn a_source_removed_before_the_first_token_is_never_answered_from_stubbed() {
    let g = Gateway::start().await;
    let a = org(&g).await;
    g.stub.set(paused(&[], &["18 weeks [1]."]));
    let change = format!("DELETE FROM group_members WHERE user_id = '{}'", a.member);
    let reply = during(&g, &a, a.member, change).await;
    assert_eq!(reply.outcome(), "access_removed", "{}", reply.body);
    assert_eq!(reply.all("delta").count(), 0);
    scrubbed(&g.trace(reply.trace_id()).await, &a);
}

#[tokio::test(flavor = "multi_thread", worker_threads = 2)]
async fn a_tombstone_during_the_answer_withdraws_it_stubbed() {
    let g = Gateway::start().await;
    let a = org(&g).await;
    g.stub.set(paused(&["18 weeks [1]. "], &["More [1]."]));
    let reply = during(&g, &a, a.member, tombstone(&a)).await;
    assert!(reply.all("delta").count() > 0, "text was already on screen");
    assert_eq!(reply.outcome(), "access_removed", "{}", reply.body);
    let trace = g.trace(reply.trace_id()).await;
    scrubbed(&trace, &a);
    let checks: Vec<&str> = trace["decisions"]
        .as_array()
        .unwrap()
        .iter()
        .filter(|d| d["code"] == "access_recheck")
        .map(|d| d["result"].as_str().unwrap())
        .collect();
    assert_eq!(checks, ["unchanged", "removed"]);
    let lost: Vec<i64> = trace["decisions"]
        .as_array()
        .unwrap()
        .iter()
        .filter(|d| d["code"] == "access_recheck")
        .map(|d| d["value"].as_i64().unwrap())
        .collect();
    assert_eq!(lost, [0, 1]);
    // The next question finds nothing, in this release as in any other.
    g.stub.set(Script::default());
    let next = g.ask(&a, a.member, QUESTION).await;
    assert_eq!(next.outcome(), "refused");
    assert_eq!(g.trace(next.trace_id()).await["passages"], json!([]));
}

#[tokio::test(flavor = "multi_thread", worker_threads = 2)]
async fn a_release_change_mid_request_does_not_mix_releases_stubbed() {
    let g = Gateway::start().await;
    let a = org(&g).await;
    let strict = world::manifest(950_000, 1_000, 8, "answer");
    let second = world::add_release(&g.services(), &a, 2, &strict).await;
    g.stub.set(paused(&["18 weeks [1]. "], &[]));
    let change = format!(
        "UPDATE domain_traffic SET live_release = '{second}' WHERE org_id = '{}'",
        a.org_id
    );
    let reply = during(&g, &a, a.member, change).await;
    assert_eq!(reply.outcome(), "answered");
    let trace = g.trace(reply.trace_id()).await;
    assert_eq!(trace["used"]["release_id"], a.release_id);
    assert_eq!(trace["used"]["threshold"], 500_000);
    // A new conversation gets the new release, whose line the same score misses.
    g.stub.set(Script::default());
    let next = g.ask(&a, a.member, QUESTION).await;
    assert_eq!(next.one("accepted")["release"]["id"], second);
    assert_eq!(next.outcome(), "refused");
}

#[tokio::test(flavor = "multi_thread", worker_threads = 2)]
async fn canary_sessions_keep_their_side_until_the_experiment_ends_stubbed() {
    let g = Gateway::start().await;
    let a = org(&g).await;
    let manifest = world::manifest(400_000, 1_000, 8, "answer");
    let candidate = world::add_release(&g.services(), &a, 2, &manifest).await;
    let experiment = Uuid::now_v7();
    let traffic = |share: u32| {
        format!(
            "UPDATE domain_traffic SET candidate_release = '{candidate}', \
             experiment_id = '{experiment}', share_bp = {share} WHERE org_id = '{}'",
            a.org_id
        )
    };
    let token = g.token(&a, a.member);
    let ask = |session: Option<Value>| {
        let mut body = json!({ "domain_id": a.domain_id, "question": QUESTION });
        if let Some(s) = session {
            body["session_id"] = s;
        }
        let (g, token) = (&g, &token);
        async move { g.post(token, &body).await }
    };

    g.sql(traffic(10_000)).await;
    let first = ask(None).await;
    assert_eq!(first.one("accepted")["role"], "candidate");
    assert_eq!(first.one("accepted")["release"]["id"], candidate);
    let session = first.one("accepted")["session_id"].clone();
    let trace = g.trace(first.trace_id()).await;
    assert_eq!(trace["role"], "candidate");
    let bucket = trace["decisions"]
        .as_array()
        .unwrap()
        .iter()
        .find(|d| d["code"] == "canary_bucket")
        .unwrap();
    let expected = retrieval::bucket(&experiment.to_string(), session.as_str().unwrap());
    assert_eq!(bucket["value"], expected);

    // A share of zero stops the experiment; its sessions move to live at their next question.
    g.sql(traffic(0)).await;
    let fresh = ask(None).await;
    assert_eq!(fresh.one("accepted")["role"], "live");
    let moved = ask(Some(session.clone())).await;
    assert_eq!(moved.one("accepted")["release"]["id"], a.release_id);
    assert_eq!(moved.one("accepted")["role"], "live");
    g.sql(traffic(10_000)).await;
    // Raising the share again moves neither conversation.
    for s in [session, fresh.one("accepted")["session_id"].clone()] {
        assert_eq!(ask(Some(s)).await.one("accepted")["role"], "live");
    }
}

#[tokio::test(flavor = "multi_thread", worker_threads = 2)]
async fn naming_a_release_is_for_owners_and_marks_an_experiment_stubbed() {
    let g = Gateway::start().await;
    let a = org(&g).await;
    let manifest = world::manifest(400_000, 1_000, 8, "answer");
    let other = world::add_release(&g.services(), &a, 2, &manifest).await;
    let body = json!({ "domain_id": a.domain_id, "question": QUESTION, "release_id": other });
    assert_eq!(g.post(&g.token(&a, a.member), &body).await.status, 404);
    let reply = g.post(&g.token(&a, a.admin), &body).await;
    assert_eq!(reply.outcome(), "answered");
    let trace = g.trace(reply.trace_id()).await;
    assert_eq!(trace["kind"], "experiment");
    assert_eq!(trace["role"], "none");
    assert_eq!(trace["used"]["release_id"], other);
}

#[tokio::test(flavor = "multi_thread", worker_threads = 2)]
async fn a_release_that_does_not_match_its_id_is_not_used_stubbed() {
    let g = Gateway::start().await;
    let a = org(&g).await;
    g.sql(
        "UPDATE releases SET manifest = jsonb_set(manifest, '{refusal_threshold}', '0')".to_owned(),
    )
    .await;
    assert_eq!(g.ask(&a, a.member, QUESTION).await.status, 500);
    g.sql(format!(
        "DELETE FROM domain_traffic WHERE org_id = '{}'",
        a.org_id
    ))
    .await;
    assert_eq!(g.ask(&a, a.member, QUESTION).await.status, 409);
}

/// The real model layer with its stub adapter, and where its spending record is kept.
pub async fn real_model_layer() -> ((String, String), tempfile::TempDir) {
    let spend = tempfile::tempdir().unwrap();
    let config = r#"
        [jobs]
        answer = "stub"
        embed = "stub"
        rerank = "stub"
        [spend]
        lifetime_limit = 0
        [budgets]
        other = 0
        [connections.stub]
        provider = "stub"
        adapter = "stub"
        model = "stub-1"
        family = "stub"
        hosted = false
        pinned = true
        features = ["stream", "schema", "temperature", "reasoning", "batch"]
        dimensions = 16
    "#;
    let env = HashMap::from([
        ("MODELS_TOKEN".to_owned(), "models-test-token".to_owned()),
        (
            "PELORANT_SPEND_DIR".to_owned(),
            spend.path().display().to_string(),
        ),
        ("PELORANT_SPEND_INIT".to_owned(), "yes".to_owned()),
    ]);
    let models = pelorant_models::service::App::new(config, env).unwrap();
    let listener = tokio::net::TcpListener::bind("127.0.0.1:0").await.unwrap();
    let url = format!("http://{}", listener.local_addr().unwrap());
    let router = pelorant_models::http::router(Arc::clone(&models));
    tokio::spawn(async move { axum::serve(listener, router).await.unwrap() });

    ((url, "models-test-token".to_owned()), spend)
}

/// The real model layer with its stub adapter: the wire formats agree, and no money is spent.
#[tokio::test(flavor = "multi_thread", worker_threads = 2)]
async fn the_real_model_layer_with_stub_connections_answers_stubbed() {
    let (models, _spend) = real_model_layer().await;
    let g = Gateway::with(Options {
        models: Some(models),
        ..Options::default()
    })
    .await;
    let mut manifest = world::manifest(100_000, 1_000, 8, "answer");
    for job in ["embedding", "reranker", "generation"] {
        manifest[job]["model"] = "stub-1".into();
    }
    let text = doc(
        "Leave",
        "How many weeks of parental leave do staff get? 18.",
    );
    let a = g.organisation_with(&[text], &manifest).await;
    let reply = g.ask(&a, a.member, QUESTION).await;
    assert_eq!(reply.outcome(), "answered", "{}", reply.body);
    assert!(reply.text().starts_with("Stub answer "));
    let trace = g.trace(reply.trace_id()).await;
    assert_eq!(trace["degraded"], json!([]));
    assert_eq!(trace["calls"].as_array().unwrap().len(), 3);
    assert_eq!(trace["calls"][2]["model_reported"], "stub-1");
    assert!(trace["calls"][2]["output_tokens"].as_u64().unwrap() > 0);
}

#[tokio::test(flavor = "multi_thread", worker_threads = 2)]
async fn someone_deactivated_mid_answer_still_leaves_a_record_without_the_text_stubbed() {
    let g = Gateway::start().await;
    let a = org(&g).await;
    // The number is in no source, so the check's detail would quote it from the answer. It is
    // long so that it can't turn up by chance inside a hex ID.
    g.stub
        .set(paused(&["407129318 weeks [1][7]. "], &["More [1]."]));
    let user = a.member;
    let change = format!(
        "UPDATE users SET active = false WHERE user_id = '{user}'; \
         DELETE FROM auth_sessions WHERE user_id = '{user}'; \
         DELETE FROM group_members WHERE user_id = '{user}'; \
         DELETE FROM role_assignments WHERE user_id = '{user}'"
    );
    let reply = during(&g, &a, user, change).await;
    assert!(reply.all("delta").count() > 0, "text was already on screen");
    assert_eq!(reply.outcome(), "access_removed", "{}", reply.body);

    let trace = g.trace(reply.trace_id()).await;
    scrubbed(&trace, &a);
    assert_eq!(trace["user_id"], user.to_string());
    let record = trace.to_string();
    for derived in ["407129318", "Parental leave", "passage 7"] {
        assert!(
            !record.contains(derived),
            "{derived} is still in the record"
        );
    }
    g.settled().await;
    let counters = &g.app.writer.counters;
    assert_eq!(counters.failed.load(Ordering::SeqCst), 0);
    assert_eq!(counters.failed_files.load(Ordering::SeqCst), 0);
    assert!(counters.healthy());
    // The question is the asker's own and is kept; nothing from the document is stored.
    let org_id = a.org_id.to_string();
    let wrapped = g.files.wrap_data_key(&org_id, &[7; 32]).unwrap();
    let key = g.files.data_key(&org_id, &wrapped).unwrap();
    let stored = |text: &str| object_key(&org_id, "artifact", &sha256_hex(text.as_bytes()));
    assert!(g.files.get(&key, &stored(QUESTION)).await.is_ok());
    let passage = "Parental leave is 18 weeks for all staff.";
    assert!(g.files.get(&key, &stored(passage)).await.is_err());
}

#[tokio::test(flavor = "multi_thread", worker_threads = 2)]
async fn a_record_waits_for_a_purge_that_is_looking_and_is_checked_after_it_stubbed() {
    let g = Gateway::start().await;
    let a = org(&g).await;
    g.stub.set(paused(&["18 weeks [1]. "], &["More [1]."]));
    let mut purge = g.owner.begin().await.unwrap();
    sqlx::query("SELECT pg_advisory_xact_lock(hashtextextended($1, 0))")
        .bind(format!("traces:{}", a.org_id))
        .execute(&mut *purge)
        .await
        .unwrap();
    let reply = during(&g, &a, a.member, "SELECT 1".to_owned()).await;
    assert_eq!(reply.outcome(), "answered", "{}", reply.body);
    tokio::time::sleep(Duration::from_millis(500)).await;
    let early: i64 = sqlx::query_scalar("SELECT count(*) FROM traces WHERE trace_id = $1::uuid")
        .bind(reply.trace_id())
        .fetch_one(&mut *purge)
        .await
        .unwrap();
    assert_eq!(early, 0, "a record went in while the purge was looking");
    // Deleted after the answer, while its record waited: nothing will come back to clean it.
    g.sql(tombstone(&a)).await;
    purge.rollback().await.unwrap();

    let trace = g.trace(reply.trace_id()).await;
    let p = passage(&trace, a.chunk("Leave")).unwrap();
    assert_eq!(
        (&p["fate"], &p["text_ref"]),
        (&json!("removed"), &json!(""))
    );
    assert!(why(&trace, "top_source").is_none());
    let org_id = a.org_id.to_string();
    let wrapped = g.files.wrap_data_key(&org_id, &[7; 32]).unwrap();
    let key = g.files.data_key(&org_id, &wrapped).unwrap();
    let passage = "Parental leave is 18 weeks for all staff.";
    let stored = object_key(&org_id, "artifact", &sha256_hex(passage.as_bytes()));
    assert!(
        g.files.get(&key, &stored).await.is_err(),
        "its words were stored"
    );
}

/// Asks a question and holds the tombstone list, which the end check reads, for this long from
/// just before the answer ends.
async fn ask_while_the_end_check_waits(g: &Gateway, a: &Org, held: Duration) -> Reply {
    g.stub.set(paused(&["18 weeks [1]. "], &["More [1]."]));
    let body = json!({ "domain_id": a.domain_id, "question": QUESTION });
    let token = g.token(a, a.member);
    let request = async { read(g.send(&token, &body).await).await };
    let block = async {
        g.stub.paused.notified().await;
        tokio::time::sleep(Duration::from_millis(200)).await;
        let mut lock = g.owner.begin().await.unwrap();
        sqlx::query("LOCK TABLE tombstones IN ACCESS EXCLUSIVE MODE")
            .execute(&mut *lock)
            .await
            .unwrap();
        g.stub.resume.notify_one();
        tokio::time::sleep(held).await;
        lock.rollback().await.unwrap();
    };
    tokio::join!(request, block).0
}

#[tokio::test(flavor = "multi_thread", worker_threads = 2)]
async fn an_answer_whose_last_check_is_only_slow_is_kept_stubbed() {
    let g = Gateway::start().await;
    let a = org(&g).await;
    let reply = ask_while_the_end_check_waits(&g, &a, Duration::from_secs(1)).await;
    assert_eq!(reply.outcome(), "answered", "{}", reply.body);
}

#[tokio::test(flavor = "multi_thread", worker_threads = 2)]
async fn an_answer_whose_last_check_cannot_run_is_withdrawn_as_unconfirmed_stubbed() {
    let g = Gateway::start().await;
    let a = org(&g).await;
    let reply = ask_while_the_end_check_waits(&g, &a, Duration::from_secs(4)).await;
    assert_eq!(reply.outcome(), "access_removed", "{}", reply.body);
    let codes: Vec<&str> = reply.one("done")["why"]
        .as_array()
        .unwrap()
        .iter()
        .map(|w| w["code"].as_str().unwrap())
        .collect();
    assert!(codes.contains(&"access_unconfirmed"), "{codes:?}");
    assert!(!codes.contains(&"access_removed"), "{codes:?}");
    g.trace(reply.trace_id()).await;
}
