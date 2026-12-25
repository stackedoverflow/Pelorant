import { type Condition, condition } from "../lib/conditions";
import type { Report } from "../lib/types";

const ICON = { good: "✓", bad: "✕", quiet: "–" };

function Conditions({
  caption,
  items,
  linked,
  onHover,
}: {
  caption: string;
  items: Condition[];
  linked: string | undefined;
  onHover: (series: string | undefined) => void;
}) {
  return (
    <table className="conditions">
      <caption>{caption}</caption>
      <thead className="sr-only">
        <tr>
          <th>Result</th>
          <th>Condition</th>
          <th>Value</th>
          <th>Line</th>
        </tr>
      </thead>
      <tbody>
        {items.map((c) => (
          <tr
            key={c.id}
            className={`is-${c.tone}`}
            data-linked={(c.series !== null && c.series === linked) || undefined}
            onPointerEnter={() => onHover(c.series ?? undefined)}
            onPointerLeave={() => onHover(undefined)}
          >
            <td className="word">
              <span aria-hidden="true">{ICON[c.tone]}</span> {c.word}
            </td>
            <th scope="row">{c.statement}</th>
            <td className="figures value">{c.value}</td>
            <td className="figures limit">{c.line}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

export function Why({
  report,
  linked,
  onHover,
}: {
  report: Report;
  linked: string | undefined;
  onHover: (series: string | undefined) => void;
}) {
  const all = (report.decision?.reasons ?? []).map((r) => condition(r, report));
  const of = (kind: Condition["kind"]) => all.filter((c) => c.kind === kind);
  const shared = { linked, onHover };
  return (
    <div className="why-grid">
      <Conditions caption="Needed to promote" items={of("promote")} {...shared} />
      <div>
        <Conditions caption="Any one of these rolls back" items={of("alarm")} {...shared} />
        <Conditions caption="The run" items={of("run")} {...shared} />
      </div>
    </div>
  );
}
