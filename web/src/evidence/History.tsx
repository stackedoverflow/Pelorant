import { Label, Slider, SliderThumb, SliderTrack } from "react-aria-components/Slider";
import { against, count, interval, points } from "../lib/format";
import type { Scale } from "../lib/scale";
import { atLook, seriesName } from "../lib/series";
import type { Report } from "../lib/types";

export interface HistoryProps {
  report: Report;
  keys: string[];
  scale: Scale;
  /** The look being shown, 1 to the number of looks. */
  look: number;
  linked: string | undefined;
  onLook: (look: number) => void;
  onPreview: (look: number | undefined) => void;
  onHover: (key: string | undefined) => void;
  onOpen: (key: string) => void;
}

const THEN = {
  promote: "promote",
  roll_back: "roll back",
  hold: "keep collecting",
  inconclusive: "stop, inconclusive",
};

function Panel({ id, ...props }: Omit<HistoryProps, "keys"> & { id: string }) {
  const { report, scale, look, linked, onPreview, onLook, onHover, onOpen } = props;
  const decision = report.decision;
  const max = report.config?.max_units ?? decision?.units ?? 1;
  const history = (decision?.looks ?? []).flatMap((l) => {
    const i = atLook(l, id);
    return i ? [{ ...i, look: l.look, units: l.units }] : [];
  });
  const x = (units: number) => (units / max) * 100;
  // Height runs downwards, so better is at the top.
  const y = (value: number) => 100 - scale.x(value);
  const line = history.at(-1)?.line ?? 0;
  const current = history.find((p) => p.look === look);
  const cleared = id === "latency" ? undefined : history.find((p) => p.lower > p.line);
  const alarmed = history.find((p) => p.alarm_upper < p.line);
  const final = decision && decision.decision !== "hold" ? decision : undefined;
  const name = seriesName(id, report);
  const event = alarmed
    ? `Alarm fired at ${count(alarmed.units)} units`
    : cleared
      ? `First cleared its line at ${count(cleared.units)} units`
      : id === "latency"
        ? "Its alarm stayed quiet"
        : "Has not cleared its line";
  const edge = (pick: (p: (typeof history)[number]) => number) =>
    history.map((p) => `${x(p.units)},${y(pick(p))}`);

  return (
    <figure
      className="panel"
      data-linked={linked === id || undefined}
      data-panel={id}
      onPointerEnter={() => onHover(id)}
      onPointerLeave={() => {
        onHover(undefined);
        onPreview(undefined);
      }}
    >
      <figcaption>
        <button type="button" className="quiet-link" onClick={() => onOpen(id)}>
          {name}
        </button>
        <span className="figures">
          {current
            ? `${points(current.mean)} pt, ${interval(current.lower, current.upper)}`
            : "Not measured at this look"}
        </span>
      </figcaption>
      <div className="chart" aria-hidden="true">
        <span className="y-axis figures">
          {[scale.max, 0, scale.min].map((v) => (
            <span key={v} style={{ top: `${y(v)}%` }}>
              {points(v, 0)}
            </span>
          ))}
        </span>
        <div className="field">
          <svg aria-hidden="true" viewBox="0 0 100 100" preserveAspectRatio="none" width="100%" height="100%">
            {history.length > 1 && (
              <polygon
                className="envelope"
                points={[...edge((p) => p.upper), ...edge((p) => p.lower).reverse()].join(" ")}
              />
            )}
            <line className="zero" x1="0" x2="100" y1={y(0)} y2={y(0)} />
            {line !== 0 && <line className="margin" x1="0" x2="100" y1={y(line)} y2={y(line)} />}
            {history.length > 1 && <polyline className="trend" points={edge((p) => p.mean ?? 0).join(" ")} />}
            {final && <line className="decided" x1={x(final.units)} x2={x(final.units)} y1="0" y2="100" />}
          </svg>
          <svg aria-hidden="true" width="100%" height="100%" className="over">
            {history.map((p) => (
              <g key={p.look} className="mark-interval" data-on={p.look === look || undefined}>
                <line
                  x1={`${x(p.units)}%`}
                  x2={`${x(p.units)}%`}
                  y1={`${y(p.upper)}%`}
                  y2={`${y(p.lower)}%`}
                />
                {[p.upper, p.lower].map((end, side) =>
                  scale.outside(end) ? (
                    <svg
                      key={side === 0 ? "upper" : "lower"}
                      x={`${x(p.units)}%`}
                      y={`${y(end)}%`}
                      className="runs-off"
                      aria-hidden="true"
                    >
                      <path d={side === 0 ? "M-4 4L0 0L4 4" : "M-4 -4L0 0L4 -4"} />
                    </svg>
                  ) : null,
                )}
                {p.mean !== null && <circle cx={`${x(p.units)}%`} cy={`${y(p.mean)}%`} r="3" />}
              </g>
            ))}
            {current && look < (decision?.looks.length ?? 0) && (
              <line
                className="cursor"
                x1={`${x(current.units)}%`}
                x2={`${x(current.units)}%`}
                y1="0"
                y2="100%"
              />
            )}
          </svg>
          {/* Pointer shortcut only: the slider above does the same from the keyboard. */}
          {history.map((p, i) => {
            const from = i === 0 ? 0 : (x(p.units) + x(history[i - 1]?.units ?? 0)) / 2;
            const next = history[i + 1];
            const to = next ? (x(p.units) + x(next.units)) / 2 : x(p.units) + 4;
            return (
              <span
                key={p.look}
                className="hit"
                style={{ left: `${from}%`, width: `${Math.max(0, Math.min(100, to) - from)}%` }}
                onPointerEnter={() => onPreview(p.look)}
                onPointerDown={() => onLook(p.look)}
              />
            );
          })}
        </div>
        <span className="x-axis figures">
          <span>0</span>
          <span>{count(max)} units</span>
        </span>
      </div>
      <p className="event">{event}</p>
      <p className="sr-only">
        {history.length} looks.{" "}
        {history.map((p) => `At ${p.units} units, ${interval(p.lower, p.upper)}.`).join(" ")}{" "}
        {current && alarmed ? `Alarm bound ${against(current.alarm_upper, current.line)}.` : ""}
      </p>
    </figure>
  );
}

export function History(props: HistoryProps) {
  const { report, keys, look, onLook } = props;
  const looks = report.decision?.looks ?? [];
  const shown = looks[look - 1];
  if (!shown) return <p>No looks were recorded, so there is nothing to show yet.</p>;
  const sentence = `Look ${look} of ${looks.length}, at ${count(shown.units)} units. The gate said: ${THEN[shown.decision]}.`;
  return (
    <>
      {looks.length > 1 ? (
        <Slider
          className="looks"
          minValue={1}
          maxValue={looks.length}
          value={look}
          onChange={(value) => onLook(value)}
        >
          <Label>Look shown in the plot</Label>
          <SliderTrack className="looks-track">
            <SliderThumb className="looks-thumb" aria-valuetext={sentence} />
          </SliderTrack>
          <span className="looks-said figures">{sentence}</span>
        </Slider>
      ) : (
        <p className="looks-said figures">{sentence}</p>
      )}
      <div className="panels" style={{ "--panels": Math.min(keys.length, 4) } as React.CSSProperties}>
        {keys.map((key) => (
          <Panel key={key} id={key} {...props} />
        ))}
      </div>
    </>
  );
}
