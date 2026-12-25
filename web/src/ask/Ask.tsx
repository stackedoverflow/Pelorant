// Ask a question and see whether the answer can be trusted: the answer on the left, what it
// was written from on the right, and the way to the full trace.
import { Link } from "@tanstack/react-router";
import { useEffect, useState } from "react";
import type { AnswerRow, Page as Listed } from "../../../contracts/api";
import { Page } from "../app/Page";
import { useScope } from "../app/scope";
import { get } from "../lib/api";
import { count, moment } from "../lib/format";
import { cost, OUTCOME, sentence, stageName } from "../lib/say";
import { Icon } from "../ui/Icon";
import { type Mark, Markdown } from "../ui/Markdown";
import { ask, stop, useExchange } from "./conversation";
import type { Cite, Exchange } from "./state";

const LIMIT = 4000;
const CHECK = {
  supported: "Supported by its source",
  partly: "Partly supported",
  unsupported: "Not supported by its source",
  not_checked: "Not checked",
};

export default function Ask() {
  const { domain } = useScope();
  const x = useExchange(domain.domain_id);
  const [draft, setDraft] = useState("");
  const [lit, setLit] = useState<number[]>([]);
  const busy = x?.phase === "sending" || x?.phase === "streaming";
  const send = () => {
    const question = draft.trim();
    if (!question || question.length > LIMIT || busy) return;
    setDraft("");
    void ask(domain.domain_id, question);
  };
  useEffect(() => setLit([]), [x?.traceId]);

  return (
    <Page crumbs={[{ label: "Ask" }]}>
      <div className="ask">
        <div className="ask-main">
          {x ? (
            <Answer x={x} lit={lit} onLit={setLit} />
          ) : (
            <>
              <h1 className="screen-title">Ask {domain.name}</h1>
              <p className="lede">
                Answers come only from the documents you can read, with the passage behind each claim.
              </p>
            </>
          )}
          <form
            className="composer"
            onSubmit={(e) => {
              e.preventDefault();
              send();
            }}
          >
            <label htmlFor="question" className="sr-only">
              Your question
            </label>
            <textarea
              id="question"
              rows={2}
              value={draft}
              placeholder={x ? "Ask another question" : "Type your question"}
              onChange={(e) => setDraft(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Enter" && !e.shiftKey) {
                  e.preventDefault();
                  send();
                }
              }}
            />
            <span className="composer-count" data-over={draft.length > LIMIT || undefined}>
              {draft.length > LIMIT * 0.8 && `${count(draft.length)} of ${count(LIMIT)} characters`}
            </span>
            {busy ? (
              <button type="button" className="button" onClick={() => stop(domain.domain_id)}>
                Stop
              </button>
            ) : (
              <button type="submit" className="button primary" aria-disabled={!draft.trim()}>
                Ask
              </button>
            )}
          </form>
          {!x && <Recent />}
        </div>
        <Sources x={x} lit={lit} onLit={setLit} />
      </div>
    </Page>
  );
}

/** The way back to any answer already given, and so to its trace. */
function Recent() {
  const { domain, base } = useScope();
  const [rows, setRows] = useState<AnswerRow[]>([]);
  useEffect(() => {
    const gone = new AbortController();
    // A role that may not list answers simply sees no list.
    get<Listed<AnswerRow>>(`${base}/answers?limit=8`, gone.signal).then(
      (page) => setRows(page.items),
      () => {},
    );
    return () => gone.abort();
  }, [base]);
  if (rows.length === 0) return null;
  return (
    <section className="recent">
      <h2>Recent answers</h2>
      <ul>
        {rows.map((r) => (
          <li key={r.trace_id}>
            <Link to="/d/$domain/traces/$trace" params={{ domain: domain.slug, trace: r.trace_id }}>
              {r.question ?? "A question whose text was removed"}
            </Link>
            <span className="sub">
              {OUTCOME[r.outcome]}, {moment(r.started_at)}
              {!r.complete && ", trace incomplete"}
            </span>
          </li>
        ))}
      </ul>
    </section>
  );
}

function Question({ text }: { text: string }) {
  const [all, setAll] = useState(false);
  const long = text.length > 240;
  return (
    <div className="asked">
      <h1 data-long={long || undefined} data-all={all || undefined}>
        {text}
      </h1>
      {long && (
        <button type="button" className="link" onClick={() => setAll(!all)}>
          {all ? "Show less" : "Show the whole question"}
        </button>
      )}
    </div>
  );
}

function state(x: Exchange): { tone: "pass" | "hold" | "fail"; title: string } | null {
  if (x.phase === "failed") {
    if (x.failure?.code === "stopped" || x.failure?.code === "broken_stream")
      return { tone: "hold", title: "The answer is incomplete" };
    return { tone: "fail", title: "No answer" };
  }
  if (x.done?.outcome === "refused") return { tone: "hold", title: "Your documents don't answer this" };
  if (x.done?.outcome === "incomplete") return { tone: "hold", title: "The answer is incomplete" };
  if (x.done?.outcome === "access_removed") return { tone: "fail", title: "The answer was withdrawn" };
  return null;
}

