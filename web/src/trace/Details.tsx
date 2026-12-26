// The smallest detail: every decision with its inputs, what was used, each call, the exact
// prompt and the stored record.

import { Link } from "@tanstack/react-router";
import { useState } from "react";
import type { TraceView } from "../../../contracts/api";
import { useScope } from "../app/scope";
import { get } from "../lib/api";
import { count, moment } from "../lib/format";
import type { TraceRecord } from "../lib/record";
import { cost, NEVER_REFUSES, NOT_TUNED, score, stageName } from "../lib/say";
import { words } from "../lib/words";

type Decision = TraceRecord["decisions"][number];

/** One decision as a sentence. What it was made from goes underneath. */
export function decided(d: Decision, release: string): string {
  const stage = d.stage ? stageName(d.stage) : "A step";
  const scored = d.value !== undefined && d.line !== undefined;
  switch (d.code) {
    case "release_chosen":
      return `${release} answered, because ${d.reason}.`;
    case "cache_hit":
      return "A stored answer to the same question was used again.";
    case "cache_miss":
      return `No stored answer was used, because ${d.reason}.`;
    case "stage_timeout":
      return `${stage} ran past its time budget.`;
    case "fallback_used":
      return `${stage} fell back to ${words(d.result).toLowerCase()}, because ${d.reason}.`;
    case "answer_or_refuse": {
      const verb = d.result === "refuse" ? "It refused" : "It answered";
      if (!scored) return `${verb}: ${d.reason}.`;
      if (d.line === NEVER_REFUSES)
        return `${verb}: the best score was ${score(d.value as number)}. No refusal line has been set, so it always answers.`;
      const against = (d.value as number) >= (d.line as number) ? "reaches" : "is under";
      return `${verb}: the best score, ${score(d.value as number)}, ${against} the line of ${score(d.line as number)}.`;
    }
    case "access_recheck": {
      // The gateway's reason opens with when it looked: before the first word, or at the end.
      const when = d.reason.startsWith("before the first token")
        ? " before the first word"
        : d.reason.startsWith("at the end")
          ? " at the end"
          : "";
      if (d.result === "unchanged")
        return `Access was checked again${when}, and every passage used could still be read.`;
      if (d.result === "removed")
        return `Access was checked again${when} and a passage used was out of reach, so the answer was withdrawn.`;
      return `Access could not be confirmed in time${when}.`;
    }
    case "stopped_early":
      return `Writing stopped early: ${words(d.reason).toLowerCase()}.`;
    case "citation_dropped":
      return `A citation was removed, because ${d.reason}.`;
    default:
      return `${words(d.code)}: ${words(d.result).toLowerCase()}, because ${d.reason}.`;
  }
}

function inputs(d: Decision): string[] {
  const out = d.stage ? [stageName(d.stage)] : [];
  if (d.code === "answer_or_refuse") {
    if (d.value !== undefined) out.push(`Best score ${score(d.value)}`);
    if (d.line !== undefined && d.line !== NEVER_REFUSES) out.push(`Line ${score(d.line)}`);
    return out;
  }
  // The count is the decision's value. A record without one keeps the gateway's own words.
  if (d.code === "access_recheck")
    return [...out, d.value === undefined ? d.reason : `Used passages out of reach: ${count(d.value)}`];
  if (d.code === "cache_hit") return [...out, `From trace ${d.result}`, words(d.reason)];
  if (d.value !== undefined) out.push(`Value ${count(d.value)}`);
  if (d.line !== undefined) out.push(`Line ${count(d.line)}`);
  return out;
}

export function Decisions({ view, record }: { view: TraceView; record: TraceRecord }) {
  const release = view.release ? `Release ${view.release.number}` : record.used.release_display;
  return (
    <ol className="decisions">
      {record.decisions.map((d, i) => (
        // The same check runs before the first word and again at the end, with the same result.
        <li key={i}>
          <p>{decided(d, release)}</p>
          <p className="sub">{inputs(d).join(" · ")}</p>
        </li>
      ))}
    </ol>
  );
}

