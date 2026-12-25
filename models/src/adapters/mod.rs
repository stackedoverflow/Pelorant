//! One trait in front of every provider. Adding a provider means adding one file here.

use std::time::Duration;

use async_trait::async_trait;
use serde::{Deserialize, Serialize};
use serde_json::Value;

use crate::api::{Code, EmbedKind, Finish, Generate, Tokens};
use crate::config::Connection;

pub mod openai;
pub mod stub;
pub mod tei;

/// An API key. It cannot be printed, logged or serialised.
#[derive(Clone)]
pub struct Secret(String);

impl Secret {
    pub fn new(value: String) -> Self {
        Self(value)
    }
    pub fn expose(&self) -> &str {
        &self.0
    }
}

impl std::fmt::Debug for Secret {
    fn fmt(&self, _: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        Ok(())
    }
}

pub struct Target<'a> {
    pub conn: &'a Connection,
    pub key: Option<&'a Secret>,
    /// Starts at 1. The stub uses it to fail a set number of times.
    pub attempt: u32,
}

#[derive(Debug)]
pub struct AdapterError {
    pub code: Code,
    pub message: &'static str,
    /// False only when the request certainly never reached the provider.
    pub reached: bool,
    /// The provider answered with a status that means it did no billable work.
    pub rejected: bool,
    pub retryable: bool,
    pub retry_after: Option<Duration>,
}

impl AdapterError {
    /// The provider answered, or may have, in a way that cannot be used.
    pub fn bad_answer(message: &'static str) -> Self {
        Self {
            code: Code::ProviderError,
            message,
            reached: true,
            rejected: false,
            retryable: false,
            retry_after: None,
        }
    }
}

pub struct GenerateOut {
    pub text: String,
    pub finish: Finish,
    pub usage: Option<Tokens>,
    pub model_reported: Option<String>,
}

pub struct EmbedOut {
    pub vectors: Vec<Vec<f32>>,
    pub usage: Option<Tokens>,
    pub model_reported: Option<String>,
}

pub enum Chunk {
    Delta(String),
    Done {
        finish: Finish,
        usage: Option<Tokens>,
        model_reported: Option<String>,
    },
}

#[async_trait]
pub trait TokenStream: Send {
    /// Ends with `Done`. An error means the stream broke and its cost is unknown.
    async fn next(&mut self) -> Result<Chunk, AdapterError>;
}

#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum BatchState {
    Queued,
    Running,
    Done,
    Failed,
    Expired,
}

impl BatchState {
    pub fn finished(self) -> bool {
        matches!(self, Self::Done | Self::Failed | Self::Expired)
    }
}

/// What the provider said about one batch item. An item it never mentions has no entry.
pub enum ItemResult {
    Answered(GenerateOut),
    /// Refused with a status that means no billable work.
    Rejected(Code),
    /// Listed as not run before the batch window closed.
    Expired,
    /// Failed, or its result cannot be read: it may have been billed.
    Unreadable,
}

pub enum BatchPoll {
    Pending,
    Finished {
        state: BatchState,
        /// The whole batch failed validation, so items without a result cost nothing.
        nothing_ran: bool,
        items: Vec<(String, ItemResult)>,
    },
}

fn unsupported<T>() -> Result<T, AdapterError> {
    Err(AdapterError {
        code: Code::UnsupportedOption,
        message: "this connection cannot do that",
        reached: false,
        rejected: false,
        retryable: false,
        retry_after: None,
    })
}

#[async_trait]
pub trait Adapter: Send + Sync {
    async fn generate(&self, _: &Target<'_>, _: &Generate) -> Result<GenerateOut, AdapterError> {
        unsupported()
    }
    async fn stream(
        &self,
        _: &Target<'_>,
        _: &Generate,
    ) -> Result<Box<dyn TokenStream>, AdapterError> {
        unsupported()
    }
    async fn embed(
        &self,
        _: &Target<'_>,
        _: &[String],
        _: EmbedKind,
    ) -> Result<EmbedOut, AdapterError> {
        unsupported()
    }
    /// Scores in millionths, in input order.
    async fn rerank(
        &self,
        _: &Target<'_>,
        _: &str,
        _: &[String],
    ) -> Result<Vec<u32>, AdapterError> {
        unsupported()
    }
    /// One line of the batch input file.
    fn batch_line(&self, _: &Target<'_>, _: &str, _: &Generate) -> Value {
        Value::Null
    }
    async fn batch_upload(&self, _: &Target<'_>, _: String) -> Result<String, AdapterError> {
        unsupported()
    }
    /// `marker` is stored with the provider so an unconfirmed submit can be found again.
    async fn batch_create(
        &self,
        _: &Target<'_>,
        _file: &str,
        _marker: &str,
    ) -> Result<String, AdapterError> {
        unsupported()
    }
    async fn batch_find(
        &self,
        _: &Target<'_>,
        _marker: &str,
    ) -> Result<Option<String>, AdapterError> {
        unsupported()
    }
    async fn batch_poll(
        &self,
        _: &Target<'_>,
        _id: &str,
        _input: &str,
    ) -> Result<BatchPoll, AdapterError> {
        unsupported()
    }
}
