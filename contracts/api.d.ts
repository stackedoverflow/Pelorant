// The platform API as the web app sees it. Served under /api. JSON, UTF-8.
// platform/ must return exactly these shapes; web/ imports them. A check compares them with platform's OpenAPI file.
// Millionths, nano-dollars, microseconds and UUIDs are as in README.md. Dates are "2026-12-25". Times are RFC 3339 in UTC.
// {org} and {domain} are IDs. Someone else's object and a missing one both give the same 404.
// Errors: { error: { code, message } }. `message` says what happened and what to do next, and is safe to show.
// Lists: newest first, `cursor` from the last page, `limit` up to 200 (default 50).

export type Id = string;
export interface Page<T> { items: T[]; next_cursor: string | null }
export interface ApiError { error: { code: string; message: string } }

// Session ---------------------------------------------------------------------
// This API serves its routes without /api. The site in front of it removes that prefix. The refresh token lives only in a cookie the page can't read: HttpOnly, SameSite=Strict, Path=/api/session,
// Secure unless the site is on a loopback address. Tokens below stay in memory, never in browser storage.
// POST   /session          { email, password }  -> Session
// POST   /session/refresh  (header X-Pelorant: 1)  -> Session. One at a time; tabs share a lock.
// DELETE /session          (header X-Pelorant: 1)  -> 204
// The site serves the web app, /api (this API) and /v1 (the gateway) from one address, so no cross-site rule is needed.
export interface Session { access_token: string; gateway_token: string | null; expires_at: string }
// GET /me -> Me. A person belongs to one organisation. `actions` maps a name from permissions.json to how far it reaches
export interface Me {
  user: { user_id: Id; name: string; email: string; platform_admin: boolean };
  organisation: { org_id: Id; slug: string; name: string } | null; roles: string[]; actions: Record<string, string>;
  domains: { domain_id: Id; slug: string; name: string; roles: string[]; actions: Record<string, string> }[];
}
// A screen shows an action only when `actions` allows it. The server checks again.

// Overview --------------------------------------------------------------------
// GET /organisations/{org}/overview -> DomainOverview[], most urgent first
export interface DomainOverview {
  domain_id: Id; slug: string; name: string;
  live: ReleaseRef | null;
  documents: number; documents_with_problems: number;
  last_7_days: { questions: number; answered: number; refused: number; incomplete: number; failed: number; incomplete_traces: number };
  // Chosen by code. Empty when nothing needs doing.
  needs: { code: NeedCode; count: number | null; subject: string | null }[];
}
export type NeedCode =
  | "no_documents" | "documents_failed" | "documents_processing" | "no_release" | "index_building" | "index_failed"
  | "release_ready_to_promote" | "content_newer_than_release" | "threshold_not_tuned" | "not_gated"
  | "failures_rising" | "incomplete_traces" | "access_alerts";

// Documents -------------------------------------------------------------------
// GET    /organisations/{org}/domains/{domain}/documents ?q=&state=&cursor=&limit= -> Page<DocumentRow>
// POST   .../documents   multipart -> 202 Uploaded
// GET    .../access-groups                                -> GroupRef[]. Names only, for whoever may upload here
//        file (required), title, external_id, version, effective_from, effective_to, access_groups (repeat; required)
//        Same external_id: a new version. Same bytes as the current version: 200 and nothing new. PDF, DOCX, Markdown or text, up to 50 MB.
// GET    .../documents/{document}                          -> DocumentDetail
// GET    .../documents/{document}/versions/{version}       -> ParsedView
// GET    .../documents/{document}/versions/{version}/pages/{page}.png -> image/png. 404 for files without pages
// GET    .../documents/{document}/versions/{version}/original         -> the uploaded file, as a download
// PUT    .../documents/{document}/access  { access_groups: Id[] }     -> DocumentDetail. In force for the next question
// DELETE .../documents/{document} ?version=  { reason }               -> 202 Deletion. Hidden from every answer at once
// GET    .../deletions                                                -> Deletion[]
export type DocumentState = "waiting" | "parsing" | "ready" | "failed";   // releases.md says how it is worked out
export interface DocumentRow {
  document_id: Id; external_id: string; title: string; state: DocumentState;
  current_version: string | null; versions: number; pages: number | null; words: number | null;
  problems: number; access_groups: { group_id: Id; name: string }[]; updated_at: string;
  in_live_release: boolean;
}
export interface Uploaded { document_id: Id; version: string; job_id: Id | null; unchanged: boolean }
export interface DocumentDetail extends DocumentRow {
  history: {
    version: string; content_sha256: string; media_type: string; bytes: number; effective_from: string; effective_to: string | null;
    created_at: string; state: DocumentState; error: string | null; releases: ReleaseRef[];
    cited_30d: number; retrieved_30d: number;
  }[];
}
export interface ParsedView {
  document_id: Id; title: string; version: string; parser: string;
  text: string;                       // normalised text, positions.md
  pages: { page: number; start: number; end: number; width: number; height: number; words: number }[];  // empty for files without pages
  blocks: { kind: "heading" | "paragraph" | "list_item" | "table" | "caption" | "other"; start: number; end: number; page: number | null; box: Box | null }[];
  chunks: { chunk_id: string; ordinal: number; spans: Span[]; page: number | null; tokens: number; context: string }[];
  problems: Problem[];
  checks: { other_parser: string; words_here: number; words_there: number; shared_bp: number } | null;  // agreement with the plain-text parser
}
export type Span = { start: number; end: number };
export type Box = [number, number, number, number, number]; // page, x0, y0, x1, y1 in thousandths
export interface Problem {
  code: "empty_page" | "scanned_page" | "low_agreement" | "broken_table" | "text_lost_in_chunks" | "hidden_text" | "odd_characters" | "possible_instructions";
  page: number | null; span: Span | null; detail: string;
}
export interface Deletion {
  deletion_id: Id; document_id: Id; version: string | null; reason: string; requested_at: string; purged_at: string | null;
  // What the purge removed and then checked was gone. null until it ran
  // test_questions and test_set_copies are null for a purge made before they were looked for
  removed: { files: number; passages: number; vectors: number; stored_embeddings: number; traces_scrubbed: number; test_questions: number | null; test_set_copies: number | null } | null;
}

