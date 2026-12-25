import { type Condition, condition } from "../lib/conditions";
import type { Report } from "../lib/types";

const ICON = { good: "✓", bad: "✕", wait: "○", quiet: "–" };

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
  const table = (caption: string, kind: Condition["kind"]) => (
    <table className="compact conditions">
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
        {all
          .filter((c) => c.kind === kind)
          .map((c) => (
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
              <td className="figures">{c.value}</td>
              <td className="figures limit">{c.line}</td>
            </tr>
          ))}
      </tbody>
    </table>
  );
  if (!all.length) return <p>No conditions have been checked yet.</p>;
  return (
    <div className="pair">
      {table("Needed to promote", "promote")}
      <div>
        {table("Any one of these rolls back", "alarm")}
        {table("The run", "run")}
      </div>
    </div>
  );
}
