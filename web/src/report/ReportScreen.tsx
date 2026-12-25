import { useCallback, useEffect, useMemo, useState, useSyncExternalStore } from "react";
import { Button } from "react-aria-components/Button";
import { Dialog } from "react-aria-components/Dialog";
import { Modal, ModalOverlay } from "react-aria-components/Modal";
import { History } from "../evidence/History";
import { Plot } from "../evidence/Plot";
import { Readout } from "../evidence/Readout";
import { TableView } from "../evidence/TableView";
import { REPORTS } from "../lib/data";
import { count } from "../lib/format";
import { scaleFor, shareScale } from "../lib/scale";
import { ALL, gatedKeys, plotRows } from "../lib/series";
import { type Appearance, apply, savedAppearance } from "../lib/theme";
import type { LostAt, Questions, Report } from "../lib/types";
import { verdict as buildVerdict } from "../lib/verdict";
import { metricName } from "../lib/words";
import { type Command, CommandMenu } from "../ui/CommandMenu";
import { PickMenu } from "../ui/PickMenu";
import { Details } from "./Details";
import { Inspector, type Selection } from "./Inspector";
import { VerdictBlock } from "./VerdictBlock";
import { Why } from "./Why";

export interface Search {
  row?: string;
  q?: string;
  lost?: LostAt;
  view?: "table";
  look?: number;
}

export const STATE_NAMES: Record<string, string> = {
  ready: "Ready to promote",
  rejected: "Rejected",
  rolled_back: "Rolled back",
  inconclusive: "Inconclusive",
  running: "Still running",
  not_calibrated: "Judge not calibrated",
  stopped: "Stopped early",
};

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

const THEMES = [
  { id: "system", label: "Follow the system" },
  { id: "light", label: "Light" },
  { id: "dark", label: "Dark" },
  { id: "contrast", label: "High contrast" },
];