// Jobs ------------------------------------------------------------------------
// GET /organisations/{org}/domains/{domain}/jobs ?active=true -> Job[]
// GET /organisations/{org}/jobs/{job}                         -> Job
export interface Job {
  job_id: Id; kind: "document.parse" | "index.build" | "document.purge" | "eval.run"; state: "queued" | "running" | "done" | "failed" | "cancelled";
  subject_id: string | null; progress: { done: number; total: number; stage: string } | null; attempts: number; error: string | null;
  created_at: string; finished_at: string | null;
}

// Releases --------------------------------------------------------------------
// GET  /organisations/{org}/domains/{domain}/releases             -> ReleaseRow[], newest first
// GET  .../releases/draft                                         -> Draft: what a release made now would hold, compared with live
// POST .../releases   { note, changes? }                          -> 202 Release. `changes` holds settings from Draft.settings by path
// GET  .../releases/{release}                                     -> Release
// GET  .../releases/{release}/changes ?from={release}             -> Change[] (default: from the release live before it, or else live now)
// POST .../releases/{release}/promote  { decision_id?, reason? }  -> Traffic
//      Allowed when it is the domain's first live release, or `decision_id` is a gate decision to promote this exact pair,
//      or `reason` is given: then it is recorded and shown everywhere as "Promoted without the gate".
// POST .../releases/roll-back  { release_id, reason }             -> Traffic. Only to a release that has been live before
// GET  .../traffic                                                -> Traffic
export interface ReleaseRef { release_id: string; number: number }
export type ReleaseState = "building" | "ready" | "failed" | "live" | "retired";
export interface ReleaseRow extends ReleaseRef {
  note: string; state: ReleaseState; created_at: string; created_by: string | null; documents: number; passages: number | null;
  live_since: string | null; live_until: string | null; gated: "passed" | "first_release" | "without_gate" | null; job_id: Id | null;
}
export interface Release extends ReleaseRow {
  config_id: string; index_id: string; manifest: Record<string, unknown>; prompt: { prompt_id: string; body: string };
  warnings: ("threshold_not_tuned" | "sends_text_to_hosted_model" | "model_version_not_pinned" | "no_reranker")[];
  providers: { job: "answer" | "embed" | "rerank"; provider: string; model: string; hosted: boolean }[];
}
export interface Change { path: string; before: string | null; after: string | null; document?: { document_id: Id; title: string; version: string } }
export interface Draft {
  live: ReleaseRef | null; changes: Change[]; documents: number; not_ready: { document_id: Id; title: string; state: DocumentState }[];
  settings: { path: string; value: string | number; origin: "platform" | "organisation" | "domain" | "built_in"; low?: number; high?: number; choices?: string[] }[];
  // Passages whose embeddings aren't stored yet, and what they could cost at most. null price: the model is free
  to_embed: { passages: number; tokens: number; highest_cost_nano: number | null };
}
export interface Traffic {
  live: ReleaseRow | null; candidate: ReleaseRow | null; share_bp: number;
  history: { change_id: Id; at: string; actor: string | null; change: string; from: ReleaseRef | null; to: ReleaseRef | null; gated: ReleaseRow["gated"]; reason: string | null }[];
}

