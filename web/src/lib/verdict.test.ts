import { describe, expect, it } from "vitest";
import inconclusive from "../../fixtures/report/inconclusive.json";
import notCalibrated from "../../fixtures/report/not_calibrated.json";
import ready from "../../fixtures/report/ready.json";
import rejected from "../../fixtures/report/rejected.json";
import rolledBack from "../../fixtures/report/rolled_back.json";
import running from "../../fixtures/report/running.json";
import stopped from "../../fixtures/report/stopped.json";
import { condition } from "./conditions";
import { against, points } from "./format";
import { plotRows, standingWord } from "./series";
import type { Report } from "./types";
import { plain, verdict } from "./verdict";
import { changeName, lostKey, releases } from "./words";

const load = (value: unknown) => structuredClone(value) as Report;
const STATES = {
  ready: [load(ready), "Ready to promote"],
  rejected: [load(rejected), "Rejected"],
  rolled_back: [load(rolledBack), "Rolled back"],
  inconclusive: [load(inconclusive), "Inconclusive"],
  running: [load(running), "Still running"],
  not_calibrated: [load(notCalibrated), "Inconclusive"],
  stopped: [load(stopped), "Stopped early"],
} as const;

/** Every way a number in the record may legitimately be written. */
function written(report: Report): Set<string> {
  const out = new Set<string>(["95"]);
  const visit = (value: unknown) => {
    if (typeof value === "number") {
      for (const digits of [0, 1, 2, 3, 4]) out.add((Math.abs(value) * 100).toFixed(digits));
      out.add(String(value));
      out.add(value.toLocaleString("en-GB"));
    } else if (typeof value === "string") {
      for (const n of value.match(/\d+/g) ?? []) out.add(n);
    } else if (value && typeof value === "object") Object.values(value).forEach(visit);
  };
  visit(report);
  // Two differences the sentences state: a bound's distance from its line, and the units left.
  for (const i of report.decision?.looks.at(-1)?.intervals ?? []) visit(i.lower - i.line);
  const left = (report.config?.max_units ?? 0) - (report.decision?.units ?? 0);
  out.add(left.toLocaleString("en-GB"));
  return out;
}

const sentences = (report: Report) => {
  const v = verdict(report);
  return [...v.why, v.next].map(plain).join(" ");
};

describe.each(Object.entries(STATES))("%s", (_, [report, title]) => {
  it("has its own title", () => {
    expect(verdict(report).title).toBe(title);
  });

  it("says nothing the record doesn't hold", () => {
    const known = written(report);
    for (const n of sentences(report).match(/\d[\d,]*(\.\d+)?/g) ?? []) {
      expect(known, `${n} in "${sentences(report)}"`).toContain(n.replace(/[,.]$/, ""));
    }
    expect(sentences(report)).not.toMatch(/undefined|NaN|null/);
  });

  it("only claims success for a promotion", () => {
    if (report.decision?.decision === "promote") return;
    expect(sentences(report)).not.toMatch(/improved|rules out|ready|passed/i);
    expect(verdict(report).tone).not.toBe("pass");
  });

  it("puts every reason in plain words", () => {
    for (const reason of report.decision?.reasons ?? []) {
      const c = condition(reason, report);
      expect(c.statement).not.toMatch(/_/);
      expect(c.word).toBeTruthy();
    }
  });
});

describe("claims", () => {
  it("names the alarm bound that decided a rejection", () => {
    expect(sentences(STATES.rejected[0])).toContain("alarm's stricter upper bound, −5.1 pt");
    expect(sentences(STATES.rejected[0])).toContain("doesn't offset");
  });

  it("blames slowness, not quality, for the latency rollback", () => {
    expect(sentences(STATES.rolled_back[0])).toContain("Too many answers were slow");
    expect(sentences(STATES.rolled_back[0])).not.toContain("got worse");
  });

  it("says when the units still needed exceed what the run allows", () => {
    expect(sentences(STATES.inconclusive[0])).toContain("This run allows no more.");
    expect(sentences(STATES.running[0])).toContain("only 980 more");
  });

  it("does not leave an uncleared group unmentioned in a rejection", () => {
    expect(sentences(STATES.rejected[0])).toContain("No access is also not shown to be inside the margin.");
  });

  it("says which hard check is still to run", () => {
    expect(sentences(STATES.running[0])).toContain("The check that keeps organisations apart hasn't run.");
  });

  it("states why a run stopped and why a judge can't promote", () => {
    expect(sentences(STATES.stopped[0])).toContain("spending limit");
    expect(sentences(STATES.not_calibrated[0])).toContain("no person has calibrated");
  });

  it("does not rule out a fall where the margin was not cleared", () => {
    const report = load(ready);
    const reason = report.decision?.reasons.find((r) => r.code === "group_above_line");
    if (reason) reason.met = false;
    if (report.decision) report.decision.decision = "hold";
    expect(sentences(report)).toContain("could still have fallen");
    expect(sentences(report)).not.toContain("rules out");
  });

  it("reports a missing decision as not measured", () => {
    expect(verdict({ ...load(ready), decision: null }).title).toBe("Not measured");
  });

  it("puts a failed hard check first, even with no looks", () => {
    const report = load(rejected);
    if (!report.decision) throw new Error("fixture has a decision");
    report.decision.looks = [];
    report.decision.reasons = [
      { code: "hard_check", met: false, value: "fail", line: null, group: "isolation" },
    ];
    expect(verdict(report).why.map(plain).join(" ")).toBe("The check that keeps organisations apart failed.");
  });
});

