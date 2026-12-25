import { GridList, GridListItem } from "react-aria-components/GridList";
import { against, count, interval, percent, points } from "../lib/format";
import type { Scale } from "../lib/scale";
import { type PlotRow, standing, standingWord } from "../lib/series";
import { Interval, pct, ReleaseMark } from "../ui/marks";
import { Ruler } from "../ui/Ruler";

export interface PlotProps {
  bands: { title: string; note: string; rows: PlotRow[] }[];
  scale: Scale;
  /** The two releases' names, which head the columns and name the zero line. */
  names: { live: string; next: string };
  selected: string | undefined;
  linked: string | undefined;
  onHover: (key: string | undefined) => void;
  onOpen: (key: string) => void;
}

const range = (row: PlotRow) =>
  row.lower === null || row.upper === null
    ? row.tooFew
      ? "Too few to judge"
      : ""
    : interval(row.lower, row.upper);

export function describe(row: PlotRow, names: PlotProps["names"]): string {
  const parts = [row.label];
  if (row.critical) parts.push("critical group");
  if (row.absent) return [...parts, "not recorded at this look"].join(", ");
  parts.push(`change ${points(row.estimate)}${row.estimate === null ? "" : " points"}`);
  if (row.lower !== null) parts.push(`95% interval ${range(row)}`);
  else if (row.tooFew) parts.push("too few to judge");
  if (row.line !== null && row.line !== 0) parts.push(`margin ${points(row.line)}`);
  if (row.alarm !== null && row.line !== null) parts.push(`alarm bound ${against(row.alarm, row.line)}`);
  if (row.live !== null)
    parts.push(`${names.live} ${percent(row.live)}, ${names.next} ${percent(row.candidate)}`);
  if (row.questions !== null) parts.push(`${count(row.questions)} questions`);
  const state = standing(row);
  if (state === "clears") parts.push("cleared its line");
  else if (state === "alarm") parts.push("alarm fired");
  else if (state) parts.push(standingWord(row).toLowerCase());
  return parts.join(", ");
}

const share = (value: number | null) => (value === null ? "" : percent(value));

function Line({ row, scale }: { row: PlotRow; scale: Scale }) {
  const state = standing(row);
  return (
    <>
      <span className="c-name">
        <span className="label">{row.label}</span>
        {row.critical && <span className="critical">Critical</span>}
      </span>
      <span className="c-live figures">
        {row.live !== null && <ReleaseMark of="live" />}
        {share(row.live)}
      </span>
      <span className="c-next figures">
        {row.candidate !== null && <ReleaseMark of="candidate" />}
        {share(row.candidate)}
      </span>
      <span className="c-plot">
        <Interval
          scale={scale}
          lower={row.lower}
          upper={row.upper}
          estimate={row.tooFew ? null : row.estimate}
          line={row.line}
          alarm={
            row.alarm !== null && row.line !== null
              ? { at: row.alarm, label: `Alarm bound ${against(row.alarm, row.line)}` }
              : undefined
          }
          tone={row.weight === "context" || !row.judged ? "context" : "decides"}
          heavy={row.weight === "headline"}
        />
      </span>
      <span className="c-change figures">
        {!row.absent && !row.tooFew && <strong>{points(row.estimate)}</strong>}
        <span>{range(row)}</span>
      </span>
      <span className="c-n figures">{row.questions === null ? "" : count(row.questions)}</span>
      <span className="c-standing" data-standing={state ?? undefined}>
        {standingWord(row)}
        {row.alarm !== null && row.line !== null && (
          <span className="alarm-note">, bound {against(row.alarm, row.line)}</span>
        )}
      </span>
    </>
  );
}

export function Plot({ bands, scale, names, selected, linked, onHover, onOpen }: PlotProps) {
  return (
    <div className="plot">
      <div className="cols plot-head">
        <span className="c-name">Group</span>
        <span className="c-live">{names.live}</span>
        <span className="c-next">{names.next}</span>
        <span className="c-plot">
          <Ruler scale={scale} zero={names.live.toLowerCase()} />
        </span>
        <span className="c-change">
          <strong>Change, pt</strong>
          <span>95% interval</span>
        </span>
        <span className="c-n">Questions</span>
        <span className="c-standing">Against its line</span>
      </div>
      <div className="plot-body">
        {/* One zero line from the axis to the last row, so no heading or gap ever breaks it. */}
        <div className="cols zero-layer" aria-hidden="true">
          <span className="c-plot">
            <span className="zero" style={{ left: pct(scale.x(0)) }} />
          </span>
        </div>
        {bands.map((band) =>
          band.rows.length === 0 ? null : (
            <div key={band.title} className="band">
              <h3 className="cols">
                <span className="band-title">
                  {band.title}
                  <span>{band.note}</span>
                </span>
              </h3>
              <GridList
                aria-label={`${band.title}. Enter opens a row's questions.`}
                onAction={(key) => onOpen(String(key))}
              >
                {band.rows.map((row) => (
                  <GridListItem
                    key={row.key}
                    id={row.key}
                    textValue={row.label}
                    aria-label={describe(row, names)}
                    className="cols row"
                    data-row={row.key}
                    data-weight={row.weight}
                    data-absent={row.absent || undefined}
                    data-alarm={row.alarm !== null || undefined}
                    data-current={selected === row.key || undefined}
                    data-linked={linked === row.key || undefined}
                    onHoverStart={() => onHover(row.key)}
                    onHoverEnd={() => onHover(undefined)}
                    onFocusChange={(focused) => onHover(focused ? row.key : undefined)}
                  >
                    <Line row={row} scale={scale} />
                  </GridListItem>
                ))}
              </GridList>
            </div>
          ),
        )}
      </div>
    </div>
  );
}
