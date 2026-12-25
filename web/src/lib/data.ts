import type { Questions, Report } from "./types";

// Example reports live in web/fixtures/report. The development server and the browser tests
// serve them; a built site holds none.
export const REPORTS = [
  "ready",
  "rejected",
  "rolled_back",
  "inconclusive",
  "running",
  "not_calibrated",
  "stopped",
];

export class NoSuchReport extends Error {}

async function read<T>(name: string): Promise<T> {
  const response = await fetch(`/fixtures/report/${name}.json`);
  if (!response.ok) throw new Error(`The report file answered ${response.status}.`);
  return (await response.json()) as T;
}

export async function loadReport(id: string): Promise<{ report: Report; questions: Questions }> {
  if (!REPORTS.includes(id)) throw new NoSuchReport(id);
  const [report, questions] = await Promise.all([read<Report>(id), read<Questions>(`${id}-questions`)]);
  return { report, questions };
}

export const STATE_NAMES: Record<string, string> = {
  ready: "Ready to promote",
  rejected: "Rejected",
  rolled_back: "Rolled back",
  inconclusive: "Inconclusive",
  running: "Still running",
  not_calibrated: "Judge not calibrated",
  stopped: "Stopped early",
};
