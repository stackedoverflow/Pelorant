// The two ways into a report, loaded only when one is opened.
import { getRouteApi } from "@tanstack/react-router";
import { useRail } from "../app/Page";
import type { Report } from "../lib/types";
import { Alone } from "./Alone";
import { ReportScreen } from "./ReportScreen";
import "../styles/evidence.css";
import "../styles/report.css";
import "../styles/alone.css";

const example = getRouteApi("/reports/$state");
const real = getRouteApi("/d/$domain/reports/$run");

export function Example() {
  const data = example.useLoaderData();
  const { state } = example.useParams();
  const search = example.useSearch();
  const navigate = example.useNavigate();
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
}

export function Real() {
  const data = real.useLoaderData();
  const { run: id, domain } = real.useParams();
  const search = real.useSearch();
  const navigate = real.useNavigate();
  const { rail } = useRail();
  // A run of one release has no comparison to draw, so it has a report of its own.
  if (data.report.run.kind === "single")
    return (
      <Alone
        key={id}
        report={data.report}
        questions={data.questions.items}
        group={search.row}
        fault={search.lost}
        onFilter={(next) => {
          void navigate({
            to: ".",
            search: {
              ...(next.group && { row: next.group }),
              ...(next.fault && { lost: next.fault as never }),
            },
            replace: true,
            resetScroll: false,
          });
        }}
      />
    );
  const releases = (["live", "candidate"] as const).flatMap((side) => {
    const release = data.report.run[`${side}_release_id` as keyof Report["run"]];
    return typeof release === "string" ? [{ side, release }] : [];
  });
  return (
    <ReportScreen
      key={id}
      id={id}
      report={data.report}
      questions={data.questions}
      search={search}
      rail={rail}
      traceHref={(trace) => `/d/${domain}/traces/${trace}`}
      releaseLinks={releases.map((r) => ({ side: r.side, href: `/d/${domain}/releases/${r.release}` }))}
      onSearch={(next, replace = false) => {
        void navigate({ to: ".", search: next, replace, resetScroll: false });
      }}
      onReport={() => {}}
    />
  );
}
