import { Label, Slider, SliderThumb, SliderTrack } from "react-aria-components/Slider";
import { ToggleButton } from "react-aria-components/ToggleButton";
import { ToggleButtonGroup } from "react-aria-components/ToggleButtonGroup";
import { count, interval, points } from "../lib/format";
import type { Scale } from "../lib/scale";
import { atLook, LATENCY, seriesName } from "../lib/series";
import type { Report } from "../lib/types";
import { pct } from "../ui/marks";

export interface HistoryProps {
  report: Report;
  keys: string[];
  /** Covers every bound at every look, so nothing is ever cut off. */
  scale: Scale;
  /** The look being shown, from 1. */
  look: number;
  linked: string | undefined;
  /** The one series a narrow screen shows. */
  chosen: string;
  onChoose: (key: string) => void;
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

function Panel({ id, ...props }: HistoryProps & { id: string }) {
  const { report, scale, look, linked, chosen, onPreview, onLook, onHover, onOpen } = props;
  const decision = report.decision;
  const max = report.config?.max_units ?? decision?.units ?? 1;
  const looks = (decision?.looks ?? []).flatMap((l) => {
    const i = atLook(l, id);
    return i ? [{ ...i, look: l.look, units: l.units }] : [];
  });
  const x = (units: number) => (units / max) * 100;
  // Height runs downwards, so better is at the top.
  const y = (value: number) => 100 - scale.x(value);
  const line = looks.at(-1)?.line ?? 0;
  const current = looks.find((p) => p.look === look);
  const alarmed = looks.find((p) => p.alarm_upper < p.line);
  const cleared = id === LATENCY ? undefined : looks.find((p) => p.lower > p.line);
  const final = decision && decision.decision !== "hold" ? decision : undefined;
  const event = alarmed
    ? `Alarm fired at ${count(alarmed.units)} units`
    : id === LATENCY
      ? "Its alarm stayed quiet"
      : report.rows.some((r) => r.state === "not_judged")
        ? "Not judged"
        : cleared
          ? `First cleared its line at ${count(cleared.units)} units`
          : final
            ? "Did not clear its line"
            : "Has not cleared its line yet";
  const edge = (pick: (p: (typeof looks)[number]) => number) =>
    looks.map((p) => `${x(p.units)},${y(pick(p))}`);

  return (
    <figure
      className="panel"
      data-chosen={chosen === id || undefined}
      data-linked={linked === id || undefined}
      data-panel={id}
      onPointerEnter={() => onHover(id)}
      onPointerLeave={() => {
        onHover(undefined);
        onPreview(undefined);
      }}
    >
      <figcaption>
        <button type="button" className="link" onClick={() => onOpen(id)}>
          {seriesName(id, report)}
        </button>
        <span className="figures">
          {current
            ? `${points(current.mean)} pt, ${interval(current.lower, current.upper)}`
            : "Not measured at this look"}
        </span>
      </figcaption>
      <div className="chart figures" aria-hidden="true">
        <div className="y-axis">
          {[scale.max, 0, scale.min].map((v) => (
            <span key={v} style={{ top: pct(y(v)) }}>
              {points(v, 0)}
            </span>
          ))}
        </div>
        <div className="field">
          <svg aria-hidden="true" viewBox="0 0 100 100" preserveAspectRatio="none">
            {looks.length > 1 && (
              <polygon
                className="envelope"
                points={[...edge((p) => p.upper), ...edge((p) => p.lower).reverse()].join(" ")}
              />
            )}
          </svg>
          <span className="level zero-level" style={{ top: pct(y(0)) }} />
          {line !== 0 && <span className="level margin-level" style={{ top: pct(y(line)) }} />}
          {final && <span className="decided-at" style={{ left: pct(x(final.units)) }} />}
          {looks.map((p) => (
            <span
              key={p.look}
              className="step"
              data-on={p.look === look || undefined}
              style={{ left: pct(x(p.units)) }}
            >
              <span className="span" style={{ top: pct(y(p.upper)), height: pct(y(p.lower) - y(p.upper)) }} />
              {p.mean !== null && <span className="dot" style={{ top: pct(y(p.mean)) }} />}
            </span>
          ))}
          {/* A pointer shortcut. The slider does the same from the keyboard. */}
          {looks.map((p, i) => {
            const from = i === 0 ? 0 : (x(p.units) + x(looks[i - 1]?.units ?? 0)) / 2;
            const next = looks[i + 1];
            const to = next ? (x(p.units) + x(next.units)) / 2 : Math.min(100, x(p.units) + 4);
            return (
              <span
                key={p.look}
                className="hit"
                style={{ left: pct(from), width: pct(Math.max(0, to - from)) }}
                onPointerEnter={() => onPreview(p.look)}
                onPointerDown={() => onLook(p.look)}
              />
            );
          })}
        </div>
        <div className="x-axis">
          <span>0</span>
          <span>{count(max)} units</span>
        </div>
      </div>
      <p>{event}</p>
      <p className="sr-only">
        {looks.map((p) => `At ${p.units} units, ${interval(p.lower, p.upper)}.`).join(" ")}
      </p>
    </figure>
  );
}

export default function History(props: HistoryProps) {
  const { report, keys, look, chosen, onChoose, onLook } = props;
  const looks = report.decision?.looks ?? [];
  const shown = looks[look - 1];
  if (!shown) return <p>No looks were recorded, so there is nothing to show yet.</p>;
  const decided = look === looks.length && shown.decision !== "hold";
  const spare = (report.config?.max_units ?? shown.units) - shown.units;
  const sentence = `Look ${look} of ${looks.length}, at ${count(shown.units)} units. The gate said: ${THEN[shown.decision]}${decided && spare > 0 ? `, with ${count(spare)} units to spare` : ""}.`;
  return (
    <>
      {looks.length > 1 ? (
        <Slider className="looks" minValue={1} maxValue={looks.length} value={look} onChange={onLook}>
          <Label>Look shown</Label>
          <SliderTrack className="looks-track">
            <SliderThumb className="looks-thumb" aria-valuetext={sentence} />
          </SliderTrack>
          <span className="figures">{sentence}</span>
        </Slider>
      ) : (
        <p className="looks figures">{sentence}</p>
      )}
      <ToggleButtonGroup
        className="chooser"
        aria-label="Series shown"
        selectionMode="single"
        disallowEmptySelection
        selectedKeys={[chosen]}
        onSelectionChange={(picked) => onChoose(String([...picked][0]))}
      >
        {keys.map((key) => (
          <ToggleButton key={key} id={key}>
            {key === LATENCY ? "Speed" : seriesName(key, report)}
          </ToggleButton>
        ))}
      </ToggleButtonGroup>
      <div className="panels" style={{ "--panels": Math.min(keys.length, 4) } as React.CSSProperties}>
        {keys.map((key) => (
          <Panel key={key} id={key} {...props} />
        ))}
      </div>
    </>
  );
}
