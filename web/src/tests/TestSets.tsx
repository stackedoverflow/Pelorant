// The questions a release is tried on: bringing them in, and starting a run once its size and
// highest cost have been seen.
import { getRouteApi, Link, useRouter } from "@tanstack/react-router";
import { useState } from "react";
import type { NewRun, RunEstimate, RunRow, TestSetImport } from "../../../contracts/api";
import shared from "../../../contracts/words.json";
import { Page } from "../app/Page";
import { can, useScope } from "../app/scope";
import { change, get, said } from "../lib/api";
import { count, measure, moment } from "../lib/format";
import { BUILT_IN, CRITICAL, CRITICAL_MARGIN, overrides } from "../lib/gate";
import { useWhile } from "../lib/refresh";
import { groupName, words } from "../lib/words";
import { Choice, Confirm } from "../ui/parts";
import "../styles/work.css";
import { Gate } from "./Gate";

const route = getRouteApi("/d/$domain/tests");

const SETS = {
  dev: "For development",
  sealed: "Sealed, for deciding",
  regression: "Past mistakes",
  adversarial: "Attacks",
} as const;
const PROBLEM = {
  unknown_document: "Names a document that isn't here",
  unknown_group: "Names an access group that isn't here",
  evidence_not_found: "Its evidence isn't in the document",
  bad_format: "The line can't be read",
} as const;

function Import() {
  const { base } = useScope();
  const router = useRouter();
  const [set, setSet] = useState<keyof typeof SETS>("dev");
  const [result, setResult] = useState<TestSetImport | null>(null);
  const [wrong, setWrong] = useState("");
  const [busy, setBusy] = useState(false);
  return (
    <form
      className="publish"
      onSubmit={(e) => {
        e.preventDefault();
        const data = new FormData(e.currentTarget);
        setBusy(true);
        setWrong("");
        setResult(null);
        (data.get("file") as File)
          .text()
          .then((lines) =>
            change<TestSetImport>("POST", `${base}/test-sets`, { set, name: data.get("name"), lines }),
          )
          .then(async (r) => {
            setResult(r);
            await router.invalidate();
          })
          .catch((error: unknown) => setWrong(said(error)))
          .finally(() => setBusy(false));
      }}
    >
      <label className="field">
        Name
        <input name="name" required />
      </label>
      <p className="sentence">
        <span>This set is</span>
        <Choice
          name="Kind of set"
          value={set}
          options={Object.entries(SETS)}
          onPick={(v) => setSet(v as keyof typeof SETS)}
        />
      </p>
      <label className="field">
        Questions, one JSON object on each line
        <input type="file" name="file" required accept=".jsonl,.ndjson,.txt" />
      </label>
      <button type="submit" className="button primary" disabled={busy}>
        {busy ? "Importing" : "Import"}
      </button>
      {wrong && (
        <p className="wrong" role="alert">
          {wrong}
        </p>
      )}
      {result && (
        <div role="status">
          <p>
            {count(result.added)} added, {count(result.changed)} changed, {count(result.unchanged)} unchanged.{" "}
            {result.problems.length === 0
              ? "No problems."
              : `${count(result.problems.length)} ${result.problems.length === 1 ? "problem" : "problems"}:`}
          </p>
          <ul className="rows">
            {result.problems.map((p) => (
              <li key={`${p.question_id}-${p.problem}-${p.detail}`}>
                <span>
                  <code>{p.question_id}</code> {PROBLEM[p.problem]}
                </span>
                <span className="sub">{p.detail}</span>
              </li>
            ))}
          </ul>
        </div>
      )}
    </form>
  );
}

/** A run records its set's kind. People know the set by the name it was imported under. */
function useSetName() {
  const { sets } = route.useLoaderData();
  return (kind: string) => sets.find((s) => s.set === kind)?.name ?? kind;
}

