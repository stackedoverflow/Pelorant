import { against, count, interval, points } from "./format";
import { ALL, alarmFired, atLook, gatedKeys, LATENCY, notJudged, seriesName } from "./series";
import type { Interval, Report } from "./types";
import { checkName, releases } from "./words";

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
        ? `The whole 95% interval for the change is above zero: ${interval(primary?.lower ?? 0, primary?.upper ?? 0)} pt.`
        : `Quality held: the lower bound, ${points(primary?.lower ?? null)} pt, is inside the margin.`;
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
      .map((r) => [`The ${checkName(r.group ?? "").toLowerCase()} check failed.`]);
    for (const key of gatedKeys(report)) {
      const i = atLook(last, key);
      if (!i || !alarmFired(report, key)) continue;
      const bound = `Even the alarm's stricter upper bound, ${against(i.alarm_upper, i.line)} pt, is below the ${points(i.line)} line.`;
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

  const uncalibrated = `A judge no person has calibrated gave these scores, so they make no claim either way and can't promote ${release}.`;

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
    .flatMap((r): Part[] => [link(r.group ?? ""), ` has ${r.value} of the ${r.line} questions it needs. `]);

  const unrun = report.hard_checks
    .filter((c) => c.state === "not_run")
    .map((c) => `The ${checkName(c.check).toLowerCase()} check hasn't run. `);

  if (run.state === "running" || run.state === "queued") {
    return {
      kind: "running",
      tone: "hold",
      title: "Still running",
      why: [
        [`${count(decision.units)} of up to ${count(config.max_units)} units are in. Nothing is decided.`],
        [judged ? overall(primary) : uncalibrated],
      ],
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
    return r.group
      ? [
          link(key),
          ` could still have fallen past its ${points(i.line)} margin: the lower bound is ${against(i.lower, i.line)} pt.`,
        ]
      : [
          `The change is unclear: the 95% interval, ${against(i.lower, i.line)} to ${points(i.upper)} pt, reaches ${points(i.line)}.`,
        ];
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
