import measures from "../../../contracts/metrics.json";
import shared from "../../../contracts/words.json";
import type { Change, Question, Report } from "./types";

export const LOST = {
  retrieval: "Not found by search",
  access: "Blocked by access rules",
  reranking: "Dropped by reranking",
  packing: "Left out of the prompt",
  answered: "Answered what it should have declined",
  declined: "Declined with the evidence in hand",
  generation: "Written wrong from good evidence",
  failed: "The request failed",
  cache: "A stored answer was wrong",
};
export type LostKey = keyof typeof LOST;

/**
 * The record's `refusal` covers two opposite mistakes; `should_refuse` says which happened. The expected
 * answer's words are for people and are never compared.
 */
export function lostKey({
  lost_at,
  should_refuse,
}: Pick<Question, "lost_at" | "should_refuse">): LostKey | null {
  if (lost_at !== "refusal") return lost_at;
  return should_refuse ? "answered" : "declined";
}

export const CHANGE: Record<Change, string> = {
  introduced: "Newly broken",
  still_failing: "Still wrong",
  fixed: "Fixed",
  still_right: "Still right",
  not_compared: "Not compared",
};

/** An uncalibrated judge's marks are not results, so they are never called fixed or broken. */
export const MARKED: Record<Change, string> = {
  introduced: "Marked down",
  still_failing: "Marked wrong for both",
  fixed: "Marked up",
  still_right: "Marked right for both",
  not_compared: "Not compared",
};
export const changeName = (change: Change, judged: boolean) => (judged ? CHANGE : MARKED)[change];

export const NOT_COMPARED = {
  not_reached: "The gate decided, or the run stopped, before reaching it.",
  result_missing: "Only one release has a result for it.",
};

const sentence = (code: string) => {
  const text = code.replace(/[_.]/g, " ");
  return text.charAt(0).toUpperCase() + text.slice(1);
};
const named = (names: Record<string, string>) => (code: string) => names[code] ?? sentence(code);

/** A question group by its key, for places that hold a gate reason and no report row. */
export const groupName = named(shared.groups);

export const checkName = named({
  isolation: "Kept apart from other organisations",
  deleted_content: "Deleted content stays gone",
  invented_sources: "No invented sources",
  cost_budget: "Cost limit",
});

/** A check named inside a sentence, where its heading wouldn't read. */
export const checkPhrase = (code: string) =>
  code === "isolation" ? "check that keeps organisations apart" : `${checkName(code).toLowerCase()} check`;

/** contracts/metrics.json is the one list of measures: what each is called and which way is better. */
const METRICS = measures.metrics as unknown as Record<
  string,
  { label: string; better: "higher" | "lower"; range: [number, number] }
>;

/** A measure's name, with the cut-off the run actually used. */
export function metricName(code: string, k: number | null = null): string {
  const name = METRICS[code]?.label ?? sentence(code);
  return k === null ? name : name.replace("top k", `top ${k}`);
}
export const lowerIsBetter = (code: string) => METRICS[code]?.better === "lower";
/** A measure that can go below zero is a difference, not a share of anything. */
export const isDifference = (code: string) => (METRICS[code]?.range[0] ?? 0) < 0;

export const settingName = named({
  "reranker.keep": "Passages kept after reranking",
  token_budget: "Prompt token budget",
  "prompt.sha256": "Prompt text",
  refusal_threshold: "Refusal threshold",
  "chunker.max_tokens": "Longest passage, in tokens",
  "index_settings.dense_limit": "Passages searched by meaning",
  "index_settings.keyword_limit": "Passages searched by words",
  "index_settings.hnsw_ef": "Meaning search effort",
  "fusion.k": "Fusion constant",
  "fusion.dense_weight_bp": "Weight of search by meaning",
  "fusion.keyword_weight_bp": "Weight of search by words",
  "reranker.degraded_policy": "When reranking fails",
  "generation.max_output_tokens": "Longest answer, in tokens",
  "generation.reasoning": "Reasoning effort",
});

/** Releases are called by their numbers everywhere, with plain words where a number is missing. */
export const releases = ({ names }: Report) => ({
  live: names.live ? `release ${names.live}` : "the live release",
  next: names.candidate ? `release ${names.candidate}` : "the new release",
  Live: names.live ? `Release ${names.live}` : "Live release",
  Next: names.candidate ? `Release ${names.candidate}` : "New release",
});

/** A code from the record that has no sentence of its own, at least readable. */
export const words = (code: string) => code.replaceAll("_", " ").replace(/^./, (c) => c.toUpperCase());

const STAGES_OF_WORK: Record<string, string> = {
  parse: "Reading",
  chunk: "Cutting into passages",
  embed: "Embedding passages",
  verify: "Checking the count",
};
/** What a job is doing, from its short code. */
export const workName = (code: string) => STAGES_OF_WORK[code] ?? words(code);

/** A run the stand-in model answered is a real run whose answers mean nothing, so no score is read from it. */
export const STAND_IN = "Stand-in model";
export const STAND_IN_MEANS =
  "The stand-in model wrote these answers. The run is real, but the answers mean nothing, so no score here is a result.";

export const SETS: Record<string, string> = {
  dev: "tuning questions",
  sealed: "sealed questions",
  regression: "regression questions",
  adversarial: "attack questions",
};

/** What a run is called wherever it is listed. */
export const runName = (run: {
  kind: string;
  candidate: { number: number } | null;
  live: { number: number } | null;
}) =>
  run.kind === "single"
    ? `Release ${run.live?.number ?? "?"} tested alone`
    : `Release ${run.candidate?.number ?? "?"} against ${run.live?.number ?? "none"}`;