function Start() {
  const { sets, releases } = route.useLoaderData();
  const { base, domain } = useScope();
  const router = useRouter();
  const ready = releases.filter((r) => r.state === "ready" || r.state === "retired");
  const [kind, setKind] = useState<NewRun["kind"]>("comparison");
  const [candidate, setCandidate] = useState(ready[0]?.release_id ?? "");
  const [set, setSet] = useState<string>(sets[0]?.set ?? "dev");
  const [estimate, setEstimate] = useState<RunEstimate | null>(null);
  const [wrong, setWrong] = useState("");
  const [values, setValues] = useState(BUILT_IN);
  const [chosen, setChosen] = useState<Record<string, number>>({});
  const holds = sets.find((s) => s.set === set)?.groups.map((g) => g.key) ?? [];
  const margins = CRITICAL.filter((g) => holds.includes(g)).map((group) => ({
    group,
    margin_bp: chosen[group] ?? CRITICAL_MARGIN,
  }));
  const gate = overrides(values, margins);
  const wanted: NewRun = {
    kind,
    candidate: kind === "comparison" ? candidate : null,
    test_set: set,
    ...(gate && { gate }),
  };
  // Any change makes the figures shown belong to another run.
  const choose = (apply: () => void) => {
    apply();
    setEstimate(null);
    setWrong("");
  };
  if (sets.length === 0) return <p className="empty">Import a test set first.</p>;
  if (kind === "comparison" && ready.length === 0)
    return (
      <p className="empty">
        There is no release to compare with the live one.{" "}
        <Link to="/d/$domain/releases" params={{ domain: domain.slug }}>
          Publish one
        </Link>
        .
      </p>
    );
  return (
    <div className="publish">
      <p className="sentence">
        <span>Try</span>
        <Choice
          name="Kind of run"
          value={kind}
          options={[
            ["comparison", "a release against the live one"],
            ["single", "the live release alone"],
          ]}
          onPick={(v) => choose(() => setKind(v as NewRun["kind"]))}
        />
        {kind === "comparison" && (
          <Choice
            name="Release"
            value={candidate}
            options={ready.map((r) => [r.release_id, `release ${r.number}`] as const)}
            onPick={(v) => choose(() => setCandidate(v))}
          />
        )}
        <span>on</span>
        <Choice
          name="Test set"
          value={set}
          options={sets.map((s) => [s.set, s.name] as const)}
          onPick={(v) => choose(() => setSet(v))}
        />
      </p>
      <Gate
        kind={kind}
        values={values}
        margins={margins}
        onValue={(key, value) => choose(() => setValues((v) => ({ ...v, [key]: value })))}
        onMargin={(group, margin) => choose(() => setChosen((c) => ({ ...c, [group]: margin })))}
      />
      {!estimate && (
        <button
          type="button"
          className="button"
          onClick={() => {
            change<RunEstimate>("POST", `${base}/runs/estimate`, wanted)
              .then(setEstimate)
              .catch((error: unknown) => setWrong(said(error)));
          }}
        >
          See its size and cost
        </button>
      )}
      {estimate && (
        <>
          <p className="answer" role="status">
            {count(estimate.questions)} questions, {count(estimate.answers)} answers, at most{" "}
            {estimate.highest_cost_nano === null
              ? "nothing: the models are free"
              : measure(estimate.highest_cost_nano, "nano_usd")}
            .
          </p>
          {estimate.budget_left_nano !== null && (
            <p className="sub">{measure(estimate.budget_left_nano, "nano_usd")} of the budget is left.</p>
          )}
          {!estimate.allowed && <p className="wrong">{estimate.reason ?? "This run is not allowed."}</p>}
          <button
            type="button"
            className="button primary"
            disabled={!estimate.allowed}
            onClick={() => {
              change("POST", `${base}/runs`, wanted)
                .then(async () => {
                  setEstimate(null);
                  await router.invalidate();
                })
                .catch((error: unknown) => setWrong(said(error)));
            }}
          >
            Start the run
          </button>
        </>
      )}
      {wrong && (
        <p className="wrong" role="alert">
          {wrong}
        </p>
      )}
    </div>
  );
}

/** A run that stopped early, taken up where it left off once the cost of the rest has been seen. */
function Continue({ run }: { run: RunRow }) {
  const { base } = useScope();
  const router = useRouter();
  const [left, setLeft] = useState<RunEstimate | null>(null);
  const [wrong, setWrong] = useState("");
  const [busy, setBusy] = useState(false);
  const named = useSetName();
  const at = `${base}/runs/${run.run_id}/continue`;
  const does = (work: Promise<unknown>) => {
    setBusy(true);
    setWrong("");
    work.catch((error: unknown) => setWrong(said(error))).finally(() => setBusy(false));
  };
  const name = `${run.candidate ? `Release ${run.candidate.number} against release` : "Release"} ${run.live?.number ?? "none"} on ${named(run.test_set)}`;
  return (
    <li>
      <span>
        {name}, stopped early after {count(run.units)}
        {run.max_units === null ? "" : ` of ${count(run.max_units)}`} units.
      </span>
      {!left ? (
        <button
          type="button"
          className="button"
          disabled={busy}
          onClick={() => does(get<RunEstimate>(at).then(setLeft))}
        >
          Continue<span className="sr-only"> the run: {name}</span>
        </button>
      ) : (
        <div className="continue">
          <p role="status">
            {count(left.answers)} answers left to ask, at most{" "}
            {left.highest_cost_nano === null
              ? "nothing: the models are free"
              : measure(left.highest_cost_nano, "nano_usd")}
            . What has been answered is kept and not asked again.
          </p>
          {left.budget_left_nano !== null && (
            <p className="sub">{measure(left.budget_left_nano, "nano_usd")} of the budget is left.</p>
          )}
          {!left.allowed && <p className="wrong">{left.reason ?? "This run can't be continued."}</p>}
          <p className="confirm-actions">
            <button type="button" className="button" onClick={() => setLeft(null)}>
              Cancel
            </button>
            <button
              type="button"
              className="button primary"
              disabled={busy || !left.allowed}
              onClick={() =>
                does(
                  change("POST", at).then(async () => {
                    setLeft(null);
                    await router.invalidate();
                  }),
                )
              }
            >
              Continue the run
            </button>
          </p>
        </div>
      )}
      {wrong && (
        <p className="wrong" role="alert">
          {wrong}
        </p>
      )}
    </li>
  );
}

