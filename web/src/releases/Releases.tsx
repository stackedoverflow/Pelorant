// What answers are served from, what would change if a release were made now, and everything that
// has been live.
import { getRouteApi, Link, useRouter } from "@tanstack/react-router";
import { useState } from "react";
import type { Draft, Job, Release, ReleaseRow } from "../../../contracts/api";
import { Page } from "../app/Page";
import { can, useScope } from "../app/scope";
import { change, Problem, said } from "../lib/api";
import { count, measure, moment } from "../lib/format";
import { useWhile } from "../lib/refresh";
import { NEVER_REFUSES, score } from "../lib/say";
import { settingName, words, workName } from "../lib/words";
import { Confirm, State } from "../ui/parts";
import { differences, RELEASE_STATE, rolledBack, settingValue, spans, stretch, type Way } from "./model";
import "../styles/work.css";

const route = getRouteApi("/d/$domain/releases");

export function Differences({ changes }: { changes: Parameters<typeof differences>[0] }) {
  const rows = differences(changes);
  if (rows.length === 0) return <p className="empty">Nothing differs.</p>;
  return (
    <>
      {(["Documents", "Settings"] as const).map((group) => {
        const mine = rows.filter((r) => r.group === group);
        if (mine.length === 0) return null;
        return (
          <div key={group}>
            <h3>
              {group}, {count(mine.reduce((n, r) => n + (r.stands_for ?? 1), 0))} changed
            </h3>
            <ul className="rows differences">
              {mine.map((r) => (
                <li key={r.key}>
                  <span>{r.what}</span>
                  <span>
                    {r.before && (
                      <>
                        <span className="was">{r.before}</span> <span aria-hidden="true">→</span>
                        <span className="sr-only">became</span>{" "}
                      </>
                    )}
                    <b>{r.after}</b>
                  </span>
                </li>
              ))}
            </ul>
          </div>
        );
      })}
    </>
  );
}

// A refusal line is typed as the score people see everywhere else, and stored in millionths.
const MILLION = 1_000_000;
const isLine = (path: string) => path === "refusal_threshold";
const typed = (s: Draft["settings"][number]) =>
  !isLine(s.path) ? String(s.value) : s.value === NEVER_REFUSES ? "" : String(Number(s.value) / MILLION);
const stored = (path: string, text: string) =>
  isLine(path) ? Math.round(Number(text) * MILLION) : Number(text);

function Publish({ draft, line }: { draft: Draft; line: number | undefined }) {
  const { base } = useScope();
  const router = useRouter();
  const [note, setNote] = useState("");
  const [changes, setChanges] = useState<Record<string, string>>(
    line === undefined ? {} : { refusal_threshold: String(line / MILLION) },
  );
  const [busy, setBusy] = useState(false);
  const [wrong, setWrong] = useState("");
  const { passages, highest_cost_nano: highest } = draft.to_embed;
  const set = (path: string, value: string) => setChanges({ ...changes, [path]: value });
  return (
    <form
      className="publish"
      onSubmit={(e) => {
        e.preventDefault();
        setBusy(true);
        setWrong("");
        const chosen = Object.fromEntries(
          draft.settings
            // An emptied box asks for no change.
            .filter((s) => changes[s.path] && changes[s.path] !== typed(s))
            .map((s) => [s.path, s.choices ? changes[s.path] : stored(s.path, changes[s.path] as string)]),
        );
        change<Release>("POST", `${base}/releases`, {
          note: note.trim(),
          ...(Object.keys(chosen).length > 0 && { changes: chosen }),
        })
          .then(async () => {
            setNote("");
            setChanges({});
            await router.invalidate();
          })
          .catch((error: unknown) => setWrong(said(error)))
          .finally(() => setBusy(false));
      }}
    >
      {line !== undefined && (
        <p className="notice">
          This release would refuse a question whose best passage scores under {score(line)}. Say what it is
          for and publish it, then test it before it goes live.
        </p>
      )}
      <details open={line !== undefined}>
        <summary>Change a setting for this release only</summary>
        <div className="settings">
          {draft.settings.map((s) => (
            <label key={s.path} className="field" htmlFor={s.path}>
              <span>
                {settingName(s.path)}
                <span className="sub">
                  Now {settingValue(s.path, s.value)}, set by{" "}
                  {s.origin === "built_in" ? "the product" : `the ${s.origin}`}
                </span>
              </span>
              {s.choices ? (
                <select
                  value={changes[s.path] ?? String(s.value)}
                  onChange={(e) => set(s.path, e.target.value)}
                >
                  {s.choices.map((c) => (
                    <option key={c} value={c}>
                      {words(c)}
                    </option>
                  ))}
                </select>
              ) : (
                <input
                  id={s.path}
                  type="number"
                  min={isLine(s.path) ? (s.low ?? 0) / MILLION : s.low}
                  max={isLine(s.path) ? (s.high ?? 0) / MILLION : s.high}
                  step={isLine(s.path) ? "any" : undefined}
                  placeholder={isLine(s.path) ? "not tuned" : undefined}
                  value={changes[s.path] ?? typed(s)}
                  onChange={(e) => set(s.path, e.target.value)}
                />
              )}
            </label>
          ))}
        </div>
      </details>
      <label className="field">
        What is this release for?
        <input required value={note} onChange={(e) => setNote(e.target.value)} />
      </label>
      <p className="sub">
        {passages === 0
          ? "Every passage is already embedded."
          : `${count(passages)} passages need embedding, at most ${highest === null ? "nothing: the model is free" : measure(highest, "nano_usd")}.`}{" "}
        Publishing builds it. It goes live only when you promote it.
      </p>
      {wrong && (
        <p className="wrong" role="alert">
          {wrong}
        </p>
      )}
      <button type="submit" className="button primary" disabled={busy}>
        {busy ? "Publishing" : "Publish a release"}
      </button>
    </form>
  );
}

