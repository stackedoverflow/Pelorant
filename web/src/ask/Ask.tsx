// Ask a question and see whether the answer can be trusted: the answer on the left, what it
// was written from on the right, and the way to the full trace.
import { getRouteApi, Link } from "@tanstack/react-router";
import { useEffect, useMemo, useState } from "react";
import { Dialog } from "react-aria-components/Dialog";
import { Modal, ModalOverlay } from "react-aria-components/Modal";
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
import { stored } from "./stored";

const route = getRouteApi("/d/$domain/ask");
const LIMIT = 4000;
const CHECK = {
  supported: "Supported by its source",
  partly: "Partly supported",
  unsupported: "Not supported by its source",
  not_checked: "Not checked",
};

export default function Ask() {
  const { domain } = useScope();
  const live = useExchange(domain.domain_id);
  // An earlier answer opened from the list takes the place of the last one asked.
  const view = route.useLoaderData();
  const earlier = useMemo(() => (view ? stored(view) : undefined), [view]);
  const x = earlier ?? live;
  const gone = route.useSearch().a !== undefined && !view;
  const navigate = route.useNavigate();
  const [draft, setDraft] = useState("");
  const [lit, setLit] = useState<number[]>([]);
  // On a phone the passage opens over the bottom of the screen, under the claim it supports.
  const [sheet, setSheet] = useState<{ passage: number; from: HTMLElement }>();
  const busy = x?.phase === "sending" || x?.phase === "streaming";
  const send = () => {
    const question = draft.trim();
    if (!question || question.length > LIMIT || busy) return;
    setDraft("");
    void ask(domain.domain_id, question);
    void navigate({ search: {}, replace: true });
  };
  useEffect(() => {
    setLit([]);
    setSheet(undefined);
  }, [x?.traceId]);
  useEffect(() => {
    sheet?.from.scrollIntoView({ block: "start" });
    setLit(sheet ? [sheet.passage] : []);
  }, [sheet]);
  const open = (passage: number, from: HTMLElement) => {
    if (matchMedia("(max-width: 767px)").matches) setSheet({ passage, from });
    else document.getElementById(`source-${passage}`)?.focus();
  };
  const shown = x?.sources.find((s) => s.passage === sheet?.passage);

  return (
    <Page crumbs={[{ label: "Ask" }]}>
      <div className="ask" data-sheet={shown ? "" : undefined} data-empty={x ? undefined : ""}>
        <div className="ask-main">
          {gone && <p className="notice">That answer can't be opened. It may belong to someone else.</p>}
          {x ? (
            <Answer
              x={x}
              asked={view ? String(view.record.started_at) : undefined}
              lit={lit}
              onLit={setLit}
              onSource={open}
            />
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
        </div>
        {x ? <Sources x={x} lit={lit} onLit={setLit} /> : <Recent />}
      </div>
      <ModalOverlay
        className="sheet-overlay"
        isDismissable
        isOpen={!!shown}
        onOpenChange={() => setSheet(undefined)}
      >
        <Modal className="sheet">
          <Dialog aria-label={shown ? `Source ${shown.passage}` : "Source"}>
            {({ close }) =>
              shown && (
                <>
                  <h2>
                    {shown.passage}. {shown.title}
                  </h2>
                  <p className="sub">
                    Version {shown.version}
                    {shown.page !== null && `, page ${shown.page}`}
                  </p>
                  <p className="passage-text">{shown.text}</p>
                  <button type="button" className="button" onClick={close}>
                    Close
                  </button>
                </>
              )
            }
          </Dialog>
        </Modal>
      </ModalOverlay>
    </Page>
  );
}

const TONE = {
  answered: "pass",
  refused: "hold",
  incomplete: "hold",
  access_removed: "fail",
  error: "fail",
} as const;

/** The way back to any answer already given, and so to its trace. */
function Recent() {
  const { domain, base } = useScope();
  const [rows, setRows] = useState<AnswerRow[]>([]);
  useEffect(() => {
    const gone = new AbortController();
    // A role that may not list answers simply sees no list.
    get<Listed<AnswerRow>>(`${base}/answers?kind=live&limit=8`, gone.signal).then(
      (page) => setRows(page.items),
      () => {},
    );
    return () => gone.abort();
  }, [base]);
  if (rows.length === 0) return null;
  return (
    <section className="recent" aria-label="Recent answers">
      <h2>Recent answers</h2>
      <ul>
        {rows.map((r) => (
          <li key={r.trace_id} data-tone={TONE[r.outcome]}>
            <Icon name={TONE[r.outcome]} />
            <Link to="/d/$domain/ask" params={{ domain: domain.slug }} search={{ a: r.trace_id }}>
              {r.question ?? "A question whose text can't be shown"}
            </Link>
            {r.lead && <span className="recent-lead">{r.lead}</span>}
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

function Answer({
  x,
  asked,
  lit,
  onLit,
  onSource,
}: {
  x: Exchange;
  /** When an earlier answer was given. Absent for the one just asked. */
  asked: string | undefined;
  lit: number[];
  onLit: (p: number[]) => void;
  onSource: (passage: number, from: HTMLElement) => void;
}) {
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
          onClick={(e) => onSource(n, e.currentTarget)}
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
        {asked && `Asked ${moment(asked)}. `}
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
              <p key={w.code}>{w.sentence ?? sentence(w)}</p>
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
          {asked && (
            <Link to="/d/$domain/ask" params={{ domain: domain.slug }}>
              Close
            </Link>
          )}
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

function Sources({ x, lit, onLit }: { x: Exchange; lit: number[]; onLit: (p: number[]) => void }) {
  const { domain } = useScope();
  if (!x.sources.length) return <aside className="sources" aria-label="Sources" />;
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
            {x.traceId && x.phase === "done" && (
              <Link
                to="/d/$domain/traces/$trace"
                params={{ domain: domain.slug, trace: x.traceId }}
                search={{ p: s.chunk_id }}
                hash="journey"
                className="sub"
              >
                How it was found
              </Link>
            )}
          </li>
        ))}
      </ol>
    </aside>
  );
}
