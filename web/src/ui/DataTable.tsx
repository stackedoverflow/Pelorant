import { Cell, Column, Row, Table, TableBody, TableHeader } from "react-aria-components/Table";

export interface Field<T> {
  name: string;
  value: (row: T) => React.ReactNode;
  /** Words align left. Figures, the default, align right. */
  text?: boolean;
}

/** A keyboard-friendly table. The first column names the row. */
export function DataTable<T extends { key: string }>({
  label,
  rows,
  fields,
  onOpen,
}: {
  label: string;
  rows: T[];
  fields: Field<T>[];
  onOpen: (key: string) => void;
}) {
  return (
    <div className="table-scroll">
      <Table aria-label={label} className="data" onRowAction={(key) => onOpen(String(key))}>
        <TableHeader>
          {fields.map((f, i) => (
            <Column key={f.name} isRowHeader={i === 0} className={f.text ? "is-text" : ""}>
              {f.name}
            </Column>
          ))}
        </TableHeader>
        <TableBody>
          {rows.map((row) => (
            <Row key={row.key} id={row.key}>
              {fields.map((f) => (
                <Cell key={f.name} className={f.text ? "is-text" : ""}>
                  {f.value(row)}
                </Cell>
              ))}
            </Row>
          ))}
        </TableBody>
      </Table>
    </div>
  );
}
