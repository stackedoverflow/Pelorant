//! Eval requests (`contracts/query-events.md`).

use serde_json::{Value, json};
use uuid::Uuid;

use crate::harness::{Gateway, Options, Reply, passage};
use crate::world::{self, Doc, Org, doc};

const QUESTION: &str = "How many weeks of parental leave do staff get?";

async fn org(g: &Gateway) -> Org {
    let managers = Doc {
        groups: vec![1],
        ..doc("Managers", "Parental leave for managers is 20 weeks.")
    };
    let staff = doc("Staff", "Parental leave is 18 weeks for all staff.");
    g.organisation(&[staff, managers]).await
}

async fn run(g: &Gateway, a: &Org, state: &str) -> Uuid {
    let run = Uuid::now_v7();
    g.sql(format!(
        "INSERT INTO eval_runs (org_id, run_id, domain_id, kind, state, test_set, \
         test_set_version, record) VALUES ('{}','{run}','{}','compare','{state}','dev','1','{{}}')",
        a.org_id, a.domain_id
    ))
    .await;
    run
}

fn body(a: &Org, run: Uuid, groups: Option<Value>) -> Value {
    let mut eval = json!({ "run_id": run, "question_id": "q-1", "role": "candidate" });
    if let Some(groups) = groups {
        eval["as_groups"] = groups;
    }
    json!({ "domain_id": a.domain_id, "question": QUESTION, "release_id": a.release_id, "eval": eval })
}

async fn ask(g: &Gateway, a: &Org, user: Uuid, body: &Value) -> Reply {
    g.post(&g.token(a, user), body).await
}

#[tokio::test(flavor = "multi_thread", worker_threads = 2)]
async fn an_eval_request_is_recorded_as_one_and_stands_alone_stubbed() {
    let g = Gateway::with(Options {
        cache_bytes: 1 << 24,
        ..Options::default()
    })
    .await;
    let a = org(&g).await;
    let live = g.ask(&a, a.admin, QUESTION).await;
    let run = run(&g, &a, "running").await;
    let mut request = body(&a, run, None);
    // A session sent along is not continued.
    request["session_id"] = live.one("accepted")["session_id"].clone();
    let reply = ask(&g, &a, a.admin, &request).await;
    assert_eq!(reply.outcome(), "answered", "{}", reply.body);
    assert_eq!(reply.one("done")["cached"], false);
    assert_eq!(reply.one("accepted")["role"], "candidate");
    assert_ne!(
        reply.one("accepted")["session_id"],
        live.one("accepted")["session_id"]
    );
    let trace = g.trace(reply.trace_id()).await;
    for (field, value) in [
        ("kind", json!("eval")),
        ("traffic", json!("simulated")),
        ("role", json!("candidate")),
        ("run_id", json!(run)),
        ("question_id", json!("q-1")),
    ] {
        assert_eq!(trace[field], value, "{field}");
    }
    let stored: (Option<Uuid>, Option<String>) =
        sqlx::query_as("SELECT run_id, question_id FROM traces WHERE trace_id = $1::uuid")
            .bind(reply.trace_id())
            .fetch_one(&g.owner)
            .await
            .unwrap();
    assert_eq!(stored, (Some(run), Some("q-1".to_owned())));
    // Every model call says it is an eval and which budget pays, so its cost is counted and
    // capped apart from live questions.
    let billed = g.stub.billed.lock().unwrap().clone();
    let expected: Vec<_> = [("live", "other"), ("eval", "eval-runs")]
        .into_iter()
        .flat_map(|(purpose, budget)| {
            ["embed", "rerank", "answer"].map(|job| (job, purpose.to_owned(), budget.to_owned()))
        })
        .collect();
    assert_eq!(billed, expected);
    // Nor is its answer kept for anyone else, or taken from what was kept.
    let twice = ask(&g, &a, a.admin, &body(&a, run, None)).await;
    assert_eq!(twice.one("done")["cached"], false);
}

