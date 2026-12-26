// The questions of the tuning set as a person reads them: 900, of which 312 are accepted. Decisions
// are kept for as long as the server runs, and refused the way the real one refuses them.
import type { ParsedView, TestQuestion, TestQuestions } from "../../../contracts/api";

const VERSION = "1";
export const LEAVE = "doc-leave";

const TEXT = [
  "Bereavement leave",
  "This page covers time off after a death. It applies to everyone on a Halden Rail contract.",
  "Close relatives",
  "A partner or child: 10 days of paid leave. A grandparent counts as a close relative: 3 days of paid leave, taken within a month of the death.",
  "Paid leave by relationship",
  "",
  "Relationship | Paid working days",
  "Child or partner | 10",
  "Parent or sibling | 8",
  "",
  "Colleagues",
  "Up to 1 day of paid leave to attend the funeral of a colleague.",
  "How to ask",
  "Tell your manager before the first day where you can. No certificate is needed.",
  "Contractors",
  "Contractors follow their agency's terms instead.",
].join("\n");

const ASKED: [string, string, string, TestQuestion["asker_groups"]][] = [
  [
    "my nan passed away. whats the bereavement leave for a grandparent",
    "3 days",
    "3 days of paid leave",
    ["staff"],
  ],
  [
    "My son died last week. How many days am I allowed off?",
    "10 days",
    "| Child or partner | 10 |",
    ["staff"],
  ],
  [
    "can i go to a mate from works funeral, is it paid and for how long",
    "1 day",
    "Up to 1 day of paid leave",
    [],
  ],
  ["Can I bring my dog to the depot on a Saturday shift?", "Decline to answer", "", ["staff", "drivers"]],
];

function question(n: number): TestQuestion {
  const [text, expected, quote, groups] = ASKED[n % ASKED.length] as (typeof ASKED)[number];
  return {
    question_id: `hr-policy-dev-${String(n + 1).padStart(4, "0")}`,
    body_sha256: `${String(n).padStart(8, "0")}${"c".repeat(56)}`,
    text,
    type: quote ? "lookup" : "unanswerable",
    origin: "generated",
    as_of: n % 7 === 0 ? "2026-06-30" : null,
    asker_groups: groups,
    expected,
    evidence: quote ? [{ document_id: LEAVE, title: "Leave", version: VERSION, quote, found: true }] : [],
    state: "waiting",
    decided_by: null,
    decided_at: null,
    reason: null,
  };
}

export const leaveView: ParsedView = {
  document_id: LEAVE,
  title: "Leave",
  version: VERSION,
  parser: "plain",
  text: TEXT,
  pages: [],
  blocks: [],
  chunks: [],
  problems: [],
  checks: null,
};

export function questionBank() {
  const all = Array.from({ length: 900 }, (_, n) => question(n));
  // The first 312 were read before, so the ones waiting start partway.
  for (const q of all.slice(0, 312))
    Object.assign(q, { state: "accepted", decided_by: "Priya Shah", decided_at: "2026-12-24T16:00:00Z" });
  const count = (state: TestQuestion["state"]) => all.filter((q) => q.state === state).length;

  return {
    page(state: string | null, cursor: string | null, limit: number): TestQuestions {
      const from = cursor ?? "";
      const found = all.filter((q) => (!state || q.state === state) && q.question_id > from);
      const questions = found.slice(0, limit).map((q) => ({ ...q }));
      return {
        questions,
        next_cursor: found.length > limit ? (questions.at(-1)?.question_id ?? null) : null,
        waiting: count("waiting"),
        accepted: count("accepted"),
        retired: count("retired"),
        out_of_reach: 2,
      };
    },
    find: (id: string) => all.find((q) => q.question_id === id),
  };
}
