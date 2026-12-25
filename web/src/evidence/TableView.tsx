import { against, count, NOT_MEASURED, percent, points } from "../lib/format";
import { type PlotRow, STANDING, standing } from "../lib/series";
import { DataTable, type Field } from "../ui/DataTable";

const bound = (value: number | null, line: number | null) =>
  value === null ? "Too few" : line === null ? points(value) : against(value, line);
const maybe = (value: number | null, show: (v: number) => string) => (value === null ? "" : show(value));

export default function TableView({
  rows,
  names,
  onOpen,
}: {
  rows: PlotRow[];
  names: { live: string; next: string };
  onOpen: (key: string) => void;
}) {
  const fields: Field<PlotRow>[] = [
    { name: "Group", text: true, value: (r) => (r.critical ? `${r.label} (critical)` : r.label) },
    { name: "Questions", value: (r) => maybe(r.questions, count) },
    { name: names.live, value: (r) => maybe(r.live, percent) },
    { name: names.next, value: (r) => maybe(r.candidate, percent) },
    { name: "Change, pt", value: (r) => (r.estimate === null ? NOT_MEASURED : points(r.estimate)) },
    { name: "Lower", value: (r) => (r.absent ? "" : bound(r.lower, r.line)) },
    { name: "Upper", value: (r) => (r.absent ? "" : bound(r.upper, r.line)) },
    { name: "Line", value: (r) => (r.line === null ? "None" : points(r.line)) },
    { name: "Alarm bound", value: (r) => (r.alarm === null ? "" : bound(r.alarm, r.line)) },
    {
      name: "Result",
      text: true,
      value: (r) => {
        const state = standing(r);
        if (state) return STANDING[state];
        return r.tooFew ? "Too few to judge" : r.weight === "context" ? "Context only" : "No alarm";
      },
    },
  ];
  return <DataTable label="Change by group" rows={rows} fields={fields} onOpen={onOpen} />;
}
