import type { Questions, Report } from "./types";

// In development the fixtures stand in for the server. Only `loadReport` changes when there is one.
const files = import.meta.glob<string>("../../fixtures/report/*.json", {
  query: "?url",
  import: "default",
  eager: true,
});
const url = (name: string) => files[`../../fixtures/report/${name}.json`];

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
  const address = url(name);
  if (!address) throw new NoSuchReport(name);
  const response = await fetch(address);
  if (!response.ok) throw new Error(`The report file answered ${response.status}.`);
  return (await response.json()) as T;
}

export async function loadReport(id: string): Promise<{ report: Report; questions: Questions }> {
  if (!REPORTS.includes(id)) throw new NoSuchReport(id);
  const [report, questions] = await Promise.all([read<Report>(id), read<Questions>(`${id}-questions`)]);
  return { report, questions };
}
