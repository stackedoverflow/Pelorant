import { points } from "../lib/format";
import type { Scale } from "../lib/scale";
import { pct } from "./marks";

/** Tick labels for a shared scale. `zero` names what a change is measured from. */
export function Ruler({ scale, zero }: { scale: Scale; zero: string }) {
  return (
    <span className="ruler" aria-hidden="true">
      <span className="side" style={{ right: pct(100 - scale.x(0)) }}>
        ← Worse
      </span>
      <span className="side" style={{ left: pct(scale.x(0)) }}>
        Better than {zero} →
      </span>
      {scale.ticks.map((tick) => {
        const at = scale.x(tick);
        return (
          <span
            key={tick}
            className="tick"
            data-edge={at < 4 ? "start" : at > 96 ? "end" : undefined}
            style={{ left: pct(at) }}
          >
            {points(tick, 0)}
          </span>
        );
      })}
    </span>
  );
}
