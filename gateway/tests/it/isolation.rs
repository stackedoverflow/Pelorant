//! Two organisations with the same text must never see each other in any way.

use std::sync::atomic::Ordering;
use std::time::Duration;

use pelorant_gateway::store::{IndexRef, Sparse};
use serde_json::{Value, json};
use uuid::Uuid;

use crate::harness::{Gateway, LOGS, Options, Signer, claims, passage, stage, why};
use crate::stub::vector;
use crate::world::{self, Doc, INDEX, Org, doc};

const LEAVE: &str = "Parental leave is 18 weeks for all staff.";
const QUESTION: &str = "How many weeks of parental leave do staff get?";
/// 2026-12-25 in days since 1970-01-01.
const TODAY: i64 = 20_812;

/// Every chunk either search returns, with its keyword score.
async fn found(g: &Gateway, org: &Org, user: Uuid, as_of: i64) -> Option<Vec<(String, i64)>> {
    let who = g.app.verifier.identify(&g.token(org, user)).unwrap();
    let scope = g
        .app
        .verifier
        .scope(&g.app.db, &who, org.domain_id, Duration::from_secs(60))
        .await
        .unwrap();
    let index = IndexRef {
        collection: g.collection.clone(),
        index_id: INDEX.to_owned(),
    };
    let search = g.app.vectors.scoped(&scope, &index, as_of)?;
    let dense = search.dense(vector(QUESTION), 50, 64).await.unwrap();
    let sparse = Sparse {
        k1_milli: 1200,
        b_milli: 750,
        language: "english".to_owned(),
    };
    let keyword = search.keyword(QUESTION, &sparse, 50).await.unwrap();
    let mut ids: Vec<&String> = dense.iter().chain(&keyword).map(|h| &h.chunk_id).collect();
    ids.sort();
    ids.dedup();
    let score = |id: &String| {
        keyword
            .iter()
            .find(|h| &h.chunk_id == id)
            .map_or(0, |h| h.score)
    };
    Some(ids.into_iter().map(|id| (id.clone(), score(id))).collect())
}

fn ids(found: Option<Vec<(String, i64)>>) -> Vec<String> {
    found.unwrap().into_iter().map(|f| f.0).collect()
}

fn sorted(mut ids: Vec<String>) -> Vec<String> {
    ids.sort();
    ids
}

