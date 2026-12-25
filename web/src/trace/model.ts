import type { TraceView } from "../../../contracts/api";
import type { Passage, TraceRecord } from "../lib/record";

export interface Traced extends Passage {
  title: string;
  text: string | null;
  context: string;
  /** How many places it may keep after reranking, and whether this one crossed that line. */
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

/** The order people care about: what reached the prompt, then how close the rest came. */
export const byOutcome = (a: Traced, b: Traced) =>
  (a.prompt_position ?? 1e6) - (b.prompt_position ?? 1e6) ||
  (a.rerank_rank ?? 1e6) - (b.rerank_rank ?? 1e6) ||
  (a.fused_rank ?? 1e6) - (b.fused_rank ?? 1e6);
