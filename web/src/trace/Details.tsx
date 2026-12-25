// The smallest detail: every decision with its inputs, what was used, each call, the exact
// prompt and the stored record.
import { Link } from "@tanstack/react-router";
import { useState } from "react";
import type { TraceView } from "../../../contracts/api";
import { useScope } from "../app/scope";
import { get } from "../lib/api";
import { count, moment } from "../lib/format";
import type { TraceRecord } from "../lib/record";
import { cost, score, stageName } from "../lib/say";

const words = (code: string) => code.replaceAll("_", " ").replace(/^./, (c) => c.toUpperCase());

export function Decisions({ record }: { record: TraceRecord }) {
  return (
    <div className="table-scroll">
      <table className="plain">
        <thead>
          <tr>
            <th scope="col">Decision</th>
            <th scope="col">Result</th>
            <th scope="col">Because</th>
            <th scope="col" className="num">
              Value
            </th>
            <th scope="col" className="num">
              Line
            </th>
          </tr>
        </thead>
        <tbody>
          {record.decisions.map((d, i) => (
            <tr key={`${d.code}-${i}`}>
              <th scope="row">
                {words(d.code)}
                {d.stage && <span className="sub">{stageName(d.stage)}</span>}
              </th>
              <td className="wrap">{d.result}</td>
              <td className="wrap">{d.reason}</td>
              <td className="num">
                {d.value === undefined ? "—" : d.code === "answer_or_refuse" ? score(d.value) : d.value}
              </td>
              <td className="num">
                {d.line === undefined ? "—" : d.code === "answer_or_refuse" ? score(d.line) : d.line}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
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
    ["Refusal line", score(u.threshold)],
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
    <div className="table-scroll">
      <table className="plain">
        <thead>
          <tr>
            <th scope="col">Call</th>
            <th scope="col">Model</th>
            <th scope="col" className="num">
              Tokens in
            </th>
            <th scope="col" className="num">
              Out
            </th>
            <th scope="col" className="num">
              Attempts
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
              <th scope="row">{words(c.job)}</th>
              <td>{c.model}</td>
              <td className="num">{count(c.input_tokens)}</td>
              <td className="num">{count(c.output_tokens)}</td>
              <td className="num">{c.attempts}</td>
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
    </div>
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
