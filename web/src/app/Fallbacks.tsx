// The states every screen shares: reading, not found, refused and unreachable.
import { Link, useRouter, useRouterState } from "@tanstack/react-router";
import { Problem } from "../lib/api";

export const Reading = () => (
  <main className="problem" aria-busy="true">
    <p>Reading.</p>
  </main>
);

// Who contracts/permissions.json lets in, for the screens a member can reach only by typing the address.
const REVIEWERS = "reviewers, domain owners and organisation admins";
const WHO: Record<string, string> = {
  analytics: `Analytics counts everyone's questions, so only ${REVIEWERS} may see it.`,
  reports: `Release reports show test questions and their answers, so only ${REVIEWERS} may see them.`,
  releases: `Only ${REVIEWERS} may see releases.`,
  tests: `Test sets hold the questions releases are judged on, so only ${REVIEWERS} may see them.`,
};

export function Failed({ error }: { error: unknown }) {
  const router = useRouter();
  const screen = useRouterState({ select: (s) => s.location.pathname.split("/")[3] ?? "" });
  const problem = error instanceof Problem ? error : null;
  // Asking again can't change what is there or what a role allows.
  const hopeless = problem?.status === 403 || problem?.status === 404 || problem?.code === "not_for_tuning";
  const who = problem?.status === 403 ? WHO[screen] : undefined;
  const title =
    problem?.status === 404
      ? "There is nothing here by that name."
      : problem?.status === 403
        ? "Your role doesn't allow this."
        : problem?.code === "not_for_tuning"
          ? "This run can't be used to choose a refusal line."
          : "This could not be read.";
  return (
    <main className="problem">
      <h1>{title}</h1>
      <p>{who ?? (error instanceof Error ? error.message : "Unknown error.")}</p>
      {who && <p>Ask an organisation admin if you need it.</p>}
      {problem?.status === 401 ? (
        <Link to="/signin" className="button primary">
          Sign in
        </Link>
      ) : (
        <p>
          {!hopeless && (
            <>
              <button type="button" className="button primary" onClick={() => void router.invalidate()}>
                Try again
              </button>{" "}
            </>
          )}
          <Link to="/">Back to the start</Link>
        </p>
      )}
    </main>
  );
}
