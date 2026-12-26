// Every run of this domain: its verdict, the reason in words, and the change on one shared scale.
import { getRouteApi, Link } from "@tanstack/react-router";
import type { CSSProperties } from "react";
import type { RunRow } from "../../../contracts/api";
import { Page } from "../app/Page";
import { useScope } from "../app/scope";
import { interval, moment, NOT_MEASURED, percent, points } from "../lib/format";
import { scaleFor } from "../lib/scale";
import { runReason } from "../lib/verdict";
import { runName, SETS, STAND_IN, STAND_IN_MEANS } from "../lib/words";
import type { overall } from "../report/single";
import { Icon } from "../ui/Icon";
import { Interval } from "../ui/marks";
import { Ruler } from "../ui/Ruler";
import { Share } from "../ui/Share";
import "../styles/share.css";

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

type Shares = Record<string, ReturnType<typeof overall> | null>;

/** Runs of one release have no change to draw, so they have their own table and scale. */
function Single({ runs, shares, allStandIn }: { runs: RunRow[]; shares: Shares; allStandIn: boolean }) {
  const { domain } = useScope();
  return (
    <table className="runs alone-runs">
      <caption>Releases tested alone</caption>
      <thead>
        <tr>
          <th scope="col">Run</th>
          <th scope="col">State</th>
          <th scope="col" className="run-plot">
            <span className="share-ticks" aria-hidden="true">
              <span>0</span>
              <span>50%</span>
              <span>100% right</span>
            </span>
            <span className="sr-only">Share of answers right with its 95% interval</span>
          </th>
          <th scope="col" className="num">
            Right
          </th>
        </tr>
      </thead>
      <tbody>
        {runs.map((run) => {
          const found = shares[run.run_id];
          const done = run.state === "complete";
          // The stand-in's answers mean nothing, so they have no score (the same as on the overview).
          const stand = run.data === "fixture";
          const share = stand ? null : (found?.share ?? null);
          return (
            <tr key={run.run_id}>
              <th scope="row">
                <Link to="/d/$domain/reports/$run" params={{ domain: domain.slug, run: run.run_id }}>
                  {runName(run)}
                </Link>
                <span className="sub">
                  {SETS[run.test_set] ?? run.test_set}, {moment(run.started_at)}
                </span>
                {run.data === "fixture" && !allStandIn && <span className="example">{STAND_IN}</span>}
              </th>
              <td>
                <span className="run-verdict" data-tone={done ? "pass" : verdict(run).tone}>
                  <Icon name={done ? "pass" : verdict(run).tone} size={16} />
                  {done ? "Finished" : verdict(run).word}
                </span>
                {!done && <span className="sub">{runReason(run)}</span>}
              </td>
              <td className="run-plot">
                <Share
                  value={share}
                  lower={stand ? null : found?.lower}
                  upper={stand ? null : found?.upper}
                />
              </td>
              <td className="num">
                {share === null ? NOT_MEASURED : <strong>{percent(share)}</strong>}
                {!stand && found?.lower != null && found.upper != null && (
                  <span className="sub">
                    {percent(found.lower)} to {percent(found.upper)}
                  </span>
                )}
              </td>
            </tr>
          );
        })}
      </tbody>
    </table>
  );
}

export default function Reports() {
  const { runs, alone } = route.useLoaderData();
  const { domain } = useScope();
  const compared = runs.filter((r) => r.kind !== "single");
  const single = runs.filter((r) => r.kind === "single");
  const values = compared.flatMap((r) => [r.change, r.lower, r.upper]).filter((v) => v !== null);
  const scale = scaleFor(values, 6);
  const allStandIn = runs.length > 0 && runs.every((r) => r.data === "fixture");
  return (
    <Page crumbs={[{ label: "Reports" }]}>
      <h1 className="screen-title">Release reports</h1>
      <p className="lede">
        Which releases passed the gate, why the others didn't, and how good each is alone.
      </p>
      {allStandIn && <p className="notice">{STAND_IN_MEANS}</p>}
      {runs.length === 0 ? (
        <p className="empty">
          No run yet. A report appears here once a candidate release has been tested against the live one.
        </p>
      ) : compared.length === 0 ? null : (
        <table className="runs" style={{ "--zero": `${scale.x(0)}%` } as CSSProperties}>
          <caption className="sr-only">Releases compared, newest first</caption>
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
            {compared.map((run) => {
              const v = verdict(run);
              return (
                <tr key={run.run_id}>
                  <th scope="row">
                    <Link to="/d/$domain/reports/$run" params={{ domain: domain.slug, run: run.run_id }}>
                      {runName(run)}
                    </Link>
                    <span className="sub">
                      {SETS[run.test_set] ?? run.test_set}, {moment(run.started_at)}
                    </span>
                    {run.data === "fixture" && !allStandIn && <span className="example">{STAND_IN}</span>}
                  </th>
                  <td>
                    <span className="run-verdict" data-tone={v.tone}>
                      <Icon name={v.tone} size={16} />
                      {v.word}
                    </span>
                    <span className="sub">{runReason(run)}</span>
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
      {single.length > 0 && <Single runs={single} shares={alone} allStandIn={allStandIn} />}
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
