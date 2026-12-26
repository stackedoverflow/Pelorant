// One passage beside the journey: where it stood at each step, why it ended there, and its words.
import { score } from "../lib/say";
import { ending, type Model, type Traced } from "./model";

export function Chosen({ passage: p, model }: { passage: Traced; model: Model }) {
  const steps: [string, string | number | null][] = [
    ["Meaning", p.dense_rank],
    ["Keyword", p.keyword_rank],
    ["Fused", p.fused_rank],
    ["Reranked", p.rerank_rank],
    ["Score", p.rerank_score === null ? null : score(p.rerank_score)],
    ["Prompt", p.prompt_position],
  ];
  return (
    <aside className="chosen" aria-label="Selected passage" aria-live="polite">
      <h3>{p.title}</h3>
      {p.where && <p className="where">{p.where}</p>}
      <p className="sub">
        {p.version && `Version ${p.version}`}
        {p.matched_words.length > 0 && `. Shares with the question: ${p.matched_words.join(", ")}`}
      </p>
      <dl className="steps">
        {steps.map(([name, value]) => (
          <div key={name}>
            <dt>{name}</dt>
            <dd>{value ?? "—"}</dd>
          </div>
        ))}
      </dl>
      <p className="ending">{ending(p, model)}</p>
      <p className="passage-text">{p.text ?? `This passage was ${model.gone}.`}</p>
    </aside>
  );
}
