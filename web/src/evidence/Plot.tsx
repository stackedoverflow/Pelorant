import { GridList, GridListItem } from "react-aria-components/GridList";
import { against, count, interval, percent, points } from "../lib/format";
import type { Scale } from "../lib/scale";
import { type PlotRow, standing } from "../lib/series";
import { at, IntervalMark } from "./marks";

const HEIGHT = 36;
const MID = HEIGHT / 2;

export interface PlotProps {
  scoreName: string;
  bands: { title: string; note: string; rows: PlotRow[] }[];
  scale: Scale;
  shares: Scale;
  selected: string | undefined;
  active: PlotRow | undefined;
  onHover: (key: string | undefined) => void;
  onOpen: (key: string) => void;
}

export function describe(row: PlotRow): string {
  const parts = [row.label];
  if (row.critical) parts.push("critical group");
  if (row.tooFew) parts.push("too few to judge");
  parts.push(`change ${points(row.estimate)}${row.estimate === null ? "" : " points"}`);
  if (row.lower !== null && row.upper !== null) parts.push(`95% interval ${interval(row.lower, row.upper)}`);
  if (row.line !== null && row.line !== 0) parts.push(`line ${points(row.line)}`);
  if (row.alarm !== null && row.line !== null) parts.push(`alarm bound ${against(row.alarm, row.line)}`);
  if (row.live !== null) parts.push(`live ${percent(row.live)}, candidate ${percent(row.candidate)}`);
  if (row.questions !== null) parts.push(`${count(row.questions)} questions`);
  const state = standing(row);
  if (state)
    parts.push(
      { clears: "clears its line", misses: "has not cleared its line yet", alarm: "alarm fired" }[state],
    );
  return parts.join(", ");
}

/** Full-height guides, repeated in every row so they read as unbroken verticals. */
function Guides({ scale, line, active }: { scale: Scale; line: number | null; active: PlotRow | undefined }) {
  return (
    <>
      {scale.ticks.map((tick) => (
        <line key={tick} className="guide" x1={at(scale.x(tick))} x2={at(scale.x(tick))} y1="0" y2="100%" />
      ))}
      {active &&
        [active.lower, active.upper].map((end, i) =>
          end === null ? null : (
            <line
              key={i === 0 ? "low" : "high"}
              className="sight"
              x1={at(scale.x(end))}
              x2={at(scale.x(end))}
              y1="0"
              y2="100%"
            />
          ),
        )}
      {line !== null && line !== 0 && (
        <line className="margin" x1={at(scale.x(line))} x2={at(scale.x(line))} y1="0" y2="100%" />
      )}
      <line className="zero" x1={at(scale.x(0))} x2={at(scale.x(0))} y1="0" y2="100%" />
    </>
  );
}

function Difference({ row, scale, active }: { row: PlotRow; scale: Scale; active: PlotRow | undefined }) {
  // The label sits on whichever side of the interval has room.
  const alarmEnd = row.alarm === null ? 0 : scale.x(row.alarm);
  const labelLeft = row.alarm !== null && alarmEnd > 62;
  return (
    <svg className="track difference" width="100%" height={HEIGHT} aria-hidden="true">
      <Guides scale={scale} line={row.line} active={active} />
      {row.replayed && !row.gated ? (
        <text className="note" x={at(scale.x(0))} dx="10" y={MID + 4}>
          Recorded at the end only
        </text>
      ) : row.tooFew ? (
        <text className="note" x={at(scale.x(0))} dx="10" y={MID + 4}>
          Too few to judge
        </text>
      ) : (
        <IntervalMark scale={scale} y={MID} lower={row.lower} upper={row.upper} estimate={row.estimate} />
      )}
      {row.alarm !== null && row.upper !== null && row.line !== null && (
        <g className="alarm-mark">
          <line x1={at(scale.x(row.upper))} x2={at(alarmEnd)} y1={MID} y2={MID} />
          <line x1={at(alarmEnd)} x2={at(alarmEnd)} y1={MID - 8} y2={MID + 8} />
          <text
            x={at(labelLeft ? scale.x(row.lower ?? row.upper) : alarmEnd)}
            dx={labelLeft ? -10 : 8}
            y={MID + 4}
            textAnchor={labelLeft ? "end" : "start"}
          >
            Alarm bound {against(row.alarm, row.line)}
          </text>
        </g>
      )}
    </svg>
  );
}

