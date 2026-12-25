import {
  createRootRoute,
  createRoute,
  createRouter,
  Link,
  Outlet,
  RouterProvider,
  redirect,
  useRouter,
} from "@tanstack/react-router";
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { loadReport, NoSuchReport, REPORTS } from "./lib/data";
import { apply, printInLight, savedAppearance } from "./lib/theme";
import type { Change } from "./lib/types";
import { CHANGE, LOST, type LostKey } from "./lib/words";
import { ReportScreen, type Search, STATE_NAMES } from "./report/ReportScreen";
import "./styles/tokens.css";
import "./styles/base.css";
import "./styles/app.css";
import "./styles/evidence.css";
import "./styles/report.css";

const rootRoute = createRootRoute({
  component: Outlet,
  notFoundComponent: () => <Problem title="There is no page here." />,
});

const home = createRoute({
  getParentRoute: () => rootRoute,
  path: "/",
  beforeLoad: () => {
    throw redirect({ to: "/reports/$state", params: { state: "ready" } });
  },
});

// Anything unexpected in the address is dropped, so a mistyped link still opens the report.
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

const report = createRoute({
  getParentRoute: () => rootRoute,
  path: "/reports/$state",
  validateSearch,
  loader: ({ params }) => loadReport(params.state),
  staleTime: Number.POSITIVE_INFINITY,
  pendingComponent: () => (
    <main className="problem" aria-busy="true">
      <p>Reading the report.</p>
    </main>
  ),
  errorComponent: ({ error }) =>
    error instanceof NoSuchReport ? (
      <Problem title="There is no report with that name." />
    ) : (
      <Problem
        title="The report could not be read."
        detail={error instanceof Error ? error.message : "Unknown error."}
        retry
      />
    ),
  component: function Page() {
    const data = report.useLoaderData();
    const { state } = report.useParams();
    const search = report.useSearch();
    const navigate = report.useNavigate();
    return (
      <ReportScreen
        key={state}
        id={state}
        report={data.report}
        questions={data.questions}
        search={search}
        onSearch={(next, replace = false) => {
          void navigate({ to: ".", search: next, replace, resetScroll: false });
        }}
        onReport={(id) => {
          void navigate({ to: "/reports/$state", params: { state: id }, search: {} });
        }}
      />
    );
  },
});

function Problem({ title, detail, retry }: { title: string; detail?: string; retry?: boolean }) {
  const router = useRouter();
  return (
    <main className="problem">
      <h1>{title}</h1>
      <p>{detail ?? "Open one of the reports below."}</p>
      {retry && (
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

const router = createRouter({ routeTree: rootRoute.addChildren([home, report]) });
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
