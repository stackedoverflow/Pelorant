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

/** The record's `refusal` covers two opposite mistakes; the expected answer says which happened. */
export function lostKey({ lost_at, expected }: Pick<Question, "lost_at" | "expected">): LostKey | null {
  if (lost_at !== "refusal") return lost_at;
  return expected === "Decline to answer" ? "answered" : "declined";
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
export const groupName = named({
  access_restricted: "No access",
  multi_step: "Multi-step",
  numeric: "Numbers",
  time_sensitive: "Time-sensitive",
  conflicting_source: "Conflicting sources",
});

export const checkName = named({
  isolation: "Tenant isolation",
  deleted_content: "Deleted content stays gone",
  invented_sources: "No invented sources",
});

export const metricName = named({
  "answer.correct": "Right answers",
  "answer.supported": "Answers supported by their sources",
  "retrieval.recall_at_k": "Search found the evidence",
  "rerank.promoted": "Reranking moved evidence up",
  "context.evidence_recall": "Evidence reached the prompt",
  "citation.recall": "Claims carry the right citation",
  "trace.complete": "Trace recorded every stage",
});

export const settingName = named({
  "reranker.keep": "Passages kept after reranking",
  token_budget: "Prompt token budget",
  "prompt.sha256": "Prompt text",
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
