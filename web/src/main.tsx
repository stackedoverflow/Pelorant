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
  Release,
  RunRow,
  Change as SettingChange,
  TraceComparison,
  TraceView,
} from "../../contracts/api";
import { Failed, Reading } from "./app/Fallbacks";
import type { Scope } from "./app/scope";
import { whoAmI } from "./app/session";
import { get, Problem } from "./lib/api";
import { loadReport, NoSuchReport, REPORTS, STATE_NAMES } from "./lib/data";
import { apply, printInLight, savedAppearance } from "./lib/theme";
import type { Change, Questions, Report } from "./lib/types";
import { CHANGE, LOST, type LostKey } from "./lib/words";
import type { Search } from "./report/ReportScreen";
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
  if (typeof raw.lost === "string" && raw.lost in LOST) search.lost = raw.lost as LostKey;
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
  beforeLoad: async ({ location }) => {
    const me = await signedInOr(location.href);
    const first = me.domains[0];
    if (first) throw redirect({ to: "/d/$domain/ask", params: { domain: first.slug } });
  },
  component: () => (
    <main className="problem">
      <h1>No domain yet.</h1>
      <p>Your account isn't part of a domain. Ask an organisation admin to add you to one.</p>
    </main>
  ),
});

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
const screen = { getParentRoute: () => domain, pendingComponent: Reading, errorComponent: Failed };

const ask = createRoute({
  ...screen,
  path: "/ask",
  validateSearch: text("a"),
  component: lazyRouteComponent(() => import("./ask/Ask")),
});

const reports = createRoute({
  ...screen,
  path: "/reports",
  loader: ({ context }) => get<RunRow[]>(`${context.scope.base}/runs`),
  component: lazyRouteComponent(() => import("./reports/List")),
});

const NoReport = lazyRouteComponent(() => import("./reports/NoReport"));

const run = createRoute({
  ...screen,
  errorComponent: ({ error }) =>
    error instanceof Problem && error.code === "no_report" ? <NoReport /> : <Failed error={error} />,
  path: "/reports/$run",
  validateSearch,
  loader: async ({ context, params }) => {
    const at = `${context.scope.base}/runs/${params.run}`;
    const [report, first] = await Promise.all([
      get<Report>(at),
      get<Questions & { next_cursor?: string | null }>(`${at}/questions`),
    ]);
    let cursor = first.next_cursor;
    while (cursor) {
      const more = await get<typeof first>(`${at}/questions?cursor=${encodeURIComponent(cursor)}`);
      first.items.push(...more.items);
      cursor = more.next_cursor;
    }
    return { report, questions: first as Questions };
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
  loader: ({ context, deps }) =>
    get<TraceComparison>(`${context.scope.base}/traces/${deps.a}/compare?with=${deps.b}`),
  component: lazyRouteComponent(() => import("./trace/Compare")),
});

const release = createRoute({
  ...screen,
  path: "/releases/$release",
  loader: async ({ context, params }) => {
    const at = `${context.scope.base}/releases/${params.release}`;
    const [detail, changes] = await Promise.all([get<Release>(at), get<SettingChange[]>(`${at}/changes`)]);
    return { detail, changes };
  },
  component: lazyRouteComponent(() => import("./reports/Release")),
});

const router = createRouter({
  routeTree: rootRoute.addChildren([
    home,
    signin,
    example,
    domain.addChildren([ask, reports, run, trace, compare, release]),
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
