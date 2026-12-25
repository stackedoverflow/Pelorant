/// <reference types="node" />
import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";
import type { RunRow } from "../../../contracts/api";
import type { Report } from "./types";
import { plain, runReason, verdict } from "./verdict";

const STATES = ["ready", "rejected", "rolled_back", "inconclusive", "running", "not_calibrated"];

describe("the reports list and the report", () => {
  it.each(STATES)("give the same reason for the %s example", (name) => {
    const report = JSON.parse(readFileSync(`fixtures/report/${name}.json`, "utf8")) as Report;
    const all = report.rows.find((r) => r.group === "all");
    const row = {
      state: name === "running" ? "running" : "complete",
      decision: report.decision?.decision ?? null,
      candidate: { release_id: "rel-13", number: 13 },
      units: report.decision?.units ?? 0,
      max_units: report.config?.max_units ?? null,
      lower: all?.lower ?? null,
      upper: all?.upper ?? null,
      reasons: report.decision?.reasons ?? [],
    } as unknown as RunRow;
    const said = verdict(report)
      .why.concat([verdict(report).next])
      .map(plain)
      .join(" ");
    // The list may name a group without its figure; every other word must be the report's.
    for (const sentence of runReason(row).split(/(?<=\.) (?=[A-Z])/))
      expect(said.replace(/ by [\d.]+ points?/g, "")).toContain(sentence);
  });
});
