export interface Scale {
  min: number;
  max: number;
  ticks: number[];
  /** Position as a percentage of the width, held inside the scale. */
  x: (value: number) => number;
  outside: (value: number) => boolean;
}

const STEPS = [0.01, 0.02, 0.05, 0.1, 0.2, 0.25, 0.5];

/** One scale for every row: covers the values and zero, on round ticks, within -100 to +100 points. */
export function scaleFor(values: number[], limit = 1, maxTicks = 8): Scale {
  const low = Math.max(-limit, Math.min(0, ...values));
  const high = Math.min(limit, Math.max(0, ...values));
  const spread = high - low || 0.1;
  const step = STEPS.find((s) => spread / s <= maxTicks - 1) ?? 0.5;
  const min = Math.max(-1, Math.floor(low / step - 0.2) * step);
  const max = Math.min(1, Math.ceil(high / step + 0.2) * step);
  const ticks: number[] = [];
  for (let i = Math.ceil(min / step - 1e-9); i * step <= max + 1e-9; i++) ticks.push(i * step);
  return {
    min,
    max,
    ticks,
    x: (v) => ((Math.min(max, Math.max(min, v)) - min) / (max - min)) * 100,
    outside: (v) => v < min - 1e-9 || v > max + 1e-9,
  };
}

/** The shared scale for shares of right answers. Dots, not bars, so it needn't start at zero. */
export function shareScale(values: number[]): Scale {
  const low = values.length ? Math.floor(Math.min(...values) * 5) / 5 : 0;
  const min = Math.min(low, 0.8);
  const step = (1 - min) / 2;
  return {
    min,
    max: 1,
    ticks: [min, min + step, 1],
    x: (v) => ((Math.min(1, Math.max(min, v)) - min) / (1 - min)) * 100,
    outside: (v) => v < min,
  };
}
