// The passages' journey: one line each, from the two searches through fusion and reranking
// into the prompt. Height is rank, so a climb is a rescue and a plunge is a loss.
import { useLayoutEffect, useRef, useState } from "react";
import { count } from "../lib/format";
import { FATE } from "../lib/say";
import { Chosen } from "./Chosen";
import { type Model, ranked, type Traced, telling } from "./model";

const COLUMNS = ["Meaning", "Keyword", "Fused", "Reranked"];
const AT = [0.02, 0.2, 0.42, 0.66, 0.9];
/** Spread further on a phone, where the first two names would otherwise collide. */
const AT_NARROW = [0.02, 0.27, 0.49, 0.71, 0.9];
const TOP = 12;
const SLOT = 30;
/** Above this many, only the passages that could matter are drawn until asked. */
const FOLD = 60;
/** On a long list the first ranks keep their room and the rest are drawn closer together. */
const ROOMY = 24;
/** Where a passage was lost after reranking, in the words beside its line. */
const LOST_AT: Partial<Record<Traced["fate"], string>> = {
  duplicate: "Duplicate",
  over_budget: "Prompt full",
  access_blocked: "Blocked by access",
  removed: "Access removed",
};

export const describe = (p: Traced) =>
  [
    // Heading first, as on screen: a long title is cut off before anything after it.
    `${p.where && `${p.where} `}${p.title}.`,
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
  const [unfolded, setUnfolded] = useState(false);
  const { passages, keep, record } = model;
  const narrow = width < 640;
  // Wide enough to hold the chosen passage beside the prompt list, level with the lines.
  const beside = width >= 820;
  const labels = narrow ? 36 : Math.min(300, width * 0.3);
  const plot = Math.max(0, width - labels);
  const ranks = Math.max(
    1,
    ...passages.flatMap((p) =>
      [p.dense_rank, p.keyword_rank, p.fused_rank, p.rerank_rank].map((r) => r ?? 0),
    ),
  );
  const deep = ranks > FOLD;
  const step = deep ? 16 : Math.min(22, Math.max(3.2, 620 / ranks));
  const slots = passages.filter((p) => p.prompt_position !== null).length;
  const y = (rank: number) =>
    TOP +
    (deep && rank > ROOMY
      ? (ROOMY - 1) * step + ((rank - ROOMY) / (ranks - ROOMY)) * 240
      : (rank - 1) * step);
  const height = Math.max(y(ranks) + 16, TOP + slots * SLOT);
  const x = (column: number) => ((narrow ? AT_NARROW : AT)[column] ?? 0) * plot;
  const slot = (position: number) => TOP + (position - 1) * SLOT;
  const cutY = keep !== null && keep < ranks && model.reranked ? y(keep) + step / 2 : null;

  const points = (p: Traced): [number, number][] => {
    // A search that missed a passage leaves no point, so nothing fans out of a corner.
    const out: [number, number][] = [];
    if (p.dense_rank !== null) out.push([x(0), y(p.dense_rank)]);
    if (p.keyword_rank !== null) out.push([x(1), y(p.keyword_rank)]);
    if (p.fused_rank !== null) out.push([x(2), y(p.fused_rank)]);
    if (p.rerank_rank !== null) out.push([x(3), y(p.rerank_rank)]);
    if (p.prompt_position !== null && p.fate !== "removed") out.push([x(4), slot(p.prompt_position)]);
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

  const shown = passages.find((p) => p.chunk_id === selected) ?? telling(model);
  const focus = hover ?? selected;
  const matters = (p: Traced) =>
    p.moved !== null ||
    p.prompt_position !== null ||
    p.fate in LOST_AT ||
    (keep !== null && p.rerank_rank !== null && p.rerank_rank <= keep) ||
    p.chunk_id === shown?.chunk_id;
  const folding = passages.length > FOLD;
  const visible = folding && !unfolded ? passages.filter(matters) : passages;
  // Quietest first, so what matters is drawn on top.
  const weight = (p: Traced) =>
    (p.chunk_id === focus ? 8 : 0) +
    (p.moved ? 4 : 0) +
    (p.fate === "cited" ? 2 : p.prompt_position !== null ? 1 : 0);
  const drawn = [...visible].sort((a, b) => weight(a) - weight(b));
  const named = passages
    .filter((p) => p.prompt_position !== null)
    .sort((a, b) => (a.prompt_position ?? 0) - (b.prompt_position ?? 0));

  // Words beside the lines. Where two would collide, the one that matters more is written.
  const labels_: { key: string; x: number; y: number; text: string; kind?: string }[] = [];
  const write = (label: (typeof labels_)[number]) => {
    const clear = labels_.every((l) => Math.abs(l.y - label.y) >= 13 || Math.abs(l.x - label.x) > 90);
    if (clear) labels_.push(label);
  };
  if (cutY !== null && keep !== null)
    write({ key: "cut", x: x(3) + 9, y: cutY + 17, text: `Cut: keeps ${count(keep)}` });
  for (const p of visible) {
    const text = LOST_AT[p.fate];
    const end = points(p).at(-1);
    if (text && end) write({ key: `lost-${p.chunk_id}`, x: end[0] + 9, y: end[1] + 4, text, kind: p.fate });
  }
  const leap = (p: Traced) => Math.abs((p.fused_rank ?? 0) - (p.rerank_rank ?? 0));
  for (const p of [...visible].sort(
    (a, b) =>
      Number(b.chunk_id === shown?.chunk_id) - Number(a.chunk_id === shown?.chunk_id) || leap(b) - leap(a),
  )) {
    // Names the leaps; a place or two either way is read from the line itself.
    if (p.rerank_rank !== null && (p.chunk_id === focus || (p.moved && !deep && leap(p) >= 5)))
      write({
        key: p.chunk_id,
        x: x(3) + 8,
        y: y(p.rerank_rank) - 6,
        text: `${p.fused_rank} to ${p.rerank_rank}`,
      });
  }

  const walk = (event: React.KeyboardEvent) => {
    const order = ranked(model);
    const at = order.findIndex((p) => p.chunk_id === shown?.chunk_id);
    const to = {
      ArrowDown: at + 1,
      ArrowUp: at - 1,
      Home: 0,
      End: order.length - 1,
    }[event.key];
    if (event.key === "Escape") return onSelect(undefined);
    if (to === undefined) return;
    event.preventDefault();
    onSelect(order[Math.min(order.length - 1, Math.max(0, to))]?.chunk_id);
  };

  return (
    <div
      className="journey"
      ref={ref}
      data-focus={focus ? "" : undefined}
      data-role={record.role}
      data-many={ranks > FOLD || undefined}
    >
      <div className="journey-head" aria-hidden="true">
        {[...COLUMNS, record.prompt ? "Prompt" : "Packed, not sent"].map((name, i) => (
          <span key={name} style={{ left: x(i) }} data-edge={i === 0 ? "start" : i === 4 ? "end" : undefined}>
            {name}
          </span>
        ))}
      </div>
      {width > 0 && (
        <div className="journey-plot" style={{ minHeight: height }}>
          <svg
            width={width}
            height={height}
            // biome-ignore lint/a11y/noNoninteractiveElementToInteractiveRole: the drawing is the list
            role="listbox"
            tabIndex={0}
            aria-label="Passages, in reranked order. Up and down arrows choose one."
            aria-activedescendant={shown && `line-${shown.chunk_id}`}
            onKeyDown={walk}
          >
            <g>
              {AT.map((_, i) => (
                <line key={i} className="journey-axis" x1={x(i)} x2={x(i)} y1={0} y2={height} />
              ))}
              {folding &&
                !unfolded &&
                COLUMNS.map((name, i) => {
                  const hidden = passages.filter(
                    (p) =>
                      !matters(p) && [p.dense_rank, p.keyword_rank, p.fused_rank, p.rerank_rank][i] !== null,
                  ).length;
                  const from = y(deep ? ROOMY : (keep ?? 0) + 1);
                  return (
                    hidden > 0 && (
                      <g key={name}>
                        <rect
                          className="journey-band"
                          x={x(i) - 5}
                          y={from}
                          width={10}
                          height={height - from - 16}
                        />
                        <text className="journey-fold" x={x(i) + 10} y={height - 20}>
                          {count(hidden)} more
                        </text>
                      </g>
                    )
                  );
                })}
            </g>
            {drawn.map((p) => {
              const pts = points(p);
              const last = pts.at(-1) as [number, number];
              const lost = p.fate in LOST_AT;
              return (
                <g
                  key={p.chunk_id}
                  id={`line-${p.chunk_id}`}
                  role="option"
                  aria-selected={p.chunk_id === shown?.chunk_id}
                  aria-label={describe(p)}
                  className="journey-line"
                  data-fate={p.fate}
                  data-moved={p.moved ?? undefined}
                  data-on={p.chunk_id === focus || undefined}
                  data-shown={p.chunk_id === shown?.chunk_id || undefined}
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
                  {/* biome-ignore lint/a11y/noStaticElementInteractions: the arrow keys do the same */}
                  <path
                    className="journey-hit"
                    d={path(pts)}
                    onPointerEnter={() => setHover(p.chunk_id)}
                    onPointerLeave={() => setHover(undefined)}
                    onClick={() => onSelect(p.chunk_id)}
                  />
                  {pts.map(([px, py]) => (
                    <circle
                      key={px}
                      cx={px}
                      cy={py}
                      r={p.chunk_id === focus || p.chunk_id === shown?.chunk_id ? 4 : 2.5}
                    />
                  ))}
                  {lost && (
                    <path
                      className="journey-stop"
                      d={`M${last[0] - 4} ${last[1] - 4}l8 8m0 -8l-8 8`}
                      data-kind={p.fate}
                    />
                  )}
                </g>
              );
            })}
            <g>
              {cutY !== null && keep !== null && (
                <line className="journey-cut" x1={x(3) - 18} x2={x(3) + 18} y1={cutY} y2={cutY} />
              )}
              {labels_.map((l) => (
                <text
                  key={l.key}
                  className={l.kind ? "journey-lost" : "journey-note"}
                  data-kind={l.kind}
                  x={l.x}
                  y={l.y}
                >
                  {l.text}
                </text>
              ))}
            </g>
          </svg>
          <ol className="journey-ends" aria-label="Passages in the prompt, in order">
            {named.map((p) => (
              <li key={p.chunk_id} style={{ top: slot(p.prompt_position as number), left: x(4) + 10 }}>
                <button
                  type="button"
                  aria-pressed={p.chunk_id === selected}
                  aria-label={`${p.prompt_position} ${describe(p)}`}
                  data-fate={p.fate}
                  onClick={() => onSelect(p.chunk_id)}
                  onPointerEnter={() => setHover(p.chunk_id)}
                  onPointerLeave={() => setHover(undefined)}
                >
                  <b>{p.prompt_position}</b>{" "}
                  {!narrow && (
                    <span>
                      {p.where && <strong className="where">{p.where}</strong>}
                      {p.where && " "}
                      {p.title}
                    </span>
                  )}
                </button>
              </li>
            ))}
          </ol>
          {shown && (
            <div
              className="journey-chosen"
              style={
                beside
                  ? { marginLeft: x(3) + 118, paddingTop: slots * SLOT + 24 }
                  : { paddingTop: height + 16 }
              }
            >
              <Chosen passage={shown} model={model} />
            </div>
          )}
        </div>
      )}
      {folding && (
        <p>
          <button type="button" className="button" onClick={() => setUnfolded(!unfolded)}>
            {unfolded ? "Fold the rest away" : `Draw all ${count(passages.length)} lines`}
          </button>
        </p>
      )}
      <ul className="journey-key">
        <li data-key="cited">
          Cited in the answer, in{" "}
          {record.role === "candidate" ? "the trial release's gold" : "the live release's blue"}
        </li>
        <li data-key="in">In the prompt, not cited</li>
        {model.reranked && (
          <>
            <li data-key="rescued">Carried over the cut by reranking</li>
            <li data-key="pushed">Pushed out by reranking</li>
          </>
        )}
        <li data-key="out">Not used</li>
      </ul>
      {deep && <p className="sub">Ranks below {ROOMY} are drawn closer together.</p>}
    </div>
  );
}
