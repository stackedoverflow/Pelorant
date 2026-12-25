import { Label, Slider, SliderThumb, SliderTrack } from "react-aria-components/Slider";
import { ToggleButton } from "react-aria-components/ToggleButton";
import { ToggleButtonGroup } from "react-aria-components/ToggleButtonGroup";
import { count, interval, points } from "../lib/format";
import { type Scale, scaleFor } from "../lib/scale";
import { alarmFired, atLook, isRunning, LATENCY, notJudged, seriesName } from "../lib/series";
import type { Interval, Report } from "../lib/types";
import { pct } from "../ui/marks";

export interface HistoryProps {
  report: Report;
  keys: string[];
  /** The look being shown, from 1. */
  look: number;
  linked: string | undefined;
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

type Point = Interval & { look: number; units: number };

/** Each series keeps its own scale, which holds every bound at every look. */
function series(report: Report, key: string) {
  const points: Point[] = (report.decision?.looks ?? []).flatMap((l) => {
    const i = atLook(l, key);
    return i ? [{ ...i, look: l.look, units: l.units }] : [];
  });
  return {
    points,
    scale: scaleFor(
      points.flatMap((p) => [p.lower, p.upper, p.line]),
      7,
    ),
  };
}

function outcome(report: Report, key: string, looks: Point[]): string {
  const alarmed = looks.find((p) => p.alarm_upper < p.line);
  if (alarmed && alarmFired(report, key)) return `Alarm fired at ${count(alarmed.units)} units`;
  if (key === LATENCY) return "Its alarm stayed quiet";
  if (notJudged(report)) return "Not judged";
  const cleared = looks.find((p) => p.lower > p.line);
  if (cleared) return `First cleared at ${count(cleared.units)} units`;
  return isRunning(report) ? "Not cleared yet" : "Did not clear its line";
}

/** What happened at the last look, named where it happened. */
function event(report: Report, key: string, units: number): string {
  const at = `${count(units)} units`;
  const decision = report.decision?.decision;
  if (alarmFired(report, key)) return `Alarm fired, ${at}`;
  if (isRunning(report)) return `Latest look, ${at}`;
  if (decision === "promote") return `Promoted at ${at}`;
  if (decision === "roll_back") return `Rolled back at ${at}`;
  if (decision === "inconclusive") return `Ended inconclusive at ${at}`;
  return `Stopped at ${at}`;
}

/** A thumbnail of one series: each look's interval against zero. */
function Preview({ points, scale }: { points: Point[]; scale: Scale }) {
  const last = points.at(-1)?.units ?? 1;
  const at = (p: Point) => 3 + (p.units / last) * 94;
  return (
    <svg className="preview" viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden="true">
      <line className="preview-zero" x1="0" x2="100" y1={100 - scale.x(0)} y2={100 - scale.x(0)} />
      <polygon
        points={[
          ...points.map((p) => `${at(p)},${100 - scale.x(p.upper)}`),
          ...[...points].reverse().map((p) => `${at(p)},${100 - scale.x(p.lower)}`),
        ].join(" ")}
      />
      {points.map((p) => {
        const x = at(p);
        return <line key={p.look} x1={x} x2={x} y1={100 - scale.x(p.upper)} y2={100 - scale.x(p.lower)} />;
      })}
    </svg>
  );
}

function Chart(props: HistoryProps) {
  const { report, chosen, look, onPreview, onLook } = props;
  const { points: looks, scale } = series(report, chosen);
  const final = looks.at(-1);
  if (!final) return <p>This series has no looks.</p>;
  const max = Math.max(report.config?.max_units ?? 0, final.units);
  const x = (units: number) => (units / max) * 100;
  // Height runs downwards, so better is at the top.
  const y = (value: number) => 100 - scale.x(value);
  const step = [50, 100, 200, 250, 500, 1000, 2000, 5000].find((s) => max / s <= 6) ?? 10000;
  const ticks = Array.from({ length: Math.floor(max / step) + 1 }, (_, i) => i * step);
  if (max - (ticks.at(-1) ?? 0) > step * 0.6) ticks.push(max);
  const decided = report.decision?.decision !== "hold";
  const spare = max - final.units;
  const running = isRunning(report);
  const beyond = decided ? "not needed" : running ? "still to come" : "not run";
  const late = x(final.units) > 55;
  const edge = (pick: (p: Point) => number) => looks.map((p) => `${x(p.units)},${y(pick(p))}`);

  return (
    <>
      <div className="chart figures" aria-hidden="true">
        <span className="y-title">Change, pt</span>
        <div className="marker">
          <span style={late ? { right: pct(100 - x(final.units)) } : { left: pct(x(final.units)) }}>
            {event(report, chosen, final.units)}
          </span>
        </div>
        <div className="y-axis">
          {scale.ticks.map((tick) => (
            <span key={tick} style={{ top: pct(y(tick)) }}>
              {points(tick, 0)}
            </span>
          ))}
        </div>
        <div className="field" data-unjudged={notJudged(report) && chosen !== LATENCY ? true : undefined}>
          {spare > 0 && (
            <span className="unused" style={{ left: pct(x(final.units)) }}>
              {/* Words sit on whichever half the reference lines leave free. */}
              <span data-at={y(0) > 50 ? "top" : "bottom"}>
                {decided && looks.length === 1 && <strong>Decided on the first look. </strong>}
                {running ? "Up to " : ""}
                {count(spare)} units {beyond}
              </span>
            </span>
          )}
          <svg aria-hidden="true" viewBox="0 0 100 100" preserveAspectRatio="none">
            {scale.ticks.map((tick) => (
              <line key={tick} className="grid" x1="0" x2="100" y1={y(tick)} y2={y(tick)} />
            ))}
            {looks.length > 1 && (
              <polygon
                className="envelope"
                points={[...edge((p) => p.upper), ...edge((p) => p.lower).reverse()].join(" ")}
              />
            )}
          </svg>
          <span className="level zero-level" style={{ top: pct(y(0)) }} />
          {final.line !== 0 && <span className="level margin-level" style={{ top: pct(y(final.line)) }} />}
          <span className="decided-at" style={{ left: pct(x(final.units)) }} />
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
                onPointerLeave={() => onPreview(undefined)}
                onPointerDown={() => onLook(p.look)}
              />
            );
          })}
        </div>
        <div className="line-label">
          {final.line !== 0 && (
            <span style={{ top: pct(y(final.line)) }}>
              <i>Margin </i>
              {points(final.line)}
            </span>
          )}
        </div>
        <div className="x-axis">
          {ticks.map((tick) => (
            <span key={tick} style={{ left: pct(x(tick)) }} data-edge={x(tick) > 96 ? "end" : undefined}>
              {count(tick)}
            </span>
          ))}
        </div>
        <span className="x-title">Units</span>
      </div>
      <p className="sr-only">
        {looks.map((p) => `At ${p.units} units, ${interval(p.lower, p.upper)}.`).join(" ")}
      </p>
      {looks.length > 1 && <Replay {...props} looks={looks} max={max} />}
    </>
  );
}

