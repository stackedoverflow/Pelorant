// One figure each, with the week before and the way to what it was counted from.
import { Link } from "@tanstack/react-router";
import { count, interval, measure, moment, NOT_MEASURED, percent, points } from "../lib/format";
import type { Pair, Scored } from "./figures";
import { against } from "./model";
import type { Looked } from "./Overview";

const DAY = new Intl.DateTimeFormat("en-GB", { day: "numeric", month: "short", timeZone: "UTC" });

/** How many answers the week's figures are from. */
export function Counted({ looked }: { looked: Looked }) {
  const { time } = looked.figures;
  if (!time) return pending(time);
  const [last] = time;
  return (
    <span className="figure">
      <Answers looked={looked} week="last">
        {count(last.samples)}
      </Answers>
    </span>
  );
}

/** What a figure says while it is read, or when it couldn't be. */
function pending(value: unknown) {
  if (value === undefined) return <span className="sub">Reading</span>;
  if (value === null) return <span className="sub">Couldn't be read. Reload to try again.</span>;
  return null;
}

/** The answers behind a figure: that week's real questions. */
function Answers({
  looked,
  week,
  filter,
  children,
}: {
  looked: Looked;
  week: "last" | "before";
  filter?: Record<string, string>;
  children: React.ReactNode;
}) {
  const range = looked.weeks[week];
  return (
    <Link
      to="/d/$domain/answers"
      params={{ domain: looked.d.slug }}
      search={{ kind: "live", ...filter, ...range } as never}
    >
      {children}
    </Link>
  );
}

const Samples = ({ n }: { n: number }) => (
  <span className="sub">
    from {count(n)} {n === 1 ? "answer" : "answers"}
  </span>
);

/** A week's figure as the big number, and under it the week before and the change. */
function Weekly({
  looked,
  pair,
  value,
  write,
  change,
  metric,
  filter,
  short,
}: {
  /** In a register row: the figure and which way it moved. The row says from how many. */
  short?: boolean | undefined;
  looked: Looked;
  pair: Pair | null | undefined;
  value: string;
  write: (v: number) => string;
  change: [more: string, less: string, unit: (d: number) => string];
  metric?: string;
  filter?: Record<string, string>;
}) {
  if (!pair) return pending(pair);
  const [last, before] = pair;
  const now = last.samples ? (last.values[value] ?? null) : null;
  const then = before.samples ? (before.values[value] ?? null) : null;
  const shown = now === null ? NOT_MEASURED : `${last.estimated ? "about " : ""}${write(now)}`;
  return (
    <>
      <span className="figure">
        {now === null ? (
          shown
        ) : metric ? (
          <Link
            to="/d/$domain/analytics"
            params={{ domain: looked.d.slug }}
            search={{ m: metric, days: "7", kind: "live" }}
          >
            {shown}
          </Link>
        ) : (
          <Answers looked={looked} week="last" filter={filter ?? {}}>
            {shown}
          </Answers>
        )}
      </span>
      {!short && <Samples n={last.samples} />}
      <span className="before">
        {then === null ? (
          "No answers the week before"
        ) : short ? (
          <Answers looked={looked} week="before" filter={filter ?? {}}>
            {now === null ? `was ${write(then)}` : against(now, then, ...change)}
          </Answers>
        ) : (
          <>
            <Answers looked={looked} week="before" filter={filter ?? {}}>
              {write(then)} the week before
            </Answers>
            {now !== null && `, ${against(now, then, ...change)}`}
          </>
        )}
      </span>
    </>
  );
}

const ms = (v: number) => measure(Math.round(v), "ms");

type Cell = { looked: Looked; short?: boolean };

export const Fast = ({ looked, short }: Cell) => (
  <Weekly
    short={short}
    looked={looked}
    pair={looked.figures.time}
    value="p50"
    write={ms}
    change={["slower", "faster", ms]}
    metric="time.total"
  />
);

export const Slow = ({ looked, short }: Cell) => (
  <Weekly
    short={short}
    looked={looked}
    pair={looked.figures.time}
    value="p95"
    write={ms}
    change={["slower", "faster", ms]}
    metric="time.total"
  />
);

export const Cost = ({ looked, short }: Cell) => (
  <Weekly
    short={short}
    looked={looked}
    pair={looked.figures.cost}
    value="sum"
    write={(v) => (v === 0 ? "$0" : measure(v, "nano_usd"))}
    change={["more", "less", (d) => measure(d, "nano_usd")]}
    metric="cost.answer"
  />
);

export const Share = ({ looked, short, of }: Cell & { of: "answered" | "refused" }) => (
  <Weekly
    short={short}
    looked={looked}
    pair={looked.figures[of]}
    value="share"
    write={percent}
    change={["more", "less", (d) => `${(d * 100).toFixed(1)} points`]}
    filter={{ outcome: of }}
  />
);

const VERDICT: Record<string, string> = {
  promote: "passed the gate",
  roll_back: "rejected by the gate",
  hold: "held by the gate",
};

function RunLink({
  looked,
  scored,
  children,
}: {
  looked: Looked;
  scored: Scored;
  children: React.ReactNode;
}) {
  return (
    <Link to="/d/$domain/reports/$run" params={{ domain: looked.d.slug, run: scored.run.run_id }}>
      {children}
    </Link>
  );
}

