// The parts of contracts/trace.schema.json the screens read, and /me as the platform returns it.

export type StageName =
  | "auth"
  | "scope"
  | "release"
  | "access_filter"
  | "embed"
  | "dense"
  | "keyword"
  | "fusion"
  | "rerank"
  | "pack"
  | "refusal"
  | "generate"
  | "citations";

export type Fate =
  | "not_retrieved_far_enough"
  | "dropped_by_reranker"
  | "over_budget"
  | "duplicate"
  | "access_blocked"
  | "removed"
  | "in_prompt"
  | "cited";

export interface Passage {
  chunk_id: string;
  document_id: string;
  version: string;
  tokens: number;
  dense_rank: number | null;
  dense_score: number | null;
  keyword_rank: number | null;
  keyword_score: number | null;
  matched_words: string[];
  fused_rank: number | null;
  fused_points: number | null;
  rerank_rank: number | null;
  rerank_score: number | null;
  prompt_position: number | null;
  fate: Fate;
  page?: number;
}

export interface Stage {
  name: StageName;
  status: "ok" | "skipped" | "timed_out" | "failed" | "fallback" | "cached";
  start_us: number;
  duration_us: number;
  budget_ms: number | null;
  in_count: number | null;
  out_count: number | null;
  dropped: { reason: string; count: number }[];
  cost_nano: number;
  error_code?: string;
  skip_reason?: string;
  settings?: Record<string, number | string | boolean>;
  retries?: number;
}

export interface Claim {
  index: number;
  span: { start: number; end: number };
  passages: string[];
  checks: { check: string; result: "pass" | "fail" | "not_run"; detail?: string }[];
}

export interface TraceRecord {
  trace_id: string;
  question_id: string | null;
  run_id: string | null;
  kind: string;
  role: string;
  started_at: string;
  as_of: string;
  used: {
    release_id: string;
    release_display: string;
    provider: string;
    model: string;
    model_reported: string | null;
    pinned: boolean;
    prompt_id: string;
    reasoning: string;
    threshold: number;
    token_budget: number;
    code_version: string;
  };
  total_us: number;
  upstream_wait_us: number | null;
  first_token_us: number | null;
  cost_nano: number;
  outcome: "answered" | "refused" | "incomplete" | "access_removed" | "error";
  error_code: string | null;
  degraded: string[];
  stages: Stage[];
  passages: Passage[];
  decisions: {
    code: string;
    result: string;
    reason: string;
    value?: number;
    line?: number;
    stage?: StageName;
  }[];
  prompt: { tokens: number | null; evidence_tokens: number; passage_order: string[] } | null;
  answer: { finish: string; tokens: number | null; lead_missing: boolean } | null;
  claims: Claim[];
  calls: {
    call_id: string;
    job: string;
    provider: string;
    model: string;
    input_tokens: number;
    cached_tokens: number;
    output_tokens: number;
    reasoning_tokens: number;
    usage_source: "provider" | "estimate";
    cost_nano: number;
    attempts: number;
    total_ms: number;
  }[];
  complete: boolean;
  missing: string[];
  cached_from?: string;
  amended?: { at: string; reason: string; removed: string }[];
}

export interface Me {
  user: { user_id: string; name: string; email: string; platform_admin: boolean };
  organisation: { org_id: string; slug: string; name: string } | null;
  roles: string[];
  actions: Record<string, string>;
  domains: {
    domain_id: string;
    slug: string;
    name: string;
    roles: string[];
    actions: Record<string, string>;
  }[];
}
