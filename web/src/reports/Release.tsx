// One release: what it is made of and what changed. Publishing and promoting come with the Releases screen.
import { getRouteApi } from "@tanstack/react-router";
import { Page } from "../app/Page";
import { useScope } from "../app/scope";
import { count, moment } from "../lib/format";
import { settingName } from "../lib/words";

const route = getRouteApi("/d/$domain/releases/$release");

const STATE = {
  building: "Being built",
  ready: "Built, not live",
  failed: "Failed to build",
  live: "Live",
  retired: "Was live",
};
const WARNING = {
  threshold_not_tuned: "The refusal threshold has not been tuned.",
  sends_text_to_hosted_model: "Text is sent to a hosted model.",
  model_version_not_pinned: "The model version is not pinned.",
  no_reranker: "There is no reranker.",
};

export default function ReleasePage() {
  const { detail: r, changes } = route.useLoaderData();
  const { domain } = useScope();
  return (
    <Page crumbs={[{ label: "Reports", to: `/d/${domain.slug}/reports` }, { label: `Release ${r.number}` }]}>
      <h1 className="screen-title">Release {r.number}</h1>
      <p className="lede">
        {STATE[r.state]}. {r.note ? `${r.note.replace(/\.$/, "")}.` : "No note."} Built {moment(r.created_at)}
        {r.created_by ? ` by ${r.created_by}` : ""}, from {count(r.documents)} documents.
      </p>
      {r.warnings.map((w) => (
        <p key={w} className="notice">
          {WARNING[w]}
        </p>
      ))}
      <section>
        <h2>What changed</h2>
        {changes.length === 0 ? (
          <p>Nothing differs from the release it is compared with.</p>
        ) : (
          <table className="plain">
            <thead>
              <tr>
                <th scope="col">Setting</th>
                <th scope="col">Before</th>
                <th scope="col">This release</th>
              </tr>
            </thead>
            <tbody>
              {changes.map((c) => (
                <tr key={c.path}>
                  <th scope="row">{c.document ? c.document.title : settingName(c.path)}</th>
                  <td>{c.before ?? "Not set"}</td>
                  <td>{c.after ?? "Removed"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </section>
      <section>
        <h2>Models</h2>
        <table className="plain">
          <thead>
            <tr>
              <th scope="col">Job</th>
              <th scope="col">Model</th>
              <th scope="col">Where it runs</th>
            </tr>
          </thead>
          <tbody>
            {r.providers.map((p) => (
              <tr key={p.job}>
                <th scope="row">{p.job}</th>
                <td>{p.model}</td>
                <td>{p.hosted ? `Hosted, ${p.provider}` : "On this machine"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </section>
      <section>
        <h2>Prompt</h2>
        <pre className="text">{r.prompt.body}</pre>
      </section>
    </Page>
  );
}
