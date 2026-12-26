// Two answers to set side by side: the passages that ended differently, on one rank axis, and
// only what else differed. What matched is folded away.
import { getRouteApi, Link } from "@tanstack/react-router";
import type { AnswerRow, Journey, TraceComparison } from "../../../contracts/api";
import { Page } from "../app/Page";
import { useScope } from "../app/scope";
import { count } from "../lib/format";
import { FATE, ms, OUTCOME, stageName } from "../lib/say";
import { settingName, words } from "../lib/words";
import { settingValue } from "../releases/model";
import { Readings } from "./Readings";
import { readings } from "./reading";

const route = getRouteApi("/d/$domain/compare");

type Pair = TraceComparison["passages"][number];

const rankOf = (j: Journey | null) => j?.reranked ?? j?.fused ?? null;
/** A refused answer's passages keep their place in the prompt, which was packed and never sent. */
const ended = (j: Journey | null, sent: boolean) =>
  j === null
    ? "not found"
    : j.prompt !== null
      ? sent
        ? `prompt ${j.prompt}${j.fate === "cited" ? ", cited" : ""}`
        : `place ${j.prompt}, packed, not sent`
      : (FATE[j.fate as keyof typeof FATE] ?? j.fate).toLowerCase();
// Whether the answer cited it follows from what was written, so only the path itself counts.
const differs = (p: Pair) => (p.a?.prompt ?? p.a?.fate) !== (p.b?.prompt ?? p.b?.fate);
/** Where it sat in a prompt, the first answer's before the second's. */
const order = (p: Pair) => (p.a?.prompt ?? 100) * 100 + (p.b?.prompt ?? 100);
const read = (p: Pair) => (p.a?.prompt ?? null) !== null || (p.b?.prompt ?? null) !== null;
const titled = (p: Pair) => p.title ?? "A removed passage";
/** One side of the comparison: what it is called, and whose colour it wears. */
interface Side {
  name: string;
  role: AnswerRow["role"];
  sent: boolean;
  keep: number | null;
}

function Ranks({ rows, sides }: { rows: Pair[]; sides: [Side, Side] }) {
  const [one, two] = sides;
  const last = Math.max(
    2,
    one.keep ?? 0,
    two.keep ?? 0,
    ...rows.flatMap((p) => [rankOf(p.a) ?? 0, rankOf(p.b) ?? 0]),
  );
  const at = (rank: number) => `${((rank - 1) / (last - 1)) * 100}%`;
  // Halfway past the last rank kept, so a mark is clearly on one side of it.
  const cut = (keep: number) => at(Math.min(last, keep + 0.5));
  const cuts = [...new Set([one.keep, two.keep])].filter((k) => k !== null);
  const names = [one.name, two.name] as const;
  return (
    <div className="ranks">
      <ul className="ranks-key">
        {sides.map((side, i) => (
          <li key={side.name} data-role={side.role}>
            <span className="rank-mark" data-side={i ? "b" : "a"} />
            <b>{side.name}</b>
            {side.role !== "none" && <span>{side.role === "live" ? "Live now" : "Candidate"}</span>}
            {side.keep !== null && <span>keeps {count(side.keep)}</span>}
          </li>
        ))}
        {cuts.length > 0 && (
          <li>
            <span className="cut-key" />
            Past this line, nothing is packed
          </li>
        )}
      </ul>
      <p className="ranks-axis" aria-hidden="true">
        <span>Rank 1</span>
        <span>{count(last)}</span>
      </p>
      <ul className="ranks-rows">
        {rows.map((p) => {
          const [a, b] = [rankOf(p.a), rankOf(p.b)];
          return (
            <li key={p.chunk_id}>
              <span className="ranks-title">{titled(p)}</span>
              <span
                className="ranks-track"
                role="img"
                aria-label={`Rank ${a ?? "none"} in ${names[0]}, ${b ?? "none"} in ${names[1]}.`}
              >
                <span className="ranks-line">
                  {sides.map(
                    (side, i) =>
                      side.keep !== null && (
                        <span
                          key={side.name}
                          className="ranks-cut"
                          data-role={side.role}
                          data-shared={cuts.length === 1 || undefined}
                          data-side={i ? "b" : "a"}
                          style={{ left: cut(side.keep) }}
                        />
                      ),
                  )}
                  {a !== null && b !== null && (
                    <span
                      className="ranks-move"
                      style={{ left: at(Math.min(a, b)), right: `calc(100% - ${at(Math.max(a, b))})` }}
                    />
                  )}
                  {a !== null && (
                    <span className="rank-mark" data-side="a" data-role={one.role} style={{ left: at(a) }} />
                  )}
                  {b !== null && (
                    <span className="rank-mark" data-side="b" data-role={two.role} style={{ left: at(b) }} />
                  )}
                </span>
              </span>
              <span className="ranks-ends">
                <span>
                  {a ?? "—"} to {b ?? "—"}
                </span>
                <span className="sub">
                  {ended(p.a, one.sent)} → {ended(p.b, two.sent)}
                </span>
              </span>
            </li>
          );
        })}
      </ul>
    </div>
  );
}

