import { Link } from "@tanstack/react-router";
import { Suspense, useCallback, useEffect, useMemo, useState, useSyncExternalStore } from "react";
import { Button } from "react-aria-components/Button";
import { Plot } from "../evidence/Plot";
import { Stages } from "../evidence/Stages";
import { REPORTS, STATE_NAMES } from "../lib/data";
import { count } from "../lib/format";
import { scaleFor } from "../lib/scale";
import { ALL, decidingSeries, gatedKeys, notJudged, plotRows } from "../lib/series";
import type { Change, Questions, Report } from "../lib/types";
import { verdict as buildVerdict, plain } from "../lib/verdict";
import { metricName, releases, STAND_IN_MEANS } from "../lib/words";
import type { Command } from "../ui/CommandMenu";
import { later } from "../ui/later";
import { PickMenu } from "../ui/PickMenu";
import { Section } from "../ui/Section";
import { type Rail, Shell, useAppearance } from "../ui/Shell";
import { ChangedAnswers } from "./Changes";
import { Checks, Cost, Measured, Settings } from "./Sections";
import type { Selection } from "./selection";
import { Verdict } from "./Verdict";
import { Why } from "./Why";

// Loaded apart from the main script, and fetched ahead in idle time so a click doesn't wait.
const History = later(() => import("../evidence/History"));
const QuestionPanel = later(() => import("./Questions"));
const CommandMenu = later(() => import("../ui/CommandMenu"));
const TableView = later(() => import("../evidence/TableView"));

export interface Search extends Partial<Selection> {
  view?: "table";
  look?: number;
}

const WIDE = "(min-width: 1200px)";
function useWide() {
  return useSyncExternalStore(
    (changed) => {
      const query = matchMedia(WIDE);
      query.addEventListener("change", changed);
      return () => query.removeEventListener("change", changed);
    },
    () => matchMedia(WIDE).matches,
  );
}

