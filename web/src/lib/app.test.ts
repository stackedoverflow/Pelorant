import { describe, expect, it } from "vitest";
import { trace } from "../../fixtures/api/trace";
import { apply, cut, start } from "../ask/state";
import { checkSummary, cutSummary, read, reasons, telling } from "../trace/model";
import { sentence } from "./say";
import { eventParser } from "./sse";

describe("the answer stream", () => {
  it("reads events however the chunks are split", () => {
    const seen: [string, unknown][] = [];
    const feed = eventParser((event, data) => seen.push([event, data.text]));
    for (const c of 'event: delta\r\ndata: {"text":"a"}\r\n\r\nevent: delta\ndata: {"text":"b"}\n\n') feed(c);
    expect(seen).toEqual([
      ["delta", "a"],
      ["delta", "b"],
    ]);
  });

  const done = (outcome: string) => ({ outcome, degraded: false, why: [] });
  const partial = () => {
    let x = apply(start("q"), "sources", { passages: [{ passage: 1 }] });
    x = apply(x, "delta", { text: "Three days" });
    return apply(x, "citation", { start: 0, end: 5, passages: [1] });
  };

  it("drops the answer and its sources when access is removed", () => {
    const x = apply(partial(), "done", done("access_removed"));
    expect([x.text, x.sources, x.citations]).toEqual(["", [], []]);
  });

  it("keeps what arrived when the connection drops, and says it is not complete", () => {
    const x = cut(partial(), false);
    expect(x.text).toBe("Three days");
    expect(x.failure?.code).toBe("broken_stream");
    const finished = apply(partial(), "done", done("answered"));
    expect(cut(finished, false)).toBe(finished);
  });
});

describe("words for a trace", () => {
  it("shows an unknown code rather than an empty line", () => {
    expect(sentence({ code: "new_code", values: {} })).toBe("Reason code “new_code”.");
  });

  it("writes scores from millionths", () => {
    expect(sentence({ code: "refused_low_score", values: { score: 310000, line: 400000 } })).toContain(
      "0.310",
    );
  });
});

describe("what reranking moved", () => {
  it("tells a rescue from a loss by the number the release keeps", () => {
    const { passages, keep } = read(trace("t", "answered"));
    expect(keep).toBe(8);
    for (const p of passages) {
      if (p.moved === "rescued")
        expect([(p.fused_rank ?? 0) > 8, (p.rerank_rank ?? 99) <= 8]).toEqual([true, true]);
      if (p.moved === "pushed_out")
        expect([(p.fused_rank ?? 99) <= 8, (p.rerank_rank ?? 0) > 8]).toEqual([true, true]);
    }
    expect(passages.find((p) => p.chunk_id === "chunk-0")?.moved).toBe("rescued");
    expect(passages.find((p) => p.chunk_id === "chunk-1")?.moved).toBe("pushed_out");
  });

  it("counts the last kept place as kept", () => {
    const view = trace("t", "answered");
    const [a, b] = view.record.passages as { fused_rank: number; rerank_rank: number }[];
    Object.assign(a as object, { fused_rank: 9, rerank_rank: 8 });
    Object.assign(b as object, { fused_rank: 8, rerank_rank: 9 });
    expect(
      read(view)
        .passages.slice(0, 2)
        .map((p) => p.moved),
    ).toEqual(["rescued", "pushed_out"]);
  });
});

describe("what a trace says about itself", () => {
  const view = (name: Parameters<typeof trace>[1]) => trace("t", name);

  it("accounts for every passage that passed the cut", () => {
    expect(cutSummary(read(view("answered")))).toBe(
      "8 passed the cut: 6 reached the prompt, 1 repeated another, 1 didn't fit.",
    );
  });

  it("says once that no judge ran, and how many claims failed a check", () => {
    expect(checkSummary(read(view("answered")).record)).toContain("No judge has run");
    expect(checkSummary(read(view("one")).record)).toMatch(/^1 of \d claims fail a check/);
  });

  it("writes the server's reasons as the rest of the screen writes them", () => {
    const degraded = view("degraded");
    expect(reasons(degraded, read(degraded)).join(" ")).toContain("Reranking did not");
    const cached = view("cached");
    expect(reasons(cached, read(cached)).join(" ")).not.toMatch(/\d{4}-\d\d-\d\dT/);
  });

  it("opens on the biggest loss when it refused, and the biggest rescue when it answered", () => {
    expect(telling(read(view("answered")))?.moved).toBe("rescued");
    expect(telling(read(view("refused")))?.moved).toBe("pushed_out");
  });
});