export default function Compare() {
  const { comparison: c, traffic, views } = route.useLoaderData();
  const { domain } = useScope();
  const numbers = [c.a.release?.number, c.b.release?.number];
  const dates = views.map((v) => (v?.record as { as_of?: string } | undefined)?.as_of);
  const names: [string, string] =
    numbers[0] !== numbers[1]
      ? [`Release ${numbers[0]}`, `Release ${numbers[1]}`]
      : dates[0] && dates[1] && dates[0] !== dates[1]
        ? [`As of ${dates[0]}`, `As of ${dates[1]}`]
        : ["First", "Second"];
  const side_ = (row: AnswerRow, name: string, keep: number | null): Side => ({
    name,
    role:
      row.release && row.release.release_id === traffic?.live?.release_id
        ? "live"
        : row.release && row.release.release_id === traffic?.candidate?.release_id
          ? "candidate"
          : "none",
    sent: row.outcome !== "refused",
    keep,
  });
  const sides: [Side, Side] = [side_(c.a, names[0], c.keep.a), side_(c.b, names[1], c.keep.b)];
  const rows = readings(c.passages, views[0], views[1]);
  // A line from one rank to another only says something for a passage both answers found.
  const moved = c.passages
    .filter((p) => read(p) && p.a && p.b && differs(p))
    .sort((p, q) => order(p) - order(q));
  const unread = c.passages.filter((p) => !read(p));
  const stages = c.stages.filter((s) => !s.same);
  const unchanged = c.stages.filter((s) => s.same);
  const side = (name: string, row: AnswerRow) => (
    <div>
      <h2>{name}</h2>
      <p>
        {OUTCOME[row.outcome]}
        {row.release && name !== `Release ${row.release.number}` && `, release ${row.release.number}`},{" "}
        {ms(row.total_us)}
      </p>
      <p className="lead">
        {row.lead ?? (row.outcome === "answered" ? "The answer's text can't be shown" : "No answer to show")}
      </p>
      <Link to="/d/$domain/traces/$trace" params={{ domain: domain.slug, trace: row.trace_id }}>
        Open this trace
      </Link>
    </div>
  );
  const stageTable = (rows: TraceComparison["stages"]) => (
    <table className="plain">
      <thead>
        <tr>
          <th scope="col">Stage</th>
          <th scope="col">{names[0]}</th>
          <th scope="col">{names[1]}</th>
        </tr>
      </thead>
      <tbody>
        {rows.map((s) => (
          <tr key={s.stage}>
            <th scope="row">
              {stageName(s.stage)}
              {!s.same && s.a === s.b && <span className="sub">Ran both times, with a different result</span>}
            </th>
            {[
              [s.a, s.a_us],
              [s.b, s.b_us],
            ].map(([status, us], i) => (
              <td key={i === 0 ? "a" : "b"}>
                {status === "ok" ? "Ran" : words(String(status))}
                {typeof us === "number" && status !== "skipped" && <span className="sub">{ms(us)}</span>}
              </td>
            ))}
          </tr>
        ))}
      </tbody>
    </table>
  );
  return (
    <Page crumbs={[{ label: "Ask", to: `/d/${domain.slug}/ask` }, { label: "Compare" }]}>
      <h1 className="screen-title">{c.a.question ?? "A question whose text can't be shown"}</h1>
      <p className="lede">
        {c.first_difference?.sentence ?? "The two answers took the same way at every step."}
        {!c.same_question &&
          c.first_difference?.stage !== "question" &&
          " These are two different questions."}
      </p>
      <div className="two">
        {side(names[0], c.a)}
        {side(names[1], c.b)}
      </div>
      <section>
        <h2>What each answer read</h2>
        {!c.passages.some(differs) && (
          <p>Every passage took the same way into both. The difference comes after them.</p>
        )}
        {rows.length === 0 ? <p>Neither prompt held a passage.</p> : <Readings rows={rows} sides={sides} />}
      </section>
      {moved.length > 0 && (
        <section>
          <h2>Where they moved</h2>
          <Ranks rows={moved} sides={sides} />
        </section>
      )}
      {unread.length > 0 && (
        <details>
          <summary>{count(unread.length)} passages reached neither prompt</summary>
          <ul>
            {unread.map((p) => (
              <li key={p.chunk_id}>
                {titled(p)}{" "}
                <span className="sub">
                  {ended(p.a, true)} → {ended(p.b, true)}
                </span>
              </li>
            ))}
          </ul>
        </details>
      )}
      <section>
        <h2>What else differed</h2>
        {c.settings.length > 0 && (
          <table className="plain">
            <thead>
              <tr>
                <th scope="col">Setting</th>
                <th scope="col">{names[0]}</th>
                <th scope="col">{names[1]}</th>
              </tr>
            </thead>
            <tbody>
              {c.settings.map((s) => (
                <tr key={s.path}>
                  <th scope="row">{settingName(s.path)}</th>
                  <td>{settingValue(s.path, s.before)}</td>
                  <td>{settingValue(s.path, s.after)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
        {stages.length > 0 && stageTable(stages)}
        {c.settings.length === 0 && stages.length === 0 && <p>No setting and no stage differed.</p>}
        {unchanged.length > 0 && (
          <details>
            <summary>{count(unchanged.length)} stages went the same way</summary>
            {stageTable(unchanged)}
          </details>
        )}
      </section>
    </Page>
  );
}
