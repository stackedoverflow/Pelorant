import { Cell, Column, Row, Table, TableBody, TableHeader } from "react-aria-components/Table";
import { against, count, NOT_MEASURED, percent, points } from "../lib/format";
import { type PlotRow, standing } from "../lib/series";

const bound = (value: number | null, line: number | null) =>
  value === null ? "Too few" : line === null ? points(value) : against(value, line);

const COLUMNS: [string, (row: PlotRow) => string][] = [
  ["Questions", (r) => (r.questions === null ? "" : count(r.questions))],
  ["Units", (r) => (r.units === null ? "" : count(r.units))],
  ["Live", (r) => (r.live === null ? "" : percent(r.live))],
  ["Candidate", (r) => (r.candidate === null ? "" : percent(r.candidate))],
  ["Change, pt", (r) => (r.estimate === null ? NOT_MEASURED : points(r.estimate))],
  ["Lower", (r) => bound(r.lower, r.line)],
  ["Upper", (r) => bound(r.upper, r.line)],
  ["Line", (r) => (r.line === null ? "None" : points(r.line))],
  ["Alarm bound", (r) => (r.alarm === null || r.line === null ? "" : against(r.alarm, r.line))],
  [
    "Result",
    (r) => {
      const state = standing(r);
      if (state) return { clears: "Clears its line", misses: "Not cleared yet", alarm: "Alarm fired" }[state];
      return r.tooFew ? "Too few to judge" : r.gated ? "No alarm" : "Context only";
    },
  ],
];

export function TableView({ rows, onOpen }: { rows: PlotRow[]; onOpen: (key: string) => void }) {
  return (
    <div className="table-scroll">
      <Table aria-label="Change by group" className="data" onRowAction={(key) => onOpen(String(key))}>
        <TableHeader>
          <Column isRowHeader>Group</Column>
          {COLUMNS.map(([name]) => (
            <Column key={name}>{name}</Column>
          ))}
        </TableHeader>
        <TableBody>
          {rows.map((row) => (
            <Row key={row.key} id={row.key}>
              <Cell>
                {row.label}
                {row.critical ? <span className="critical">Critical</span> : null}
              </Cell>
              {COLUMNS.map(([name, value]) => (
                <Cell key={name}>{value(row)}</Cell>
              ))}
            </Row>
          ))}
        </TableBody>
      </Table>
    </div>
  );
}
