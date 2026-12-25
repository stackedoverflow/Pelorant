import { count, moment } from "../lib/format";
import type { Report } from "../lib/types";
import type { Verdict } from "../lib/verdict";
import { ToneIcon } from "../ui/Icon";

export function VerdictBlock({ report, verdict }: { report: Report; verdict: Verdict }) {
  const { decision, config } = report;
  return (
    <section className="verdict" data-kind={verdict.kind} aria-labelledby="verdict">
      <h1 id="verdict">
        <ToneIcon tone={verdict.tone} />
        {verdict.title}
      </h1>
      <div className="verdict-words">
        <p className="why">{verdict.why}</p>
        <p className="next">{verdict.next}</p>
      </div>
      {decision && config && (
        <dl className="decided figures">
          <dt>{decision.decision === "hold" ? "Last checked" : "Decided"}</dt>
          <dd>{moment(decision.decided_at)}</dd>
          <dt>Evidence</dt>
          <dd>
            {count(decision.units)} of up to {count(config.max_units)} units
          </dd>
        </dl>
      )}
    </section>
  );
}
