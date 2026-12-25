// The passages' journey: one line each, from the two searches through fusion and reranking
// into the prompt. Height is rank, so a climb is a rescue and a plunge is a loss.
import { useLayoutEffect, useRef, useState } from "react";
import { count } from "../lib/format";
import { FATE } from "../lib/say";
import type { Model, Traced } from "./model";

const COLUMNS = ["Meaning", "Keyword", "Fused", "Reranked"];
const AT = [0.02, 0.2, 0.42, 0.66, 0.9];
/** Spread further on a phone, where the first two names would otherwise collide. */
const AT_NARROW = [0.02, 0.24, 0.46, 0.69, 0.9];
const TOP = 12;
const SLOT = 30;

export const describe = (p: Traced) =>
  [
    `${p.title}.`,
    `Meaning search ${p.dense_rank ?? "not found"}, keyword search ${p.keyword_rank ?? "not found"},`,
    `fused ${p.fused_rank ?? "none"}, reranked ${p.rerank_rank ?? "not reranked"}.`,
    `${FATE[p.fate]}.`,
  ].join(" ");

function useWidth() {
  const ref = useRef<HTMLDivElement>(null);
  const [width, setWidth] = useState(0);
  useLayoutEffect(() => {
    const node = ref.current;
    if (!node) return;
    const watch = new ResizeObserver(([entry]) => setWidth(entry?.contentRect.width ?? 0));
    watch.observe(node);
    setWidth(node.clientWidth);
    return () => watch.disconnect();
  }, []);
  return [ref, width] as const;
}

