// The numbers on the overview, each from a recorded answer or run. One domain needs about ten
// requests, so they are read a few at a time and each figure appears as it arrives.
import { useEffect, useState } from "react";
import type { Analytics, DomainOverview, RunRow } from "../../../contracts/api";
import { DAY_MS, HOUR } from "../analytics/window";
import { get } from "../lib/api";
import type { Report } from "../lib/types";

const AT_ONCE = 6;
let busy = 0;
const waiting: (() => void)[] = [];

/** Twenty domains would otherwise ask two hundred things at once. */
async function inTurn<T>(work: () => Promise<T>): Promise<T> {
  while (busy >= AT_ONCE) await new Promise<void>((go) => waiting.push(go));
  busy += 1;
  try {
    return await work();
  } finally {
    busy -= 1;
    waiting.shift()?.();
  }
}

/** The last seven days and the seven before, from the same moment. */
export function weeks(now: number) {
  const week = 7 * DAY_MS;
  return {
    last: { from: new Date(now - week).toISOString(), to: new Date(now).toISOString() },
    before: { from: new Date(now - 2 * week).toISOString(), to: new Date(now - week).toISOString() },
  };
}
export type Weeks = ReturnType<typeof weeks>;

/** One measurement over one week. */
export interface Reading {
  values: Record<string, number | null>;
  samples: number;
  estimated: boolean;
}
export type Pair = [last: Reading, before: Reading];

/** How the newest finished test run scored the release people are getting. */
export interface Scored {
  run: RunRow;
  /** Share of the test questions right. Null when the run records none. */
  share: number | null;
  release: number | null;
  /** Whether that release is the one live now. */
  live: boolean;
  questions: number;
}

export interface Day {
  from: string;
  to: string;
  questions: number;
}

/** `undefined` while being read, `null` when it couldn't be. */
export interface Figures {
  time?: Pair | null;
  cost?: Pair | null;
  answered?: Pair | null;
  refused?: Pair | null;
  fortnight?: { days: Day[]; releases: Analytics["releases"] } | null;
  /** The newest finished run first, then the one before it. Empty when none has finished. */
  runs?: Scored[] | null;
}

const reading = (a: Analytics): Reading => {
  const total = a.total[0];
  return {
    values: total?.values ?? {},
    samples: total?.samples ?? 0,
    estimated: (total?.estimated ?? 0) > 0,
  };
};

/** Fourteen calendar days ending today, each with how many questions it had. */
export function days(data: Analytics, now: number): Day[] {
  const today = Math.floor(now / DAY_MS) * DAY_MS;
  const counted = new Map(data.points.map((p) => [Date.parse(p.start), p.rows[0]?.samples ?? 0]));
  return Array.from({ length: 14 }, (_, i) => {
    const at = today - (13 - i) * DAY_MS;
    return {
      from: new Date(at).toISOString(),
      to: new Date(at + DAY_MS - HOUR / 3600).toISOString(),
      questions: counted.get(at) ?? 0,
    };
  });
}

export function scored(run: RunRow, report: Report, live: number | null): Scored {
  const all = report.rows.find((r) => r.group === "all");
  // The live release's side if it took part, else the release that was on trial.
  const side = live !== null && run.live?.number === live ? "live" : "candidate";
  const release = run[side]?.number ?? null;
  return {
    run,
    share: all?.[side] ?? null,
    release,
    live: release === live,
    questions: all?.questions ?? 0,
  };
}

/** Finished runs, newest first. A run that stopped early decides nothing and scores nothing. */
export const finished = (runs: RunRow[]) =>
  runs
    .filter((r) => r.state === "complete")
    .sort((a, b) => (b.finished_at ?? b.started_at).localeCompare(a.finished_at ?? a.started_at));

export function useFigures(
  base: string,
  domain: DomainOverview,
  mayRead: boolean,
  weeks_: Weeks,
  now: number,
): Figures {
  const [figures, setFigures] = useState<Figures>({});
  const live = domain.live?.number ?? null;
  useEffect(() => {
    const gone = new AbortController();
    const set = <K extends keyof Figures>(key: K, work: Promise<Figures[K]>) =>
      work.then(
        (value) => !gone.signal.aborted && setFigures((f) => ({ ...f, [key]: value })),
        () => !gone.signal.aborted && setFigures((f) => ({ ...f, [key]: null })),
      );
    const read = <T>(path: string) => inTurn(() => get<T>(`${base}${path}`, gone.signal));
    const ask = (metric: string, range: { from: string; to: string }) =>
      read<Analytics>(`/analytics?${new URLSearchParams({ metric, by: "day", kind: "live", ...range })}`);
    const pair = async (metric: string): Promise<Pair> => {
      const [last, before] = await Promise.all([ask(metric, weeks_.last), ask(metric, weeks_.before)]);
      return [reading(last), reading(before)];
    };
    set("time", pair("time.total"));
    set("cost", pair("cost.answer"));
    set("answered", pair("outcome.answered"));
    set("refused", pair("outcome.refused"));
    set(
      "fortnight",
      ask("traffic.questions", { from: weeks_.before.from, to: weeks_.last.to }).then((a) => ({
        days: days(a, now),
        releases: a.releases,
      })),
    );
    if (mayRead)
      set(
        "runs",
        read<RunRow[]>("/runs").then((all) =>
          Promise.all(
            finished(all)
              .slice(0, 2)
              .map(async (run) => scored(run, await read<Report>(`/runs/${run.run_id}`), live)),
          ),
        ),
      );
    else setFigures((f) => ({ ...f, runs: null }));
    return () => gone.abort();
  }, [base, mayRead, live, weeks_, now]);
  return figures;
}