#[tokio::test(flavor = "multi_thread", worker_threads = 2)]
async fn the_search_filter_keeps_tenants_access_dates_and_deletions_apart() {
    let g = Gateway::start().await;
    let docs = [
        doc("Leave", LEAVE),
        Doc {
            groups: vec![1],
            ..doc("Managers", "Managers get 30 weeks of parental leave.")
        },
        Doc {
            effective_to: Some("2024-12-31"),
            ..doc("Expired", "Parental leave was 12 weeks for staff.")
        },
        Doc {
            effective_from: "2030-01-01",
            ..doc("Future", "Parental leave will be 40 weeks for staff.")
        },
        doc("Withdrawn", "Parental leave is 50 weeks for staff."),
        doc("Old version", "Parental leave is 60 weeks for staff."),
    ];
    let a = g.organisation(&docs).await;
    // Same words, same index ID, same collection: only the tenant differs.
    let b = g.organisation(&docs).await;
    g.sql(format!(
        "INSERT INTO tombstones (org_id, tombstone_id, domain_id, document_id, version, reason) VALUES \
         ('{o}', gen_random_uuid(), '{d}', '{w}', NULL, 'test'), ('{o}', gen_random_uuid(), '{d}', '{v}', '1', 'test')",
        o = a.org_id, d = a.domain_id, w = a.document("Withdrawn"), v = a.document("Old version"),
    ))
    .await;
    let chunk = |org: &Org, title| org.chunk(title).to_owned();
    // Another tenant's point that wrongly lists A's group: only the tenant condition keeps it out.
    let (stray, document) = (chunk(&b, "Leave"), b.document("Leave"));
    world::index_point(
        &g.services(),
        &b,
        document,
        &stray,
        &[a.groups[0]],
        &docs[0],
    )
    .await;

    assert_eq!(
        ids(found(&g, &a, a.member, TODAY).await),
        vec![chunk(&a, "Leave")]
    );
    assert_eq!(
        ids(found(&g, &a, a.admin, TODAY).await),
        sorted(vec![chunk(&a, "Leave"), chunk(&a, "Managers")]),
    );
    // As of 2024 the expired version applied and the future one still did not.
    assert_eq!(
        ids(found(&g, &a, a.member, 19_900).await),
        sorted(vec![chunk(&a, "Leave"), chunk(&a, "Expired")]),
    );
    world::index_point(
        &g.services(),
        &b,
        document,
        &stray,
        &[b.groups[0]],
        &docs[0],
    )
    .await;
    assert_eq!(
        ids(found(&g, &b, b.member, TODAY).await),
        sorted(vec![
            chunk(&b, "Leave"),
            chunk(&b, "Withdrawn"),
            chunk(&b, "Old version")
        ]),
    );
    // Another index of the same domain holds nothing for this release.
    let who = g.app.verifier.identify(&g.token(&a, a.member)).unwrap();
    let limit = Duration::from_secs(60);
    let scope = g
        .app
        .verifier
        .scope(&g.app.db, &who, a.domain_id, limit)
        .await
        .unwrap();
    let other = IndexRef {
        collection: g.collection.clone(),
        index_id: "another-index".to_owned(),
    };
    let search = g.app.vectors.scoped(&scope, &other, TODAY).unwrap();
    assert!(
        search
            .dense(vector(QUESTION), 50, 64)
            .await
            .unwrap()
            .is_empty()
    );
    // No group, no search.
    g.sql(format!(
        "DELETE FROM group_members WHERE user_id = '{}'",
        a.member
    ))
    .await;
    assert!(found(&g, &a, a.member, TODAY).await.is_none());
}

#[tokio::test(flavor = "multi_thread", worker_threads = 2)]
async fn keyword_scores_do_not_move_when_another_tenant_adds_documents() {
    let g = Gateway::start().await;
    let docs = [
        doc("Leave", LEAVE),
        doc("Travel", "Book rail travel a week ahead."),
    ];
    let a = g.organisation(&docs).await;
    let mut b = g.organisation(&docs).await;
    let before = found(&g, &a, a.member, TODAY).await.unwrap();
    assert!(
        before.iter().any(|f| f.1 > 0),
        "keyword search found something to score"
    );
    for _ in 0..30 {
        let noise = doc("Noise", "parental leave weeks parental leave staff");
        world::add_document(&g.services(), &mut b, &noise).await;
    }
    assert_eq!(found(&g, &a, a.member, TODAY).await.unwrap(), before);
}

#[tokio::test(flavor = "multi_thread", worker_threads = 2)]
async fn one_tenants_answer_and_record_hold_nothing_of_another_stubbed() {
    let g = Gateway::start().await;
    let a = g.organisation(&[doc("Leave", LEAVE)]).await;
    let secret = doc("Secret", "Parental leave bonus code is ORCHID for staff.");
    let b = g.organisation(&[doc("Leave", LEAVE), secret]).await;
    let reply = g.ask(&a, a.member, QUESTION).await;
    assert_eq!(reply.outcome(), "answered");
    let trace = g.trace(reply.trace_id()).await;
    for theirs in &b.docs {
        assert!(passage(&trace, &theirs.chunk_id).is_none());
        assert!(!reply.body.contains(&theirs.document_id.to_string()));
    }
    assert!(!reply.body.contains("ORCHID"));
    let prompts = serde_json::to_string(&g.stub.prompts.lock().unwrap().clone()).unwrap();
    assert!(!prompts.contains("ORCHID"));
    // Counts cover this tenant alone.
    assert_eq!(stage(&trace, "dense")["out_count"], 1);
    assert_eq!(stage(&trace, "keyword")["out_count"], 1);
    assert_eq!(trace["passages"].as_array().unwrap().len(), 1);
}

