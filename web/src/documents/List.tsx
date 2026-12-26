// Every document of this domain: whether it was read, what was wrong with it and who may see it.
// Uploading happens here, and nothing is sent before somebody may read it.
import { getRouteApi, Link } from "@tanstack/react-router";
import type { DocumentState } from "../../../contracts/api";
import { Page } from "../app/Page";
import { can, useScope } from "../app/scope";
import { count, moment } from "../lib/format";
import { useWhile } from "../lib/refresh";
import { workName } from "../lib/words";
import { Choice, State } from "../ui/parts";
import { DOCUMENT_STATE } from "./model";
import { Upload } from "./Upload";
import "../styles/work.css";

const route = getRouteApi("/d/$domain/documents");

const STATES = [
  ["", "in any state"],
  ["ready", "that were read"],
  ["failed", "that couldn't be read"],
  ["parsing", "being read"],
  ["waiting", "waiting to be read"],
] as const;

export default function Documents() {
  const { documents, jobs, groups, deletions } = route.useLoaderData();
  const search = route.useSearch();
  const navigate = route.useNavigate();
  const scope = useScope();
  const rows = documents.items;
  useWhile(jobs.length > 0 || rows.some((d) => d.state === "waiting" || d.state === "parsing"));
  const set = (next: typeof search) => void navigate({ search: next, replace: true });
  return (
    <Page crumbs={[{ label: "Documents" }]}>
      <h1 className="screen-title">Documents</h1>
      <p className="lede">What answers can be written from, and who may read each one.</p>
      {can(scope, "document.upload") && <Upload groups={groups} />}
      <form
        className="sentence"
        onSubmit={(e) => {
          e.preventDefault();
          const q = String(new FormData(e.currentTarget).get("q")).trim();
          set({ ...(search.state && { state: search.state }), ...(q && { q }) });
        }}
      >
        <span>Showing documents</span>
        <Choice
          name="State"
          value={search.state ?? ""}
          options={STATES}
          onPick={(state) => set({ ...(search.q && { q: search.q }), ...(state && { state }) })}
        />
        <label>
          <span>named</span>
          <input key={search.q} name="q" type="search" defaultValue={search.q ?? ""} placeholder="anything" />
        </label>
      </form>
      {rows.length === 0 ? (
        <p className="empty">
          {search.q || search.state ? "No document matches." : "No documents yet. Upload some above."}
        </p>
      ) : (
        <div className="table-scroll">
          <table className="plain list">
            <caption className="sr-only">Documents, most recently changed first</caption>
            <thead>
              <tr>
                <th scope="col">Document</th>
                <th scope="col">State</th>
                <th scope="col" className="num">
                  Problems
                </th>
                <th scope="col">Who may read it</th>
                <th scope="col" className="num">
                  Words
                </th>
                <th scope="col">Changed</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((d) => {
                const state = DOCUMENT_STATE[d.state as DocumentState];
                const job = jobs.find((j) => j.subject_id === d.document_id);
                return (
                  <tr key={d.document_id}>
                    <th scope="row">
                      <Link
                        to="/d/$domain/documents/$document"
                        params={{ domain: scope.domain.slug, document: d.document_id }}
                      >
                        {d.title || "Deleted document"}
                      </Link>
                      <span className="sub">
                        {d.current_version ? `Version ${d.current_version}` : "No version in force"}
                        {d.in_live_release ? ", in the live release" : ", not in the live release"}
                      </span>
                    </th>
                    <td>
                      <State tone={state.tone}>{state.label}</State>
                      {job?.progress && (
                        <span className="sub">
                          {workName(job.progress.stage)}, {job.progress.done} of {job.progress.total}
                        </span>
                      )}
                    </td>
                    <td className="num" data-label="Problems">
                      {d.problems ? <b className="wrong">{d.problems}</b> : "None"}
                    </td>
                    <td>{d.access_groups.map((g) => g.name).join(", ")}</td>
                    <td className="num" data-label="Words">
                      {d.words === null ? "Not measured" : count(d.words)}
                    </td>
                    <td>{moment(d.updated_at)}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
      {documents.next_cursor && (
        <p className="sub">Older documents aren't shown. Search by name to find one.</p>
      )}
      {deletions.length > 0 && (
        <section>
          <h2>Deleted</h2>
          <ul className="rows">
            {deletions.map((d) => (
              <li key={d.deletion_id}>
                <span>
                  {d.version ? `Version ${d.version} of a document` : "A document"}, {moment(d.requested_at)}:{" "}
                  {d.reason}
                </span>
                <span className="sub">
                  {d.removed
                    ? `Removed and checked. Files: ${count(d.removed.files)}, passages: ${count(d.removed.passages)}, traces cleared: ${count(d.removed.traces_scrubbed)}.`
                    : "Hidden from every answer. Removal has not finished."}
                </span>
              </li>
            ))}
          </ul>
        </section>
      )}
    </Page>
  );
}
