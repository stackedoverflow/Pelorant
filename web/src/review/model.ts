const CELLS = " | ";

/**
 * The quote as this text holds it, by the rule of `contracts/eval-runs.md`: a table row is quoted
 * with bars at both ends, and the parser joins its cells with bars and puts none at the ends.
 */
function held(text: string, asked: string): string | null {
  const quote = asked.normalize("NFC");
  if (!quote) return null;
  if (text.includes(quote)) return quote;
  const row = quote.trim();
  if (row.length < 3 || !row.startsWith("|") || !row.endsWith("|") || row.includes("\n")) return null;
  const cells = row
    .slice(1, -1)
    .split("|")
    .map((cell) => cell.trim())
    .join(CELLS);
  return text.includes(cells) ? cells : null;
}

const lineAt = (text: string, from: number) => {
  const end = text.indexOf("\n", from);
  return text.slice(from, end === -1 ? text.length : end);
};

/** The part of a document around a quote, cut at line breaks, with the quote itself set apart. */
export function around(body: string, asked: string, reach = 600) {
  const text = body.normalize("NFC");
  const quote = held(text, asked);
  if (quote === null) return null;
  const at = text.indexOf(quote);
  const end = at + quote.length;
  let from = Math.max(0, at - reach);
  let to = Math.min(text.length, end + reach);
  // Whole lines, so the reader never starts in the middle of a word or a table row.
  if (from > 0) {
    const next = text.indexOf("\n", from);
    if (next !== -1 && next < at) from = next + 1;
  }
  // A table keeps its first row, which says what the columns are.
  while (from > 0 && lineAt(text, from).includes(CELLS)) {
    from = text.lastIndexOf("\n", from - 2) + 1;
  }
  if (to < text.length) {
    const last = text.lastIndexOf("\n", to);
    if (last >= end) to = last;
  }
  return {
    before: text.slice(from, at),
    quote,
    after: text.slice(end, to),
    cut: { start: from > 0, end: to < text.length },
  };
}

export type Block =
  | { kind: "text"; before: string; quote: string; after: string }
  | { kind: "table"; rows: { cells: string[]; marked: boolean }[] };

/** The same excerpt as paragraphs and tables. In a table the whole row is marked. */
export function blocks(found: NonNullable<ReturnType<typeof around>>): Block[] {
  const text = found.before + found.quote + found.after;
  const start = found.before.length;
  const end = start + found.quote.length;
  const out: Block[] = [];
  let from = 0;
  let prose: [number, number] | null = null;
  const flush = () => {
    if (!prose) return;
    const [a, b] = prose;
    const cut = (x: number) => Math.min(Math.max(x, a), b);
    out.push({
      kind: "text",
      before: text.slice(a, cut(start)),
      quote: text.slice(cut(start), cut(end)),
      after: text.slice(cut(end), b),
    });
    prose = null;
  };
  for (const line of text.split("\n")) {
    const to = from + line.length;
    if (line.includes(CELLS)) {
      flush();
      const row = { cells: line.split(CELLS), marked: start < to && end > from };
      const last = out.at(-1);
      if (last?.kind === "table") last.rows.push(row);
      else out.push({ kind: "table", rows: [row] });
    } else if (line.trim()) {
      prose = [prose?.[0] ?? from, to];
    } else if (!prose || start >= to || end <= from) {
      // A blank line parts two paragraphs, unless the quote runs across it.
      flush();
    }
    from = to + 1;
  }
  flush();
  return out;
}
