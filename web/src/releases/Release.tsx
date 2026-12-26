// One release: what it is made of and what changed. Publishing and promoting come with the Releases screen.
import { getRouteApi } from "@tanstack/react-router";
import { Page } from "../app/Page";
import { useScope } from "../app/scope";
import { count, moment } from "../lib/format";
import { RELEASE_STATE } from "./model";
import { Differences } from "./Releases";

const route = getRouteApi("/d/$domain/releases/$release");

const WARNING = {
  threshold_not_tuned: "Refusal threshold not tuned: it never refuses on a low score.",
  sends_text_to_hosted_model: "Text is sent to a hosted model.",
  model_version_not_pinned: "The model version is not pinned.",
  no_reranker: "There is no reranker.",
};

export default function ReleasePage() {
  const { detail: r, changes } = route.useLoaderData();
  const { domain } = useScope();
  const hidden = Number(r.manifest.documents_hidden ?? 0);
  return (
    <Page
      crumbs={[{ label: "Releases", to: `/d/${domain.slug}/releases` }, { label: `Release ${r.number}` }]}
    >
      <h1 className="screen-title">Release {r.number}</h1>
      <p className="lede">
        {RELEASE_STATE[r.state].label}.{r.gated === "without_gate" && " Promoted without the gate."}{" "}
        {r.note ? `${r.note.replace(/\.$/, "")}.` : "No note."} Built {moment(r.created_at)}
        {r.created_by ? ` by ${r.created_by}` : ""}, from {count(r.documents)} documents.
      </p>
      {hidden > 0 && (
        <p className="notice">
          {count(hidden)} of its documents can't be shown to you, so they aren't named here, and what is shown
          won't add up to the release's ID.
        </p>
      )}
      {r.warnings.map((w) => (
        <p key={w} className="notice">
          {WARNING[w]}
        </p>
      ))}
      <section>
        <h2>What changed</h2>
        <Differences changes={changes} />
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
