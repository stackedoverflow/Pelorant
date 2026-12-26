import { describe, expect, test } from "vitest";
import type { Analytics } from "../../../contracts/api";
import { spent } from "./model";
import { chosen, DAY_MS, fit } from "./window";

const NOW = Date.parse("2026-12-26T12:00:00Z");
const probe = (days: [day: string, samples: number][]) =>
  ({
    points: days.map(([start, samples]) => ({ start, rows: [{ samples }] })),
  }) as unknown as Analytics;

describe("the period a chart covers", () => {
  test("starts at the first day with answers, by the hour when that is recent", () => {
    const window = fit(
      probe([
        ["2026-12-01T00:00:00Z", 0],
        ["2026-12-25T00:00:00Z", 4],
      ]),
      NOW,
    );
    expect(window).toEqual({ from: Date.parse("2026-12-25T00:00:00Z"), by: "hour", fitted: true });
  });

  test("goes by day when the answers go back further", () => {
    expect(fit(probe([["2026-12-10T00:00:00Z", 1]]), NOW).by).toBe("day");
  });

  test("is a month when nothing was ever answered", () => {
    expect(fit(probe([["2026-12-25T00:00:00Z", 0]]), NOW)).toEqual(chosen(30, NOW));
  });

  test("is by the hour for a day asked for, and by day for a week", () => {
    expect(chosen(1, NOW)).toEqual({ from: NOW - DAY_MS, by: "hour", fitted: false });
    expect(chosen(7, NOW).by).toBe("day");
  });
});

test("money is added up by call, the dearest first, and says when a figure is estimated", () => {
  const call = (job: string, cost_nano: number, usage_source = "provider") => ({
    job,
    cost_nano,
    input_tokens: 10,
    output_tokens: 2,
    usage_source,
  });
  const jobs = spent([
    { calls: [call("embed", 5), call("answer", 100)] },
    { calls: [call("answer", 50, "estimate")] },
  ]);
  expect(jobs).toEqual([
    { job: "answer", nano: 150, calls: 2, input: 20, output: 4, estimated: true },
    { job: "embed", nano: 5, calls: 1, input: 10, output: 2, estimated: false },
  ]);
});
