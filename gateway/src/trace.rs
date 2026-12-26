//! The full record of one answer (`contracts/trace.schema.json`). Code that makes a decision
//! writes it here with its inputs and reason; the `why` is built from this record alone.

use serde::Serialize;
use serde_json::{Map, Value};

#[derive(Serialize, Clone, Copy, PartialEq, Eq, Debug)]
#[serde(rename_all = "snake_case")]
pub enum StageName {
    Auth,
    Scope,
    Release,
    AccessFilter,
    Embed,
    Dense,
    Keyword,
    Fusion,
    Rerank,
    Pack,
    Refusal,
    Generate,
    Citations,
}

impl StageName {
    pub const ALL: [Self; 13] = [
        Self::Auth,
        Self::Scope,
        Self::Release,
        Self::AccessFilter,
        Self::Embed,
        Self::Dense,
        Self::Keyword,
        Self::Fusion,
        Self::Rerank,
        Self::Pack,
        Self::Refusal,
        Self::Generate,
        Self::Citations,
    ];

    pub fn as_str(self) -> &'static str {
        match self {
            Self::Auth => "auth",
            Self::Scope => "scope",
            Self::Release => "release",
            Self::AccessFilter => "access_filter",
            Self::Embed => "embed",
            Self::Dense => "dense",
            Self::Keyword => "keyword",
            Self::Fusion => "fusion",
            Self::Rerank => "rerank",
            Self::Pack => "pack",
            Self::Refusal => "refusal",
            Self::Generate => "generate",
            Self::Citations => "citations",
        }
    }
}

#[derive(Serialize, Clone, Copy, PartialEq, Eq, Debug, Default)]
#[serde(rename_all = "snake_case")]
pub enum Status {
    #[default]
    Ok,
    Skipped,
    TimedOut,
    Failed,
    Fallback,
    /// Not run again: its result came from a stored answer.
    Cached,
}

#[derive(Serialize, Clone)]
pub struct Dropped {
    pub reason: &'static str,
    pub count: u64,
}

#[derive(Serialize, Clone)]
pub struct Stage {
    pub name: StageName,
    pub status: Status,
    pub start_us: u64,
    pub duration_us: u64,
    pub budget_ms: Option<u64>,
    pub in_count: Option<u64>,
    pub out_count: Option<u64>,
    pub dropped: Vec<Dropped>,
    pub cost_nano: u64,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub error_code: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub skip_reason: Option<&'static str>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub settings: Option<Value>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub retries: Option<u64>,
    /// How much of the stage had a call outstanding. `None` for a stage that did not run.
    #[serde(skip_serializing_if = "Option::is_none")]
    pub waiting_us: Option<u64>,
}

#[derive(Serialize, Clone, Copy, PartialEq, Eq, Debug, Default)]
#[serde(rename_all = "snake_case")]
pub enum Fate {
    #[default]
    NotRetrievedFarEnough,
    DroppedByReranker,
    OverBudget,
    Duplicate,
    AccessBlocked,
    Removed,
    InPrompt,
    Cited,
}

#[derive(Serialize, Clone, Copy)]
pub struct Span {
    pub start: u64,
    pub end: u64,
}

#[derive(Serialize, Clone, Default)]
pub struct Passage {
    pub chunk_id: String,
    pub document_id: String,
    pub version: String,
    pub text_ref: String,
    pub spans: Vec<Span>,
    pub tokens: u64,
    pub dense_rank: Option<u32>,
    pub dense_score: Option<i64>,
    pub keyword_rank: Option<u32>,
    pub keyword_score: Option<i64>,
    pub matched_words: Vec<String>,
    pub fused_rank: Option<u32>,
    pub fused_points: Option<u64>,
    pub rerank_rank: Option<u32>,
    pub rerank_score: Option<u32>,
    pub prompt_position: Option<u32>,
    pub fate: Fate,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub page: Option<i32>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub boxes: Option<Vec<Vec<i64>>>,
}

