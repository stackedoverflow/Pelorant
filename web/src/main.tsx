import {
  createRootRoute,
  createRoute,
  createRouter,
  Link,
  lazyRouteComponent,
  Outlet,
  RouterProvider,
  redirect,
  useRouter,
} from "@tanstack/react-router";
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import type {
  AnswerRow,
  Deletion,
  DocumentDetail,
  DocumentRow,
  DomainOverview,
  Draft,
  Job,
  Page as Listed,
  ParsedView,
  RefusalLine,
  Release,
  ReleaseRow,
  RunRow,
  Change as SettingChange,
  TestQuestions,
  TestSet,
  TraceComparison,
  TraceView,
  Traffic,
} from "../../contracts/api";
import { type Asked, loadAnalytics } from "./analytics/load";
import { KEYS, query } from "./answers/filters";
import { Failed, Reading } from "./app/Fallbacks";
import { can, reviews, type Scope } from "./app/scope";
import { whoAmI } from "./app/session";
import type { Group } from "./documents/Upload";
import { get, Problem } from "./lib/api";
import { loadReport, NoSuchReport, REPORTS, STATE_NAMES } from "./lib/data";
import { apply, printInLight, savedAppearance } from "./lib/theme";
import type { Change, Questions, Report } from "./lib/types";
import { CHANGE, LOST, type LostKey } from "./lib/words";
import { gateRun, type Way } from "./releases/model";
import type { Search } from "./report/ReportScreen";
import { overall } from "./report/single";
import "./styles/tokens.css";
import "./styles/base.css";
import "./styles/app.css";
import "./styles/marks.css";
import "./styles/screens.css";

const rootRoute = createRootRoute({
  component: Outlet,
  notFoundComponent: () => <NoPage />,
});

function NoPage() {
  return (
    <main className="problem">
      <h1>There is no page here.</h1>
      <p>
        <Link to="/">Go to the start</Link>
      </p>
    </main>
  );
}

// Anything unexpected in the address is dropped, so a mistyped link still opens the screen.
function validateSearch(raw: Record<string, unknown>): Search {
  const search: Search = {};
  if (typeof raw.row === "string") search.row = raw.row;
  if (typeof raw.q === "string") search.q = raw.q;
  // "unrecorded" is a failed question whose record doesn't say where it was lost.
  if (typeof raw.lost === "string" && (raw.lost in LOST || raw.lost === "unrecorded"))
    search.lost = raw.lost as LostKey;
  if (typeof raw.change === "string" && raw.change in CHANGE) search.change = raw.change as Change;
  if (raw.view === "table") search.view = "table";
  if (typeof raw.look === "number" && Number.isInteger(raw.look) && raw.look > 0) search.look = raw.look;
  return search;
}
const text =
  <K extends string>(...keys: K[]) =>
  (raw: Record<string, unknown>) =>
    Object.fromEntries(keys.filter((k) => typeof raw[k] === "string").map((k) => [k, raw[k]])) as Partial<
      Record<K, string>
    >;

// Example reports, kept for development. They are not any organisation's data.
const example = createRoute({
  getParentRoute: () => rootRoute,
  path: "/reports/$state",
  validateSearch,
  loader: ({ params }) => loadReport(params.state),
  staleTime: Number.POSITIVE_INFINITY,
  pendingComponent: Reading,
  errorComponent: ({ error }) => <ExampleProblem error={error} />,
  component: lazyRouteComponent(() => import("./report/routes"), "Example"),
});

function ExampleProblem({ error }: { error: unknown }) {
  const router = useRouter();
  const missing = error instanceof NoSuchReport;
  return (
    <main className="problem">
      <h1>{missing ? "There is no report with that name." : "The report could not be read."}</h1>
      <p>{missing ? "Open one of the reports below." : "Example reports are only there in development."}</p>
      {!missing && (
        <button type="button" className="button primary" onClick={() => void router.invalidate()}>
          Try again
        </button>
      )}
      <ul>
        {REPORTS.map((id) => (
          <li key={id}>
            <Link to="/reports/$state" params={{ state: id }}>
              {STATE_NAMES[id] ?? id}
            </Link>
          </li>
        ))}
      </ul>
    </main>
  );
}

const signin = createRoute({
  getParentRoute: () => rootRoute,
  path: "/signin",
  component: lazyRouteComponent(() => import("./app/SignIn")),
});

async function signedInOr(next: string) {
  const me = await whoAmI();
  if (!me) throw redirect({ to: "/signin", search: { next } as never });
  return me;
}

