// What needs doing, as sentences. The server chooses the needs and their order; this words them.
import type { DomainOverview, NeedCode } from "../../../contracts/api";
import { count } from "../lib/format";

const many = (n: number | null, one: string, more: string) =>
  n === 1 ? `1 ${one}` : `${count(n ?? 0)} ${more}`;

type Need = DomainOverview["needs"][number];

/** Work the system is doing on its own. It is shown, and asks nothing of anybody. */
export const PROGRESS: ReadonlySet<NeedCode> = new Set(["documents_processing", "index_building"]);

const NEEDS: Record<NeedCode, (n: Need) => { text: string; action: string; to: string }> = {
  access_alerts: (n) => ({
    text: `${many(n.count, "answer", "answers")} this week had a passage blocked by the second access check. This should not happen.`,
    action: "See those answers",
    to: "answers?why=hidden_by_access",
  }),
  failures_rising: (n) => ({
    text: `${many(n.count, "question", "questions")} failed or stopped early this week, a larger share than the week before.`,
    action: "See the failures",
    to: "answers?outcome=error",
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
  incomplete_traces: (n) => ({
    text: `${many(n.count, "answer", "answers")} this week can't be fully explained: the trace is incomplete.`,
    action: "See those answers",
    to: "answers?complete=false",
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

export const need = (n: Need) => NEEDS[n.code](n);

/** How many things wait for a person, across every domain. */
export const waiting = (domains: DomainOverview[]) =>
  domains.reduce((sum, d) => sum + d.needs.filter((n) => !PROGRESS.has(n.code)).length, 0);
