// What each of two answers read, matched up for a person. A passage cut from another version of a
// document has another chunk_id, so matching by id alone would show two unrelated lists.
import type { TraceComparison, TraceView } from "../../../contracts/api";
import type { TraceRecord } from "../lib/record";

type Pair = TraceComparison["passages"][number];
type Journey = NonNullable<Pair["a"]>;

export interface Read {
  chunk: string;
  document: string;
  version: string | null;
  place: number;
  cited: boolean;
  text: string | null;
  /** How the other answer treated this very passage. null: it never found it. */
  other: Journey | null;
}

export interface Reading {
  title: string;
  a: Read | null;
  b: Read | null;
}

const words = (text: string) => text.split(/\s+/).filter(Boolean);

/** How much of two passages is the same words, from 0 to 1. */
function alike(x: string | null, y: string | null) {
  if (x === null || y === null) return 0;
  const [p, q] = [new Set(words(x)), new Set(words(y))];
  const shared = [...p].filter((w) => q.has(w)).length;
  return shared / Math.max(1, p.size + q.size - shared);
}

/** Under this, two passages of one document are two parts of it, not two versions of one part. */
const SAME_PART = 0.4;

function side(p: Pair, journey: Journey | null, other: Journey | null, view: TraceView | null): Read | null {
  if (!journey || journey.prompt === null) return null;
  const record = view?.record as unknown as TraceRecord | undefined;
  const stored = record?.passages.find((x) => x.chunk_id === p.chunk_id);
  return {
    chunk: p.chunk_id,
    // Without the trace, the title is all that says which document it is.
    document: stored?.document_id || p.title || p.chunk_id,
    version: stored?.version || null,
    place: journey.prompt,
    cited: journey.fate === "cited",
    text: view?.passages[p.chunk_id]?.text ?? null,
    other,
  };
}

/** Everything either prompt held, in the first prompt's order, then the second's. */
export function readings(passages: Pair[], a: TraceView | null, b: TraceView | null): Reading[] {
  const out: Reading[] = [];
  const left: { read: Read; title: string }[] = [];
  const right: { read: Read; title: string }[] = [];
  for (const p of passages) {
    const title = p.title ?? "A removed passage";
    const one = side(p, p.a, p.b, a);
    const two = side(p, p.b, p.a, b);
    if (one && two) out.push({ title, a: one, b: two });
    else if (one) left.push({ read: one, title });
    else if (two) right.push({ read: two, title });
  }
  // The likeliest pairs first, so that one part can't take the partner of a closer one.
  const likely = left
    .flatMap((l) =>
      right
        .filter((r) => r.read.document === l.read.document)
        .map((r) => ({ l, r, score: alike(l.read.text, r.read.text) })),
    )
    .filter((m) => m.score >= SAME_PART)
    .sort((x, y) => y.score - x.score);
  const taken = new Set<Read>();
  for (const { l, r } of likely) {
    if (taken.has(l.read) || taken.has(r.read)) continue;
    taken.add(l.read).add(r.read);
    out.push({ title: l.title, a: l.read, b: r.read });
  }
  for (const l of left) if (!taken.has(l.read)) out.push({ title: l.title, a: l.read, b: null });
  for (const r of right) if (!taken.has(r.read)) out.push({ title: r.title, a: null, b: r.read });
  const at = (r: Read | null) => r?.place ?? Number.POSITIVE_INFINITY;
  return out.sort((x, y) => at(x.a) - at(y.a) || at(x.b) - at(y.b));
}

export interface Changed {
  /** A few words either side of the change, which the two passages share. */
  before: string;
  a: string;
  b: string;
  after: string;
}

/** Where two passages say different things, word by word. */
export function changed(x: string, y: string): Changed[] {
  const [p, q] = [words(x), words(y)];
  const at = (i: number, j: number) => i * (q.length + 1) + j;
  // The longest run of words both keep, worked out from the ends backwards.
  const keep = new Uint16Array((p.length + 1) * (q.length + 1));
  for (let i = p.length - 1; i >= 0; i--)
    for (let j = q.length - 1; j >= 0; j--)
      keep[at(i, j)] =
        p[i] === q[j]
          ? (keep[at(i + 1, j + 1)] as number) + 1
          : Math.max(keep[at(i + 1, j)] as number, keep[at(i, j + 1)] as number);
  const out: Changed[] = [];
  let i = 0;
  let j = 0;
  while (i < p.length || j < q.length) {
    if (p[i] === q[j]) {
      i++;
      j++;
      continue;
    }
    const [from, other] = [i, j];
    while ((i < p.length || j < q.length) && p[i] !== q[j]) {
      if (j >= q.length || (i < p.length && (keep[at(i + 1, j)] as number) >= (keep[at(i, j + 1)] as number)))
        i++;
      else j++;
    }
    out.push({
      before: p.slice(Math.max(0, from - 4), from).join(" "),
      a: p.slice(from, i).join(" "),
      b: q.slice(other, j).join(" "),
      after: p.slice(i, i + 3).join(" "),
    });
  }
  return out;
}
