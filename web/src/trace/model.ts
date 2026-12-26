import type { TraceView } from "../../../contracts/api";
import { count } from "../lib/format";
import type { Claim, Passage, TraceRecord } from "../lib/record";
import { score } from "../lib/say";

export interface Traced extends Passage {
  title: string;
  /** Heading and page: what tells apart two passages of one document. Empty when neither is known. */
  where: string;
  text: string | null;
  context: string;
  /** Whether reranking carried it over the line that decides what may be packed. */
  moved: "rescued" | "pushed_out" | null;
  claims: number[];
}

export interface Model {
  record: TraceRecord;
  passages: Traced[];
  /** Passages the packing step may keep. Null when the record doesn't say. */
  keep: number | null;
  reranked: boolean;
  /** Why a text that should be here isn't, in words that finish "It was …". */
  gone: string;
}

/** `context` leads with the headings a passage sits under, "Title > Pay > Bands". A plain document has only its
 * title there, and then the passage's own first line is its heading if it stands alone. */
export function where(
  shown: { title: string | null; context?: string; text: string | null } | undefined,
  page: number | null | undefined,
): string {
  const [crumbs = ""] = (shown?.context ?? "").split("\n");
  const under = crumbs.split(" > ").filter((part) => part && part !== shown?.title);
  const [first = "", second] = (shown?.text ?? "").split("\n");
  const heading =
    under.join(" › ") || (second === "" && first.length <= 60 && first !== shown?.title ? first.trim() : "");
  return [heading, page == null ? "" : `p. ${page}`].filter(Boolean).join(", ");
}

export function read(view: TraceView): Model {
  const record = view.record as unknown as TraceRecord;
  const keepSetting = record.stages.find((s) => s.name === "pack")?.settings?.keep;
  const keep = typeof keepSetting === "number" ? keepSetting : null;
  const reranked = record.passages.some((p) => p.rerank_rank !== null);
  const passages = record.passages.map((p): Traced => {
    const shown = view.passages[p.chunk_id];
    const inside = (rank: number | null) => keep !== null && rank !== null && rank <= keep;
    return {
      ...p,
      title:
        shown?.title ||
        (p.fate === "access_blocked" || !p.document_id ? "A passage you may not see" : "A removed passage"),
      text: shown?.text ?? null,
      where: where(shown, p.page),
      context: shown?.context ?? "",
      moved:
        !reranked || keep === null || p.rerank_rank === null
          ? null
          : inside(p.rerank_rank) && !inside(p.fused_rank)
            ? "rescued"
            : !inside(p.rerank_rank) && inside(p.fused_rank)
              ? "pushed_out"
              : null,
      claims: record.claims.filter((c) => c.passages.includes(p.chunk_id)).map((c) => c.index),
    };
  });
  const gone = record.amended?.some((a) => a.removed === "text_purged")
    ? "removed when its document was deleted"
    : "not shown: you may not read it, or it is no longer kept";
  return { record, passages, keep, reranked, gone };
}

/** Why it ended where it did, from the record alone. */
export function ending(p: Traced, { record, keep }: Model): string {
  const kept = keep === null ? "" : ` The release keeps ${count(keep)}.`;
  if (p.fate === "access_blocked") return "The second access check blocked it, so it was never scored.";
  if (p.fate === "removed") return "Access to its document was removed, so it went no further.";
  if (p.rerank_rank === null)
    return `Ranked ${p.fused_rank} after fusion and not reranked. ${p.prompt_position === null ? "It did not reach the prompt." : "It reached the prompt in that order."}`;
  const path = `Ranked ${p.fused_rank} after fusion. The reranker scored it ${score(p.rerank_score)} and ${
    p.rerank_rank === p.fused_rank ? "left it there" : `moved it to ${p.rerank_rank}`
  }.`;
  if (p.fate === "duplicate") return `${path} It repeats a passage already taken, so it was left out.`;
  if (p.fate === "over_budget")
    return `${path} It passed the cut, but the prompt was full at ${count(record.used.token_budget)} tokens.`;
  if (p.fate === "cited") return `${path} It reached the prompt and the answer cites it.`;
  if (p.prompt_position !== null)
    return `${path} It reached the prompt${record.answer ? ", and the answer did not cite it" : ""}.`;
  return `${path}${kept}`;
}