export function Used({ view, record }: { view: TraceView; record: TraceRecord }) {
  const { domain } = useScope();
  const u = record.used;
  const rows: [string, React.ReactNode][] = [
    [
      "Release",
      view.release ? (
        <Link
          to="/d/$domain/releases/$release"
          params={{ domain: domain.slug, release: view.release.release_id }}
        >
          Release {view.release.number}
          {view.release.live_now ? ", live now" : ", no longer live"}
        </Link>
      ) : (
        u.release_display
      ),
    ],
    ["Model", `${u.model}, ${u.provider}${u.pinned ? "" : ", version not pinned"}`],
    ["Model reported", u.model_reported ?? "Not reported"],
    ["Prompt", <code key="p">{u.prompt_id}</code>],
    ["Reasoning", u.reasoning],
    ["Refusal line", u.threshold === NEVER_REFUSES ? NOT_TUNED : score(u.threshold)],
    ["Prompt token budget", count(u.token_budget)],
    ["Date the question was asked as of", record.as_of],
    ["Asked", `${moment(record.started_at)}${view.asked_by ? ` by ${view.asked_by}` : ""}`],
    ["Kind", `${words(record.kind)}${record.role === "candidate" ? ", a release on trial" : ""}`],
    ["Code version", u.code_version],
    ["Trace ID", <code key="t">{record.trace_id}</code>],
  ];
  return (
    <dl className="used">
      {rows.map(([name, value]) => (
        <div key={name}>
          <dt>{name}</dt>
          <dd>{value}</dd>
        </div>
      ))}
    </dl>
  );
}

export function Calls({ record }: { record: TraceRecord }) {
  if (record.calls.length === 0) return <p>No model was called, so it cost nothing.</p>;
  return (
    <>
      <table className="plain">
        <thead>
          <tr>
            <th scope="col">Call</th>
            <th scope="col" className="num">
              Tokens in and out
            </th>
            <th scope="col" className="num">
              Time
            </th>
            <th scope="col" className="num">
              Cost
            </th>
          </tr>
        </thead>
        <tbody>
          {record.calls.map((c) => (
            <tr key={c.call_id}>
              <th scope="row">
                {words(c.job)}
                <span className="sub">
                  {c.model}
                  {c.attempts > 1 && `, ${count(c.attempts)} attempts`}
                </span>
              </th>
              <td className="num">
                {count(c.input_tokens)} / {count(c.output_tokens)}
              </td>
              <td className="num">{count(c.total_ms)} ms</td>
              <td className="num">
                {c.usage_source === "estimate" && "about "}
                {cost(c.cost_nano)}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      <p className="sub">
        {cost(record.cost_nano)} in all{record.missing.includes("usage") && ", which is less than the truth"}.
      </p>
    </>
  );
}

export function Exact({ view }: { view: TraceView }) {
  const { base } = useScope();
  const [open, setOpen] = useState(false);
  const [failed, setFailed] = useState<string>();
  const id = String(view.record.trace_id);
  const download = () => {
    setFailed(undefined);
    get<unknown>(`${base}/traces/${id}/export`).then(
      (body) => {
        const link = document.createElement("a");
        link.href = URL.createObjectURL(
          new Blob([JSON.stringify(body, null, 2)], { type: "application/json" }),
        );
        link.download = `trace-${id}.json`;
        link.click();
        URL.revokeObjectURL(link.href);
      },
      (error: Error) => setFailed(error.message),
    );
  };
  return (
    <>
      <details>
        <summary>The exact prompt</summary>
        <pre className="text">
          {view.prompt ??
            "No prompt is kept here: nothing was sent to the model, or its text was removed or is not yours to read."}
        </pre>
      </details>
      <details onToggle={(e) => setOpen(e.currentTarget.open)}>
        <summary>The stored record</summary>
        {open && <pre className="text">{JSON.stringify(view.record, null, 2)}</pre>}
      </details>
      <p>
        <button type="button" className="button" onClick={download}>
          Download with texts
        </button>
        {failed && <span role="alert"> {failed}</span>}
      </p>
    </>
  );
}
