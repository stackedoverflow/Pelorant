//! Fusion, canary bucketing, cache keys, packing and the refusal check
//! (`contracts/retrieval.md`). Whole numbers only, so every language gets the same order.

use std::collections::{BTreeMap, BTreeSet, HashSet};

use serde_json::json;
use sha2::{Digest, Sha256};
use unicode_normalization::UnicodeNormalization;

use crate::canonical;

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Fused {
    pub chunk_id: String,
    pub dense_rank: Option<u32>,
    pub keyword_rank: Option<u32>,
    pub score: u64,
}

#[derive(Debug, Clone, Copy)]
pub struct Weights {
    pub dense_bp: u32,
    pub keyword_bp: u32,
    pub k: u32,
}

impl Weights {
    pub fn valid(&self) -> bool {
        self.dense_bp <= 10_000 && self.keyword_bp <= 10_000 && (1..=1_000).contains(&self.k)
    }
}

fn points(weight_bp: u32, k: u32, rank: Option<u32>) -> u64 {
    // At most 10_000 * 1e9 = 1e13, so u64 arithmetic cannot overflow; saturate anyway.
    rank.map_or(0, |r| {
        u64::from(weight_bp).saturating_mul(1_000_000_000) / (u64::from(k) + u64::from(r)).max(1)
    })
}

/// Weighted reciprocal rank. Both lists are already in engine order, without repeats.
pub fn fuse(dense: &[String], keyword: &[String], w: Weights) -> Vec<Fused> {
    let mut ranks: BTreeMap<&str, (Option<u32>, Option<u32>)> = BTreeMap::new();
    for (rank, id) in (1u32..).zip(dense) {
        ranks.entry(id).or_default().0.get_or_insert(rank);
    }
    for (rank, id) in (1u32..).zip(keyword) {
        ranks.entry(id).or_default().1.get_or_insert(rank);
    }
    let mut out: Vec<Fused> = ranks
        .into_iter()
        .map(|(id, (d, s))| Fused {
            chunk_id: id.to_owned(),
            dense_rank: d,
            keyword_rank: s,
            score: points(w.dense_bp, w.k, d).saturating_add(points(w.keyword_bp, w.k, s)),
        })
        .collect();
    let worst = |r: Option<u32>| r.unwrap_or(u32::MAX);
    out.sort_by(|a, b| {
        b.score
            .cmp(&a.score)
            .then_with(|| worst(a.dense_rank).cmp(&worst(b.dense_rank)))
            .then_with(|| worst(a.keyword_rank).cmp(&worst(b.keyword_rank)))
            .then_with(|| a.chunk_id.cmp(&b.chunk_id))
    });
    out
}

/// Where a session falls in an experiment, 0 to 9,999.
pub fn bucket(experiment_id: &str, session_id: &str) -> u32 {
    let hash = Sha256::digest(format!("{experiment_id}:{session_id}"));
    let mut first = [0u8; 8];
    first.copy_from_slice(&hash[..8]);
    u32::try_from(u64::from_be_bytes(first) % 10_000).unwrap_or(0)
}

/// NFC, trimmed, each run of white space as one space; case kept.
pub fn clean_question(question: &str) -> String {
    let nfc: String = question.nfc().collect();
    nfc.split_whitespace().collect::<Vec<_>>().join(" ")
}

pub fn access_hash<S: AsRef<str>>(groups: &[S]) -> Result<String, serde_json::Error> {
    let sorted: BTreeSet<&str> = groups.iter().map(AsRef::as_ref).collect();
    Ok(canonical::sha256_hex(
        canonical::to_canonical(&sorted)?.as_bytes(),
    ))
}

pub struct CacheInput<'a> {
    pub org_id: &'a str,
    pub domain_id: &'a str,
    pub release_id: &'a str,
    pub groups: &'a [String],
    pub tombstone_version: i64,
    pub as_of: &'a str,
    pub question: &'a str,
}

pub fn cache_key(i: &CacheInput<'_>) -> Result<String, serde_json::Error> {
    let body = json!({
        "org_id": i.org_id, "domain_id": i.domain_id, "release_id": i.release_id,
        "access_hash": access_hash(i.groups)?, "tombstone_version": i.tombstone_version,
        "as_of": i.as_of, "question": clean_question(i.question),
    });
    Ok(canonical::sha256_hex(
        canonical::to_canonical(&body)?.as_bytes(),
    ))
}

/// What packing needs to know about a passage.
pub struct Candidate<'a> {
    pub document_id: &'a str,
    pub version: &'a str,
    pub spans: &'a [(u64, u64)],
    pub tokens: u64,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Packed {
    /// Position in the prompt, from 1.
    At(u32),
    OverBudget,
    Duplicate,
}

/// Takes passages in order. A passage that would pass the budget is skipped and the next tried.
pub fn pack(candidates: &[Candidate<'_>], budget: u64) -> Vec<Packed> {
    let mut used = 0u64;
    let mut taken: Vec<&Candidate<'_>> = Vec::new();
    candidates
        .iter()
        .map(|c| {
            let inside = |p: &&Candidate<'_>| {
                p.document_id == c.document_id
                    && p.version == c.version
                    && !c.spans.is_empty()
                    && c.spans
                        .iter()
                        .all(|(s, e)| p.spans.iter().any(|(ps, pe)| ps <= s && e <= pe))
            };
            if taken.iter().any(inside) {
                return Packed::Duplicate;
            }
            match used.checked_add(c.tokens).filter(|t| *t <= budget) {
                Some(total) => {
                    used = total;
                    taken.push(c);
                    Packed::At(u32::try_from(taken.len()).unwrap_or(u32::MAX))
                }
                None => Packed::OverBudget,
            }
        })
        .collect()
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Verdict {
    Answer,
    /// The best score is under the release's line.
    LowScore,
    /// No reranker score, and the release says refuse.
    DegradedPolicy,
    NothingPacked,
}

/// `score` is the best reranker score among packed passages, `None` without reranking.
pub fn refusal(
    packed: usize,
    score: Option<u32>,
    line: i64,
    answer_when_unscored: bool,
) -> Verdict {
    match score {
        _ if packed == 0 => Verdict::NothingPacked,
        Some(s) if i64::from(s) >= line => Verdict::Answer,
        Some(_) => Verdict::LowScore,
        None if answer_when_unscored => Verdict::Answer,
        None => Verdict::DegradedPolicy,
    }
}

fn words(text: &str) -> impl Iterator<Item = String> + '_ {
    text.split(|c: char| !c.is_alphanumeric())
        .filter(|w| !w.is_empty())
        .map(str::to_lowercase)
}

/// Common words that say nothing about why a passage matched.
const COMMON: [&str; 36] = [
    "a", "an", "and", "are", "as", "at", "be", "by", "can", "do", "does", "for", "from", "how",
    "i", "if", "in", "is", "it", "me", "my", "of", "on", "or", "the", "to", "what", "when",
    "where", "which", "who", "will", "with", "you", "your", "there",
];

/// Question words that also appear in the passage, in the order the question uses them.
pub fn matched_words(question: &str, passage: &str) -> Vec<String> {
    let here: HashSet<String> = words(passage).collect();
    let mut seen = HashSet::new();
    words(question)
        .filter(|w| !COMMON.contains(&w.as_str()) && here.contains(w) && seen.insert(w.clone()))
        .collect()
}