const FAILED_SINCE =
  "A safety check has failed for the running version of Pelorant since that test, so its decision can't be used. Fix the fault and test again.";

function Promote({ release, way }: { release: ReleaseRow; way: Way }) {
  const { base, domain } = useScope();
  const router = useRouter();
  // A safety check that failed after the gate run takes its decision away, so promoting needs a reason.
  const [failedSince, setFailedSince] = useState(false);
  const without = way.kind === "without" || failedSince;
  return (
    <Confirm
      trigger="Promote"
      title={`Promote release ${release.number}?`}
      action={without ? "Promote without the gate" : "Promote"}
      {...(without && { reason: "Why promote it without the gate?" })}
      primary={way.kind === "gate" && !failedSince}
      onConfirm={async (reason) => {
        try {
          await change("POST", `${base}/releases/${release.release_id}/promote`, {
            ...(way.kind === "gate" && !failedSince && { decision_id: way.decision_id }),
            ...(without && { reason }),
          });
        } catch (error) {
          if (!(error instanceof Problem) || error.code !== "check_failed_since") throw error;
          setFailedSince(true);
          throw new Error(FAILED_SINCE);
        }
        await router.invalidate();
      }}
    >
      {way.kind === "first" && (
        <p>This is the first release to go live here, so there is nothing to compare it with.</p>
      )}
      {way.kind === "gate" && !failedSince && (
        <p>
          The gate compared it with release {way.live}, which is live, and said promote.{" "}
          <Link to="/d/$domain/reports/$run" params={{ domain: domain.slug, run: way.run_id }}>
            Read the report
          </Link>
          .
        </p>
      )}
      {way.kind === "without" && (
        <p>
          No gate decision says to promote release {release.number}
          {way.live === null ? "" : ` over release ${way.live}`}. You can still promote it. It will be shown
          as “Promoted without the gate”, with your reason, wherever it appears.
        </p>
      )}
      {failedSince && way.kind === "gate" && (
        <p>
          You can still promote release {release.number} with a reason. It will be shown as “Promoted without
          the gate”.{" "}
          <Link to="/d/$domain/reports/$run" params={{ domain: domain.slug, run: way.run_id }}>
            Read the report
          </Link>
          .
        </p>
      )}
      <p>The next question is answered from it.</p>
    </Confirm>
  );
}

function RollBack({ release }: { release: ReleaseRow }) {
  const { base } = useScope();
  const router = useRouter();
  return (
    <Confirm
      trigger="Roll back to it"
      title={`Roll back to release ${release.number}?`}
      action="Roll back"
      reason="Why roll back?"
      onConfirm={async (reason) => {
        await change("POST", `${base}/releases/roll-back`, { release_id: release.release_id, reason });
        await router.invalidate();
      }}
    >
      <p>The next question is answered from release {release.number}. The reason is kept in the history.</p>
    </Confirm>
  );
}

