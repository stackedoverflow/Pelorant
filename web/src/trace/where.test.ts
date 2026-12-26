import { describe, expect, it } from "vitest";
import { where } from "./model";

const title = "Salary offer and grading guidance";

describe("what tells two passages of one document apart", () => {
  it("takes the heading the passage starts with, and its page", () => {
    const shown = { title, context: title, text: "Apprentice pay\n\nApprentices start at 65 percent." };
    expect(where(shown, 2)).toBe("Apprentice pay, p. 2");
  });

  it("prefers the headings the parser filed it under", () => {
    const shown = { title, context: `${title} > Grades > Ranges`, text: "Grade 1 starts at the minimum." };
    expect(where(shown, null)).toBe("Grades › Ranges");
  });

  it("never takes a sentence, a table row or the document's own title for a heading", () => {
    const running = { title, context: title, text: "Apprentices start at 65 percent.\nThey rise to 80." };
    expect(where(running, 3)).toBe("p. 3");
    expect(where({ title, context: title, text: `${title}\n\nIntroduction` }, 1)).toBe("p. 1");
  });

  it("says nothing about a passage that is gone", () => {
    expect(where(undefined, undefined)).toBe("");
  });
});
