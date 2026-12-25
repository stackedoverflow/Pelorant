//! Wire types of `contracts/model-layer.md`.
//! Types that hold request text deliberately do not implement `Debug`.

use axum::http::StatusCode;
use axum::response::{IntoResponse, Response};
use serde::de::DeserializeOwned;
use serde::{Deserialize, Serialize};
use serde_json::{Map, Value, json};

use crate::config::Job;

#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum Code {
    BadRequest,
    UnsupportedOption,
    TooLong,
    LocalOnlyViolation,
    Unauthorised,
    OverBudget,
    PaidCallsOff,
    LedgerUnavailable,
    NotConfigured,
    RateLimited,
    ProviderError,
    ProviderAuth,
    Deadline,
}

impl Code {
    pub fn status(self) -> StatusCode {
        match self {
            Self::BadRequest
            | Self::UnsupportedOption
            | Self::TooLong
            | Self::LocalOnlyViolation => StatusCode::BAD_REQUEST,
            Self::Unauthorised => StatusCode::UNAUTHORIZED,
            Self::OverBudget | Self::PaidCallsOff | Self::LedgerUnavailable => {
                StatusCode::PAYMENT_REQUIRED
            }
            Self::NotConfigured => StatusCode::CONFLICT,
            Self::RateLimited => StatusCode::TOO_MANY_REQUESTS,
            Self::ProviderError | Self::ProviderAuth => StatusCode::BAD_GATEWAY,
            Self::Deadline => StatusCode::GATEWAY_TIMEOUT,
        }
    }

    pub fn as_str(self) -> &'static str {
        match self {
            Self::BadRequest => "bad_request",
            Self::UnsupportedOption => "unsupported_option",
            Self::TooLong => "too_long",
            Self::LocalOnlyViolation => "local_only_violation",
            Self::Unauthorised => "unauthorised",
            Self::OverBudget => "over_budget",
            Self::PaidCallsOff => "paid_calls_off",
            Self::LedgerUnavailable => "ledger_unavailable",
            Self::NotConfigured => "not_configured",
            Self::RateLimited => "rate_limited",
            Self::ProviderError => "provider_error",
            Self::ProviderAuth => "provider_auth",
            Self::Deadline => "deadline",
        }
    }
}

/// Messages are fixed text written here, so they cannot carry keys, request text or provider bodies.
#[derive(Debug, Serialize)]
pub struct ApiError {
    pub code: Code,
    pub message: &'static str,
    pub retryable: bool,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub position: Option<usize>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub call: Option<Box<Call>>,
}

impl ApiError {
    pub fn new(code: Code, message: &'static str) -> Self {
        Self {
            code,
            message,
            retryable: matches!(code, Code::RateLimited),
            position: None,
            call: None,
        }
    }
    pub fn bad(message: &'static str) -> Self {
        Self::new(Code::BadRequest, message)
    }
    pub fn at(mut self, position: usize) -> Self {
        self.position = Some(position);
        self
    }
    pub fn body(&self) -> Value {
        json!({ "error": self })
    }
}

impl IntoResponse for ApiError {
    fn into_response(self) -> Response {
        (self.code.status(), axum::Json(self.body())).into_response()
    }
}

#[derive(Clone, Copy, Debug, Serialize, Deserialize, PartialEq, Eq)]
#[serde(rename_all = "snake_case")]
pub enum Purpose {
    Live,
    Shadow,
    Eval,
    Replay,
    Trial,
    Draft,
}

#[derive(Clone, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Shared {
    pub request_id: String,
    pub purpose: Purpose,
    pub budget: Option<String>,
    pub org_id: Option<String>,
    pub release_id: Option<String>,
    #[serde(default)]
    pub local_only: bool,
    pub deadline_ms: Option<u64>,
    pub connection: Option<String>,
}

const SHARED_FIELDS: [&str; 8] = [
    "request_id",
    "purpose",
    "budget",
    "org_id",
    "release_id",
    "local_only",
    "deadline_ms",
    "connection",
];

