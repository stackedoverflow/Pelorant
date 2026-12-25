//! The only code that talks to the vector store and to Postgres.

pub mod db;
mod vectors;

pub use vectors::{Hit, IndexRef, Scoped, SearchError, Sparse, Vectors};
