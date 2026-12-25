import type { Interval, Look, Report, Row } from "./types";

/** The series the gate acts on. Everything else in the report is shown for context. */
export const LATENCY = "latency";
export const ALL = "all";

export const seriesKey = (i: Interval) =>
  i.series === "primary" ? ALL : i.series === "latency" ? LATENCY : (i.group ?? "");

export const atLook = (look: Look | undefined, key: string) =>
  look?.intervals.find((i) => seriesKey(i) === key);

export function gatedKeys(report: Report): string[] {
  const last = report.decision?.looks.at(-1);
  if (last) return last.intervals.map(seriesKey);
  return [ALL, ...(report.config?.critical_groups.map((g) => g.group) ?? [])];
}

export function seriesName(key: string, report: Report): string {
  if (key === LATENCY) {
    const budget = report.config?.latency_budget_ms;
    return budget ? `Answers within ${budget.toLocaleString("en-GB")} ms` : "Answers within the time budget";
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

/** One line of the plot, whether it comes from a report row, a look or both. */
export interface PlotRow {
  key: string;
  label: string;
  critical: boolean;
  gated: boolean;
  questions: number | null;
  units: number | null;
  live: number | null;
  candidate: number | null;
  estimate: number | null;
  lower: number | null;
  upper: number | null;
  /** Set only where the stricter bound decided the result. */
  alarm: number | null;
  line: number | null;
  tooFew: boolean;
  replayed: boolean;
}

const worstFirst = (a: PlotRow, b: PlotRow) =>
  Number(a.tooFew) - Number(b.tooFew) || (a.estimate ?? 0) - (b.estimate ?? 0);

/** `look` replays an earlier look. Undefined means the final record. */
export function plotRows(report: Report, look?: number): { gated: PlotRow[]; context: PlotRow[] } {
  const looks = report.decision?.looks ?? [];
  const replay = look !== undefined && look < looks.length ? looks[look - 1] : undefined;
  const source = replay ?? looks.at(-1);
  const gatedSet = new Set(gatedKeys(report));

  const fromRow = (row: Row): PlotRow => {
    const gated = gatedSet.has(row.group);
    const past = replay && gated ? atLook(replay, row.group) : undefined;
    const last = atLook(source, row.group);
    const config = report.config;
    const line =
      last?.line ??
      (row.group === ALL && config
        ? config.mode === "improve"
          ? 0
          : -config.margin_bp / 10_000
        : row.margin_bp === null
          ? null
          : -row.margin_bp / 10_000);
    const tooFew = row.state === "too_few" && !replay;
    return {
      key: row.group,
      label: row.label,
      critical: row.critical,
      gated,
      questions: replay ? null : row.questions,
      // Only gated series are recorded look by look. A final count must not pose as an earlier one.
      units: replay ? (past?.units ?? null) : row.units,
      live: replay ? null : row.live,
      candidate: replay ? null : row.candidate,
      estimate: replay ? (past?.mean ?? null) : row.change,
      lower: replay ? (past?.lower ?? null) : tooFew ? null : row.lower,
      upper: replay ? (past?.upper ?? null) : tooFew ? null : row.upper,
      alarm: alarmFired(report, row.group) && !replay ? (last?.alarm_upper ?? row.alarm_upper) : null,
      line,
      tooFew,
      replayed: replay !== undefined,
    };
  };

  const rows = report.rows.map(fromRow);
  const primary = rows.filter((r) => r.key === ALL);
  const critical = rows.filter((r) => r.critical).sort(worstFirst);
  const gated = [...primary, ...critical];
  const speed = atLook(source, LATENCY);
  if (speed) {
    gated.push({
      key: LATENCY,
      label: seriesName(LATENCY, report),
      critical: false,
      gated: true,
      questions: null,
      units: speed.units,
      live: null,
      candidate: null,
      estimate: speed.mean,
      lower: speed.lower,
      upper: speed.upper,
      alarm: alarmFired(report, LATENCY) && !replay ? speed.alarm_upper : null,
      line: speed.line,
      tooFew: false,
      replayed: replay !== undefined,
    });
  }
  return { gated, context: rows.filter((r) => r.key !== ALL && !r.critical).sort(worstFirst) };
}

export type Standing = "clears" | "misses" | "alarm" | null;

/** How a gated row stands against its own line. Uses the unrounded bound, like the gate. */
export function standing(row: PlotRow): Standing {
  if (!row.gated || row.line === null) return null;
  if (row.alarm !== null) return "alarm";
  // Speed has no promotion condition, only its alarm.
  if (row.key === LATENCY) return null;
  if (row.lower === null) return null;
  return row.lower > row.line ? "clears" : "misses";
}
