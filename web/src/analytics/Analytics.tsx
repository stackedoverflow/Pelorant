// One question, answered in words, then drawn over time with release changes marked and its spread
// beside it. Every point and bar opens the answers behind it.
import { getRouteApi, Link } from "@tanstack/react-router";
import { useState } from "react";
import type { Analytics, Measured } from "../../../contracts/api";
import { Page } from "../app/Page";
import { useScope } from "../app/scope";
import { count, moment } from "../lib/format";
import { stageName } from "../lib/say";
import { Choice } from "../ui/parts";
import { amount, answer, ceiling, QUESTIONS, series } from "./model";
import "../styles/work.css";

const route = getRouteApi("/d/$domain/analytics");

export const DAYS = [
  ["7", "the last 7 days"],
  ["30", "the last 30 days"],
  ["90", "the last 90 days"],
] as const;

interface Behind {
  title: string;
  ids: string[];
  total: number;
}

const DAY = new Intl.DateTimeFormat("en-GB", { day: "numeric", month: "short", timeZone: "UTC" });
const DAY_MS = 86_400_000;
const W = 1000;
const H = 260;

function Over({ data, stage, open }: { data: Analytics; stage: string | null; open: (b: Behind) => void }) {
  const points = data.points.map((p) => ({
    at: Date.parse(p.start),
    row: p.rows.find((r) => r.stage === stage),
  }));
  const [main, upper] = series(data.unit, data.total[0]?.values ?? {});
  const value = (row: Measured | undefined, key: string) => (row?.samples ? (row.values[key] ?? null) : null);
  const top = ceiling(
    points.flatMap((p) => [value(p.row, main), upper ? value(p.row, upper) : null]).filter((v) => v !== null),
    data.unit,
  );
  // Whole days at both ends, so the first and last day's points sit inside the drawing.
  const start = Math.floor(Date.parse(data.from) / DAY_MS) * DAY_MS;
  const span = Math.max(1, Math.ceil(Date.parse(data.to) / DAY_MS) * DAY_MS - start);
  // A day is drawn at its middle.
  const x = (at: number) => Math.min(100, Math.max(0, ((at + DAY_MS / 2 - start) / span) * 100));
  const y = (v: number) => 100 - (v / top) * 100;
  const path = (key: string) =>
    points
      .map((p, i) => {
        const v = value(p.row, key);
        if (v === null) return "";
        const joined = i > 0 && value(points[i - 1]?.row, key) !== null;
        return `${joined ? "L" : "M"}${(x(p.at) * W) / 100},${(y(v) * H) / 100}`;
      })
      .join("");
  const most = Math.max(1, ...points.map((p) => p.row?.samples ?? 0));
  const names = {
    p50: "Half were at or under",
    p95: "19 in 20 were at or under",
    share: "Share",
    sum: "Total",
    mean: "Average",
  };
  return (
    <figure className="over">
      <figcaption className="key">
        <span data-line="main">{names[main as keyof typeof names] ?? main}</span>
        {upper && <span data-line="upper">{names[upper as keyof typeof names] ?? upper}</span>}
        {data.releases.length > 0 && <span data-line="release">A release went live</span>}
      </figcaption>
      <div className="chart">
        <div className="scale" aria-hidden="true">
          <span>{amount(top, data.unit)}</span>
          <span>{amount(top / 2, data.unit)}</span>
          <span>{amount(0, data.unit)}</span>
        </div>
        <div className="drawing">
          <svg viewBox={`0 0 ${W} ${H}`} preserveAspectRatio="none" aria-hidden="true">
            {[0, H / 2, H].map((at) => (
              <line key={at} className="grid" x1="0" x2={W} y1={at} y2={at} />
            ))}
            <path className="main" d={path(main)} />
            {upper && <path className="upper" d={path(upper)} />}
          </svg>
          {data.releases.map((r) => {
            const at = x(Date.parse(r.live_from) - DAY_MS / 2);
            return (
              // Near the right edge the name is written before the line, so it stays in the drawing.
              <span
                key={r.release_id}
                className="went-live"
                data-end={at > 80 || undefined}
                style={at > 80 ? { right: `${100 - at}%` } : { left: `${at}%` }}
              >
                Release {r.number}
              </span>
            );
          })}
          {points.map((p) => {
            const v = value(p.row, main);
            if (v === null || !p.row) return null;
            const row = p.row;
            const label = `${DAY.format(p.at)}: ${amount(v, data.unit)}${upper ? `, 19 in 20 ${amount(value(row, upper), data.unit)}` : ""}, from ${count(row.samples)} answers`;
            return (
              <button
                key={p.at}
                type="button"
                className="point"
                style={{ left: `${x(p.at)}%`, top: `${y(v)}%` }}
                aria-label={label}
                title={label}
                onClick={() => open({ title: DAY.format(p.at), ids: row.trace_ids, total: row.behind })}
              />
            );
          })}
        </div>
        <div className="counts" aria-hidden="true">
          {points.map((p) => (
            <i
              key={p.at}
              style={{ left: `${x(p.at)}%`, height: `${((p.row?.samples ?? 0) / most) * 100}%` }}
            />
          ))}
        </div>
      </div>
      <p className="ends">
        <span>{DAY.format(start)}</span>
        <span>Bars underneath: answers each day. The tallest is {count(most)}.</span>
        <span>{DAY.format(Date.parse(data.to))}</span>
      </p>
    </figure>
  );
}