#[tokio::test(flavor = "multi_thread", worker_threads = 2)]
async fn as_groups_can_only_narrow_what_is_read_stubbed() {
    let g = Gateway::start().await;
    let a = org(&g).await;
    let other = org(&g).await;
    let run = run(&g, &a, "running").await;
    let seen = |groups: Option<Value>| {
        let body = body(&a, run, groups);
        let (g, a) = (&g, &a);
        async move {
            let reply = ask(g, a, a.admin, &body).await;
            let trace = g.trace(reply.trace_id()).await;
            let found = |t| passage(&trace, a.chunk(t)).is_some();
            (
                found("Staff"),
                found("Managers"),
                trace["access"]["groups"].clone(),
            )
        }
    };
    let (staff, managers, _) = seen(None).await;
    assert!(staff && managers, "an admin reads both");
    let (staff, managers, groups) = seen(Some(json!([a.groups[0]]))).await;
    assert!(staff && !managers);
    assert_eq!(groups, json!([a.groups[0]]));
    // Naming groups the caller doesn't hold adds nothing: here, another organisation's and
    // one that doesn't exist.
    for groups in [
        json!([]),
        json!([other.groups[0], other.groups[1]]),
        json!([Uuid::now_v7()]),
    ] {
        let (staff, managers, kept) = seen(Some(groups.clone())).await;
        assert!(!staff && !managers, "{groups}");
        assert_eq!(kept, json!([]));
    }
}

/// The search index is the first lock and Postgres the second. The second must hold the
/// narrowed groups too, not only everything the person may read.
#[tokio::test(flavor = "multi_thread", worker_threads = 2)]
async fn the_second_access_check_keeps_to_the_narrowed_groups_stubbed() {
    let g = Gateway::start().await;
    let a = org(&g).await;
    let run = run(&g, &a, "running").await;
    let stored = &a.docs[1];
    let managers = doc("Managers", "Parental leave for managers is 20 weeks.");
    // An index that wrongly says all staff may read the managers' document.
    world::index_point(
        &g.services(),
        &a,
        stored.document_id,
        &stored.chunk_id,
        &[a.groups[0]],
        &managers,
    )
    .await;
    let reply = ask(&g, &a, a.admin, &body(&a, run, Some(json!([a.groups[0]])))).await;
    let trace = g.trace(reply.trace_id()).await;
    let blocked = passage(&trace, &stored.chunk_id).unwrap();
    assert_eq!(blocked["fate"], "access_blocked");
    assert!(!reply.body.contains("20 weeks"));
}

#[tokio::test(flavor = "multi_thread", worker_threads = 2)]
async fn only_those_who_may_name_a_release_may_run_an_eval_of_a_running_run_stubbed() {
    let g = Gateway::start().await;
    let a = org(&g).await;
    let other = org(&g).await;
    let running = run(&g, &a, "running").await;
    let finished = run(&g, &a, "done").await;
    let theirs = run(&g, &other, "running").await;
    let refused = |user, body: Value| {
        let (g, a) = (&g, &a);
        async move {
            let reply = ask(g, a, user, &body).await;
            (reply.status, reply.body)
        }
    };
    assert_eq!(refused(a.member, body(&a, running, None)).await.0, 404);
    let missing = refused(a.admin, body(&a, Uuid::now_v7(), None)).await;
    assert_eq!(missing.0, 404);
    // A run that isn't running and another organisation's run look like a missing one.
    for run in [finished, theirs] {
        assert_eq!(refused(a.admin, body(&a, run, None)).await, missing);
    }
    let mut unnamed = body(&a, running, None);
    unnamed.as_object_mut().unwrap().remove("release_id");
    assert_eq!(refused(a.admin, unnamed).await.0, 400);
    for (field, value) in [
        ("role", json!("shadow")),
        ("question_id", json!("")),
        ("question_id", json!("q".repeat(201))),
        ("tenant", json!(other.org_id)),
    ] {
        let mut bad = body(&a, running, None);
        bad["eval"][field] = value;
        assert_eq!(refused(a.admin, bad).await.0, 400, "{field}");
    }
    g.settled().await;
    let traces: i64 = sqlx::query_scalar("SELECT count(*) FROM traces")
        .fetch_one(&g.owner)
        .await
        .unwrap();
    assert_eq!(traces, 0);
}
