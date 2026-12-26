// The platform and gateway as the screens see them, from recorded examples. Used by the
// development server and the browser tests; a built site holds none of this.
import { readFileSync } from "node:fs";
import type { AnswerRow, Release, RunRow, TraceComparison } from "../../../contracts/api";
import type { Me, TraceRecord } from "../../src/lib/record";
import type { Report } from "../../src/lib/types";
import { ALONE, type AloneRun, alone, aloneRow, refusalLine } from "./alone.ts";
import { LEAVE, leaveView, questionBank } from "./review.ts";
import { type Scenario, trace } from "./trace.ts";
import * as work from "./work.ts";

export interface Reply {
  status: number;
  body?: unknown;
  events?: [string, Record<string, unknown>][];
  headers?: Record<string, string>;
  /** A picture, sent as it is. */
  png?: Buffer;
}

const ORG = "org-halden";
const RUNS = ["ready", "rejected", "rolled_back", "inconclusive", "running", "not_calibrated", "stopped"];
const SCENARIOS: Scenario[] = [
  "answered",
  "previous",
  "strict",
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
// Traces that open by address and aren't in the list of answers.
const TRACED: Scenario[] = [...SCENARIOS, "earlier", "worked"];

const GATE = {
  mode: "improve",
  margin_bp: 500,
  critical_groups: [
    { group: "unanswerable", margin_bp: 500 },
    { group: "access_restricted", margin_bp: 500 },
  ],
  min_units: 100,
  latency_budget_ms: 10_000,
  latency_margin_bp: 500,
  cost_budget_nano_per_answer: 2_000_000,
};

export type Role = "domain_owner" | "reviewer" | "member";
// The contract's own table says what a role may do, so the examples can't drift from it.
const MATRIX = (
  JSON.parse(readFileSync(new URL("../../../contracts/permissions.json", import.meta.url), "utf8")) as {
    actions: Record<string, Record<Role, string>>;
  }
).actions;
const actionsOf = (role: Role) =>
  Object.fromEntries(
    Object.entries(MATRIX)
      .filter(([, by]) => by[role] !== "no")
      .map(([action, by]) => [action, by[role]]),
  );

export const ME: Me = {
  user: { user_id: "user-1", name: "Priya Shah", email: "priya@halden.example", platform_admin: false },
  organisation: { org_id: ORG, slug: "halden", name: "Halden Rail" },
  roles: [],
  actions: {},
  domains: [
    {
      domain_id: "domain-hr",
      slug: "hr",
      name: "HR policy",
      roles: ["domain_owner"],
      actions: actionsOf("domain_owner"),
    },
    {
      domain_id: "domain-safety",
      slug: "safety",
      name: "Safety rules",
      roles: ["member"],
      actions: actionsOf("member"),
    },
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

function row(name: string, data: RunRow["data"]): RunRow {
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
    reasons: r.decision?.reasons ?? [],
    started_at: r.run.started_at ?? "2026-12-25T08:10:00Z",
    finished_at: r.run.finished_at ?? null,
    cost_nano: 0,
    data,
  };
}

const answerRow = (s: Scenario): AnswerRow => {
  const t = trace(`t-${s}`, s);
  const record = t.record as unknown as TraceRecord;
  const slowest = [...record.stages].sort((a, b) => b.duration_us - a.duration_us)[0];
  return {
    trace_id: record.trace_id,
    started_at: record.started_at,
    question: t.question,
    lead: t.answer?.split("\n")[0]?.replaceAll("*", "") ?? null,
    outcome: record.outcome as AnswerRow["outcome"],
    kind: record.kind,
    role: record.role as AnswerRow["role"],
    release: t.release && { release_id: t.release.release_id, number: t.release.number },
    asked_by: t.asked_by,
    degraded: record.degraded.length > 0,
    complete: record.complete,
    total_us: record.total_us,
    first_token_us: record.first_token_us,
    cost_nano: record.cost_nano,
    slowest_stage: slowest?.name ?? null,
    sources: record.passages.filter((p) => p.prompt_position !== null).length,
    claims: record.claims.length,
    claims_failed: record.claims.filter((c) => c.checks.some((k) => k.result === "fail")).length,
    best_score: Math.max(0, ...record.passages.map((p) => p.rerank_score ?? 0)) || null,
    cached: Boolean(record.cached_from),
    text_purged: Boolean(record.amended?.length),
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

const keepOf = (record: TraceRecord) => {
  const keep = record.stages.find((s) => s.name === "pack")?.settings?.keep;
  return typeof keep === "number" ? keep : null;
};

const comparison = (a: Scenario, b: Scenario): TraceComparison => {
  const [one, two] = [trace(`t-${a}`, a), trace(`t-${b}`, b)];
  const [x, y] = [one, two].map((t) => t.record as unknown as TraceRecord) as [TraceRecord, TraceRecord];
  const at = (r: TraceRecord, chunk: string) => r.passages.find((p) => p.chunk_id === chunk);
  const journey = (r: TraceRecord, chunk: string) => {
    const p = at(r, chunk);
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
  // The sentences and shapes of reads/compare.py, for the steps these examples can differ at.
  const stage = (r: TraceRecord, name: string) => r.stages.find((s) => s.name === name);
  const status = (r: TraceRecord, name: string) => stage(r, name)?.status ?? "missing";
  const ranks = (r: TraceRecord, ...fields: ("rerank_rank" | "rerank_score" | "prompt_position")[]) =>
    JSON.stringify(
      r.passages
        .filter((p) => fields.some((f) => p[f] !== null))
        .map((p) => [p.chunk_id, ...fields.map((f) => p[f])])
        .sort(),
    );
  const refused = (r: TraceRecord) => r.decisions.find((d) => d.code === "answer_or_refuse");
  const said = (r: TraceRecord) => {
    const d = refused(r);
    return d
      ? `said ${d.result} with a score of ${(d.value ?? 0) / 1e6} against ${(d.line ?? 0) / 1e6}`
      : "was not reached";
  };
  const chunks = [...new Set([...x.passages, ...y.passages].map((p) => p.chunk_id))];
  const steps: [string, string | false][] = [
    ["date", x.as_of !== y.as_of && `They were asked as of different dates: ${x.as_of} and ${y.as_of}.`],
    [
      "release",
      x.used.release_id !== y.used.release_id &&
        `Different releases answered: release ${one.release?.number} and release ${two.release?.number}.`,
    ],
    [
      "reranking",
      ranks(x, "rerank_rank", "rerank_score") !== ranks(y, "rerank_rank", "rerank_score") &&
        "Reranking scored or ordered the passages differently.",
    ],
    [
      "packing",
      ranks(x, "prompt_position") !== ranks(y, "prompt_position") && "Different passages reached the prompt.",
    ],
    [
      "refusal check",
      said(x) !== said(y) && `The refusal check ${said(x)} in the first and ${said(y)} in the second.`,
    ],
    ["answer", x.outcome !== y.outcome && `The outcomes differ: ${x.outcome} and ${y.outcome}.`],
  ];
  const first = steps.find(([, sentence]) => sentence);
  const names = [...new Set([...x.stages, ...y.stages].map((s) => s.name))];
  return {
    a: answerRow(a),
    b: answerRow(b),
    same_question: one.question === two.question,
    first_difference: first ? { stage: first[0], sentence: first[1] as string } : null,
    stages: names.map((name) => ({
      stage: name,
      a: status(x, name),
      b: status(y, name),
      same: status(x, name) === status(y, name) && !(name === "generate" && one.answer !== two.answer),
      a_us: stage(x, name)?.duration_us ?? null,
      b_us: stage(y, name)?.duration_us ?? null,
    })),
    keep: { a: keepOf(x), b: keepOf(y) },
    passages: chunks.map((chunk_id) => ({
      chunk_id,
      title: one.passages[chunk_id]?.title ?? two.passages[chunk_id]?.title ?? null,
      a: journey(x, chunk_id),
      b: journey(y, chunk_id),
    })),
    settings: [
      ...(x.used.threshold === y.used.threshold
        ? []
        : [
            {
              path: "refusal_threshold",
              before: String(x.used.threshold / 1e6),
              after: String(y.used.threshold / 1e6),
            },
          ]),
      ...(x.used.release_id === y.used.release_id
        ? []
        : [{ path: "reranker.model", before: "ms-marco-TinyBERT-L2-v2", after: "ms-marco-MiniLM-L6-v2" }]),
    ],
  };
};

/** What the stream sends is what the trace of the same answer holds. */
function sourcesOf(s: Scenario) {
  const t = trace(`t-${s}`, s);
  return (t.record as unknown as TraceRecord).passages
    .filter((p) => p.prompt_position !== null)
    .sort((p, q) => (p.prompt_position ?? 0) - (q.prompt_position ?? 0))
    .map((p) => ({
      passage: p.prompt_position as number,
      chunk_id: p.chunk_id,
      document_id: p.document_id,
      title: t.passages[p.chunk_id]?.title ?? "",
      version: p.version,
      page: p.page ?? null,
      text: t.passages[p.chunk_id]?.text ?? "",
    }));
}

function events(question: string): [string, Record<string, unknown>][] {
  const q = question.toLowerCase();
  const kind = ["refuse", "cut", "withdraw", "cached", "degraded", "fail", "drop", "mismatch"].find((k) =>
    q.includes(k),
  );
  const scenario =
    (
      {
        refuse: "refused",
        cut: "cutoff",
        withdraw: "removed",
        cached: "cached",
        degraded: "degraded",
        fail: "missing",
        drop: "cutoff",
        mismatch: "one",
      } as Record<string, Scenario>
    )[kind ?? ""] ?? "answered";
  const id = `t-${scenario}`;
  // A withdrawn answer had streamed like any other before its source went.
  const view = trace(id, scenario === "removed" ? "answered" : scenario);
  const sources = sourcesOf(scenario === "removed" ? "answered" : scenario);
  const record = view.record as unknown as TraceRecord;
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
  const full = view.answer ?? "";
  const answer = kind === "drop" ? full.slice(0, 72) : full;
  for (const piece of answer.match(/.{1,9}/gs) ?? []) out.push(e("delta", { text: piece }));
  for (const c of record.claims) {
    if (c.span.end > answer.length) continue;
    const passages = c.passages.map((chunk) => sources.find((s) => s.chunk_id === chunk)?.passage ?? 0);
    const failed = c.checks.some((k) => k.result === "fail");
    out.push(
      e("citation", {
        start: [...answer.slice(0, c.span.start)].length,
        end: [...answer.slice(0, c.span.end)].length,
        passages,
        check: failed ? "unsupported" : "not_checked",
      }),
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
  const cited = new Set(record.claims.flatMap((c) => c.passages)).size;
  const why = {
    refuse: [
      {
        code: "refused_low_score",
        values: {
          score: Math.max(0, ...record.passages.map((p) => p.rerank_score ?? 0)),
          line: record.used.threshold,
        },
      },
    ],
    cut: [{ code: "stopped_early", values: { reason: "length" } }],
    withdraw: [{ code: "access_removed", values: {} }],
    cached: [{ code: "cached", values: { at: "13:58 UTC" } }],
    degraded: [{ code: "degraded", values: { stage: "rerank", instead: "the search order" } }],
  }[kind ?? ""] ?? [{ code: "answered", values: { cited, packed: sources.length } }];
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
        cost_nano: record.cost_nano,
        estimated: kind === "cut",
      },
      timing: {
        total_ms: Math.floor(record.total_us / 1000),
        first_token_ms: record.first_token_us === null ? null : Math.floor(record.first_token_us / 1000),
      },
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

/** What the platform asks for before it answers, route by route. Keep it as the platform has it. */
export function needs(method: string, what: string, id = "", sub = ""): string[] {
  const read = method === "GET";
  switch (what) {
    case "releases":
      if (id === "draft" || (method === "POST" && !id)) return ["release.create"];
      if (id === "roll-back") return ["release.roll_back"];
      return read ? ["eval.read"] : ["release.promote"];
    case "traffic":
    case "jobs":
      return ["eval.read"];
    case "runs":
      return read && sub !== "continue" && id !== "estimate" ? ["eval.read"] : ["eval.run"];
    case "test-sets":
      // Reading the questions themselves, and deciding on one, is a permission of its own.
      if (sub === "questions") return ["testset.accept_question"];
      return read ? ["eval.read"] : ["testset.manage"];
    case "analytics":
      return ["trace.read_all"];
    case "answers":
      return ["trace.read_own"];
    case "traces":
      return sub === "export" ? ["trace.export"] : ["trace.read_own"];
    case "documents":
      if (read) return ["document.read"];
      if (method === "PUT") return ["document.set_access"];
      return method === "DELETE" ? ["document.delete"] : ["document.upload"];
    case "deletions":
      return ["document.delete"];
    case "access-groups":
      return ["document.upload"];
    default:
      return [];
  }
}

export function server(options: { signedIn?: boolean; role?: Role; standIn?: boolean } = {}) {
  const role = options.role ?? "domain_owner";
  // The examples play a platform with a real model, unless a test asks for the stand-in.
  const data = options.standIn ? "fixture" : "measured";
  // HR is where the role under test applies. In Safety rules, which has nothing in it, a member is
  // a member and anyone else reviews.
  const second: Role = role === "member" ? "member" : "reviewer";
  const me: Me = {
    ...ME,
    domains: [
      { ...ME.domains[0], roles: [role], actions: actionsOf(role) } as Me["domains"][number],
      { ...ME.domains[1], roles: [second], actions: actionsOf(second) } as Me["domains"][number],
    ],
  };
  let signedIn = options.signedIn ?? false;
  const bank = questionBank();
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
    if (path === "/api/me") return { status: 200, body: me };
    const missing = error(404, "not_found", "There is nothing here by that name. Check the address.");
    if (path === "/api/organisations/org-halden/overview") {
      // Only the domains whose answers the caller reviews.
      const reviewed = me.domains.filter((d) => d.actions["trace.read_all"]).map((d) => d.domain_id);
      return { status: 200, body: work.overview().filter((d) => reviewed.includes(d.domain_id)) };
    }
    const rest = path.match(/^\/api\/organisations\/org-halden\/domains\/(domain-hr|domain-safety)\/(.*)$/);
    if (!rest) return missing;
    const empty = rest[1] === "domain-safety";
    const [what, id, sub] = (rest[2] ?? "").split("/");
    // What the real server refuses a role, so a screen that asks for it fails here too.
    const held = me.domains[empty ? 1 : 0]?.actions ?? {};
    if (needs(method, what ?? "", id, sub).some((action) => !held[action]))
      return error(
        403,
        "forbidden",
        "Your role doesn't allow this. Ask an organisation admin if you need it.",
      );
    if (what === "access-groups") return { status: 200, body: work.GROUPS };
    if (what === "runs") {
      if (sub === "continue") {
        if (method === "POST") return { status: 202, body: { run_id: id, job_id: "j" } };
        const left = {
          questions: 310,
          answers: 620,
          units: 290,
          highest_cost_nano: 62_000_000,
          budget_left_nano: 600_000_000,
          allowed: true,
          reason: null,
        };
        return { status: 200, body: left };
      }
      // As the real one: a run names its set by kind, never by the name it was imported under.
      const asked =
        method === "POST"
          ? (JSON.parse(payload ?? "{}") as { test_set?: string; gate?: Record<string, unknown> })
          : {};
      const unknown = Object.keys(asked.gate ?? {}).filter((k) => !(k in GATE));
      if (unknown.length > 0) return error(422, "invalid", `The gate has no setting called ${unknown[0]}.`);
      if (((asked.gate?.min_units as number | undefined) ?? 100) < 100)
        return error(422, "invalid", "The fewest units can't be under 100.");
      if (
        asked.test_set !== undefined &&
        !["dev", "sealed", "regression", "adversarial"].includes(asked.test_set)
      )
        return error(422, "invalid", "The test set must be dev, sealed, regression or adversarial.");
      if (id === "estimate")
        return {
          status: 200,
          body: {
            questions: 1180,
            answers: 2360,
            units: 1100,
            highest_cost_nano: 210_000_000,
            budget_left_nano: 600_000_000,
            allowed: true,
            reason: null,
            gate: { ...GATE, ...asked.gate },
          },
        };
      if (method === "POST")
        return { status: id ? 204 : 202, body: id ? undefined : { run_id: "ready", job_id: "j" } };
      if (!id) {
        const rows = [...RUNS.map((name) => row(name, data)), ...ALONE.map((name) => aloneRow(name, data))];
        return { status: 200, body: empty ? [] : rows };
      }
      if (id === "queued" && !empty) return error(409, "no_report", "This run has no report yet.");
      if (sub === "refusal-line" && !empty) {
        // Only a finished run of one release on the tuning set, as the real one has it.
        if (id !== "alone" && id !== "alone-standin")
          return error(
            409,
            "not_for_tuning",
            "Only a finished run of one release on the tuning set can be used to choose a refusal line.",
          );
        return { status: 200, body: refusalLine(id, data) };
      }
      if (!empty && (ALONE as readonly string[]).includes(id)) {
        const made = alone(id as AloneRun, data);
        if (sub !== "questions") return { status: 200, body: made.report };
        // A hundred to a page, as the real one pages them.
        const from = Number(url.searchParams.get("cursor") ?? 0);
        const next = from + 100 < made.questions.length ? { next_cursor: String(from + 100) } : {};
        const items = made.questions.slice(from, from + 100);
        return { status: 200, body: { group: "all", total: 0, items, ...next } };
      }
      if (empty || !RUNS.includes(id)) return missing;
      if (sub === "questions") return { status: 200, body: read(`${id}-questions`) };
      const found = report(id);
      return { status: 200, body: { ...found, run: { ...found.run, data } } };
    }
    if (what === "answers") {
      const kind = url.searchParams.get("kind");
      const items = empty ? [] : SCENARIOS.map(answerRow).filter((a) => !kind || a.kind === kind);
      return { status: 200, body: { items, next_cursor: null, searched: null, total: items.length } };
    }
    if (what === "traces" && id) {
      const s = id.replace(/^t-/, "") as Scenario;
      if (empty) return missing;
      if (sub === "compare") {
        const other = (url.searchParams.get("with") ?? "").replace(/^t-/, "") as Scenario;
        return TRACED.includes(s) && TRACED.includes(other)
          ? { status: 200, body: comparison(s, other) }
          : missing;
      }
      // An example report's questions lead to an example trace that carries the same words.
      const asked = id.startsWith("fixture-") ? wording(id) : undefined;
      if (asked) return { status: 200, body: { ...trace(id, "answered"), question: asked } };
      if (!TRACED.includes(s)) return missing;
      return { status: 200, body: sub === "export" ? trace(id, s).record : trace(id, s) };
    }
    if (what === "documents" && id === LEAVE && !empty) return { status: 200, body: leaveView };
    if (what === "documents") return documents(method, rest[2] ?? "", url, payload, empty);
    if (what === "deletions") return { status: 200, body: empty ? [] : [work.deletion(true)] };
    if (what === "jobs") return { status: 200, body: empty ? [] : work.jobs };
    if (what === "traffic")
      return {
        status: 200,
        body: empty ? { live: null, candidate: null, share_bp: 0, history: [] } : work.traffic(),
      };
    if (what === "test-sets" && sub === "questions") {
      // Only the tuning set has questions here, and only a set the contract names exists at all.
      if (empty || id !== "dev") return missing;
      const [, , , asked, how] = (rest[2] ?? "").split("/");
      if (method === "GET")
        return {
          status: 200,
          body: bank.page(
            url.searchParams.get("state"),
            url.searchParams.get("cursor"),
            Number(url.searchParams.get("limit") ?? 20),
          ),
        };
      const found = bank.find(decodeURIComponent(asked ?? ""));
      if (!found) return missing;
      const body = JSON.parse(payload ?? "{}") as { body_sha256?: string; reason?: string };
      if (how === "accept") {
        if (body.body_sha256 !== found.body_sha256)
          return error(409, "question_changed", "This question has changed. Read it again.");
        if (found.state === "retired") return error(409, "conflict", "This question was retired.");
        Object.assign(found, {
          state: "accepted",
          decided_by: "Priya Shah",
          decided_at: new Date().toISOString(),
        });
      } else if (how === "retire") {
        if (!body.reason?.trim()) return error(422, "invalid", "Say why this question is retired.");
        Object.assign(found, {
          state: "retired",
          decided_by: "Priya Shah",
          decided_at: new Date().toISOString(),
          reason: body.reason,
        });
      } else return missing;
      return { status: 200, body: { ...found } };
    }
    if (what === "test-sets") {
      if (method === "POST")
        return {
          status: 200,
          body: {
            added: 3,
            changed: 0,
            unchanged: 1,
            problems: [
              { question_id: "hr-dev-0004", problem: "unknown_group", detail: "No group is named drivers." },
            ],
          },
        };
      return { status: 200, body: empty ? [] : work.testSets };
    }
    if (what === "analytics")
      return { status: 200, body: work.analytics(url.searchParams.get("metric") ?? "", empty) };
    if (what === "releases" && !id)
      return method === "POST"
        ? { status: 202, body: release }
        : { status: 200, body: empty ? [] : work.releaseRows() };
    if (what === "releases" && id === "draft") return { status: 200, body: work.draft };
    if (what === "releases" && method === "POST") return { status: 200, body: work.traffic() };
    if (what === "releases" && id && !empty)
      return {
        status: 200,
        body:
          sub === "changes"
            ? [
                { path: "reranker.keep", before: "6", after: "8" },
                { path: "token_budget", before: "1600", after: "2400" },
              ]
            : id === "rel-12"
              ? {
                  ...release,
                  release_id: id,
                  number: 12,
                  state: "retired",
                  live_until: "2026-12-24T11:00:00Z",
                }
              : release,
      };
    return missing;
  };
}

function documents(method: string, rest: string, url: URL, payload: string | null, empty: boolean): Reply {
  const [, id, sub, version, pages] = rest.split("/");
  const missing = error(404, "not_found", "There is nothing here by that name. Check the address.");
  if (!id) {
    if (method === "POST")
      return {
        status: 202,
        body: { document_id: "doc-new", version: "1", job_id: "job-parse", unchanged: false },
      };
    const q = url.searchParams.get("q")?.toLowerCase() ?? "";
    const state = url.searchParams.get("state");
    const items = empty
      ? []
      : work.documentRows().filter((d) => d.title.toLowerCase().includes(q) && (!state || d.state === state));
    return { status: 200, body: { items, next_cursor: null } };
  }
  const found = empty ? null : work.detail(id);
  if (!found) return missing;
  if (method === "DELETE") return { status: 202, body: work.deletion(false) };
  if (sub === "access")
    return { status: 200, body: { ...found, ...(JSON.parse(payload ?? "{}") as object) } };
  if (sub === "versions" && pages === "pages") return { status: 200, png: work.picture() };
  if (sub === "versions") return version ? { status: 200, body: work.view() } : missing;
  return { status: 200, body: found };
}

export const frame = ([name, data]: [string, Record<string, unknown>]) =>
  `event: ${name}\ndata: ${JSON.stringify(data)}\n\n`;
