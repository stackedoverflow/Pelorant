import { describe, expect, it } from "vitest";
import type { ReleaseRow, RunRow, TraceView, Traffic } from "../../../contracts/api";
import { analytics, CHANGES, overview, releaseRows, traffic, view } from "../../fixtures/api/work";
import { answer, ceiling, wentLive } from "../analytics/model";
import { query } from "../answers/filters";
import { lost, table } from "../documents/model";
import { need, waiting } from "../overview/model";
import { differences, gateRun, rolledBack, spans, stretch } from "../releases/model";
import { changed, readings } from "../trace/reading";

describe("a parsed document", () => {
  it("finds text in no passage, counting code points", () => {
    const chars = Array.from("😀 kept. lost part. kept");
    expect(lost(chars, [{ spans: [{ start: 0, end: 7 }] }, { spans: [{ start: 19, end: 23 }] }])).toEqual([
      { start: 8, end: 18 },
    ]);
    const parsed = view();
    const gone = lost(Array.from(parsed.text), parsed.chunks);
    expect(gone.map((s) => Array.from(parsed.text).slice(s.start, s.end).join(""))).toEqual([
      "Claims without a receipt are refused, except for tolls and parking meters under £10.",
    ]);
  });

  it("reads a table's rows and says how many cells a row should have", () => {
    const t = table("| City | Meals | Hotel |\n|---|---|---|\n| London | £45 | £180 |\n| Remote | £35 |");
    expect(t.cells).toBe(3);
    expect(t.rows.map((r) => r.length)).toEqual([3, 3, 2]);
    // An empty cell is a cell.
    expect(table("a | | c").rows).toEqual([["a", "", "c"]]);
  });
});

describe("releases", () => {
  const rows = releaseRows();
  const [, candidate, live] = rows as [ReleaseRow, ReleaseRow, ReleaseRow];

  it("reads a replaced version as one difference and a score as a score", () => {
    expect(differences(CHANGES).map((d) => `${d.what}: ${d.before} → ${d.after}`)).toEqual([
      "Expense policy: version 2 → version 3",
      "Remote working: not included → version 1",
      "Passages kept after reranking: 8 → 10",
      "Refusal threshold: not tuned → 0.300",
    ]);
  });

  it("ends each stretch of the history where the next begins", () => {
    const now = Date.parse("2026-12-26T00:00:00Z");
    const out = spans(traffic().history, now);
    expect(out.map((s) => [s.release, s.live])).toEqual([
      [10, false],
      [11, false],
      [12, true],
    ]);
    expect(out[0]?.to).toBe(out[1]?.from);
    expect(out[2]?.to).toBe(now);
    expect(spans([] as Traffic["history"], now)).toEqual([]);
  });

  it("says when a stretch began and ended, by the clock when it was one day", () => {
    const at = (from: string, to: string, live = false) =>
      stretch({ release: 1, from: Date.parse(from), to: Date.parse(to), live });
    expect(at("2026-12-26T03:52:00Z", "2026-12-26T03:55:00Z")).toBe("26 Dec, 03:52 to 03:55");
    expect(at("2026-12-26T23:59:00Z", "2026-12-27T00:01:00Z")).toBe("26 Dec to 27 Dec");
    expect(at("2026-12-26T03:55:00Z", "2026-12-26T09:00:00Z", true)).toBe("26 Dec, 03:55 to now");
    expect(at("2026-12-20T03:55:00Z", "2026-12-26T09:00:00Z", true)).toBe("20 Dec to now");
  });

  it("lets the gate promote only on the newest run of exactly this pair", () => {
    const run = (at: string, decision: RunRow["decision"], against = live) =>
      ({ run_id: at, started_at: at, decision, live: against, candidate }) as unknown as RunRow;
    expect(gateRun(candidate, live, [run("2026-12-01", "promote")])?.run_id).toBe("2026-12-01");
    expect(gateRun(candidate, live, [run("2026-12-01", "promote"), run("2026-12-02", "hold")])).toBeNull();
    expect(gateRun(candidate, live, [run("2026-12-01", "promote", rows[3])])).toBeNull();
    expect(gateRun(candidate, null, [run("2026-12-01", "promote")])).toBeNull();
  });
});

