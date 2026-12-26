import { interval, NOT_MEASURED, percent, points } from "../lib/format";
import { notJudged } from "../lib/series";
import type { Report, StageMetric } from "../lib/types";
import { isDifference, lowerIsBetter, metricName, releases } from "../lib/words";
import { pct, ReleaseMark } from "../ui/marks";

/** The value in words: a share as a percentage, a difference in signed points. */
export function figure(m: StageMetric | undefined) {
  if (m?.value == null) return NOT_MEASURED;
  return isDifference(m.metric) ? `${points(m.value)} points` : percent(m.value);
}

export function range(m: StageMetric | undefined) {
  if (m?.lower == null || m.upper === null) return "";
  return isDifference(m.metric) ? interval(m.lower, m.upper) : `${percent(m.lower)} to ${percent(m.upper)}`;
}

export function Whisker({ of, m }: { of: "live" | "candidate"; m: StageMetric | undefined }) {
  // The line runs from none to all, which a difference has no place on.
  if (m?.value == null || isDifference(m.metric)) return null;
  return (
    <span className={`whisker whisker-${of}`}>
      {m.lower !== null && m.upper !== null && (
        <span
          className="whisker-line"
          style={{ left: pct(m.lower * 100), width: pct((m.upper - m.lower) * 100) }}
        />
      )}
      <span className="whisker-at" style={{ left: pct(m.value * 100) }}>
        <ReleaseMark of={of} />
      </span>
    </span>
  );
}

/** Both releases, stage by stage, on one scale from nothing to everything. */
export function Stages({ report }: { report: Report }) {
  const { live, candidate } = report.stage_metrics;
  const rows = live.filter((m) => m.group === "all");
  const { Live, Next } = releases(report);
  if (!rows.length) return <p>{NOT_MEASURED}</p>;
  const value = (m: StageMetric | undefined) => (
    <>
      <strong>{figure(m)}</strong>
      <span className="range">{range(m)}</span>
    </>
  );
  return (
    <table className="compact stages">
      <thead>
        <tr>
          <th>Measure</th>
          <th className="stage-plot">0 to 100%</th>
          <th className="with-range">{Live}</th>
          <th className="with-range">{Next}</th>
          <th>Change, pt</th>
        </tr>
      </thead>
      <tbody>
        {rows.map((was) => {
          const now = candidate.find((m) => m.metric === was.metric && m.group === was.group);
          const change = was.value === null || now?.value == null ? null : now.value - was.value;
          // The score a judge gives is the one an uncalibrated judge can't vouch for.
          const unjudged = was.metric.startsWith("answer.") && notJudged(report);
          return (
            <tr key={was.metric} data-moved={(change !== null && points(change) !== "0.0") || undefined}>
              <th scope="row">
                {metricName(was.metric, was.k)}
                {lowerIsBetter(was.metric) && <span className="path-name">Lower is better</span>}
                {unjudged && <span className="path-name">An uncalibrated judge's marks</span>}
              </th>
              <td className="stage-plot" aria-hidden="true">
                <Whisker of="live" m={was} />
                <span className="move">
                  {change !== null && points(change) !== "0.0" && !isDifference(was.metric) && (
                    <span
                      style={{
                        left: pct(Math.min(was.value ?? 0, now?.value ?? 0) * 100),
                        width: pct(Math.abs(change) * 100),
                      }}
                    />
                  )}
                </span>
                <Whisker of="candidate" m={now} />
              </td>
              <td className="figures">{value(was)}</td>
              <td className="figures">{value(now)}</td>
              <td className="figures change">{change === null ? NOT_MEASURED : points(change)}</td>
            </tr>
          );
        })}
      </tbody>
    </table>
  );
}
