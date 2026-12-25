import { against, count, interval, points } from "./format";
import { ALL, alarmFired, atLook, gatedKeys, LATENCY } from "./series";
import type { Interval, Report } from "./types";
import { checkName } from "./words";

export type Kind =
  "ready" | "rejected" | "rolled_back" | "inconclusive" | "running" | "stopped" | "hold" | "none";

export interface Verdict {
  kind: Kind;
  tone: "pass" | "hold" | "fail";
  title: string;
  /** Why, in at most two sentences. */
  why: string;
  /** What would change the result. */
  next: string;
}

const list = (items: string[]) =>
  items.length < 2 ? (items[0] ?? "") : `${items.slice(0, -1).join(", ")} and ${items.at(-1)}`;

const pt = (value: number) =>
  `${points(Math.abs(value)).replace("+", "")} ${Math.abs(value) === 0.01 ? "point" : "points"}`;

/** Every sentence here is assembled from the record. None claims more than a bound supports. */
export function verdict(report: Report): Verdict {
  const { decision, config, run, rows, names } = report;
  if (!decision || !config) {
    return {
      kind: "none",
      tone: "hold",
      title: "Not measured",
      why: "There is no gate decision for this run yet.",
      next: "Run the release gate to get one.",
    };
  }
  const last = decision.looks.at(-1);
  const primary = atLook(last, ALL);
  const live = names.live ? `release ${names.live}` : "the live release";
  const nameOf = (key: string) => rows.find((r) => r.group === key)?.label ?? key;
  const gatedGroups = gatedKeys(report).filter((k) => k !== ALL && k !== LATENCY);
  const reasons = decision.reasons;
  const failedChecks = reasons.filter((r) => r.code === "hard_check" && r.value === "fail");
  const uncalibrated = reasons.some((r) => r.code === "metric_calibrated" && !r.met);

  const overall = (i: Interval | undefined) =>
    i?.mean === null || i === undefined
      ? "The overall change is not measured."
      : `All questions changed by ${points(i.mean)} pt, 95% interval ${interval(i.lower, i.upper)}.`;

  /** Critical groups and the primary metric that haven't met their promotion condition. */
  const open = reasons.filter(
    (r) => (r.code === "primary_above_line" || r.code === "group_above_line") && !r.met,
  );
  const short = reasons.filter((r) => r.code === "group_size" && !r.met);
  const openNames = open.map((r) => (r.group ? nameOf(r.group) : "all questions"));

  const more = () => {
    const needed = decision.units_needed;
    if (needed === undefined) return "";
    const left = config.max_units - decision.units;
    const about = `About ${count(needed)} more units would show the gain, if the mean and spread stay as they are`;
    return needed > left
      ? `${about}. This run allows ${left > 0 ? `only ${count(left)} more` : "no more"}.`
      : `${about}.`;
  };

  if (decision.decision === "promote") {
    const gain =
      config.mode === "improve"
        ? `Right answers improved: the whole 95% interval is above zero, at ${interval(primary?.lower ?? 0, primary?.upper ?? 0)} pt.`
        : `Overall quality held: the lower bound, ${points(primary?.lower ?? null)} pt, is inside the margin.`;
    const margins = gatedGroups.length
      ? ` The data rules out a fall past the margin in ${list(gatedGroups.map(nameOf))}.`
      : "";
    const closest = gatedGroups
      .map((key) => ({ key, i: atLook(last, key) }))
      .filter((g): g is { key: string; i: Interval } => g.i !== undefined)
      .sort((a, b) => a.i.lower - a.i.line - (b.i.lower - b.i.line))[0];
    return {
      kind: "ready",
      tone: "pass",
      title: "Ready to promote",
      why: `${config.primary_metric === "answer.correct" ? gain : gain.replace("Right answers", "The score")}${margins}`,
      next: closest
        ? `Closest call: ${nameOf(closest.key)}, whose lower bound of ${against(closest.i.lower, closest.i.line)} pt is ${pt(closest.i.lower - closest.i.line)} inside its ${points(closest.i.line)} margin.`
        : "This decision is final for this run.",
    };
  }

  if (decision.decision === "roll_back") {
    const canary = decision.stage === "canary";
    const causes: string[] = failedChecks.map(
      (r) => `The ${checkName(r.group ?? "").toLowerCase()} check failed.`,
    );
    for (const key of gatedKeys(report)) {
      const i = atLook(last, key);
      if (!i || !alarmFired(report, key)) continue;
      const bound = `even the alarm's stricter upper bound, ${against(i.alarm_upper, i.line)} pt, is below the ${points(i.line)} line`;
      if (key === LATENCY) {
        causes.push(
          `Too many answers were slow: the share within ${count(config.latency_budget_ms)} ms fell by ${pt(i.mean ?? 0)}, and ${bound}.`,
        );
      } else if (key === ALL) causes.push(`Quality fell overall: ${bound}.`);
      else causes.push(`${nameOf(key)} got worse by ${pt(i.mean ?? 0)}: ${bound}.`);
    }
    // A gain elsewhere must not read as if it offsets the alarm.
    const gain = primary && (primary.mean ?? 0) > 0 && !alarmFired(report, ALL);
    return {
      kind: canary ? "rolled_back" : "rejected",
      tone: "fail",
      title: canary ? "Rolled back" : "Rejected",
      why: `${causes.join(" ")}${gain ? ` The average rose by ${pt(primary.mean ?? 0)}, but that doesn't offset it.` : ""}`,
      next: `The decision is final for this run, and the gate keeps ${live}. A new release needs a new run.`,
    };
  }

  if (run.state === "incomplete") {
    return {
      kind: "stopped",
      tone: "hold",
      title: "Stopped early",
      why: `The run stopped at ${count(decision.units)} of up to ${count(config.max_units)} units. ${run.incomplete_reason ?? "No reason was recorded."} An incomplete run can't promote or roll back.`,
      next: `Run it again to the end. ${overall(primary)}`,
    };
  }

  if (run.state === "running" || run.state === "queued") {
    const sizes = short.map(
      (r) => `${nameOf(r.group ?? "")} has ${r.value} of the ${r.line} questions it needs. `,
    );
    return {
      kind: "running",
      tone: "hold",
      title: "Still running",
      why: `${count(decision.units)} of up to ${count(config.max_units)} units are in, and nothing is decided. ${overall(primary)}`,
      next: `${openNames.length ? `Not yet cleared: ${list(openNames)}. ` : ""}${sizes.join("")}${more()}`,
    };
  }

  const judged = uncalibrated
    ? "The scores come from a judge no person has calibrated on this run, so they can't promote a release. "
    : "";
  const unclear = open.map((r) => {
    const key = r.group ?? ALL;
    const i = atLook(last, key);
    if (!i) return `${nameOf(key)} is not measured.`;
    return r.group
      ? `${nameOf(key)} could still have fallen past its ${points(i.line)} margin: the lower bound is ${against(i.lower, i.line)} pt.`
      : `The change is unclear: the 95% interval, ${against(i.lower, i.line)} to ${points(i.upper)} pt, reaches ${points(i.line)}.`;
  });
  if (decision.decision === "inconclusive") {
    return {
      kind: "inconclusive",
      tone: "hold",
      title: "Inconclusive",
      why: `${judged}${unclear.join(" ") || overall(primary)}`,
      next: [
        `The run reached its limit, so ${live} stays live.`,
        uncalibrated ? "Label a random share of this run's answers, or score it by code." : more(),
      ].join(" "),
    };
  }
  return {
    kind: "hold",
    tone: "hold",
    title: "Hold",
    why: `${judged}${unclear.join(" ") || "Not every promotion condition is met."}`,
    next: more() || `The gate keeps ${live} until every condition is met.`,
  };
}
