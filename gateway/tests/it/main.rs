//! Tests on the real local Postgres, Qdrant and SeaweedFS (`make dev`). Only the model layer is
//! stubbed. Each test makes its own `test_gateway_*` database, collection and bucket and removes
//! them; the `pelorant` database is never touched.

#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic)]

mod cache;
mod cross_service;
mod eval;
mod golden;
mod harness;
mod isolation;
mod lifecycle;
mod load;
mod outcomes;
mod overhead;
mod storage;
mod stub;
mod telemetry;
mod traffic;
mod world;

#[test]
fn a_caller_cannot_make_or_bypass_a_verified_scope() {
    trybuild::TestCases::new().compile_fail("tests/compile_fail/*.rs");
}