const home = createRoute({
  getParentRoute: () => rootRoute,
  path: "/",
  pendingComponent: Reading,
  errorComponent: Failed,
  beforeLoad: async ({ location }): Promise<{ scope: Scope }> => {
    const me = await signedInOr(location.href);
    // The rail's links need a domain to point into, though this screen covers them all.
    const first = me.domains[0];
    if (!first || !me.organisation) throw new Problem(403, "forbidden", NO_DOMAIN);
    // Somebody who only asks starts at the question, not at an overview with nothing in it.
    if (!reviews(me)) throw redirect({ to: "/d/$domain/ask", params: { domain: first.slug } });
    const base = `/organisations/${me.organisation.org_id}/domains/${first.domain_id}`;
    return { scope: { me, domain: first, base } };
  },
  validateSearch: (raw: Record<string, unknown>): { domain?: string } =>
    typeof raw.domain === "string" ? { domain: raw.domain } : {},
  loader: ({ context }) =>
    get<DomainOverview[]>(`/organisations/${context.scope.me.organisation?.org_id}/overview`),
  component: lazyRouteComponent(() => import("./overview/Overview")),
});
const NO_DOMAIN = "Your account isn't part of a domain. Ask an organisation admin to add you to one.";

const domain = createRoute({
  getParentRoute: () => rootRoute,
  path: "/d/$domain",
  pendingComponent: Reading,
  errorComponent: Failed,
  beforeLoad: async ({ params, location }): Promise<{ scope: Scope }> => {
    const me = await signedInOr(location.href);
    const found = me.domains.find((d) => d.slug === params.domain);
    if (!found || !me.organisation) throw new Problem(404, "not_found", "Check the address.");
    const base = `/organisations/${me.organisation.org_id}/domains/${found.domain_id}`;
    return { scope: { me, domain: found, base } };
  },
  component: Outlet,
});
// The overview covers every domain, so a domain's own address opens it there, not an empty page.
const domainHome = createRoute({
  getParentRoute: () => domain,
  path: "/",
  beforeLoad: ({ params }) => {
    throw redirect({ to: "/", search: { domain: params.domain } });
  },
});
const screen = { getParentRoute: () => domain, pendingComponent: Reading, errorComponent: Failed };

const ask = createRoute({
  ...screen,
  path: "/ask",
  validateSearch: (raw: Record<string, unknown>): { a?: string } =>
    typeof raw.a === "string" ? { a: raw.a } : {},
  loaderDeps: ({ search }) => ({ a: search.a }),
  // An answer that can't be read leaves the screen usable, and the screen says so.
  loader: ({ context, deps }) =>
    deps.a ? get<TraceView>(`${context.scope.base}/traces/${deps.a}`).catch(() => null) : null,
  component: lazyRouteComponent(() => import("./ask/Ask")),
});

const reports = createRoute({
  ...screen,
  path: "/reports",
  // A row for a run of one release shows its share of right answers, which only its report holds.
  loader: async ({ context }) => {
    const runs = await get<RunRow[]>(`${context.scope.base}/runs`);
    const alone = await Promise.all(
      runs
        .filter((r) => r.kind === "single")
        // A run with no report yet, or one that can't be read, is listed without a score.
        .map((r) =>
          get<Report>(`${context.scope.base}/runs/${r.run_id}`).then(
            (report) => [r.run_id, overall(report)] as const,
            () => [r.run_id, null] as const,
          ),
        ),
    );
    return { runs, alone: Object.fromEntries(alone) };
  },
  component: lazyRouteComponent(() => import("./reports/List")),
});

const NoReport = lazyRouteComponent(() => import("./reports/NoReport"));

/** A run's questions, every page of them. */
async function everyQuestion(at: string): Promise<Questions> {
  const first = await get<Questions>(`${at}/questions`);
  let cursor = first.next_cursor;
  while (cursor) {
    const more = await get<typeof first>(`${at}/questions?cursor=${encodeURIComponent(cursor)}`);
    first.items.push(...more.items);
    cursor = more.next_cursor;
  }
  return first;
}

const refusal = createRoute({
  ...screen,
  path: "/reports/$run/refusal",
  loader: async ({ context, params }) => {
    const at = `${context.scope.base}/runs/${params.run}`;
    const [data, asked] = await Promise.all([get<RefusalLine>(`${at}/refusal-line`), everyQuestion(at)]);
    return { data, questions: asked.items };
  },
  component: lazyRouteComponent(() => import("./refusal/Refusal")),
});

const run = createRoute({
  ...screen,
  errorComponent: ({ error }) =>
    error instanceof Problem && error.code === "no_report" ? <NoReport /> : <Failed error={error} />,
  path: "/reports/$run",
  validateSearch,
  loader: async ({ context, params }) => {
    const at = `${context.scope.base}/runs/${params.run}`;
    const [report, questions] = await Promise.all([get<Report>(at), everyQuestion(at)]);
    return { report, questions };
  },
  component: lazyRouteComponent(() => import("./report/routes"), "Real"),
});

