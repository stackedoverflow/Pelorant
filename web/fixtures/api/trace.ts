// Example traces shaped like contracts/api.d.ts and trace.schema.json, for the development
// server and the browser tests. Nothing here is a measurement.

import type { TraceView } from "../../../contracts/api";
import type { Claim, Fate, Passage, Stage, StageName, TraceRecord } from "../../src/lib/record";
import { STAGE } from "../../src/lib/say.ts";

export type Scenario =
  | "answered"
  | "refused"
  | "cutoff"
  | "removed"
  | "cached"
  | "degraded"
  | "missing"
  | "purged"
  | "long"
  | "one"
  | "many";

const TITLES = [
  "Bereavement leave",
  "Compassionate leave (2019)",
  "Annual leave carry-over",
  "Special leave policy",
  "Family leave guide",
  "Flexible working",
  "Sickness absence",
  "Time off for dependants",
  "Jury service",
  "Public holidays",
  "Parental leave",
  "Manager's handbook",
  "Pay and deductions",
  "Volunteering days",
  "Adoption leave",
  "Contractor terms",
  "Shift rostering",
  "Grievance procedure",
  "Travel expenses",
  "Learning and study leave",
];
const BODY =
  "Employees may take paid leave after the death of a close relative. A grandparent counts as a close relative and the entitlement is three days, taken within a month. Ask your manager before the first day where you can.";

const ANSWER = `**Three days** of paid leave for a grandparent

- They must be taken within a month.
- Tell your manager before the first day where you can.
- Contractors follow their agency's terms instead.`;

/** A repeatable shuffle, so a fixture looks the same on every run. */
function shuffled(n: number, seed: number): number[] {
  let s = seed;
  const next = () => {
    s = (s * 48271) % 2147483647;
    return s / 2147483647;
  };
  const list = Array.from({ length: n }, (_, i) => i);
  for (let i = n - 1; i > 0; i--) {
    const j = Math.floor(next() * (i + 1));
    [list[i], list[j]] = [list[j] as number, list[i] as number];
  }
  return list;
}

function passagesFor(scenario: Scenario): { passages: Passage[]; titles: string[] } {
  const n = scenario === "one" ? 1 : scenario === "many" ? 200 : 40;
  const depth = scenario === "many" ? 150 : Math.min(n, 30);
  // Which of them each search returned, and where.
  const dense = shuffled(n, 7);
  const keyword = shuffled(n, 19);
  // Passage 0 is the right one: middling in both searches. Passage 1 looks right and isn't.
  const place = (list: number[], item: number, at: number) => {
    const from = list.indexOf(item);
    const to = Math.min(at, n - 1);
    [list[from], list[to]] = [list[to] as number, list[from] as number];
  };
  place(dense, 0, 13);
  place(keyword, 0, 10);
  if (n > 1) {
    place(dense, 1, 0);
    place(keyword, 1, 2);
  }
  const denseRank = (i: number) => (dense.indexOf(i) < depth ? dense.indexOf(i) + 1 : null);
  const keywordRank = (i: number) => (keyword.indexOf(i) < depth ? keyword.indexOf(i) + 1 : null);
  const found = Array.from({ length: n }, (_, i) => i).filter(
    (i) => denseRank(i) !== null || keywordRank(i) !== null,
  );
  const fusion = (i: number) => 1 / (10 + (denseRank(i) ?? 1e6)) + 1 / (10 + (keywordRank(i) ?? 1e6));
  const fused = [...found].sort((a, b) => fusion(b) - fusion(a));
  const degraded = scenario === "degraded";
  // The reranker: the right one first, the look-alike far down, the rest nudged.
  const relevance = (i: number) =>
    i === 0 ? 10 : i === 1 ? -0.2 : -fused.indexOf(i) / n + ((i * 37) % 17) / 40;
  const reranked = degraded ? [] : [...fused].sort((a, b) => relevance(b) - relevance(a));
  const scoreOf = (place: number) =>
    scenario === "refused" ? Math.round(310000 * 0.86 ** place) : Math.round(940000 * 0.87 ** place);
  const order = degraded ? fused : reranked;
  let position = 0;
  const passages = found.map((i): Passage => {
    const rank = order.indexOf(i) + 1;
    let fate: Fate = degraded ? "not_retrieved_far_enough" : "dropped_by_reranker";
    const prompt: number | null = null;
    if (rank <= 8) fate = rank === 5 ? "duplicate" : rank >= 8 ? "over_budget" : "in_prompt";
    if (n > 10 && i === fused[24]) fate = "access_blocked";
    return {
      chunk_id: `chunk-${i}`,
      document_id: fate === "access_blocked" ? "" : `doc-${i % 20}`,
      version: fate === "access_blocked" ? "" : String(1 + (i % 3)),
      tokens: 180 + ((i * 53) % 220),
      dense_rank: denseRank(i),
      dense_score: denseRank(i) === null ? null : 900000 - (denseRank(i) as number) * 4000,
      keyword_rank: keywordRank(i),
      keyword_score: keywordRank(i) === null ? null : 12_000000 - (keywordRank(i) as number) * 60000,
      matched_words: i < 3 ? ["leave", "grandparent", "days"].slice(0, 3 - i) : [],
      fused_rank: fused.indexOf(i) + 1,
      fused_points: Math.round(fusion(i) * 1e6),
      rerank_rank: degraded || fate === "access_blocked" ? null : rank,
      rerank_score: degraded || fate === "access_blocked" ? null : scoreOf(rank - 1),
      prompt_position: prompt,
      fate,
      page: 1 + (i % 6),
    };
  });
  for (const p of passages
    .filter((x) => x.fate === "in_prompt")
    .sort((a, b) => (a.rerank_rank ?? a.fused_rank ?? 0) - (b.rerank_rank ?? b.fused_rank ?? 0))) {
    p.prompt_position = ++position;
    if (scenario !== "refused" && scenario !== "removed" && position <= 2) p.fate = "cited";
  }
  return {
    passages,
    titles: found.map((i) => TITLES[i % 20] + (i >= 20 ? `, part ${1 + Math.floor(i / 20)}` : "")),
  };
}

