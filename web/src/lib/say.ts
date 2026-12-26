// Words for what a trace holds. Sentences come from the contract, filled from the record.
import codes from "../../../contracts/why-codes.json";
import shared from "../../../contracts/words.json";
import { count, measure } from "./format";
import type { Fate, StageName } from "./record";

export const STAGE: Record<StageName, string> = shared.stages;

export const stageName = (name: string) => STAGE[name as StageName] ?? name.replaceAll("_", " ");

export const FATE: Record<Fate, string> = {
  cited: "Cited",
  in_prompt: "In the prompt, not cited",
  over_budget: "Left out, the prompt was full",
  duplicate: "Duplicate of another passage",
  dropped_by_reranker: "Dropped by reranking",
  not_retrieved_far_enough: "Ranked below the cut",
  access_blocked: "Blocked by the second access check",
  removed: "Removed from the library",
};

export const OUTCOME = {
  answered: "Answered",
  refused: "Refused",
  incomplete: "Stopped early",
  access_removed: "Withdrawn",
  error: "Failed",
} as const;

/** The line a release has before anyone tunes it (releases.md). Nothing is under it. */
export const NEVER_REFUSES = -100_000_000;
export const NOT_TUNED = "Refusal threshold not tuned";

/** Scores are millionths. */
export const score = (millionths: number | null) =>
  millionths === null ? "No score" : (millionths / 1e6).toFixed(3).replace("-", "−");

export const ms = (us: number) => {
  const value = us / 1000;
  return `${value >= 10 || value === 0 ? count(Math.round(value)) : value.toFixed(1)} ms`;
};

export const cost = (nano: number) => (nano === 0 ? "$0" : measure(nano, "nano_usd"));

const SENTENCES: Record<string, string> = codes;

/** A code from the gateway as a sentence. An unknown code shows itself, never an empty line. */
export function sentence(why: { code: string; values: Record<string, string | number> }): string {
  const template = SENTENCES[why.code];
  if (!template) return `Reason code “${why.code}”.`;
  return template.replace(/\{(\w+)\}/g, (_, key: string) => {
    const value = why.values[key];
    if (value === undefined) return "an unknown value";
    if (key === "score" || key === "line") return score(Number(value));
    if (key === "stage") return stageName(String(value));
    if (key === "reason") return String(value).replaceAll("_", " ");
    return typeof value === "number" ? count(value) : value;
  });
}