function Level({ row, shares }: { row: PlotRow; shares: Scale }) {
  return (
    <svg className="track level" width="100%" height={HEIGHT} aria-hidden="true">
      {[shares.min, 1].map((tick) => (
        <line key={tick} className="guide" x1={at(shares.x(tick))} x2={at(shares.x(tick))} y1="0" y2="100%" />
      ))}
      {row.live !== null && row.candidate !== null && (
        <>
          <line
            className="joint"
            x1={at(shares.x(row.live))}
            x2={at(shares.x(row.candidate))}
            y1={MID}
            y2={MID}
          />
          <circle className="candidate-dot" cx={at(shares.x(row.candidate))} cy={MID} r="3.5" />
          <circle className="live-ring" cx={at(shares.x(row.live))} cy={MID} r="4.5" />
        </>
      )}
    </svg>
  );
}

// "Not yet" rather than "misses": an unmet condition is missing evidence, not proof of harm.
const STANDING = { clears: "✓ Clears", misses: "Not yet", alarm: "✕ Alarm" };

function Axis({ scale, edge }: { scale: Scale; edge: "top" | "bottom" }) {
  return (
    <svg className={`axis axis-${edge}`} width="100%" height="20" aria-hidden="true">
      {scale.ticks.map((tick) => (
        <g key={tick}>
          <line
            x1={at(scale.x(tick))}
            x2={at(scale.x(tick))}
            y1={edge === "top" ? 16 : 0}
            y2={edge === "top" ? 20 : 4}
          />
          <text x={at(scale.x(tick))} y={edge === "top" ? 11 : 16} textAnchor="middle">
            {points(tick, 0)}
          </text>
        </g>
      ))}
    </svg>
  );
}

export function Plot({ scoreName, bands, scale, shares, selected, active, onHover, onOpen }: PlotProps) {
  return (
    <div className="plot">
      <div className="plot-cols plot-head">
        <span className="c-name">Group</span>
        <span className="c-level">
          {scoreName}, %
          <span className="ends figures">
            <span>{Math.round(shares.min * 100)}</span>
            <span>100</span>
          </span>
        </span>
        <span className="c-diff">
          <span className="directions">
            <span style={{ right: `${100 - scale.x(0)}%` }}>Worse</span>
            <span style={{ left: `${scale.x(0)}%` }}>Better</span>
          </span>
          <Axis scale={scale} edge="top" />
        </span>
        <span className="c-change">Change, pt</span>
        <span className="c-n">Questions</span>
        <span className="c-standing">Its line</span>
      </div>
      {bands.map((band) =>
        band.rows.length === 0 ? null : (
          <div key={band.title} className="band">
            <h3>
              {band.title}
              <span>{band.note}</span>
            </h3>
            <GridList
              aria-label={`${band.title}: change by group. Enter opens the questions.`}
              className="rows"
              onAction={(key) => onOpen(String(key))}
            >
              {band.rows.map((row) => {
                const state = standing(row);
                return (
                  <GridListItem
                    key={row.key}
                    id={row.key}
                    textValue={row.label}
                    aria-label={describe(row)}
                    className="plot-cols row"
                    data-row={row.key}
                    data-current={selected === row.key || undefined}
                    data-linked={active?.key === row.key || undefined}
                    data-primary={row.key === "all" || undefined}
                    onHoverStart={() => onHover(row.key)}
                    onHoverEnd={() => onHover(undefined)}
                    onFocusChange={(focused) => onHover(focused ? row.key : undefined)}
                  >
                    <span className="c-name">
                      <span className="label">{row.label}</span>
                      {row.critical && <span className="critical">Critical</span>}
                    </span>
                    <span className="c-level">
                      <Level row={row} shares={shares} />
                    </span>
                    <span className="c-diff">
                      <Difference row={row} scale={scale} active={active} />
                    </span>
                    <span className="c-change figures">
                      {row.tooFew || row.estimate === null ? "" : points(row.estimate)}
                    </span>
                    <span className="c-n figures">
                      {row.questions !== null
                        ? count(row.questions)
                        : row.units !== null
                          ? `${count(row.units)} units`
                          : ""}
                    </span>
                    <span className="c-standing" data-standing={state ?? undefined}>
                      {state ? STANDING[state] : ""}
                    </span>
                  </GridListItem>
                );
              })}
            </GridList>
          </div>
        ),
      )}
      <div className="plot-cols plot-foot">
        <span className="c-diff">
          <Axis scale={scale} edge="bottom" />
          <span className="directions">
            <span style={{ left: `${scale.x(0)}%` }}>points, candidate minus live</span>
          </span>
        </span>
      </div>
    </div>
  );
}
