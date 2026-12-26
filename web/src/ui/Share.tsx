import { pct } from "./marks";

/** One share on the line from none to all. The interval is drawn only when the run stored one. */
export function Share({
  value,
  lower,
  upper,
}: {
  value: number | null;
  lower?: number | null | undefined;
  upper?: number | null | undefined;
}) {
  return (
    <span className="share" aria-hidden="true">
      {lower != null && upper != null && (
        <span className="share-iv" style={{ left: pct(lower * 100), width: pct((upper - lower) * 100) }} />
      )}
      {value !== null && <span className="share-at" style={{ left: pct(value * 100) }} />}
    </span>
  );
}