export function ReportScreen({
  id,
  report,
  questions,
  search,
  onSearch,
  onReport,
  rail,
  traceHref,
  releaseLinks = [],
}: {
  id: string;
  report: Report;
  questions: Questions;
  search: Search;
  onSearch: (next: Search, replace?: boolean) => void;
  onReport: (id: string) => void;
  /** Given for a real run. An example report names its own scope. */
  rail?: Rail;
  traceHref?: (traceId: string) => string;
  releaseLinks?: { side: "live" | "candidate"; href: string }[];
}) {
  const [hoverRow, setHoverRow] = useState<string>();
  const [preview, setPreview] = useState<number>();
  const [series, setSeries] = useState<string>();
  const [commands, setCommands] = useState(false);
  // The verdict lands once. Later redraws of the plot don't repeat it.
  const [landed, setLanded] = useState(false);
  const appearance = useAppearance();
  const wide = useWide();

  const looks = report.decision?.looks ?? [];
  const chosen =
    search.look !== undefined && search.look < looks.length ? Math.max(1, search.look) : looks.length;
  const look = preview ?? chosen;
  const replaying = look < looks.length;
  const rows = useMemo(() => plotRows(report, replaying ? look : undefined), [report, look, replaying]);
  const everyRow = [...rows.gated, ...rows.context];

  // The ruler comes from the whole record, so replaying moves the marks and never the ruler.
  const scale = useMemo(() => {
    const final = plotRows(report);
    return scaleFor(
      [...final.gated, ...final.context]
        .flatMap((r) => [r.lower, r.upper, r.estimate, r.line, r.alarm])
        .filter((v) => v !== null),
    );
  }, [report]);

  const verdict = buildVerdict(report);
  const names = releases(report);
  const selected = search.row ? everyRow.find((r) => r.key === search.row) : undefined;
  const table = search.view === "table";
  const keys = looks.length ? gatedKeys(report) : [];
  const chosenSeries = series ?? keys.find((k) => k === search.row) ?? decidingSeries(report);

  const select = useCallback(
    (next: Selection | undefined) => {
      const { row: _r, q: _q, lost: _l, change: _c, ...rest } = search;
      const closing = next === undefined ? search.row : undefined;
      const picked = next && (Object.fromEntries(Object.entries(next).filter(([, v]) => v)) as Search);
      onSearch({ ...rest, ...picked });
      // Closing hands focus back to the row it came from.
      if (closing) {
        requestAnimationFrame(() => document.querySelector<HTMLElement>(`[data-row="${closing}"]`)?.focus());
      }
    },
    [search, onSearch],
  );
  const open = useCallback((row: string) => select({ row }), [select]);
  const openChange = (change: Change) => select({ row: ALL, change });
  const setLook = useCallback(
    (next: number) => {
      const { look: _, ...rest } = search;
      onSearch(next < looks.length ? { ...rest, look: next } : rest, true);
    },
    [search, onSearch, looks.length],
  );
  const toggleTable = useCallback(() => {
    const { view: _, ...rest } = search;
    onSearch(table ? rest : { ...rest, view: "table" }, true);
  }, [search, onSearch, table]);

  useEffect(() => {
    const idle = window.requestIdleCallback ?? ((run: () => void) => setTimeout(run, 500));
    idle(() => {
      for (const part of [QuestionPanel, CommandMenu, TableView]) part.preload();
    });
  }, []);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key.toLowerCase() === "k" && (e.metaKey || e.ctrlKey)) {
        e.preventDefault();
        setCommands(true);
      }
      if (e.defaultPrevented || e.metaKey || e.ctrlKey || e.altKey) return;
      if ((e.target as HTMLElement).closest("input, textarea, [role=dialog], [role=menu]")) return;
      if (e.key === "t") toggleTable();
    };
    // Escape is read first, so a focused list can't swallow it.
    const onEscape = (e: KeyboardEvent) => {
      if (e.key !== "Escape" || !search.row) return;
      if ((e.target as HTMLElement).closest("[role=dialog], [role=menu]")) return;
      const { view: _v, look: _lk, q, ...selection } = search;
      select(q ? (selection as Selection) : undefined);
    };
    addEventListener("keydown", onKey);
    if (wide) addEventListener("keydown", onEscape, true);
    return () => {
      removeEventListener("keydown", onKey);
      removeEventListener("keydown", onEscape, true);
    };
  }, [toggleTable, select, search, wide]);

  const exportJson = () => {
    const link = document.createElement("a");
    link.href = URL.createObjectURL(
      new Blob([JSON.stringify(report, null, 2)], { type: "application/json" }),
    );
    link.download = `release-report-${report.run.run_id}.json`;
    link.click();
    URL.revokeObjectURL(link.href);
  };

  const jump = (label: string, target: string): Command => ({
    id: target,
    section: "Go to",
    label,
    run: () => document.getElementById(target)?.scrollIntoView({ block: "start" }),
  });
  const list: Command[] = [
    ...everyRow.map((r) => ({
      id: `row:${r.key}`,
      section: "Questions",
      label: `Open ${r.label}`,
      run: () => open(r.key),
    })),
    { id: "table", section: "View", label: table ? "Show the plot" : "Show the table", run: toggleTable },
    jump("The evidence", "evidence"),
    jump("The looks", "history"),
    jump("The conditions", "why"),
    jump("How this was measured", "measured"),
    { id: "print", section: "Export", label: "Print or save as PDF", run: () => print() },
    { id: "json", section: "Export", label: "Download the report as JSON", run: exportJson },
    ...appearance.items.map((t) => ({
      id: `theme:${t.id}`,
      section: "Appearance",
      label: t.id === "contrast" ? "Turn high contrast on or off" : `Theme: ${t.label.toLowerCase()}`,
      run: () => appearance.choose(t.id),
    })),
    ...(!rail && report.run.data === "fixture"
      ? REPORTS.filter((r) => r !== id).map((r) => ({
          id: `fixture:${r}`,
          section: "Fixture reports",
          label: `Open the fixture: ${STATE_NAMES[r] ?? r}`,
          run: () => onReport(r),
        }))
      : []),
  ];

  const { config, run, judge } = report;
  const uncalibrated = judge && !judge.calibrated;

  return (
    <Shell
      rail={
        rail ?? {
          organisation: report.names.organisation,
          domain: report.names.domain,
          nav: [{ label: "Release report", href: `/reports/${id}`, icon: "report", current: true }],
        }
      }
      appearance={appearance}
      onCommands={() => setCommands(true)}
      docked={wide && !!selected}
      fixture={!rail && run.data === "fixture"}
      landed={landed}
    >
      <main className="page" onAnimationEnd={(e) => e.animationName === "settle" && setLanded(true)}>
        <div className="title">
          {run.data === "fixture" && rail && <p className="notice">{STAND_IN_MEANS}</p>}
          {run.data === "fixture" && !rail && (
            <PickMenu
              className="fixture-mark"
              label="Fixture data"
              items={REPORTS.map((r) => ({ id: r, label: STATE_NAMES[r] ?? r }))}
              selected={[id]}
              onPick={onReport}
            />
          )}
          {rail ? (
            <nav aria-label="Path">
              <ol className="path">
                <li>
                  <Link to={rail.nav.find((n) => n.current)?.href ?? "/"}>Reports</Link>
                </li>
                <li>
                  <span aria-current="page">
                    {names.Next} against {names.live}
                  </span>
                </li>
              </ol>
            </nav>
          ) : (
            <p>
              <strong>{report.names.domain}</strong> {names.Next} against {names.live}
            </p>
          )}
          <div className="actions">
            {verdict.kind === "ready" && (
              <>
                <span className="unavailable" id="promote-why">
                  Promoting needs a server that doesn't exist yet.
                </span>
                <Button
                  className="button"
                  aria-describedby="promote-why"
                  aria-disabled="true"
                  data-unavailable
                >
                  Promote {names.next}
                </Button>
              </>
            )}
            <PickMenu
              label="Export"
              items={[
                { id: "print", label: "Print or save as PDF" },
                { id: "json", label: "Download the report as JSON" },
              ]}
              onPick={(choice) => (choice === "print" ? print() : exportJson())}
            />
          </div>
        </div>

        <Verdict report={report} verdict={verdict} onOpen={open} />

        <Section
          id="evidence"
          title={`Did ${names.next} do worse anywhere?`}
          action={
            <Button className="button" onPress={toggleTable}>
              {table ? "Show plot" : "Show table"} <kbd>T</kbd>
            </Button>
          }
          note={
            <>
              {uncalibrated && <p className="uncalibrated">Uncalibrated judge: no result is claimed.</p>}
              <p>
                {config ? metricName(config.primary_metric) : "Score"}, {names.next} minus {names.live}, in
                points. Lines are 95% intervals.
              </p>
              <p>The gate counts units: questions that share a source count once.</p>
            </>
          }
        >
          <p className="sr-only">
            {verdict.title}. {verdict.why.map(plain).join(" ")} {everyRow.length} rows. Each gives the change
            with its 95% interval. Press T for a table of every value.
          </p>
          {replaying && (
            <p className="replay" role="status">
              Look {look} of {looks.length}, at {count(looks[look - 1]?.units ?? 0)} units. Dimmed rows were
              only recorded at the end.{" "}
              <Button className="link" onPress={() => setLook(looks.length)}>
                Back to the final look
              </Button>
            </p>
          )}
          {everyRow.length === 0 ? (
            <p>This run has no results by group yet. Rows appear once results are in.</p>
          ) : table ? (
            <Suspense>
              <TableView rows={everyRow} names={{ live: names.Live, next: names.Next }} onOpen={open} />
            </Suspense>
          ) : (
            <Plot
              bands={[
                { title: "Decides the release", note: "The gate acts on these", rows: rows.gated },
                { title: "For context", note: "Worst change first", rows: rows.context },
              ]}
              scale={scale}
              names={{ live: names.Live, next: names.Next }}
              selected={search.row}
              linked={hoverRow}
              onHover={setHoverRow}
              onOpen={open}
            />
          )}
        </Section>

        <div className="duo duo-answers">
          <Section
            id="answers"
            title={
              notJudged(report) ? "Which answers did the judge mark differently?" : "Which answers changed?"
            }
            note={<p className="hint">Each count opens its questions.</p>}
          >
            <ChangedAnswers report={report} onOpen={openChange} />
          </Section>

          <Section id="settings" title={`What is different in ${names.next}?`}>
            <Settings report={report} />
            {releaseLinks.length > 0 && (
              <p className="release-links">
                {releaseLinks.map((r) => (
                  <Link key={r.side} to={r.href}>
                    Open {r.side === "live" ? names.live : names.next}
                  </Link>
                ))}
              </p>
            )}
          </Section>
        </div>

        <Section
          id="stages"
          title="Which stage changed?"
          note={<p>Each release on its own, with ordinary 95% intervals. These are not gate results.</p>}
        >
          <Stages report={report} />
        </Section>

        <Section
          id="history"
          title="When could the decision be made?"
          note={
            <p>
              The gate may stop at any look. Each series has its own scale.{" "}
              <span className="hint">Choose one, and move the slider to replay the evidence above.</span>
            </p>
          }
        >
          <Suspense fallback={<div className="history-wait" />}>
            <History
              report={report}
              keys={keys}
              look={look}
              linked={hoverRow ?? search.row}
              chosen={chosenSeries}
              onChoose={setSeries}
              onLook={setLook}
              onPreview={setPreview}
              onHover={setHoverRow}
              onOpen={open}
            />
          </Suspense>
        </Section>

        <Section
          id="why"
          title="Was every condition met?"
          note={<p>Promotion needs every condition on the left. One alarm is enough to roll back.</p>}
        >
          <Why report={report} linked={hoverRow ?? search.row} onHover={setHoverRow} />
        </Section>

        <div className="duo duo-checks">
          <Section id="checks" title="Did the hard checks pass?" note={<p>One failure blocks a release.</p>}>
            <Checks report={report} />
          </Section>

          <Section id="cost" title="Is it slower or more expensive?">
            <Cost report={report} />
          </Section>
        </div>

        <Section id="measured" title="How was this measured?">
          <Measured report={report} />
        </Section>
        {run.data === "fixture" && !rail && (
          <p className="print-only">Fixture data. Not a measured result.</p>
        )}
      </main>

      {selected && search.row && (
        <Suspense>
          <QuestionPanel
            report={report}
            questions={questions}
            row={selected}
            selection={{ row: search.row, q: search.q, lost: search.lost, change: search.change }}
            docked={wide}
            onSelect={select}
            {...(traceHref && { traceHref })}
          />
        </Suspense>
      )}
      {commands && (
        <Suspense>
          <CommandMenu commands={list} isOpen={commands} onOpenChange={setCommands} />
        </Suspense>
      )}
    </Shell>
  );
}