#[tokio::test(flavor = "multi_thread", worker_threads = 2)]
async fn another_tenants_objects_look_exactly_like_missing_ones_stubbed() {
    let g = Gateway::start().await;
    let a = g.organisation(&[doc("Leave", LEAVE)]).await;
    let b = g.organisation(&[doc("Leave", LEAVE)]).await;
    let theirs = g.ask(&b, b.member, QUESTION).await;
    let their_session = theirs.one("accepted")["session_id"].clone();
    let other = world::manifest(1, 900, 4, "answer");
    let their_release = world::add_release(&g.services(), &b, 2, &other).await;
    let token = g.token(&a, a.admin);
    let body = |name: &str, value: Value| {
        let mut body = json!({ "domain_id": a.domain_id, "question": QUESTION });
        body[name] = value;
        body
    };
    let pairs = [
        (
            body("domain_id", json!(b.domain_id)),
            body("domain_id", json!(Uuid::now_v7())),
        ),
        (
            body("session_id", their_session),
            body("session_id", json!(Uuid::now_v7())),
        ),
        (
            body("release_id", json!(their_release)),
            body("release_id", json!("0".repeat(64))),
        ),
    ];
    for (real, missing) in pairs {
        let real = g.post(&token, &real).await;
        let missing = g.post(&token, &missing).await;
        assert_eq!((real.status, &real.body), (missing.status, &missing.body));
        assert_eq!(real.status, 404);
    }
}

#[tokio::test(flavor = "multi_thread", worker_threads = 2)]
async fn only_a_current_ed25519_token_for_this_service_is_accepted_stubbed() {
    let g = Gateway::start().await;
    let a = g.organisation(&[doc("Leave", LEAVE)]).await;
    let b = g.organisation(&[doc("Leave", LEAVE)]).await;
    let body = json!({ "domain_id": a.domain_id, "question": QUESTION });
    let good = claims(a.org_id, a.member);
    assert_eq!(g.post(&g.signer.sign(&good), &body).await.status, 200);

    let now = jsonwebtoken::get_current_timestamp();
    let with = |name: &str, value: Value| {
        let mut c = good.clone();
        c[name] = value;
        g.signer.sign(&c)
    };
    let mut expired = good.clone();
    expired["iat"] = (now - 700).into();
    expired["exp"] = (now - 100).into();
    let shared_secret = jsonwebtoken::encode(
        &jsonwebtoken::Header::default(),
        &good,
        &jsonwebtoken::EncodingKey::from_secret(&g.signer.public).unwrap(),
    )
    .unwrap();
    let bad = [
        ("forged", Signer::new().sign(&good)),
        ("expired", g.signer.sign(&expired)),
        ("audience", with("aud", "platform".into())),
        ("issuer", with("iss", "someone".into())),
        ("too long lived", with("exp", (now + 7_200).into())),
        ("from the future", with("iat", (now + 600).into())),
        ("extra claim", with("role", "org_admin".into())),
        ("symmetric", shared_secret),
        (
            "another organisation",
            g.signer.sign(&claims(b.org_id, a.member)),
        ),
        (
            "unknown user",
            g.signer.sign(&claims(a.org_id, Uuid::now_v7())),
        ),
        ("rubbish", "a.b.c".to_owned()),
    ];
    let mut bodies = Vec::new();
    for (why, token) in bad {
        let reply = g.post(&token, &body).await;
        assert_eq!(reply.status, 401, "{why}: {}", reply.body);
        bodies.push(reply.body);
    }
    bodies.dedup();
    assert_eq!(bodies.len(), 1, "every refusal reads the same");
    // Deactivation applies to the next request, with the same token.
    g.sql(format!(
        "UPDATE users SET active = false WHERE user_id = '{}'",
        a.member
    ))
    .await;
    assert_eq!(g.post(&g.signer.sign(&good), &body).await.status, 401);
}

