// A parsed document, arranged for looking at: which passages hold each block, and what no
// passage holds. Positions count code points (positions.md), so the text is split that way once.
import type { ParsedView, Problem, Span } from "../../../contracts/api";

export const PROBLEM: Record<Problem["code"], string> = {
  empty_page: "Nothing was read",
  scanned_page: "Scanned, may hold unread text",
  low_agreement: "Two readers disagree",
  broken_table: "Table may be read wrongly",
  text_lost_in_chunks: "Text is in no passage",
  hidden_text: "Hidden text",
  odd_characters: "Unusual characters",
  possible_instructions: "Reads like instructions to a model",
};

export const DOCUMENT_STATE = {
  waiting: { label: "Waiting to be read", tone: "hold" },
  parsing: { label: "Being read", tone: "hold" },
  ready: { label: "Read", tone: "pass" },
  failed: { label: "Couldn't be read", tone: "fail" },
} as const;

/** Text with no passage over it, spaces aside, as ranges of code points. */
export function lost(chars: string[], chunks: { spans: Span[] }[]): Span[] {
  const held = new Uint8Array(chars.length);
  for (const chunk of chunks) for (const s of chunk.spans) held.fill(1, s.start, s.end);
  const out: Span[] = [];
  for (let i = 0; i < chars.length; i++) {
    if (held[i] || /\s/.test(chars[i] as string)) continue;
    const last = out.at(-1);
    // Gaps that only spaces separate are one loss to the reader.
    if (last && chars.slice(last.end, i).every((c) => /\s/.test(c))) last.end = i + 1;
    else out.push({ start: i, end: i + 1 });
  }
  return out;
}

export interface Piece {
  start: number;
  text: string;
  lost: boolean;
  flagged: boolean;
  /** Passages that begin here, by their number. */
  begins: number[];
}

const covers = (spans: Span[], at: number) => spans.some((s) => s.start <= at && at < s.end);

/** One block cut wherever a passage, a loss or a problem starts or stops. */
export function pieces(chars: string[], block: Span, view: ParsedView, gone: Span[]): Piece[] {
  const marked = view.problems.flatMap((p) => (p.span ? [p.span] : []));
  const chunkSpans = view.chunks.flatMap((c) => c.spans);
  const edges = new Set([block.start, block.end]);
  for (const s of [...gone, ...marked, ...chunkSpans])
    for (const at of [s.start, s.end]) if (at > block.start && at < block.end) edges.add(at);
  const cuts = [...edges].sort((a, b) => a - b);
  return cuts.slice(0, -1).map((start, i) => ({
    start,
    text: chars.slice(start, cuts[i + 1]).join(""),
    lost: covers(gone, start),
    flagged: covers(marked, start),
    begins: view.chunks.filter((c) => c.spans.some((s) => s.start === start)).map((c) => c.ordinal + 1),
  }));
}

export interface Table {
  rows: string[][];
  /** The number of cells most rows have. A row with another number was probably read wrongly. */
  cells: number;
}

/** The rows as the parser stored them: one per line, cells between bars. */
export function table(text: string): Table {
  const rows = text
    .split("\n")
    .filter((line) => !/^[\s|:-]*$/.test(line))
    .map((line) =>
      line
        .replace(/^\s*\|/, "")
        .replace(/\|\s*$/, "")
        .split("|")
        .map((c) => c.trim()),
    );
  const seen = new Map<number, number>();
  for (const row of rows) seen.set(row.length, (seen.get(row.length) ?? 0) + 1);
  const cells = [...seen].sort((a, b) => b[1] - a[1])[0]?.[0] ?? 0;
  return { rows, cells };
}
