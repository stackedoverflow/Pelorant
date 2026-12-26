import { describe, expect, it } from "vitest";
import { around, blocks } from "./model";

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

describe("a quoted table row", () => {
  const rows = Array.from({ length: 60 }, (_, n) => `Reason ${n} | ${n} days`);
  const text = ["Leave", "", "Reason | Paid days", ...rows, "", "After | bars"].join("\n");

  it("is found although the parser drops the bars at its ends", () => {
    expect(around(text, "| Reason 3 | 3 days |")?.quote).toBe("Reason 3 | 3 days");
    expect(around(text, "|Reason 3|3 days|")?.quote).toBe("Reason 3 | 3 days");
    expect(around(text, "| Reason 3 | 4 days |")).toBeNull();
  });

  it("keeps the names of the columns however far up they are, and marks one row", () => {
    const found = around(text, "| Reason 50 | 50 days |", 100);
    const [table] = blocks(found as NonNullable<typeof found>);
    if (table?.kind !== "table") throw new Error("not a table");
    expect(table.rows[0]).toEqual({ cells: ["Reason", "Paid days"], marked: false });
    expect(table.rows.filter((r) => r.marked)).toEqual([{ cells: ["Reason 50", "50 days"], marked: true }]);
  });

  it("marks words in a paragraph, and only there", () => {
    const found = around("One.\n\nTwo three four.\n\nFive.", "three");
    expect(blocks(found as NonNullable<typeof found>)).toEqual([
      { kind: "text", before: "One.", quote: "", after: "" },
      { kind: "text", before: "Two ", quote: "three", after: " four." },
      { kind: "text", before: "", quote: "", after: "Five." },
    ]);
  });

  it("keeps a quote whole when it runs over a blank line", () => {
    const found = around("One two.\n\nThree four.", "two.\n\nThree");
    expect(blocks(found as NonNullable<typeof found>)).toEqual([
      { kind: "text", before: "One ", quote: "two.\n\nThree", after: " four." },
    ]);
  });
});
