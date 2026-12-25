//! text-embeddings-inference `POST /rerank`.

use async_trait::async_trait;
use reqwest::Client;
use serde::Deserialize;
use serde_json::json;

use super::openai::{read_json, send};
use super::{Adapter, AdapterError, Target};

pub struct Tei {
    pub client: Client,
}

#[derive(Deserialize)]
struct Rank {
    index: usize,
    score: f64,
}

#[async_trait]
impl Adapter for Tei {
    async fn rerank(
        &self,
        target: &Target<'_>,
        query: &str,
        texts: &[String],
    ) -> Result<Vec<u32>, AdapterError> {
        let url = format!("{}/rerank", target.conn.base_url.trim_end_matches('/'));
        // The server cuts long input unless told not to. A text that is too long must fail.
        let body =
            json!({ "query": query, "texts": texts, "truncate": false, "raw_scores": false });
        let response = send(self.client.post(&url).json(&body), target).await?;
        // The list comes back sorted by score, not in input order.
        let mut ranks: Vec<Rank> = read_json(response).await?;
        ranks.sort_by_key(|r| r.index);
        let complete = ranks.len() == texts.len()
            && ranks
                .iter()
                .enumerate()
                .all(|(i, r)| r.index == i && (0.0..=1.0).contains(&r.score));
        if !complete {
            return Err(AdapterError::bad_answer(
                "the reranker's scores do not match the texts",
            ));
        }
        Ok(ranks
            .iter()
            .map(|r| (r.score * 1_000_000.0).round() as u32)
            .collect())
    }
}