// Answers and traces ----------------------------------------------------------
// GET /organisations/{org}/domains/{domain}/answers
//     ?outcome=&kind=&role=&release=&degraded=&complete=&lost=&stage=&document=&run=&session=&from=&to=&slower_than_ms=&costlier_than_nano=&why=&q=&sort=&cursor=&limit=
//     `outcome=broken` means `error` or `incomplete`, as the overview counts them
//     `stage` is the slowest stage, `lost` the step that lost the evidence (answers from eval runs only).
//     sort: newest (default), slowest, costliest, lowest_score. `q` searches the text of the newest 500 matches; `searched` says how many
//     -> Page<AnswerRow> & { searched: number | null; total: number }
// GET .../traces/{trace}                 -> TraceView
// GET .../traces/{trace}/compare ?with=  -> TraceComparison
// GET .../traces/{trace}/export          -> the whole record with its texts, as a download
export type Outcome = "answered" | "refused" | "incomplete" | "access_removed" | "error";
export interface AnswerRow {
  trace_id: Id; started_at: string; question: string | null; lead: string | null;   // null once the text is gone or not readable
  outcome: Outcome; kind: string; role: "live" | "candidate" | "none"; release: ReleaseRef | null; asked_by: string | null;
  degraded: boolean; complete: boolean; total_us: number; first_token_us: number | null; cost_nano: number; slowest_stage: string | null;
  sources: number; claims: number; claims_failed: number; best_score: number | null; cached: boolean;
  text_purged: boolean;                  // the texts are gone because a document was deleted. Otherwise it couldn't be stored (`missing` in the record holds `texts`) or this person can't read it
}
// What the reader may see, not only what exists: a text is null when it was purged or this person can't read it.
export interface TraceView {
  record: Record<string, unknown>;       // trace.schema.json, exactly as stored
  question: string | null; answer: string | null; prompt: string | null;
  why: { code: string; sentence: string }[];                                       // why-codes.json, filled by code
  release: (ReleaseRef & { live_now: boolean }) | null; asked_by: string | null;
  passages: Record<string, { text: string | null; title: string | null; context: string }>;   // by chunk_id. null: gone or not readable
  // charged_us counts each moment once, for the stage that started first, so these and unexplained_us add up to total_us.
  // waiting_us is the part spent waiting for a model or a store. null: not recorded, so say so and don't guess
  time: { stage: string; start_us: number; duration_us: number; charged_us: number; waiting_us: number | null; cost_nano: number }[]; unexplained_us: number;
  question_marking: { question_id: string; expected: string; should_refuse: boolean; verdict: "right" | "wrong" | "unclear"; lost_at: string | null } | null;
  // Where this answer sits among the live answers of the same release in the 30 days before it. null under 30 of them
  usual: { answers: number; total_us: Typical; cost_nano: Typical; best_score: Typical | null; stages: Record<string, Typical> } | null;
  experiments: { trace_id: Id; changed: string; outcome: Outcome }[]; parent: Id | null;
}
export interface Typical { p50: number; p95: number }
export interface TraceComparison {
  a: AnswerRow; b: AnswerRow; same_question: boolean;
  // The first of: question, date, release, access, search, reranking, packing, refusal check, answer
  first_difference: { stage: string; sentence: string } | null;
  stages: { stage: string; a: string; b: string; same: boolean; a_us: number | null; b_us: number | null }[];
  passages: { chunk_id: string; title: string | null; a: Journey | null; b: Journey | null }[];
  settings: Change[];
  keep: { a: number | null; b: number | null };   // how many passages each release keeps after reranking. null: not known
}
export interface Journey { dense: number | null; keyword: number | null; fused: number | null; reranked: number | null; prompt: number | null; fate: string }

// Analytics -------------------------------------------------------------------
// GET /organisations/{org}/domains/{domain}/analytics
//     ?metric=&by=hour|day&from=&to=&release=&role=&kind=  -> Analytics. Names and units come from evals metrics/measurements.py
// Every number carries the answers behind it, so no number is a dead end.
export interface Analytics {
  metric: string; unit: string; better: "higher" | "lower" | null; from: string; to: string;
  total: Measured[]; points: { start: string; rows: Measured[] }[]; releases: (ReleaseRef & { live_from: string })[];
  histogram: { bars: { lower: number; upper: number | null; count: number; trace_ids: Id[] }[] } | null;
  read: number; matched: number;         // answers read, of those that matched. Different only past the limit
}
export interface Measured {
  stage: string | null; values: Record<string, number | null>; samples: number; missing: number; reason: string | null; estimated: number;
  trace_ids: Id[]; behind: number;
}

