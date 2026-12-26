// Example traces shaped like contracts/api.d.ts and trace.schema.json, for the development
// server and the browser tests. Nothing here is a measurement. Each one must be able to happen:
// the same question under the same release gets the same ranks and scores, and every count,
// sentence and claim is worked out from the record below it.

import type { TraceView } from "../../../contracts/api";
import words from "../../../contracts/words.json" with { type: "json" };
import type { Claim, Passage, Stage, StageName, TraceRecord } from "../../src/lib/record";

export type Scenario =
  | "answered"
  | "earlier"
  | "worked"
  | "previous"
  | "strict"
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

const KEEP = 8;
const BUDGET = 2400;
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
const title = (i: number) => TITLES[i % 20] + (i >= 20 ? `, part ${1 + Math.floor(i / 20)}` : "");
const BODIES: Record<number, string> = {
  0: "A grandparent counts as a close relative. The entitlement is three days of paid leave, taken within a month of the death. Tell your manager before the first day where you can.",
  1: "Compassionate leave (2019). Up to five days of paid leave for the death of any relative, including a grandparent. This page predates the current bereavement policy.",
  15: "Contractors and agency staff do not take leave under this policy. Contractors follow their agency's terms instead.",
};
const body = (i: number) =>
  BODIES[i] ?? `${title(i)}. This section does not say how much leave follows a death.`;

const QUESTION = "my nan passed away. whats the bereavement leave for a grandparent";
const OTHER_QUESTION = "can i bring my dog to the depot on a saturday shift";

const answerText = (days: string, contractors: boolean) =>
  `**${days} days** of paid leave for a grandparent

- They must be taken within a month.
- Tell your manager before the first day where you can.${contractors ? "\n- Contractors follow their agency's terms instead." : ""}`;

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

function passagesFor(scenario: Scenario): Passage[] {
  const n = scenario === "one" ? 1 : scenario === "many" ? 200 : 40;
  const depth = scenario === "many" ? 150 : Math.min(n, 30);
  const other = scenario === "refused";
  const dense = shuffled(n, other ? 101 : 7);
  const keyword = shuffled(n, other ? 233 : 19);
  const place = (list: number[], item: number, at: number) => {
    const from = list.indexOf(item);
    const to = Math.min(at, n - 1);
    if (from >= 0) [list[from], list[to]] = [list[to] as number, list[from] as number];
  };
  // Passage 0 holds the answer and is middling in both searches. Passage 1 looks right and isn't.
  if (!other) {
    place(dense, 0, 13);
    place(keyword, 0, 10);
    if (n > 15) {
      place(dense, 1, 0);
      place(keyword, 1, 2);
      place(dense, 15, 6);
      place(keyword, 15, 12);
    }
  }
  const denseRank = (i: number) => (dense.indexOf(i) < depth ? dense.indexOf(i) + 1 : null);
  const keywordRank = (i: number) => (keyword.indexOf(i) < depth ? keyword.indexOf(i) + 1 : null);
  const found = Array.from({ length: n }, (_, i) => i).filter(
    (i) => denseRank(i) !== null || keywordRank(i) !== null,
  );
  const fusion = (i: number) => 1 / (10 + (denseRank(i) ?? 1e6)) + 1 / (10 + (keywordRank(i) ?? 1e6));
  const fused = [...found].sort((a, b) => fusion(b) - fusion(a));
  const degraded = scenario === "degraded";
  // Release 12 ran an older reranker that did not tell the two leave pages apart.
  const relevance = (i: number) => {
    const nudge = -fused.indexOf(i) / n + ((i * (other ? 53 : 37)) % 17) / (other ? 12 : 40);
    if (other) return nudge;
    if (i === 0) return scenario === "previous" ? -0.25 : 10;
    if (i === 15) return 9;
    if (i === 1) return scenario === "previous" ? 10 : -0.2;
    return nudge;
  };
  const reranked = degraded ? [] : [...fused].sort((a, b) => relevance(b) - relevance(a));
  const order = degraded ? fused : reranked;
  const top = other ? 310_000 : 940_000;
  let position = 0;
  const blocked = n > 25 ? fused[24] : undefined;
  return order.map((i, at): Passage => {
    const out = i === blocked;
    const rank = at + 1;
    let fate: Passage["fate"] = degraded ? "not_retrieved_far_enough" : "dropped_by_reranker";
    if (rank <= KEEP) fate = rank === 5 ? "duplicate" : rank === KEEP ? "over_budget" : "in_prompt";
    if (out) fate = "access_blocked";
    return {
      chunk_id: `chunk-${i}`,
      document_id: out ? "" : `doc-${i % 20}`,
      version: out ? "" : String(1 + (i % 3)),
      tokens: 180 + ((i * 53) % 220),
      dense_rank: denseRank(i),
      dense_score: denseRank(i) === null ? null : 900_000 - (denseRank(i) as number) * 4000,
      keyword_rank: keywordRank(i),
      keyword_score: keywordRank(i) === null ? null : 12_000_000 - (keywordRank(i) as number) * 60_000,
      matched_words: !other && i < 2 ? ["leave", "grandparent", "days"].slice(0, 3 - i) : [],
      fused_rank: fused.indexOf(i) + 1,
      fused_points: Math.round(fusion(i) * 1e6),
      rerank_rank: degraded || out ? null : rank,
      rerank_score: degraded || out ? null : Math.round(top * 0.87 ** at),
      prompt_position: fate === "in_prompt" ? ++position : null,
      fate,
      page: 1 + (i % 6),
    };
  });
}

