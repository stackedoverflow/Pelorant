// Why did it say that? The sentence first, then the answer, where each passage went, and every
// step behind them. The selected passage is marked everywhere at once.
import { getRouteApi, Link } from "@tanstack/react-router";
import { useState } from "react";
import type { TraceView } from "../../../contracts/api";
import { Page } from "../app/Page";
import { ReleaseLink } from "../app/ReleaseLink";
import { can, useScope } from "../app/scope";
import { count, moment } from "../lib/format";
import { cost, ms, OUTCOME, stageName } from "../lib/say";
import type { LostAt } from "../lib/types";
import { LOST, lostKey } from "../lib/words";
import { Icon } from "../ui/Icon";
import { type Mark, Markdown } from "../ui/Markdown";
import { Section } from "../ui/Section";
import { SectionIndex } from "../ui/SectionIndex";
import { Calls, Decisions, Exact, Used } from "./Details";
import { Journey } from "./Journey";
import { checkSummary, cutSummary, failedChecks, type Model, read, workedOut } from "./model";
import { Passages } from "./Passages";
import { Scores } from "./Scores";
import { Timeline } from "./Timeline";

const route = getRouteApi("/d/$domain/traces/$trace");

const SECTIONS = [
  ["answer", "What it said", "Answer"],
  ["journey", "Where did each passage go?", "Passages"],
  ["refusal", "Was the evidence good enough to answer?", "Evidence"],
  ["time", "Where did the time go?", "Time"],
  ["decisions", "What was decided, and on what?", "Decisions"],
  ["used", "What was used?", "Used"],
  ["cost", "What did it cost?", "Cost"],
  ["exact", "What exactly was sent and stored?", "Raw record"],
] as const;
const titleOf = (id: string) => SECTIONS.find((s) => s[0] === id)?.[1] ?? id;

const TONE = {
  answered: "pass",
  refused: "hold",
  incomplete: "hold",
  access_removed: "fail",
  error: "fail",
} as const;

export default function Trace() {
  const view = route.useLoaderData() as TraceView;
  const { p: selected, run } = route.useSearch();
  const navigate = route.useNavigate();
  const scope = useScope();
  const { domain } = scope;
  const model = read(view);
  const { record } = model;
  const select = (p: string | undefined) =>
    void navigate({
      to: ".",
      search: { ...(run && { run }), ...(p && { p }) },
      replace: true,
      resetScroll: false,
      hash: true,
    });
  const [all, setAll] = useState(false);
  const question = view.question ?? `The question was ${model.gone}`;
  const long = question.length > 160;
  const [first, ...rest] = view.why.map((w) => w.sentence);
  const mark = view.question_marking;
  // The same words as the report, so a refusal is never left to mean either of two opposite mistakes.
  const lost = mark && lostKey({ lost_at: mark.lost_at as LostAt | null, should_refuse: mark.should_refuse });
  const root = `/d/${domain.slug}`;
  const crumbs = [
    ...(record.run_id && can(scope, "eval.read")
      ? [
          { label: "Reports", to: `${root}/reports` },
          { label: "The report", to: `${root}/reports/${record.run_id}?row=all&q=${record.question_id}` },
        ]
      : [{ label: "Ask", to: `${root}/ask` }]),
    { label: "Trace" },
  ];

  return (
    <Page crumbs={crumbs} docked={false}>
      <header className="trace-head">
        <h1 data-long={long || undefined} data-all={all || undefined}>
          {question}
        </h1>
        {long && (
          <button type="button" className="link" onClick={() => setAll(!all)}>
            {all ? "Show less" : "Show the whole question"}
          </button>
        )}
        <div className="verdict-line" data-tone={TONE[record.outcome]}>
          <p className="outcome-word">
            <Icon name={TONE[record.outcome]} />
            {OUTCOME[record.outcome]}
          </p>
          <p className="because">{first ?? "No reason was recorded."}</p>
          {mark && (
            <p className="because">
              This question is marked {mark.verdict}. It expected “{mark.expected}”.
              {lost && ` Where it went wrong: ${LOST[lost].charAt(0).toLowerCase()}${LOST[lost].slice(1)}.`}
            </p>
          )}
          <ul className="reasons">
            {rest.map((w) => (
              <li key={w}>{w}</li>
            ))}
          </ul>
        </div>
        <Notices model={model} />
        {(view.parent || view.experiments.length > 0) && (
          <p className="facts-line">
            {view.parent && (
              <Link
                to="/d/$domain/compare"
                params={{ domain: domain.slug }}
                search={{ a: view.parent, b: record.trace_id }}
              >
                Compare with the original
              </Link>
            )}
            {view.experiments.map((e) => (
              <Link
                key={e.trace_id}
                to="/d/$domain/compare"
                params={{ domain: domain.slug }}
                search={{ a: record.trace_id, b: e.trace_id }}
              >
                Compare with “{e.changed}”
              </Link>
            ))}
          </p>
        )}
        <dl className="facts">
          <dt>Release</dt>
          <dd>
            {view.release ? (
              <ReleaseLink id={view.release.release_id}>Release {view.release.number}</ReleaseLink>
            ) : (
              record.used.release_display
            )}
          </dd>
          <dt>Asked</dt>
          <dd>
            {moment(record.started_at)}
            {view.asked_by ? `, ${view.asked_by}` : ", by someone whose name is not shown"}
          </dd>
          <dt>Took</dt>
          <dd>{ms(record.total_us)}</dd>
          <dt>Cost</dt>
          <dd>{cost(record.cost_nano)}</dd>
        </dl>
      </header>

      <SectionIndex sections={SECTIONS} />

      <Section id="answer" title={titleOf("answer")}>
        <Answer view={view} model={model} selected={selected} onSelect={select} />
      </Section>

      <Section
        id="journey"
        title={titleOf("journey")}
        note={
          <>
            <p>
              Higher is a better rank.{" "}
              {record.prompt
                ? "A line that stops was not sent to the model."
                : "Nothing was sent to the model."}
            </p>
            <p>{cutSummary(model)}</p>
          </>
        }
      >
        {model.passages.length === 0 ? (
          <p>No passage was found, so there is no journey to draw.</p>
        ) : (
          <>
            <Journey model={model} selected={selected} onSelect={select} />
            <details className="all-passages">
              <summary>
                {model.passages.length === 1
                  ? "The passage as a table"
                  : `All ${count(model.passages.length)} passages as a table`}
              </summary>
              <Passages model={model} selected={selected} onSelect={select} />
            </details>
          </>
        )}
      </Section>

      <Section id="refusal" title={titleOf("refusal")}>
        <Scores model={model} selected={selected} />
      </Section>

      <Section id="time" title={titleOf("time")}>
        <Timeline view={view} record={record} />
      </Section>

      <Section id="decisions" title={titleOf("decisions")}>
        <Decisions view={view} record={record} />
      </Section>

      <Section id="used" title={titleOf("used")}>
        <Used view={view} record={record} />
      </Section>

      <Section id="cost" title={titleOf("cost")}>
        <Calls record={record} />
      </Section>

      <Section id="exact" title={titleOf("exact")}>
        <Exact view={view} />
      </Section>
    </Page>
  );
}