/** The passage to open on: the biggest rescue, or the biggest loss when the answer was refused. */
export function telling({ record, passages }: Model): Traced | undefined {
  const leap = (p: Traced) => (p.fused_rank ?? 0) - (p.rerank_rank ?? 0);
  const rescued = passages.filter((p) => p.moved === "rescued").sort((a, b) => leap(b) - leap(a));
  const lost = passages.filter((p) => p.moved === "pushed_out").sort((a, b) => leap(a) - leap(b));
  const first = record.outcome === "refused" ? lost : rescued;
  return first[0] ?? passages.find((p) => p.prompt_position === 1) ?? passages[0];
}

/** Order after reranking, or the search order when there was none: how the keyboard walks them. */
export const ranked = ({ passages }: Model) =>
  [...passages].sort(
    (a, b) =>
      (a.rerank_rank ?? 1e6) - (b.rerank_rank ?? 1e6) || (a.fused_rank ?? 1e6) - (b.fused_rank ?? 1e6),
  );

/** The order people care about: what reached the prompt, then how close the rest came. */
export const byOutcome = (a: Traced, b: Traced) =>
  (a.prompt_position ?? 1e6) - (b.prompt_position ?? 1e6) ||
  (a.rerank_rank ?? 1e6) - (b.rerank_rank ?? 1e6) ||
  (a.fused_rank ?? 1e6) - (b.fused_rank ?? 1e6);

/** What became of everything that passed the cut, so no line seems to stop for no reason. */
export function cutSummary({ passages, keep, reranked }: Model): string | null {
  if (keep === null || !reranked) return null;
  const passed = passages.filter((p) => p.rerank_rank !== null && p.rerank_rank <= keep);
  if (passed.length === 0) return null;
  const of = (fate: Traced["fate"]) => passed.filter((p) => p.fate === fate).length;
  const sent = passed.filter((p) => p.prompt_position !== null).length;
  const parts = [
    `${count(sent)} reached the prompt`,
    of("duplicate") && `${count(of("duplicate"))} repeated another`,
    of("over_budget") && `${count(of("over_budget"))} didn't fit`,
  ].filter(Boolean);
  return `${count(passed.length)} passed the cut: ${parts.join(", ")}.`;
}

const FAILED: Record<string, string> = {
  source_exists: "no source",
  quote_found: "quote not found",
  numbers_match: "numbers don't match",
  dates_match: "dates don't match",
  support_judged: "judged unsupported",
};

export const failedChecks = (claim: Claim) =>
  claim.checks
    .filter((k) => k.result === "fail")
    .map((k) => `${FAILED[k.check] ?? k.check}${k.detail ? ` (${k.detail})` : ""}`);

/** A number the claim didn't quote but added or subtracted, as the check recorded it. */
export function workedOut(claim: Claim): string | null {
  const found = claim.checks.find((k) => k.check === "numbers_match" && k.result === "pass");
  const sum = found?.detail?.match(/^worked out: (.+)$/)?.[1];
  return sum ? sum.replaceAll(" - ", " \u2212 ") : null;
}

/** Said once for the whole answer, so each claim only has to show what is wrong with it. */
export function checkSummary({ claims }: TraceRecord): string | null {
  if (claims.length === 0) return null;
  const failed = claims.filter((c) => failedChecks(c).length > 0).length;
  const judged = claims.filter((c) =>
    c.checks.some((k) => k.check === "support_judged" && k.result !== "not_run"),
  ).length;
  const checked =
    failed === 0
      ? "Every claim cites a passage it was given, and no check on it failed. These checks can't tell whether it answers the question that was asked."
      : `${count(failed)} of ${count(claims.length)} claims fail a check, marked above.`;
  const judge =
    judged === 0
      ? " No judge has run, so no claim has been judged as supported."
      : judged < claims.length
        ? ` A judge has seen ${count(judged)} of them.`
        : "";
  return checked + judge;
}
