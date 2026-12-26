// Which stretch of time a chart covers. Left to itself it covers the time that has answers, by
// the hour when that is short, so one busy morning isn't drawn as one dot at the edge of a month.
import type { Analytics } from "../../../contracts/api";

export const HOUR = 3_600_000;
export const DAY_MS = 24 * HOUR;
/** Under this many days of answers, hours say more than days. */
const BY_HOUR = 3 * DAY_MS;

export interface Window {
  from: number;
  by: "hour" | "day";
  /** Chosen from the data, so the drawing starts at the first answer. */
  fitted: boolean;
}

export function chosen(days: number, now: number): Window {
  return { from: now - days * DAY_MS, by: days * DAY_MS <= BY_HOUR ? "hour" : "day", fitted: false };
}

/** From a count of questions by day: the window that holds them all. A month if there are none. */
export function fit(probe: Analytics, now: number): Window {
  const first = probe.points.find((p) => p.rows.some((r) => r.samples > 0));
  if (!first) return chosen(30, now);
  const from = Date.parse(first.start);
  return { from, by: now - from <= BY_HOUR ? "hour" : "day", fitted: true };
}
