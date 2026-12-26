// What the gate will ask of this run. Every setting is shown with what it means, and marked when it
// differs from the built-in value.
import type { GateSettings, NewRun } from "../../../contracts/api";
import { BUILT_IN, CRITICAL_MARGIN, meaning, type Setting, written } from "../lib/gate";
import { groupName } from "../lib/words";

type Values = Omit<GateSettings, "critical_groups">;

interface Props {
  kind: NewRun["kind"];
  values: Values;
  margins: GateSettings["critical_groups"];
  onValue: (key: Setting, value: string | number) => void;
  onMargin: (group: string, margin_bp: number) => void;
}

/** A field is typed in the unit people think in, and kept in the unit the record uses. */
const UNITS: Record<Exclude<Setting, "mode">, { label: string; per: number; min: number; step: number }> = {
  margin_bp: { label: "Margin, points", per: 100, min: 0, step: 0.5 },
  min_units: { label: "Fewest units", per: 1, min: 100, step: 1 },
  latency_budget_ms: { label: "Time budget, seconds", per: 1000, min: 1, step: 1 },
  latency_margin_bp: { label: "Late answers margin, points", per: 100, min: 0, step: 0.5 },
  cost_budget_nano_per_answer: { label: "Cost limit per answer, dollars", per: 1e9, min: 0, step: 0.001 },
};
const DECIDES: Setting[] = ["mode", "margin_bp", "min_units", "latency_margin_bp"];

function Changed({ from }: { from: string }) {
  return <strong className="changed">Changed from {from}</strong>;
}

export function Gate({ kind, values, margins, onValue, onMargin }: Props) {
  // A run of one release decides nothing, so only what it is measured against applies.
  const keys = (["mode", ...Object.keys(UNITS)] as Setting[]).filter(
    (k) => kind === "comparison" || !DECIDES.includes(k),
  );
  return (
    <fieldset className="gate">
      <legend>{kind === "comparison" ? "What the gate will ask" : "What the run is measured against"}</legend>
      {keys.map((key) => {
        const changed = values[key] !== BUILT_IN[key];
        const unit = key === "mode" ? null : UNITS[key];
        return (
          <div key={key} className="gate-row" data-changed={changed || undefined}>
            <label htmlFor={`gate-${key}`}>{unit?.label ?? "The new release must be"}</label>
            {unit === null ? (
              <select id={`gate-${key}`} value={values.mode} onChange={(e) => onValue(key, e.target.value)}>
                <option value="improve">Better</option>
                <option value="no_worse">No worse</option>
              </select>
            ) : (
              <input
                id={`gate-${key}`}
                type="number"
                min={unit.min}
                step={unit.step}
                required
                value={(values[key] as number) / unit.per}
                onChange={(e) => onValue(key, Math.round(Number(e.target.value) * unit.per))}
              />
            )}
            <span>
              {meaning(key, values)}
              {changed && <Changed from={written(key, BUILT_IN[key])} />}
            </span>
          </div>
        );
      })}
      {kind === "comparison" &&
        margins.map((m) => (
          <div key={m.group} className="gate-row" data-changed={m.margin_bp !== CRITICAL_MARGIN || undefined}>
            <label htmlFor={`gate-${m.group}`}>{groupName(m.group)} margin, points</label>
            <input
              id={`gate-${m.group}`}
              type="number"
              min={0}
              step={0.5}
              value={m.margin_bp / 100}
              onChange={(e) => onMargin(m.group, Math.round(Number(e.target.value) * 100))}
            />
            <span>
              A critical group. If its right answers fall by more than {m.margin_bp / 100} points, the release
              is held back.
              {m.margin_bp !== CRITICAL_MARGIN && <Changed from={`${CRITICAL_MARGIN / 100} points`} />}
            </span>
          </div>
        ))}
      <p className="sub">
        Hard checks can't be changed: one organisation's text never reaches another, deleted content stays
        gone, and every source shown was in the prompt.
      </p>
    </fieldset>
  );
}