#[tokio::test(flavor = "multi_thread", worker_threads = 2)]
async fn signing_out_ends_access_at_once_stubbed() {
    let g = Gateway::start().await;
    let a = g.organisation(&[doc("Leave", LEAVE)]).await;
    let body = json!({ "domain_id": a.domain_id, "question": QUESTION });
    let with_sid = |sid: Uuid| {
        let mut c = claims(a.org_id, a.member);
        c["sid"] = sid.to_string().into();
        g.signer.sign(&c)
    };
    let token = g.token(&a, a.member);
    assert_eq!(g.post(&token, &body).await.status, 200);
    // Another person's sign-in, one that never was, and the family rather than the session.
    for sid in [a.admin, Uuid::now_v7(), world::family(a.member)] {
        assert_eq!(g.post(&with_sid(sid), &body).await.status, 401);
    }
    let mut no_org = claims(a.org_id, a.member);
    no_org.as_object_mut().unwrap().remove("org");
    assert_eq!(g.post(&g.signer.sign(&no_org), &body).await.status, 401);
    g.sql(format!(
        "DELETE FROM auth_sessions WHERE user_id = '{}'",
        a.member
    ))
    .await;
    assert_eq!(g.post(&token, &body).await.status, 401);
}

#[tokio::test(flavor = "multi_thread", worker_threads = 2)]
async fn a_group_removed_between_questions_applies_to_the_next_one_stubbed() {
    let g = Gateway::start().await;
    let a = g.organisation(&[doc("Leave", LEAVE)]).await;
    let token = g.token(&a, a.member);
    let body = json!({ "domain_id": a.domain_id, "question": QUESTION });
    let first = g.post(&token, &body).await;
    assert_eq!(first.outcome(), "answered");
    g.sql(format!(
        "DELETE FROM group_members WHERE user_id = '{}'",
        a.member
    ))
    .await;
    let mut body = body;
    body["session_id"] = first.one("accepted")["session_id"].clone();
    let again = g.post(&token, &body).await;
    assert_eq!(again.outcome(), "refused");
    assert!(
        again.one("sources")["passages"]
            .as_array()
            .unwrap()
            .is_empty()
    );
    let trace = g.trace(again.trace_id()).await;
    assert!(trace["passages"].as_array().unwrap().is_empty());
    assert_eq!(trace["access"]["groups"], json!([]));
    assert_eq!(stage(&trace, "dense")["skip_reason"], "no_groups");
    assert!(why(&trace, "refused_nothing_found").is_some());
    assert_eq!(
        g.stub.searches.load(Ordering::SeqCst),
        1,
        "no group, so nothing was searched"
    );
}

#[tokio::test(flavor = "multi_thread", worker_threads = 2)]
async fn row_security_blocks_what_the_vector_filter_lets_through_stubbed() {
    let g = Gateway::start().await;
    let managers = Doc {
        groups: vec![1],
        ..doc(
            "Managers",
            "Managers get 30 weeks of parental leave, code ORCHID.",
        )
    };
    let a = g
        .organisation(&[doc("Leave", LEAVE), managers.clone()])
        .await;
    // An index that has drifted: the point claims all staff may read it.
    let hidden = a.chunk("Managers").to_owned();
    let document = a.document("Managers");
    world::index_point(
        &g.services(),
        &a,
        document,
        &hidden,
        &[a.groups[0]],
        &managers,
    )
    .await;
    let reply = g.ask(&a, a.member, QUESTION).await;
    assert_eq!(reply.outcome(), "answered");
    assert!(!reply.body.contains("ORCHID"));
    let trace = g.trace(reply.trace_id()).await;
    let blocked = passage(&trace, &hidden).unwrap();
    assert_eq!(blocked["fate"], "access_blocked");
    for unsaid in ["text_ref", "document_id", "version"] {
        assert_eq!(blocked[unsaid], "", "{unsaid}");
    }
    assert!(!trace.to_string().contains(&document.to_string()));
    // An operator can still find it from the alert.
    let logs = String::from_utf8(LOGS.lock().unwrap().clone()).unwrap();
    let alert = |l: &str| l.contains("row security refused") && l.contains(&hidden);
    assert!(logs.lines().any(alert));
    assert_eq!(
        why(&trace, "hidden_by_access").unwrap()["values"]["count"],
        1
    );
    assert_eq!(g.app.access_blocked.load(Ordering::SeqCst), 1);
}

