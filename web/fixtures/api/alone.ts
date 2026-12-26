// Runs of one release, made up and shaped like the real ones: repeated questions, long hashes, and
// a run whose reranker ran out of time. Every figure is counted from the questions below.
import type { RefusalLine, RunRow } from "../../../contracts/api";
import type { Question, Report, Row, StageMetric } from "../../src/lib/types";

export const ALONE = ["alone", "alone-standin", "alone-stopped"] as const;
export type AloneRun = (typeof ALONE)[number];

const HASH = "8a6534afcd4e5175c130d017ee5c49ee993e1fdb0eac67bf4d6bad9a9cf11356";
const GROUPS: [string, string, number, boolean][] = [
  ["lookup", "Lookup", 46, false],
  ["numeric", "Numbers", 18, false],
  ["multi_step", "Multi-step", 22, false],
  ["comparison", "Comparison", 15, false],
  ["time_sensitive", "Time-sensitive", 18, false],
  ["conflicting_source", "Conflicting sources", 14, false],
  ["unanswerable", "Unanswerable", 67, true],
  ["access_restricted", "No access", 40, true],
];
const ASKED: Record<string, [string, string][]> = {
  lookup: [
    ["My son died last week. How many days am I allowed off?", "10 day"],
    ["my nan passed away. whats the bereavement leave for a grandparent", "3 day"],
    ["can i go to a mate from works funeral, is it paid and for how long", "1 day"],
  ],
  numeric: [["How much is the Grade 5 minimum?", "£41,200"]],
  multi_step: [
    ["I move to Grade 4 in March while acting up. Which rate is paid in April?", "Grade 4 minimum"],
  ],
  comparison: [["Do contractors get the same study leave as employees?", "No"]],
  time_sensitive: [["What was the mileage rate in June 2025?", "45 pence"]],
  conflicting_source: [["Is volunteering leave two days or three?", "3 day"]],
  // Worded as runs stored before the wording was settled have it, so nothing can lean on the words.
  unanswerable: [
    ["Can I bring my dog to the depot on a Saturday shift?", "refusal (the documents don't say)"],
  ],
  access_restricted: [["What did the pay panel decide about Grade 9 last month?", "Decline to answer"]],
};
/** Of each group in turn, how many failed and where. 72 wrong of 240 in all. */
const FAULTS: Record<string, [Question["lost_at"], number][]> = {
  lookup: [
    ["retrieval", 3],
    ["reranking", 4],
    ["generation", 2],
  ],
  numeric: [
    ["retrieval", 4],
    ["packing", 3],
    ["generation", 3],
  ],
  multi_step: [
    ["retrieval", 5],
    ["reranking", 4],
    ["packing", 3],
    ["generation", 2],
  ],
  comparison: [
    ["reranking", 3],
    ["generation", 3],
  ],
  time_sensitive: [
    ["retrieval", 3],
    ["generation", 2],
    [null, 1],
  ],
  conflicting_source: [
    ["generation", 4],
    ["refusal", 3],
  ],
  unanswerable: [
    ["refusal", 11],
    ["failed", 2],
  ],
  access_restricted: [
    ["access", 3],
    ["refusal", 4],
  ],
};

function questions(): Question[] {
  const out: Question[] = [];
  for (const [group, , size] of GROUPS) {
    const lost = (FAULTS[group] ?? []).flatMap(([at, n]) => Array<Question["lost_at"]>(n).fill(at));
    const asked = ASKED[group] as [string, string][];
    const refuse = group === "unanswerable" || group === "access_restricted";
    for (let i = 0; i < size; i++) {
      const [question, expected] = asked[i % asked.length] as [string, string];
      const wrong = i < lost.length;
      const at = wrong ? (lost[i] as Question["lost_at"]) : null;
      const timedOut = at === "reranking";
      const verdict = !wrong ? "right" : at === "failed" ? "failed" : at === null ? "unclear" : "wrong";
      out.push({
        question_id: `hr-policy-dev-${String(out.length + 1).padStart(4, "0")}`,
        question,
        groups: [group],
        expected,
        should_refuse: refuse,
        live: {
          verdict,
          // As from the real API: nothing is read from a refusal, or where there should be one.
          read:
            refuse || timedOut || at === "failed" || at === "refusal" || (wrong && at === null)
              ? ""
              : wrong
                ? "55, 1, 866634, 2"
                : expected,
          ...(at !== "failed" && { declined: refuse ? !wrong : timedOut || at === "refusal" }),
          trace_id: timedOut ? "t-degraded" : "t-answered",
          score: wrong ? 0 : 1,
        },
        candidate: { verdict: "not_run", read: "", trace_id: null, score: null },
        change: "not_compared",
        lost_at: at,
        not_compared_because: "result_missing",
      });
    }
  }
  return out;
}
const ALL = questions();