/** The thumb sits under the look it shows, on the same axis as the chart. */
function Replay({ report, look, onLook, looks, max }: HistoryProps & { looks: Point[]; max: number }) {
  const first = looks[0]?.units ?? 0;
  const last = looks.at(-1)?.units ?? 0;
  const at = looks.find((p) => p.look === look)?.units ?? last;
  return (
    <div className="replay-row">
      <Slider
        className="looks"
        minValue={1}
        maxValue={report.decision?.looks.length ?? 1}
        value={look}
        onChange={onLook}
      >
        <Label className="sr-only">Look shown</Label>
        <SliderTrack
          className="looks-track"
          style={{ marginLeft: pct((first / max) * 100), width: pct(((last - first) / max) * 100) }}
        >
          <SliderThumb
            className="looks-thumb"
            style={{ left: pct(((at - first) / (last - first)) * 100) }}
            aria-valuetext={`Look ${look}, at ${count(at)} units`}
          />
        </SliderTrack>
      </Slider>
    </div>
  );
}

export default function History(props: HistoryProps) {
  const { report, keys, look, chosen, linked, onChoose, onHover, onOpen } = props;
  const looks = report.decision?.looks ?? [];
  const shown = looks[look - 1];
  if (!shown) return <p>No looks were recorded, so there is nothing to show yet.</p>;
  const spare = (report.config?.max_units ?? shown.units) - shown.units;
  const decided = look === looks.length && shown.decision !== "hold" && spare > 0;
  const own = atLook(looks[look - 1], chosen);
  return (
    <>
      <ToggleButtonGroup
        className="chooser"
        aria-label="Series shown"
        selectionMode="single"
        disallowEmptySelection
        selectedKeys={[chosen]}
        onSelectionChange={(picked) => onChoose(String([...picked][0]))}
      >
        {keys.map((key) => {
          const { points: own, scale } = series(report, key);
          const now = own.find((p) => p.look === look);
          return (
            <ToggleButton
              key={key}
              id={key}
              data-linked={linked === key || undefined}
              onHoverStart={() => onHover(key)}
              onHoverEnd={() => onHover(undefined)}
            >
              <span className="choice-name">{seriesName(key, report)}</span>
              <Preview points={own} scale={scale} />
              <span className="figures choice-value">{now ? `${points(now.mean)} pt` : "Not measured"}</span>
              <span className="choice-outcome">{outcome(report, key, own)}</span>
            </ToggleButton>
          );
        })}
      </ToggleButtonGroup>
      <figure className="history-chart" data-panel={chosen}>
        <figcaption>
          <span>
            Look {look} of {looks.length}, at {count(shown.units)} units. The gate said:{" "}
            {THEN[shown.decision]}
            {decided ? `, with ${count(spare)} units to spare` : ""}.{" "}
            {own ? (
              <strong>
                {points(own.mean)} pt, 95% interval {interval(own.lower, own.upper)}.
              </strong>
            ) : (
              "This series is not measured at this look."
            )}
          </span>
          <button type="button" className="link" onClick={() => onOpen(chosen)}>
            Open the questions behind {seriesName(chosen, report)}
          </button>
        </figcaption>
        <Chart {...props} />
      </figure>
    </>
  );
}
