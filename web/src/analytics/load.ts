import type { Analytics, ReleaseRow } from "../../../contracts/api";
import { can, type Scope } from "../app/scope";
import { get } from "../lib/api";
import { chosen, DAY_MS, fit } from "./window";

export interface Asked {
  m?: string;
  days?: string;
  stage?: string;
  /** Whose questions are counted: "eval" for test runs, "all" for both. People's own when absent. */
  kind?: string;
  /** A release to look at alone, and one to set beside it. */
  a?: string;
  b?: string;
}

/** How far back a fitted period looks for the first answer. */
const FURTHEST = 90 * DAY_MS;

export async function loadAnalytics(scope: Scope, asked: Asked, now = Date.now()) {
  const ask = (metric: string, by: string, from: number, release?: string) => {
    const query = new URLSearchParams({ metric, by, from: new Date(from).toISOString() });
    if (release) query.set("release", release);
    const kind = asked.kind ?? "live";
    if (kind !== "all") query.set("kind", kind);
    return get<Analytics>(`${scope.base}/analytics?${query}`);
  };
  const window = asked.days
    ? chosen(Number(asked.days), now)
    : fit(await ask("traffic.questions", "day", now - FURTHEST), now);
  const metric = asked.m ?? "time.total";
  const of = (release?: string, name = metric) => ask(name, window.by, window.from, release);
  const [data, other, money, releases] = await Promise.all([
    of(asked.a),
    asked.a && asked.b ? of(asked.b) : null,
    // Time by stage is shown with the money beside it.
    metric === "time.stage" ? of(asked.a, "cost.answer") : null,
    can(scope, "eval.read") ? get<ReleaseRow[]>(`${scope.base}/releases`) : [],
  ]);
  return { data, other, money, releases, window };
}
