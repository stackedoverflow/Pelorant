// The platform and gateway as the screens see them, from recorded examples. Used by the
// development server and the browser tests; a built site holds none of this.
import { readFileSync } from "node:fs";
import type { AnswerRow, Release, RunRow, TraceComparison } from "../../../contracts/api";
import type { Me } from "../../src/lib/record";
import type { Report } from "../../src/lib/types";
import { type Scenario, trace } from "./trace.ts";

export interface Reply {
  status: number;
  body?: unknown;
  events?: [string, Record<string, unknown>][];
  headers?: Record<string, string>;
}

const ORG = "org-halden";
const RUNS = ["ready", "rejected", "rolled_back", "inconclusive", "running", "not_calibrated", "stopped"];
const SCENARIOS: Scenario[] = [
  "answered",
  "refused",
  "cutoff",
  "removed",
  "cached",
  "degraded",
  "missing",
  "purged",
  "long",
  "one",
  "many",
];

const actions = { "question.ask": "yes" };
export const ME: Me = {
  user: { user_id: "user-1", name: "Priya Shah", email: "priya@halden.example", platform_admin: false },
  organisation: { org_id: ORG, slug: "halden", name: "Halden Rail" },
  roles: [],
  actions: {},
  domains: [
    { domain_id: "domain-hr", slug: "hr", name: "HR policy", roles: ["domain_owner"], actions },
    { domain_id: "domain-safety", slug: "safety", name: "Safety rules", roles: ["member"], actions },
  ],
};

const read = (name: string): unknown =>
  JSON.parse(readFileSync(new URL(`../report/${name}.json`, import.meta.url), "utf8"));
const report = (name: string) => read(name) as Report;

function wording(traceId: string): string | undefined {
  for (const name of RUNS) {
    const questions = read(`${name}-questions`) as {
      items: { question: string; live?: { trace_id: string }; candidate?: { trace_id: string } }[];
    };
    const found = questions.items.find((q) => [q.live?.trace_id, q.candidate?.trace_id].includes(traceId));
    if (found) return found.question;
  }
  return undefined;
}

function row(name: string): RunRow {
  const r = report(name);
  const all = r.rows.find((x) => x.group === "all");
  const last = r.decision?.looks.at(-1);
  const groups = r.rows.filter((x) => x.critical && x.change !== null);
  const worst = groups.sort((a, b) => (a.change ?? 0) - (b.change ?? 0))[0];
  return {
    run_id: name,
    kind: "release",
    state: name === "running" ? "running" : name === "stopped" ? "incomplete" : "complete",
    live: { release_id: "rel-12", number: 12 },
    candidate: { release_id: "rel-13", number: 13 },
    decision: name === "running" || name === "stopped" ? null : (r.decision?.decision ?? null),
    stage: name === "rolled_back" ? "canary" : "comparison",
    test_set: name === "rolled_back" ? "Live questions" : "HR policy release test",
    units: last?.units ?? 0,
    max_units: r.config?.max_units ?? null,
    change: all?.change ?? null,
    lower: all?.lower ?? null,
    upper: all?.upper ?? null,
    worst_group: worst ? { label: worst.label, change: worst.change ?? 0 } : null,
    started_at: r.run.started_at ?? "2026-12-25T08:10:00Z",
    finished_at: r.run.finished_at ?? null,
    cost_nano: 0,
    data: "fixture",
  };
}

const answerRow = (s: Scenario): AnswerRow => {
  const t = trace(`t-${s}`, s);
  return {
    trace_id: `t-${s}`,
    started_at: "2026-12-24T14:02:11Z",
    question:
      s === "answered"
        ? "my nan passed away. whats the bereavement leave for a grandparent"
        : `An example question (${s})`,
    lead: t.answer?.split("\n")[0]?.replaceAll("*", "") ?? null,
    outcome: t.record.outcome as AnswerRow["outcome"],
    kind: "live",
    role: "live",
    release: { release_id: "rel-13", number: 13 },
    asked_by: "Priya Shah",
    degraded: s === "degraded",
    complete: s !== "missing",
    total_us: Number(t.record.total_us),
    first_token_us: null,
    cost_nano: Number(t.record.cost_nano),
    slowest_stage: "generate",
    sources: 6,
    claims: 3,
    claims_failed: 0,
    best_score: null,
    cached: s === "cached",
  };
};

const release: Release = {
  release_id: "rel-13",
  number: 13,
  note: "Keeps more passages after reranking",
  state: "live",
  created_at: "2026-12-24T09:00:00Z",
  created_by: "Priya Shah",
  documents: 214,
  passages: 3180,
  live_since: "2026-12-24T11:00:00Z",
  live_until: null,
  gated: "passed",
  job_id: null,
  config_id: "config-13",
  index_id: "index-13",
  manifest: {},
  prompt: {
    prompt_id: "answer-v3",
    body: "Answer only from the passages. If they don't answer the question, reply NOT_IN_SOURCES.",
  },
  warnings: ["threshold_not_tuned"],
  providers: [
    { job: "answer", provider: "stub", model: "stub-answer", hosted: true },
    { job: "rerank", provider: "local", model: "ms-marco-MiniLM-L6-v2", hosted: false },
  ],
};

