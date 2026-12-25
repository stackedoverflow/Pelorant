import { Button } from "react-aria-components/Button";
import { count, moment } from "../lib/format";
import { notJudged } from "../lib/series";
import type { Report } from "../lib/types";
import type { Part, Verdict as VerdictWords } from "../lib/verdict";
import { metricName } from "../lib/words";
import { Icon } from "../ui/Icon";

export function Verdict({
  report,
  verdict,
  onOpen,
}: {
  report: Report;
  verdict: VerdictWords;
  onOpen: (series: string) => void;
}) {
  const { decision, config, run } = report;
  const words = (parts: Part[]) =>
    parts.map((part, i) =>
      typeof part === "string" ? (
        part
      ) : (
        <Button key={`${i}-${part.series}`} className="link" onPress={() => onOpen(part.series)}>
          {part.text}
        </Button>
      ),
    );
  const conditions = (decision?.reasons ?? []).filter(
    (r) => !r.code.startsWith("alarm_") && r.code !== "max_sample",
  );

  return (
    <div className="verdict" data-tone={verdict.tone}>
      <h1>
        <Icon name={verdict.tone} size={36} />
        {verdict.title}
      </h1>
      <div className="why">
        {verdict.why
          .filter((p) => p.length > 0 && p.join("") !== "")
          .map((parts, i) => (
            <p key={i}>{words(parts)}</p>
          ))}
      </div>
      <div className="next">
        <h2>What would change it</h2>
        <p>{words(verdict.next)}</p>
      </div>
      {decision && config && (
        <dl className="facts">
          <dt>{run.state === "running" ? "Last look" : "Decided"}</dt>
          <dd>{moment(decision.decided_at)}</dd>
          <dt>Units counted</dt>
          <dd>
            {count(decision.units)} of up to {count(config.max_units)}
          </dd>
          <dt>Conditions met</dt>
          <dd>
            {notJudged(report) ? (
              "Not judged"
            ) : (
              <a href="#why">
                {conditions.filter((r) => r.met).length} of {conditions.length}
              </a>
            )}
          </dd>
          <dt>Score that decides</dt>
          <dd>{metricName(config.primary_metric)}</dd>
        </dl>
      )}
    </div>
  );
}