const trace = createRoute({
  ...screen,
  path: "/traces/$trace",
  validateSearch: text("p", "run"),
  loader: ({ context, params }) => get<TraceView>(`${context.scope.base}/traces/${params.trace}`),
  component: lazyRouteComponent(() => import("./trace/Trace")),
});

const compare = createRoute({
  ...screen,
  path: "/compare",
  validateSearch: text("a", "b"),
  loaderDeps: ({ search }) => search as { a?: string; b?: string },
  loader: async ({ context, deps }) => {
    const { base } = context.scope;
    // The traces say which version each passage is and what it says. Without them the ids still compare.
    const view = (id?: string) => get<TraceView>(`${base}/traces/${id}`).catch(() => null);
    const [comparison, traffic, one, two] = await Promise.all([
      get<TraceComparison>(`${base}/traces/${deps.a}/compare?with=${deps.b}`),
      // Only says which release is live now, so a role that may not read it still gets the comparison.
      can(context.scope, "eval.read") ? get<Traffic>(`${base}/traffic`).catch(() => null) : null,
      view(deps.a),
      view(deps.b),
    ]);
    return { comparison, traffic, views: [one, two] as const };
  },
  component: lazyRouteComponent(() => import("./trace/Compare")),
});

const documents = createRoute({
  ...screen,
  path: "/documents",
  validateSearch: (raw: Record<string, unknown>): { q?: string; state?: string } => ({
    ...((typeof raw.q === "string" || typeof raw.q === "number") && { q: String(raw.q) }),
    ...(typeof raw.state === "string" && { state: raw.state }),
  }),
  loaderDeps: ({ search }) => search,
  loader: async ({ context, deps }) => {
    const { scope } = context;
    const query = new URLSearchParams(deps as Record<string, string>).toString();
    const [documents, jobs, deletions] = await Promise.all([
      get<Listed<DocumentRow>>(`${scope.base}/documents?limit=200&${query}`),
      // Asking for what the role may not read would fail the whole screen.
      can(scope, "eval.read") ? get<Job[]>(`${scope.base}/jobs?active=true`) : [],
      can(scope, "document.delete") ? get<Deletion[]>(`${scope.base}/deletions`) : [],
    ]);
    return { documents, jobs, deletions, groups: await groupsFor(scope) };
  },
  component: lazyRouteComponent(() => import("./documents/List")),
});

/** The groups to choose from, for whoever may upload here. Nobody else is offered a choice. */
const groupsFor = (scope: Scope) =>
  can(scope, "document.upload") ? get<Group[]>(`${scope.base}/access-groups`) : Promise.resolve([]);

const document_ = createRoute({
  ...screen,
  path: "/documents/$document",
  validateSearch: (raw: Record<string, unknown>): { v?: string; page?: number } => ({
    ...((typeof raw.v === "string" || typeof raw.v === "number") && { v: String(raw.v) }),
    ...(typeof raw.page === "number" && { page: raw.page }),
  }),
  loaderDeps: ({ search }) => ({ v: search.v }),
  loader: async ({ context, params, deps }) => {
    const { scope } = context;
    const at = `${scope.base}/documents/${params.document}`;
    const detail = await get<DocumentDetail>(at);
    const version = deps.v ?? detail.current_version ?? detail.history[0]?.version;
    const state = detail.history.find((h) => h.version === version)?.state;
    const view =
      version && state === "ready"
        ? await get<ParsedView>(`${at}/versions/${encodeURIComponent(version)}`)
        : null;
    return { detail, view, groups: await groupsFor(scope) };
  },
  component: lazyRouteComponent(() => import("./documents/Document")),
});

