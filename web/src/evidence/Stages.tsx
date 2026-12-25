import { count, NOT_MEASURED, percent } from "../lib/format";
import type { Report } from "../lib/types";
import { metricName } from "../lib/words";

/** One release, stage by stage. Not a comparison, so it is plain bars in neutral ink. */
export function Stages({ report }: { report: Report }) {
  const rows = report.stage_metrics.filter((m) => m.group === "all");
  if (!rows.length) return <p>{NOT_MEASURED}</p>;
  return (
    <table className="compact stages">
      <thead>
        <tr>
          <th>Measure</th>
          <th>Value</th>
          <th>0 to 100%</th>
          <th>95% interval, one look</th>
          <th>Units</th>
        </tr>
      </thead>
      <tbody>
        {rows.map((m) => (
          <tr key={`${m.stage}-${m.metric}`}>
            <th scope="row">
              {metricName(m.metric)}
              {m.k === null ? "" : `, top ${m.k}`}
            </th>
            <td className="figures">{percent(m.value)}</td>
            <td className="stage-plot">
              <span className="share" style={{ width: `${(m.value ?? 0) * 100}%` }} />
            </td>
            <td className="figures">
              {m.lower === null || m.upper === null
                ? NOT_MEASURED
                : `${percent(m.lower)} to ${percent(m.upper)}`}
            </td>
            <td className="figures">{count(m.units)}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}