#[derive(Serialize, Clone, Default)]
pub struct Used {
    pub release_id: String,
    pub config_id: String,
    pub index_id: String,
    pub release_display: String,
    pub provider: String,
    pub model: String,
    pub model_reported: Option<String>,
    pub pinned: bool,
    pub prompt_id: String,
    pub reasoning: String,
    pub threshold: i64,
    pub token_budget: u64,
    pub code_version: String,
}

#[derive(Serialize, Clone, Default)]
pub struct Access {
    pub groups: Vec<String>,
    pub access_hash: String,
    pub tombstone_version: i64,
    pub grant_id: Option<String>,
}

#[derive(Serialize, Clone)]
pub struct Decision {
    pub code: &'static str,
    pub result: String,
    pub reason: String,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub value: Option<i64>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub line: Option<i64>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub stage: Option<StageName>,
}

#[derive(Serialize, Clone)]
pub struct Prompt {
    pub text_ref: String,
    /// As the provider counted them; `None` when it never said.
    pub tokens: Option<u64>,
    pub evidence_tokens: u64,
    pub passage_order: Vec<String>,
}

#[derive(Serialize, Clone)]
pub struct AnswerRecord {
    pub text_ref: String,
    pub finish: &'static str,
    pub tokens: Option<u64>,
    pub lead_missing: bool,
}

#[derive(Serialize, Clone)]
pub struct Check {
    pub check: &'static str,
    pub result: &'static str,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub detail: Option<String>,
}

#[derive(Serialize, Clone)]
pub struct ClaimRecord {
    pub index: u64,
    pub span: Span,
    pub passages: Vec<String>,
    pub checks: Vec<Check>,
}

#[derive(Serialize, Clone)]
pub struct CallRecord {
    pub call_id: String,
    pub job: &'static str,
    pub provider: String,
    pub model: String,
    pub model_reported: Option<String>,
    pub input_tokens: u64,
    pub cached_tokens: u64,
    pub output_tokens: u64,
    pub reasoning_tokens: u64,
    pub usage_source: String,
    pub cost_nano: u64,
    pub attempts: u64,
    pub total_ms: u64,
    /// The part of `total_ms` spent waiting for a turn.
    pub queued_ms: u64,
}

#[derive(Serialize, Clone)]
pub struct Why {
    pub code: &'static str,
    pub values: Map<String, Value>,
}

#[derive(Serialize, Clone, Copy, PartialEq, Eq, Debug, Default)]
#[serde(rename_all = "snake_case")]
pub enum Outcome {
    Answered,
    Refused,
    Incomplete,
    AccessRemoved,
    #[default]
    Error,
}

impl Outcome {
    pub fn as_str(self) -> &'static str {
        match self {
            Self::Answered => "answered",
            Self::Refused => "refused",
            Self::Incomplete => "incomplete",
            Self::AccessRemoved => "access_removed",
            Self::Error => "error",
        }
    }
}

#[derive(Serialize, Clone, Default)]
pub struct Trace {
    pub schema_version: u8,
    pub trace_id: String,
    pub org_id: String,
    pub domain_id: String,
    pub session_id: String,
    pub user_id: Option<String>,
    pub question_id: Option<String>,
    pub run_id: Option<String>,
    pub kind: &'static str,
    pub traffic: &'static str,
    pub role: &'static str,
    pub started_at: String,
    pub question_ref: String,
    pub as_of: String,
    pub used: Used,
    pub access: Access,
    pub deadline_ms: u64,
    pub total_us: u64,
    pub upstream_wait_us: Option<u64>,
    pub first_token_us: Option<u64>,
    pub cost_nano: u64,
    pub outcome: Outcome,
    pub error_code: Option<String>,
    pub degraded: Vec<&'static str>,
    pub stages: Vec<Stage>,
    pub passages: Vec<Passage>,
    pub decisions: Vec<Decision>,
    pub prompt: Option<Prompt>,
    pub answer: Option<AnswerRecord>,
    pub claims: Vec<ClaimRecord>,
    pub calls: Vec<CallRecord>,
    pub why: Vec<Why>,
    pub complete: bool,
    pub missing: Vec<&'static str>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub cached_from: Option<String>,
    /// The number the refusal check compared. A column of its own, not part of the record.
    #[serde(skip)]
    pub best_score: Option<u32>,
}

