// The first screen after signing in: what needs doing, most urgent first, then how each domain's
// week went. A domain with nothing to do takes two lines.
import { getRouteApi, Link } from "@tanstack/react-router";
import type { DomainOverview } from "../../../contracts/api";
import { Page } from "../app/Page";
import { useScope } from "../app/scope";
import { count } from "../lib/format";
import { State } from "../ui/parts";
import { need, PROGRESS, waiting } from "./model";
import "../styles/work.css";

const route = getRouteApi("/");

const ENDINGS = [
  ["answered", "answered"],
  ["refused", "refused"],
  ["incomplete", "stopped early"],
  ["failed", "failed"],
] as const;

/** One bar per domain on one scale, so a busy week and a quiet one look it. */
function Week({ week, most }: { week: DomainOverview["last_7_days"]; most: number }) {
  if (week.questions === 0) return <p className="sub">No questions in the last 7 days.</p>;
  const parts = ENDINGS.filter(([key]) => week[key] > 0);
  return (
    <div className="week">
      <p>
        <b>{count(week.questions)}</b> {week.questions === 1 ? "question" : "questions"} in 7 days:{" "}
        {parts.map(([key, word]) => `${count(week[key])} ${word}`).join(", ")}.
      </p>
      <div className="week-bar" aria-hidden="true" style={{ width: `${(week.questions / most) * 100}%` }}>
        {parts.map(([key]) => (
          <span key={key} data-end={key} style={{ flexGrow: week[key] }} />
        ))}
      </div>
    </div>
  );
}

function Domain({ d, most }: { d: DomainOverview; most: number }) {
  const { me } = useScope();
  const actions = me.domains.find((x) => x.slug === d.slug)?.actions;
  const may = (action: string) => (actions?.[action] ?? "no") !== "no";
  const quiet = d.needs.every((n) => PROGRESS.has(n.code));
  return (
    <li className="domain" data-quiet={quiet || undefined}>
      <div>
        <h2>
          <Link to="/d/$domain/ask" params={{ domain: d.slug }}>
            {d.name}
          </Link>
        </h2>
        <p className="sub">
          {d.live ? <span className="live-mark">Release {d.live.number} is live</span> : "Nothing is live"},{" "}
          {count(d.documents)} {d.documents === 1 ? "document" : "documents"}
          {d.documents_with_problems > 0 && `, ${count(d.documents_with_problems)} with reading problems`}
        </p>
      </div>
      <div>
        {d.needs.length === 0 ? (
          <State tone="pass">Nothing needs doing</State>
        ) : (
          <ul className="needs">
            {d.needs.map((n) => {
              const { text, action, to } = need(n, may);
              const [path = "", query] = to.split("?");
              const search = Object.fromEntries(new URLSearchParams(query));
              return (
                <li key={n.code} data-quiet={PROGRESS.has(n.code) || undefined}>
                  <span>{text}</span>
                  <Link to={`/d/${d.slug}/${path}` as string} search={search as never}>
                    {action}
                  </Link>
                </li>
              );
            })}
          </ul>
        )}
        <Week week={d.last_7_days} most={most} />
      </div>
    </li>
  );
}

export default function Overview() {
  const domains = route.useLoaderData();
  const open = waiting(domains);
  const where = domains.filter((d) => d.needs.some((n) => !PROGRESS.has(n.code)));
  const most = Math.max(1, ...domains.map((d) => d.last_7_days.questions));
  return (
    <Page crumbs={[]}>
      <h1 className="screen-title">
        {open === 0
          ? "Nothing needs you today."
          : open === 1
            ? "One thing needs you."
            : `${count(open)} things need you.`}
      </h1>
      {where.length > 0 && domains.length > 1 && (
        <p className="lede">Start with {where[0]?.name}: its first item is the most urgent.</p>
      )}
      {domains.length === 0 ? (
        <p className="empty">
          There is no overview for your role. It covers domains whose answers you review.
        </p>
      ) : (
        <ul className="domains">
          {domains.map((d) => (
            <Domain key={d.domain_id} d={d} most={most} />
          ))}
        </ul>
      )}
    </Page>
  );
}