function Spread({ data, open }: { data: Analytics; open: (b: Behind) => void }) {
  const bars = data.histogram?.bars ?? [];
  // Empty bars at either end say nothing about the spread.
  const first = bars.findIndex((b) => b.count > 0);
  if (first < 0) return null;
  const last = bars.findLastIndex((b) => b.count > 0);
  const most = Math.max(...bars.map((b) => b.count));
  return (
    <figure className="spread">
      <figcaption>How they spread</figcaption>
      <ul>
        {bars.slice(first, last + 1).map((b) => {
          const range =
            b.upper === null
              ? `${amount(b.lower, data.unit)} and over`
              : `under ${amount(b.upper, data.unit)}`;
          return (
            <li key={b.lower}>
              <button
                type="button"
                disabled={b.count === 0}
                onClick={() => open({ title: range, ids: b.trace_ids, total: b.count })}
              >
                <span>{range}</span>
                <i style={{ width: `${(b.count / most) * 100}%` }} />
                <span>{count(b.count)}</span>
                <span className="sr-only">answers</span>
              </button>
            </li>
          );
        })}
      </ul>
    </figure>
  );
}

export default function AnalyticsPage() {
  const data = route.useLoaderData();
  const search = route.useSearch();
  const navigate = route.useNavigate();
  const { domain } = useScope();
  const [behind, setBehind] = useState<Behind | null>(null);
  const set = (next: Partial<typeof search>) => {
    setBehind(null);
    void navigate({ search: { ...search, ...next }, replace: true });
  };
  const stages = data.total.flatMap((r) => (r.stage && r.samples > 0 ? [r] : []));
  const ranked = [...stages].sort((a, b) => (b.values.p50 ?? 0) - (a.values.p50 ?? 0));
  const stage = data.metric === "time.stage" ? (search.stage ?? ranked[0]?.stage ?? null) : null;
  const said = answer(data);
  const split = said.indexOf("|");
  const measured = data.total.some((r) => r.samples > 0);
  const missing = data.total.reduce((n, r) => Math.max(n, r.missing), 0);
  const estimated = data.total.reduce((n, r) => Math.max(n, r.estimated), 0);
  const longest = Math.max(1e-9, ...ranked.map((r) => r.values.p95 ?? 0));
  return (
    <Page crumbs={[{ label: "Analytics" }]}>
      <h1 className="screen-title answer-h">
        <Choice
          name="Question"
          value={data.metric}
          options={QUESTIONS}
          onPick={(m) => void navigate({ search: { ...(search.days && { days: search.days }), m } })}
        />
      </h1>
      <p className="answer">
        {split < 0 ? said : `${stageName(said.slice(0, split))}. ${said.slice(split + 1)}`}
      </p>
      <p className="sentence">
        <span>Over</span>
        <Choice name="Period" value={search.days ?? "30"} options={DAYS} onPick={(days) => set({ days })} />
        {missing > 0 && <span className="sub">{count(missing)} answers had no record of this.</span>}
        {estimated > 0 && (
          <span className="sub">{count(estimated)} are estimates, not the provider's figures.</span>
        )}
        {data.read < data.matched && (
          <span className="sub">
            The newest {count(data.read)} of {count(data.matched)} answers were read.
          </span>
        )}
      </p>
      {measured && (
        <div className="drawn" data-spread={data.histogram !== null || undefined}>
          {data.metric === "time.stage" ? (
            <div>
              <ul className="stage-ranks">
                {ranked.map((r) => (
                  <li key={r.stage}>
                    <button
                      type="button"
                      aria-pressed={r.stage === stage}
                      onClick={() => set({ stage: r.stage as string })}
                    >
                      <span>{stageName(r.stage as string)}</span>
                      <span className="track">
                        <i style={{ width: `${((r.values.p95 ?? 0) / longest) * 100}%` }} />
                        <b style={{ width: `${((r.values.p50 ?? 0) / longest) * 100}%` }} />
                      </span>
                      <span>
                        {amount(r.values.p50, data.unit)}{" "}
                        <span className="sub">{amount(r.values.p95, data.unit)}</span>
                      </span>
                    </button>
                  </li>
                ))}
              </ul>
              <p className="sub">
                Solid: half were at or under. Pale: 19 in 20. Choose a stage to see it over time.
              </p>
              {stage && <h2>{stageName(stage)} over time</h2>}
              <Over data={data} stage={stage} open={setBehind} />
            </div>
          ) : (
            <Over data={data} stage={null} open={setBehind} />
          )}
          <Spread data={data} open={setBehind} />
        </div>
      )}
      {behind && (
        <section className="behind" aria-label="Answers behind it">
          <h2>
            {behind.title}: {count(behind.total)} {behind.total === 1 ? "answer" : "answers"}
          </h2>
          {behind.total > behind.ids.length && (
            <p className="sub">The first {count(behind.ids.length)} of them:</p>
          )}
          <ul className="rows">
            {behind.ids.map((id) => (
              <li key={id}>
                <Link to="/d/$domain/traces/$trace" params={{ domain: domain.slug, trace: id }}>
                  <code>{id}</code>
                </Link>
              </li>
            ))}
          </ul>
        </section>
      )}
      <p className="sub">
        From {moment(data.from)} to {moment(data.to)}.
      </p>
    </Page>
  );
}
