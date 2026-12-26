// Where should it refuse? The scores of the questions that should be answered and of those that
// should be refused, on one line, with the refusal line to drag across them.
import { getRouteApi, Link } from "@tanstack/react-router";
import { useState } from "react";
import { Button } from "react-aria-components/Button";
import type { RefusalLine } from "../../../contracts/api";
import { Page } from "../app/Page";
import { can, useScope } from "../app/scope";
import { count, points as inPoints } from "../lib/format";
import { score } from "../lib/say";
import type { Question } from "../lib/types";
import { SETS, STAND_IN_MEANS } from "../lib/words";
import { pct } from "../ui/marks";
import { Section } from "../ui/Section";
import { type Counted, changes, indexAt, type Point, stacked, startAt } from "./model";
// The same order as report/routes.tsx: the build keeps one order for both screens.
import "../styles/report.css";
import "../styles/alone.css";
import "../styles/refusal.css";

const route = getRouteApi("/d/$domain/reports/$run/refusal");
const MILLION = 1_000_000;
const BINS = 90;
const at = (millionths: number) => pct((Math.min(millionths, MILLION) / MILLION) * 100);

function Lane({ title, points, line }: { title: string; points: Point[]; line: number }) {
  const { domain } = useScope();
  const dots = stacked(points, BINS);
  const tall = Math.max(4, ...dots.map((d) => d.level + 1));
  return (
    <div className="score-lane">
      <h2>
        {title} <span className="figures">{count(points.length)}</span>
      </h2>
      <div className="score-lane-dots" style={{ height: `calc(${tall} * var(--dot-step) + var(--space-2))` }}>
        {dots.map(({ point: p, level }) => (
          // The lists under the counts are the keyboard's way in, so 240 dots aren't 240 stops.
          <Link
            key={p.question_id}
            to="/d/$domain/traces/$trace"
            params={{ domain: domain.slug, trace: p.trace_id }}
            tabIndex={-1}
            aria-hidden="true"
            className="dot-link"
            data-right={p.right || undefined}
            data-refused={p.score < line || undefined}
            title={`${p.question_id}: ${score(p.score)}, ${p.right ? "right" : "wrong"} as tested`}
            style={{ left: at(p.score), bottom: `calc(${level} * var(--dot-step))` }}
          />
        ))}
      </div>
    </div>
  );
}

function Plot({ data, index, onIndex }: { data: RefusalLine; index: number; onIndex: (i: number) => void }) {
  const lines = data.lines as Counted[];
  const line = lines[index]?.line ?? 0;
  const last = data.lines.length - 1;
  const go = (i: number) => onIndex(Math.max(0, Math.min(last, i)));
  const drag = (e: React.PointerEvent<HTMLDivElement>) => {
    const box = e.currentTarget.getBoundingClientRect();
    onIndex(indexAt(lines, ((e.clientX - box.left) / box.width) * MILLION));
  };
  const steps: Record<string, number> = {
    ArrowLeft: -1,
    ArrowDown: -1,
    ArrowRight: 1,
    ArrowUp: 1,
    PageDown: -10,
    PageUp: 10,
  };
  const counts = lines[index] as Counted;
  return (
    <div
      className="refusal-plot"
      onPointerDown={(e) => {
        // A press on a dot opens its trace instead of moving the line.
        if ((e.target as HTMLElement).closest("a")) return;
        e.currentTarget.setPointerCapture(e.pointerId);
        drag(e);
      }}
      onPointerMove={(e) => e.currentTarget.hasPointerCapture(e.pointerId) && drag(e)}
    >
      <div
        role="slider"
        tabIndex={0}
        className="refusal-line"
        style={{ left: at(line) }}
        data-side={line > 0.8 * MILLION ? "left" : undefined}
        aria-label="Refusal line"
        aria-valuemin={0}
        aria-valuemax={last}
        aria-valuenow={index}
        aria-valuetext={`${score(line)}: ${count(counts.right)} right, ${count(counts.wrong_shown)} wrong answers shown, ${count(counts.wrongly_refused)} wrongly refused`}
        onKeyDown={(e) => {
          if (e.key === "Home") go(0);
          else if (e.key === "End") go(last);
          else if (steps[e.key] !== undefined) go(index + (steps[e.key] as number));
          else return;
          e.preventDefault();
        }}
      >
        <span>Refuse under {score(line)}</span>
      </div>
      <Lane title="Should be answered" points={data.points.filter((p) => !p.should_refuse)} line={line} />
      <Lane title="Should be refused" points={data.points.filter((p) => p.should_refuse)} line={line} />
      {data.lowest_line !== null && (
        <span className="not-judged" style={{ width: at(data.lowest_line) }}>
          Not judged under {score(data.lowest_line)}
        </span>
      )}
      <span className="refusal-axis" aria-hidden="true">
        {[0, 0.25, 0.5, 0.75, 1].map((v) => (
          <span key={v} style={{ left: pct(v * 100) }}>
            {v}
          </span>
        ))}
      </span>
    </div>
  );
}

const ROWS = [
  ["right", "Right", "more"],
  ["wrong_shown", "Wrong answers shown", "fewer"],
  ["wrongly_refused", "Refused though it should answer", "fewer"],
  ["failed", "Request failed", "fewer"],
] as const;

