import type { Verdict } from "../lib/verdict";

// Shape, not colour, tells the tones apart: a tick, a pause, a cross.
const PATHS: Record<Verdict["tone"], string> = {
  pass: "M5 12.5l4.5 4.5L19 7.5",
  hold: "M9 6v12M15 6v12",
  fail: "M6.5 6.5l11 11M17.5 6.5l-11 11",
};

export function ToneIcon({ tone, size = 32 }: { tone: Verdict["tone"]; size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" aria-hidden="true" className={`tone tone-${tone}`}>
      <path d={PATHS[tone]} fill="none" stroke="currentColor" strokeWidth="2.5" />
    </svg>
  );
}

export function Mark({ series }: { series: "live" | "candidate" }) {
  return (
    <svg width="10" height="10" viewBox="0 0 10 10" aria-hidden="true" className={`mark mark-${series}`}>
      <circle cx="5" cy="5" r={series === "live" ? 3.5 : 4.5} />
    </svg>
  );
}
