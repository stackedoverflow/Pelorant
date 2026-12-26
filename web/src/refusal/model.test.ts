import { describe, expect, it } from "vitest";
import type { RefusalLine } from "../../../contracts/api";
import { changes, indexAt, stacked, startAt } from "./model";

const counts = (line: number) => ({ line, right: 0, wrong_shown: 0, wrongly_refused: 0, failed: 0 });
const point = (id: string, score: number, should_refuse: boolean, right: boolean) => ({
  question_id: id,
  trace_id: `t-${id}`,
  score,
  should_refuse,
  right,
});
const data = {
  line_now: 200_000,
  lines: [counts(200_000), counts(400_000), counts(600_000)],
  suggested: { line: 400_000 },
  points: [
    point("below-now", 100_000, true, false),
    point("saved", 300_000, true, false),
    point("lost", 350_000, false, true),
    point("already-right", 360_000, true, true),
    point("above", 500_000, false, true),
  ],
} as unknown as RefusalLine;

describe("refusal line", () => {
  it("takes a place between two scores to do what the higher one does", () => {
    expect(indexAt(data.lines, 250_000)).toBe(1);
    expect(indexAt(data.lines, 400_000)).toBe(1);
    expect(indexAt(data.lines, 900_000)).toBe(2);
  });

  it("opens on the suggestion", () => {
    expect(startAt(data)).toBe(1);
    expect(startAt({ ...data, suggested: null })).toBe(0);
  });

  it("lists what a line newly refuses, for good and for bad", () => {
    const { saved, lost } = changes(data, 400_000);
    expect(saved.map((p) => p.question_id)).toEqual(["saved"]);
    expect(lost.map((p) => p.question_id)).toEqual(["lost"]);
  });

  it("stacks dots that would sit on each other", () => {
    const levels = stacked([point("a", 500_000, false, true), point("b", 501_000, false, true)], 50);
    expect(levels.map((s) => s.level)).toEqual([0, 1]);
  });
});