function slowest(stages: Stage[], total: number): string {
  const s = [...stages].sort((a, b) => b.duration_us - a.duration_us)[0] as Stage;
  return `It took ${Math.round(total / 1000)} ms. The slowest part was ${STAGE[s.name].toLowerCase()}, at ${Math.round(s.duration_us / 1000)} ms.`;
}

const STAGES: [StageName, number, number][] = [
  ["auth", 0, 180],
  ["scope", 180, 2100],
  ["release", 2300, 1400],
  ["embed", 3700, 41000],
  ["dense", 44700, 9800],
  ["keyword", 3700, 8700],
  ["fusion", 54500, 120],
  ["access_filter", 54700, 6200],
  ["rerank", 61000, 182000],
  ["pack", 243100, 210],
  ["refusal", 243400, 40],
  ["generate", 243600, 912000],
  ["citations", 1155700, 640],
];

export function trace(id: string, scenario: Scenario): TraceView {
  const { passages, titles } = passagesFor(scenario);
  const skipped = (s: StageName) =>
    (scenario === "refused" && (s === "generate" || s === "citations")) ||
    (scenario === "cached" &&
      ["embed", "dense", "keyword", "fusion", "rerank", "pack", "generate", "citations"].includes(s));
  const packed = passages.filter((p) => p.prompt_position !== null);
  const stages: Stage[] = STAGES.filter(
    ([s]) => !(scenario === "missing" && (s === "rerank" || s === "citations")),
  ).map(([name, start, duration]) => {
    const off = skipped(name);
    const failed = scenario === "degraded" && name === "rerank";
    const cut = scenario === "cutoff" && name === "generate";
    return {
      name,
      status: off ? "skipped" : failed || cut ? "timed_out" : "ok",
      // A stored answer skips the slow stages, so what still runs sits close together.
      start_us: scenario === "cached" ? Math.min(start / 100, 4000) : start,
      duration_us: off
        ? 0
        : scenario === "refused"
          ? Math.min(duration, 182000)
          : scenario === "cached"
            ? Math.min(duration, 2_000)
            : duration,
      budget_ms: null,
      in_count: passages.length,
      out_count: packed.length,
      dropped: [],
      cost_nano: off ? 0 : name === "generate" ? 92_000 : name === "embed" ? 310 : 0,
      ...(off && { skip_reason: scenario === "cached" ? "cached" : "refused" }),
      ...(failed && { error_code: "deadline" }),
      ...(name === "pack" && { settings: { keep: 8, token_budget: 2400 } }),
    };
  });
  const answered = !["refused", "removed"].includes(scenario);
  const answer = !answered ? null : scenario === "cutoff" ? ANSWER.slice(0, 96) : ANSWER;
  const claimOf = (text: string, index: number, chunks: string[], bad = false): Claim => {
    const start = ANSWER.indexOf(text);
    return {
      index,
      span: { start, end: start + text.length },
      passages: chunks,
      checks: [
        { check: "source_exists", result: chunks.length ? "pass" : "fail" },
        { check: "numbers_match", result: bad ? "fail" : "pass" },
        { check: "support_judged", result: "not_run" },
      ],
    };
  };
  const cited = passages.filter((p) => p.fate === "cited").map((p) => p.chunk_id);
  const claims = !answer
    ? []
    : [
        claimOf("**Three days** of paid leave for a grandparent", 0, cited.slice(0, 1)),
        claimOf("They must be taken within a month.", 1, cited.slice(0, 1)),
        ...(scenario === "cutoff"
          ? []
          : [
              claimOf(
                "Contractors follow their agency's terms instead.",
                2,
                cited.slice(1, 2),
                cited.length < 2,
              ),
            ]),
      ];
  const outcome: TraceRecord["outcome"] =
    scenario === "refused"
      ? "refused"
      : scenario === "cutoff"
        ? "incomplete"
        : scenario === "removed"
          ? "access_removed"
          : "answered";
  const total = scenario === "cached" ? 6_400 : scenario === "refused" ? 246_000 : 1_158_000;
  const missing =
    scenario === "missing" ? ["rerank", "citations", "usage"] : scenario === "cutoff" ? ["usage"] : [];
  const record: TraceRecord & Record<string, unknown> = {
    schema_version: 1,
    trace_id: id,
    question_id: null,
    run_id: null,
    kind: "live",
    role: "live",
    started_at: "2026-12-24T14:02:11Z",
    as_of: "2026-12-24",
    used: {
      release_id: "rel-13",
      release_display: "Release 13",
      provider: "stub",
      model: "stub-answer",
      model_reported: null,
      pinned: true,
      prompt_id: "answer-v3",
      reasoning: "low",
      threshold: 400000,
      token_budget: 2400,
      code_version: "0.1.0",
    },
    total_us: total,
    upstream_wait_us: Math.round(total * 0.94),
    first_token_us: answer ? Math.round(total * 0.3) : null,
    cost_nano: stages.reduce((sum, s) => sum + s.cost_nano, 0),
    outcome,
    error_code: null,
    degraded: scenario === "degraded" ? ["rerank"] : [],
    stages,
    passages,
    decisions: [
      { code: "release_chosen", result: "rel-13", reason: "it is the live release", stage: "release" },
      {
        code: scenario === "cached" ? "cache_hit" : "cache_miss",
        result: scenario === "cached" ? "hit" : "miss",
        reason: "keyed on question, release and access",
        stage: "release",
      },
      ...(scenario === "degraded"
        ? [
            {
              code: "stage_timeout",
              result: "timed_out",
              reason: "reranking passed its budget",
              stage: "rerank" as const,
            },
          ]
        : []),
      {
        code: "answer_or_refuse",
        stage: "refusal",
        line: 400000,
        ...(passages[0]?.rerank_score != null && {
          value: Math.max(0, ...packed.map((p) => p.rerank_score ?? 0)),
        }),
        result: scenario === "refused" ? "refuse" : "answer",
        reason:
          scenario === "refused" ? "the best score is under the line" : "the best score reaches the line",
      },
      {
        code: "access_recheck",
        result: scenario === "removed" ? "removed" : "unchanged",
        reason: `at the end: ${scenario === "removed" ? 1 : 0} used passages out of reach`,
      },
    ],
    prompt: skipped("generate")
      ? null
      : {
          tokens: scenario === "cutoff" ? null : 1980,
          evidence_tokens: packed.reduce((s, p) => s + p.tokens, 0),
          passage_order: packed.map((p) => p.chunk_id),
        },
    answer: answer
      ? {
          finish: scenario === "cutoff" ? "length" : "stop",
          tokens: scenario === "cutoff" ? null : 64,
          lead_missing: false,
        }
      : null,
    claims,
    calls: skipped("generate")
      ? []
      : [
          {
            call_id: "c1",
            job: "embed",
            provider: "stub",
            model: "stub-embed",
            input_tokens: 18,
            cached_tokens: 0,
            output_tokens: 0,
            reasoning_tokens: 0,
            usage_source: "provider",
            cost_nano: 310,
            attempts: 1,
            total_ms: 41,
          },
          {
            call_id: "c2",
            job: "answer",
            provider: "stub",
            model: "stub-answer",
            input_tokens: 1980,
            cached_tokens: 0,
            output_tokens: 64,
            reasoning_tokens: 0,
            usage_source: scenario === "cutoff" ? "estimate" : "provider",
            cost_nano: 92000,
            attempts: 1,
            total_ms: 912,
          },
        ],
    complete: missing.length === 0,
    missing,
    ...(scenario === "cached" && { cached_from: "t-answered" }),
    ...(scenario === "purged" && {
      amended: [
        {
          at: "2026-12-25T09:00:00Z",
          reason: "document_deleted",
          removed: "text_purged",
        },
      ],
    }),
  };
  const gone = scenario === "purged";
  const question =
    scenario === "long"
      ? `How many days of leave do I get for a grandparent, ${"and does it matter that I work night shifts on a rotating roster? ".repeat(70)}`.slice(
          0,
          4000,
        )
      : "my nan passed away. whats the bereavement leave for a grandparent";
  const why: Record<Scenario, string> = {
    answered: "Answered from 2 of the 6 passages it was given.",
    refused: "Refused, because the best passage scored 0.310 and this release needs 0.400.",
    cutoff: "Stopped early: length. The answer is incomplete.",
    removed: "Withdrawn, because a source was removed while it was being written.",
    cached: "Served from an answer stored at 24 Dec 2026, 13:58 UTC.",
    degraded: "Reranking did not return a result, so it used the search order.",
    missing: "Answered from 2 of the 6 passages it was given.",
    purged: "Answered from 2 of the 6 passages it was given.",
    long: "Answered from 2 of the 6 passages it was given.",
    one: "Answered from 1 of the 1 passages it was given.",
    many: "Answered from 2 of the 6 passages it was given.",
  };
  return {
    record,
    question: gone ? null : question,
    answer: gone || !answer ? null : answer,
    prompt:
      gone || !record.prompt
        ? null
        : `System: answer only from the passages.\n\n<<passage 1>>\n${BODY}\n<<end 1>>\n\nQuestion: ${question.slice(0, 200)}`,
    why: [
      { code: scenario, sentence: why[scenario] },
      ...(scenario === "answered" || scenario === "many"
        ? [
            {
              code: "rescued_by_reranker",
              sentence: `Reranking moved the passage cited most from ${passages.find((p) => p.chunk_id === "chunk-0")?.fused_rank} to 1.`,
            },
          ]
        : []),
      { code: "slowest_stage", sentence: slowest(stages, total) },
    ],
    release: { release_id: "rel-13", number: 13, live_now: true },
    asked_by: "Priya Shah",
    passages: Object.fromEntries(
      passages.map((p, i) => [
        p.chunk_id,
        p.fate === "access_blocked" || gone
          ? { text: null, title: p.fate === "access_blocked" ? null : (titles[i] ?? null), context: "" }
          : { text: BODY, title: titles[i] ?? null, context: "Leave > Close relatives" },
      ]),
    ),
    time: stages.map((s) => ({
      stage: s.name,
      start_us: s.start_us,
      duration_us: s.duration_us,
      charged_us: s.duration_us,
      cost_nano: s.cost_nano,
    })),
    unexplained_us: scenario === "cached" ? 900 : 1400,
    question_marking: null,
    usual: ["one", "cached"].includes(scenario)
      ? null
      : {
          answers: 214,
          total_us: { p50: 1_020_000, p95: 1_900_000 },
          cost_nano: { p50: 88000, p95: 140000 },
          best_score: null,
          stages: { rerank: { p50: 120000, p95: 210000 }, generate: { p50: 800000, p95: 1_400_000 } },
        },
    experiments:
      scenario === "answered"
        ? [{ trace_id: "t-refused", changed: "a higher refusal line", outcome: "refused" }]
        : [],
    parent: null,
  };
}