export function ReportScreen({
  id,
  report,
  questions,
  search,
  onSearch,
  onReport,
}: {
  id: string;
  report: Report;
  questions: Questions;
  search: Search;
  onSearch: (next: Search, replace?: boolean) => void;
  onReport: (id: string) => void;
}) {
  const [hoverRow, setHoverRow] = useState<string>();
  const [preview, setPreview] = useState<number>();
  const [appearance, setAppearance] = useState<Appearance>(savedAppearance);
  const [commands, setCommands] = useState(false);
  const wide = useWide();

  const looks = report.decision?.looks ?? [];
  const chosen =
    search.look !== undefined && search.look < looks.length ? Math.max(1, search.look) : looks.length;
  const look = preview ?? chosen;
  const rows = useMemo(
    () => plotRows(report, look < looks.length ? look : undefined),
    [report, look, looks.length],
  );
  const everyRow = [...rows.gated, ...rows.context];

  // The scale comes from the final record, so replaying a look moves the marks and never the ruler.
  const scale = useMemo(() => {
    const final = plotRows(report);
    const values = [...final.gated, ...final.context].flatMap((r) =>
      [r.lower, r.upper, r.estimate, r.line, r.alarm].filter((v): v is number => v !== null),
    );
    return scaleFor(values);
  }, [report]);
  // The history has its own ruler, shared by every panel. The first look is so wide it would flatten
  // the rest, so it doesn't set the scale; where it runs off, the chart says so.
  const historyScale = useMemo(() => {
    const settled = looks.length > 1 ? looks.slice(1) : looks;
    return scaleFor(
      settled.flatMap((l) => l.intervals.flatMap((i) => [i.lower, i.upper, i.line])),
      0.5,
    );
  }, [looks]);
  const shares = useMemo(
    () =>
      shareScale(report.rows.flatMap((r) => [r.live, r.candidate].filter((v): v is number => v !== null))),
    [report],
  );

  const verdict = buildVerdict(report);
  const selected = search.row ? everyRow.find((r) => r.key === search.row) : undefined;
  const active = everyRow.find((r) => r.key === hoverRow);
  const inHand = active ?? selected ?? everyRow[0];
  const table = search.view === "table";

  const select = useCallback(
    (next: Selection | undefined) => {
      const { row: _row, q: _q, lost: _lost, ...rest } = search;
      const closing = next === undefined ? search.row : undefined;
      onSearch({
        ...rest,
        ...(next && { row: next.row, ...(next.q && { q: next.q }), ...(next.lost && { lost: next.lost }) }),
      });
      // Closing hands focus back to the row it came from.
      if (closing) {
        requestAnimationFrame(() => document.querySelector<HTMLElement>(`[data-row="${closing}"]`)?.focus());
      }
    },
    [search, onSearch],
  );
  const open = useCallback((row: string) => select({ row }), [select]);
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
    const onKey = (e: KeyboardEvent) => {
      const target = e.target as HTMLElement;
      if (e.defaultPrevented || e.metaKey || e.ctrlKey || e.altKey) return;
      if (target.closest("input, textarea, [role=dialog], [role=menu]")) return;
      if (e.key === "t") toggleTable();
    };
    // Escape is read first, so a focused list can't swallow it.
    const onEscape = (e: KeyboardEvent) => {
      if (
        e.key !== "Escape" ||
        !search.row ||
        (e.target as HTMLElement).closest("[role=dialog], [role=menu]")
      )
        return;
      select(search.q ? { row: search.row, lost: search.lost } : undefined);
    };
    addEventListener("keydown", onKey);
    if (wide) addEventListener("keydown", onEscape, true);
    return () => {
      removeEventListener("keydown", onKey);
      removeEventListener("keydown", onEscape, true);
    };
  }, [toggleTable, select, search, wide]);

  const choose = (choice: string) => {
    const next =
      choice === "contrast"
        ? { ...appearance, contrast: !appearance.contrast }
        : { ...appearance, theme: choice as Appearance["theme"] };
    apply(next);
    setAppearance(next);
  };

  const exportJson = () => {
    const link = document.createElement("a");
    link.href = URL.createObjectURL(
      new Blob([JSON.stringify(report, null, 2)], { type: "application/json" }),
    );
    link.download = `release-report-${report.run.run_id}.json`;
    link.click();
    URL.revokeObjectURL(link.href);
  };

  const jump = (target: string) => () => document.getElementById(target)?.scrollIntoView({ block: "start" });
  const list: Command[] = [
    ...everyRow.map((r) => ({
      id: `row:${r.key}`,
      section: "Questions",
      label: `Open ${r.label}`,
      run: () => open(r.key),
    })),
    { id: "table", section: "View", label: table ? "Show the plot" : "Show the table", run: toggleTable },
    { id: "evidence", section: "Go to", label: "The evidence", run: jump("evidence") },
    { id: "history", section: "Go to", label: "How the evidence built up", run: jump("history") },
    { id: "why", section: "Go to", label: "Why, condition by condition", run: jump("why") },
    { id: "measured", section: "Go to", label: "How this was measured", run: jump("measured") },
    { id: "print", section: "Export", label: "Print or save as PDF", run: () => print() },
    { id: "json", section: "Export", label: "Download the report as JSON", run: exportJson },
    ...THEMES.map((t) => ({
      id: `theme:${t.id}`,
      section: "Appearance",
      label: t.id === "contrast" ? "Turn high contrast on or off" : `Theme: ${t.label.toLowerCase()}`,
      run: () => choose(t.id),
    })),
    ...(report.run.data === "fixture"
      ? REPORTS.filter((r) => r !== id).map((r) => ({
          id: `fixture:${r}`,
          section: "Fixture reports",
          label: `Open the fixture: ${STATE_NAMES[r] ?? r}`,
          run: () => onReport(r),
        }))
      : []),
  ];

  const { names, config, run } = report;
  const release = names.candidate ? `Release ${names.candidate}` : "Candidate release";
  const inspector = selected && search.row && (
    <Inspector
      report={report}
      questions={questions}
      row={selected}
      selection={{ row: search.row, q: search.q, lost: search.lost }}
      onSelect={select}
    />
  );

  return (
    <div
      className="app"
      data-docked={(wide && !!inspector) || undefined}
      data-fixture={run.data === "fixture" || undefined}
    >
      <header className="rail">
        <div className="rail-inner">
          <p className="org">{names.organisation}</p>
          <p className="domain">{names.domain}</p>
          <nav aria-label="Main">
            <a href={`/reports/${id}`} aria-current="page">
              Release report
            </a>
          </nav>
          <div className="rail-tools">
            <Button className="button" onPress={() => setCommands(true)}>
              Commands <kbd>⌘K</kbd>
            </Button>
            <PickMenu
              label="Theme"
              items={THEMES}
              selected={[appearance.theme, ...(appearance.contrast ? ["contrast"] : [])]}
              onPick={choose}
            />
          </div>
        </div>
      </header>

      <main className="page">
        {run.data === "fixture" && (
          <div className="fixture">
            <PickMenu
              className="fixture-mark"
              label="Fixture data"
              items={REPORTS.map((r) => ({ id: r, label: STATE_NAMES[r] ?? r }))}
              selected={[id]}
              onPick={onReport}
            />
            <span>Made up to show the screen. Nothing here was measured.</span>
          </div>
        )}
        <div className="title">
          <p>
            <strong>{names.domain}</strong> {release} against{" "}
            {names.live ? `release ${names.live}` : "the live release"}
          </p>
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
                  Promote {names.candidate ? `v${names.candidate}` : "release"}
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

        <VerdictBlock key={id} report={report} verdict={verdict} />

        <section id="evidence" aria-labelledby="evidence-title" className="evidence">
          <div className="section-head">
            <h2 id="evidence-title">
              {config ? metricName(config.primary_metric) : "Score"}: did the candidate do worse anywhere?
              {report.judge && !report.judge.calibrated && (
                <span className="uncalibrated">Uncalibrated judge</span>
              )}
            </h2>
            <Button className="button" onPress={toggleTable}>
              {table ? "Show plot" : "Show table"} <kbd>T</kbd>
            </Button>
          </div>
          <p className="sr-only">
            {verdict.title}. {verdict.why} {everyRow.length} rows. Each gives the change from live to
            candidate with its 95% interval. Press T for a table of every value.
          </p>
          {look < looks.length && (
            <p className="replay" role="status">
              Showing look {look} of {looks.length}, at {count(looks[look - 1]?.units ?? 0)} units. Groups
              that don't gate were only recorded at the end.
              <Button className="quiet-link" onPress={() => setLook(looks.length)}>
                Back to the final look
              </Button>
            </p>
          )}
          {everyRow.length === 0 ? (
            <p className="empty">This run has no results by group yet. Rows appear once results are in.</p>
          ) : table ? (
            <TableView rows={everyRow} onOpen={open} />
          ) : (
            <>
              {inHand && <Readout row={inHand} />}
              <Plot
                scoreName={config?.primary_metric === "answer.supported" ? "Supported" : "Right answers"}
                bands={[
                  { title: "Decides the release", note: "The gate acts on these rows", rows: rows.gated },
                  { title: "For context", note: "Worst change first", rows: rows.context },
                ]}
                scale={scale}
                shares={shares}
                selected={search.row}
                active={active}
                onHover={setHoverRow}
                onOpen={open}
              />
            </>
          )}
        </section>

        <section id="history" aria-labelledby="history-title">
          <h2 id="history-title">How did the evidence build up?</h2>
          <History
            report={report}
            keys={looks.length ? gatedKeys(report) : [ALL]}
            scale={historyScale}
            look={look}
            linked={hoverRow ?? search.row}
            onLook={setLook}
            onPreview={setPreview}
            onHover={setHoverRow}
            onOpen={open}
          />
        </section>

        <section id="why" aria-labelledby="why-title">
          <h2 id="why-title">Why, condition by condition</h2>
          <Why report={report} linked={hoverRow ?? search.row} onHover={setHoverRow} />
        </section>

        <Details report={report} />
        {run.data === "fixture" && <p className="print-only">Fixture data. Not a measured result.</p>}
      </main>

      {wide ? (
        inspector && (
          <aside className="inspector" aria-label="Questions behind the row">
            {inspector}
          </aside>
        )
      ) : (
        <ModalOverlay className="overlay" isOpen={!!inspector} onOpenChange={(o) => !o && select(undefined)}>
          <Modal className="sheet">
            <Dialog aria-label="Questions behind the row">{inspector}</Dialog>
          </Modal>
        </ModalOverlay>
      )}
      <CommandMenu commands={list} isOpen={commands} onOpenChange={setCommands} />
    </div>
  );
}
