// The documents, releases, answers, analytics and test sets as api.d.ts shapes them. Made up, for
// the screens: nothing here was measured.
import { readFileSync } from "node:fs";
import type {
  Analytics,
  Change,
  Deletion,
  DocumentDetail,
  DocumentRow,
  DomainOverview,
  Draft,
  Job,
  Measured,
  ParsedView,
  ReleaseRow,
  TestSet,
  Traffic,
} from "../../../contracts/api";

type Kind = ParsedView["blocks"][number]["kind"];
const drawn = JSON.parse(readFileSync(new URL("page1.json", import.meta.url), "utf8")) as {
  kind: Kind;
  text: string;
  box: [number, number, number, number, number];
}[];
export const picture = () => readFileSync(new URL("page1.png", import.meta.url));

const groups = [
  { group_id: "g-all", name: "all-staff" },
  { group_id: "g-managers", name: "managers" },
  { group_id: "g-hr", name: "hr-team" },
];
export const GROUPS = groups.map((g) => ({ ...g, members: [] }));

const document = (
  id: string,
  title: string,
  state: DocumentRow["state"],
  problems: number,
  extra: Partial<DocumentRow> = {},
): DocumentRow => ({
  document_id: id,
  external_id: `${id}.pdf`,
  title,
  state,
  current_version: state === "ready" ? "3" : null,
  versions: 1,
  pages: state === "ready" ? 1 : null,
  words: state === "ready" ? 1240 : null,
  problems,
  access_groups: [groups[0] as (typeof groups)[number]],
  updated_at: "2026-12-24T09:15:00Z",
  in_live_release: state === "ready",
  ...extra,
});

/** The parsed text of the drawn page, with the table's last row read short and one paragraph in no passage. */
function parsed(): ParsedView {
  const chars: string[] = [];
  const blocks: ParsedView["blocks"] = [];
  for (const b of drawn) {
    if (chars.length) chars.push("\n", "\n");
    const start = chars.length;
    chars.push(...Array.from(b.text));
    blocks.push({ kind: b.kind, start, end: chars.length, page: 1, box: b.box });
  }
  const span = (from: number, to: number) => ({
    start: (blocks[from] as { start: number }).start,
    end: (blocks[to] as { end: number }).end,
  });
  const chunk = (ordinal: number, from: number, to: number) => ({
    chunk_id: `chunk-${ordinal}`,
    ordinal,
    spans: [span(from, to)],
    page: 1,
    tokens: 90,
    context: "Expense policy",
  });
  const text = chars.join("");
  return {
    document_id: "doc-expenses",
    title: "Expense policy",
    version: "3",
    parser: "example:2",
    text,
    pages: [{ page: 1, start: 0, end: chars.length, width: 794, height: 1123, words: 150 }],
    blocks,
    // The last paragraph is in no passage.
    chunks: [chunk(0, 0, 4), chunk(1, 5, 6), chunk(2, 7, blocks.length - 2)],
    problems: [
      {
        code: "broken_table",
        page: 1,
        span: span(5, 5),
        detail: "The last row has fewer cells than the header.",
      },
      {
        code: "text_lost_in_chunks",
        page: 1,
        span: span(blocks.length - 1, blocks.length - 1),
        detail: "One paragraph is in no passage.",
      },
    ],
    checks: { other_parser: "plain", words_here: 148, words_there: 150, shared_bp: 9800 },
  };
}

const release = (
  number: number,
  state: ReleaseRow["state"],
  extra: Partial<ReleaseRow> = {},
): ReleaseRow => ({
  release_id: `rel-${number}`,
  number,
  note: number === 14 ? "New expense policy" : number === 13 ? "Keep ten passages" : "Quarterly refresh",
  state,
  created_at: `2026-12-${number + 8}T09:00:00Z`,
  created_by: "Priya Shah",
  documents: 42,
  passages: 1210,
  live_since: null,
  live_until: null,
  gated: null,
  job_id: null,
  ...extra,
});

export function releaseRows(): ReleaseRow[] {
  return [
    release(14, "building", { job_id: "job-build", passages: null }),
    release(13, "ready"),
    release(12, "live", { live_since: "2026-12-20T11:00:00Z", gated: "without_gate" }),
    release(11, "retired", {
      live_since: "2026-12-02T11:00:00Z",
      live_until: "2026-12-20T11:00:00Z",
      gated: "passed",
    }),
  ];
}

