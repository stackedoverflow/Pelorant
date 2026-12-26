// An answer given earlier, in the shape a live one has, so it is read the same way: the answer
// with the passages it was written from beside it. Everything comes from its stored trace.
import type { TraceView } from "../../../contracts/api";
import { read } from "../trace/model";
import type { Done, Exchange } from "./state";

export function stored(view: TraceView): Exchange {
  const { record, passages } = read(view);
  const packed = passages
    .filter((p) => p.prompt_position !== null)
    .sort((a, b) => (a.prompt_position ?? 0) - (b.prompt_position ?? 0));
  const numberOf = new Map(packed.map((p) => [p.chunk_id, p.prompt_position as number]));
  const x: Exchange = {
    question: view.question ?? "A question whose text can't be shown",
    phase: record.outcome === "error" ? "failed" : "done",
    traceId: record.trace_id,
    release: record.used.release_display,
    stages: [],
    // A passage whose text is gone or out of reach is not shown.
    sources: packed.flatMap((p) =>
      p.text === null
        ? []
        : [
            {
              passage: p.prompt_position as number,
              chunk_id: p.chunk_id,
              document_id: p.document_id,
              title: p.title,
              version: p.version,
              page: p.page ?? null,
              text: p.text,
            },
          ],
    ),
    text: view.answer ?? "",
    citations: view.answer
      ? record.claims.map((c) => ({
          ...c.span,
          passages: c.passages.flatMap((chunk) => numberOf.get(chunk) ?? []),
          check: c.checks.some((k) => k.result === "fail") ? "unsupported" : "not_checked",
        }))
      : [],
  };
  if (record.outcome === "error")
    return { ...x, failure: { code: "error", message: view.why[0]?.sentence ?? "The request failed." } };
  const done: Done = {
    outcome: record.outcome,
    degraded: record.degraded.length > 0,
    why: view.why.map((w) => ({ ...w, values: {} })),
    cached: Boolean(record.cached_from),
    usage: {
      input_tokens: 0,
      output_tokens: 0,
      cost_nano: record.cost_nano,
      estimated: record.calls.some((c) => c.usage_source === "estimate" && c.cost_nano > 0),
    },
    timing: { total_ms: Math.round(record.total_us / 1000), first_token_ms: null },
  };
  return { ...x, done };
}
