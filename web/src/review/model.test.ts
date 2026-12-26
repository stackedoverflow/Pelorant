import { describe, expect, it } from "vitest";
import { around } from "./model";

describe("a quote in its document", () => {
  const text = "Leave\nFirst line.\nBereavement leave is 3 days.\nLast line.\nEnd";

  it("gives the lines around it, and says where the document goes on", () => {
    expect(around(text, "3 days", 30)).toEqual({
      before: "Bereavement leave is ",
      quote: "3 days",
      after: ".\nLast line.\nEnd",
      cut: { start: true, end: false },
    });
  });

  it("shows the whole of a short document", () => {
    expect(around(text, "First line.")?.before).toBe("Leave\n");
    expect(around(text, "First line.")?.cut).toEqual({ start: false, end: false });
  });

  it("finds nothing rather than pointing at the wrong words", () => {
    expect(around(text, "4 days")).toBeNull();
    expect(around(text, "")).toBeNull();
  });
});