function Notices({ model }: { model: Model }) {
  const { record } = model;
  const gone = model.passages.filter((p) => p.text === null && p.fate !== "access_blocked").length;
  return (
    <>
      {!record.complete && (
        <p className="notice" data-tone="hold">
          <strong>This trace is incomplete.</strong> Missing:{" "}
          {record.missing
            .map((m) => (m === "usage" ? "a model's usage report" : stageName(m).toLowerCase()))
            .join(", ")}
          . What is shown may not be everything that happened.
        </p>
      )}
      {record.degraded.length > 0 && (
        <p className="notice" data-tone="hold">
          <strong>It ran degraded.</strong> {record.degraded.map(stageName).join(", ")} did not work as set.
        </p>
      )}
      {record.cached_from && (
        <p className="notice">
          This answer came from the cache. The stages below are of this request, which did not call the model.
        </p>
      )}
      {(record.amended?.length || gone > 0) && (
        <p className="notice">
          {record.amended?.map((a) =>
            a.removed === "text_purged"
              ? `On ${moment(a.at)} a document used here was deleted, and the question, answer and passage texts were removed with it. `
              : `Changed on ${moment(a.at)}: ${a.removed.replaceAll("_", " ")}, ${a.reason.replaceAll("_", " ")}. `,
          )}
          {gone > 0 && `The text of ${gone === 1 ? "1 passage" : `${count(gone)} passages`} can't be shown.`}
        </p>
      )}
    </>
  );
}

function Answer({
  view,
  model,
  selected,
  onSelect,
}: {
  view: TraceView;
  model: Model;
  selected: string | undefined;
  onSelect: (chunk: string | undefined) => void;
}) {
  const { record, passages } = model;
  const number = (chunk: string) => passages.find((p) => p.chunk_id === chunk);
  if (view.answer === null || view.answer === "") {
    return (
      <p>
        {record.outcome === "refused"
          ? "It refused, so no answer was written."
          : record.outcome === "access_removed"
            ? "The answer was withdrawn and its text is not shown."
            : record.answer
              ? `The answer was ${model.gone}.`
              : "No answer was written."}
      </p>
    );
  }
  const marks: Mark[] = record.claims.map((c) => {
    const failed = failedChecks(c);
    const sum = workedOut(c);
    return {
      start: c.span.start,
      end: c.span.end,
      render: (children, key) => (
        <span
          key={key}
          className="claim"
          data-check={failed.length ? "unsupported" : "ok"}
          data-lit={c.passages.includes(selected ?? "") || undefined}
        >
          {children}
        </span>
      ),
      after: (
        <sup className="refs">
          {c.passages.map((chunk) => (
            <button
              type="button"
              key={chunk}
              aria-pressed={chunk === selected}
              aria-label={`Source ${number(chunk)?.prompt_position ?? "not sent"}: ${number(chunk)?.title ?? "unknown"}`}
              onClick={() => onSelect(chunk === selected ? undefined : chunk)}
            >
              {number(chunk)?.prompt_position ?? "?"}
            </button>
          ))}
          {failed.length > 0 && <span className="claim-bad">{failed.join(", ")}</span>}
          {sum && <span className="claim-worked">Worked out, not quoted: {sum}</span>}
        </sup>
      ),
    };
  });
  return (
    <>
      <div className="answer-text">
        <Markdown text={view.answer} marks={marks} lead />
      </div>
      <p className="sub">{checkSummary(record)}</p>
    </>
  );
}