/// What the `why` sentences need that the record itself doesn't hold: titles stay with content.
#[derive(Default)]
pub struct Titles {
    /// Keyed by chunk ID: title, and whether a later version of the document exists.
    pub by_chunk: std::collections::HashMap<String, (String, bool)>,
    /// Why the run stopped early, or why it refused.
    pub stopped: Option<&'static str>,
    pub refused_because: Option<&'static str>,
    /// What each degraded stage used instead, in plain words.
    pub instead: Vec<(&'static str, &'static str)>,
    /// When the reused answer was first given.
    pub cached_at: Option<String>,
    /// The end check did not finish, so the answer was withdrawn without knowing.
    pub unconfirmed: bool,
}

fn values<const N: usize>(pairs: [(&str, Value); N]) -> Map<String, Value> {
    pairs.into_iter().map(|(k, v)| (k.to_owned(), v)).collect()
}

fn count(n: usize) -> Value {
    Value::from(n as u64)
}

fn rank(r: Option<u32>) -> Value {
    r.map_or_else(|| Value::from("not found"), Value::from)
}

impl Trace {
    /// Fills `why` from the finished record, in the order of `why-codes.json`.
    pub fn explain(&mut self, titles: &Titles) {
        let mut why = Vec::new();
        let mut add = |code, v| why.push(Why { code, values: v });
        let packed = self.passages.iter().filter(|p| p.prompt_position.is_some());
        let cited = self.passages.iter().filter(|p| p.fate == Fate::Cited);
        match self.outcome {
            Outcome::Answered => add(
                "answered",
                values([
                    ("cited", count(cited.clone().count())),
                    ("packed", count(packed.clone().count())),
                ]),
            ),
            Outcome::Refused => match titles.refused_because {
                Some("refused_low_score") => {
                    let best = packed.clone().filter_map(|p| p.rerank_score).max();
                    add(
                        "refused_low_score",
                        values([
                            ("score", Value::from(best.unwrap_or(0))),
                            ("line", Value::from(self.used.threshold)),
                        ]),
                    );
                }
                Some("refused_by_model") => add("refused_by_model", Map::new()),
                Some("refused_degraded") => add("refused_degraded", Map::new()),
                _ => add("refused_nothing_found", Map::new()),
            },
            Outcome::AccessRemoved if titles.unconfirmed => add("access_unconfirmed", Map::new()),
            Outcome::AccessRemoved => add("access_removed", Map::new()),
            Outcome::Incomplete | Outcome::Error => {
                let reason = titles.stopped.unwrap_or("internal");
                add("stopped_early", values([("reason", reason.into())]));
            }
        }
        let title = |p: &Passage| titles.by_chunk.get(&p.chunk_id);
        if let Some(top) = self.passages.iter().find(|p| p.prompt_position == Some(1))
            && let Some((name, _)) = title(top)
        {
            add(
                "top_source",
                values([
                    ("title", name.clone().into()),
                    ("version", top.version.clone().into()),
                    ("dense", rank(top.dense_rank)),
                    ("keyword", rank(top.keyword_rank)),
                    ("final", rank(top.rerank_rank.or(top.fused_rank))),
                ]),
            );
        }
        let cites = |p: &Passage| {
            self.claims
                .iter()
                .filter(|c| c.passages.contains(&p.chunk_id))
                .count()
        };
        let most = cited
            .clone()
            .max_by_key(|p| (cites(p), std::cmp::Reverse(p.prompt_position)));
        if let Some(p) = most
            && let (Some(from), Some(to)) = (p.fused_rank, p.rerank_rank)
            && to < from
        {
            add(
                "rescued_by_reranker",
                values([("from", from.into()), ("to", to.into())]),
            );
        }
        let with = |fate| self.passages.iter().filter(|p| p.fate == fate).count();
        for (code, fate) in [
            ("cut_for_space", Fate::OverBudget),
            ("hidden_by_access", Fate::AccessBlocked),
        ] {
            if with(fate) > 0 {
                add(code, values([("count", count(with(fate)))]));
            }
        }
        if let Some((p, (name, _))) = cited
            .clone()
            .find_map(|p| title(p).filter(|t| t.1).map(|t| (p, t)))
        {
            add(
                "old_version_used",
                values([
                    ("version", p.version.clone().into()),
                    ("title", name.clone().into()),
                    ("as_of", self.as_of.clone().into()),
                ]),
            );
        }
        let unsupported = self
            .claims
            .iter()
            .filter(|c| c.checks.iter().any(|k| k.result == "fail"))
            .count();
        if unsupported > 0 {
            add(
                "unsupported_claims",
                values([
                    ("count", count(unsupported)),
                    ("total", count(self.claims.len())),
                ]),
            );
        }
        let invented = self
            .decisions
            .iter()
            .filter(|d| d.code == "citation_dropped")
            .count();
        if invented > 0 {
            add("invented_source", values([("count", count(invented))]));
        }
        let links = self.decisions.iter().find(|d| d.code == "link_removed");
        if let Some(n) = links.and_then(|d| d.value) {
            add("link_removed", values([("count", n.into())]));
        }
        for (stage, instead) in &titles.instead {
            add(
                "degraded",
                values([("stage", (*stage).into()), ("instead", (*instead).into())]),
            );
        }
        if let Some(at) = &titles.cached_at {
            add("cached", values([("at", at.clone().into())]));
        }
        if let Some(slow) = self.stages.iter().max_by_key(|s| s.duration_us) {
            add(
                "slowest_stage",
                values([
                    ("total", Value::from(self.total_us / 1000)),
                    ("stage", slow.name.as_str().into()),
                    ("ms", Value::from(slow.duration_us / 1000)),
                ]),
            );
        }
        self.why = why;
    }

