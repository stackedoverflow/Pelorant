// The refusal check: each passage's score on one axis, measured against the line it needed.
import { NEVER_REFUSES, score } from "../lib/say";
import { byOutcome, type Model } from "./model";

export function Scores({ model, selected }: { model: Model; selected: string | undefined }) {
  const threshold = model.record.used.threshold;
  // An untuned line is no line: drawing it would squash every score into one corner.
  const line = threshold === NEVER_REFUSES ? null : threshold;
  const scored = model.passages.filter((p) => p.rerank_score !== null).sort(byOutcome);
  if (scored.length === 0)
    return (
      <p>
        No passage has a reranker score
        {line === null ? "." : `, so the line of ${score(line)} could not be applied.`}
      </p>
    );
  const values = [line ?? 0, ...scored.map((p) => p.rerank_score as number)];
  const low = Math.min(0, ...values);
  const high = Math.max(...values) * 1.08 || 1;
  const x = (v: number) => `${((v - low) / (high - low)) * 100}%`;
  const rows = scored.filter((p) => p.prompt_position !== null || p.chunk_id === selected);
  const rest = scored.filter((p) => !rows.includes(p));
  const track = (marks: typeof scored) => (
    <span className="score-track" aria-hidden="true">
      {line !== null && <span className="score-line" style={{ left: x(line) }} />}
      {marks.map((p) => (
        <span
          key={p.chunk_id}
          className="score-dot"
          data-over={line === null || (p.rerank_score as number) >= line || undefined}
          data-on={p.chunk_id === selected || undefined}
          style={{ left: x(p.rerank_score as number) }}
        />
      ))}
    </span>
  );
  return (
    <div className="scores">
      <div className="score-row score-head">
        <span>Passage</span>
        <span className="score-track">
          {line === null ? (
            <span>No refusal line set: it always answers</span>
          ) : (
            <span className="score-need" style={{ left: x(line) }}>
              Needs {score(line)}
            </span>
          )}
        </span>
        <span className="num">Score</span>
      </div>
      {rows.map((p) => (
        <div className="score-row" key={p.chunk_id} data-on={p.chunk_id === selected || undefined}>
          <span>
            {p.title}
            {p.where && <span className="where">{p.where}</span>}
          </span>
          {track([p])}
          <strong className="num">{score(p.rerank_score)}</strong>
        </div>
      ))}
      {rest.length > 0 && (
        <div className="score-row">
          <span>{rest.length} other scored passages</span>
          {track(rest)}
          <span className="num">Up to {score(Math.max(...rest.map((p) => p.rerank_score as number)))}</span>
        </div>
      )}
    </div>
  );
}
