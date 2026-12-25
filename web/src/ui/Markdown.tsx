// The light Markdown answers use: paragraphs, lists, tables and bold. Text becomes elements,
// never HTML, and every run of it keeps its place in the source so claims can be marked.
import { Fragment, type ReactNode } from "react";

export interface Mark {
  /** Offsets in code points (contracts/positions.md). */
  start: number;
  end: number;
  render: (children: ReactNode, key: string) => ReactNode;
  after?: ReactNode;
}

interface Line {
  text: string;
  at: number;
}

export function Markdown({ text, marks = [], lead }: { text: string; marks?: Mark[]; lead?: boolean }) {
  // Code point offsets into UTF-16 ones.
  const units: number[] = [0];
  for (const c of text) units.push((units.at(-1) ?? 0) + c.length);
  const at = marks.map((m) => ({
    ...m,
    start: units[m.start] ?? text.length,
    end: units[m.end] ?? text.length,
  }));

  const inline = (from: number, to: number): ReactNode[] => {
    const out: ReactNode[] = [];
    let bold = false;
    let i = from;
    while (i < to) {
      const mark = at.find((m) => m.start <= i && i < m.end);
      const next = Math.min(
        to,
        mark ? mark.end : Math.min(to, ...at.map((m) => (m.start > i ? m.start : to))),
      );
      const parts = text.slice(i, next).split("**");
      const nodes = parts.map((part, n) => {
        if (n > 0) bold = !bold;
        const key = `${i}-${n}`;
        return bold ? <strong key={key}>{part}</strong> : <Fragment key={key}>{part}</Fragment>;
      });
      out.push(mark ? mark.render(nodes, `m${i}`) : <Fragment key={i}>{nodes}</Fragment>);
      if (mark?.after && next === mark.end) out.push(<Fragment key={`a${i}`}>{mark.after}</Fragment>);
      i = next;
    }
    return out;
  };

  const blocks: Line[][] = [];
  let open: Line[] = [];
  let offset = 0;
  for (const raw of text.split("\n")) {
    if (raw.trim() === "") {
      if (open.length) blocks.push(open);
      open = [];
    } else open.push({ text: raw, at: offset });
    offset += raw.length + 1;
  }
  if (open.length) blocks.push(open);

  const item = /^\s*(?:[-*]|\d+\.)\s+/;
  return (
    <div className="prose" data-lead={lead || undefined}>
      {blocks.map((lines) => {
        const first = lines[0] as Line;
        if (first.text.startsWith("|")) {
          const rows = lines.filter((l) => !/^\|[\s:|-]+\|?\s*$/.test(l.text));
          return (
            <div className="table-scroll" key={first.at}>
              <table>
                <tbody>
                  {rows.map((l, r) => {
                    let from = l.at;
                    const cells = l.text.split("|").map((cell) => {
                      const span = [from, from + cell.length] as const;
                      from += cell.length + 1;
                      return span;
                    });
                    const Cell = r === 0 ? "th" : "td";
                    return (
                      <tr key={l.at}>
                        {cells.slice(1, l.text.endsWith("|") ? -1 : undefined).map(([a, b]) => (
                          <Cell key={a}>{inline(a, b)}</Cell>
                        ))}
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          );
        }
        if (item.test(first.text)) {
          const List = /^\s*\d/.test(first.text) ? "ol" : "ul";
          return (
            <List key={first.at}>
              {lines.map((l) => (
                <li key={l.at}>
                  {inline(l.at + (item.exec(l.text)?.[0].length ?? 0), l.at + l.text.length)}
                </li>
              ))}
            </List>
          );
        }
        const last = lines.at(-1) as Line;
        return <p key={first.at}>{inline(first.at, last.at + last.text.length)}</p>;
      })}
    </div>
  );
}
