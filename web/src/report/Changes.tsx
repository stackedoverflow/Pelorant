import { Button } from "react-aria-components/Button";
import { count } from "../lib/format";
import type { Change, Report } from "../lib/types";
import { CHANGE, releases } from "../lib/words";

const PARTS = ["introduced", "still_failing", "fixed", "still_right"] as const;

export function changeCounts(report: Report) {
  const { introduced, still_failing, fixed } = report.questions_changed;
  const total = report.rows.find((r) => r.group === "all")?.questions ?? 0;
  const still_right = Math.max(0, total - introduced - still_failing - fixed);
  return { total, introduced, still_failing, fixed, still_right };
}

/** Every compared question in one bar, each part opening its questions. */
export function ChangedAnswers({ report, onOpen }: { report: Report; onOpen: (change: Change) => void }) {
  const counts = changeCounts(report);
  const { Next } = releases(report);
  if (!counts.total) return <p>No question has been compared yet.</p>;
  return (
    <>
      <p className="lede">
        {Next} fixed <strong>{count(counts.fixed)}</strong> and newly broke{" "}
        <strong>{count(counts.introduced)}</strong>, of {count(counts.total)} compared.
      </p>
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
              <span>{CHANGE[part]}</span>
            </Button>
          </li>
        ))}
      </ul>
    </>
  );
}
