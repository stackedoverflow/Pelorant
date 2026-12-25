import type { RunRow } from "../../../contracts/api";
import { against, count, interval, points } from "./format";
import { ALL, alarmFired, atLook, gatedKeys, LATENCY, notJudged, seriesName } from "./series";
import type { Interval, Report } from "./types";
import { checkName, groupName, releases } from "./words";

export type Kind =
  "ready" | "rejected" | "rolled_back" | "inconclusive" | "running" | "stopped" | "hold" | "none";

/** A sentence is plain text with some names that open the row they are about. */
export type Part = string | { series: string; text: string };

export interface Verdict {
  kind: Kind;
  tone: "pass" | "hold" | "fail";
  title: string;
  /** Why, in at most two short paragraphs. */
  why: Part[][];
  /** What would change it. */
  next: Part[];
}

export const plain = (parts: Part[]) => parts.map((p) => (typeof p === "string" ? p : p.text)).join("");

const list = (items: Part[]): Part[] =>
  items.flatMap((item, i) => (i === 0 ? [item] : [i === items.length - 1 ? " and " : ", ", item]));

const pts = (value: number) =>
  `${points(Math.abs(value)).replace("+", "")} ${Math.abs(value) === 0.01 ? "point" : "points"}`;

/** A distance that never rounds to nothing. */
const gap = (i: Interval) => {
  const text = against(i.lower - i.line, 0).replace("+", "");
  return `${text} ${Number(text) === 1 ? "point" : "points"}`;
};

// The sentences the report and the reports list share, so they can't disagree.
const checkFailed = (group: string) => `The ${checkName(group).toLowerCase()} check failed.`;
const alarmBound = (upper: number, line: number) =>
  `Even the alarm's stricter upper bound, ${against(upper, line)} pt, is below the ${points(line)} line.`;
const gainShown = (lower: number, upper: number) =>
  `The whole 95% interval for the change is above zero: ${interval(lower, upper)} pt.`;
const held = (lower: number | null) =>
  `Quality held: the lower bound, ${points(lower)} pt, is inside the margin.`;
const couldFall = (lower: number, line: number) =>
  ` could still have fallen past its ${points(line)} margin: the lower bound is ${against(lower, line)} pt.`;
const unclearChange = (lower: number, upper: number, line: number) =>
  `The change is unclear: the 95% interval, ${against(lower, line)} to ${points(upper)} pt, reaches ${points(line)}.`;
const notCalibrated = (release: string) =>
  `A judge no person has calibrated gave these scores, so they make no claim either way and can't promote ${release}.`;
const tooSmall = (value: unknown, line: unknown) => ` has ${value} of the ${line} questions it needs.`;
const notRun = (check: string) => `The ${checkName(check).toLowerCase()} check hasn't run.`;
const unitsIn = (units: number, max: number | null) =>
  `${count(units)}${max === null ? "" : ` of up to ${count(max)}`} units are in. Nothing is decided.`;

