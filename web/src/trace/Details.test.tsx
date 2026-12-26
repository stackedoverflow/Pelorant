import type { ReactElement } from "react";
import { expect, it } from "vitest";
import type { TraceView } from "../../../contracts/api";
import type { TraceRecord } from "../lib/record";
import { Decisions, decided } from "./Details";

// The decisions of a record a real gateway wrote: access is checked before the first word and
// again at the end, and both checks usually say the same.
const recheck = (when: string) => ({
  code: "access_recheck",
  value: 0,
  reason: `${when}: 0 used passages out of reach`,
  result: "unchanged",
});
const record = {
  used: { release_display: "Release 1" },
  decisions: [
    { code: "release_chosen", stage: "release", reason: "the live release", result: "afd0ee39" },
    { code: "cache_miss", reason: "nothing is stored for it", result: "no_entry" },
    recheck("before the first token"),
    recheck("at the end"),
  ],
} as unknown as TraceRecord;

it("lists each decision once, under a key of its own", () => {
  const list = Decisions({ view: { release: null } as TraceView, record }) as ReactElement<{
    children: ReactElement[];
  }>;
  const keys = list.props.children.map((item) => item.key);
  expect(keys).toHaveLength(4);
  expect(new Set(keys).size).toBe(4);
});

it("says an untuned line was never a line, not that a score reached minus a hundred", () => {
  const said = decided(
    { code: "answer_or_refuse", reason: "", result: "answer", value: 889_000, line: -100_000_000 },
    "Release 1",
  );
  expect(said).toBe(
    "It answered: the best score was 0.889. Refusal threshold not tuned, so no score is too low.",
  );
});
