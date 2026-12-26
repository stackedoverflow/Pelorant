// The front page of the instrument. For each domain, in this order: does it need me, is it
// right, is it fast, what does it cost, and is that better or worse than the week before. Every
// figure opens the level below it. A few domains are set out in full; many are one row each.
import { getRouteApi, Link } from "@tanstack/react-router";
import { useState } from "react";
import type { DomainOverview } from "../../../contracts/api";
import { Page } from "../app/Page";
import { useScope } from "../app/scope";
import { count } from "../lib/format";
import { State } from "../ui/parts";
import { type Figures, useFigures, type Weeks, weeks } from "./figures";
import { need, PROGRESS, waiting } from "./model";
import { Cost, Counted, Fast, Fortnight, Ledger, Right, Share, Slow } from "./parts";
import "../styles/overview.css";

const route = getRouteApi("/");

/** More domains than this and each takes one row, so the page still reads at a glance. */
const IN_FULL = 3;

export interface Looked {
  d: DomainOverview;
  figures: Figures;
  weeks: Weeks;
  may: (action: string) => boolean;
}

function useDomain(d: DomainOverview, weeks_: Weeks, now: number): Looked {
  const { me } = useScope();
  const actions = me.domains.find((x) => x.slug === d.slug)?.actions;
  const may = (action: string) => (actions?.[action] ?? "no") !== "no";
  const base = `/organisations/${me.organisation?.org_id}/domains/${d.domain_id}`;
  return { d, may, weeks: weeks_, figures: useFigures(base, d, may("eval.read"), weeks_, now) };
}

function Needs({ d, may, only }: { d: DomainOverview; may: Looked["may"]; only?: number }) {
  if (d.needs.length === 0) return <State tone="pass">Nothing needs doing</State>;
  const shown = d.needs.slice(0, only);
  return (
    <ul className="needs">
      {shown.map((n) => {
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
  );
}

/** A row's name opens the domain set out in full; in full, it opens the domain's answers. */
function Head({ d, row }: { d: DomainOverview; row?: boolean }) {
  return (
    <>
      <h2>
        {row ? (
          <Link to="/" search={{ domain: d.slug }}>
            {d.name}
          </Link>
        ) : (
          <Link to="/d/$domain/answers" params={{ domain: d.slug }}>
            {d.name}
          </Link>
        )}
      </h2>
      <p className="sub">
        {d.live ? <span className="live-mark">Release {d.live.number} is live</span> : "Nothing is live"},{" "}
        {count(d.documents)} {d.documents === 1 ? "document" : "documents"}
        {d.documents_with_problems > 0 && `, ${count(d.documents_with_problems)} with reading problems`}
      </p>
    </>
  );
}

const quiet = (d: DomainOverview) => d.needs.every((n) => PROGRESS.has(n.code));

function Full({ d, weeks: w, now }: { d: DomainOverview; weeks: Weeks; now: number }) {
  const looked = useDomain(d, w, now);
  return (
    <li className="domain" data-quiet={quiet(d) || undefined}>
      <div className="domain-head">
        <Head d={d} />
      </div>
      <Needs d={d} may={looked.may} />
      <div className="front">
        <Ledger looked={looked} />
        <Fortnight looked={looked} />
      </div>
    </li>
  );
}

function Row({ d, weeks: w, now }: { d: DomainOverview; weeks: Weeks; now: number }) {
  const looked = useDomain(d, w, now);
  const more = d.needs.length - 1;
  return (
    <tr className="domain" data-quiet={quiet(d) || undefined}>
      <th scope="row">
        <Head d={d} row />
      </th>
      <td data-label="Needs you">
        <Needs d={d} may={looked.may} only={1} />
        {more > 0 && (
          <Link to="/" search={{ domain: d.slug }} className="sub">
            {count(more)} more
          </Link>
        )}
      </td>
      <td data-label="Answers, 7 days">
        <Counted looked={looked} />
      </td>
      <td data-label="Right">
        <Right looked={looked} short />
      </td>
      <td data-label="Typical answer">
        <Fast looked={looked} short />
      </td>
      <td data-label="1 in 20 slower than">
        <Slow looked={looked} short />
      </td>
      <td data-label="Cost, 7 days">
        <Cost looked={looked} short />
      </td>
      <td data-label="Answered">
        <Share looked={looked} short of="answered" />
      </td>
      <td data-label="Refused">
        <Share looked={looked} short of="refused" />
      </td>
    </tr>
  );
}

export default function Overview() {
  const domains = route.useLoaderData();
  const { domain: one } = route.useSearch();
  const [now] = useState(() => Date.now());
  const [w] = useState(() => weeks(now));
  const open = waiting(domains);
  const where = domains.filter((d) => !quiet(d));
  const chosen = domains.filter((d) => d.slug === one);
  const shown = chosen.length > 0 ? chosen : domains;
  return (
    <Page crumbs={[]}>
      <h1 className="screen-title">
        {open === 0
          ? "Nothing needs you today."
          : open === 1
            ? "One thing needs you."
            : `${count(open)} things need you.`}
      </h1>
      {where.length > 0 && domains.length > 1 && chosen.length === 0 && (
        <p className="lede">Start with {where[0]?.name}: its first item is the most urgent.</p>
      )}
      {chosen.length > 0 && (
        <p className="lede">
          <Link to="/">All {count(domains.length)} domains</Link>
        </p>
      )}
      {domains.length === 0 ? (
        <p className="empty">
          There is no overview for your role. It covers domains whose answers you review.
        </p>
      ) : shown.length <= IN_FULL ? (
        <ul className="domains">
          {shown.map((d) => (
            <Full key={d.domain_id} d={d} weeks={w} now={now} />
          ))}
        </ul>
      ) : (
        <table className="register">
          <caption className="sr-only">
            Each domain over the last 7 days, the most urgent first. Below each figure, how it moved.
          </caption>
          <thead>
            <tr>
              {[
                "Domain",
                "Needs you",
                "Answers, 7 days",
                "Right",
                "Typical answer",
                "1 in 20 slower than",
                "Cost, 7 days",
                "Answered",
                "Refused",
              ].map((h) => (
                <th key={h} scope="col">
                  {h}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {shown.map((d) => (
              <Row key={d.domain_id} d={d} weeks={w} now={now} />
            ))}
          </tbody>
        </table>
      )}
    </Page>
  );
}