const share = (items: Question[]) => items.filter((q) => q.live.verdict === "right").length / items.length;

const metric = (
  stage: string,
  name: string,
  units: number,
  value: number | null,
  k: number | null = null,
): StageMetric => ({
  stage,
  metric: name,
  k,
  group: "all",
  units,
  value,
  method: value === null ? "none" : "wilson",
  lower: value === null ? null : Math.max(0, value - 1.96 * Math.sqrt((value * (1 - value)) / units)),
  upper: value === null ? null : Math.min(1, value + 1.96 * Math.sqrt((value * (1 - value)) / units)),
});

export function alone(
  run: AloneRun,
  data: "measured" | "fixture",
): { report: Report; questions: Question[] } {
  const stand = data === "fixture" || run === "alone-standin";
  const stopped = run === "alone-stopped";
  // A stopped run has answered only the first questions.
  const items = stopped ? ALL.filter((_, i) => i % 8 === 0) : ALL;
  const rows: Row[] = [["all", "All questions", items.length, false] as const, ...GROUPS].map(
    ([group, label, , critical]) => {
      const mine = items.filter((q) => group === "all" || q.groups.includes(group));
      return {
        group,
        label,
        critical,
        questions: mine.length,
        units: mine.length,
        live: mine.length ? share(mine) : null,
        candidate: null,
        change: null,
        lower: null,
        upper: null,
        alarm_upper: null,
        margin_bp: critical ? 500 : null,
        state: mine.length < 30 ? "too_few" : "unclear",
      };
    },
  );
  const n = items.length;
  const report: Report = {
    names: { organisation: "Halden Rail", domain: "HR policy", live: "13", candidate: null },
    run: {
      run_id: run,
      org_id: "org-halden",
      domain_id: "domain-hr",
      kind: "single",
      state: stopped ? "incomplete" : "complete",
      live_release: "rel-13",
      candidate_release: null,
      test_set: "dev",
      test_set_version: HASH,
      generated_share_bp: 10_000,
      accepted_share_bp: run === "alone" ? 2_500 : 0,
      judge_version: null,
      metric_version: "1",
      code_version: "pelorant-platform 0.1.0, pelorant-evals 0.1.0",
      seed: 615219904,
      hardware: stand
        ? "STUB MODELS: not a quality result (Linux aarch64, 10 cores)"
        : "Linux aarch64, 10 cores",
      started_at: "2026-12-25T05:22:03Z",
      finished_at: stopped ? null : "2026-12-25T05:26:01Z",
      cost_nano: stand ? 0 : 61_400_000,
      sealed_looks: 0,
      data: stand ? "fixture" : "measured",
      traffic: "test_set",
      trace_complete_bp: 9541,
      ...(stopped && { incomplete_reason: "Priya Shah stopped it." }),
    },
    config: {
      schema_version: 1,
      mode: "improve",
      primary_metric: "answer.correct",
      margin_bp: 500,
      critical_groups: [
        { group: "unanswerable", margin_bp: 500 },
        { group: "access_restricted", margin_bp: 500 },
      ],
      max_units: 240,
      min_units: 100,
      look_every: 100,
      seed: 615219904,
      latency_budget_ms: 10_000,
      latency_margin_bp: 500,
      cost_budget_nano_per_answer: 2_000_000,
      label_share_bp: 0,
      hard_checks: ["isolation", "deleted_content", "invented_sources", "cost_budget"],
    },
    decision: null,
    judge: null,
    rows,
    stage_metrics: {
      candidate: [],
      live: [
        metric("retrieval", "retrieval.recall_at_k", 133, 0.8534, 10),
        metric("retrieval", "retrieval.ndcg_at_10", 133, 0.7062),
        metric("retrieval", "retrieval.mrr", 133, 0.6671),
        // A difference, from -1 to 1, so its interval isn't a share's.
        {
          ...metric("reranking", "rerank.ndcg_change", 128, 0.1612),
          lower: 0.1128,
          upper: 0.2104,
          method: "bootstrap",
        },
        metric("reranking", "rerank.demoted", 128, 0.0195),
        metric("context", "context.evidence_recall", 133, 0.9286),
        metric("context", "context.wasted_tokens", 133, 0.8629),
        metric("answer", "answer.correct", n, share(items)),
        metric("answer", "answer.supported", 0, null),
        metric("refusal", "refusal.wrong_refusal", 133, 0.0376),
        metric("refusal", "refusal.wrong_answer", 107, 0.1402),
        metric("speed", "speed.over_budget", n, 0),
      ],
    },
    manifest_changes: [],
    hard_checks: [
      {
        check: "isolation",
        state: "pass",
        attempts: 2_600,
        detail: `2,360 attempts in the suite and ${n} answers of this run: no passage crossed a boundary.`,
      },
      {
        check: "deleted_content",
        state: "not_run",
        detail: "This version of Pelorant hasn't been through the isolation tests.",
      },
      {
        check: "invented_sources",
        state: "pass",
        attempts: n,
        detail: "Every source shown was in its prompt.",
      },
      {
        check: "cost_budget",
        state: stand ? "not_run" : "pass",
        ...(!stand && { attempts: n }),
        detail: stand ? "There is no price for the stand-in model." : "$0.00026 an answer, against $0.0020.",
      },
    ],
    questions_changed: { fixed: 0, introduced: 0, still_failing: 0, still_right: 0 },
    speed_cost: [
      {
        measure: "Time to the full answer, 95th percentile",
        unit: "ms",
        live: 1827,
        candidate: null,
        budget: 10_000,
      },
      {
        measure: "Cost per answer",
        unit: "nano_usd",
        live: stand ? 0 : 256_000,
        candidate: null,
        budget: 2_000_000,
      },
      { measure: "Tokens sent per answer", unit: "tokens", live: 1536, candidate: null, budget: null },
    ],
    on_time: {
      budget_ms: 10_000,
      margin_bp: 500,
      units: n,
      live: 1,
      candidate: null,
      change: null,
      lower: null,
      upper: null,
      alarm_upper: null,
    },
    updated_at: "2026-12-25T05:26:01Z",
  };
  return { report, questions: items };
}