function Answer({ x, lit, onLit }: { x: Exchange; lit: number[]; onLit: (p: number[]) => void }) {
  const { domain } = useScope();
  const busy = x.phase === "sending" || x.phase === "streaming";
  const is = state(x);
  const refs = (c: Cite) => (
    <sup className="refs">
      {c.passages.map((n) => (
        <button
          type="button"
          key={n}
          aria-label={`Source ${n}`}
          onFocus={() => onLit([n])}
          onMouseEnter={() => onLit([n])}
          onClick={() => document.getElementById(`source-${n}`)?.focus()}
        >
          {n}
        </button>
      ))}
      {c.check === "unsupported" && <span className="claim-bad">not supported</span>}
    </sup>
  );
  const marks: Mark[] = x.citations.map((c) => ({
    start: c.start,
    end: c.end,
    render: (children, key) => (
      // biome-ignore lint/a11y/noStaticElementInteractions: the numbered buttons after it are the keyboard way to the same passages
      <span
        key={key}
        className="claim"
        data-check={c.check}
        data-lit={c.passages.some((n) => lit.includes(n)) || undefined}
        title={CHECK[c.check]}
        onMouseEnter={() => onLit(c.passages)}
        onMouseLeave={() => onLit([])}
      >
        {children}
      </span>
    ),
    after: refs(c),
  }));
  const last = x.stages.at(-1);
  return (
    <article aria-busy={busy}>
      <Question text={x.question} />
      <p className="ask-status" role="status">
        {busy && (last ? `${stageName(last.name)} done. Writing the answer.` : "Sent. Looking for passages.")}
        {x.done?.cached && "A stored answer to the same question. "}
        {x.done?.degraded && "Part of the system did not respond, so this answer used a fallback. "}
        {x.role === "candidate" && "Answered by a release on trial. "}
      </p>
      {is && (
        <div className="outcome" data-tone={is.tone} role={is.tone === "fail" ? "alert" : undefined}>
          <h2>
            <Icon name={is.tone} />
            {is.title}
          </h2>
          {x.failure && <p>{x.failure.message}</p>}
          {x.failure?.retryAfter !== undefined && <p>Try again in {x.failure.retryAfter} seconds.</p>}
          {x.done?.why
            .filter((w) => w.code !== "slowest_stage" && w.code !== "top_source")
            .map((w) => (
              <p key={w.code}>{sentence(w)}</p>
            ))}
          {x.done?.outcome === "access_removed" && (
            <p>The answer and its sources have been removed from this page.</p>
          )}
          {x.done?.outcome === "refused" && x.sources.length > 0 && (
            <p>The nearest passages you can read are listed beside this.</p>
          )}
        </div>
      )}
      {x.text && (
        <div className="answer-text" data-cut={is ? "" : undefined}>
          <Markdown text={x.text} marks={marks} lead />
          {busy && <span className="caret" aria-hidden="true" />}
        </div>
      )}
      {x.traceId && !busy && (
        <p className="ask-after">
          <Link
            to="/d/$domain/traces/$trace"
            params={{ domain: domain.slug, trace: x.traceId }}
            className="button"
          >
            Why this answer
          </Link>
          <span>
            {x.release}
            {x.done &&
              `, ${count(x.done.timing.total_ms)} ms, ${x.done.usage.estimated ? "about " : ""}${cost(x.done.usage.cost_nano)}`}
          </span>
        </p>
      )}
    </article>
  );
}

function Sources({
  x,
  lit,
  onLit,
}: {
  x: Exchange | undefined;
  lit: number[];
  onLit: (p: number[]) => void;
}) {
  if (!x?.sources.length) return <aside className="sources" aria-label="Sources" />;
  const cited = new Set(x.citations.flatMap((c) => c.passages));
  const nearest = x.done?.outcome === "refused";
  return (
    <aside className="sources" aria-label="Sources">
      <h2>{nearest ? "Nearest passages" : "Sources"}</h2>
      <ol>
        {x.sources.map((s) => (
          <li
            key={s.passage}
            id={`source-${s.passage}`}
            tabIndex={-1}
            data-lit={lit.includes(s.passage) || undefined}
            data-cited={cited.has(s.passage) || undefined}
            onMouseEnter={() => onLit([s.passage])}
            onMouseLeave={() => onLit([])}
          >
            <span className="source-n">{s.passage}</span>
            <h3>{s.title}</h3>
            <p className="sub">
              Version {s.version}
              {s.page !== null && `, page ${s.page}`}
              {!nearest && x.phase === "done" && !cited.has(s.passage) && ", not cited"}
            </p>
            <p className="passage-text">{s.text}</p>
          </li>
        ))}
      </ol>
    </aside>
  );
}
