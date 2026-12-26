// One question at a time, with the sentence that answers it. A number always comes with how many
// answers it was worked out from.
import type { Analytics, Measured } from "../../../contracts/api";
import { count, measure, NOT_MEASURED } from "../lib/format";
import { score } from "../lib/say";

export const QUESTIONS = [
  ["time.total", "How long do answers take?"],
  ["time.first_token", "How long until the first words?"],
  ["time.stage", "Where does the time go?"],
  ["time.gateway", "How much time is our own?"],
  ["traffic.questions", "How many questions are asked?"],
  ["outcome.answered", "How often is a question answered?"],
  ["outcome.refused", "How often is a question refused?"],
  ["outcome.incomplete", "How often does an answer stop early?"],
  ["outcome.error", "How often does a request fail?"],
  ["outcome.degraded", "How often does a step fail and get replaced?"],
  ["cost.answer", "What does an answer cost?"],
  ["tokens.input", "How much is sent to the model?"],
  ["tokens.output", "How much does the model write?"],
  ["tokens.cached", "How much of the prompt was cached?"],
  ["score.best", "How strong is the best evidence?"],
  ["rerank.changed_prompt", "How often does reranking change what is sent?"],
  ["cache.hit", "How often is a stored answer used?"],
  ["check.unclear", "How often can a check not decide?"],
] as const;

export function amount(value: number | null | undefined, unit: string): string {
  if (value === null || value === undefined) return NOT_MEASURED;
  if (unit === "ms") return `${value > 0 && value < 10 ? value.toFixed(1) : count(Math.round(value))} ms`;
  if (unit === "share") return `${(value * 100).toFixed(1)}%`;
  if (unit === "nano_dollars") return value === 0 ? "$0" : measure(value, "nano_usd");
  if (unit === "score") return score(value);
  return count(Math.round(value));
}

/** Which of a measurement's values is drawn, and the one drawn beside it. */
export function series(unit: string, values: Record<string, number | null>): [main: string, upper?: string] {
  if ("p50" in values) return "p95" in values ? ["p50", "p95"] : ["p50"];
  if ("share" in values) return ["share"];
  return [unit === "count" ? "sum" : "mean"];
}

const from = (samples: number) => `From ${count(samples)} ${samples === 1 ? "answer" : "answers"}.`;

/** The answer to the question, in words. */
export function answer(data: Analytics): string {
  const rows = data.total.filter((r) => r.samples > 0);
  const first = rows[0];
  if (!first) return `${NOT_MEASURED}: ${data.total[0]?.reason ?? "no answers in this period"}.`;
  const v = first.values;
  const say = (x: number | null | undefined) => amount(x, data.unit);
  if (data.metric === "time.stage") {
    const slowest = [...rows].sort((a, b) => (b.values.p50 ?? 0) - (a.values.p50 ?? 0))[0] as Measured;
    return `${slowest.stage ?? ""}|The typical answer spends longest there: ${say(slowest.values.p50)}. ${from(slowest.samples)}`;
  }
  if (data.metric === "traffic.questions") return `${say(v.sum)} questions in this period.`;
  if (data.unit === "share") return `${say(v.share)} of the time. ${from(first.samples)}`;
  if (data.unit === "nano_dollars")
    return `${say(v.mean)} on average, ${say(v.sum)} in all. ${from(first.samples)}`;
  return `Half take ${say(v.p50)} or less, and 19 in 20 take ${say(v.p95)} or less. ${from(first.samples)}`.replace(
    /take/g,
    data.unit === "tokens" ? "use" : data.unit === "score" ? "score" : "take",
  );
}

/** The top of the axis: a round number at or above the largest value. */
export function ceiling(values: number[], unit: string): number {
  const top = Math.max(0, ...values);
  if (unit === "share") return 1;
  if (top === 0) return 1;
  const step = 10 ** Math.floor(Math.log10(top));
  return Math.ceil(top / step) * step;
}

/** Releases that went live on the same day share one mark, or their names print over each other. */
export function wentLive(releases: Analytics["releases"]): { day: number; label: string }[] {
  const days = new Map<number, number[]>();
  for (const r of [...releases].sort((a, b) => a.live_from.localeCompare(b.live_from))) {
    const day = Math.floor(Date.parse(r.live_from) / 86_400_000) * 86_400_000;
    days.set(day, [...(days.get(day) ?? []), r.number]);
  }
  return [...days].map(([day, numbers]) => ({
    day,
    label: numbers.length === 1 ? `Release ${numbers[0]}` : `Releases ${numbers.join(", then ")}`,
  }));
}