const releases = createRoute({
  ...screen,
  path: "/releases",
  // A refusal line chosen on its own screen, in millionths, to start the new release from.
  validateSearch: (raw: Record<string, unknown>): { line?: number } =>
    typeof raw.line === "number" && Number.isInteger(raw.line) ? { line: raw.line } : {},
  loader: async ({ context }) => {
    const { scope } = context;
    const [releases, traffic, jobs, draft, runs] = await Promise.all([
      get<ReleaseRow[]>(`${scope.base}/releases`),
      get<Traffic>(`${scope.base}/traffic`),
      get<Job[]>(`${scope.base}/jobs?active=true`),
      can(scope, "release.create") ? get<Draft>(`${scope.base}/releases/draft`) : null,
      can(scope, "eval.read") ? get<RunRow[]>(`${scope.base}/runs`) : [],
    ]);
    // Which of the three ways of promoting applies, for each release that could be.
    const first = !traffic.history.some((h) => h.to);
    const ways: Record<string, Way> = {};
    for (const release of releases) {
      if (release.state !== "ready") continue;
      const run = gateRun(release, traffic.live, runs);
      const report = run ? await get<Report>(`${scope.base}/runs/${run.run_id}`) : null;
      ways[release.release_id] = first
        ? { kind: "first" }
        : run && report?.decision && traffic.live
          ? {
              kind: "gate",
              decision_id: report.decision.decision_id,
              run_id: run.run_id,
              live: traffic.live.number,
            }
          : { kind: "without", live: traffic.live?.number ?? null };
    }
    return { releases, traffic, jobs, draft, ways };
  },
  component: lazyRouteComponent(() => import("./releases/Releases")),
});

const answers = createRoute({
  ...screen,
  path: "/answers",
  validateSearch: (raw: Record<string, unknown>) =>
    Object.fromEntries(
      [...KEYS, "cursor"]
        .filter((k) => ["string", "number", "boolean"].includes(typeof raw[k]))
        .map((k) => [k, String(raw[k])]),
    ) as Record<string, string>,
  loaderDeps: ({ search }) => search,
  loader: ({ context, deps }) => {
    const cursor = deps.cursor ? `&cursor=${encodeURIComponent(deps.cursor)}` : "";
    return get<Listed<AnswerRow> & { searched: number | null; total: number }>(
      `${context.scope.base}/answers?${query(deps)}${cursor}`,
    );
  },
  component: lazyRouteComponent(() => import("./answers/Answers")),
});

const analytics = createRoute({
  ...screen,
  path: "/analytics",
  validateSearch: (raw: Record<string, unknown>): Asked => ({
    ...(typeof raw.m === "string" && { m: raw.m }),
    ...((typeof raw.days === "string" || typeof raw.days === "number") && { days: String(raw.days) }),
    ...(typeof raw.stage === "string" && { stage: raw.stage }),
    ...(typeof raw.a === "string" && { a: raw.a }),
    ...(typeof raw.b === "string" && { b: raw.b }),
    ...((raw.kind === "live" || raw.kind === "eval" || raw.kind === "all") && { kind: raw.kind }),
  }),
  // Choosing a stage redraws what is already here.
  loaderDeps: ({ search }) => ({
    m: search.m,
    days: search.days,
    a: search.a,
    b: search.b,
    kind: search.kind,
  }),
  loader: ({ context, deps }) => loadAnalytics(context.scope, deps as Asked),
  component: lazyRouteComponent(() => import("./analytics/Analytics")),
});

const tests = createRoute({
  ...screen,
  path: "/tests",
  loader: async ({ context }) => {
    const { scope } = context;
    const [sets, runs, releases] = await Promise.all([
      get<TestSet[]>(`${scope.base}/test-sets`),
      get<RunRow[]>(`${scope.base}/runs`),
      get<ReleaseRow[]>(`${scope.base}/releases`),
    ]);
    return { sets, runs, releases };
  },
  component: lazyRouteComponent(() => import("./tests/TestSets")),
});

const review = createRoute({
  ...screen,
  path: "/tests/$set/review",
  // Always read again: what is waiting changes with every decision.
  gcTime: 0,
  loader: ({ context, params }) =>
    get<TestQuestions>(`${context.scope.base}/test-sets/${params.set}/questions?state=waiting`),
  component: lazyRouteComponent(() => import("./review/Review")),
});

const release = createRoute({
  ...screen,
  path: "/releases/$release",
  loader: async ({ context, params }) => {
    const at = `${context.scope.base}/releases/${params.release}`;
    const [detail, changes] = await Promise.all([get<Release>(at), get<SettingChange[]>(`${at}/changes`)]);
    return { detail, changes };
  },
  component: lazyRouteComponent(() => import("./releases/Release")),
});

const router = createRouter({
  routeTree: rootRoute.addChildren([
    home,
    signin,
    example,
    domain.addChildren([
      domainHome,
      ask,
      answers,
      documents,
      document_,
      releases,
      release,
      reports,
      run,
      refusal,
      trace,
      compare,
      tests,
      review,
      analytics,
    ]),
  ]),
  defaultPreload: false,
});
declare module "@tanstack/react-router" {
  interface Register {
    router: typeof router;
  }
}

const root = document.getElementById("root");
if (!root) throw new Error("index.html has no #root element");
apply(savedAppearance());
printInLight();
createRoot(root).render(
  <StrictMode>
    <RouterProvider router={router} />
  </StrictMode>,
);
