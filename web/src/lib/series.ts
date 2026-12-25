import type { Interval, Look, Report, Row } from "./types";

export const LATENCY = "latency";
export const ALL = "all";

export const seriesKey = (i: Pick<Interval, "series" | "group">) =>
  i.series === "primary" ? ALL : i.series === "latency" ? LATENCY : (i.group ?? "");

export const atLook = (look: Look | undefined, key: string) =>
  look?.intervals.find((i) => seriesKey(i) === key);

/** The series the gate acts on. Everything else in the report is shown for context. */
export function gatedKeys(report: Report): string[] {
  const last = report.decision?.looks.at(-1);
  if (last) return last.intervals.map(seriesKey);
  return [ALL, ...(report.config?.critical_groups.map((g) => g.group) ?? [])];
}

export function seriesName(key: string, report: Report): string {
  if (key === LATENCY) {
    const budget = report.on_time?.budget_ms ?? report.config?.latency_budget_ms;
    return budget
      ? `Answered within ${budget.toLocaleString("en-GB")} ms`
      : "Answered within the time budget";
  }
  return report.rows.find((r) => r.group === key)?.label ?? key;
}

export function alarmFired(report: Report, key: string): boolean {
  const code = key === ALL ? "alarm_primary" : key === LATENCY ? "alarm_latency" : "alarm_group";
  return (
    report.decision?.reasons.some(
      (r) => r.code === code && r.met && (code !== "alarm_group" || r.group === key),
    ) ?? false
  );
}

/** A judge that may not decide gave these scores, so nothing on screen may claim a result from them. */
export const notJudged = (report: Report) => report.rows.some((r) => r.state === "not_judged");

export const isRunning = ({ run }: Report) => run.state === "running" || run.state === "queued";

/** The series to look at first: the one whose alarm fired, else the first still short of its line. */
export function decidingSeries(report: Report): string {
  const keys = gatedKeys(report);
  const fired = keys.find((key) => alarmFired(report, key));
  if (fired) return fired;
  if (report.decision?.decision === "promote" || notJudged(report)) return ALL;
  const open = report.decision?.reasons.find(
    (r) => (r.code === "primary_above_line" || r.code === "group_above_line") && !r.met,
  );
  return open?.group && keys.includes(open.group) ? open.group : ALL;
}

/** One line of the plot, whether it comes from a report row, a look or both. */
export interface PlotRow {
  key: string;
  label: string;
  critical: boolean;
  /** How much the row matters: the headline, a series the gate acts on, or context. */
  weight: "headline" | "decides" | "context";
  judged: boolean;
  /** Results are still arriving, so a line not yet cleared may still be. */
  running: boolean;
  questions: number | null;
  live: number | null;
  candidate: number | null;
  estimate: number | null;
  lower: number | null;
  upper: number | null;
  /** Set only where the stricter bound decided the result. */
  alarm: number | null;
  line: number | null;
  tooFew: boolean;
  /** A replayed look holds nothing about this row. */
  absent: boolean;
}

// Ordered by the final record, so rows never trade places while looks are replayed.
const worstFirst = (a: Row, b: Row) =>
  Number(a.state === "too_few") - Number(b.state === "too_few") || (a.change ?? 0) - (b.change ?? 0);

/** `look` replays an earlier look. Undefined means the final record. */
export function plotRows(report: Report, look?: number): { gated: PlotRow[]; context: PlotRow[] } {
  const { config, on_time: speed } = report;
  const looks = report.decision?.looks ?? [];
  const replay = look !== undefined && look < looks.length ? looks[look - 1] : undefined;
  const source = replay ?? looks.at(-1);
  const gated = new Set(gatedKeys(report));

  const fromRow = (row: Row): PlotRow => {
    const past = atLook(replay, row.group);
    const margin = row.group === ALL ? (config?.mode === "no_worse" ? config.margin_bp : 0) : row.margin_bp;
    const line = atLook(source, row.group)?.line ?? (margin === null ? null : -margin / 10_000);
    const tooFew = row.state === "too_few" && !replay;
    // Values only the final record holds are dropped in a replay, so they can't pose as earlier ones.
    const final = <T>(value: T) => (replay ? null : value);
    return {
      key: row.group,
      label: row.label,
      critical: row.critical,
      weight: row.group === ALL ? "headline" : gated.has(row.group) ? "decides" : "context",
      judged: !notJudged(report),
      running: isRunning(report),
      questions: final(row.questions),
      live: final(row.live),
      candidate: final(row.candidate),
      estimate: replay ? (past?.mean ?? null) : row.change,
      lower: replay ? (past?.lower ?? null) : tooFew ? null : row.lower,
      upper: replay ? (past?.upper ?? null) : tooFew ? null : row.upper,
      alarm: !replay && alarmFired(report, row.group) ? row.alarm_upper : null,
      line,
      tooFew,
      absent: replay !== undefined && past === undefined,
    };
  };

  const rows = [...report.rows].sort(worstFirst).map(fromRow);
  const deciding = [
    ...rows.filter((r) => r.weight === "headline"),
    ...rows.filter((r) => r.weight === "decides"),
  ];
  const past = atLook(replay, LATENCY);
  if (speed || atLook(source, LATENCY)) {
    const now = replay ? past : speed;
    deciding.push({
      key: LATENCY,
      label: seriesName(LATENCY, report),
      critical: false,
      weight: "decides",
      judged: true,
      running: isRunning(report),
      questions: null,
      live: replay ? null : (speed?.live ?? null),
      candidate: replay ? null : (speed?.candidate ?? null),
      estimate: replay ? (past?.mean ?? null) : (speed?.change ?? null),
      lower: now?.lower ?? null,
      upper: now?.upper ?? null,
      alarm: !replay && alarmFired(report, LATENCY) ? (speed?.alarm_upper ?? null) : null,
      line: atLook(source, LATENCY)?.line ?? (speed ? -speed.margin_bp / 10_000 : null),
      tooFew: false,
      absent: false,
    });
  }
  return { gated: deciding, context: rows.filter((r) => r.weight === "context") };
}

export type Standing = "clears" | "misses" | "alarm" | "not_judged" | null;

/** How a deciding row stands against its own line. Uses the unrounded bound, like the gate. */
export function standing(row: PlotRow): Standing {
  if (row.weight === "context" || row.line === null) return null;
  if (row.alarm !== null) return "alarm";
  if (!row.judged) return "not_judged";
  // Speed has no promotion condition, only its alarm.
  if (row.key === LATENCY || row.lower === null) return null;
  return row.lower > row.line ? "clears" : "misses";
}

const STANDING = { clears: "✓ Cleared", misses: "Not cleared", alarm: "✕ Alarm", not_judged: "Not judged" };

export function standingWord(row: PlotRow): string {
  const state = standing(row);
  if (state === null) return "";
  return state === "misses" && row.running ? "Not cleared yet" : STANDING[state];
}
