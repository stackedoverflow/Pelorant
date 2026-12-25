// Every run of this domain: its verdict, the reason in words, and the change on one shared scale.
import { getRouteApi, Link } from "@tanstack/react-router";
import type { CSSProperties } from "react";
import type { RunRow } from "../../../contracts/api";
import { Page } from "../app/Page";
import { useScope } from "../app/scope";
import { count, interval, moment, points } from "../lib/format";
import { scaleFor } from "../lib/scale";
import { Icon } from "../ui/Icon";
import { Interval } from "../ui/marks";
import { Ruler } from "../ui/Ruler";

const route = getRouteApi("/d/$domain/reports");

function verdict(run: RunRow): { word: string; tone: "pass" | "hold" | "fail" } {
  if (run.state === "failed") return { word: "Run failed", tone: "fail" };
  if (run.state === "queued") return { word: "Waiting to start", tone: "hold" };
  if (run.state === "running") return { word: "Still running", tone: "hold" };
  if (run.state === "incomplete") return { word: "Stopped early", tone: "hold" };
  if (run.decision === "promote") return { word: "Ready to promote", tone: "pass" };
  if (run.decision === "roll_back")
    return { word: run.stage === "canary" ? "Rolled back" : "Rejected", tone: "fail" };
  return { word: run.decision === "hold" ? "Held" : "Inconclusive", tone: "hold" };
}

/** The reason, as far as a run row can tell it. The report has the whole of it. */
function reason(run: RunRow): string {
  const units = `${count(run.units)}${run.max_units === null ? "" : ` of up to ${count(run.max_units)}`} units`;
  if (run.state === "queued") return "No results yet.";
  if (run.state === "running") return `${units} are in. Nothing is decided.`;
  if (run.state === "incomplete") return `It stopped at ${units}.`;
  if (run.state === "failed") return "It ended before it could decide.";
  const { change, lower, upper, worst_group: worst } = run;
  if (run.decision === "roll_back") {
    return worst && worst.change < 0
      ? `${worst.label} got worse by ${points(-worst.change).slice(1)} points.`
      : "Something the gate watches got worse. Open the report for what.";
  }
  if (change === null || lower === null || upper === null) return "The change was not measured.";
  if (run.decision === "promote")
    return `All questions changed by ${points(change)} points, and no critical group got worse.`;
  if (lower <= 0 && upper >= 0) return "The change is unclear: its interval reaches zero.";
  return "A condition for promotion was not met. Open the report for which.";
}

export default function Reports() {
  const runs = route.useLoaderData();
  const { domain } = useScope();
  const values = runs.flatMap((r) => [r.change, r.lower, r.upper]).filter((v) => v !== null);
  const scale = scaleFor(values, 6);
  return (
    <Page crumbs={[{ label: "Reports" }]}>
      <h1 className="screen-title">Release reports</h1>
      <p className="lede">Which releases passed the gate, and why the others didn't.</p>
      {runs.length === 0 ? (
        <p className="empty">
          No run yet. A report appears here once a candidate release has been tested against the live one.
        </p>
      ) : (
        <table className="runs" style={{ "--zero": `${scale.x(0)}%` } as CSSProperties}>
          <caption className="sr-only">Runs, newest first</caption>
          <thead>
            <tr>
              <th scope="col">Releases compared</th>
              <th scope="col">Verdict</th>
              <th scope="col" className="run-plot">
                <span className="sr-only">Change in points with its 95% interval</span>
                <Ruler scale={scale} zero="live" />
              </th>
              <th scope="col" className="num">
                Change, pt
              </th>
            </tr>
          </thead>
          <tbody>
            {runs.map((run) => {
              const v = verdict(run);
              return (
                <tr key={run.run_id}>
                  <th scope="row">
                    <Link to="/d/$domain/reports/$run" params={{ domain: domain.slug, run: run.run_id }}>
                      Release {run.candidate?.number ?? "?"} against {run.live?.number ?? "none"}
                    </Link>
                    <span className="sub">
                      {run.test_set}, {moment(run.started_at)}
                    </span>
                    {run.data === "fixture" && <span className="example">Example data</span>}
                  </th>
                  <td>
                    <span className="run-verdict" data-tone={v.tone}>
                      <Icon name={v.tone} size={16} />
                      {v.word}
                    </span>
                    <span className="sub">{reason(run)}</span>
                  </td>
                  <td className="run-plot">
                    <Interval scale={scale} lower={run.lower} upper={run.upper} estimate={run.change} />
                  </td>
                  <td className="num">
                    <strong>{run.change === null ? "Not measured" : points(run.change)}</strong>
                    {run.lower !== null && run.upper !== null && (
                      <span className="sub">{interval(run.lower, run.upper)}</span>
                    )}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      )}
      {import.meta.env.DEV && (
        <p className="examples">
          <Link to="/reports/$state" params={{ state: "ready" }}>
            Example reports
          </Link>{" "}
          for development. They are not this organisation's data.
        </p>
      )}
    </Page>
  );
}
