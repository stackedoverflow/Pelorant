// Two answers side by side, opening on the first place they went different ways.
import { getRouteApi, Link } from "@tanstack/react-router";
import { useEffect, useRef } from "react";
import type { AnswerRow, Journey, TraceComparison } from "../../../contracts/api";
import { Page } from "../app/Page";
import { useScope } from "../app/scope";
import { FATE, ms, OUTCOME, stageName } from "../lib/say";
import { settingName } from "../lib/words";

const route = getRouteApi("/d/$domain/compare");

const journey = (j: Journey | null) =>
  j === null ? (
    <span className="sub">Not found</span>
  ) : (
    <>
      {j.prompt !== null ? `Prompt ${j.prompt}` : (FATE[j.fate as keyof typeof FATE] ?? j.fate)}
      <span className="sub">
        meaning {j.dense ?? "—"}, keyword {j.keyword ?? "—"}, reranked {j.reranked ?? "—"}
      </span>
    </>
  );

export default function Compare() {
  const c = route.useLoaderData() as TraceComparison;
  const { domain } = useScope();
  const first = useRef<HTMLTableRowElement>(null);
  // A block, because scrolling may return a promise and an effect may only return a clean-up.
  useEffect(() => {
    first.current?.scrollIntoView({ block: "center" });
  }, []);
  const side = (name: string, row: AnswerRow) => (
    <div>
      <h2>{name}</h2>
      <p>
        {OUTCOME[row.outcome]}
        {row.release && `, release ${row.release.number}`}, {ms(row.total_us)}
      </p>
      <p className="lead">
        {row.lead ?? (row.outcome === "answered" ? "The answer's text can't be shown" : "No answer to show")}
      </p>
      <Link to="/d/$domain/traces/$trace" params={{ domain: domain.slug, trace: row.trace_id }}>
        Open this trace
      </Link>
    </div>
  );
  return (
    <Page crumbs={[{ label: "Ask", to: `/d/${domain.slug}/ask` }, { label: "Compare" }]}>
      <h1 className="screen-title">{c.a.question ?? "A question whose text can't be shown"}</h1>
      <p className="lede">
        {c.first_difference?.sentence ?? "The two answers took the same way at every step."}
        {!c.same_question && " These are two different questions."}
      </p>
      <div className="two">
        {side("First", c.a)}
        {side("Second", c.b)}
      </div>
      <section>
        <h2>Step by step</h2>
        <table className="plain">
          <thead>
            <tr>
              <th scope="col">Stage</th>
              <th scope="col">First</th>
              <th scope="col">Second</th>
              <th scope="col" className="num">
                Time, first
              </th>
              <th scope="col" className="num">
                Second
              </th>
            </tr>
          </thead>
          <tbody>
            {c.stages.map((s) => {
              const here = s.stage === c.first_difference?.stage;
              return (
                <tr
                  key={s.stage}
                  ref={here ? first : undefined}
                  data-differs={!s.same || undefined}
                  data-first={here || undefined}
                >
                  <th scope="row">
                    {stageName(s.stage)}
                    {here && <span className="sub">First difference</span>}
                    {!here && !s.same && <span className="sub">Differs</span>}
                  </th>
                  <td>{s.a}</td>
                  <td>{s.b}</td>
                  <td className="num">{s.a_us === null ? "—" : ms(s.a_us)}</td>
                  <td className="num">{s.b_us === null ? "—" : ms(s.b_us)}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </section>
      <section>
        <h2>Passages</h2>
        <table className="plain">
          <thead>
            <tr>
              <th scope="col">Passage</th>
              <th scope="col">First</th>
              <th scope="col">Second</th>
            </tr>
          </thead>
          <tbody>
            {c.passages.map((p) => (
              <tr key={p.chunk_id} data-differs={p.a?.prompt !== p.b?.prompt || undefined}>
                <th scope="row">{p.title ?? "A removed passage"}</th>
                <td>{journey(p.a)}</td>
                <td>{journey(p.b)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </section>
      <section>
        <h2>Settings</h2>
        {c.settings.length === 0 ? (
          <p>Both used the same settings.</p>
        ) : (
          <table className="plain">
            <thead>
              <tr>
                <th scope="col">Setting</th>
                <th scope="col">First</th>
                <th scope="col">Second</th>
              </tr>
            </thead>
            <tbody>
              {c.settings.map((s) => (
                <tr key={s.path}>
                  <th scope="row">{settingName(s.path)}</th>
                  <td>{s.before ?? "Not set"}</td>
                  <td>{s.after ?? "Not set"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </section>
    </Page>
  );
}