const comparison = (a: Scenario, b: Scenario): TraceComparison => {
  const [one, two] = [trace(`t-${a}`, a), trace(`t-${b}`, b)];
  const names = ["release", "access_filter", "dense", "rerank", "pack", "refusal", "generate"];
  const journeys = (t: typeof one, chunk: string) => {
    const p = (
      t.record.passages as {
        chunk_id: string;
        dense_rank: number | null;
        keyword_rank: number | null;
        fused_rank: number | null;
        rerank_rank: number | null;
        prompt_position: number | null;
        fate: string;
      }[]
    ).find((x) => x.chunk_id === chunk);
    return p
      ? {
          dense: p.dense_rank,
          keyword: p.keyword_rank,
          fused: p.fused_rank,
          reranked: p.rerank_rank,
          prompt: p.prompt_position,
          fate: p.fate,
        }
      : null;
  };
  return {
    a: answerRow(a),
    b: answerRow(b),
    same_question: true,
    first_difference: {
      stage: "refusal",
      sentence: "They first differ at the refusal check: the first answered, the second refused.",
    },
    stages: names.map((stage) => ({
      stage,
      a:
        stage === "refusal" ? "answer, 0.940 against 0.400" : stage === "generate" ? "wrote 64 tokens" : "ok",
      b: stage === "refusal" ? "refuse, 0.310 against 0.400" : stage === "generate" ? "skipped" : "ok",
      same: stage !== "refusal" && stage !== "generate",
      a_us: 12000,
      b_us: stage === "generate" ? null : 11000,
    })),
    passages: ["chunk-0", "chunk-1", "chunk-2"].map((chunk_id) => ({
      chunk_id,
      title: one.passages[chunk_id]?.title ?? null,
      a: journeys(one, chunk_id),
      b: journeys(two, chunk_id),
    })),
    settings: [{ path: "refusal_threshold", before: "0.400", after: "0.450" }],
  };
};

const sources = [
  {
    passage: 1,
    document_id: "doc-0",
    title: "Bereavement leave",
    version: "3",
    page: 2,
    text: "A grandparent counts as a close relative. The entitlement is three days of paid leave, taken within a month of the death.",
  },
  {
    passage: 2,
    document_id: "doc-7",
    title: "Time off for dependants",
    version: "1",
    page: 4,
    text: "Tell your manager before the first day where you can. Contractors follow their agency's terms.",
  },
];
const ANSWER =
  "Three days of paid leave for a grandparent\n\nThey must be taken within a month. Tell your manager before the first day where you can.";

function events(question: string): [string, Record<string, unknown>][] {
  const q = question.toLowerCase();
  const kind = ["refuse", "cut", "withdraw", "cached", "degraded", "fail", "drop"].find((k) => q.includes(k));
  const id =
    {
      refuse: "t-refused",
      cut: "t-cutoff",
      withdraw: "t-removed",
      cached: "t-cached",
      degraded: "t-degraded",
      fail: "t-missing",
      drop: "t-cutoff",
    }[kind ?? ""] ?? "t-answered";
  let seq = 0;
  const e = (name: string, data: Record<string, unknown>): [string, Record<string, unknown>] => [
    name,
    { seq: ++seq, ...data },
  ];
  const out = [
    e("accepted", {
      trace_id: id,
      session_id: "session-1",
      release: { id: "rel-13", display: "Release 13" },
      role: "live",
    }),
    e("stage", { name: "rerank", status: "ok", ms: 182 }),
    e("sources", { passages: sources }),
  ];
  const cite = (text: string, passages: number[], check = "not_checked") => {
    const start = [...ANSWER.slice(0, ANSWER.indexOf(text))].length;
    return e("citation", { start, end: start + text.length, passages, check });
  };
  if (kind !== "refuse") {
    const all = kind === "cut" || kind === "drop" ? ANSWER.slice(0, 72) : ANSWER;
    for (const piece of all.match(/.{1,9}/gs) ?? []) out.push(e("delta", { text: piece }));
    out.push(cite("Three days of paid leave for a grandparent", [1]));
    if (all === ANSWER)
      out.push(
        cite("They must be taken within a month.", [1]),
        cite("Tell your manager before the first day where you can.", [2], "unsupported"),
      );
  }
  if (kind === "drop") return out;
  if (kind === "fail")
    return [
      ...out.slice(0, 2),
      e("error", {
        code: "models_unavailable",
        message: "A model service did not respond. Try again shortly.",
        trace_id: id,
      }),
    ];
  const why = {
    refuse: [{ code: "refused_low_score", values: { score: 310000, line: 400000 } }],
    cut: [{ code: "stopped_early", values: { reason: "length" } }],
    withdraw: [{ code: "access_removed", values: {} }],
    cached: [{ code: "cached", values: { at: "13:58 UTC" } }],
    degraded: [{ code: "degraded", values: { stage: "rerank", instead: "the search order" } }],
  }[kind ?? ""] ?? [{ code: "answered", values: { cited: 2, packed: 2 } }];
  const outcome =
    { refuse: "refused", cut: "incomplete", withdraw: "access_removed" }[kind ?? ""] ?? "answered";
  out.push(
    e("done", {
      outcome,
      degraded: kind === "degraded",
      why,
      cached: kind === "cached",
      usage: {
        input_tokens: 1980,
        output_tokens: 64,
        cost_nano: kind === "cached" ? 0 : 92000,
        estimated: kind === "cut",
      },
      timing: { total_ms: kind === "cached" ? 6 : 1158, first_token_ms: 340 },
    }),
  );
  return out;
}