export function Journey({
  model,
  selected,
  onSelect,
}: {
  model: Model;
  selected: string | undefined;
  onSelect: (chunk: string | undefined) => void;
}) {
  const [ref, width] = useWidth();
  const [hover, setHover] = useState<string>();
  const { passages, keep } = model;
  const narrow = width < 640;
  const labels = narrow ? 36 : Math.min(300, width * 0.3);
  const plot = Math.max(0, width - labels);
  const ranks = Math.max(
    1,
    ...passages.flatMap((p) =>
      [p.dense_rank, p.keyword_rank, p.fused_rank, p.rerank_rank].map((r) => r ?? 0),
    ),
  );
  const step = Math.min(22, Math.max(3.2, 620 / ranks));
  const slots = passages.filter((p) => p.prompt_position !== null).length;
  const bottom = TOP + (ranks - 1) * step;
  const height = Math.max(bottom + 16, TOP + slots * SLOT);
  const x = (column: number) => ((narrow ? AT_NARROW : AT)[column] ?? 0) * plot;
  const y = (rank: number) => TOP + (rank - 1) * step;
  const slot = (position: number) => TOP + (position - 1) * SLOT;

  const points = (p: Traced): [number, number][] => {
    // A search that missed a passage leaves no point, so nothing fans out of a corner.
    const out: [number, number][] = [];
    if (p.dense_rank !== null) out.push([x(0), y(p.dense_rank)]);
    if (p.keyword_rank !== null) out.push([x(1), y(p.keyword_rank)]);
    if (p.fused_rank !== null) out.push([x(2), y(p.fused_rank)]);
    if (p.rerank_rank !== null) out.push([x(3), y(p.rerank_rank)]);
    if (p.prompt_position !== null) out.push([x(4), slot(p.prompt_position)]);
    return out;
  };
  const path = (pts: [number, number][]) =>
    pts
      .map(([px, py], i) => {
        const prior = pts[i - 1];
        if (!prior) return `M${px} ${py}`;
        const bend = (px - prior[0]) * 0.45;
        return `C${prior[0] + bend} ${prior[1]} ${px - bend} ${py} ${px} ${py}`;
      })
      .join("");

  const focus = hover ?? selected;
  // Quietest first, so what matters is drawn on top.
  const weight = (p: Traced) =>
    (p.chunk_id === focus ? 8 : 0) +
    (p.moved ? 4 : 0) +
    (p.fate === "cited" ? 2 : p.fate === "in_prompt" ? 1 : 0);
  const drawn = [...passages].sort((a, b) => weight(a) - weight(b));
  const named = passages.filter((p) => p.prompt_position !== null);

  return (
    <div
      className="journey"
      ref={ref}
      data-focus={focus ? "" : undefined}
      data-many={ranks > 60 || undefined}
    >
      <div className="journey-head" aria-hidden="true">
        {[...COLUMNS, model.record.prompt ? "Prompt" : "Packed, not sent"].map((name, i) => (
          <span key={name} style={{ left: x(i) }} data-edge={i === 0 ? "start" : i === 4 ? "end" : undefined}>
            {name}
          </span>
        ))}
      </div>
      {width > 0 && (
        <div className="journey-plot" style={{ height }}>
          <svg width={width} height={height} aria-hidden="true">
            {AT.map((_, i) => (
              <line key={i} className="journey-axis" x1={x(i)} x2={x(i)} y1={0} y2={height} />
            ))}
            {keep !== null && keep < ranks && (
              <line
                className="journey-keep"
                x1={x(3) - 56}
                x2={x(3) + 24}
                y1={y(keep) + step / 2}
                y2={y(keep) + step / 2}
              />
            )}
            {drawn.map((p) => {
              const pts = points(p);
              const last = pts.at(-1) as [number, number];
              const blocked = p.fate === "access_blocked" || p.fate === "removed";
              return (
                <g
                  key={p.chunk_id}
                  className="journey-line"
                  data-fate={p.fate}
                  data-moved={p.moved ?? undefined}
                  data-on={p.chunk_id === focus || undefined}
                >
                  <path d={path(pts)} />
                  {p.moved && p.fused_rank !== null && p.rerank_rank !== null && (
                    <path
                      className="journey-move"
                      d={path([
                        [x(2), y(p.fused_rank)],
                        [x(3), y(p.rerank_rank)],
                      ])}
                    />
                  )}
                  {/* biome-ignore lint/a11y/noStaticElementInteractions: the table and the named buttons do the same by keyboard */}
                  <path
                    className="journey-hit"
                    d={path(pts)}
                    onPointerEnter={() => setHover(p.chunk_id)}
                    onPointerLeave={() => setHover(undefined)}
                    onClick={() => onSelect(p.chunk_id === selected ? undefined : p.chunk_id)}
                  />
                  {blocked ? (
                    <path className="journey-stop" d={`M${last[0] - 5} ${last[1] - 5}l10 10m0 -10l-10 10`} />
                  ) : (
                    pts.map(([px, py]) => (
                      <circle key={px} cx={px} cy={py} r={p.chunk_id === focus ? 4 : 2.5} />
                    ))
                  )}
                </g>
              );
            })}
            {passages
              // Names the leaps; a place or two either way is read from the line itself.
              .filter(
                (p) =>
                  p.chunk_id === focus ||
                  (p.moved && ranks <= 60 && Math.abs((p.fused_rank ?? 0) - (p.rerank_rank ?? 0)) >= 5),
              )
              .map((p) => (
                <text
                  key={p.chunk_id}
                  className="journey-note"
                  data-moved={p.moved ?? undefined}
                  x={x(3) + 8}
                  y={y(p.rerank_rank ?? p.fused_rank ?? 1) - 6}
                >
                  {p.rerank_rank === null ? `${p.fused_rank}` : `${p.fused_rank} to ${p.rerank_rank}`}
                </text>
              ))}
          </svg>
          {keep !== null && keep < ranks && (
            <span
              className="journey-label journey-keeps"
              style={{ top: y(keep) + step / 2, right: width - x(3) + 60 }}
            >
              Keeps {count(keep)}
            </span>
          )}
          <ol className="journey-ends" aria-label="Passages in the prompt, in order">
            {named.map((p) => (
              <li key={p.chunk_id} style={{ top: slot(p.prompt_position as number), left: x(4) + 10 }}>
                <button
                  type="button"
                  aria-pressed={p.chunk_id === selected}
                  aria-label={`${p.prompt_position} ${describe(p)}`}
                  data-fate={p.fate}
                  onClick={() => onSelect(p.chunk_id === selected ? undefined : p.chunk_id)}
                  onPointerEnter={() => setHover(p.chunk_id)}
                  onPointerLeave={() => setHover(undefined)}
                >
                  <b>{p.prompt_position}</b> {!narrow && <span>{p.title}</span>}
                </button>
              </li>
            ))}
          </ol>
        </div>
      )}
      <ul className="journey-key">
        <li data-key="cited">Cited in the answer</li>
        <li data-key="in">In the prompt, not cited</li>
        <li data-key="rescued">Rescued by reranking</li>
        <li data-key="pushed">Pushed out by reranking</li>
        <li data-key="out">Not used</li>
      </ul>
    </div>
  );
}