function Counts({ data, chosen }: { data: RefusalLine; chosen: Counted }) {
  return (
    <table className="compact line-counts">
      <caption>
        Counted on every question, including those the suggestion was picked from, so these read better than a
        line would do on new questions.
      </caption>
      <thead>
        <tr>
          <th>Of {count(data.questions)} questions</th>
          <th>{data.line_now === null ? "As tested, no line" : `As tested, ${score(data.line_now)}`}</th>
          <th>At {score(chosen.line)}</th>
          <th>Change</th>
        </tr>
      </thead>
      <tbody>
        {ROWS.map(([key, label, good]) => {
          const by = chosen[key] - data.now[key];
          const better = by === 0 ? undefined : by > 0 === (good === "more");
          return (
            <tr key={key}>
              <th scope="row">{label}</th>
              <td className="figures">{count(data.now[key])}</td>
              <td className="figures">
                <strong>{count(chosen[key])}</strong>
              </td>
              <td className="figures" data-better={better}>
                {by === 0 ? "No change" : `${count(Math.abs(by))} ${by > 0 ? "more" : "fewer"}`}
              </td>
            </tr>
          );
        })}
      </tbody>
    </table>
  );
}

const SHOWN = 8;

function Behind({ title, points, texts }: { title: string; points: Point[]; texts: Map<string, string> }) {
  const { domain } = useScope();
  const [all, setAll] = useState(false);
  return (
    <div>
      <h3>
        {title} <span className="figures">{count(points.length)}</span>
      </h3>
      {points.length === 0 ? (
        <p className="sub">None.</p>
      ) : (
        <ul className="behind-list">
          {(all ? points : points.slice(0, SHOWN)).map((p) => (
            <li key={p.question_id}>
              <Link to="/d/$domain/traces/$trace" params={{ domain: domain.slug, trace: p.trace_id }}>
                {texts.get(p.question_id) ?? p.question_id}
              </Link>
              <span className="path-name">
                {p.question_id}, scored {score(p.score)}
              </span>
            </li>
          ))}
        </ul>
      )}
      {!all && points.length > SHOWN && (
        <Button className="link" onPress={() => setAll(true)}>
          Show all {count(points.length)}
        </Button>
      )}
    </div>
  );
}

function title(data: RefusalLine) {
  const best = data.suggested;
  if (data.data === "fixture") return "No line can be chosen from a stand-in model.";
  if (!best) return "No line can be suggested.";
  if (!best.clear)
    return `No refusal line is clearly better than ${data.line_now === null ? "none" : "the one it has"}.`;
  return `Refusing under ${score(best.line)} gets more answers right.`;
}

/** The gain was measured on held-out questions, so it is told apart from the counts, which weren't. */
function Gain({ best }: { best: NonNullable<RefusalLine["suggested"]> }) {
  return (
    <p className="alone-said">
      {best.clear ? (
        <>
          On questions held back from the choice, a line picked this way got {inPoints(best.gain)} points more
          answers right. With 95% confidence the gain is between {inPoints(best.lower)} and{" "}
          {inPoints(best.upper)} points.
        </>
      ) : (
        <>
          That is an answer, not a fault. On questions held back from the choice, a line changes right answers
          by somewhere between {inPoints(best.lower)} and {inPoints(best.upper)} points, and a small gain
          takes more questions to show. You can still choose a line, for instance to show fewer wrong answers.
        </>
      )}
    </p>
  );
}

export default function Refusal() {
  const { data, questions } = route.useLoaderData() as { data: RefusalLine; questions: Question[] };
  const scope = useScope();
  const { domain } = scope;
  const { run } = route.useParams();
  const [index, setIndex] = useState(() => startAt(data));
  const lines = data.lines as Counted[];
  const chosen = lines[index];
  const texts = new Map(questions.map((q) => [q.question_id, q.question]));
  const { saved, lost } = changes(data, chosen?.line ?? 0);
  const best = data.suggested;
  const stand = data.data === "fixture";
  return (
    <Page
      crumbs={[
        { label: "Reports", to: `/d/${domain.slug}/reports` },
        { label: `Release ${data.release.number} on ${SETS.dev}`, to: `/d/${domain.slug}/reports/${run}` },
        { label: "Refusal line" },
      ]}
    >
      <header className="alone-answer">
        <h1>{title(data)}</h1>
        {stand ? <p className="alone-caveat">{STAND_IN_MEANS}</p> : best && <Gain best={best} />}
        {data.out_of_reach > 0 && (
          <p className="alone-caveat">
            {count(data.out_of_reach)} {data.out_of_reach === 1 ? "question rests" : "questions rest"} on
            documents you can't open. Every number here leaves them out.
          </p>
        )}
        {data.without_score > 0 && (
          <p className="alone-caveat">
            {count(data.without_score)} of {count(data.questions)} questions have no score, so no line changes
            them. They are counted below and not drawn.
          </p>
        )}
      </header>
      {!chosen ? (
        <p>No question in this run has a score, so there is no line to choose.</p>
      ) : (
        <>
          <Plot data={data} index={index} onIndex={setIndex} />
          <p className="refusal-key">
            <span className="dot-key" data-right /> Right as tested
            <span className="dot-key" /> Wrong as tested
          </p>
          <Counts data={data} chosen={chosen} />
          <p className="refusal-actions">
            {best && index !== indexAt(lines, best.line) && (
              <Button className="button" onPress={() => setIndex(indexAt(lines, best.line))}>
                Back to the suggested line
              </Button>
            )}
            {can(scope, "release.create") && chosen.line !== data.line_now && !stand && (
              <Link
                className="button primary"
                to="/d/$domain/releases"
                params={{ domain: domain.slug }}
                search={{ line: chosen.line }}
              >
                Use {score(chosen.line)} in a new release
              </Link>
            )}
          </p>
          <Section id="behind" title="What would this line change?">
            <div className="behind-two">
              <Behind title="Wrong answers it would stop" points={saved} texts={texts} />
              <Behind title="Right answers it would lose" points={lost} texts={texts} />
            </div>
          </Section>
        </>
      )}
    </Page>
  );
}
