//! All integration tests. Providers are imitated by `fake`, on 127.0.0.1 only.
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic)]

mod batch;
mod calls;
mod fake;
mod harness;
mod money;
mod process;
mod queue;
