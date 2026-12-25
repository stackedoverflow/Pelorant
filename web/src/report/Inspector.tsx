import { useEffect, useRef } from "react";
import { Button } from "react-aria-components/Button";
import { Header, ListBox, ListBoxItem, ListBoxSection } from "react-aria-components/ListBox";
import { ToggleButton } from "react-aria-components/ToggleButton";
import { ToggleButtonGroup } from "react-aria-components/ToggleButtonGroup";
import { count, interval, measure, NOT_MEASURED, percent, points } from "../lib/format";
import { ALL, LATENCY, type PlotRow } from "../lib/series";
import type { Change, LostAt, Question, Questions, Report, Side } from "../lib/types";
import { CHANGE, groupName, LOST_AT } from "../lib/words";
import { Mark } from "../ui/Icon";

export interface Selection {
  row: string;
  q?: string | undefined;
  lost?: LostAt | undefined;
}

export interface InspectorProps {
  report: Report;
  questions: Questions;
  row: PlotRow;
  selection: Selection;
  onSelect: (next: Selection | undefined) => void;
}

const ORDER: Change[] = ["introduced", "still_failing", "fixed", "still_right"];
const VERDICT = { right: "Right", wrong: "Wrong", unclear: "Unclear", failed: "Failed", not_run: "Not run" };
const STAGES: [LostAt, string][] = [
  ["retrieval", "Search"],
  ["reranking", "Reranking"],
  ["packing", "Prompt"],
  ["refusal", "Refusal check"],
  ["generation", "Answer"],
];

export const inGroup = (items: Question[], group: string) =>
  group === ALL ? items : items.filter((q) => q.groups.includes(group));

export function listed(questions: Questions, selection: Selection) {
  const mine = inGroup(questions.items, selection.row).filter((q) => q.change !== "not_compared");
  const shown = selection.lost ? mine.filter((q) => q.lost_at === selection.lost) : mine;
  return {
    all: mine,
    shown: ORDER.flatMap((change) => shown.filter((q) => q.change === change)),
  };
}

function Answer({
  series,
  release,
  side,
}: {
  series: "live" | "candidate";
  release: string | null;
  side: Side;
}) {
  return (
    <div className="answer">
      <h4>
        <Mark series={series} /> {series === "live" ? "Live" : "Candidate"}
        {release ? `, release ${release}` : ""}
      </h4>
      <p className={`answer-verdict is-${side.verdict}`}>
        {side.verdict === "right" ? "✓ " : side.verdict === "not_run" ? "" : "✕ "}
        {VERDICT[side.verdict]}
      </p>
      <p className="read">{side.read || NOT_MEASURED}</p>
      <p className="trace">
        Trace <code>{side.trace_id ?? "not recorded"}</code>
      </p>
    </div>
  );
}

function QuestionDetail({ report, question }: { report: Report; question: Question }) {
  const lost = question.lost_at;
  const stage = STAGES.findIndex(([key]) => key === lost);
  return (
    <article className="question">
      <p className="eyebrow">
        {CHANGE[question.change]}. {question.groups.map((g) => groupName(g, report.rows)).join(", ")}
      </p>
      <h3>{question.question}</h3>
      <dl className="expected">
        <dt>Expected</dt>
        <dd>{question.expected}</dd>
      </dl>
      <div className="answers">
        <Answer series="live" release={report.names.live} side={question.live} />
        <Answer series="candidate" release={report.names.candidate} side={question.candidate} />
      </div>
      <h4>Where the candidate lost it</h4>
      {lost === null ? (
        <p>
          {question.candidate.verdict === "right" ? "It didn't. The candidate answered it." : NOT_MEASURED}
        </p>
      ) : (
        <>
          <p className="lost">{LOST_AT[lost]}</p>
          {stage >= 0 && (
            <ol className="stages">
              {STAGES.map(([key, name], i) => (
                <li key={key} data-at={i === stage || undefined} data-after={i > stage || undefined}>
                  {name}
                </li>
              ))}
            </ol>
          )}
        </>
      )}
    </article>
  );
}

