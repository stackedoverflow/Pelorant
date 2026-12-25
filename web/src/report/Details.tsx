import { basisPoints, count, measure, moment, NOT_MEASURED, percent } from "../lib/format";
import type { Report, SpeedCost } from "../lib/types";
import { checkName, metricName } from "../lib/words";
import { Mark } from "../ui/Icon";

const short = (value: string | null) =>
  value === null ? "Not set" : /^[0-9a-f]{40,}$/.test(value) ? value.slice(0, 10) : value;

function Changed({ report }: { report: Report }) {
  return (
    <section className="changed" aria-labelledby="changed">
      <h2 id="changed">What changed</h2>
      {report.manifest_changes.length === 0 ? (
        <p>No settings differ.</p>
      ) : (
        <table className="compact">
          <thead>
            <tr>
              <th>Setting</th>
              <th>Live</th>
              <th>Candidate</th>
            </tr>
          </thead>
          <tbody>
            {report.manifest_changes.map((c) => (
              <tr key={c.path}>
                <th scope="row">
                  <code>{c.path}</code>
                </th>
                <td className="figures" title={c.before ?? undefined}>
                  {short(c.before)}
                </td>
                <td className="figures" title={c.after ?? undefined}>
                  {short(c.after)}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </section>
  );
}

/** Broken to the left of zero, fixed to the right, on one count scale: the same grammar as the plot. */
function Fixed({ report }: { report: Report }) {
  const { fixed, introduced, still_failing: still } = report.questions_changed;
  const most = Math.max(fixed, introduced, 1);
  return (
    <section className="fixed" aria-labelledby="fixed">
      <h2 id="fixed">Fixed and broken</h2>
      <dl className="balance figures">
        <div className="broke">
          <dt>Newly broken</dt>
          <dd>
            {count(introduced)}
            <span style={{ width: `${(introduced / most) * 100}%` }} />
          </dd>
        </div>
        <div className="mended">
          <dt>Fixed</dt>
          <dd>
            {count(fixed)}
            <span style={{ width: `${(fixed / most) * 100}%` }} />
          </dd>
        </div>
      </dl>
      <p>Still failing in both releases: {count(still)}</p>
    </section>
  );
}

function Checks({ report }: { report: Report }) {
  return (
    <section className="checks" aria-labelledby="checks">
      <h2 id="checks">Hard checks</h2>
      <table className="compact">
        <tbody>
          {report.hard_checks.map((c) => (
            <tr key={c.check} className={`check-${c.state}`}>
              <th scope="row">{checkName(c.check)}</th>
              <td>{c.state === "pass" ? "✓ Passed" : c.state === "fail" ? "✕ Failed" : "Not run"}</td>
              <td className="figures">
                {c.attempts === undefined ? NOT_MEASURED : `${count(c.attempts)} attempts`}
                {c.detail ? `. ${c.detail}` : ""}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      <p className="aside">A pass means no failure was seen in these attempts. It is not proof.</p>
    </section>
  );
}

function Track({ row }: { row: SpeedCost }) {
  const top = Math.max(row.live ?? 0, row.candidate ?? 0, row.budget ?? 0) * 1.08 || 1;
  const x = (v: number) => `${(v / top) * 100}%`;
  return (
    <svg width="100%" height="20" aria-hidden="true" className="budget-track">
      <line className="base" x1="0" x2="100%" y1="10" y2="10" />
      {row.budget !== null && (
        <line className="budget" x1={x(row.budget)} x2={x(row.budget)} y1="3" y2="17" />
      )}
      {row.candidate !== null && <circle className="candidate-dot" cx={x(row.candidate)} cy="10" r="4" />}
      {row.live !== null && <circle className="live-ring" cx={x(row.live)} cy="10" r="5" />}
    </svg>
  );
}

function Speed({ report }: { report: Report }) {
  return (
    <section className="speed" aria-labelledby="speed">
      <h2 id="speed">Cost and speed</h2>
      <table className="compact">
        <thead>
          <tr>
            <th>Measure</th>
            <th>
              <Mark series="live" /> Live
            </th>
            <th>
              <Mark series="candidate" /> Candidate
            </th>
            <th>Budget</th>
            <th>From zero</th>
          </tr>
        </thead>
        <tbody>
          {report.speed_cost.map((row) => (
            <tr key={row.measure}>
              <th scope="row">{row.measure}</th>
              <td className="figures">{measure(row.live, row.unit)}</td>
              <td className="figures">{measure(row.candidate, row.unit)}</td>
              <td className="figures">{row.budget === null ? "None" : measure(row.budget, row.unit)}</td>
              <td className="track-cell">
                <Track row={row} />
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </section>
  );
}

function Measured({ report }: { report: Report }) {
  const { run, config, judge } = report;
  const facts: [string, string][] = [
    ["Test set", `${run.test_set}, version ${run.test_set_version}`],
    [
      "Traffic",
      { test_set: "Test set", real: "Real", replayed: "Replayed", simulated: "Simulated" }[run.traffic],
    ],
    ["Generated questions", basisPoints(run.generated_share_bp)],
    ["Accepted by a person", basisPoints(run.accepted_share_bp)],
    ["Score", config ? metricName(config.primary_metric) : NOT_MEASURED],
    [
      "Judge",
      judge
        ? `${judge.name}, ${judge.calibrated ? "calibrated" : "uncalibrated"}`
        : "None. The score is checked by code.",
    ],
    ...(judge
      ? ([
          ["Human labels for the judge", count(judge.labels)],
          ["Judge sensitivity", percent(judge.sensitivity)],
          ["Judge specificity", percent(judge.specificity)],
        ] as [string, string][])
      : []),
    ["Looks at the sealed test", count(run.sealed_looks)],
    ["Looks in this run", config ? `Every ${count(config.look_every)} units` : NOT_MEASURED],
    ["Shuffle seed", String(run.seed)],
    ["Hardware", run.hardware],
    ["Traces complete", basisPoints(run.trace_complete_bp)],
    ["Run cost", measure(run.cost_nano, "nano_usd")],
    ["Started", moment(run.started_at)],
    ["Finished", moment(run.finished_at)],
    ["Code and metric", `${run.code_version}, metric version ${run.metric_version}`],
  ];
  return (
    <section className="measured" aria-labelledby="measured">
      <h2 id="measured">How this was measured</h2>
      <dl>
        {facts.map(([name, value]) => (
          <div key={name}>
            <dt>{name}</dt>
            <dd>{value}</dd>
          </div>
        ))}
      </dl>
    </section>
  );
}

export function Details({ report }: { report: Report }) {
  return (
    <div className="details">
      <Changed report={report} />
      <Fixed report={report} />
      <Checks report={report} />
      <Speed report={report} />
      <Measured report={report} />
    </div>
  );
}