describe("wording", () => {
  it("links group names to the rows they are about", () => {
    const parts = verdict(load(ready)).why.flat();
    expect(parts.filter((p) => typeof p !== "string").map((p) => p.series)).toEqual(
      ["unanswerable", "access_restricted", "latency"].slice(0, 2),
    );
  });

  it("calls releases by their numbers, never candidate or live", () => {
    for (const [report] of Object.values(STATES)) {
      expect(sentences(report)).not.toMatch(/candidate|\blive\b|v13/i);
    }
    expect(releases(load(ready)).next).toBe("release 13");
  });

  it("makes no claim from an uncalibrated judge", () => {
    const report = STATES.not_calibrated[0];
    expect(sentences(report)).not.toMatch(/95%|fall|rose/);
    for (const reason of report.decision?.reasons ?? []) {
      if (reason.code.endsWith("above_line")) expect(condition(reason, report).word).toBe("Not judged");
    }
  });

  it("tells the two kinds of refusal failure apart", () => {
    expect(lostKey({ lost_at: "refusal", should_refuse: true })).toBe("answered");
    expect(lostKey({ lost_at: "refusal", should_refuse: false })).toBe("declined");
  });
});

const words = (report: Report) => (report.decision?.reasons ?? []).map((r) => condition(r, report));

describe("truth", () => {
  it("never states an uncalibrated judge's marks as facts", () => {
    for (const change of ["introduced", "still_failing", "fixed", "still_right"] as const) {
      expect(changeName(change, false)).not.toMatch(/fixed|broke|still right$/i);
      expect(changeName(change, false)).toMatch(/^Marked/);
    }
    const judged = words(STATES.not_calibrated[0]).filter((c) => /got worse|lower bound/.test(c.statement));
    expect(judged.map((c) => c.word)).toEqual(judged.map(() => "Not judged"));
  });

  it("says nothing has failed while a run is still running", () => {
    const report = STATES.running[0];
    const unmet = words(report).filter((c) => c.kind === "promote" && c.word !== "Met");
    expect(unmet.length).toBeGreaterThan(0);
    for (const c of unmet) expect([c.word, c.tone]).toEqual(["Not yet", "wait"]);
    expect(plotRows(report).gated.map(standingWord)).toContain("Not cleared yet");
  });

  it("keeps red for a finished run's failure", () => {
    expect(words(STATES.rejected[0]).map((c) => c.tone)).toContain("bad");
    expect(words(STATES.stopped[0]).map((c) => c.tone)).not.toContain("bad");
    expect(plotRows(STATES.stopped[0]).gated.map(standingWord)).toContain("Not cleared");
  });

  it("finds the closest call even when it is the main score", () => {
    const report = load(ready);
    const main = report.decision?.looks.at(-1)?.intervals.find((i) => i.series === "primary");
    if (!main) throw new Error("fixture has a primary interval");
    main.lower = 0.001;
    const next = plain(verdict(report).next);
    expect(next).toContain("The closest call was all questions");
    expect(next).toContain("0.1 points above zero");
    expect(next).not.toContain("0.0 margin");
  });

  it("counts every compared question once, from the record", () => {
    for (const [report] of Object.values(STATES)) {
      const total = Object.values(report.questions_changed).reduce((a, b) => a + b, 0);
      expect(total).toBe(report.rows.find((r) => r.group === "all")?.questions);
    }
  });
});

describe("numbers", () => {
  it("uses a real minus sign and leaves zero unsigned", () => {
    expect(points(-0.15)).toBe("−15.0");
    expect(points(0.058)).toBe("+5.8");
    expect(points(0)).toBe("0.0");
    expect(points(-0.0001)).toBe("0.0");
    expect(points(null)).toBe("Not measured");
  });

  it("never rounds a bound onto the line it is judged against", () => {
    expect(against(-0.0501, -0.05)).toBe("−5.01");
    expect(against(-0.04999, -0.05)).toBe("−4.999");
    expect(against(0.0002, 0)).toBe("+0.02");
    expect(against(-0.05, -0.05)).toBe("−5.0");
  });
});
