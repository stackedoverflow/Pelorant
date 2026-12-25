import { Button } from "react-aria-components/Button";
import { count } from "../lib/format";
import { notJudged } from "../lib/series";
import type { Change, Report } from "../lib/types";
import { changeName, releases } from "../lib/words";

const PARTS = ["introduced", "still_failing", "fixed", "still_right"] as const;

/** Every compared question in one bar, each part opening its questions. */
export function ChangedAnswers({ report, onOpen }: { report: Report; onOpen: (change: Change) => void }) {
  const counts = report.questions_changed;
  const total = PARTS.reduce((sum, part) => sum + counts[part], 0);
  const judged = !notJudged(report);
  const { Next } = releases(report);
  if (!total) return <p>No question has been compared yet.</p>;
  return (
    <div data-judged={judged}>
      {judged ? (
        <p className="lede">
          {Next} fixed <strong>{count(counts.fixed)}</strong> and newly broke{" "}
          <strong>{count(counts.introduced)}</strong>, of {count(total)} compared.
        </p>
      ) : (
        <p className="lede">
          An uncalibrated judge marked <strong>{count(counts.fixed)}</strong> up and{" "}
          <strong>{count(counts.introduced)}</strong> down, of {count(total)} compared. These are its marks,
          not checked results.
        </p>
      )}
      <div className="share-bar" aria-hidden="true">
        {PARTS.map((part) => (
          <span key={part} data-change={part} style={{ flexGrow: counts[part] }} />
        ))}
      </div>
      <ul className="share-keys">
        {PARTS.map((part) => (
          <li key={part}>
            <Button onPress={() => onOpen(part)} isDisabled={counts[part] === 0}>
              <span className="swatch" data-change={part} aria-hidden="true" />
              <strong className="figures">{count(counts[part])}</strong>
              <span>{changeName(part, judged)}</span>
            </Button>
          </li>
        ))}
      </ul>
    </div>
  );
}