/** Name, start, duration, and the part of it spent waiting for a model or a store. */
type Timing = [StageName, number, number, number];
const STAGES: Timing[] = [
  ["auth", 0, 180, 0],
  ["scope", 180, 2100, 1900],
  ["release", 2300, 1400, 1100],
  ["embed", 3700, 41_000, 40_200],
  ["keyword", 3700, 8700, 8200],
  ["dense", 44_700, 9800, 9100],
  ["fusion", 54_500, 120, 0],
  ["access_filter", 54_620, 6200, 5700],
  ["rerank", 60_820, 182_000, 179_500],
  ["pack", 242_820, 210, 0],
  ["refusal", 243_030, 40, 0],
  ["generate", 243_070, 912_000, 903_000],
  ["citations", 1_155_070, 640, 0],
];
const STORED = ["embed", "dense", "keyword", "fusion", "rerank", "pack", "refusal", "generate", "citations"];

function stagesFor(scenario: Scenario, found: number, packed: number): Stage[] {
  const refused = scenario === "refused" || scenario === "strict";
  let at = 0;
  return STAGES.filter(([s]) => !(scenario === "missing" && (s === "rerank" || s === "citations"))).map(
    ([name, start, duration, waiting]): Stage => {
      const reused = scenario === "cached" && STORED.includes(name);
      const off = refused && (name === "generate" || name === "citations");
      const failed = scenario === "degraded" && name === "rerank";
      const cut = scenario === "cutoff" && name === "generate";
      const ran = !reused && !off;
      // A stored answer runs only the checks, one after the other.
      const begins = scenario === "cached" ? at : start;
      if (ran) at += duration;
      return {
        name,
        status: reused ? "cached" : off ? "skipped" : failed || cut ? "timed_out" : "ok",
        start_us: begins,
        duration_us: ran ? duration : 0,
        // Reranking that timed out never reported how long it waited.
        ...(ran && !failed && { waiting_us: waiting }),
        budget_ms: null,
        in_count: found,
        out_count: packed,
        dropped: [],
        cost_nano: !ran ? 0 : name === "generate" ? 92_000 : name === "embed" ? 310 : 0,
        ...(off && { skip_reason: "refused" }),
        ...(failed && { error_code: "deadline" }),
        ...(name === "pack" && { settings: { keep: KEEP, token_budget: BUDGET } }),
      };
    },
  );
}

const release = (scenario: Scenario) => (scenario === "previous" ? 12 : 13);