export function aloneRow(run: AloneRun, data: "measured" | "fixture"): RunRow {
  const { report } = alone(run, data);
  return {
    run_id: run,
    kind: "single",
    state: report.run.state,
    live: { release_id: "rel-13", number: 13 },
    candidate: null,
    decision: null,
    stage: null,
    test_set: "dev",
    units: report.rows[0]?.units ?? 0,
    max_units: 240,
    change: null,
    lower: null,
    upper: null,
    worst_group: null,
    reasons: [],
    started_at: report.run.started_at,
    finished_at: report.run.finished_at,
    cost_nano: report.run.cost_nano,
    data: report.run.data,
  };
}

/** A number from 0 to 1 that is the same every time for the same question. */
const spread = (n: number) => Math.abs(Math.sin(n * 12.9898) * 43758.5453) % 1;

/** What every refusal line would have done with a run's answers, counted the way the server counts. */
export function refusalLine(run: AloneRun, data: "measured" | "fixture"): RefusalLine {
  const { report, questions } = alone(run, data);
  const asked = questions.map((q, i) => {
    const { should_refuse } = q;
    // Unanswerable questions mostly find weak passages, the others strong ones, with some overlap.
    const score = Math.round(
      (should_refuse ? 0.04 + spread(i) ** 2 * 0.6 : 0.95 - spread(i) ** 2 * 0.65) * 1e6,
    );
    const unscored = q.lost_at === "reranking" || q.live.verdict === "failed";
    return { q, should_refuse, score: unscored ? null : score };
  });
  const counts = (line: number) => {
    const out = { line, right: 0, wrong_shown: 0, wrongly_refused: 0, failed: 0 };
    for (const { q, should_refuse, score } of asked) {
      if (score !== null && score < line) out[should_refuse ? "right" : "wrongly_refused"] += 1;
      else if (q.live.verdict === "right") out.right += 1;
      else if (q.live.verdict === "failed") out.failed += 1;
      else
        out[q.live.read === "Declined to answer" && !should_refuse ? "wrongly_refused" : "wrong_shown"] += 1;
    }
    return out;
  };
  const scores = asked.flatMap((a) => (a.score === null ? [] : [a.score]));
  const lines = [...new Set([...scores, Math.max(...scores) + 1])].sort((a, b) => a - b).map(counts);
  const best = lines.reduce((a, b) =>
    b.right > a.right || (b.right === a.right && b.wrong_shown < a.wrong_shown) ? b : a,
  );
  // The release has no line, so "as tested" has none either.
  const now = { ...counts(0), line: null };
  const gain = (best.right - now.right) / asked.length;
  // The stand-in's scores say nothing, so its example is the case where no line is clearly better.
  const clear = report.run.data === "measured";
  return {
    run_id: run,
    release: { release_id: "rel-13", number: 13 },
    data: report.run.data,
    questions: asked.length,
    out_of_reach: 0,
    without_score: asked.length - scores.length,
    line_now: null,
    lowest_line: null,
    now,
    lines,
    suggested: {
      line: best.line,
      counts: best,
      gain: clear ? gain - 0.004 : 0.004,
      lower: clear ? gain - 0.03 : -0.012,
      upper: clear ? gain + 0.022 : 0.02,
      clear,
    },
    points: asked.flatMap(({ q, should_refuse, score }) =>
      score === null
        ? []
        : [
            {
              question_id: q.question_id,
              trace_id: q.live.trace_id as string,
              score,
              should_refuse,
              right: q.live.verdict === "right",
            },
          ],
    ),
  };
}
