// One document as it was read, beside the page it was read from. Pointing at either marks the
// other, so a table or a paragraph read wrongly shows at once.
import { getRouteApi, useRouter } from "@tanstack/react-router";
import { useEffect, useMemo, useRef, useState } from "react";
import { Button } from "react-aria-components/Button";
import type { Deletion, ParsedView } from "../../../contracts/api";
import { Page } from "../app/Page";
import { can, useScope } from "../app/scope";
import { change, file, get, said } from "../lib/api";
import { basisPoints, count, moment } from "../lib/format";
import { useWhile } from "../lib/refresh";
import { Choice, Confirm, State } from "../ui/parts";
import { DOCUMENT_STATE, lost, type Piece, PROBLEM, pieces, table } from "./model";
import type { Group } from "./Upload";
import "../styles/work.css";

const route = getRouteApi("/d/$domain/documents/$document");

/** The page as it looks, fetched with the sign-in the address alone doesn't carry. */
function usePicture(path: string | null) {
  const [picture, setPicture] = useState<{ url?: string; wrong?: string }>({});
  useEffect(() => {
    setPicture({});
    if (!path) return;
    const stop = new AbortController();
    let url = "";
    file(path, stop.signal)
      .then((blob) => {
        url = URL.createObjectURL(blob);
        setPicture({ url });
      })
      .catch((error: unknown) => {
        if (!stop.signal.aborted) setPicture({ wrong: said(error) });
      });
    return () => {
      stop.abort();
      URL.revokeObjectURL(url);
    };
  }, [path]);
  return picture;
}

async function download(path: string, name: string) {
  const link = document.createElement("a");
  link.href = URL.createObjectURL(await file(path));
  link.download = name;
  link.click();
  URL.revokeObjectURL(link.href);
}

function Text({ parts, passages }: { parts: Piece[]; passages: boolean }) {
  return parts.map((p) => (
    <span key={p.start}>
      {passages &&
        p.begins.map((n) => (
          <span key={n} className="passage-mark">
            Passage {n}
          </span>
        ))}
      {p.lost ? (
        <mark className="lost" title="In no passage, so no answer can use it">
          {p.text}
        </mark>
      ) : p.flagged ? (
        <mark>{p.text}</mark>
      ) : (
        p.text
      )}
    </span>
  ));
}

