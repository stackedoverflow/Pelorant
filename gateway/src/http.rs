//! `POST /v1/ask` and the health endpoints (`contracts/query-events.md`).

use std::convert::Infallible;
use std::sync::Arc;
use std::sync::atomic::Ordering;

use axum::body::Bytes;
use axum::extract::{DefaultBodyLimit, State};
use axum::http::{HeaderMap, StatusCode, header};
use axum::response::sse::{Event, Sse};
use axum::response::{IntoResponse, Response};
use axum::routing::{get, post};
use axum::{Json, Router};
use serde::Deserialize;
use serde_json::{Value, json};
use time::format_description::well_known::Rfc3339;
use time::macros::{date, format_description};
use time::{Date, OffsetDateTime};
use tokio::sync::mpsc;
use tokio::time::Instant;
use uuid::Uuid;

use crate::app::App;
use crate::auth::{AuthError, Identity, VerifiedScope};
use crate::canonical::{self, sha256_hex};
use crate::pipeline::{self, Cacheable, End, Manifest, Plan, Run, message};
use crate::retrieval::{self, CacheInput, Weights};
use crate::store::db::{ResolveError, Resolved};
use crate::trace::{Access, StageName, Trace, Used};
use crate::writer::Blob;

const QUESTION_LIMIT: usize = 4_000;
const QUESTION_ID_LIMIT: usize = 200;

pub fn router(app: Arc<App>) -> Router {
    Router::new()
        .route("/v1/ask", post(ask))
        .layer(DefaultBodyLimit::max(64 * 1024))
        .route(
            "/healthz",
            get(|| async { Json(json!({ "status": "ok" })) }),
        )
        .route("/readyz", get(ready))
        .with_state(app)
}

