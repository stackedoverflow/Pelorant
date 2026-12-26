import { against, count, points } from "./format";
import { ALL, isRunning, LATENCY, notJudged, seriesName } from "./series";
import type { Reason, Report } from "./types";
import { checkPhrase } from "./words";

export interface Condition {
  id: string;
  kind: "promote" | "alarm" | "run";
  /** The series this condition is about, to link it to the plot. */
  series: string | null;
  statement: string;
  value: string;
  line: string;
  word: string;
  /** `wait` is not met in a run that hasn't finished: nothing has failed yet. */
  tone: "good" | "bad" | "wait" | "quiet";
}

export function condition(reason: Reason, report: Report): Condition {
  const { code, met, group } = reason;
  const number = typeof reason.value === "number" ? reason.value : null;
  const line = reason.line ?? null;
  const name = group && code !== "hard_check" ? seriesName(group, report) : "";
  const bound = number === null ? "Not measured" : line === null ? points(number) : against(number, line);
  const units = number === null ? "Not measured" : count(number);
  const floor = line === null ? "" : `at least ${count(line)}`;
  const above = line === null ? "" : `above ${points(line)}`;
  const base = { id: `${code}:${group ?? ""}` };
  const unfinished = report.run.state !== "complete";
  const failedCheck = code === "hard_check" && reason.value === "fail";
  const needed = (
    statement: string,
    value: string,
    limit: string,
    series: string | null = null,
  ): Condition => ({
    ...base,
    kind: "promote",
    series,
    statement,
    value,
    line: limit,
    word: met ? "Met" : isRunning(report) && !failedCheck ? "Not yet" : "Not met",
    tone: met ? "good" : unfinished && !failedCheck ? "wait" : "bad",
  });
  // A bound on an uncalibrated judge's scores is in the record, but it is neither met nor missed.
  const judgedBound = (statement: string, series: string): Condition => {
    const c = needed(statement, bound, above, series);
    return notJudged(report) ? { ...c, word: "Not judged", tone: "quiet" } : c;
  };
  const alarm = (statement: string, series: string): Condition => ({
    ...base,
    kind: "alarm",
    series,
    statement,
    value: bound,
    line: line === null ? "" : `below ${points(line)}`,
    // Silence from an uncalibrated judge's scores is no more a result than a pass would be.
    word: met ? "Fired" : series !== LATENCY && notJudged(report) ? "Not judged" : "Quiet",
    tone: met ? "bad" : "quiet",
  });

  switch (code) {
    case "primary_above_line":
      return judgedBound("All questions: lower bound above its line", ALL);
    case "group_above_line":
      return judgedBound(`${name}: lower bound within margin`, group ?? "");
    case "group_size":
      return needed(`${name}: enough questions`, units, floor, group);
    case "min_units":
      return needed("Enough units", units, floor);
    case "hard_check": {
      const state = reason.value === "pass" ? "Passed" : reason.value === "fail" ? "Failed" : "Not run";
      const phrase = checkPhrase(group ?? "");
      return needed(phrase.charAt(0).toUpperCase() + phrase.slice(1), state, "must pass");
    }
    case "metric_calibrated":
      return needed(
        "The score may decide",
        reason.value === "code" ? "Checked by code" : "Judge score",
        "code or calibrated",
      );
    case "questions_accepted":
      return needed("Every question accepted by a person", `${units} not accepted`, "none");
    case "run_complete":
      return needed("The run was not cut short", met ? "Not cut short" : "Incomplete", "");
    case "interval_consistent":
      return needed("The data fits the method", met ? "No interval crossed" : "An interval crossed", "");
    case "alarm_primary":
      return alarm("All questions got worse", ALL);
    case "alarm_group":
      return alarm(`${name} got worse`, group ?? "");
    case "alarm_latency":
      return alarm("Too many answers got slow", LATENCY);
    case "max_sample":
      return {
        ...base,
        kind: "run",
        series: null,
        statement: "The run used up its questions",
        value: units,
        line: line === null ? "" : `of ${count(line)}`,
        word: met ? "Yes" : "No",
        tone: "quiet",
      };
    default:
      return needed(code, String(reason.value ?? "Not measured"), "");
  }
}