#[tokio::test(flavor = "multi_thread", worker_threads = 2)]
async fn logs_carry_the_trace_id_and_no_question_or_document_text_stubbed() {
    let g = Gateway::start().await;
    let text = "The vermilionwalrus allowance is 18 weeks.";
    let a = g.organisation(&[doc("Vermilion handbook", text)]).await;
    let question = "What is the quartzxylophone vermilionwalrus allowance?";
    let reply = g.ask(&a, a.member, question).await;
    assert_eq!(reply.outcome(), "answered");
    g.trace(reply.trace_id()).await;
    let logs = String::from_utf8(LOGS.lock().unwrap().clone()).unwrap();
    assert!(logs.contains(reply.trace_id()));
    for secret in ["quartzxylophone", "vermilionwalrus", "Vermilion handbook"] {
        assert!(!logs.contains(secret), "{secret} reached the logs");
    }
}

#[tokio::test(flavor = "multi_thread", worker_threads = 2)]
async fn a_trace_that_cannot_be_written_is_counted_and_shown_by_readiness_stubbed() {
    let g = Gateway::start().await;
    let a = g.organisation(&[doc("Leave", LEAVE)]).await;
    let ready = || async {
        let r = g
            .http
            .get(format!("{}/readyz", g.url))
            .send()
            .await
            .unwrap();
        (r.status().as_u16(), r.json::<Value>().await.unwrap())
    };
    assert_eq!(ready().await.0, 200);
    g.sql("REVOKE INSERT ON traces FROM pelorant_app".to_owned())
        .await;
    let reply = g.ask(&a, a.member, QUESTION).await;
    assert_eq!(
        reply.outcome(),
        "answered",
        "the answer does not wait for its record"
    );
    g.settled().await;
    let (status, body) = ready().await;
    assert_eq!((status, body["traces"]["failed"].as_u64()), (503, Some(1)));
    let logs = String::from_utf8(LOGS.lock().unwrap().clone()).unwrap();
    let said = |l: &str| l.contains("could not be written") && l.contains(reply.trace_id());
    assert!(logs.lines().any(said));
}

#[tokio::test(flavor = "multi_thread", worker_threads = 2)]
async fn nobody_continues_another_persons_session_stubbed() {
    let g = Gateway::start().await;
    let a = g.organisation(&[doc("Leave", LEAVE)]).await;
    let first = g.ask(&a, a.member, QUESTION).await;
    let theirs = first.one("accepted")["session_id"].clone();
    let body = |session: &Value| json!({ "domain_id": a.domain_id, "question": QUESTION, "session_id": session });
    // An admin reads every session under row security, so only the query's own user condition
    // stops them continuing one.
    let admin = g.token(&a, a.admin);
    let real = g.post(&admin, &body(&theirs)).await;
    let missing = g.post(&admin, &body(&json!(Uuid::now_v7()))).await;
    assert_eq!((real.status, &real.body), (missing.status, &missing.body));
    assert_eq!(real.status, 404);
    // Its owner still can.
    let own = g.post(&g.token(&a, a.member), &body(&theirs)).await;
    assert_eq!(own.one("accepted")["session_id"], theirs);
}

#[tokio::test(flavor = "multi_thread", worker_threads = 2)]
async fn no_pooled_connection_keeps_a_callers_tenant_or_user_stubbed() {
    // One connection, so the one checked is certainly one the request used.
    let g = Gateway::with(Options {
        database_connections: 1,
        ..Options::default()
    })
    .await;
    let a = g.organisation(&[doc("Leave", LEAVE)]).await;
    let reply = g.ask(&a, a.member, QUESTION).await;
    assert_eq!(reply.outcome(), "answered");
    g.trace(reply.trace_id()).await;
    g.settled().await;
    let left = g.app.db.leftover_scope().await.unwrap();
    assert!(!left.is_empty(), "there is a connection to look at");
    for settings in left {
        assert_eq!(settings, (String::new(), String::new()));
    }
}
