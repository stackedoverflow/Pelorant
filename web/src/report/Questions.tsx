import { Link } from "@tanstack/react-router";
import { Button } from "react-aria-components/Button";
import { Header, ListBox, ListBoxItem, ListBoxSection } from "react-aria-components/ListBox";
import { ToggleButton } from "react-aria-components/ToggleButton";
import { ToggleButtonGroup } from "react-aria-components/ToggleButtonGroup";
import { count, interval, measure, NOT_MEASURED, percent, points } from "../lib/format";
import { LATENCY, notJudged, type PlotRow } from "../lib/series";
import type { Change, Question, Questions, Report, Side } from "../lib/types";
import { changeName, LOST, type LostKey, lostKey, NOT_COMPARED, releases } from "../lib/words";
import Inspector, { type Crumb } from "../ui/Inspector";
import { ReleaseMark } from "../ui/marks";
import { listed, ORDER, type Selection } from "./selection";

export interface PanelProps {
  report: Report;
  questions: Questions;
  row: PlotRow;
  selection: Selection;
  docked: boolean;
  onSelect: (next: Selection | undefined) => void;
  traceHref?: (id: string) => string;
}

const SIDE = {
  right: "✓ Right",
  wrong: "✕ Wrong",
  unclear: "? Unclear",
  failed: "✕ Failed",
  not_run: "Not run",
};
const MARK = {
  right: "Marked right",
  wrong: "Marked wrong",
  unclear: "Marked unclear",
  failed: "Request failed",
  not_run: "Not run",
};
const STAGES = ["Search", "Access rules", "Reranking", "Prompt", "Deciding to answer", "Writing"];
const STAGE_OF: Partial<Record<LostKey, number>> = {
  retrieval: 0,
  access: 1,
  reranking: 2,
  packing: 3,
  answered: 4,
  declined: 4,
  generation: 5,
};

function Answer({
  of,
  name,
  side,
  judged,
  traceHref,
}: {
  of: "live" | "candidate";
  name: string;
  side: Side;
  judged: boolean;
  traceHref: ((id: string) => string) | undefined;
}) {
  return (
    <div className="answer">
      <h4>
        <ReleaseMark of={of} /> {name}
      </h4>
      <p className={`answer-verdict${judged ? ` is-${side.verdict}` : ""}`}>
        {(judged ? SIDE : MARK)[side.verdict]}
      </p>
      <p className="read">{side.read || NOT_MEASURED}</p>
      <p className="trace">
        Trace{" "}
        {side.trace_id && traceHref ? (
          <Link to={traceHref(side.trace_id)}>why it said this</Link>
        ) : (
          <code>{side.trace_id ?? "not recorded"}</code>
        )}
      </p>
    </div>
  );
}

function Detail({
  report,
  question,
  traceHref,
}: {
  report: Report;
  question: Question;
  traceHref: ((id: string) => string) | undefined;
}) {
  const key = lostKey(question);
  const judged = !notJudged(report);
  const at = key === null ? undefined : STAGE_OF[key];
  const { Live, Next, next } = releases(report);
  const groups = question.groups.map((g) => report.rows.find((r) => r.group === g)?.label ?? g);
  return (
    <article className="question" data-judged={judged}>
      <p className="eyebrow">{[changeName(question.change, judged), ...groups].join(" · ")}</p>
      <h3>{question.question}</h3>
      <dl className="expected">
        <dt>Expected</dt>
        <dd>{question.expected}</dd>
      </dl>
      <div className="answers">
        <Answer of="live" name={Live} side={question.live} judged={judged} traceHref={traceHref} />
        <Answer of="candidate" name={Next} side={question.candidate} judged={judged} traceHref={traceHref} />
      </div>
      {question.not_compared_because && <p>{NOT_COMPARED[question.not_compared_because]}</p>}
      {key !== null && (
        <>
          <h4>{judged ? `Where ${next} lost it` : "Where the judge's wrong mark points"}</h4>
          <p className="lost">{LOST[key]}</p>
          {at !== undefined && (
            <ol className="stage-line">
              {STAGES.map((name, i) => (
                <li key={name} data-state={i < at ? "passed" : i === at ? "lost" : "after"}>
                  {name}
                  <span className="sr-only">
                    {i < at ? ", passed" : i === at ? ", stopped here" : ", after that"}
                  </span>
                </li>
              ))}
            </ol>
          )}
        </>
      )}
    </article>
  );
}

