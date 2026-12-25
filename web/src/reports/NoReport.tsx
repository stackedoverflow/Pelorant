// A run that exists but has nothing to report yet (409 no_report): where it is, and the way back.
import { Link, useRouter } from "@tanstack/react-router";
import { Page } from "../app/Page";
import { useScope } from "../app/scope";

export default function NoReport() {
  const { domain } = useScope();
  const router = useRouter();
  return (
    <Page crumbs={[{ label: "Reports", to: `/d/${domain.slug}/reports` }, { label: "No report yet" }]}>
      <h1 className="screen-title">No report yet</h1>
      <p className="lede">
        This run has nothing to report so far. It may be waiting to start, or no unit has been scored.
      </p>
      <p>
        <button type="button" className="button primary" onClick={() => void router.invalidate()}>
          Look again
        </button>{" "}
        <Link to="/d/$domain/reports" params={{ domain: domain.slug }} className="button">
          Back to all reports
        </Link>
      </p>
    </Page>
  );
}