/// Splits the shared fields from the rest so both halves can reject unknown fields.
pub fn parse_request<T: DeserializeOwned>(body: &[u8]) -> Result<(Shared, T), ApiError> {
    let invalid = || ApiError::bad("the body does not match the contract for this endpoint");
    let mut rest: Map<String, Value> =
        serde_json::from_slice(body).map_err(|_| ApiError::bad("the body is not a JSON object"))?;
    let shared: Map<String, Value> = SHARED_FIELDS
        .iter()
        .filter_map(|k| rest.remove(*k).map(|v| ((*k).to_owned(), v)))
        .collect();
    let shared: Shared = serde_json::from_value(Value::Object(shared)).map_err(|_| invalid())?;
    let rest = serde_json::from_value(Value::Object(rest)).map_err(|_| invalid())?;
    if shared.request_id.is_empty() || shared.request_id.len() > 256 {
        return Err(ApiError::bad("request_id must be 1 to 256 bytes"));
    }
    Ok((shared, rest))
}

#[derive(Clone, Copy, Debug, Serialize, Deserialize, PartialEq, Eq)]
#[serde(rename_all = "snake_case")]
pub enum Role {
    System,
    User,
    Assistant,
}

#[derive(Clone, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Message {
    pub role: Role,
    pub content: String,
}

#[derive(Clone, Copy, Debug, Serialize, Deserialize, PartialEq, Eq)]
#[serde(rename_all = "snake_case")]
pub enum Reasoning {
    None,
    Low,
    Medium,
    High,
}

#[derive(Clone, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Generate {
    pub job: Job,
    pub messages: Vec<Message>,
    pub max_output_tokens: u64,
    pub reasoning: Reasoning,
    pub temperature_milli: Option<u32>,
    pub response_schema: Option<Value>,
    #[serde(default)]
    pub stream: bool,
}

#[derive(Clone, Copy, Debug, Deserialize, PartialEq, Eq)]
#[serde(rename_all = "snake_case")]
pub enum EmbedKind {
    Document,
    Query,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Embed {
    pub texts: Vec<String>,
    pub kind: EmbedKind,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Rerank {
    pub query: String,
    pub texts: Vec<String>,
}

#[derive(Clone, Copy, Debug, Serialize, Deserialize, PartialEq, Eq)]
#[serde(rename_all = "snake_case")]
pub enum Finish {
    Stop,
    Length,
    Refused,
}

/// Token counts. `cache_write` is priced but is not part of the contract's `usage`.
#[derive(Clone, Copy, Debug, Default, Serialize, Deserialize)]
pub struct Tokens {
    pub input: u64,
    pub cached_input: u64,
    #[serde(skip)]
    pub cache_write: u64,
    pub output: u64,
    pub reasoning: u64,
}

#[derive(Clone, Copy, Debug, Default, Serialize, Deserialize, PartialEq, Eq)]
#[serde(rename_all = "snake_case")]
pub enum Source {
    Provider,
    #[default]
    Estimate,
}

#[derive(Clone, Copy, Debug, Default, Serialize, Deserialize)]
pub struct Usage {
    #[serde(flatten)]
    pub tokens: Tokens,
    pub source: Source,
}

#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct Attempt {
    pub started_at: String,
    pub ms: u64,
    pub outcome: String,
}

#[derive(Clone, Debug, Default, Serialize, Deserialize)]
pub struct Timing {
    pub queued_ms: u64,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub first_token_ms: Option<u64>,
    pub total_ms: u64,
}

#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct Call {
    pub call_id: uuid::Uuid,
    pub provider: String,
    pub model: String,
    pub model_reported: Option<String>,
    pub family: String,
    pub pinned: bool,
    pub hosted: bool,
    pub usage: Usage,
    pub cost_nano: u64,
    pub attempts: Vec<Attempt>,
    pub timing: Timing,
}

#[derive(Serialize, Deserialize)]
pub struct Generated {
    pub text: String,
    pub finish: Finish,
    pub call: Call,
}

#[derive(Serialize)]
pub struct Embedded {
    pub vectors: Vec<Vec<f32>>,
    pub dimensions: u32,
    pub call: Call,
}

#[derive(Serialize)]
pub struct Reranked {
    pub scores: Vec<u32>,
    pub call: Call,
}