function Reading({ view, at }: { view: ParsedView; at: number | undefined }) {
  const chars = useMemo(() => Array.from(view.text), [view.text]);
  const gone = useMemo(() => lost(chars, view.chunks), [chars, view.chunks]);
  const navigate = route.useNavigate();
  const search = route.useSearch();
  const [on, setOn] = useState<number | null>(null);
  const [passages, setPassages] = useState(false);
  const paged = view.pages.length > 0;
  const page = paged ? (view.pages.find((p) => p.page === at) ?? view.pages[0])?.page : undefined;
  const { base } = useScope();
  const root = `${base}/documents/${view.document_id}/versions/${encodeURIComponent(view.version)}`;
  const picture = usePicture(page === undefined ? null : `${root}/pages/${page}.png`);
  const size = view.pages.find((p) => p.page === page);
  const shown = view.blocks
    .map((block, i) => ({ block, i }))
    .filter(({ block }) => page === undefined || block.page === page);
  const list = useRef<HTMLDivElement>(null);
  const turn = (p: number) => void navigate({ search: { ...search, page: p }, replace: true });
  const point = (i: number) => ({
    "data-on": on === i || undefined,
    onMouseEnter: () => setOn(i),
    onFocus: () => setOn(i),
  });
  const holding = (start: number, end: number) =>
    view.chunks.filter((c) => c.spans.some((s) => s.start < end && s.end > start)).map((c) => c.ordinal + 1);
  const unheld = gone.reduce((n, s) => n + (s.end - s.start), 0);
  return (
    <>
      {(view.problems.length > 0 || unheld > 0) && (
        <section className="problems" aria-label="Problems found while reading">
          <h2>Check these</h2>
          <ul className="rows">
            {view.problems.map((p) => (
              <li key={`${p.code}-${p.page}-${p.span?.start}-${p.detail}`}>
                <span>
                  <State tone="hold">{PROBLEM[p.code]}</State> {p.detail}
                </span>
                {p.page !== null && paged && (
                  <Button className="link" onPress={() => turn(p.page as number)}>
                    Page {p.page}
                  </Button>
                )}
              </li>
            ))}
            {unheld > 0 && (
              <li>
                <span className="wrong">
                  {count(unheld)} characters are in no passage, so no answer can use them. They are marked in
                  the text.
                </span>
              </li>
            )}
          </ul>
        </section>
      )}
      <p className="sentence">
        {paged && page !== undefined && (
          <>
            <span>Page</span>
            <Choice
              name="Page"
              value={String(page)}
              options={view.pages.map((p) => [String(p.page), `${p.page} of ${view.pages.length}`] as const)}
              onPick={(p) => turn(Number(p))}
            />
          </>
        )}
        <label>
          <input type="checkbox" checked={passages} onChange={(e) => setPassages(e.target.checked)} />
          Show where each of the {count(view.chunks.length)} passages begins
        </label>
      </p>
      {!paged && (
        <p className="notice">
          This file has no pages, so there is no picture to check the text against. Download the original to
          compare.
        </p>
      )}
      {/* biome-ignore lint/a11y/noStaticElementInteractions: leaving only clears the marking */}
      <div className="beside" data-paged={paged || undefined} onMouseLeave={() => setOn(null)}>
        {paged && (
          <figure className="page-picture">
            <div className="paper" style={size && { aspectRatio: `${size.width} / ${size.height}` }}>
              {picture.url ? (
                <img src={picture.url} alt={`Page ${page} of the original file`} />
              ) : (
                <p>{picture.wrong ?? "Drawing the page."}</p>
              )}
              {shown.map(({ block, i }) => {
                if (!block.box) return null;
                const [, x0, y0, x1, y1] = block.box;
                const bad = view.problems.some(
                  (p) => p.span && p.span.start < block.end && p.span.end > block.start,
                );
                const missing = gone.some((s) => s.start < block.end && s.end > block.start);
                return (
                  <button
                    key={i}
                    type="button"
                    className="box"
                    aria-label={`Show the text read from this ${block.kind.replace("_", " ")}`}
                    data-mark={missing ? "lost" : bad ? "problem" : undefined}
                    data-band={passages ? (holding(block.start, block.end)[0] ?? 0) % 2 : undefined}
                    style={{
                      left: `${x0 / 10}%`,
                      top: `${y0 / 10}%`,
                      width: `${(x1 - x0) / 10}%`,
                      height: `${(y1 - y0) / 10}%`,
                    }}
                    {...point(i)}
                    onClick={() =>
                      list.current?.querySelector(`[data-block="${i}"]`)?.scrollIntoView({ block: "nearest" })
                    }
                  />
                );
              })}
            </div>
            <figcaption className="sub">The original page</figcaption>
          </figure>
        )}
        <div className="read" ref={list}>
          {shown.map(({ block, i }) => {
            const parts = pieces(chars, block, view, gone);
            const t = block.kind === "table" ? table(chars.slice(block.start, block.end).join("")) : null;
            const held = holding(block.start, block.end);
            return (
              // biome-ignore lint/a11y/noNoninteractiveTabindex: focus marks the box, as pointing does
              <div key={i} tabIndex={0} className="block" data-kind={block.kind} data-block={i} {...point(i)}>
                {t ? (
                  <>
                    {passages && <span className="passage-mark">In passage {held.join(", ") || "none"}</span>}
                    <div className="table-scroll">
                      <table className="plain">
                        <caption className="sr-only">Table as it was read</caption>
                        <tbody>
                          {t.rows.map((row, r) => (
                            <tr key={r} data-odd={row.length !== t.cells || undefined}>
                              {row.map((cell, c) => {
                                const Cell = r === 0 ? "th" : "td";
                                return <Cell key={c}>{cell || <span className="sub">Empty</span>}</Cell>;
                              })}
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                    {t.rows.some((r) => r.length !== t.cells) && (
                      <p className="wrong">
                        The marked rows don't have {t.cells} cells like the others. Check them against the
                        page.
                      </p>
                    )}
                    {parts.some((p) => p.lost) && (
                      <p className="wrong">Part of this table is in no passage.</p>
                    )}
                  </>
                ) : (
                  <p>
                    <Text parts={parts} passages={passages} />
                  </p>
                )}
              </div>
            );
          })}
          {shown.length === 0 && <p className="empty">No text was read from this page.</p>}
        </div>
      </div>
    </>
  );
}

export default function DocumentPage() {
  const { detail, view, groups } = route.useLoaderData();
  const search = route.useSearch();
  const navigate = route.useNavigate();
  const router = useRouter();
  const scope = useScope();
  const { base } = scope;
  const [deletion, setDeletion] = useState<Deletion | null>(null);
  const version = search.v ?? view?.version ?? detail.current_version;
  const held = detail.history.find((h) => h.version === version) ?? detail.history[0];
  const at = `${base}/documents/${detail.document_id}`;
  useWhile(!deletion && (detail.state === "waiting" || detail.state === "parsing"));
  // The purge runs after the answer to the request, so what it removed is asked for until it is there.
  useEffect(() => {
    if (!deletion || deletion.removed) return;
    const timer = setInterval(() => {
      void get<Deletion[]>(`${base}/deletions`).then((all) => {
        const found = all.find((d) => d.deletion_id === deletion.deletion_id);
        if (found) setDeletion(found);
      });
    }, 1500);
    return () => clearInterval(timer);
  }, [deletion, base]);
  const state = DOCUMENT_STATE[detail.state];
  const crumbs = [
    { label: "Documents", to: `/d/${scope.domain.slug}/documents` },
    { label: detail.title || "Deleted document" },
  ];

  if (deletion) {
    const r = deletion.removed;
    return (
      <Page crumbs={crumbs}>
        <h1 className="screen-title">{r ? "Deleted, and checked." : "Hidden. Removing it now."}</h1>
        <p className="lede" role="status">
          No answer can use it any more.
          {r
            ? " The purge then looked in each place again and found nothing left."
            : " The copies are being removed."}
        </p>
        {r && (
          <ul className="rows">
            <li>Files removed: {count(r.files)}</li>
            <li>Passages removed: {count(r.passages)}</li>
            <li>Search vectors removed: {count(r.vectors)}</li>
            <li>Stored embeddings removed: {count(r.stored_embeddings)}</li>
            <li>Traces cleared of its text: {count(r.traces_scrubbed)}</li>
            <li>
              Test questions about it deleted:{" "}
              {r.test_questions === null ? "Not measured" : count(r.test_questions)}
            </li>
            <li>
              Stored copies of test sets deleted:{" "}
              {r.test_set_copies === null ? "Not measured" : count(r.test_set_copies)}
            </li>
          </ul>
        )}
        <p className="notice">What this can't reach: backups, and whatever a hosted model provider keeps.</p>
      </Page>
    );
  }

  return (
    <Page crumbs={crumbs}>
      <h1 className="screen-title">{detail.title || "Deleted document"}</h1>
      <p className="lede">
        <State tone={state.tone}>{state.label}</State>.{" "}
        {detail.in_live_release ? "The live release answers from it." : "The live release doesn't hold it."}
      </p>
      <p className="sub">
        May be read by {detail.access_groups.map((g) => g.name).join(", ")}.
        {held &&
          ` Version ${held.version}, in force from ${held.effective_from}${held.effective_to ? ` to ${held.effective_to}` : ""}, uploaded ${moment(held.created_at)}. In the last 30 days it was retrieved ${count(held.retrieved_30d)} times and cited ${count(held.cited_30d)}.`}
        {view?.checks &&
          ` A second, simpler reader agrees on ${basisPoints(view.checks.shared_bp)} of the words.`}
      </p>
      <p className="actions">
        {detail.history.length > 1 && version && (
          <Choice
            name="Version"
            value={version}
            options={detail.history.map((h) => [h.version, `Version ${h.version}`] as const)}
            onPick={(v) => void navigate({ search: { v } })}
          />
        )}
        {held && (
          <Button
            className="button"
            onPress={() =>
              void download(
                `${at}/versions/${encodeURIComponent(held.version)}/original`,
                `${detail.title}${held.media_type.includes("pdf") ? ".pdf" : held.media_type.includes("word") ? ".docx" : ".md"}`,
              )
            }
          >
            Download the original
          </Button>
        )}
        {can(scope, "document.set_access") && groups.length > 0 && (
          <Access groups={groups} held={detail.access_groups.map((g) => g.group_id)} at={at} />
        )}
        {can(scope, "document.delete") && (
          <Confirm
            trigger="Delete"
            title={`Delete ${detail.title}?`}
            action="Delete it"
            reason="Why is it being deleted?"
            onConfirm={async (reason) => {
              setDeletion(await change<Deletion>("DELETE", at, { reason }));
              router.clearCache();
            }}
          >
            <p>
              Answers stop using it at once. Its files, passages and search entries are then removed, its text
              is cleared from stored traces, and each place is checked.
            </p>
            <p>
              Test questions whose answer is in this document are deleted too. A test that used them keeps its
              report but can't be continued.
            </p>
            <p>What this can't reach: backups, and whatever a hosted model provider keeps.</p>
          </Confirm>
        )}
      </p>
      {held?.state === "failed" && (
        <p className="notice" data-tone="hold">
          Reading this version failed{held.error ? ` (${held.error})` : ""}. Upload a corrected file with the
          same name.
        </p>
      )}
      {view ? (
        <Reading key={view.version} view={view} at={search.page} />
      ) : (
        <p className="empty">The text appears here once the file has been read.</p>
      )}
    </Page>
  );
}

function Access({ groups, held, at }: { groups: Group[]; held: string[]; at: string }) {
  const router = useRouter();
  const [chosen, setChosen] = useState(held);
  return (
    <Confirm
      trigger="Change who may read it"
      title="Who may read this document?"
      action="Save"
      onConfirm={async () => {
        if (chosen.length === 0) throw new Error("Choose at least one group.");
        await change("PUT", `${at}/access`, { access_groups: chosen });
        await router.invalidate();
      }}
    >
      <p>This applies from the next question.</p>
      <fieldset>
        <legend className="sr-only">Access groups</legend>
        {groups.map((g) => (
          <label key={g.group_id}>
            <input
              type="checkbox"
              checked={chosen.includes(g.group_id)}
              onChange={(e) =>
                setChosen(e.target.checked ? [...chosen, g.group_id] : chosen.filter((x) => x !== g.group_id))
              }
            />
            {g.name}
          </label>
        ))}
      </fieldset>
    </Confirm>
  );
}