// Runs and reports ------------------------------------------------------------
// GET /organisations/{org}/domains/{domain}/runs                    -> RunRow[]
// GET .../runs/{run}                                                -> Report in records.schema.json (`report`)
// GET .../runs/{run}/questions ?group=&change=&lost=&cursor=&limit= -> `report_questions` in records.schema.json. `next_cursor` is there when more follow
// GET  .../test-sets                                                -> TestSet[]
// POST .../test-sets  { set, name, lines }  lines: JSON lines, fixtures.md  -> TestSetImport
// GET  .../test-sets/{set}/questions ?state=waiting|accepted|retired&group=&cursor=&limit=  -> TestQuestions. Needs `testset.accept_question`
// POST .../test-sets/{set}/questions/{question}/accept  { body_sha256 }  -> TestQuestion. 409 `question_changed`
// POST .../test-sets/{set}/questions/{question}/retire  { reason }       -> TestQuestion
// POST .../runs/estimate  NewRun                                    -> RunEstimate. Starts nothing
// POST .../runs           NewRun                                    -> 202 { run_id, job_id }
// POST .../runs/{run}/stop                                          -> 204. What has been answered stays, and the run is incomplete
// GET  .../runs/{run}/continue                                      -> RunEstimate for what is left. Starts nothing
// POST .../runs/{run}/continue                                      -> 202 { run_id, job_id }. 409 when it can't go on
export interface TestSet { name: string; set: "dev" | "sealed" | "regression" | "adversarial"; version: string; questions: number; units: number; accepted: number;
  evidence_not_found: number; groups: { key: string; questions: number }[]; sealed_looks: number }
export interface TestSetImport { added: number; changed: number; unchanged: number; problems: { question_id: string; problem: "unknown_document" | "unknown_group" | "evidence_not_found" | "bad_format"; detail: string }[] }
// GET  .../runs/{run}/refusal-line                                  -> RefusalLine. Needs `eval.read`. 409 `not_for_tuning`
export interface RefusalCounts { line: number | null; right: number; wrong_shown: number; wrongly_refused: number; failed: number }   // line in millionths. Null in `now` when the release has none
export interface RefusalLine {
  run_id: Id; release: ReleaseRef; data: "measured" | "fixture"; questions: number; out_of_reach: number; without_score: number; line_now: number | null; lowest_line: number | null;
  now: RefusalCounts; lines: RefusalCounts[];             // lowest line first
  suggested: { line: number; counts: RefusalCounts; gain: number; lower: number; upper: number; clear: boolean } | null;   // gain in right answers on held-out questions, each unit counted once: don't work it out from the counts
  points: { question_id: string; trace_id: Id; score: number; should_refuse: boolean; right: boolean }[];
}
export interface TestQuestions { questions: TestQuestion[]; next_cursor: string | null; waiting: number; accepted: number; retired: number; out_of_reach: number }
export interface TestQuestion {
  question_id: string; body_sha256: string; text: string; type: string; origin: string; as_of: string | null; asker_groups: string[];
  expected: string;                                       // the answer key in words, such as "18 weeks" or "Decline to answer"
  evidence: { document_id: Id; title: string; version: string; quote: string; found: boolean }[];
  state: "waiting" | "accepted" | "retired"; decided_by: string | null; decided_at: string | null; reason: string | null;
}
export interface GateSettings { mode: "improve" | "no_worse"; margin_bp: number; critical_groups: { group: string; margin_bp: number }[]; min_units: number;
  latency_budget_ms: number; latency_margin_bp: number; cost_budget_nano_per_answer: number }
export interface NewRun { kind: "comparison" | "single"; candidate: string | null; test_set: string; max_units?: number; gate?: Partial<GateSettings> }  // the live release is always the other side
export interface RunEstimate { questions: number; answers: number; units: number; highest_cost_nano: number | null; budget_left_nano: number | null; allowed: boolean; reason: string | null; gate: GateSettings }
export interface RunRow {
  run_id: Id; kind: string; state: "queued" | "running" | "complete" | "incomplete" | "failed"; live: ReleaseRef | null; candidate: ReleaseRef | null;
  decision: "promote" | "roll_back" | "hold" | "inconclusive" | null; stage: "comparison" | "canary" | null; test_set: string; units: number; max_units: number | null;
  change: number | null; lower: number | null; upper: number | null;     // primary metric, all questions
  worst_group: { label: string; change: number } | null;
  reasons: { code: string; met: boolean; value?: number | string | null; line?: number | null; group?: string }[];   // the newest decision's, as in gate_reason
  started_at: string; finished_at: string | null; cost_nano: number; data: "measured" | "fixture";
}

// Models and spending ---------------------------------------------------------
// GET /organisations/{org}/models -> { connections: { job, provider, model, hosted, pinned }[], local_models_only: boolean }
