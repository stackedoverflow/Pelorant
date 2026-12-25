export interface Scale {
  min: number;
  max: number;
  ticks: number[];
  /** Position as a percentage of the width. */
  x: (value: number) => number;
}

const STEPS = [0.01, 0.02, 0.05, 0.1, 0.2, 0.25, 0.5];

export function scale(min: number, max: number, ticks: number[]): Scale {
  return { min, max, ticks, x: (v) => ((Math.min(max, Math.max(min, v)) - min) / (max - min)) * 100 };
}

/** One scale for every row: covers every value and zero, on round ticks, within -100 to +100 points. */
export function scaleFor(values: number[], maxTicks = 8): Scale {
  const low = Math.max(-1, Math.min(0, ...values));
  const high = Math.min(1, Math.max(0, ...values));
  const step = STEPS.find((s) => (high - low || 0.1) / s <= maxTicks - 1) ?? 0.5;
  const min = Math.max(-1, Math.floor(low / step - 0.2) * step);
  const max = Math.min(1, Math.ceil(high / step + 0.2) * step);
  const ticks: number[] = [];
  for (let i = Math.ceil(min / step - 1e-9); i * step <= max + 1e-9; i++) ticks.push(i * step);
  return scale(min, max, ticks);
}
