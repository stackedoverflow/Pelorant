import { describe, expect, it } from "vitest";
import { BUILT_IN, changed, meaning, overrides, written } from "./gate";

const margins = [{ group: "unanswerable", margin_bp: 500 }];

describe("gate settings", () => {
  it("sends nothing when nothing was changed", () => {
    expect(overrides(BUILT_IN, margins)).toBeUndefined();
  });

  it("sends only what differs, with every margin once one differs", () => {
    expect(overrides({ ...BUILT_IN, min_units: 200 }, margins)).toEqual({ min_units: 200 });
    const two = [...margins, { group: "access_restricted", margin_bp: 200 }];
    expect(overrides(BUILT_IN, two)).toEqual({ critical_groups: two });
  });

  it("lists what the run recorded as changed, whatever the values look like", () => {
    const config = { ...BUILT_IN, min_units: 200, critical_groups: margins };
    expect(changed(config, [])).toBe("None");
    expect(changed(config, ["min_units"])).toBe("Fewest units: 200, not 100");
    expect(changed(config)).toBe("Fewest units: 200, not 100");
  });

  it("says what a value means, and that no cost limit means no cost check", () => {
    expect(meaning("mode", { ...BUILT_IN, mode: "no_worse", margin_bp: 100 })).toContain(
      "more than 1 point.",
    );
    expect(meaning("margin_bp", BUILT_IN)).toBe("Not used while the release has to be better.");
    expect(meaning("cost_budget_nano_per_answer", { ...BUILT_IN, cost_budget_nano_per_answer: 0 })).toContain(
      "will not run",
    );
    expect(written("cost_budget_nano_per_answer", BUILT_IN.cost_budget_nano_per_answer)).toBe("$0.0020");
  });
});