function List({ questions, selection, row, onSelect }: InspectorProps) {
  const { all, shown } = listed(questions, selection);
  const tally = Object.entries(
    all.reduce<Partial<Record<LostAt, number>>>((sum, q) => {
      if (q.lost_at) sum[q.lost_at] = (sum[q.lost_at] ?? 0) + 1;
      return sum;
    }, {}),
  ).sort((a, b) => b[1] - a[1]) as [LostAt, number][];

  return (
    <>
      {tally.length > 0 && (
        <div className="tally">
          <h3 id="tally">Where the candidate lost answers</h3>
          <ToggleButtonGroup
            aria-labelledby="tally"
            selectionMode="single"
            selectedKeys={selection.lost ? [selection.lost] : []}
            onSelectionChange={(keys) =>
              onSelect({ row: selection.row, lost: [...keys][0] as LostAt | undefined })
            }
          >
            {tally.map(([stage, n]) => (
              <ToggleButton key={stage} id={stage}>
                <span>{LOST_AT[stage]}</span>
                <span className="bar" style={{ width: `${(n / (tally[0]?.[1] ?? 1)) * 100}%` }} />
                <span className="figures">{count(n)}</span>
              </ToggleButton>
            ))}
          </ToggleButtonGroup>
        </div>
      )}
      <p className="coverage">
        {all.length === 0
          ? "The record lists none of this group's compared questions."
          : row.questions !== null && all.length < row.questions
            ? `The record lists ${count(all.length)} of the ${count(row.questions)} compared questions.`
            : `${count(all.length)} compared questions.`}
      </p>
      <ListBox
        aria-label="Questions, newly broken first"
        className="questions"
        onAction={(key) => onSelect({ ...selection, q: String(key) })}
        renderEmptyState={() => <p>No questions to show.</p>}
      >
        {ORDER.map((change) => {
          const group = shown.filter((q) => q.change === change);
          return group.length === 0 ? null : (
            <ListBoxSection key={change} id={change}>
              <Header>
                {CHANGE[change]} <span className="figures">{count(group.length)}</span>
              </Header>
              {group.map((q) => (
                <ListBoxItem key={q.question_id} id={q.question_id} textValue={q.question}>
                  <span className="q-text">{q.question}</span>
                  {q.lost_at && <span className="q-lost">{LOST_AT[q.lost_at]}</span>}
                </ListBoxItem>
              ))}
            </ListBoxSection>
          );
        })}
      </ListBox>
    </>
  );
}

export function Inspector(props: InspectorProps) {
  const { report, questions, row, selection, onSelect } = props;
  const heading = useRef<HTMLHeadingElement>(null);
  const { shown } = listed(questions, selection);
  const index = shown.findIndex((q) => q.question_id === selection.q);
  const question = questions.items.find((q) => q.question_id === selection.q);
  const step = (by: number) => {
    const next = shown[index + by];
    if (next) onSelect({ ...selection, q: next.question_id });
  };
  // Focus follows the level the person moved to, so keyboard users are never left behind.
  useEffect(() => {
    heading.current?.focus({ preventScroll: true });
  }, [selection.row, selection.q]);
  const speed = report.speed_cost.find((s) => s.unit === "ms");

  return (
    <div className="inspector-body">
      <div className="inspector-bar">
        <nav aria-label="Path">
          <ol className="path">
            <li>
              <Button onPress={() => onSelect(undefined)}>
                {report.names.candidate ? `Release ${report.names.candidate}` : "Report"}
              </Button>
            </li>
            <li>
              {selection.q ? (
                <Button onPress={() => onSelect({ row: selection.row, lost: selection.lost })}>
                  {row.label}
                </Button>
              ) : (
                <span aria-current="page">{row.label}</span>
              )}
            </li>
            {selection.q && (
              <li>
                <span aria-current="page">Question</span>
              </li>
            )}
          </ol>
        </nav>
        <Button className="close" onPress={() => onSelect(undefined)} aria-label="Close questions">
          ✕
        </Button>
      </div>
      <h2 ref={heading} tabIndex={-1}>
        {row.label}
      </h2>
      <p className="group-line figures">
        {row.live !== null && (
          <span>
            <Mark series="live" /> {percent(row.live)} <Mark series="candidate" /> {percent(row.candidate)}
          </span>
        )}
        <span>
          {points(row.estimate)} pt
          {row.lower !== null && row.upper !== null
            ? `, ${interval(row.lower, row.upper)}`
            : ", too few to judge"}
        </span>
      </p>
      {selection.row === LATENCY ? (
        <p>
          The record doesn't list times question by question. At the 95th percentile, live took{" "}
          {measure(speed?.live ?? null, "ms")} and the candidate {measure(speed?.candidate ?? null, "ms")}.
        </p>
      ) : question ? (
        <>
          <QuestionDetail report={report} question={question} />
          <div className="steps">
            <Button onPress={() => step(-1)} isDisabled={index <= 0}>
              Previous question
            </Button>
            <span className="figures">{index >= 0 ? `${index + 1} of ${shown.length}` : ""}</span>
            <Button onPress={() => step(1)} isDisabled={index < 0 || index >= shown.length - 1}>
              Next question
            </Button>
          </div>
        </>
      ) : selection.q ? (
        <p>This question isn't in the record. Choose one from the group.</p>
      ) : (
        <List {...props} />
      )}
    </div>
  );
}
