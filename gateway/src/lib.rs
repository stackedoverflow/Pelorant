//! The gateway: verifies who is asking, searches, fuses, reranks, packs, decides whether to
//! refuse, streams a cited answer and records why (SPEC 3 and 4.10).

pub mod answer;
pub mod app;
pub mod auth;
pub mod cache;
pub mod canonical;
pub mod files;
pub mod http;
pub mod limit;
pub mod links;
pub mod model;
pub mod pipeline;
pub mod positions;
pub mod retrieval;
pub mod store;
pub mod telemetry;
pub mod trace;
pub mod writer;