export function Right({ looked, short }: { looked: Looked; short?: boolean }) {
  const { runs } = looked.figures;
  if (!looked.may("eval.read")) return <span className="sub">Your role can't see test runs.</span>;
  if (!runs) return pending(runs);
  const [newest, previous] = runs;
  if (!newest || newest.share === null)
    return (
      <>
        <span className="figure">{NOT_MEASURED}</span>
        <span className="sub">
          {newest ? "The newest run records no score. " : "No test run has finished. "}
          <Link to="/d/$domain/tests" params={{ domain: looked.d.slug }}>
            {looked.may("eval.run") ? "Run a test" : "See the test sets"}
          </Link>
        </span>
      </>
    );
  const { run } = newest;
  if (run.data === "fixture")
    return (
      <>
        <span className="figure">{NOT_MEASURED}</span>
        <span className="sub">
          No real model has been tested yet. {!short && "The newest run used the stand-in model. "}
          <RunLink looked={looked} scored={newest}>
            See that run
          </RunLink>
        </span>
      </>
    );
  if (short)
    return (
      <>
        <span className="figure">
          <RunLink looked={looked} scored={newest}>
            {percent(newest.share)}
          </RunLink>
        </span>
        <span className="before">
          {!newest.live && `Release ${newest.release}, not live. `}
          {previous?.share != null && previous.run.data !== "fixture" && `was ${percent(previous.share)}`}
        </span>
      </>
    );
  return (
    <>
      <span className="figure">
        <RunLink looked={looked} scored={newest}>
          {percent(newest.share)} right
        </RunLink>
      </span>
      <span className="sub">
        {!newest.live && `Release ${newest.release}, not the one live. `}
        {count(newest.questions)} test questions, {DAY.format(Date.parse(run.finished_at ?? run.started_at))}.
      </span>
      {run.change !== null && run.lower !== null && run.upper !== null && (
        <span className="before">
          Release {run.candidate?.number} against {run.live?.number}: {points(run.change)} points (
          {interval(run.lower, run.upper)}), {VERDICT[run.decision ?? ""] ?? "inconclusive"}.
        </span>
      )}
      <span className="before">
        {previous?.share != null && previous.run.data !== "fixture" ? (
          <RunLink looked={looked} scored={previous}>
            {percent(previous.share)} in the run before
          </RunLink>
        ) : (
          "No earlier run with a real model"
        )}
      </span>
    </>
  );
}

const ROWS = [
  ["Is it right?", "Test questions answered right", (l: Looked) => <Right looked={l} />],
  ["Is it fast?", "Half of answers take this or less", (l: Looked) => <Fast looked={l} />],
  ["", "1 in 20 takes longer than this", (l: Looked) => <Slow looked={l} />],
  ["What does it cost?", "All answers, last 7 days", (l: Looked) => <Cost looked={l} />],
  ["Who gets an answer?", "Questions answered", (l: Looked) => <Share looked={l} of="answered" />],
  ["", "Questions refused", (l: Looked) => <Share looked={l} of="refused" />],
] as const;

export function Ledger({ looked }: { looked: Looked }) {
  return (
    <dl className="ledger">
      {ROWS.map(([question, meaning, cell]) => (
        <div key={meaning} data-first={question ? "" : undefined}>
          <dt>
            {question && <b>{question}</b>}
            <span>{meaning}</span>
          </dt>
          <dd>{cell(looked)}</dd>
        </div>
      ))}
    </dl>
  );
}

const WENT_SHOWN = 4;

/** Two weeks of questions, day by day, with the days a release went live. */
export function Fortnight({ looked }: { looked: Looked }) {
  const data = looked.figures.fortnight;
  if (!data) return <div className="fortnight">{pending(data)}</div>;
  const { days, releases } = data;
  const most = Math.max(1, ...days.map((d) => d.questions));
  const total = (from: number, to: number) => days.slice(from, to).reduce((n, d) => n + d.questions, 0);
  return (
    <figure className="fortnight">
      <figcaption>
        <b>Questions each day</b>
        <span className="sub">
          {count(total(7, 14))} in the last 7 days, {count(total(0, 7))} in the 7 before.
        </span>
      </figcaption>
      <ol>
        {days.map((d, i) => {
          const live = releases.filter((r) => r.live_from >= d.from.slice(0, 10) && r.live_from < d.to);
          const label = `${DAY.format(Date.parse(d.from))}: ${count(d.questions)} ${d.questions === 1 ? "question" : "questions"}`;
          return (
            <li key={d.from} data-week={i === 7 ? "new" : undefined}>
              <span className="day-release">
                {/* Several in a day are listed below, so the mark only counts them. */}
                {live.length === 1 ? live[0]?.number : live.length > 1 && `${live.length} releases`}
              </span>
              {d.questions > 0 ? (
                <Link
                  to="/d/$domain/answers"
                  params={{ domain: looked.d.slug }}
                  search={{ kind: "live", from: d.from, to: d.to } as never}
                  aria-label={label}
                  title={label}
                >
                  <i style={{ height: `${(d.questions / most) * 100}%` }} />
                </Link>
              ) : (
                <span title={label} />
              )}
            </li>
          );
        })}
      </ol>
      <p className="ends" aria-hidden="true">
        <span>{DAY.format(Date.parse(days[0]?.from ?? ""))}</span>
        <span>{DAY.format(Date.parse(days[13]?.from ?? ""))}</span>
      </p>
      {releases.length > 0 && (
        <ul className="went">
          {releases.slice(-WENT_SHOWN).map((r) => (
            <li key={r.live_from}>
              <ReleaseLive looked={looked} release={r} />
            </li>
          ))}
        </ul>
      )}
    </figure>
  );
}

function ReleaseLive({
  looked,
  release,
}: {
  looked: Looked;
  release: { release_id: string; number: number; live_from: string };
}) {
  const name = `Release ${release.number}`;
  return (
    <>
      {looked.may("eval.read") ? (
        <Link
          to="/d/$domain/releases/$release"
          params={{ domain: looked.d.slug, release: release.release_id }}
        >
          {name}
        </Link>
      ) : (
        name
      )}{" "}
      <span className="sub">went live {moment(release.live_from)}</span>
    </>
  );
}
