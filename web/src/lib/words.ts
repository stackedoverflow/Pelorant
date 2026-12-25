import type { Change, LostAt, Row } from "./types";

export const LOST_AT: Record<LostAt, string> = {
  retrieval: "Not found by search",
  access: "Blocked by access rules",
  reranking: "Dropped by reranking",
  packing: "Left out of the prompt",
  refusal: "Refusal check got it wrong",
  generation: "Wrong answer from good evidence",
  failed: "The request failed",
  cache: "Wrong answer from the cache",
};

export const CHANGE: Record<Change, string> = {
  introduced: "Newly broken",
  still_failing: "Still failing",
  fixed: "Fixed",
  still_right: "Still right",
  not_compared: "Not compared",
};

const CHECKS: Record<string, string> = {
  isolation: "Tenant isolation",
  deleted_content: "Deleted content stays gone",
  invented_sources: "No invented sources",
  access: "Access rules",
};

const sentence = (text: string) => text.charAt(0).toUpperCase() + text.slice(1).replaceAll("_", " ");

export const checkName = (check: string) => CHECKS[check] ?? sentence(check);

export const groupName = (group: string, rows: Row[]) =>
  rows.find((row) => row.group === group)?.label ?? sentence(group);

export const METRICS: Record<string, string> = {
  "answer.correct": "Right answers",
  "answer.supported": "Answers supported by their sources",
};
export const metricName = (metric: string) => METRICS[metric] ?? metric;