/**
 * The same question asked as of an earlier date: a changed document was at another version then, so
 * its passages have other ids. Shaped like two traces the running product recorded.
 */
const asThen = (passages: Passage[]) =>
  passages.map((p) => {
    const i = Number(p.chunk_id.slice(6));
    return i % 3 === 0 ? p : { ...p, chunk_id: `${p.chunk_id}-v1`, version: String(i % 3) };
  });
const numberOf = (chunk: string) => Number.parseInt(chunk.slice(6), 10);

export function trace(id: string, scenario: Scenario): TraceView {
  const passages = scenario === "earlier" ? asThen(passagesFor(scenario)) : passagesFor(scenario);
  const refused = scenario === "refused" || scenario === "strict";
  const removed = scenario === "removed";
  const purged = scenario === "purged";
  const packed = passages.filter((p) => p.prompt_position !== null);
  const answered = !refused && !removed;
  const wrong = scenario === "previous" || scenario === "degraded";
  const contractors = packed.some((p) => p.chunk_id === "chunk-15");
  let answer = answered ? answerText(wrong ? "Five" : "Three", contractors) : null;
  // A number no passage holds, which the check works out from two the answer shows.
  const travel = "With 1 day of travel that makes 4 days.";
  if (answer && scenario === "worked") answer = `${answer}\n\n${travel}`;
  if (answer && scenario === "cutoff") answer = answer.slice(0, answer.indexOf("month") + 2);

  const source = (i: number) => packed.find((p) => p.chunk_id === `chunk-${i}`)?.chunk_id;
  const main = source(wrong ? 1 : 0) ?? packed[0]?.chunk_id;
  const claims: Claim[] = [];
  const claim = (text: string, chunk: string | undefined, numbers = true) => {
    const start = answer?.indexOf(text) ?? -1;
    if (start < 0) return;
    claims.push({
      index: claims.length,
      span: { start, end: start + text.length },
      passages: chunk ? [chunk] : [],
      checks: [
        { check: "source_exists", result: chunk ? "pass" : "fail" },
        { check: "numbers_match", result: numbers ? "pass" : "fail" },
        { check: "support_judged", result: "not_run" },
      ],
    });
  };
  claim(`**${wrong ? "Five" : "Three"} days** of paid leave for a grandparent`, main);
  // The one-passage example holds a claim whose number its source does not have.
  claim("They must be taken within a month.", main, scenario !== "one");
  claim("Contractors follow their agency's terms instead.", source(15));
  claim(travel, main);
  const sum = claims.find((c) => answer?.slice(c.span.start, c.span.end) === travel);
  if (sum) sum.checks[1] = { check: "numbers_match", result: "pass", detail: "worked out: 3 + 1 = 4" };
  for (const c of claims) for (const p of passages) if (c.passages.includes(p.chunk_id)) p.fate = "cited";
  if (removed) for (const p of packed.slice(0, 1)) p.fate = "removed";

  const stages = stagesFor(scenario, passages.length, packed.length);
  const total = scenario === "cached" ? 11_400 : refused ? 244_500 : 1_158_000;
  const waited = stages.reduce((sum, s) => sum + (s.waiting_us ?? 0), 0);
  const missing =
    scenario === "missing" ? ["rerank", "citations", "usage"] : scenario === "cutoff" ? ["usage"] : [];
  // An untuned release has the lowest line there is, so nothing is under it (releases.md).
  const threshold = scenario === "strict" ? 950_000 : scenario === "earlier" ? -100_000_000 : 400_000;
  const best = Math.max(0, ...packed.map((p) => p.rerank_score ?? 0)) || undefined;
  const slow = [...stages].sort((a, b) => b.duration_us - a.duration_us)[0] as Stage;
  const sent = !refused && scenario !== "cached";
  const call = {
    provider: "stub",
    cached_tokens: 0,
    reasoning_tokens: 0,
    attempts: 1,
  };
  const n = release(scenario);
  const record: TraceRecord & Record<string, unknown> = {
    schema_version: 1,
    trace_id: id,
    question_id: null,
    run_id: null,
    kind: "live",
    role: "live",
    started_at: scenario === "previous" ? "2026-12-23T09:41:02Z" : "2026-12-24T14:02:11Z",
    as_of: scenario === "earlier" ? "2025-06-01" : "2026-12-24",
    used: {
      release_id: `rel-${n}`,
      release_display: `Release ${n}`,
      provider: "stub",
      model: "stub-answer",
      model_reported: null,
      pinned: true,
      prompt_id: "answer-v3",
      reasoning: "low",
      threshold,
      token_budget: BUDGET,
      code_version: "0.1.0",
    },
    total_us: total,
    upstream_wait_us: waited,
    first_token_us: answer ? (scenario === "cached" ? 9800 : 347_000) : null,
    cost_nano: stages.reduce((sum, s) => sum + s.cost_nano, 0),
    outcome: refused
      ? "refused"
      : scenario === "cutoff"
        ? "incomplete"
        : removed
          ? "access_removed"
          : "answered",
    error_code: null,
    degraded: scenario === "degraded" ? ["rerank"] : [],
    stages,
    passages,
    decisions: [
      {
        code: "release_chosen",
        result: `rel-${n}`,
        reason: "it is the live release",
        stage: "release",
      },
      scenario === "cached"
        ? {
            code: "cache_hit",
            result: "t-answered",
            reason: `same organisation, domain, release, groups, removals, date and question; all ${passages.length} passages it read were checked again`,
          }
        : { code: "cache_miss", result: "no_entry", reason: "nothing is stored for it" },
      ...(scenario === "degraded"
        ? [
            {
              code: "stage_timeout",
              result: "timed_out",
              reason: "the stage passed its budget",
              stage: "rerank" as const,
            },
            {
              code: "fallback_used",
              result: "the search order",
              reason: "the stage did not return a result",
              stage: "rerank" as const,
            },
          ]
        : []),
      {
        code: "answer_or_refuse",
        stage: "refusal",
        line: threshold,
        ...(best !== undefined && { value: best }),
        result: refused ? "refuse" : "answer",
        reason: refused
          ? "the best score is under the line"
          : best === undefined
            ? "no reranker score; the release says answer"
            : "the best score reaches the line",
      },
      ...(refused
        ? []
        : [
            // As the gateway records it: checked before the first word and again at the end.
            {
              code: "access_recheck",
              result: "unchanged",
              reason: "before the first token: 0 used passages out of reach",
              value: 0,
            },
            {
              code: "access_recheck",
              result: removed ? "removed" : "unchanged",
              reason: `at the end: ${removed ? 1 : 0} used passages out of reach`,
              value: removed ? 1 : 0,
            },
          ]),
    ],
    prompt: refused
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
    calls:
      scenario === "cached"
        ? []
        : [
            {
              ...call,
              call_id: "c1",
              job: "embed",
              model: "stub-embed",
              input_tokens: 18,
              output_tokens: 0,
              usage_source: "provider",
              cost_nano: 310,
              total_ms: 41,
            },
            ...(sent
              ? [
                  {
                    ...call,
                    call_id: "c2",
                    job: "answer",
                    model: "stub-answer",
                    input_tokens: 1980,
                    output_tokens: 64,
                    usage_source: scenario === "cutoff" ? ("estimate" as const) : ("provider" as const),
                    cost_nano: 92_000,
                    total_ms: 912,
                  },
                ]
              : []),
          ],
    complete: missing.length === 0,
    missing,
    ...(scenario === "cached" && { cached_from: "t-answered" }),
    ...(purged && {
      amended: [{ at: "2026-12-25T09:00:00Z", reason: "document_deleted", removed: "text_purged" }],
    }),
  };

  const question =
    scenario === "long"
      ? `How many days of leave do I get for a grandparent, ${"and does it matter that I work night shifts on a rotating roster? ".repeat(70)}`.slice(
          0,
          4000,
        )
      : scenario === "refused"
        ? OTHER_QUESTION
        : QUESTION;
  const moved = passages.find((p) => p.chunk_id === main);
  const stageNames = words.stages as Record<string, string>;
  const why: [string, string][] = [];
  const cited = passages.filter((p) => p.fate === "cited").length;
  if (refused)
    why.push([
      "refused_low_score",
      `Refused, because the best passage scored ${((best ?? 0) / 1e6).toFixed(3)} and this release needs ${(threshold / 1e6).toFixed(3)}.`,
    ]);
  else if (removed)
    why.push(["access_removed", "Withdrawn, because a source was removed while it was being written."]);
  else if (scenario === "cutoff")
    why.push(["stopped_early", "Stopped early: length. The answer is incomplete."]);
  else why.push(["answered", `Answered from ${cited} of the ${packed.length} passages it was given.`]);
  if (moved?.fused_rank && moved.rerank_rank && moved.rerank_rank < moved.fused_rank && cited)
    why.push([
      "rescued_by_reranker",
      `Reranking moved the passage cited most from ${moved.fused_rank} to ${moved.rerank_rank}.`,
    ]);
  if (scenario === "degraded")
    why.push(["degraded", "Reranking did not return a result, so it used the search order."]);
  if (scenario === "cached") why.push(["cached", "Served from an answer stored at 24 Dec 2026, 13:58 UTC."]);
  why.push([
    "slowest_stage",
    `It took ${Math.floor(total / 1000)} ms. The slowest part was ${stageNames[slow.name]}, at ${Math.floor(slow.duration_us / 1000)} ms.`,
  ]);

  let end = 0;
  const time = stages.map((s) => {
    const charged = Math.max(0, s.start_us + s.duration_us - Math.max(s.start_us, end));
    end = Math.max(end, s.start_us + s.duration_us);
    return {
      stage: s.name,
      start_us: s.start_us,
      duration_us: s.duration_us,
      charged_us: charged,
      waiting_us: s.waiting_us ?? null,
      cost_nano: s.cost_nano,
    };
  });
  return {
    record,
    question: purged ? null : question,
    answer: purged ? null : answer,
    prompt:
      purged || !record.prompt
        ? null
        : `System: answer only from the passages.\n\n${packed.map((p) => `<<passage ${p.prompt_position}>>\n${body(numberOf(p.chunk_id))}\n<<end ${p.prompt_position}>>`).join("\n\n")}\n\nQuestion: ${question.slice(0, 200)}`,
    why: why.map(([code, sentence]) => ({ code, sentence })),
    release: { release_id: `rel-${n}`, number: n, live_now: n === 13 },
    asked_by: "Priya Shah",
    passages: Object.fromEntries(
      passages.map((p) => {
        const i = numberOf(p.chunk_id);
        // The earlier version said a different number.
        const said =
          p.chunk_id.endsWith("-v1") && i % 2 ? `${body(i)} It allowed one day more until 2025.` : body(i);
        const hidden = p.fate === "access_blocked" || p.fate === "removed";
        return [
          p.chunk_id,
          {
            title: p.fate === "access_blocked" ? null : title(i),
            text: hidden || purged ? null : said,
            context: hidden || purged ? "" : `Leave > ${title(i)}`,
          },
        ];
      }),
    ),
    time,
    unexplained_us: Math.max(0, total - time.reduce((sum, t) => sum + t.charged_us, 0)),
    question_marking: null,
    usual: ["one", "cached"].includes(scenario)
      ? null
      : {
          answers: 214,
          total_us: { p50: 1_020_000, p95: 1_900_000 },
          cost_nano: { p50: 88_000, p95: 140_000 },
          best_score: null,
          stages: { rerank: { p50: 120_000, p95: 210_000 }, generate: { p50: 800_000, p95: 1_400_000 } },
        },
    experiments:
      scenario === "answered"
        ? [{ trace_id: "t-strict", changed: "a refusal line of 0.950", outcome: "refused" }]
        : scenario === "previous"
          ? [{ trace_id: "t-answered", changed: "release 13's reranker", outcome: "answered" }]
          : [],
    parent: scenario === "strict" ? "t-answered" : null,
  };
}
