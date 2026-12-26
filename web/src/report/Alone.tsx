// The report for a run of one release: how good its answers are, where they go wrong, which
// questions failed, how fast and at what cost, and how that was measured.
import { Link } from "@tanstack/react-router";
import { useState } from "react";
import { Button } from "react-aria-components/Button";
import { ToggleButton } from "react-aria-components/ToggleButton";
import { ToggleButtonGroup } from "react-aria-components/ToggleButtonGroup";
import { Page } from "../app/Page";
import { useScope } from "../app/scope";
import { figure, range, Whisker } from "../evidence/Stages";
import { count, marginPoints, measure, moment, NOT_MEASURED, percent } from "../lib/format";
import { changed } from "../lib/gate";
import type { Question, Report } from "../lib/types";
import { lowerIsBetter, metricName, SETS, STAND_IN, STAND_IN_MEANS } from "../lib/words";
import { pct } from "../ui/marks";
import { Section } from "../ui/Section";
import { Share } from "../ui/Share";
import "../styles/share.css";
import { Checks } from "./Sections";
import { FAULT, type Fault, failed, faultOf, faults, groups, overall, sides } from "./single";

export interface AloneProps {
  report: Report;
  questions: Question[];
  group: string | undefined;
  fault: string | undefined;
  onFilter: (next: { group?: string; fault?: string }) => void;
}

const PAGE = 25;

const Ticks = () => (
  <span className="share-ticks" aria-hidden="true">
    <span>0</span>
    <span>50%</span>
    <span>100%</span>
  </span>
);

function Answer({ report }: { report: Report }) {
  const { run, names } = report;
  const all = overall(report);
  const both = sides(report);
  const stand = run.data === "fixture";
  const set = SETS[run.test_set] ?? run.test_set;
  const unfinished = run.state !== "complete";
  const title = stand
    ? "Not tested with a real model yet."
    : all.share === null
      ? "No score yet."
      : both
        ? `${percent(both.answer.share)} answered right. ${percent(both.decline.share)} rightly declined.`
        : `${percent(all.share)} of answers are right.`;
  return (
    <header className="alone-answer">
      <h1>{title}</h1>
      <p className="alone-said">
        Release {names.live} {unfinished ? "has been" : "was"} asked {count(all.questions)} {set}
        {all.right === null || stand
          ? "."
          : both
            ? `. It answered ${count(both.answer.right)} of ${count(both.answer.questions)} right, and declined ${count(both.decline.right)} of the ${count(both.decline.questions)} it should decline. Together, ${percent(all.share)} are right.`
            : ` and got ${count(all.right)} right.`}
        {!stand && all.lower !== null && all.upper !== null && (
          <>
            {" "}
            With 95% confidence the true share is {percent(all.lower)} to {percent(all.upper)}.
          </>
        )}
      </p>
      {stand && <p className="alone-caveat">{STAND_IN_MEANS}</p>}
      {!stand && both && all.share !== null && (
        <p className="alone-caveat">
          For comparison, declining every question would get {percent(both.decline.questions / all.questions)}{" "}
          right.
        </p>
      )}
      {unfinished && (
        <p className="alone-caveat">
          {run.state === "running" || run.state === "queued"
            ? "The run is still going, so these figures will change."
            : `The run stopped early. ${run.incomplete_reason ?? ""}`}
        </p>
      )}
      {!stand && run.accepted_share_bp < 10_000 && (
        <p className="alone-caveat">
          People have accepted {percent(run.accepted_share_bp / 10_000)} of these questions, so some expected
          answers may be wrong.
        </p>
      )}
      {!stand && (
        <div className="alone-axis">
          <Share value={all.share} lower={all.lower} upper={all.upper} />
          <Ticks />
        </div>
      )}
    </header>
  );
}

