// Two answers to set side by side: the passages that ended differently, on one rank axis, and
// only what else differed. What matched is folded away.
import { getRouteApi, Link } from "@tanstack/react-router";
import type { AnswerRow, Journey, TraceComparison } from "../../../contracts/api";
import { Page } from "../app/Page";
import { useScope } from "../app/scope";
import { count } from "../lib/format";
import { FATE, ms, OUTCOME, stageName } from "../lib/say";
import { settingName, words } from "../lib/words";

const route = getRouteApi("/d/$domain/compare");

type Pair = TraceComparison["passages"][number];

const rankOf = (j: Journey | null) => j?.reranked ?? j?.fused ?? null;
const ended = (j: Journey | null) =>
  j === null
    ? "not found"
    : j.prompt !== null
      ? `prompt ${j.prompt}${j.fate === "cited" ? ", cited" : ""}`
      : (FATE[j.fate as keyof typeof FATE] ?? j.fate).toLowerCase();
// Whether the answer cited it follows from what was written, so only the path itself counts.
const differs = (p: Pair) => (p.a?.prompt ?? p.a?.fate) !== (p.b?.prompt ?? p.b?.fate);
const order = (p: Pair) => (p.b?.prompt ?? 100) * 100 + (p.a?.prompt ?? 100);
const titled = (p: Pair) => p.title ?? "A removed passage";
/** A threshold is a score, and scores are written one way everywhere. */
const setting = (path: string, value: string | null) =>
  value === null ? "Not set" : path === "refusal.threshold" ? Number(value).toFixed(3) : value;

function Ranks({ rows, names }: { rows: Pair[]; names: [string, string] }) {
  const last = Math.max(2, ...rows.flatMap((p) => [rankOf(p.a) ?? 0, rankOf(p.b) ?? 0]));
  const at = (rank: number) => `${((rank - 1) / (last - 1)) * 100}%`;
  return (
    <div className="ranks">
      <p className="key">
        <span className="rank-mark" data-side="a" /> {names[0]}
        <span className="rank-mark" data-side="b" /> {names[1]}
      </p>
      <p className="ranks-axis" aria-hidden="true">
        <span>Rank 1</span>
        <span>{count(last)}</span>
      </p>
      <ul>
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
                  {a !== null && b !== null && (
                    <span
                      className="ranks-move"
                      style={{ left: at(Math.min(a, b)), right: `calc(100% - ${at(Math.max(a, b))})` }}
                    />
                  )}
                  {a !== null && <span className="rank-mark" data-side="a" style={{ left: at(a) }} />}
                  {b !== null && <span className="rank-mark" data-side="b" style={{ left: at(b) }} />}
                </span>
              </span>
              <span className="ranks-ends">
                <span>
                  {a ?? "—"} to {b ?? "—"}
                </span>
                <span className="sub">
                  {ended(p.a)} → {ended(p.b)}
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
  const c = route.useLoaderData() as TraceComparison;
  const { domain } = useScope();
  const numbers = [c.a.release?.number, c.b.release?.number];
  const names: [string, string] =
    numbers[0] !== numbers[1] ? [`Release ${numbers[0]}`, `Release ${numbers[1]}`] : ["First", "Second"];
  const changed = c.passages.filter(differs).sort((p, q) => order(p) - order(q));
  const same = c.passages.filter((p) => !differs(p));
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
        {!c.same_question && " These are two different questions."}
      </p>
      <div className="two">
        {side(names[0], c.a)}
        {side(names[1], c.b)}
      </div>
      <section>
        <h2>Where the passages ended up</h2>
        {changed.length === 0 ? (
          <p>Every passage took the same way into both. The difference comes after them.</p>
        ) : (
          <Ranks rows={changed} names={names} />
        )}
        {same.length > 0 && (
          <details>
            <summary>{count(same.length)} passages ended the same way</summary>
            <ul>
              {same.map((p) => (
                <li key={p.chunk_id}>
                  {titled(p)} <span className="sub">{ended(p.a)}</span>
                </li>
              ))}
            </ul>
          </details>
        )}
      </section>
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
                  <td>{setting(s.path, s.before)}</td>
                  <td>{setting(s.path, s.after)}</td>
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
