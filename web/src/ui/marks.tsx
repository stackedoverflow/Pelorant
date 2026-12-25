// The one way evidence is drawn. HTML rather than SVG, so marks glide when a look is replayed,
// and built from borders, so they survive black and white printing.
import type { Scale } from "../lib/scale";

export const pct = (n: number) => `${n}%`;

export interface IntervalProps {
  scale: Scale;
  lower: number | null;
  upper: number | null;
  estimate: number | null;
  /** Full-height dashed line, such as a margin. */
  line?: number | null;
  /** The stricter bound that decided, with the words that name it. */
  alarm?: { at: number; label: string } | undefined;
  /** Gold is what decides. Neutral ink is context. */
  tone?: "decides" | "context";
  heavy?: boolean;
}

export function Interval({
  scale,
  lower,
  upper,
  estimate,
  line,
  alarm,
  tone = "decides",
  heavy,
}: IntervalProps) {
  const x = scale.x;
  // The label takes whichever side of the row's marks and lines has room, so it crosses none.
  const ends = alarm ? [alarm.at, line, lower, upper, 0].filter((v) => v !== null && v !== undefined) : [];
  const clear = alarm ? Math.min(...ends.map(x)) : 0;
  const after = alarm ? Math.max(...ends.map(x)) : 0;
  return (
    <span className="track" data-tone={tone} data-heavy={heavy || undefined} aria-hidden="true">
      {line !== null && line !== undefined && line !== 0 && (
        <span className="margin" style={{ left: pct(x(line)) }} />
      )}
      {lower !== null && upper !== null && (
        <span className="iv" style={{ left: pct(x(lower)), width: pct(x(upper) - x(lower)) }} />
      )}
      {estimate !== null && <span className="dot" style={{ left: pct(x(estimate)) }} />}
      {alarm && upper !== null && (
        <>
          <span className="reach" style={{ left: pct(x(upper)), width: pct(x(alarm.at) - x(upper)) }} />
          <span className="alarm" style={clear > 28 ? { right: pct(100 - clear) } : { left: pct(after) }}>
            {alarm.label}
          </span>
        </>
      )}
    </span>
  );
}

/** Which release a figure belongs to. Shape tells them apart without colour. */
export function ReleaseMark({ of }: { of: "live" | "candidate" }) {
  return <span className={`release release-${of}`} aria-hidden="true" />;
}
