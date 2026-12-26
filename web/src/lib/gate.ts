// The gate's settings: what each is when nobody changes it, and what a run changes.
import type { GateSettings } from "../../../contracts/api";
import { count, measure } from "./format";
import { groupName } from "./words";

/** contracts/eval-runs.md "Settings of the gate" and gate.md. */
export const BUILT_IN: Omit<GateSettings, "critical_groups"> = {
  mode: "improve",
  margin_bp: 500,
  min_units: 100,
  latency_budget_ms: 10_000,
  latency_margin_bp: 500,
  cost_budget_nano_per_answer: 2_000_000,
};
export const CRITICAL = ["unanswerable", "access_restricted"];
export const CRITICAL_MARGIN = 500;
export type Setting = keyof typeof BUILT_IN;

const points = (bp: number) => `${bp / 100} ${bp === 100 ? "point" : "points"}`;

/** What a setting's value means for the run, in a sentence. */
export function meaning(key: Setting, g: Omit<GateSettings, "critical_groups">): string {
  switch (key) {
    case "mode":
      return g.mode === "improve"
        ? "Promote only if the whole 95% interval for the change in right answers is above zero."
        : `Promote if right answers can't have fallen by more than ${points(g.margin_bp)}.`;
    case "margin_bp":
      return g.mode === "improve"
        ? "Not used while the release has to be better."
        : `The most that right answers may fall: ${points(g.margin_bp)}.`;
    case "min_units":
      return `No promotion before ${count(g.min_units)} units are in. Questions that share a source are one unit.`;
    case "latency_budget_ms":
      return `An answer that takes longer than ${measure(g.latency_budget_ms, "ms")} is late.`;
    case "latency_margin_bp":
      return `The new release may have at most ${points(g.latency_margin_bp)} more late answers than the live one.`;
    case "cost_budget_nano_per_answer":
      return g.cost_budget_nano_per_answer === 0
        ? "No cost limit, so the cost check will not run."
        : `An answer of the new release may cost ${measure(g.cost_budget_nano_per_answer, "nano_usd")} on average, or the run fails.`;
  }
}

export const written = (key: Setting, value: string | number) =>
  key === "mode"
    ? value === "improve"
      ? "Better"
      : "No worse"
    : key === "min_units"
      ? count(Number(value))
      : key === "latency_budget_ms"
        ? measure(Number(value), "ms")
        : key === "cost_budget_nano_per_answer"
          ? measure(Number(value), "nano_usd")
          : points(Number(value));

/** Only what differs is sent, so a run records as built in what nobody chose. */
export function overrides(
  chosen: Omit<GateSettings, "critical_groups">,
  margins: GateSettings["critical_groups"],
): Partial<GateSettings> | undefined {
  const out: Partial<GateSettings> = Object.fromEntries(
    (Object.keys(BUILT_IN) as Setting[]).filter((k) => chosen[k] !== BUILT_IN[k]).map((k) => [k, chosen[k]]),
  );
  if (margins.some((m) => m.margin_bp !== CRITICAL_MARGIN)) out.critical_groups = margins;
  return Object.keys(out).length ? out : undefined;
}

/** What a locked run changed, in words. A run from before the cost check never chose a cost limit. */
export function changed(config: GateSettings & { hard_checks?: string[] }, recorded?: string[]): string {
  // The run says which settings weren't built in. Older runs don't, so theirs are worked out.
  const keys = (Object.keys(BUILT_IN) as Setting[]).filter((k) =>
    recorded
      ? recorded.includes(k)
      : config[k] !== BUILT_IN[k] &&
        (k !== "cost_budget_nano_per_answer" || config.hard_checks?.includes("cost_budget")),
  );
  const out = keys.map((k) => `${NAMES[k]}: ${written(k, config[k])}, not ${written(k, BUILT_IN[k])}`);
  for (const g of config.critical_groups)
    if (recorded ? recorded.includes("critical_groups") : g.margin_bp !== CRITICAL_MARGIN)
      out.push(`${groupName(g.group)} margin: ${points(g.margin_bp)}, not ${points(CRITICAL_MARGIN)}`);
  return out.join("; ") || "None";
}

const NAMES: Record<Setting, string> = {
  mode: "The new release must be",
  margin_bp: "Margin",
  min_units: "Fewest units",
  latency_budget_ms: "Time budget",
  latency_margin_bp: "Late answers margin",
  cost_budget_nano_per_answer: "Cost limit per answer",
};
