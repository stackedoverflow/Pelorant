import { describe, expect, it } from "vitest";
import notCalibrated from "../../fixtures/report/not_calibrated.json";
import ready from "../../fixtures/report/ready.json";
import rolledBack from "../../fixtures/report/rolled_back.json";
import { scaleFor } from "./scale";
import { plotRows, standing } from "./series";
import type { Report, Row } from "./types";

const report = ready as unknown as Report;
const judged = notCalibrated as unknown as Report;
const row = (over: Partial<Row>): Row => ({ ...(report.rows[3] as Row), ...over });

describe("rows", () => {
  it("pins critical groups and sorts worst first, too few last", () => {
    const { gated, context } = plotRows(report);
    expect(gated.map((r) => r.key)).toEqual(["all", "unanswerable", "access_restricted", "latency"]);
    const measured = context.filter((r) => !r.tooFew).map((r) => r.estimate ?? 0);
    expect(measured).toEqual([...measured].sort((a, b) => a - b));
    expect(context.at(-1)?.tooFew).toBe(true);
  });

  it("shows the alarm bound only where the alarm decided", () => {
    const { gated } = plotRows(rolledBack as unknown as Report);
    expect(gated.filter((r) => r.alarm !== null).map((r) => r.key)).toEqual(["latency"]);
    expect(gated.map(standing)).toContain("alarm");
  });

  it("never carries a final count into an earlier look", () => {
    const { gated, context } = plotRows(report, 1);
    expect(gated[0]?.estimate).toBe(report.decision?.looks[0]?.intervals[0]?.mean);
    expect(context.every((r) => r.questions === null && r.estimate === null && r.live === null)).toBe(true);
  });

  it.each([0, 1, 30])("handles %i rows", (n) => {
    const rows = Array.from({ length: n }, (_, i) => row({ group: `g${i}`, label: "x".repeat(60) }));
    const plotted = plotRows({ ...report, rows, decision: null, config: null });
    expect(plotted.context).toHaveLength(n);
  });
});

describe("scale", () => {
  it("keeps zero and holds an interval as wide as the scale", () => {
    const scale = scaleFor([-1, 1]);
    expect([scale.x(-1), scale.x(0), scale.x(1)]).toEqual([0, 50, 100]);
  });

  it("still works when every change is exactly zero", () => {
    const scale = scaleFor([0]);
    expect(scale.min).toBeLessThan(0);
    expect(scale.max).toBeGreaterThan(0);
    expect(scale.x(0)).toBeCloseTo(50);
  });

  it("is marked as not judged, never cleared, under an uncalibrated judge", () => {
    const rows = plotRows(judged);
    expect(rows.gated.filter((r) => r.key !== "latency").map(standing)).toEqual(Array(3).fill("not_judged"));
  });
});
