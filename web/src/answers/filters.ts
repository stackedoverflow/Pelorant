// Every filter the answers list takes (api.d.ts), each as the words it adds to the sentence.
import shared from "../../../contracts/words.json";
import { LOST } from "../lib/words";

export interface Filter {
  key: string;
  /** What the choice to add it says. */
  add: string;
  /** The words before its value in the sentence. */
  lead: string;
  options?: readonly (readonly [string, string])[];
  input?: "number" | "date" | "text";
}

const pairs = (names: Record<string, string>) => Object.entries(names);

export const OUTCOMES = [
  ["", "Every answer"],
  ["answered", "Answered"],
  ["refused", "Refused"],
  ["incomplete", "Stopped early"],
  ["access_removed", "Withdrawn"],
  ["error", "Failed"],
  ["broken", "Failed or stopped early"],
] as const;

export const SORTS = [
  ["newest", "newest first"],
  ["slowest", "slowest first"],
  ["costliest", "most costly first"],
  ["lowest_score", "weakest evidence first"],
] as const;

export const FILTERS: Filter[] = [
  { key: "release", add: "Release", lead: "from" },
  {
    key: "kind",
    add: "Where it was asked",
    lead: "asked",
    options: [
      ["live", "by people"],
      ["eval", "by test runs"],
      ["experiment", "by experiments"],
    ],
  },
  {
    key: "role",
    add: "Live or candidate",
    lead: "served by the",
    options: [
      ["live", "live release"],
      ["candidate", "candidate"],
      ["none", "release that was neither"],
    ],
  },
  {
    key: "degraded",
    add: "Degraded",
    lead: "that ran",
    options: [
      ["true", "degraded"],
      ["false", "in full"],
    ],
  },
  {
    key: "complete",
    add: "Trace complete",
    lead: "with",
    options: [
      ["false", "an incomplete trace"],
      ["true", "a complete trace"],
    ],
  },
  { key: "stage", add: "Slowest stage", lead: "slowest in", options: pairs(shared.stages) },
  { key: "lost", add: "Where evidence was lost", lead: "that lost evidence:", options: pairs(LOST) },
  { key: "why", add: "Reason code", lead: "with the reason", options: [] },
  { key: "slower_than_ms", add: "Slower than", lead: "slower than, in ms,", input: "number" },
  {
    key: "costlier_than_nano",
    add: "Costlier than",
    lead: "costing over, in nano-dollars,",
    input: "number",
  },
  { key: "from", add: "Since", lead: "since", input: "date" },
  { key: "to", add: "Before", lead: "before", input: "date" },
  { key: "document", add: "Document", lead: "that used document", input: "text" },
  { key: "run", add: "Test run", lead: "from run", input: "text" },
  { key: "session", add: "Conversation", lead: "from conversation", input: "text" },
];

export const KEYS = ["outcome", "sort", "q", ...FILTERS.map((f) => f.key)];

/** The address as the server's query. A date alone means the start of that day, in UTC. */
export function query(search: Record<string, string | undefined>): string {
  const out = new URLSearchParams();
  for (const key of KEYS) {
    const value = search[key];
    if (!value) continue;
    out.set(key, (key === "from" || key === "to") && value.length === 10 ? `${value}T00:00:00Z` : value);
  }
  return out.toString();
}
