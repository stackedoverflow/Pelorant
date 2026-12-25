import { against, count, interval, percent, points } from "../lib/format";
import type { PlotRow } from "../lib/series";
import { Mark } from "../ui/Icon";

/** Exact values for the row in hand, in one fixed place so nothing is ever covered. */
export function Readout({ row }: { row: PlotRow }) {
  const facts: [string, string, ("live" | "candidate")?][] = [["Change", `${points(row.estimate, 2)} pt`]];
  facts.push([
    "95% interval",
    row.lower === null || row.upper === null ? "Too few to judge" : interval(row.lower, row.upper),
  ]);
  if (row.line !== null) facts.push(["Line", points(row.line)]);
  if (row.alarm !== null && row.line !== null) facts.push(["Alarm bound", against(row.alarm, row.line)]);
  if (row.live !== null) facts.push(["Live", percent(row.live), "live"]);
  if (row.candidate !== null) facts.push(["Candidate", percent(row.candidate), "candidate"]);
  if (row.units !== null) facts.push(["Units", count(row.units)]);
  return (
    <p className="readout figures" aria-hidden="true">
      <strong>{row.label}</strong>
      {facts.map(([name, value, role]) => (
        <span key={name}>
          {role && <Mark series={role} />}
          <span className="what">{name}</span> {value}
        </span>
      ))}
    </p>
  );
}