function List({ report, questions, row, selection, onSelect }: PanelProps) {
  const { all, shown } = listed(questions, selection);
  const skipped = all.filter((q) => q.change === "not_compared").length;
  const compared = all.length - skipped;
  const tally = new Map<LostKey, number>();
  for (const q of all) {
    const key = q.change === "not_compared" ? null : lostKey(q);
    if (key) tally.set(key, (tally.get(key) ?? 0) + 1);
  }
  const lost = [...tally].sort((a, b) => b[1] - a[1]);
  const judged = !notJudged(report);
  const counted = row.questions;

  return (
    <>
      {lost.length > 0 && (
        <div className="tally">
          <h3 id="tally">{judged ? "Where did it go wrong?" : "Where do the judge's wrong marks point?"}</h3>
          <ToggleButtonGroup
            aria-labelledby="tally"
            selectionMode="single"
            selectedKeys={selection.lost ? [selection.lost] : []}
            onSelectionChange={(keys) =>
              onSelect({ row: selection.row, lost: [...keys][0] as LostKey | undefined })
            }
          >
            {lost.map(([key, n]) => (
              <ToggleButton key={key} id={key}>
                <span>{LOST[key]}</span>
                <span className="bar" style={{ width: `${(n / (lost[0]?.[1] ?? 1)) * 100}%` }} />
                <span className="figures">{count(n)}</span>
              </ToggleButton>
            ))}
          </ToggleButtonGroup>
        </div>
      )}
      <p className="coverage">
        {counted === null || compared >= counted
          ? `${count(compared)} compared questions.`
          : `The record lists ${count(compared)} of the ${count(counted)} compared questions, including every ${judged ? "newly broken one" : "one marked down"}.`}
        {skipped > 0 && ` ${count(skipped)} more were not compared.`}
      </p>
      {selection.change && (
        <p className="coverage">
          Showing “{changeName(selection.change, judged).toLowerCase()}” only.{" "}
          <Button className="link" onPress={() => onSelect({ row: selection.row })}>
            Show all
          </Button>
        </p>
      )}
      <ListBox
        aria-label={`Questions, ${changeName("introduced", judged).toLowerCase()} first`}
        className="questions"
        onAction={(key) => onSelect({ ...selection, q: String(key) })}
        renderEmptyState={() => <p>No questions to show.</p>}
      >
        {ORDER.map((change: Change) => {
          const group = shown.filter((q) => q.change === change);
          return group.length === 0 ? null : (
            <ListBoxSection key={change} id={change}>
              <Header>
                {changeName(change, judged)} <span className="figures">{count(group.length)}</span>
              </Header>
              {group.map((q) => {
                const key = lostKey(q);
                const why = q.not_compared_because ? NOT_COMPARED[q.not_compared_because] : key && LOST[key];
                return (
                  <ListBoxItem key={q.question_id} id={q.question_id} textValue={q.question}>
                    <span className="q-text">{q.question}</span>
                    {why && <span className="q-lost">{why}</span>}
                  </ListBoxItem>
                );
              })}
            </ListBoxSection>
          );
        })}
      </ListBox>
    </>
  );
}

export default function QuestionPanel(props: PanelProps) {
  const { report, questions, row, selection, docked, onSelect } = props;
  const { shown } = listed(questions, selection);
  const index = shown.findIndex((q) => q.question_id === selection.q);
  const question = questions.items.find((q) => q.question_id === selection.q);
  const step = (by: number) => {
    const next = shown[index + by];
    if (next) onSelect({ ...selection, q: next.question_id });
  };
  const { Live, Next } = releases(report);
  const speed = report.speed_cost.find((s) => s.unit === "ms");
  const { q: _, ...list } = selection;
  const path: Crumb[] = [
    { label: Next, go: () => onSelect(undefined) },
    selection.q ? { label: row.label, go: () => onSelect(list) } : { label: row.label },
    ...(selection.q ? [{ label: "Question" }] : []),
  ];

  return (
    <Inspector
      label="Questions behind the row"
      docked={docked}
      path={path}
      title={row.label}
      level={`${selection.row}/${selection.q ?? ""}`}
      onClose={() => onSelect(undefined)}
    >
      <p className="group-line figures">
        {row.live !== null && (
          <span>
            <ReleaseMark of="live" /> {percent(row.live)} → <ReleaseMark of="candidate" />{" "}
            {percent(row.candidate)}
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
          The record doesn't list times question by question. At the 95th percentile, {Live.toLowerCase()}{" "}
          took {measure(speed?.live ?? null, "ms")} and {Next.toLowerCase()}{" "}
          {measure(speed?.candidate ?? null, "ms")}.
        </p>
      ) : question ? (
        <>
          <Detail report={report} question={question} traceHref={props.traceHref} />
          <div className="steps">
            <Button className="button" onPress={() => step(-1)} isDisabled={index <= 0}>
              Previous question
            </Button>
            <span className="figures">{index >= 0 ? `${index + 1} of ${shown.length}` : ""}</span>
            <Button
              className="button"
              onPress={() => step(1)}
              isDisabled={index < 0 || index >= shown.length - 1}
            >
              Next question
            </Button>
          </div>
        </>
      ) : selection.q ? (
        <p>This question isn't in the record. Choose one from the group.</p>
      ) : (
        <List {...props} />
      )}
    </Inspector>
  );
}