export function traffic(): Traffic {
  const change = (
    id: number,
    at: string,
    to: number,
    from: number | null,
    gated: ReleaseRow["gated"],
    reason: string | null,
  ) => ({
    change_id: `c-${id}`,
    at,
    actor: "Priya Shah",
    change: "promote",
    from: from === null ? null : { release_id: `rel-${from}`, number: from },
    to: { release_id: `rel-${to}`, number: to },
    gated,
    reason,
  });
  return {
    live: releaseRows()[2] as ReleaseRow,
    candidate: null,
    share_bp: 0,
    history: [
      change(3, "2026-12-20T11:00:00Z", 12, 11, "without_gate", "The leave rules changed by law on Monday."),
      change(2, "2026-12-02T11:00:00Z", 11, 10, "passed", null),
      change(1, "2026-11-05T11:00:00Z", 10, null, "first_release", null),
    ],
  };
}

export const CHANGES: Change[] = [
  {
    path: "documents",
    before: "2",
    after: null,
    document: { document_id: "doc-expenses", title: "Expense policy", version: "2" },
  },
  {
    path: "documents",
    before: null,
    after: "3",
    document: { document_id: "doc-expenses", title: "Expense policy", version: "3" },
  },
  {
    path: "documents",
    before: null,
    after: "1",
    document: { document_id: "doc-remote", title: "Remote working", version: "1" },
  },
  { path: "reranker.keep", before: "8", after: "10" },
  { path: "refusal_threshold", before: "-100000000", after: "300000" },
];

export const draft: Draft = {
  live: { release_id: "rel-12", number: 12 },
  changes: CHANGES,
  documents: 43,
  not_ready: [{ document_id: "doc-scan", title: "Scanned depot rules", state: "failed" }],
  settings: [
    { path: "reranker.keep", value: 10, origin: "domain", low: 1, high: 100 },
    { path: "reranker.degraded_policy", value: "refuse", origin: "built_in", choices: ["answer", "refuse"] },
    { path: "token_budget", value: 2400, origin: "platform", low: 100, high: 100000 },
    {
      path: "refusal_threshold",
      value: -100_000_000,
      origin: "built_in",
      low: -100_000_000,
      high: 100_000_000,
    },
  ],
  to_embed: { passages: 37, tokens: 8100, highest_cost_nano: 810000 },
};

export function documentRows(): DocumentRow[] {
  return [
    document("doc-new", "Travel rules", "parsing", 0),
    document("doc-expenses", "Expense policy", "ready", 2, { versions: 2 }),
    document("doc-scan", "Scanned depot rules", "failed", 1),
    document(
      "doc-salary",
      "Salary bands and how they are reviewed each year by the pay committee",
      "ready",
      0,
      {
        access_groups: [groups[1] as (typeof groups)[number], groups[2] as (typeof groups)[number]],
      },
    ),
  ];
}

export function detail(id: string): DocumentDetail | null {
  const row = documentRows().find((d) => d.document_id === id);
  if (!row) return null;
  const version = (name: string) => ({
    version: name,
    content_sha256: "0".repeat(64),
    media_type: "application/pdf",
    bytes: 48_000,
    effective_from: "2026-04-01",
    effective_to: null,
    created_at: "2026-12-24T09:15:00Z",
    state: row.state,
    error: row.state === "failed" ? "parse_timeout" : null,
    releases: [],
    cited_30d: 14,
    retrieved_30d: 61,
  });
  return { ...row, history: row.versions > 1 ? [version("3"), version("2")] : [version("3")] };
}

export const view = parsed;

export const deletion = (done: boolean): Deletion => ({
  deletion_id: "del-1",
  document_id: "doc-expenses",
  version: null,
  reason: "Replaced by the finance handbook",
  requested_at: "2026-12-25T10:00:00Z",
  purged_at: done ? "2026-12-25T10:00:04Z" : null,
  removed: done
    ? {
        files: 2,
        passages: 3,
        vectors: 3,
        stored_embeddings: 3,
        traces_scrubbed: 14,
        test_questions: 5,
        test_set_copies: 2,
      }
    : null,
});

export const jobs: Job[] = [
  {
    job_id: "job-parse",
    kind: "document.parse",
    state: "running",
    subject_id: "doc-new",
    progress: { done: 0, total: 1, stage: "parse" },
    attempts: 1,
    error: null,
    created_at: "2026-12-25T09:59:00Z",
    finished_at: null,
  },
  {
    job_id: "job-build",
    kind: "index.build",
    state: "running",
    subject_id: "idx-14",
    progress: { done: 640, total: 1210, stage: "embed" },
    attempts: 1,
    error: null,
    created_at: "2026-12-25T09:59:00Z",
    finished_at: null,
  },
];