describe("the overview", () => {
  it("counts what waits for a person, not work under way", () => {
    expect(waiting(overview())).toBe(4);
    expect(need({ code: "documents_failed", count: 1, subject: null }, () => true).text).toBe(
      "1 document couldn't be read.",
    );
    expect(need({ code: "threshold_not_tuned", count: null, subject: "4" }, () => true).text).toMatch(
      /^Refusal threshold not tuned: release 4/,
    );
  });

  it("opens exactly the answers it counted", () => {
    const now = Date.parse("2026-12-26T09:30:00Z");
    const to = need({ code: "failures_rising", count: 9, subject: null }, () => true, now).to;
    expect(to).toBe("answers?outcome=broken&kind=live&from=2026-12-19T09:30:00.000Z");
  });
});

describe("answers and analytics", () => {
  it("sends the address as the server's query", () => {
    expect(query({ outcome: "refused", from: "2026-12-01", unknown: "x", q: "" })).toBe(
      "outcome=refused&from=2026-12-01T00%3A00%3A00Z",
    );
  });

  it("answers the question with how many answers it comes from", () => {
    expect(answer(analytics("time.total", false))).toBe(
      "Half take 640 ms or less, and 19 in 20 take 1,536 ms or less. From 318 answers.",
    );
    expect(answer(analytics("tokens.input", false))).toContain("Half use 1,800 or less");
    expect(answer(analytics("check.unclear", false))).toBe("Not measured: no check has run.");
    expect(ceiling([0, 1536], "ms")).toBe(2000);
    expect(ceiling([], "ms")).toBe(1);
  });
});

describe("what two answers read", () => {
  const journey = (prompt: number | null) => ({
    dense: 1,
    keyword: 1,
    fused: 1,
    reranked: 1,
    prompt,
    fate: prompt === null ? "dropped_by_reranker" : "in_prompt",
  });
  const view = (version: string, chunk: string, text: string) =>
    ({
      record: { passages: [{ chunk_id: chunk, document_id: "leave", version }] },
      passages: { [chunk]: { text } },
    }) as unknown as TraceView;

  it("pairs two versions of one passage, whose ids differ", () => {
    const rows = readings(
      [
        { chunk_id: "new", title: "Leave", a: journey(1), b: null },
        { chunk_id: "old", title: "Leave", a: null, b: journey(1) },
        { chunk_id: "other", title: "Pay", a: journey(null), b: journey(null) },
      ],
      view("2", "new", "You may buy up to 10 extra days a year."),
      view("1", "old", "You may buy up to 5 extra days a year."),
    );
    expect(rows).toHaveLength(1);
    expect([rows[0]?.a?.version, rows[0]?.b?.version]).toEqual(["2", "1"]);
  });

  it("finds the words that changed, with a few the passages share around them", () => {
    expect(changed("You may buy up to 10 extra days.", "You may buy up to 5 extra days.")).toEqual([
      { before: "may buy up to", a: "10", b: "5", after: "extra days." },
    ]);
    expect(changed("Same words here.", "Same  words\nhere.")).toEqual([]);
  });
});

describe("changes of what is live", () => {
  const change = (at: string, kind: string, from: number) =>
    ({ at, change: kind, from: { number: from }, reason: "Wrong figures" }) as Traffic["history"][number];

  it("says a roll back only while it is the latest change", () => {
    expect(rolledBack([change("2026-12-02", "roll_back", 2), change("2026-12-01", "promote", 1)])).toEqual({
      from: 2,
      reason: "Wrong figures",
    });
    expect(rolledBack([change("2026-12-02", "promote", 1), change("2026-12-01", "roll_back", 2)])).toBeNull();
  });

  it("gives one mark to releases that went live on one day", () => {
    const live = (number: number, live_from: string) => ({
      release_id: `r${number}${live_from}`,
      number,
      live_from,
    });
    expect(
      wentLive([live(2, "2026-12-26T03:00:00Z"), live(1, "2026-12-26T02:00:00Z")], 86_400_000).map(
        (m) => m.label,
      ),
    ).toEqual(["Releases 1, then 2"]);
  });
});
