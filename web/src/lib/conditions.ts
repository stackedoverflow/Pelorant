import { against, count, points } from "./format";
import { ALL, LATENCY, seriesName } from "./series";
import type { Reason, Report } from "./types";
import { checkName } from "./words";

export interface Condition {
  id: string;
  kind: "promote" | "alarm" | "run";
  /** The series this condition is about, to link it to the plot. */
  series: string | null;
  statement: string;
  value: string;
  line: string;
  word: string;
  tone: "good" | "bad" | "quiet";
}

export function condition(reason: Reason, report: Report): Condition {
  const { code, met, group } = reason;
  const number = typeof reason.value === "number" ? reason.value : null;
  const line = reason.line ?? null;
  const name = group && code !== "hard_check" ? seriesName(group, report) : "";
  const bound = number === null ? "Not measured" : line === null ? points(number) : against(number, line);
  const base = { id: `${code}:${group ?? ""}`, series: null as string | null };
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
    word: met ? "Met" : "Not met",
    tone: met ? "good" : "bad",
  });
  const alarm = (what: string, series: string): Condition => ({
    ...base,
    kind: "alarm",
    series,
    statement: what,
    value: bound,
    line: line === null ? "" : `below ${points(line)}`,
    word: met ? "Fired" : "Quiet",
    tone: met ? "bad" : "quiet",
  });
  const units = number === null ? "Not measured" : count(number);
  const floor = line === null ? "" : `at least ${count(line)}`;

  switch (code) {
    case "primary_above_line":
      return needed(
        "All questions: lower bound above its line",
        bound,
        line === null ? "" : `above ${points(line)}`,
        ALL,
      );
    case "group_above_line":
      return needed(
        `${name}: lower bound within margin`,
        bound,
        line === null ? "" : `above ${points(line)}`,
        group,
      );
    case "group_size":
      return needed(`${name}: enough questions`, units, floor, group);
    case "min_units":
      return needed("Enough independent units", units, floor);
    case "hard_check": {
      const state = reason.value === "pass" ? "Passed" : reason.value === "fail" ? "Failed" : "Not run";
      return needed(`${checkName(group ?? "")} check`, state, "must pass");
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
        statement: "Sample limit reached",
        value: units,
        line: line === null ? "" : `of ${count(line)}`,
        word: met ? "Reached" : "Not reached",
        tone: "quiet",
      };
    default:
      return needed(code, String(reason.value ?? "Not measured"), "");
  }
}
