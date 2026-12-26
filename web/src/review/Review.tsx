// Accepting test questions, one at a time: the question and its expected answer on one side, the
// evidence marked in its document on the other. Made to be worked from the keyboard, 900 times over.
import { getRouteApi, Link } from "@tanstack/react-router";
import { useCallback, useEffect, useRef, useState } from "react";
import type { ParsedView, TestQuestion, TestQuestions } from "../../../contracts/api";
import { Page } from "../app/Page";
import { useScope } from "../app/scope";
import { change, get, Problem, said } from "../lib/api";
import { count, moment } from "../lib/format";
import { groupName, SETS, words } from "../lib/words";
import { around, type Block, blocks } from "./model";
import "../styles/work.css";
import "../styles/review.css";

const route = getRouteApi("/d/$domain/tests/$set/review");

const documents = new Map<string, Promise<ParsedView>>();
/** Each document is read once, and the next question's is asked for before it is needed. */
function readDocument(base: string, evidence: TestQuestion["evidence"][number]) {
  const path = `${base}/documents/${evidence.document_id}/versions/${encodeURIComponent(evidence.version)}`;
  let found = documents.get(path);
  if (!found) {
    found = get<ParsedView>(path);
    documents.set(path, found);
    found.catch(() => documents.delete(path));
  }
  return found;
}

