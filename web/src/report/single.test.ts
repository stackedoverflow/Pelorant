// The sums behind the report for a run of one release.
import { describe, expect, it } from "vitest";
import { alone } from "../../fixtures/api/alone";
import { failed, faults } from "./single";

describe("where wrong answers went wrong", () => {
  it("goes by should_refuse, whatever words the expected answer is in", () => {
    const { questions } = alone("alone", "measured");
    const worded = new Set(questions.filter((q) => q.should_refuse).map((q) => q.expected));
    expect(worded).toEqual(new Set(["refusal (the documents don't say)", "Decline to answer"]));
    const count = Object.fromEntries(faults(failed(questions)).map((f) => [f.key, f.count]));
    expect([count.answered, count.declined]).toEqual([15, 3]);
  });
});
