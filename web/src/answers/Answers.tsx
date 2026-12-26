// Every answer of this domain. The filters read as one sentence and live in the address, so a
// list can be sent to somebody else. A row opens its trace; two chosen rows are compared.
import { getRouteApi, Link } from "@tanstack/react-router";
import { useState } from "react";
import codes from "../../../contracts/why-codes.json";
import { Page } from "../app/Page";
import { useScope } from "../app/scope";
import { count, moment } from "../lib/format";
import { cost, ms, OUTCOME, score, stageName } from "../lib/say";
import { words } from "../lib/words";
import { Choice, State } from "../ui/parts";
import { FILTERS, type Filter, KEYS, OUTCOMES, SORTS } from "./filters";
import "../styles/work.css";

const route = getRouteApi("/d/$domain/answers");

const TONE = {
  answered: "pass",
  refused: "hold",
  incomplete: "hold",
  access_removed: "fail",
  error: "fail",
} as const;

export default function Answers() {
  const answers = route.useLoaderData();
  const search = route.useSearch() as Record<string, string | undefined>;
  const navigate = route.useNavigate();
  const { domain } = useScope();
  const [picked, setPicked] = useState<string[]>([]);
  const [adding, setAdding] = useState<string[]>([]);
  const set = (key: string, value: string) =>
    void navigate({
      search: { ...search, cursor: undefined, [key]: value || undefined } as never,
      replace: true,
    });
  const releases = new Map(
    answers.items.flatMap((a) => (a.release ? [[a.release.release_id, a.release.number]] : [])),
  );
  const optionsFor = (f: Filter) => {
    if (f.key === "release") return [...releases].map(([id, n]) => [id, `release ${n}`] as const);
    if (f.key === "why")
      return Object.keys(codes)
        .filter((c) => !c.startsWith("_"))
        .map((c) => [c, words(c)] as const);
    return f.options;
  };
  const shown = FILTERS.filter((f) => search[f.key] !== undefined || adding.includes(f.key));
  const rest = FILTERS.filter((f) => !shown.includes(f));
  const filtered = KEYS.some((k) => k !== "sort" && search[k]);

  return (
    <Page crumbs={[{ label: "Answers" }]}>
      <h1 className="screen-title">
        {answers.total === 0
          ? filtered
            ? "No answer matches."
            : "No answers yet."
          : `${count(answers.total)} ${answers.total === 1 ? "answer" : "answers"}${filtered ? " match" : ""}.`}
      </h1>
      {answers.searched !== null && answers.searched !== undefined && (
        <p className="lede">
          The words were looked for in the newest {count(answers.searched)} that match the rest.
        </p>
      )}
      <form
        className="sentence"
        onSubmit={(e) => {
          e.preventDefault();
          const data = new FormData(e.currentTarget);
          const next: Record<string, string | undefined> = { ...search, cursor: undefined };
          for (const [key, value] of data) next[key] = String(value).trim() || undefined;
          void navigate({ search: next as never, replace: true });
        }}
      >
        <span>Showing</span>
        <Choice
          name="Outcome"
          value={search.outcome ?? ""}
          options={OUTCOMES}
          onPick={(v) => set("outcome", v)}
        />
        {shown.map((f) => {
          const options = optionsFor(f);
          return (
            <span key={f.key} className="clause">
              <span>{f.lead}</span>
              {options ? (
                <Choice
                  name={f.add}
                  value={search[f.key] ?? ""}
                  options={[["", "anything"], ...options]}
                  onPick={(v) => set(f.key, v)}
                />
              ) : (
                <input
                  key={search[f.key]}
                  name={f.key}
                  aria-label={f.add}
                  type={f.input}
                  min={f.input === "number" ? 0 : undefined}
                  defaultValue={(search[f.key] ?? "").slice(0, f.input === "date" ? 10 : undefined)}
                />
              )}
              <button
                type="button"
                className="drop-clause"
                aria-label={`Remove the filter: ${f.add}`}
                onClick={() => {
                  setAdding(adding.filter((k) => k !== f.key));
                  set(f.key, "");
                }}
              >
                ×
              </button>
            </span>
          );
        })}
        <label>
          <span>mentioning</span>
          <input key={search.q} name="q" type="search" defaultValue={search.q ?? ""} placeholder="anything" />
        </label>
        <Choice
          name="Order"
          value={search.sort ?? "newest"}
          options={SORTS}
          onPick={(v) => set("sort", v === "newest" ? "" : v)}
        />
        {rest.length > 0 && (
          <Choice
            name="Filter"
            value=""
            options={[["", "Add a filter"], ...rest.map((f) => [f.key, f.add] as const)]}
            onPick={(k) => k && setAdding([...adding, k])}
          />
        )}
        <button type="submit" className="sr-only">
          Apply
        </button>
      </form>

      {picked.length > 0 && (
        <p className="picked" role="status">
          {picked.length === 1 ? "Choose one more to compare them." : "Two chosen."}
          {picked.length === 2 && (
            <Link
              className="button primary"
              to="/d/$domain/compare"
              params={{ domain: domain.slug }}
              search={{ a: picked[0] as string, b: picked[1] as string }}
            >
              Compare them
            </Link>
          )}
          <button type="button" className="link" onClick={() => setPicked([])}>
            Clear
          </button>
        </p>
      )}

      {answers.items.length > 0 && (
        <div className="table-scroll">
          <table className="plain list answers">
            <caption className="sr-only">Answers</caption>
            <thead>
              <tr>
                <th scope="col">
                  <span className="sr-only">Compare</span>
                </th>
                <th scope="col">Question and answer</th>
                <th scope="col">Outcome</th>
                <th scope="col">Release</th>
                <th scope="col" className="num">
                  Took
                </th>
                <th scope="col">Slowest part</th>
                <th scope="col" className="num">
                  Best score
                </th>
                <th scope="col" className="num">
                  Cost
                </th>
              </tr>
            </thead>
            <tbody>
              {answers.items.map((a) => {
                const question =
                  a.question ?? (a.text_purged ? "Removed with a deleted document" : "Not readable");
                const on = picked.includes(a.trace_id);
                return (
                  <tr key={a.trace_id} data-on={on || undefined}>
                    <td>
                      <input
                        type="checkbox"
                        aria-label={`Compare: ${question}, ${moment(a.started_at)}`}
                        checked={on}
                        disabled={!on && picked.length === 2}
                        onChange={(e) =>
                          setPicked(
                            e.target.checked
                              ? [...picked, a.trace_id]
                              : picked.filter((id) => id !== a.trace_id),
                          )
                        }
                      />
                    </td>
                    <th scope="row">
                      <Link to="/d/$domain/traces/$trace" params={{ domain: domain.slug, trace: a.trace_id }}>
                        {question}
                      </Link>
                      {a.lead && <span className="sub one-line">{a.lead}</span>}
                      <span className="sub">
                        {moment(a.started_at)}
                        {a.asked_by ? `, ${a.asked_by}` : ""}
                        {a.cached ? ", from a stored answer" : ""}
                      </span>
                    </th>
                    <td>
                      <State tone={TONE[a.outcome]}>{OUTCOME[a.outcome]}</State>
                      {a.claims_failed > 0 && (
                        <span className="sub wrong">
                          {count(a.claims_failed)} of {count(a.claims)} claims fail a check
                        </span>
                      )}
                      {a.degraded && <span className="sub">Degraded</span>}
                      {!a.complete && <span className="sub">Trace incomplete</span>}
                    </td>
                    <td>{a.release?.number ?? "None"}</td>
                    <td className="num">{ms(a.total_us)}</td>
                    <td>{a.slowest_stage ? stageName(a.slowest_stage) : "Not measured"}</td>
                    <td className="num">{a.best_score === null ? "Not measured" : score(a.best_score)}</td>
                    <td className="num">{cost(a.cost_nano)}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
      <p className="actions">
        {search.cursor && (
          <button type="button" className="button" onClick={() => set("cursor", "")}>
            Back to the first
          </button>
        )}
        {answers.next_cursor && (
          <Link
            className="button"
            to="/d/$domain/answers"
            params={{ domain: domain.slug }}
            search={{ ...search, cursor: answers.next_cursor } as never}
          >
            Older answers
          </Link>
        )}
      </p>
    </Page>
  );
}