function Excerpt({ block }: { block: Block }) {
  if (block.kind === "text")
    return (
      <p>
        {block.before}
        {block.quote && <mark>{block.quote}</mark>}
        {block.after}
      </p>
    );
  const [head, ...rows] = block.rows;
  return (
    <div className="excerpt-table">
      <table>
        {head && (
          <thead>
            <tr data-marked={head.marked || undefined}>
              {head.cells.map((cell, n) => (
                <th key={n} scope="col">
                  {head.marked ? <mark>{cell}</mark> : cell}
                </th>
              ))}
            </tr>
          </thead>
        )}
        <tbody>
          {rows.map((row, r) => (
            <tr key={r} data-marked={row.marked || undefined}>
              {row.cells.map((cell, n) => (
                <td key={n}>{row.marked ? <mark>{cell}</mark> : cell}</td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function Evidence({ evidence }: { evidence: TestQuestion["evidence"][number] }) {
  const { base, domain } = useScope();
  const [view, setView] = useState<ParsedView | null>(null);
  const [wrong, setWrong] = useState("");
  useEffect(() => {
    let stale = false;
    setView(null);
    setWrong("");
    readDocument(base, evidence).then(
      (v) => !stale && setView(v),
      (error: unknown) => !stale && setWrong(said(error)),
    );
    return () => {
      stale = true;
    };
  }, [base, evidence]);
  const found = view && around(view.text, evidence.quote);
  return (
    <figure className="evidence-doc">
      <figcaption>
        <Link
          to="/d/$domain/documents/$document"
          params={{ domain: domain.slug, document: evidence.document_id }}
        >
          {evidence.title}
        </Link>
        <span className="sub">Version {evidence.version}</span>
      </figcaption>
      {!evidence.found && (
        <p className="wrong">
          These words are not in the document. Retire the question, or fix it and import it.
        </p>
      )}
      {found ? (
        <blockquote>
          {found.cut.start && <p className="cut">…</p>}
          {blocks(found).map((block, n) => (
            <Excerpt key={n} block={block} />
          ))}
          {found.cut.end && <p className="cut">…</p>}
        </blockquote>
      ) : (
        <>
          <blockquote>
            <mark>{evidence.quote}</mark>
          </blockquote>
          {wrong ? (
            <p className="wrong">The document couldn't be read, so only the quote is shown. {wrong}</p>
          ) : view ? (
            evidence.found && <p className="sub">Shown on its own: its place couldn't be picked out.</p>
          ) : (
            <p className="sub">Reading the document.</p>
          )}
        </>
      )}
    </figure>
  );
}

function Progress({ tally }: { tally: Omit<TestQuestions, "questions" | "next_cursor"> }) {
  const { accepted, retired, waiting, out_of_reach } = tally;
  const all = Math.max(1, accepted + retired + waiting + out_of_reach);
  return (
    <div className="progress">
      <p>
        <strong className="figures">{count(accepted)}</strong> accepted,{" "}
        <span className="figures">{count(retired)}</span> retired,{" "}
        <strong className="figures">{count(waiting)}</strong> still to read.
        {out_of_reach > 0 && ` ${count(out_of_reach)} more rest on documents you can't open.`}
      </p>
      <span className="progress-bar" aria-hidden="true">
        <span style={{ width: `${(accepted / all) * 100}%` }} />
        <span data-retired style={{ width: `${(retired / all) * 100}%` }} />
      </span>
      {waiting + out_of_reach > 0 && (
        <p className="sub">A question counts towards a promotion only once a person has accepted it.</p>
      )}
    </div>
  );
}

export default function Review() {
  const first = route.useLoaderData();
  const { set } = route.useParams();
  const { base, domain } = useScope();
  const at = `${base}/test-sets/${set}/questions`;
  const [items, setItems] = useState(first.questions);
  const [cursor, setCursor] = useState(first.next_cursor);
  const [tally, setTally] = useState({
    waiting: first.waiting,
    accepted: first.accepted,
    retired: first.retired,
    out_of_reach: first.out_of_reach,
  });
  const [index, setIndex] = useState(0);
  const [retiring, setRetiring] = useState(false);
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState("");
  const [wrong, setWrong] = useState("");
  const heading = useRef<HTMLHeadingElement>(null);
  const question = items[index];

  // The next page is here before the reader reaches the end of this one.
  useEffect(() => {
    if (!cursor || index < items.length - 5) return;
    let stale = false;
    get<TestQuestions>(`${at}?state=waiting&cursor=${encodeURIComponent(cursor)}`).then(
      (page) => {
        if (stale) return;
        setItems((held) => [
          ...held,
          ...page.questions.filter((q) => !held.some((h) => h.question_id === q.question_id)),
        ]);
        setCursor(page.next_cursor);
      },
      (error: unknown) => !stale && setWrong(said(error)),
    );
    return () => {
      stale = true;
    };
  }, [at, cursor, index, items.length]);

  const next = items[index + 1];
  useEffect(() => {
    for (const e of next?.evidence ?? []) readDocument(base, e).catch(() => {});
  }, [base, next]);

  const go = useCallback((to: number) => {
    setIndex(to);
    setRetiring(false);
    setReason("");
    setNotice("");
    setWrong("");
    scrollTo(0, 0);
  }, []);

  // With the render and not a frame later: a late move of focus would take it out of the reason box,
  // and the letters typed there would then decide questions.
  const shown = useRef(index);
  useEffect(() => {
    if (shown.current === index) return;
    shown.current = index;
    heading.current?.focus({ preventScroll: true });
  }, [index]);

  const replace = (updated: TestQuestion) =>
    setItems((held) => held.map((q) => (q.question_id === updated.question_id ? updated : q)));

  /** The question as it is now, after the server said it had changed. */
  const reread = async (id: string) => {
    let from = "";
    for (;;) {
      const page = await get<TestQuestions>(`${at}?state=waiting${from}`);
      const found = page.questions.find((q) => q.question_id === id);
      if (found) return replace(found);
      if (!page.next_cursor) return;
      from = `&cursor=${encodeURIComponent(page.next_cursor)}`;
    }
  };

  const decide = async (how: "accept" | "retire") => {
    if (!question || busy) return;
    if (how === "accept" && question.state !== "waiting") return;
    if (question.state === "retired") return;
    setBusy(true);
    setWrong("");
    setNotice("");
    try {
      const body = how === "accept" ? { body_sha256: question.body_sha256 } : { reason: reason.trim() };
      const updated = await change<TestQuestion>(
        "POST",
        `${at}/${encodeURIComponent(question.question_id)}/${how}`,
        body,
      );
      replace(updated);
      setTally((t) => ({
        ...t,
        [question.state]: t[question.state] - 1,
        [updated.state]: t[updated.state] + 1,
      }));
      go(index + 1);
    } catch (error) {
      if (error instanceof Problem && error.code === "question_changed") {
        await reread(question.question_id).catch(() => {});
        setNotice("This question changed while you were reading it. Read it again before accepting.");
      } else setWrong(said(error));
    } finally {
      setBusy(false);
    }
  };

  const keys = useRef<(e: KeyboardEvent) => void>(() => {});
  keys.current = (e) => {
    if (e.metaKey || e.ctrlKey || e.altKey || e.repeat) return;
    const target = e.target as HTMLElement;
    if (target.closest("input, textarea, select, [role=dialog], [role=menu]")) return;
    if (e.key === "a") void decide("accept");
    else if (e.key === "r" && question && question.state !== "retired") setRetiring(true);
    else if ((e.key === "s" || e.key === "ArrowRight") && index < items.length) go(index + 1);
    else if ((e.key === "b" || e.key === "ArrowLeft") && index > 0) go(index - 1);
    else return;
    e.preventDefault();
  };
  useEffect(() => {
    const listen = (e: KeyboardEvent) => keys.current(e);
    addEventListener("keydown", listen);
    return () => removeEventListener("keydown", listen);
  }, []);

  const name = SETS[set] ?? set;
  return (
    <Page crumbs={[{ label: "Test sets", to: `/d/${domain.slug}/tests` }, { label: `Read the ${name}` }]}>
      <Progress tally={tally} />
      {set === "sealed" && (
        <p className="sub">Sealed questions: your name and how many you read are kept in the audit log.</p>
      )}
      {!question ? (
        <div className="review-done">
          <h1 ref={heading} tabIndex={-1}>
            {tally.waiting === 0
              ? "Every question you can open has been read."
              : "That is the end of the list."}
          </h1>
          <p>
            {tally.waiting > 0 && `${count(tally.waiting)} you skipped are still to read. `}
            <Link to="/d/$domain/tests" params={{ domain: domain.slug }}>
              Back to the test sets
            </Link>
          </p>
          {tally.waiting > 0 && (
            <p>
              <button type="button" className="button primary" onClick={() => location.reload()}>
                Read the skipped ones
              </button>
            </p>
          )}
          {index > 0 && (
            <p>
              <button type="button" className="button" onClick={() => go(index - 1)}>
                Previous question <kbd>←</kbd>
              </button>
            </p>
          )}
        </div>
      ) : (
        <article className="review" data-state={question.state}>
          <div className="review-question">
            <p className="sub">
              {words(question.type)} · <code>{question.question_id}</code>
              {question.origin === "generated" && " · written by a model"}
            </p>
            <h1 ref={heading} tabIndex={-1} data-size={question.text.length > 140 ? "long" : undefined}>
              {question.text}
            </h1>
            <dl>
              <dt>Expected answer</dt>
              <dd className="review-expected">{question.expected}</dd>
              <dt>Asked by</dt>
              <dd>
                {question.asker_groups.length ? question.asker_groups.map(groupName).join(", ") : "Anyone"}
                {question.as_of && `, as of ${question.as_of}`}
              </dd>
            </dl>
            {notice && (
              <p className="notice" role="status">
                {notice}
              </p>
            )}
            {wrong && (
              <p className="wrong" role="alert">
                {wrong}
              </p>
            )}
            {question.state !== "waiting" && (
              <p className="review-decided" role="status">
                {question.state === "accepted" ? "✓ Accepted" : "✕ Retired"}
                {question.decided_by && ` by ${question.decided_by}`}
                {question.decided_at && `, ${moment(question.decided_at)}`}
                {question.reason && `: ${question.reason}`}
              </p>
            )}
            {retiring ? (
              <form
                className="retire"
                onSubmit={(e) => {
                  e.preventDefault();
                  if (reason.trim()) void decide("retire");
                }}
                onKeyDown={(e) => e.key === "Escape" && setRetiring(false)}
              >
                <label className="field">
                  Why retire it?
                  <input
                    // biome-ignore lint/a11y/noAutofocus: the reader asked to type a reason by pressing R
                    autoFocus
                    required
                    maxLength={500}
                    value={reason}
                    onChange={(e) => setReason(e.target.value)}
                  />
                </label>
                <button type="submit" className="button primary" disabled={busy || !reason.trim()}>
                  Retire <kbd>Enter</kbd>
                </button>
                <button type="button" className="button" onClick={() => setRetiring(false)}>
                  Keep it <kbd>Esc</kbd>
                </button>
              </form>
            ) : (
              <div className="review-actions">
                {question.state === "waiting" && (
                  <button
                    type="button"
                    className="button primary"
                    disabled={busy}
                    onClick={() => void decide("accept")}
                  >
                    Accept <kbd>A</kbd>
                  </button>
                )}
                {question.state !== "retired" && (
                  <button type="button" className="button" disabled={busy} onClick={() => setRetiring(true)}>
                    Retire <kbd>R</kbd>
                  </button>
                )}
                <button type="button" className="button" onClick={() => go(index + 1)}>
                  {question.state === "waiting" ? "Skip" : "Next"} <kbd>S</kbd>
                </button>
                <button type="button" className="button" disabled={index === 0} onClick={() => go(index - 1)}>
                  Back <kbd>B</kbd>
                </button>
              </div>
            )}
          </div>
          <section className="review-evidence" aria-label="Evidence">
            {question.evidence.length === 0 ? (
              <p className="sub">This question should be refused, so it rests on no evidence.</p>
            ) : (
              question.evidence.map((e) => (
                <Evidence key={`${question.question_id}-${e.document_id}-${e.quote}`} evidence={e} />
              ))
            )}
          </section>
        </article>
      )}
    </Page>
  );
}