    pub fn slowest_stage(&self) -> Option<&'static str> {
        let slow = self.stages.iter().max_by_key(|s| s.duration_us)?;
        Some(slow.name.as_str())
    }

    /// Documents whose text this answer used. These gate who may read the trace.
    pub fn documents(&self) -> Vec<String> {
        let mut out: Vec<String> = self
            .passages
            .iter()
            .filter(|p| !p.text_ref.is_empty())
            .map(|p| p.document_id.clone())
            .collect();
        out.sort();
        out.dedup();
        out
    }

    /// Each document version whose text this answer used.
    pub fn used_documents(&self) -> Vec<(uuid::Uuid, String)> {
        let mut out: Vec<(uuid::Uuid, String)> = self
            .passages
            .iter()
            .filter(|p| !p.text_ref.is_empty())
            .filter_map(|p| Some((p.document_id.parse().ok()?, p.version.clone())))
            .collect();
        out.sort();
        out.dedup();
        out
    }

    /// Removes everything derived from documents the asker can no longer read: records follow
    /// the same access rules and deletion as documents (SPEC 4.10).
    pub fn scrub(&mut self, readable: &std::collections::HashSet<String>) -> bool {
        let mut removed = false;
        for p in &mut self.passages {
            if p.text_ref.is_empty() || readable.contains(&p.document_id) {
                continue;
            }
            removed = true;
            p.fate = Fate::Removed;
            p.text_ref.clear();
            p.spans.clear();
            p.matched_words.clear();
            p.boxes = None;
            p.page = None;
        }
        if removed {
            if let Some(a) = &mut self.answer {
                a.text_ref.clear();
            }
            if let Some(p) = &mut self.prompt {
                p.text_ref.clear();
            }
            // Details and reasons can quote the withdrawn answer, down to single numbers.
            for check in self.claims.iter_mut().flat_map(|c| &mut c.checks) {
                check.detail = None;
            }
            for d in &mut self.decisions {
                if d.code == "citation_dropped" {
                    d.reason = "a passage that was not in the prompt".to_owned();
                }
            }
            self.why
                .retain(|w| !matches!(w.code, "top_source" | "old_version_used"));
        }
        removed
    }
}
