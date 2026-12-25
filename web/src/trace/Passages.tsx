// Every passage as a row: the text form of the journey, and the way to select any of them.
import { FATE, score } from "../lib/say";
import { byOutcome, type Model } from "./model";

export function Passages({
  model,
  selected,
  onSelect,
}: {
  model: Model;
  selected: string | undefined;
  onSelect: (chunk: string | undefined) => void;
}) {
  const rank = (r: number | null) => r ?? "—";
  return (
    <div className="table-scroll">
      <table className="plain passages">
        <caption className="sr-only">Every passage with its rank at each step</caption>
        <thead>
          <tr>
            <th scope="col">Passage</th>
            <th scope="col" className="num">
              Meaning
            </th>
            <th scope="col" className="num">
              Keyword
            </th>
            <th scope="col" className="num">
              Fused
            </th>
            <th scope="col" className="num">
              Reranked
            </th>
            <th scope="col" className="num">
              Score
            </th>
            <th scope="col">What happened</th>
          </tr>
        </thead>
        <tbody>
          {[...model.passages].sort(byOutcome).map((p) => (
            <tr key={p.chunk_id} data-on={p.chunk_id === selected || undefined} data-fate={p.fate}>
              <th scope="row">
                <button
                  type="button"
                  className="link"
                  aria-pressed={p.chunk_id === selected}
                  onClick={() => onSelect(p.chunk_id === selected ? undefined : p.chunk_id)}
                >
                  {p.title}
                </button>
              </th>
              <td className="num">{rank(p.dense_rank)}</td>
              <td className="num">{rank(p.keyword_rank)}</td>
              <td className="num">{rank(p.fused_rank)}</td>
              <td className="num">{rank(p.rerank_rank)}</td>
              <td className="num">{p.rerank_score === null ? "—" : score(p.rerank_score)}</td>
              <td>{FATE[p.fate]}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

/** The selected passage in full: its words are what the answer could or could not use. */
export function Chosen({ model, selected }: { model: Model; selected: string | undefined }) {
  const p = model.passages.find((x) => x.chunk_id === selected);
  if (!p) return null;
  return (
    <aside className="chosen" aria-label="Selected passage">
      <h3>{p.title}</h3>
      <p className="sub">
        {p.version && `Version ${p.version}`}
        {p.page !== undefined && `, page ${p.page}`}. {FATE[p.fate]}.
        {p.matched_words.length > 0 && ` Words shared with the question: ${p.matched_words.join(", ")}.`}
      </p>
      {p.context && <p className="sub">{p.context}</p>}
      <p className="passage-text">
        {p.text ?? "This text was removed or you can't read it, so it can't be shown."}
      </p>
    </aside>
  );
}
