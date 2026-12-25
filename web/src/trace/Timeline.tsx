// Every stage on one time axis. Stages that ran side by side overlap; hatching marks a wait
// for another service, solid bars are Assay's own work.
import type { TraceView } from "../../../contracts/api";
import type { TraceRecord } from "../lib/record";
import { cost, ms, stageName } from "../lib/say";

/** Stages that spend their time waiting for a model, the vector store or the database. */
const OUTSIDE = new Set([
  "scope",
  "release",
  "access_filter",
  "embed",
  "dense",
  "keyword",
  "rerank",
  "generate",
]);

export function Timeline({ view, record }: { view: TraceView; record: TraceRecord }) {
  // The axis also holds any stage that outlasted the request, so a bar never leaves the page.
  const total = Math.max(record.total_us, 1, ...record.stages.map((s) => s.start_us + s.duration_us));
  const pct = (us: number) => `${(us / total) * 100}%`;
  const wait = record.upstream_wait_us;
  return (
    <div className="timeline">
      <p className="figures">
        <strong>{ms(record.total_us)}</strong> in all.{" "}
        {wait === null
          ? "Time waiting for others was not recorded."
          : `${ms(wait)} waiting for models and stores, ${ms(record.total_us - wait)} Assay's own.`}
        {record.first_token_us !== null && ` First words after ${ms(record.first_token_us)}.`}
        {view.usual &&
          ` Half of ${view.usual.answers} recent answers took under ${ms(view.usual.total_us.p50)}, 95 in 100 under ${ms(view.usual.total_us.p95)}.`}
      </p>
      <table className="plain stages-time">
        <caption className="sr-only">Stages with their start, duration and cost</caption>
        <thead>
          <tr>
            <th scope="col">Stage</th>
            <th scope="col" className="time-axis">
              <span>0</span>
              <span>{ms(total)}</span>
            </th>
            <th scope="col" className="num">
              Time
            </th>
            <th scope="col" className="num">
              Cost
            </th>
          </tr>
        </thead>
        <tbody>
          {record.stages.map((s) => {
            const ran = s.status !== "skipped";
            const why = s.skip_reason ?? s.error_code;
            const usual = view.usual?.stages[s.name];
            return (
              <tr key={s.name} data-status={s.status}>
                <th scope="row">
                  {stageName(s.name)}
                  {s.status !== "ok" && (
                    <span className="sub">
                      {s.status.replaceAll("_", " ")}
                      {why ? `: ${why.replaceAll("_", " ")}` : ""}
                    </span>
                  )}
                </th>
                <td className="time-axis">
                  {ran && (
                    <span
                      className="bar"
                      data-outside={OUTSIDE.has(s.name) || undefined}
                      style={{ left: pct(s.start_us), width: pct(s.duration_us) }}
                    />
                  )}
                  {usual && (
                    <span
                      className="usual"
                      style={{ left: pct(Math.min(total, s.start_us + usual.p95)) }}
                      title={`95 in 100 finish this stage within ${ms(usual.p95)}`}
                    />
                  )}
                </td>
                <td className="num">{ran ? ms(s.duration_us) : "—"}</td>
                <td className="num">{s.cost_nano ? cost(s.cost_nano) : "—"}</td>
              </tr>
            );
          })}
          <tr>
            <th scope="row">Not explained by any stage</th>
            <td />
            <td className="num">{ms(view.unexplained_us)}</td>
            <td />
          </tr>
        </tbody>
      </table>
      <p className="key">
        <span className="bar" data-outside="" /> Waiting for a model or store <span className="bar" /> Assay's
        own work
      </p>
    </div>
  );
}