function Groups({
  report,
  group,
  onPick,
}: {
  report: Report;
  group: string | undefined;
  onPick: (g: string) => void;
}) {
  return (
    <table className="compact weak">
      <thead>
        <tr>
          <th>Group of questions</th>
          <th className="weak-plot">
            <span className="sr-only">Share right, on a line from none to all</span>
            <Ticks />
          </th>
          <th>Right</th>
          <th>Questions</th>
        </tr>
      </thead>
      <tbody>
        {groups(report).map((r) => (
          <tr
            key={r.group}
            data-few={r.state === "too_few" || undefined}
            data-on={r.group === group || undefined}
          >
            <th scope="row">
              <Button className="link" aria-pressed={r.group === group} onPress={() => onPick(r.group)}>
                {r.label}
              </Button>
              {r.critical && <span className="path-name">Critical</span>}
              {r.state === "too_few" && <span className="path-name">Too few to judge</span>}
            </th>
            <td className="weak-plot">
              <Share value={r.live} />
            </td>
            <td className="figures">{percent(r.live)}</td>
            <td className="figures">{count(r.questions)}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

function Measures({ report }: { report: Report }) {
  const rows = report.stage_metrics.live.filter((m) => m.group === "all");
  if (!rows.length) return <p>{NOT_MEASURED}</p>;
  return (
    <table className="compact stages">
      <thead>
        <tr>
          <th>Measure</th>
          <th className="stage-plot">
            <span className="sr-only">Value and interval, on a line from none to all</span>
            <Ticks />
          </th>
          <th className="with-range">Value</th>
          <th>Units</th>
        </tr>
      </thead>
      <tbody>
        {rows.map((m) => (
          <tr key={m.metric}>
            <th scope="row">
              {metricName(m.metric, m.k)}
              {lowerIsBetter(m.metric) && <span className="path-name">Lower is better</span>}
            </th>
            <td className="stage-plot" aria-hidden="true">
              <Whisker of="live" m={m} />
            </td>
            <td className="figures">
              <strong>{figure(m)}</strong>
              <span className="range">{range(m)}</span>
            </td>
            <td className="figures">{m.value === null ? "" : count(m.units)}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

function Said({ q }: { q: Question }) {
  if (q.live.verdict === "failed") return <>The request failed</>;
  if (q.live.verdict === "unclear")
    return <>{q.live.read ? `“${q.live.read}”, unclear` : "Couldn't be read. A person should check it."}</>;
  if (q.live.declined) return <>Declined to answer</>;
  if (q.should_refuse) return <>Gave an answer</>;
  return <>{q.live.read || "No answer that could be read"}</>;
}

function Failures({ report, questions, group, fault, onFilter }: AloneProps) {
  const { domain } = useScope();
  const [shown, setShown] = useState(PAGE);
  const wrong = failed(questions);
  const inGroup = wrong.filter((q) => !group || q.groups.includes(group));
  const list = inGroup.filter((q) => !fault || faultOf(q) === fault);
  const tally = faults(inGroup);
  const most = Math.max(1, ...tally.map((t) => t.count));
  const label = report.rows.find((r) => r.group === group)?.label;
  const all = overall(report);
  const missed = all.right === null ? null : all.questions - all.right;

  if (!wrong.length)
    return (
      <Section id="where" title="Where do wrong answers go wrong?">
        <p>
          {missed === 0 || missed === null
            ? "No question failed."
            : "The failed questions rest on documents you can't read, so none are listed."}
        </p>
      </Section>
    );
  return (
    <>
      <Section
        id="where"
        title="Where do wrong answers go wrong?"
        note={
          <p>
            The first step that lost the evidence, in the order an answer is made.
            {missed !== null &&
              wrong.length < missed &&
              ` You can read ${count(wrong.length)} of ${count(missed)}.`}
          </p>
        }
      >
        <ToggleButtonGroup
          aria-label="Steps that lost the answer"
          className="faults"
          selectionMode="single"
          selectedKeys={fault ? [fault] : []}
          onSelectionChange={(keys) => {
            const next = [...keys][0] as string | undefined;
            setShown(PAGE);
            onFilter({ ...(group && { group }), ...(next && { fault: next }) });
          }}
        >
          {tally.map((t) => (
            <ToggleButton key={t.key} id={t.key}>
              <span>{FAULT[t.key]}</span>
              <span className="fault-bar">
                <span style={{ width: pct((t.count / most) * 100) }} />
              </span>
              <span className="figures">{count(t.count)}</span>
            </ToggleButton>
          ))}
        </ToggleButtonGroup>
      </Section>
      <Section
        id="failed"
        title="Which questions failed?"
        note={
          <p>
            {count(list.length)} {list.length === 1 ? "question" : "questions"}
            {label && ` in ${label}`}
            {fault && `: ${(FAULT[fault as Fault] ?? fault).toLowerCase()}`}.
            {(group || fault) && (
              <>
                {" "}
                <Button className="link" onPress={() => onFilter({})}>
                  Show all {count(wrong.length)}
                </Button>
              </>
            )}
          </p>
        }
      >
        <table className="compact failures">
          <thead>
            <tr>
              <th>Question</th>
              <th>Expected</th>
              <th>It said</th>
              <th>Lost at</th>
            </tr>
          </thead>
          <tbody>
            {list.slice(0, shown).map((q) => (
              <tr key={q.question_id}>
                <th scope="row">
                  {q.live.trace_id ? (
                    <Link
                      to="/d/$domain/traces/$trace"
                      params={{ domain: domain.slug, trace: q.live.trace_id }}
                    >
                      {q.question}
                    </Link>
                  ) : (
                    q.question
                  )}
                  {/* Test sets repeat wordings, so the ID says which one this is. */}
                  <span className="path-name">{q.question_id}</span>
                </th>
                <td>{q.expected || "Not recorded"}</td>
                <td>
                  <Said q={q} />
                </td>
                <td>{FAULT[faultOf(q)]}</td>
              </tr>
            ))}
          </tbody>
        </table>
        {list.length > shown && (
          <Button className="button" onPress={() => setShown(shown + PAGE * 4)}>
            Show {count(Math.min(PAGE * 4, list.length - shown))} more of {count(list.length - shown)}
          </Button>
        )}
      </Section>
    </>
  );
}

function Speed({ report }: { report: Report }) {
  const { on_time } = report;
  return (
    <>
      <table className="compact">
        <thead>
          <tr>
            <th>Per answer</th>
            <th>This run</th>
            <th>Budget</th>
          </tr>
        </thead>
        <tbody>
          {report.speed_cost.map((s) => (
            <tr key={s.measure}>
              <th scope="row">{s.measure}</th>
              <td className="figures">{measure(s.live, s.unit)}</td>
              <td className="figures">{s.budget === null ? "None set" : measure(s.budget, s.unit)}</td>
            </tr>
          ))}
        </tbody>
      </table>
      {on_time?.live != null && (
        <p className="sub">
          {percent(on_time.live)} of questions were answered within {measure(on_time.budget_ms, "ms")}.
        </p>
      )}
    </>
  );
}

function Measured({ report }: { report: Report }) {
  const { run, config } = report;
  const items: [string, React.ReactNode][] = [
    ["Test set", `${SETS[run.test_set] ?? run.test_set}, version ${run.test_set_version.slice(0, 12)}`],
    ["Written by a model", percent(run.generated_share_bp / 10_000)],
    ["Accepted by a person", percent(run.accepted_share_bp / 10_000)],
    [
      "Scored by",
      run.judge_version ? `Code, with judge ${run.judge_version} beside it` : "Code. No judge was used.",
    ],
    ["Times the sealed set was looked at", count(run.sealed_looks)],
    ...(run.test_set === "sealed"
      ? [
          [
            "People who had read these sealed questions",
            run.sealed_readers === undefined ? "Not recorded" : count(run.sealed_readers),
          ] as [string, string],
        ]
      : []),
    [
      "Critical groups",
      config?.critical_groups
        .map(
          (g) =>
            `${report.rows.find((r) => r.group === g.group)?.label ?? g.group}, margin ${marginPoints(g.margin_bp)}`,
        )
        .join("; ") || "None",
    ],
    ["Settings not built in", config ? changed(config, run.gate_changed) : "Not recorded"],
    ["Started", moment(run.started_at)],
    ["Finished", moment(run.finished_at)],
    ["Run cost", measure(run.cost_nano, "nano_usd")],
    ["Answers with a complete trace", percent(run.trace_complete_bp / 10_000)],
    ["Hardware", run.data === "fixture" ? `${STAND_IN}. ${run.hardware}` : run.hardware],
    ["Versions", `Code ${run.code_version}, metric ${run.metric_version}, seed ${run.seed}`],
    ["Run ID", <code key="run">{run.run_id}</code>],
    ["Test set version", <code key="set">{run.test_set_version}</code>],
  ];
  return (
    <div className="measured alone-measured">
      <dl>
        {items.map(([term, value]) => (
          <div key={term}>
            <dt>{term}</dt>
            <dd>{value}</dd>
          </div>
        ))}
      </dl>
    </div>
  );
}

export function Alone(props: AloneProps) {
  const { report, group, onFilter } = props;
  const { domain } = useScope();
  const { run, names } = report;
  const exportJson = () => {
    const link = document.createElement("a");
    link.href = URL.createObjectURL(
      new Blob([JSON.stringify(report, null, 2)], { type: "application/json" }),
    );
    link.download = `run-report-${run.run_id}.json`;
    link.click();
    URL.revokeObjectURL(link.href);
  };
  return (
    <Page
      crumbs={[
        { label: "Reports", to: `/d/${domain.slug}/reports` },
        { label: `Release ${names.live} on ${SETS[run.test_set] ?? run.test_set}` },
      ]}
      commands={[{ id: "json", section: "Export", label: "Download the report as JSON", run: exportJson }]}
    >
      <Answer report={report} />
      <Section id="weak" title="Where is it weakest?" note={<p>Share right in each group of questions.</p>}>
        <Groups
          report={report}
          group={group}
          onPick={(g) => {
            onFilter(g === group ? {} : { group: g });
            document.getElementById("where")?.scrollIntoView({ block: "start" });
          }}
        />
      </Section>
      <Failures {...props} />
      {run.test_set === "dev" && run.state === "complete" && (
        <Section id="refusal" title="Where should it refuse?">
          <p>
            <Link to="/d/$domain/reports/$run/refusal" params={{ domain: domain.slug, run: run.run_id }}>
              See what every refusal line would have done with these answers
            </Link>
          </p>
        </Section>
      )}
      <Section
        id="stages"
        title="How did each step do?"
        note={<p>Each measure over the questions it applies to, with 95% intervals.</p>}
      >
        <Measures report={report} />
      </Section>
      <div className="duo duo-checks">
        <Section id="checks" title="Did the hard checks pass?">
          <Checks report={report} />
        </Section>
        <Section id="cost" title="How fast, and at what cost?">
          <Speed report={report} />
        </Section>
      </div>
      <Section id="measured" title="How was this measured?">
        <Measured report={report} />
      </Section>
    </Page>
  );
}
