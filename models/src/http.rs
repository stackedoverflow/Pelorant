//! The HTTP surface. Bodies are parsed by hand so no error can echo request text.

use std::convert::Infallible;
use std::sync::Arc;

use axum::Router;
use axum::body::Bytes;
use axum::extract::rejection::BytesRejection;
use axum::extract::{DefaultBodyLimit, Path, Request, State};
use axum::middleware::Next;
use axum::response::sse::{Event, Sse};
use axum::response::{IntoResponse, Response};
use axum::routing::{get, post};
use axum::{Json, middleware};
use serde_json::json;
use sha2::{Digest, Sha256};
use subtle::ConstantTimeEq;
use tokio::time::Instant;
use uuid::Uuid;

use crate::api::{ApiError, Code, Embed, Generate, Rerank, parse_request};
use crate::service::{App, StreamEvent, ledger_error};

type Body = Result<Bytes, BytesRejection>;
type Shared = State<Arc<App>>;

pub fn router(app: Arc<App>) -> Router {
    Router::new()
        .route("/v1/generate", post(generate))
        .route("/v1/embed", post(embed))
        .route("/v1/rerank", post(rerank))
        .route(
            "/v1/batches",
            post(submit).layer(DefaultBodyLimit::max(64 << 20)),
        )
        .route("/v1/batches/{id}", get(batch))
        .route("/v1/batches/{id}/results", get(results))
        .route("/v1/connections", get(connections))
        .route("/v1/spend", get(spend))
        .route_layer(middleware::from_fn_with_state(app.clone(), authorise))
        .layer(DefaultBodyLimit::max(8 << 20))
        .route(
            "/healthz",
            get(|| async { Json(json!({ "status": "ok" })) }),
        )
        .with_state(app)
}

async fn authorise(State(app): Shared, request: Request, next: Next) -> Response {
    let given = request
        .headers()
        .get("authorization")
        .and_then(|v| v.as_bytes().strip_prefix(b"Bearer "))
        .unwrap_or_default();
    // Hashing first gives equal lengths, so the comparison takes the same time for any guess.
    let same = Sha256::digest(given).ct_eq(&Sha256::digest(app.token.expose()));
    if bool::from(same) {
        next.run(request).await
    } else {
        ApiError::new(Code::Unauthorised, "a valid bearer token is required").into_response()
    }
}

fn bytes(body: Body) -> Result<Bytes, ApiError> {
    body.map_err(|_| ApiError::bad("the body is too large or could not be read"))
}

async fn generate(State(app): Shared, body: Body) -> Result<Response, ApiError> {
    let received = Instant::now();
    let (shared, request) = parse_request::<Generate>(&bytes(body)?)?;
    if !request.stream {
        let done = app.generate(shared, request, received).await?;
        return Ok(Json(done).into_response());
    }
    let open = app.open_stream(shared, request, received).await?;
    let (sender, receiver) = tokio::sync::mpsc::channel(32);
    tokio::spawn(open.forward(sender));
    let events = futures_util::stream::unfold(receiver, |mut r| async move {
        let event = r.recv().await?;
        Some((Ok::<_, Infallible>(sse(event)), r))
    });
    Ok(Sse::new(events).into_response())
}

fn sse(event: StreamEvent) -> Event {
    let (name, data) = match event {
        StreamEvent::Start(call_id) => ("start", json!({ "call_id": call_id })),
        StreamEvent::Delta(text) => ("delta", json!({ "text": text })),
        StreamEvent::Done(done) => ("done", json!(done)),
        StreamEvent::Error(error) => ("error", error.body()),
    };
    Event::default().event(name).data(data.to_string())
}

async fn embed(State(app): Shared, body: Body) -> Result<Response, ApiError> {
    let received = Instant::now();
    let (shared, request) = parse_request::<Embed>(&bytes(body)?)?;
    Ok(Json(app.embed(shared, request, received).await?).into_response())
}

async fn rerank(State(app): Shared, body: Body) -> Result<Response, ApiError> {
    let received = Instant::now();
    let (shared, request) = parse_request::<Rerank>(&bytes(body)?)?;
    Ok(Json(app.rerank(shared, request, received).await?).into_response())
}

async fn submit(State(app): Shared, body: Body) -> Result<Response, ApiError> {
    let id = app.batches.submit(&app, &bytes(body)?).await?;
    Ok(Json(json!({ "batch_id": id })).into_response())
}

async fn batch(State(app): Shared, Path(id): Path<String>) -> Result<Response, ApiError> {
    Ok(Json(app.batches.status(parse_id(&id)?).await?).into_response())
}

async fn results(State(app): Shared, Path(id): Path<String>) -> Result<Response, ApiError> {
    Ok(Json(app.batches.results(parse_id(&id)?).await?).into_response())
}

fn parse_id(id: &str) -> Result<Uuid, ApiError> {
    Uuid::parse_str(id).map_err(|_| ApiError::bad("there is no such batch"))
}

async fn connections(State(app): Shared) -> Response {
    Json(app.connections()).into_response()
}

async fn spend(State(app): Shared) -> Result<Response, ApiError> {
    Ok(Json(app.ledger.summary().map_err(ledger_error)?).into_response())
}