async fn ready(State(app): State<Arc<App>>) -> Response {
    let limit = std::time::Duration::from_secs(2);
    let check = |ok: Result<bool, tokio::time::error::Elapsed>| ok.unwrap_or(false);
    let (database, vectors, models) = tokio::join!(
        tokio::time::timeout(limit, app.db.healthy()),
        tokio::time::timeout(limit, app.vectors.healthy()),
        app.models.healthy(),
    );
    let (database, vectors) = (check(database), check(vectors));
    let c = &app.writer.counters;
    let ok = database && vectors && models && c.healthy();
    let body = json!({
        "status": if ok { "ready" } else { "not_ready" },
        "database": database, "vectors": vectors, "models": models,
        "traces": {
            "writing": c.healthy(),
            "written": c.written.load(Ordering::SeqCst),
            "pending": c.pending.load(Ordering::SeqCst),
            "failed": c.failed.load(Ordering::SeqCst),
            "failed_files": c.failed_files.load(Ordering::SeqCst),
        },
        "access_blocked": app.access_blocked.load(Ordering::SeqCst),
    });
    let status = if ok {
        StatusCode::OK
    } else {
        StatusCode::SERVICE_UNAVAILABLE
    };
    (status, Json(body)).into_response()
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Body {
    domain_id: String,
    question: String,
    session_id: Option<String>,
    as_of: Option<String>,
    release_id: Option<String>,
    eval: Option<Eval>,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Eval {
    run_id: Uuid,
    question_id: String,
    role: EvalRole,
    as_groups: Option<Vec<Uuid>>,
}

#[derive(Deserialize, Clone, Copy)]
#[serde(rename_all = "lowercase")]
enum EvalRole {
    Live,
    Candidate,
}

impl EvalRole {
    fn as_str(self) -> &'static str {
        match self {
            Self::Live => "live",
            Self::Candidate => "candidate",
        }
    }
}

/// An error before `accepted`: an HTTP status and nothing that depends on who owns what.
struct Refused(&'static str);

impl IntoResponse for Refused {
    fn into_response(self) -> Response {
        let status = match self.0 {
            "bad_request" => StatusCode::BAD_REQUEST,
            "unauthorised" => StatusCode::UNAUTHORIZED,
            "not_found" => StatusCode::NOT_FOUND,
            "no_release" => StatusCode::CONFLICT,
            "rate_limited" => StatusCode::TOO_MANY_REQUESTS,
            "deadline" => StatusCode::GATEWAY_TIMEOUT,
            _ => StatusCode::INTERNAL_SERVER_ERROR,
        };
        tracing::info!(code = self.0, "refused a request");
        let body = json!({ "error": { "code": self.0, "message": message(self.0) } });
        (status, Json(body)).into_response()
    }
}

impl From<AuthError> for Refused {
    fn from(e: AuthError) -> Self {
        Self(match e {
            AuthError::Unauthorised => "unauthorised",
            AuthError::NotFound => "not_found",
            AuthError::Unavailable => "internal",
        })
    }
}

fn days_since_1970(day: Date) -> i64 {
    i64::from(day.to_julian_day() - date!(1970 - 01 - 01).to_julian_day())
}

async fn ask(
    State(app): State<Arc<App>>,
    headers: HeaderMap,
    body: Bytes,
) -> Result<Response, Response> {
    let t0 = Instant::now();
    let started_at = OffsetDateTime::now_utc();
    let deadline = t0 + app.settings.deadline;

    let token = headers
        .get(header::AUTHORIZATION)
        .and_then(|v| v.to_str().ok())
        .and_then(|v| v.strip_prefix("Bearer "))
        .ok_or_else(|| Refused("unauthorised").into_response())?;
    let who = app
        .verifier
        .identify(token)
        .map_err(|e| Refused::from(e).into_response())?;
    let authed = Instant::now();
    // Counted before anything is read, so a flood costs one signature check each.
    if let Err(wait) = app.limits.take(who.org_id(), who.user_id()) {
        let seconds = wait.as_millis().div_ceil(1000).to_string();
        let mut response = Refused("rate_limited").into_response();
        if let Ok(value) = seconds.parse() {
            response.headers_mut().insert(header::RETRY_AFTER, value);
        }
        return Err(response);
    }
    answer(app, who, body, t0, authed, started_at, deadline)
        .await
        .map_err(IntoResponse::into_response)
}

async fn answer(
    app: Arc<App>,
    who: Identity,
    body: Bytes,
    t0: Instant,
    authed: Instant,
    started_at: OffsetDateTime,
    deadline: Instant,
) -> Result<Response, Refused> {
    // Parsed by hand so no error can echo the question back.
    let body: Body = serde_json::from_slice(&body).map_err(|_| Refused("bad_request"))?;
    let question = body.question;
    if question.trim().is_empty() || question.chars().count() > QUESTION_LIMIT {
        return Err(Refused("bad_request"));
    }
    let id = |s: &str| s.parse::<Uuid>().map_err(|_| Refused("bad_request"));
    let domain_id = id(&body.domain_id)?;
    let session_id = body.session_id.as_deref().map(id).transpose()?;
    if let Some(e) = &body.eval
        && (body.release_id.is_none()
            || e.question_id.is_empty()
            || e.question_id.chars().count() > QUESTION_ID_LIMIT)
    {
        return Err(Refused("bad_request"));
    }
    let day_format = format_description!("[year]-[month]-[day]");
    let as_of = match &body.as_of {
        Some(text) => Date::parse(text, day_format).map_err(|_| Refused("bad_request"))?,
        None => started_at.date(),
    };

    let budgets = &app.settings.budgets;
    let scope = app
        .verifier
        .scope(
            &app.db,
            &who,
            domain_id,
            budgets.scope.min(app.settings.deadline),
        )
        .await?;
    // Follow-ups, named releases and eval runs are always answered afresh.
    let fresh = session_id.is_some() || body.release_id.is_some();
    // Part of the scope stage: it is a second reading of what the caller may see.
    let mark = if fresh || !app.answers.enabled() {
        None
    } else {
        let listed = app.db.readable_mark(&scope);
        let until = deadline.min(Instant::now() + budgets.scope);
        Some(
            tokio::time::timeout_at(until, listed)
                .await
                .ok()
                .and_then(Result::ok),
        )
    };
    let scoped = Instant::now();
    if body.release_id.is_some() && !scope.may_name_release() {
        return Err(Refused("not_found"));
    }
    // An eval run may ask as fewer groups than the caller has, never more.
    let scope = match body.eval.as_ref().and_then(|e| e.as_groups.as_deref()) {
        Some(groups) => scope.narrowed_to(groups),
        None => scope,
    };

    let resolve = async {
        match (&body.eval, body.release_id.as_deref()) {
            (Some(e), Some(release)) => {
                app.db
                    .resolve_eval(&scope, e.run_id, e.role.as_str(), release)
                    .await
            }
            (_, named) => app.db.resolve(&scope, session_id, named).await,
        }
    };
    let resolved = tokio::time::timeout_at(deadline.min(scoped + budgets.release), resolve)
        .await
        .map_err(|_| Refused("deadline"))?
        .map_err(|e| {
            Refused(match e {
                ResolveError::NotFound => "not_found",
                ResolveError::NoRelease => "no_release",
                ResolveError::Db => "internal",
            })
        })?;
    let resolved_at = Instant::now();

    let manifest = read_manifest(&resolved)?;
    let mut trace = new_trace(
        &app,
        &scope,
        &resolved,
        &manifest,
        &body.release_id,
        started_at,
    )?;
    if let Some(e) = &body.eval {
        trace.kind = "eval";
        trace.traffic = "simulated";
        trace.run_id = Some(e.run_id.to_string());
        trace.question_id = Some(e.question_id.clone());
    }
    let (events, receiver) = mpsc::channel(256);
    let mut run = Run::new(t0, deadline, trace, events.clone());
    run.waited(authed, scoped);
    run.waited(scoped, resolved_at);
    run.trace.as_of = as_of.format(day_format).map_err(|_| Refused("internal"))?;
    run.trace.question_ref = sha256_hex(question.as_bytes());
    run.blobs.push(Blob {
        kind: "question",
        document: None,
        text: question.clone(),
    });
    decisions(&mut run, &resolved);

    run.send(
        "accepted",
        json!({
            "trace_id": run.trace.trace_id,
            "session_id": run.trace.session_id,
            "release": { "id": run.trace.used.release_id, "display": run.trace.used.release_display },
            "role": if resolved.role == "live" { "live" } else { "candidate" },
        }),
    )
    .await;
    run.close_at(StageName::Auth, t0, authed, End::ok(1, 1))
        .await;
    let mut end = End::ok(1, 1).with(json!({
        "groups": scope.groups().len(), "tombstones": scope.tombstones().len(),
    }));
    end.in_count = Some(1);
    run.close_at(StageName::Scope, authed, scoped, end).await;
    run.close_at(StageName::Release, scoped, resolved_at, End::ok(1, 1))
        .await;

    let cache = mark
        .map(|mark| {
            let key = retrieval::cache_key(&CacheInput {
                org_id: &run.trace.org_id,
                domain_id: &run.trace.domain_id,
                release_id: &run.trace.used.release_id,
                groups: &run.trace.access.groups,
                tombstone_version: run.trace.access.tombstone_version,
                as_of: &run.trace.as_of,
                question: &question,
            })?;
            Ok::<_, serde_json::Error>(Cacheable { key, mark })
        })
        .transpose()
        .map_err(|_| Refused("internal"))?;
    let plan = Plan {
        cache,
        scope,
        manifest,
        collection: resolved.release.collection,
        prompt_body: resolved.release.prompt_body,
        question,
        as_of_day: days_since_1970(as_of),
    };
    // Spawned, so the record is finished even when the client goes away.
    tokio::spawn(pipeline::execute(app.clone(), run, plan, events));

    let stream = futures_util::stream::unfold(receiver, |mut r| async move {
        let event = r.recv().await?;
        let data: Value = event.data;
        let sse = Event::default().event(event.name).data(data.to_string());
        Some((Ok::<_, Infallible>(sse), r))
    });
    Ok(Sse::new(stream).into_response())
}

/// A release is only used if it is the one its ID names.
fn read_manifest(resolved: &Resolved) -> Result<Manifest, Refused> {
    let broken = |what: &str| {
        tracing::error!(
            release_id = resolved.release.release_id,
            what,
            "release is not usable"
        );
        Refused("internal")
    };
    let canonical = canonical::to_canonical(&resolved.release.manifest)
        .map_err(|_| broken("the manifest has no canonical form"))?;
    if sha256_hex(canonical.as_bytes()) != resolved.release.release_id {
        return Err(broken("the manifest does not match its ID"));
    }
    let manifest: Manifest = serde_json::from_value(resolved.release.manifest.clone())
        .map_err(|_| broken("the manifest is missing a setting"))?;
    if sha256_hex(resolved.release.prompt_body.as_bytes()) != manifest.prompt.sha256 {
        return Err(broken("the prompt does not match its hash"));
    }
    let f = &manifest.fusion;
    let weights = Weights {
        dense_bp: f.dense_weight_bp,
        keyword_bp: f.keyword_weight_bp,
        k: f.k,
    };
    if !weights.valid() {
        return Err(broken("the fusion settings are out of range"));
    }
    Ok(manifest)
}

fn new_trace(
    app: &App,
    scope: &VerifiedScope,
    resolved: &Resolved,
    manifest: &Manifest,
    named: &Option<String>,
    started_at: OffsetDateTime,
) -> Result<Trace, Refused> {
    let groups: Vec<String> = scope.groups().iter().map(ToString::to_string).collect();
    let access_hash = retrieval::access_hash(&groups).map_err(|_| Refused("internal"))?;
    let release = &resolved.release;
    let g = &manifest.generation;
    Ok(Trace {
        schema_version: 1,
        trace_id: Uuid::now_v7().to_string(),
        org_id: scope.org_id().to_string(),
        domain_id: scope.domain_id().to_string(),
        session_id: resolved.session.session_id.to_string(),
        user_id: Some(scope.user_id().to_string()),
        kind: if named.is_some() {
            "experiment"
        } else {
            "live"
        },
        traffic: "real",
        role: resolved.role,
        started_at: started_at
            .format(&Rfc3339)
            .map_err(|_| Refused("internal"))?,
        used: Used {
            release_id: release.release_id.clone(),
            config_id: release.config_id.clone(),
            index_id: release.index_id.clone(),
            release_display: format!("Release {}", release.number),
            provider: g.provider.clone(),
            model: g.model.clone(),
            model_reported: None,
            pinned: g.revision != "unpinned",
            prompt_id: manifest.prompt.prompt_id.clone(),
            reasoning: g.reasoning.clone(),
            threshold: manifest.refusal_threshold,
            token_budget: manifest.token_budget,
            code_version: env!("CARGO_PKG_VERSION").to_owned(),
        },
        access: Access {
            groups,
            access_hash,
            tombstone_version: scope.tombstone_version(),
            grant_id: None,
        },
        deadline_ms: u64::try_from(app.settings.deadline.as_millis()).unwrap_or(u64::MAX),
        ..Trace::default()
    })
}

fn decisions(run: &mut Run, resolved: &Resolved) {
    run.decide(
        "release_chosen",
        resolved.release.release_id.clone(),
        resolved.reason,
        Some(StageName::Release),
    );
    if let (true, Some(bucket)) = (resolved.new_session, resolved.session.bucket) {
        let experiment = resolved.session.experiment_id.map(|e| e.to_string());
        run.decide(
            "canary_bucket",
            resolved.role,
            format!("experiment {}", experiment.unwrap_or_default()),
            Some(StageName::Release),
        );
        if let Some(d) = run.trace.decisions.last_mut() {
            d.value = Some(i64::from(bucket));
        }
    }
    if resolved.rolled_back {
        run.decide(
            "fallback_used",
            "live",
            "the session left an experiment that ended",
            Some(StageName::Release),
        );
    }
}
