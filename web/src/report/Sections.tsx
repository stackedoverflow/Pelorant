import { count, marginPoints, measure, moment, percent, points } from "../lib/format";
import { changed } from "../lib/gate";
import type { Report } from "../lib/types";
import { checkName, releases, settingName } from "../lib/words";
import { ReleaseMark } from "../ui/marks";

export function Settings({ report }: { report: Report }) {
  const { Live, Next } = releases(report);
  const value = (path: string, v: string | null) =>
    v === null ? "Not set" : path.endsWith("sha256") ? <code>{v.slice(0, 12)}</code> : v;
  if (!report.manifest_changes.length) return <p>No setting differs between the two releases.</p>;
  return (
    <table className="compact">
      <thead>
        <tr>
          <th>Setting</th>
          <th>
            <ReleaseMark of="live" /> {Live}
          </th>
          <th>
            <ReleaseMark of="candidate" /> {Next}
          </th>
        </tr>
      </thead>
      <tbody>
        {report.manifest_changes.map((c) => (
          <tr key={c.path}>
            <th scope="row">
              {settingName(c.path)}
              <code className="path-name">{c.path}</code>
            </th>
            <td className="figures">{value(c.path, c.before)}</td>
            <td className="figures">{value(c.path, c.after)}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

const CHECK_STATE = { pass: "✓ Passed", fail: "✕ Failed", not_run: "– Not run" };

/** What a check that didn't run needs, so `not_run` is never a dead end. */
function remedy(check: string, config: Report["config"]): string {
  if (check === "isolation" || check === "deleted_content")
    return "To run it: put this version of the code through the isolation tests, record the result with pelorant-platform record-safety, then run this test again.";
  if (check === "cost_budget")
    return config?.cost_budget_nano_per_answer
      ? "To run it: it needs a priced model and at least 20 answers."
      : "To run it: set a cost limit when starting the next run.";
  return "To run it: start a new run, which checks every answer as it is saved.";
}

export function Checks({ report }: { report: Report }) {
  const { run } = report;
  if (!report.hard_checks.length) return <p>No hard check has run.</p>;
  return (
    <>
      <table className="compact checks">
        <thead>
          <tr>
            <th>Check, and what was tried</th>
            <th>Result</th>
            <th>Attempts</th>
          </tr>
        </thead>
        <tbody>
          {report.hard_checks.map((c) => (
            <tr key={c.check} data-state={c.state}>
              <th scope="row">
                {checkName(c.check)}
                {c.detail && <span className="path-name">{c.detail}</span>}
                {c.state === "not_run" && <span className="path-name">{remedy(c.check, report.config)}</span>}
              </th>
              <td className="word">{CHECK_STATE[c.state]}</td>
              <td className="figures">{c.attempts === undefined ? "None" : count(c.attempts)}</td>
            </tr>
          ))}
        </tbody>
      </table>
      <p className="sub">
        This run {run.finished_at ? "ran from" : "started"} {moment(run.started_at)}
        {run.finished_at && ` to ${moment(run.finished_at)}`}.
      </p>
    </>
  );
}

export function Cost({ report }: { report: Report }) {
  const { Live, Next } = releases(report);
  return (
    <table className="compact">
      <thead>
        <tr>
          <th>Per answer</th>
          <th>{Live}</th>
          <th>{Next}</th>
          <th>Budget</th>
          <th>Against budget</th>
        </tr>
      </thead>
      <tbody>
        {report.speed_cost.map((s) => (
          <tr key={s.measure} data-state={s.budget !== null && (s.candidate ?? 0) > s.budget ? "fail" : ""}>
            <th scope="row">{s.measure}</th>
            <td className="figures">{measure(s.live, s.unit)}</td>
            <td className="figures">{measure(s.candidate, s.unit)}</td>
            <td className="figures">{s.budget === null ? "None set" : measure(s.budget, s.unit)}</td>
            <td className="word">
              {s.budget === null || s.candidate === null
                ? ""
                : s.candidate > s.budget
                  ? "✕ Over"
                  : "✓ Within"}
            </td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

const TRAFFIC = {
  test_set: "Test set",
  real: "Real",
  replayed: "Replayed",
  simulated: "Simulated",
};

function rule(report: Report): string {
  const c = report.config;
  if (!c) return "Not recorded";
  const gain =
    c.mode === "improve"
      ? "the whole 95% interval for the change is above zero"
      : `the lower bound is above ${points(-c.margin_bp / 10_000)} points`;
  return `Promote only if ${gain}, no critical group falls past its margin and every hard check passes.`;
}

/** Everything needed to trace the verdict back to a record. */
export function Measured({ report }: { report: Report }) {
  const { run, config, decision, judge } = report;
  const groups: [string, [string, React.ReactNode][]][] = [
    [
      "The rule",
      [
        ["Rule used", rule(report)],
        [
          "Critical groups",
          config?.critical_groups
            .map(
              (g) =>
                `${report.rows.find((r) => r.group === g.group)?.label ?? g.group}, margin ${marginPoints(g.margin_bp)}`,
            )
            .join("; ") ?? "Not recorded",
        ],
        [
          "Looks",
          config
            ? `Every ${count(config.look_every)} units, up to ${count(config.max_units)}`
            : "Not recorded",
        ],
        ["Settings not built in", config ? changed(config, run.gate_changed) : "Not recorded"],
        ["Intervals", "95%, valid at every look (a confidence sequence)"],
      ],
    ],
    [
      "The test",
      [
        ["Test set", `${run.test_set}, version ${run.test_set_version}`],
        ["Questions written by a model", percent(run.generated_share_bp / 10_000)],
        ["Questions accepted by a person", percent(run.accepted_share_bp / 10_000)],
        [
          "Scored by",
          judge
            ? `${judge.name}, ${judge.calibrated ? "calibrated" : "not calibrated"} on ${count(judge.labels)} labels`
            : "Code. No judge was used.",
        ],
        ["Times the sealed set was looked at", count(run.sealed_looks)],
        ...(run.test_set === "sealed"
          ? [
              [
                "People who had read these sealed questions",
                run.sealed_readers === undefined ? "Not recorded" : count(run.sealed_readers),
              ] as [string, string],
            ]
          : []),
        ["Traffic", TRAFFIC[run.traffic]],
      ],
    ],
    [
      "The record",
      [
        ["Run ID", <code key="run">{run.run_id}</code>],
        ["Decision ID", <code key="id">{decision?.decision_id ?? "No decision"}</code>],
        ["Settings hash", <code key="hash">{decision?.config_sha256 ?? "No decision"}</code>],
        ["Versions", `Code ${run.code_version}, metric ${run.metric_version}, seed ${run.seed}`],
        ["Hardware", run.hardware],
        ["Started", moment(run.started_at)],
        ["Finished", moment(run.finished_at)],
        ["Run cost", measure(run.cost_nano, "nano_usd")],
        ["Answers with a complete trace", percent(run.trace_complete_bp / 10_000)],
      ],
    ],
  ];
  return (
    <div className="measured">
      {groups.map(([title, items]) => (
        <div key={title}>
          <h3>{title}</h3>
          <dl>
            {items.map(([term, value]) => (
              <div key={term}>
                <dt>{term}</dt>
                <dd>{value}</dd>
              </div>
            ))}
          </dl>
        </div>
      ))}
    </div>
  );
}
