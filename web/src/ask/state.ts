// What the stream has said so far (contracts/query-events.md).

export interface Source {
  passage: number;
  chunk_id: string;
  document_id: string;
  title: string;
  version: string;
  page: number | null;
  text: string;
}
export interface Cite {
  start: number;
  end: number;
  passages: number[];
  check: "supported" | "partly" | "unsupported" | "not_checked";
}
export interface Why {
  code: string;
  values: Record<string, string | number>;
  /** A stored trace keeps the sentence itself, and not the values it was made from. */
  sentence?: string;
}
export interface Done {
  outcome: "answered" | "refused" | "incomplete" | "access_removed";
  degraded: boolean;
  why: Why[];
  usage: { input_tokens: number; output_tokens: number; cost_nano: number; estimated: boolean };
  timing: { total_ms: number; first_token_ms: number | null };
  cached?: boolean;
}
export interface Exchange {
  question: string;
  phase: "sending" | "streaming" | "done" | "failed";
  traceId?: string;
  release?: string;
  role?: "live" | "candidate";
  stages: { name: string; status: string }[];
  sources: Source[];
  text: string;
  citations: Cite[];
  done?: Done;
  failure?: { code: string; message: string; retryAfter?: number };
}

export const start = (question: string): Exchange => ({
  question,
  phase: "sending",
  stages: [],
  sources: [],
  text: "",
  citations: [],
});

export function apply(x: Exchange, event: string, data: Record<string, unknown>): Exchange {
  const d = data as never;
  switch (event) {
    case "accepted": {
      const a = d as { trace_id: string; release: { display: string }; role: "live" | "candidate" };
      return { ...x, phase: "streaming", traceId: a.trace_id, release: a.release.display, role: a.role };
    }
    case "stage":
      return { ...x, stages: [...x.stages, d as { name: string; status: string }] };
    case "sources":
      return { ...x, sources: (d as { passages: Source[] }).passages };
    case "delta":
      return { ...x, text: x.text + (d as { text: string }).text };
    case "citation":
      return { ...x, citations: [...x.citations, d as Cite] };
    case "done": {
      const done = d as Done;
      // A withdrawn source takes the answer and its sources off the screen.
      const gone = done.outcome === "access_removed" ? { text: "", sources: [], citations: [] } : {};
      return { ...x, ...gone, phase: "done", done };
    }
    case "error": {
      const e = d as { code: string; message: string; trace_id?: string };
      return { ...x, phase: "failed", failure: e, ...(e.trace_id && { traceId: e.trace_id }) };
    }
    default:
      return x;
  }
}

/** The stream ended without its last event: what is shown stays, marked as cut off. */
export function cut(x: Exchange, stopped: boolean): Exchange {
  if (x.phase === "done" || x.phase === "failed") return x;
  const message = stopped
    ? "You stopped it. What had arrived stays, and it is not complete."
    : "The connection dropped. What had arrived stays, and it is not complete.";
  return { ...x, phase: "failed", failure: { code: stopped ? "stopped" : "broken_stream", message } };
}