/** One run's main reason from its row alone, in the report's words. */
export function runReason(run: RunRow): string {
  if (run.state === "queued") return "No results yet.";
  if (run.state === "running") return unitsIn(run.units, run.max_units);
  if (run.state === "incomplete")
    return `The run stopped at ${count(run.units)}${run.max_units === null ? "" : ` of up to ${count(run.max_units)}`} units.`;
  if (run.state === "failed") return "The run ended before it could decide.";
  const open = run.reasons.filter((r) => !r.met);
  const release = run.candidate ? `release ${run.candidate.number}` : "the new release";

  if (run.decision === "roll_back") {
    const check = run.reasons.find((r) => r.code === "hard_check" && r.value === "fail");
    if (check) return checkFailed(check.group ?? "");
    const alarm = run.reasons.find((r) => r.met && r.code.startsWith("alarm_"));
    if (alarm && typeof alarm.value === "number" && typeof alarm.line === "number") {
      const what =
        alarm.code === "alarm_latency"
          ? "Too many answers were slow."
          : alarm.code === "alarm_primary"
            ? "Quality fell overall."
            : `${groupName(alarm.group ?? "")} got worse.`;
      return `${what} ${alarmBound(alarm.value, alarm.line)}`;
    }
  }
  if (run.decision === "promote" && run.lower !== null && run.upper !== null)
    return run.lower > 0 ? gainShown(run.lower, run.upper) : held(run.lower);
  if (open.some((r) => r.code === "metric_calibrated")) return notCalibrated(release);

  const unclear = open.find((r) => r.code === "primary_above_line" || r.code === "group_above_line");
  if (unclear && typeof unclear.value === "number" && typeof unclear.line === "number") {
    if (unclear.group) return `${groupName(unclear.group)}${couldFall(unclear.value, unclear.line)}`;
    if (run.upper !== null) return unclearChange(unclear.value, run.upper, unclear.line);
  }
  const small = open.find((r) => r.code === "group_size");
  if (small) return `${groupName(small.group ?? "")}${tooSmall(small.value, small.line)}`;
  const unrun = open.find((r) => r.code === "hard_check");
  if (unrun) return notRun(unrun.group ?? "");
  return "No reason was recorded.";
}

