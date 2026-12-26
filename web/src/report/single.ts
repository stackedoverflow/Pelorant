// The sums behind the report for a run of one release. Each comes from the stored report or its
// questions; nothing is estimated here.
import type { Question, Report } from "../lib/types";
import { LOST, type LostKey, lostKey } from "../lib/words";

/** In the order an answer is made, so the list reads as the path through the system. */
const PATH: LostKey[] = [
  "retrieval",
  "access",
  "reranking",
  "packing",
  "answered",
  "declined",
  "generation",
  "cache",
  "failed",
];
export type Fault = LostKey | "unrecorded";
export const FAULT: Record<Fault, string> = { ...LOST, unrecorded: "Where it failed wasn't recorded" };

export const faultOf = (q: Question): Fault => lostKey(q) ?? "unrecorded";
export const failed = (items: Question[]) =>
  items.filter((q) => q.live.verdict !== "right" && q.live.verdict !== "not_run");

export function faults(items: Question[]): { key: Fault; count: number }[] {
  const tally = new Map<Fault, number>();
  for (const q of items) tally.set(faultOf(q), (tally.get(faultOf(q)) ?? 0) + 1);
  return [...PATH, "unrecorded" as const].flatMap((key) => {
    const count = tally.get(key);
    return count ? [{ key, count }] : [];
  });
}

/** Right answers over every question, with the interval the run stored for that share. */
export function overall(report: Report) {
  const row = report.rows.find((r) => r.group === "all");
  const measure = report.stage_metrics.live.find((m) => m.metric === "answer.correct" && m.group === "all");
  const share = row?.live ?? measure?.value ?? null;
  const questions = row?.questions ?? 0;
  return {
    share,
    lower: measure?.lower ?? null,
    upper: measure?.upper ?? null,
    questions,
    right: share === null ? null : Math.round(share * questions),
  };
}

/** The groups, weakest first. Those too small to judge come after the rest. */
export const groups = (report: Report) =>
  report.rows
    .filter((r) => r.group !== "all")
    .sort(
      (a, b) =>
        Number(a.state === "too_few") - Number(b.state === "too_few") || (a.live ?? 1) - (b.live ?? 1),
    );
