import type { Scale } from "../lib/scale";

export const at = (p: number) => `${p}%`;

/** The one way uncertainty is drawn: a 2px line, end ticks, and an 8px dot for the estimate. */
export function IntervalMark({
  scale,
  y,
  lower,
  upper,
  estimate,
}: {
  scale: Scale;
  y: number;
  lower: number | null;
  upper: number | null;
  estimate: number | null;
}) {
  return (
    <g className="mark-interval">
      {lower !== null && upper !== null && (
        <>
          <line x1={at(scale.x(lower))} x2={at(scale.x(upper))} y1={y} y2={y} />
          {[lower, upper].map((end, i) =>
            scale.outside(end) ? (
              // An end beyond the scale is shown as running off it, never as stopping there.
              <svg
                key={i === 0 ? "low" : "high"}
                x={at(scale.x(end))}
                y={y}
                className="runs-off"
                aria-hidden="true"
              >
                <path d={i === 0 ? "M5 -4L0 0L5 4" : "M-5 -4L0 0L-5 4"} />
              </svg>
            ) : (
              <line
                key={i === 0 ? "low" : "high"}
                x1={at(scale.x(end))}
                x2={at(scale.x(end))}
                y1={y - 3}
                y2={y + 3}
              />
            ),
          )}
        </>
      )}
      {estimate !== null && !scale.outside(estimate) && <circle cx={at(scale.x(estimate))} cy={y} r={4} />}
    </g>
  );
}