/** Every sentence here is assembled from the record. None claims more than a bound supports. */
export function verdict(report: Report): Verdict {
  const { decision, config, run } = report;
  if (!decision || !config) {
    return {
      kind: "none",
      tone: "hold",
      title: "Not measured",
      why: [["There is no gate decision for this run yet."]],
      next: ["Run the release gate to get one."],
    };
  }
  const { live, next: release } = releases(report);
  const last = decision.looks.at(-1);
  const primary = atLook(last, ALL);
  const link = (series: string): Part => ({
    series,
    text: series === ALL ? "all questions" : seriesName(series, report),
  });
  const groups = gatedKeys(report).filter((k) => k !== ALL && k !== LATENCY);
  const reasons = decision.reasons;
  const judged = !notJudged(report);
  const open = reasons.filter(
    (r) => (r.code === "primary_above_line" || r.code === "group_above_line") && !r.met,
  );

  const overall = (i: Interval | undefined) =>
    !judged || i === undefined || i.mean === null
      ? ""
      : `All questions changed by ${points(i.mean)} pt, 95% interval ${interval(i.lower, i.upper)}.`;

  const more = () => {
    const needed = decision.units_needed;
    if (needed === undefined || !judged) return "";
    const left = config.max_units - decision.units;
    const about = `About ${count(needed)} more units would show the gain, if the mean and spread stay as they are`;
    if (needed <= left) return `${about}. `;
    return `${about}. This run allows ${left > 0 ? `only ${count(left)} more` : "no more"}. `;
  };

  if (decision.decision === "promote") {
    const gain =
      config.mode === "improve"
        ? gainShown(primary?.lower ?? 0, primary?.upper ?? 0)
        : held(primary?.lower ?? null);
    // Every bound that decides is compared with its own line, the main score included.
    const closest = [ALL, ...groups]
      .map((key) => ({ key, i: atLook(last, key) }))
      .filter((g): g is { key: string; i: Interval } => g.i !== undefined)
      .sort((a, b) => a.i.lower - a.i.line - (b.i.lower - b.i.line))[0];
    return {
      kind: "ready",
      tone: "pass",
      title: "Ready to promote",
      why: [
        [
          `${config.primary_metric === "answer.correct" ? "Right answers went up. " : "The score went up. "}${gain}`,
        ],
        groups.length
          ? ["The data rules out a fall past the margin in ", ...list(groups.map(link)), "."]
          : [],
      ],
      next: [
        ...(closest
          ? [
              "The closest call was ",
              link(closest.key),
              `: its lower bound, ${against(closest.i.lower, closest.i.line)} pt, is ${gap(closest.i)} ${
                closest.i.line === 0 ? "above zero" : `inside the ${points(closest.i.line)} margin`
              }. `,
            ]
          : []),
        "Only a hard check that fails later can now reverse this.",
      ],
    };
  }

  if (decision.decision === "roll_back") {
    const canary = decision.stage === "canary";
    const causes: Part[][] = reasons
      .filter((r) => r.code === "hard_check" && r.value === "fail")
      .map((r) => [checkFailed(r.group ?? "")]);
    for (const key of gatedKeys(report)) {
      const i = atLook(last, key);
      if (!i || !alarmFired(report, key)) continue;
      const bound = alarmBound(i.alarm_upper, i.line);
      if (key === LATENCY) {
        causes.push([
          "Too many answers were slow. The share ",
          { series: key, text: `answered within ${count(config.latency_budget_ms)} ms` },
          ` fell by ${pts(i.mean ?? 0)}. ${bound}`,
        ]);
      } else if (key === ALL) causes.push([`Quality fell overall. ${bound}`]);
      else causes.push([link(key), ` got worse by ${pts(i.mean ?? 0)}. ${bound}`]);
    }
    const unshown = open.filter((r) => r.group && !alarmFired(report, r.group));
    if (judged && unshown.length) {
      causes.push([
        ...list(unshown.map((r) => link(r.group ?? ""))),
        ` ${unshown.length === 1 ? "is" : "are"} also not shown to be inside the margin.`,
      ]);
    }
    // A gain elsewhere must not read as if it offsets the alarm.
    if (judged && primary && (primary.mean ?? 0) > 0 && !alarmFired(report, ALL)) {
      causes.push([`All questions rose by ${pts(primary.mean ?? 0)}. That doesn't offset it.`]);
    }
    return {
      kind: canary ? "rolled_back" : "rejected",
      tone: "fail",
      title: canary ? "Rolled back" : "Rejected",
      why: causes,
      next: [
        `Nothing in this run can: the decision is final, and the gate keeps ${live}. Fix the cause and test a new release.`,
      ],
    };
  }

  const uncalibrated = notCalibrated(release);

  if (run.state === "incomplete") {
    return {
      kind: "stopped",
      tone: "hold",
      title: "Stopped early",
      why: [
        [
          `The run stopped at ${count(decision.units)} of up to ${count(config.max_units)} units. ${run.incomplete_reason ?? "No reason was recorded."}`,
        ],
        [judged ? overall(primary) : uncalibrated],
      ],
      next: ["An incomplete run can't promote or roll back. Run it again to the end."],
    };
  }

  const sizes = reasons
    .filter((r) => r.code === "group_size" && !r.met)
    .flatMap((r): Part[] => [link(r.group ?? ""), `${tooSmall(r.value, r.line)} `]);

  const unrun = report.hard_checks.filter((c) => c.state === "not_run").map((c) => `${notRun(c.check)} `);

  if (run.state === "running" || run.state === "queued") {
    return {
      kind: "running",
      tone: "hold",
      title: "Still running",
      why: [[unitsIn(decision.units, config.max_units)], [judged ? overall(primary) : uncalibrated]],
      next: [
        ...(judged && open.length
          ? ["Still to clear: ", ...list(open.map((r) => link(r.group ?? ALL))), ". "]
          : []),
        ...sizes,
        ...unrun,
        more(),
      ],
    };
  }

  const unclear = open.map((r): Part[] => {
    const key = r.group ?? ALL;
    const i = atLook(last, key);
    if (!i) return [link(key), " is not measured."];
    return r.group ? [link(key), couldFall(i.lower, i.line)] : [unclearChange(i.lower, i.upper, i.line)];
  });
  const why = judged ? (unclear.length ? unclear : [[overall(primary)]]) : [[uncalibrated]];
  const remedy = judged
    ? more()
    : "Label a random share of this run's answers, or score them by code, in a new run. ";

  if (decision.decision === "inconclusive") {
    return {
      kind: "inconclusive",
      tone: "hold",
      title: "Inconclusive",
      why,
      next: [`${remedy}The run is over, so the gate keeps ${live}.`],
    };
  }
  return {
    kind: "hold",
    tone: "hold",
    title: "Hold",
    why,
    next: [`${remedy}The gate keeps ${live} until every condition is met.`],
  };
}