export default function TestSets() {
  const { sets, runs } = route.useLoaderData();
  const scope = useScope();
  const router = useRouter();
  const named = useSetName();
  const going = runs.filter((r) => r.state === "queued" || r.state === "running");
  const stopped = can(scope, "eval.run") ? runs.filter((r) => r.state === "incomplete") : [];
  useWhile(going.length > 0, 3000);
  return (
    <Page crumbs={[{ label: "Test sets" }]}>
      <h1 className="screen-title">Test sets</h1>
      <p className="lede">The questions a release must answer before it replaces the live one.</p>
      {going.length > 0 && (
        <section>
          <h2>Running now</h2>
          <ul className="rows">
            {going.map((r) => (
              <li key={r.run_id}>
                <span>
                  {r.candidate ? `Release ${r.candidate.number} against ` : ""}release{" "}
                  {r.live?.number ?? "none"} on {named(r.test_set)}.{" "}
                  {r.state === "queued"
                    ? "Waiting to start."
                    : `${count(r.units)}${r.max_units === null ? "" : ` of ${count(r.max_units)}`} units done.`}
                </span>
                {can(scope, "eval.run") && (
                  <Confirm
                    trigger="Stop"
                    title="Stop this run?"
                    action="Stop the run"
                    onConfirm={async () => {
                      await change("POST", `${scope.base}/runs/${r.run_id}/stop`);
                      await router.invalidate();
                    }}
                  >
                    <p>What has been answered stays. The run is marked incomplete and decides nothing.</p>
                  </Confirm>
                )}
              </li>
            ))}
          </ul>
        </section>
      )}
      {stopped.length > 0 && (
        <section>
          <h2>Stopped early</h2>
          <ul className="rows">
            {stopped.map((r) => (
              <Continue key={r.run_id} run={r} />
            ))}
          </ul>
        </section>
      )}
      <section>
        <h2>Sets of questions</h2>
        {sets.length === 0 ? (
          <p className="empty">No test set yet.</p>
        ) : (
          <ul className="rows">
            {sets.map((s) => (
              <li key={s.name}>
                <span>
                  <b>{s.name}</b>
                  <span className="sub">
                    {SETS[s.set]}. {count(s.questions)} questions in {count(s.units)} units,{" "}
                    {count(s.accepted)} accepted by a person.
                    {s.set === "sealed" && ` Looked at by ${count(s.sealed_looks)} runs.`}
                  </span>
                  {s.accepted < s.questions && can(scope, "testset.accept_question") && (
                    <span className="sub">
                      <Link
                        to="/d/$domain/tests/$set/review"
                        params={{ domain: scope.domain.slug, set: s.set }}
                      >
                        Read and accept the {count(s.questions - s.accepted)} waiting
                      </Link>
                    </span>
                  )}
                  {s.evidence_not_found > 0 && (
                    <span className="sub wrong">
                      {s.evidence_not_found === 1
                        ? "1 question has evidence that isn't in the documents. It counts as a failure."
                        : `${count(s.evidence_not_found)} questions have evidence that isn't in the documents. They count as failures.`}
                    </span>
                  )}
                </span>
                <span className="sub">
                  {s.groups
                    .map(
                      (g) =>
                        `${g.key in shared.groups ? groupName(g.key) : words(g.key)} ${count(g.questions)}`,
                    )
                    .join(", ")}
                </span>
              </li>
            ))}
          </ul>
        )}
      </section>
      {can(scope, "eval.run") && (
        <>
          <section>
            <h2>Start a run</h2>
            <Start />
          </section>
          <section>
            <h2>Import questions</h2>
            <Import />
          </section>
        </>
      )}
      {runs.length > 0 && (
        <p className="more">
          <Link to="/d/$domain/reports" params={{ domain: scope.domain.slug }}>
            Every run's report
          </Link>
          , the newest started {moment(runs[0]?.started_at ?? null)}.
        </p>
      )}
    </Page>
  );
}
