// One question, answered in words, then drawn over time with release changes marked and its spread
// beside it. Every point and bar opens the answers behind it.
import { getRouteApi, Link } from "@tanstack/react-router";
import { useEffect, useState } from "react";
import type { Analytics, Measured, TraceView } from "../../../contracts/api";
import { Page } from "../app/Page";
import { useScope } from "../app/scope";
import { get } from "../lib/api";
import { count, moment } from "../lib/format";
import { cost, stageName } from "../lib/say";
import { words } from "../lib/words";
import { Choice } from "../ui/parts";
import type { Asked } from "./load";
import { amount, answer, ceiling, QUESTIONS, series, spent, wentLive } from "./model";
import { DAY_MS, HOUR, type Window } from "./window";
import "../styles/work.css";

const route = getRouteApi("/d/$domain/analytics");

const PERIODS = [
  ["fit", "the time that has answers"],
  ["1", "the last 24 hours"],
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
const HOURLY = new Intl.DateTimeFormat("en-GB", {
  day: "numeric",
  month: "short",
  hour: "2-digit",
  minute: "2-digit",
  timeZone: "UTC",
});
const W = 1000;
const H = 260;

function Over({
  data,
  stage,
  window,
  open,
}: {
  data: Analytics;
  stage: string | null;
  window: Window;
  open: (b: Behind) => void;
}) {
  const step = window.by === "hour" ? HOUR : DAY_MS;
  const when = window.by === "hour" ? HOURLY : DAY;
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
  // Whole steps at both ends, so the first and last points sit inside the drawing. A fitted
  // period begins at its first answer, not at the start of that day.
  const first = window.fitted ? points.find((p) => p.row?.samples)?.at : undefined;
  const start = first ?? Math.floor(Date.parse(data.from) / step) * step;
  const span = Math.max(step, Math.ceil(Date.parse(data.to) / step) * step - start);
  // A step is drawn at its middle.
  const x = (at: number) => Math.min(100, Math.max(0, ((at + step / 2 - start) / span) * 100));
  const shown = points.filter((p) => p.at >= start);
  const y = (v: number) => 100 - (v / top) * 100;
  const path = (key: string) =>
    shown
      .map((p, i) => {
        const v = value(p.row, key);
        if (v === null) return "";
        const joined = i > 0 && value(shown[i - 1]?.row, key) !== null;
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
          {wentLive(
            data.releases.filter((r) => Date.parse(r.live_from) >= start),
            step,
          ).map(({ at: moment, label }) => {
            const at = x(moment);
            return (
              // Near the right edge the name is written before the line, so it stays in the drawing.
              <span
                key={moment}
                className="went-live"
                data-end={at > 80 || undefined}
                style={at > 80 ? { right: `${100 - at}%` } : { left: `${at}%` }}
              >
                {label}
              </span>
            );
          })}
          {shown.map((p) => {
            const v = value(p.row, main);
            if (v === null || !p.row) return null;
            const row = p.row;
            const label = `${when.format(p.at)}: ${amount(v, data.unit)}${upper ? `, 19 in 20 ${amount(value(row, upper), data.unit)}` : ""}, from ${count(row.samples)} answers`;
            return (
              <button
                key={p.at}
                type="button"
                className="point"
                style={{ left: `${x(p.at)}%`, top: `${y(v)}%` }}
                aria-label={label}
                title={label}
                onClick={() => open({ title: when.format(p.at), ids: row.trace_ids, total: row.behind })}
              />
            );
          })}
        </div>
        <div className="counts" aria-hidden="true">
          {shown.map((p) => (
            <i
              key={p.at}
              style={{ left: `${x(p.at)}%`, height: `${((p.row?.samples ?? 0) / most) * 100}%` }}
            />
          ))}
        </div>
      </div>
      <p className="ends">
        <span>{when.format(start)}</span>
        <span>
          Bars underneath: answers each {window.by}. The tallest is {count(most)}.
        </span>
        <span>{when.format(Date.parse(data.to))}</span>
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

/** Which calls the money went to, added up from the traces of the dearest answers. */
function Money({ money }: { money: Analytics }) {
  const { base } = useScope();
  const total = money.total[0];
  const ids = total?.trace_ids ?? [];
  const [read, setRead] = useState<{ of: string; records: Parameters<typeof spent>[0] }>();
  const key = ids.join();
  useEffect(() => {
    const gone = new AbortController();
    const wanted = key ? key.split(",") : [];
    // An answer this role may not open is left out, and the count beside the table says so.
    void Promise.allSettled(wanted.map((id) => get<TraceView>(`${base}/traces/${id}`, gone.signal))).then(
      (all) => {
        if (gone.signal.aborted) return;
        const records = all.flatMap((r) =>
          r.status === "fulfilled" ? [r.value.record as unknown as Parameters<typeof spent>[0][number]] : [],
        );
        setRead({ of: key, records });
      },
    );
    return () => gone.abort();
  }, [base, key]);
  const jobs = read?.of === key ? spent(read.records) : undefined;
  const most = Math.max(1, ...(jobs ?? []).map((j) => j.nano));
  return (
    <section className="money" aria-label="Money, by call">
      <h2>Money, by call</h2>
      {!total?.samples ? (
        <p>Not measured: {total?.reason ?? "no answers in this period"}.</p>
      ) : (
        <>
          <p className="money-sum">
            {amount(total.values.sum, money.unit)} in all, {amount(total.values.mean, money.unit)} an answer.
          </p>
          {jobs === undefined ? (
            <p role="status" className="sub">
              Adding up the calls.
            </p>
          ) : (
            <>
              <table className="plain">
                <thead>
                  <tr>
                    <th scope="col">Call</th>
                    <th scope="col" className="num">
                      Calls
                    </th>
                    <th scope="col" className="num">
                      Tokens in and out
                    </th>
                    <th scope="col" className="num">
                      Cost
                    </th>
                  </tr>
                </thead>
                <tbody>
                  {jobs.map((j) => (
                    <tr key={j.job}>
                      <th scope="row">
                        {words(j.job)}
                        <span className="of" aria-hidden="true">
                          <i style={{ width: `${(j.nano / most) * 100}%` }} />
                        </span>
                      </th>
                      <td className="num">{count(j.calls)}</td>
                      <td className="num">
                        {count(j.input)} / {count(j.output)}
                      </td>
                      <td className="num">
                        {j.estimated && "about "}
                        {cost(j.nano)}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
              <p className="sub">
                From the calls of {count(read?.records.length ?? 0)} of {count(total.behind)} answers
                {total.behind > (read?.records.length ?? 0) && ", the dearest first"}.
              </p>
            </>
          )}
        </>
      )}
    </section>
  );
}

const PARTS: Record<string, string> = {
  p50: "Half were at or under",
  p95: "19 in 20 were at or under",
  share: "Share of answers",
  sum: "In all",
  mean: "On average",
};

/** Two releases on one measurement. It counts; it does not judge. */
function SideBySide({ sides, numbers }: { sides: [Analytics, Analytics]; numbers: [number, number] }) {
  const { domain } = useScope();
  const [one, two] = sides;
  const stages = [...new Set([...one.total, ...two.total].map((r) => r.stage))];
  const of = (data: Analytics, stage: string | null | undefined) =>
    data.total.find((r) => r.stage === stage && r.samples > 0);
  const keys =
    one.metric === "cost.answer"
      ? ["mean", "p95", "sum"]
      : series(one.unit, (one.total[0] ?? two.total[0])?.values ?? {}).filter((k) => k !== undefined);
  return (
    <section className="sides" aria-label="Two releases side by side">
      <table className="plain">
        <thead>
          <tr>
            <th scope="col">Measured</th>
            {numbers.map((n) => (
              <th key={n} scope="col">
                Release {n}
              </th>
            ))}
          </tr>
        </thead>
        {stages.map((stage) => {
          const rows = sides.map((s) => of(s, stage)) as [Measured | undefined, Measured | undefined];
          return (
            <tbody key={stage ?? "all"}>
              {stage && (
                <tr className="stage-row">
                  <th scope="rowgroup" colSpan={3}>
                    {stageName(stage)}
                  </th>
                </tr>
              )}
              {keys.map((key) => {
                const top = Math.max(1e-9, ...rows.map((r) => r?.values[key] ?? 0));
                return (
                  <tr key={key}>
                    <th scope="row">{PARTS[key] ?? key}</th>
                    {rows.map((r, i) => (
                      <td key={numbers[i]}>
                        {amount(r?.values[key], one.unit)}
                        <span className="of" aria-hidden="true">
                          <i style={{ width: `${((r?.values[key] ?? 0) / top) * 100}%` }} />
                        </span>
                      </td>
                    ))}
                  </tr>
                );
              })}
              <tr className="sample">
                <th scope="row">Answers counted</th>
                {rows.map((r, i) => (
                  <td key={numbers[i]}>{count(r?.samples ?? 0)}</td>
                ))}
              </tr>
            </tbody>
          );
        })}
      </table>
      <p className="sub">
        Side by side, not a test: the two answered different questions at different times, so neither is shown
        to be better. An eval run on one test set can show that.{" "}
        <Link to="/d/$domain/reports" params={{ domain: domain.slug }}>
          Open reports
        </Link>
      </p>
    </section>
  );
}

export default function AnalyticsPage() {
  const { data, other, money, releases, window } = route.useLoaderData();
  const search = route.useSearch();
  const navigate = route.useNavigate();
  const { domain } = useScope();
  const [behind, setBehind] = useState<Behind | null>(null);
  const set = (next: Asked) => {
    setBehind(null);
    const search_ = Object.fromEntries(Object.entries({ ...search, ...next }).filter(([, v]) => v));
    void navigate({ search: search_, replace: true });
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
  const answering = releases.filter((r) => r.state !== "building" && r.state !== "failed");
  const numberOf = (id?: string) => releases.find((r) => r.release_id === id)?.number;
  const pick = (skip?: string) =>
    answering.filter((r) => r.release_id !== skip).map((r) => [r.release_id, `Release ${r.number}`] as const);
  const first = numberOf(search.a);
  const second = numberOf(search.b);
  const sides = other && first !== undefined && second !== undefined;
  return (
    <Page crumbs={[{ label: "Analytics" }]}>
      <h1 className="screen-title answer-h">
        <Choice
          name="Question"
          value={data.metric}
          options={QUESTIONS}
          onPick={(m) => set({ m, stage: "" })}
        />
      </h1>
      {!sides && (
        <p className="answer">
          {split < 0 ? said : `${stageName(said.slice(0, split))}. ${said.slice(split + 1)}`}
        </p>
      )}
      <p className="sentence">
        <span>Over</span>
        <Choice
          name="Period"
          value={search.days ?? "fit"}
          options={PERIODS}
          onPick={(days) => set({ days: days === "fit" ? "" : days })}
        />
        <span>counting</span>
        <Choice
          name="Which answers"
          value={search.kind ?? "live"}
          options={[
            ["live", "people's questions"],
            ["eval", "test questions"],
            ["all", "people's and test questions"],
          ]}
          onPick={(kind) => set({ kind: kind === "live" ? "" : kind })}
        />
        {answering.length > 0 && (
          <>
            <span>for</span>
            <Choice
              name="Release"
              value={search.a ?? ""}
              options={[["", "every release"], ...pick()]}
              onPick={(a) => set({ a, b: a && a !== search.b ? (search.b ?? "") : "" })}
            />
          </>
        )}
        {search.a && answering.length > 1 && (
          <>
            <span>beside</span>
            <Choice
              name="Release beside it"
              value={search.b ?? ""}
              options={[["", "nothing"], ...pick(search.a)]}
              onPick={(b) => set({ b })}
            />
          </>
        )}
        {!sides && missing > 0 && (
          <span className="sub">
            {count(missing)} {missing === 1 ? "answer" : "answers"} had no record of this.
          </span>
        )}
        {!sides && estimated > 0 && (
          <span className="sub">
            {count(estimated)} {estimated === 1 ? "is an estimate" : "are estimates"}, not the provider's
            figures.
          </span>
        )}
        {data.read < data.matched && (
          <span className="sub">
            The newest {count(data.read)} of {count(data.matched)} answers were read.
          </span>
        )}
      </p>
      {sides && <SideBySide sides={[data, other]} numbers={[first, second]} />}
      {!sides && data.metric === "time.stage" && (
        <>
          <div className="spent">
            <section aria-label="Time, by stage">
              <h2>Time, by stage</h2>
              {ranked.length === 0 ? (
                <p>Not measured: {data.total[0]?.reason ?? "no answers in this period"}.</p>
              ) : (
                <>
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
                </>
              )}
            </section>
            {money && <Money money={money} />}
          </div>
          {measured && stage && (
            <div className="drawn">
              <h2>{stageName(stage)} over time</h2>
              <Over data={data} stage={stage} window={window} open={setBehind} />
            </div>
          )}
        </>
      )}
      {!sides && data.metric !== "time.stage" && measured && (
        <div className="drawn" data-spread={data.histogram !== null || undefined}>
          <Over data={data} stage={null} window={window} open={setBehind} />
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