const error = (status: number, code: string, message: string): Reply => ({
  status,
  body: { error: { code, message } },
});
const session = (): Reply => ({
  status: 200,
  body: {
    access_token: "fixture-access",
    gateway_token: "fixture-gateway",
    expires_at: new Date(Date.now() + 900_000).toISOString(),
  },
});

export function server(options: { signedIn?: boolean } = {}) {
  let signedIn = options.signedIn ?? false;
  return (method: string, address: string, payload: string | null): Reply => {
    const url = new URL(address, "http://fixtures");
    const path = url.pathname;
    if (path === "/v1/ask") {
      const { question } = JSON.parse(payload ?? "{}") as { question: string };
      if (question.toLowerCase().includes("limit"))
        return {
          ...error(429, "rate_limited", "Too many requests just now. Wait a moment and ask again."),
          headers: { "retry-after": "20" },
        };
      return { status: 200, events: events(question) };
    }
    if (path === "/api/session" && method === "POST") {
      const { password } = JSON.parse(payload ?? "{}") as { password: string };
      if (password === "wrong") return error(401, "bad_credentials", "The email or password is wrong.");
      signedIn = true;
      return session();
    }
    if (path === "/api/session" && method === "DELETE") {
      signedIn = false;
      return { status: 204 };
    }
    if (path === "/api/session/refresh")
      return signedIn ? session() : error(401, "unauthorised", "Sign in again.");
    if (!signedIn) return error(401, "unauthorised", "You are not signed in. Sign in again.");
    if (path === "/api/me") return { status: 200, body: ME };
    const missing = error(404, "not_found", "There is nothing here by that name. Check the address.");
    const rest = path.match(/^\/api\/organisations\/org-halden\/domains\/(domain-hr|domain-safety)\/(.*)$/);
    if (!rest) return missing;
    const empty = rest[1] === "domain-safety";
    const [what, id, sub] = (rest[2] ?? "").split("/");
    if (what === "runs") {
      if (!id) return { status: 200, body: empty ? [] : RUNS.map(row) };
      if (id === "queued" && !empty) return error(409, "no_report", "This run has no report yet.");
      if (empty || !RUNS.includes(id)) return missing;
      return { status: 200, body: read(sub === "questions" ? `${id}-questions` : id) };
    }
    if (what === "answers")
      return {
        status: 200,
        body: {
          items: empty ? [] : SCENARIOS.map(answerRow),
          next_cursor: null,
          searched: null,
          total: empty ? 0 : SCENARIOS.length,
        },
      };
    if (what === "traces" && id) {
      const s = id.replace(/^t-/, "") as Scenario;
      if (empty) return missing;
      if (sub === "compare") {
        const other = (url.searchParams.get("with") ?? "").replace(/^t-/, "") as Scenario;
        return SCENARIOS.includes(s) && SCENARIOS.includes(other)
          ? { status: 200, body: comparison(s, other) }
          : missing;
      }
      // An example report's questions lead to an example trace that carries the same words.
      const asked = id.startsWith("fixture-") ? wording(id) : undefined;
      if (asked) return { status: 200, body: { ...trace(id, "answered"), question: asked } };
      if (!SCENARIOS.includes(s)) return missing;
      return { status: 200, body: sub === "export" ? trace(id, s).record : trace(id, s) };
    }
    if (what === "releases" && id && !empty)
      return {
        status: 200,
        body:
          sub === "changes"
            ? [
                { path: "reranker.keep", before: "6", after: "8" },
                { path: "token_budget", before: "1600", after: "2400" },
              ]
            : release,
      };
    return missing;
  };
}

export const frame = ([name, data]: [string, Record<string, unknown>]) =>
  `event: ${name}\ndata: ${JSON.stringify(data)}\n\n`;