export default function Releases() {
  const { releases, draft, traffic, jobs, ways } = route.useLoaderData();
  const { line } = route.useSearch();
  const scope = useScope();
  const { domain } = scope;
  useWhile(releases.some((r) => r.state === "building"));
  const now = Date.now();
  const stretches = spans(traffic.history, now);
  const start = stretches[0]?.from ?? now;
  const live = traffic.live;
  const back = rolledBack(traffic.history);
  return (
    <Page crumbs={[{ label: "Releases" }]}>
      <h1 className="screen-title">{live ? `Release ${live.number} is live.` : "Nothing is live yet."}</h1>
      <p className="lede">
        {live
          ? `Since ${moment(live.live_since)}, from ${count(live.documents)} documents.`
          : "Questions can't be answered until a release is promoted."}
        {live?.gated === "without_gate" && " Promoted without the gate."}
        {live && back && back.from !== null && ` Rolled back from release ${back.from}`}
        {live && back && back.from !== null && (back.reason ? `: ${back.reason.replace(/\.$/, "")}.` : ".")}
      </p>

      {stretches.length > 0 && (
        <section aria-labelledby="was-live">
          <h2 id="was-live">What was live, and when</h2>
          <ol className="axis">
            {stretches.map((s) => (
              <li
                key={s.from}
                style={{ flexGrow: Math.max(s.to - s.from, (now - start) / 20) }}
                data-live={s.live || undefined}
              >
                <b>Release {s.release}</b>
                <span>{stretch(s)}</span>
              </li>
            ))}
          </ol>
        </section>
      )}

      {draft && (
        <section aria-labelledby="draft">
          <h2 id="draft">
            {draft.changes.length === 0
              ? "A release made now would be the same as the live one"
              : "What a release made now would change"}
          </h2>
          {draft.not_ready.length > 0 && (
            <p className="notice" data-tone="hold">
              Left out, because they aren't ready: {draft.not_ready.map((d) => d.title).join(", ")}.
            </p>
          )}
          {draft.changes.length > 0 && <Differences changes={draft.changes} />}
          {can(scope, "release.create") && <Publish draft={draft} line={line} />}
        </section>
      )}

      <section aria-labelledby="all">
        <h2 id="all">Every release</h2>
        {releases.length === 0 ? (
          <p className="empty">No release yet.</p>
        ) : (
          <ul className="rows releases">
            {releases.map((r) => {
              const state = RELEASE_STATE[r.state];
              const job: Job | undefined = jobs.find((j) => j.job_id === r.job_id);
              const way = ways[r.release_id];
              return (
                <li key={r.release_id}>
                  <span>
                    <Link
                      className="name"
                      to="/d/$domain/releases/$release"
                      params={{ domain: domain.slug, release: r.release_id }}
                    >
                      Release {r.number}
                    </Link>
                    <span className="sub">{r.note || "No note"}</span>
                  </span>
                  <span>
                    <State tone={state.tone}>{state.label}</State>
                    {r.gated === "without_gate" && (
                      <span className="wrong sub">Promoted without the gate</span>
                    )}
                    {r.state === "building" && job?.progress && (
                      <span className="sub">
                        {workName(job.progress.stage)}, {count(job.progress.done)} of{" "}
                        {count(job.progress.total)}
                      </span>
                    )}
                  </span>
                  <span className="sub">
                    {count(r.documents)} documents
                    {r.passages === null ? "" : `, ${count(r.passages)} passages`}. Made{" "}
                    {moment(r.created_at)}
                    {r.created_by ? ` by ${r.created_by}` : ""}.
                  </span>
                  <span className="actions">
                    {way && can(scope, "release.promote") && <Promote release={r} way={way} />}
                    {r.state === "retired" && can(scope, "release.roll_back") && <RollBack release={r} />}
                  </span>
                </li>
              );
            })}
          </ul>
        )}
      </section>

      {traffic.history.length > 0 && (
        <details>
          <summary>Every change of what is live</summary>
          <ul className="rows">
            {traffic.history.map((h) => (
              <li key={h.change_id}>
                <span>
                  {words(h.change)}
                  {h.to ? `: release ${h.to.number}` : ""}
                  {h.from ? `, after release ${h.from.number}` : ""}. {moment(h.at)}
                  {h.actor ? ` by ${h.actor}` : ""}.
                </span>
                {h.reason && (
                  <span className="sub">
                    {h.gated === "without_gate" ? "Promoted without the gate: " : "Reason: "}
                    {h.reason}
                  </span>
                )}
              </li>
            ))}
          </ul>
        </details>
      )}
    </Page>
  );
}
