// What needs doing, as sentences. The server chooses the needs and their order; this words them.
import type { DomainOverview, NeedCode } from "../../../contracts/api";
import { count } from "../lib/format";

const many = (n: number | null, one: string, more: string) =>
  n === 1 ? `1 ${one}` : `${count(n ?? 0)} ${more}`;

type Need = DomainOverview["needs"][number];

/** Work the system is doing on its own. It is shown, and asks nothing of anybody. */
export const PROGRESS: ReadonlySet<NeedCode> = new Set(["documents_processing", "index_building"]);

/** The answers the overview counted: real questions of the last seven days. */
const thisWeek = (filter: string, now: number) =>
  `answers?${filter}&kind=live&from=${new Date(now - 7 * 86_400_000).toISOString()}`;

const NEEDS: Record<NeedCode, (n: Need, now: number) => { text: string; action: string; to: string }> = {
  access_alerts: (n, now) => ({
    text: `${many(n.count, "answer", "answers")} this week had a passage blocked by the second access check. This should not happen.`,
    action: "See those answers",
    to: thisWeek("why=hidden_by_access", now),
  }),
  failures_rising: (n, now) => ({
    text: `${many(n.count, "question", "questions")} failed or stopped early this week, a larger share than the week before.`,
    action: "See the failures",
    to: thisWeek("outcome=broken", now),
  }),
  index_failed: (n) => ({
    text: `Release ${n.subject} failed to build.`,
    action: "Open releases",
    to: "releases",
  }),
  documents_failed: (n) => ({
    text: `${many(n.count, "document", "documents")} couldn't be read.`,
    action: "See which",
    to: "documents?state=failed",
  }),
  incomplete_traces: (n, now) => ({
    text: `${many(n.count, "answer", "answers")} this week can't be fully explained: the trace is incomplete.`,
    action: "See those answers",
    to: thisWeek("complete=false", now),
  }),
  no_documents: () => ({ text: "There are no documents yet.", action: "Upload documents", to: "documents" }),
  no_release: () => ({
    text: "Nothing is published, so questions can't be answered.",
    action: "Publish a release",
    to: "releases",
  }),
  release_ready_to_promote: (n) => ({
    text: `Release ${n.subject} is built and waiting to go live.`,
    action: "Review it",
    to: "releases",
  }),
  content_newer_than_release: (n) => ({
    text: `The live release is behind the documents by ${many(n.count, "version", "versions")}.`,
    action: "See what changed",
    to: "releases",
  }),
  threshold_not_tuned: (n) => ({
    text: `Refusal threshold not tuned: release ${n.subject} never refuses on a low score.`,
    action: "Open releases",
    to: "releases",
  }),
  not_gated: (n) => ({
    text: `Release ${n.subject} is live but was promoted without the gate.`,
    action: "See the reason",
    to: "releases",
  }),
  documents_processing: (n) => ({
    text: `${many(n.count, "document is", "documents are")} being read.`,
    action: "Watch",
    to: "documents",
  }),
  index_building: (n) => ({ text: `Release ${n.subject} is being built.`, action: "Watch", to: "releases" }),
};

/** A role that may look but not act is offered the screen, not the act. */
const LOOK: Record<string, [needs: string, instead: string]> = {
  "Upload documents": ["document.upload", "Open documents"],
  "Publish a release": ["release.create", "Open releases"],
};

export function need(n: Need, may: (action: string) => boolean, now = Date.now()) {
  const found = NEEDS[n.code](n, now);
  const look = LOOK[found.action];
  return look && !may(look[0]) ? { ...found, action: look[1] } : found;
}

/** How many things wait for a person, across every domain. */
export const waiting = (domains: DomainOverview[]) =>
  domains.reduce((sum, d) => sum + d.needs.filter((n) => !PROGRESS.has(n.code)).length, 0);

/** How this week compares, in words. It says which way, and leaves judging it to the reader. */
export function against(
  now: number,
  then: number,
  more: string,
  less: string,
  write: (difference: number) => string,
): string {
  const difference = now - then;
  // Below what would be written, there is nothing to tell.
  if (Math.abs(difference) < 1e-9 || /^[^1-9]*$/.test(write(Math.abs(difference)))) return "no change";
  return `${write(Math.abs(difference))} ${difference > 0 ? more : less}`;
}
