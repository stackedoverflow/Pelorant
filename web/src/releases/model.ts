// Releases as a person reads them: what differs, what was live when, and which of the three ways
// of promoting applies (releases.md).
import type { Change, ReleaseRow, RunRow, Traffic } from "../../../contracts/api";
import { count } from "../lib/format";
import { NEVER_REFUSES, score } from "../lib/say";
import { settingName } from "../lib/words";

export const RELEASE_STATE = {
  building: { label: "Being built", tone: "hold" },
  ready: { label: "Built, not live", tone: "hold" },
  failed: { label: "Failed to build", tone: "fail" },
  live: { label: "Live", tone: "pass" },
  retired: { label: "Was live", tone: null },
} as const;

/** A setting's value in words. Scores are millionths, and the lowest one means no line at all. */
export function settingValue(path: string, value: string | number | null): string {
  if (value === null) return "not set";
  if (path === "refusal_threshold")
    return Number(value) === NEVER_REFUSES ? "not tuned" : score(Number(value));
  const n = Number(value);
  if (/_bp$/.test(path) && Number.isFinite(n)) return `${n / 100}%`;
  return Number.isFinite(n) && String(value).trim() !== "" ? count(n) : String(value).replaceAll("_", " ");
}

export interface Difference {
  key: string;
  /** What kind of difference, for grouping them under one heading. */
  group: "Documents" | "Settings";
  what: string;
  /** Empty when there is nothing to say: documents that can't be named have no "before". */
  before: string;
  after: string;
  /** How many differences the line stands for, when it is more than one. */
  stands_for?: number;
}

export function differences(changes: Change[]): Difference[] {
  const out: Difference[] = [];
  const documents = new Map<string, Difference>();
  for (const c of changes) {
    if (c.path === "documents_hidden") {
      // Documents the reader can't open are never named, only counted.
      out.unshift({
        key: c.path,
        group: "Documents",
        what: "Documents you can't open",
        before: "",
        after: `${count(Number(c.after))} changed, not named`,
        stands_for: Number(c.after),
      });
    } else if (c.document) {
      // A version replaced arrives as one removal and one addition, and reads as one line.
      const d = documents.get(c.document.document_id) ?? {
        key: c.document.document_id,
        group: "Documents" as const,
        what: c.document.title || "Deleted document",
        before: "not included",
        after: "removed",
      };
      if (c.before !== null) d.before = `version ${c.before}`;
      if (c.after !== null) d.after = `version ${c.after}`;
      documents.set(d.key, d);
    } else {
      // Hashes and pinned names change together with what they stand for, and say nothing by themselves.
      const hash = /sha256$/.test(c.path);
      out.push({
        key: c.path,
        group: "Settings",
        what: settingName(c.path),
        before: hash ? "one text" : settingValue(c.path, c.before),
        after: hash ? "another" : settingValue(c.path, c.after),
      });
    }
  }
  return [...documents.values(), ...out];
}

const DAY = new Intl.DateTimeFormat("en-GB", { day: "numeric", month: "short", timeZone: "UTC" });
const TIME = new Intl.DateTimeFormat("en-GB", { hour: "2-digit", minute: "2-digit", timeZone: "UTC" });

/** "3 Dec to 9 Dec", or the times when it began and ended on one day. */
export function stretch({ from, to, live }: Span): string {
  const day = DAY.format(from);
  const sameDay = new Date(from).toISOString().slice(0, 10) === new Date(to).toISOString().slice(0, 10);
  if (!sameDay) return `${day} to ${live ? "now" : DAY.format(to)}`;
  return `${day}, ${TIME.format(from)} to ${live ? "now" : TIME.format(to)}`;
}

export interface Span {
  release: number;
  from: number;
  to: number;
  live: boolean;
}

/** The latest change of what is live, when it was a roll back: why the live release is live. */
export function rolledBack(history: Traffic["history"]) {
  const last = [...history].sort((a, b) => a.at.localeCompare(b.at)).at(-1);
  return last?.change === "roll_back" ? { from: last.from?.number ?? null, reason: last.reason } : null;
}

/** Each stretch during which one release was live, oldest first. */
export function spans(history: Traffic["history"], now: number): Span[] {
  const changes = [...history].sort((a, b) => a.at.localeCompare(b.at));
  const out: Span[] = [];
  for (const h of changes) {
    const last = out.at(-1);
    if (!h.to || last?.release === h.to.number) continue;
    const at = Date.parse(h.at);
    if (last) {
      last.to = at;
      last.live = false;
    }
    out.push({ release: h.to.number, from: at, to: now, live: true });
  }
  return out;
}

export type Way =
  | { kind: "first" }
  | { kind: "gate"; decision_id: string; run_id: string; live: number }
  | { kind: "without"; live: number | null };

/** The newest run that compared exactly the live release with this one. Only its newest word counts. */
export function gateRun(release: ReleaseRow, live: ReleaseRow | null, runs: RunRow[]): RunRow | null {
  if (!live) return null;
  const compared = runs
    .filter((r) => r.live?.release_id === live.release_id && r.candidate?.release_id === release.release_id)
    .sort((a, b) => b.started_at.localeCompare(a.started_at));
  return compared[0]?.decision === "promote" ? compared[0] : null;
}