export function overview(): DomainOverview[] {
  const week = (questions: number, refused: number, failed: number) => ({
    questions,
    answered: questions - refused - failed,
    refused,
    incomplete: 0,
    failed,
    incomplete_traces: failed ? 2 : 0,
  });
  return [
    {
      domain_id: "domain-hr",
      slug: "hr",
      name: "HR policy",
      live: { release_id: "rel-12", number: 12 },
      documents: 42,
      documents_with_problems: 2,
      last_7_days: week(318, 41, 9),
      needs: [
        { code: "failures_rising", count: 9, subject: null },
        { code: "documents_failed", count: 1, subject: null },
        { code: "release_ready_to_promote", count: null, subject: "13" },
        { code: "not_gated", count: null, subject: "12" },
        { code: "index_building", count: null, subject: "14" },
      ],
    },
    {
      domain_id: "domain-safety",
      slug: "safety",
      name: "Safety rules",
      live: { release_id: "rel-3", number: 3 },
      documents: 11,
      documents_with_problems: 0,
      last_7_days: week(57, 3, 0),
      needs: [],
    },
  ];
}

export function analytics(metric: string, empty: boolean): Analytics {
  const unit = metric.startsWith("time.")
    ? "ms"
    : metric.startsWith("tokens.")
      ? "tokens"
      : metric === "cost.answer"
        ? "nano_dollars"
        : metric === "traffic.questions"
          ? "count"
          : metric === "score.best"
            ? "score"
            : "share";
  const none = empty || metric === "check.unclear";
  const values = (k: number): Record<string, number | null> => {
    if (unit === "share") return { share: none ? null : 0.08 + 0.02 * (k % 4) };
    if (unit === "count") return { sum: none ? null : 30 + 7 * (k % 5) };
    if (unit === "nano_dollars") return { mean: 41_000 + 900 * k, p50: 39_000, p95: 88_000, sum: 9_000_000 };
    const base = unit === "score" ? 620_000 : unit === "tokens" ? 1800 : 640;
    return { p50: none ? null : base + 20 * (k % 5), p95: none ? null : base * 2.4 + 60 * (k % 3) };
  };
  const measured = (k: number, samples: number, stage: string | null): Measured => ({
    stage,
    values: values(k),
    samples: none ? 0 : samples,
    missing: 0,
    reason: none ? (metric === "check.unclear" ? "no check has run" : "no answers in this period") : null,
    estimated: unit === "nano_dollars" && !none ? 3 : 0,
    trace_ids: none ? [] : ["t-answered", "t-refused"],
    behind: none ? 0 : samples,
  });
  const stages = metric === "time.stage" ? ["generate", "rerank", "dense"] : [null];
  return {
    metric,
    unit,
    better: "lower",
    from: "2026-11-26T00:00:00Z",
    to: "2026-12-26T00:00:00Z",
    total: stages.map((s, i) => {
      const row = measured(i, 318, s);
      return s ? { ...row, values: { p50: 620 / (i * i * 3 + 1), p95: 1400 / (i * i * 3 + 1) } } : row;
    }),
    points: Array.from({ length: 30 }, (_, day) => ({
      start: new Date(Date.UTC(2026, 10, 26 + day)).toISOString(),
      // A quiet weekend has no answers, and the line shows the gap.
      rows: day % 7 > 4 ? [] : stages.map((s) => measured(day, day === 9 ? 1 : 14, s)),
    })),
    releases: empty ? [] : [{ release_id: "rel-12", number: 12, live_from: "2026-12-20T11:00:00Z" }],
    histogram:
      unit === "ms" || unit === "nano_dollars"
        ? {
            bars: [200, 500, 1000, 2000, 5000].map((upper, i) => ({
              lower: [0, 200, 500, 1000, 2000][i] as number,
              upper,
              count: none ? 0 : ([4, 96, 170, 44, 4][i] as number),
              trace_ids: none ? [] : ["t-answered"],
            })),
          }
        : null,
    read: 318,
    matched: 318,
  };
}

export const testSets: TestSet[] = [
  {
    name: "HR policy release test",
    set: "sealed",
    version: "a".repeat(64),
    questions: 1180,
    units: 1100,
    accepted: 1180,
    evidence_not_found: 0,
    groups: [
      { key: "lookup", questions: 700 },
      { key: "numeric", questions: 480 },
    ],
    sealed_looks: 3,
  },
  {
    name: "Past mistakes",
    set: "regression",
    version: "b".repeat(64),
    questions: 24,
    units: 24,
    accepted: 24,
    evidence_not_found: 2,
    groups: [{ key: "access_restricted", questions: 24 }],
    sealed_looks: 0,
  },
  {
    name: "HR tuning questions",
    set: "dev",
    version: "8a6534afcd4e5175c130d017ee5c49ee993e1fdb0eac67bf4d6bad9a9cf11356",
    questions: 900,
    units: 870,
    accepted: 312,
    evidence_not_found: 1,
    groups: [
      { key: "lookup", questions: 600 },
      { key: "unanswerable", questions: 300 },
    ],
    sealed_looks: 0,
  },
];
