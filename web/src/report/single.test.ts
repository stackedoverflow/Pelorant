// The sums behind the report for a run of one release.
import { describe, expect, it } from "vitest";
import { alone } from "../../fixtures/api/alone";
import { failed, faults, sides } from "./single";

describe("where wrong answers went wrong", () => {
  it("goes by should_refuse, whatever words the expected answer is in", () => {
    const { questions } = alone("alone", "measured");
    const worded = new Set(questions.filter((q) => q.should_refuse).map((q) => q.expected));
    expect(worded).toEqual(new Set(["refusal (the documents don't say)", "Decline to answer"]));
    const count = Object.fromEntries(faults(failed(questions)).map((f) => [f.key, f.count]));
    expect([count.answered, count.declined]).toEqual([15, 3]);
  });
});

describe("the two scores", () => {
  const { report, questions } = alone("alone", "measured");
  it("counts what should be declined apart from what should be answered", () => {
    const right = (refuse: boolean) =>
      questions.filter((q) => q.should_refuse === refuse && q.live.verdict === "right").length;
    const both = sides(report);
    expect([both?.answer.right, both?.answer.questions]).toEqual([right(false), 133]);
    expect([both?.decline.right, both?.decline.questions]).toEqual([right(true), 107]);
  });
  it("gives none when a question could be counted twice, or only one kind was asked", () => {
    const [all, ...rows] = report.rows;
    if (!all) throw new Error("the example has no rows");
    expect(sides({ ...report, rows: [all, ...rows, ...rows.slice(0, 1)] })).toBeNull();
    const asked = rows.filter((r) => !["unanswerable", "access_restricted"].includes(r.group));
    expect(sides({ ...report, rows: [{ ...all, questions: 133 }, ...asked] })).toBeNull();
  });
});
