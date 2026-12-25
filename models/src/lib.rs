//! The model layer: the only code that knows a provider exists or holds a key.
//! The wire contract is `contracts/model-layer.md`.

pub mod adapters;
pub mod api;
pub mod batch;
pub mod config;
pub mod http;
pub mod ledger;
pub mod service;
pub mod tokens;
