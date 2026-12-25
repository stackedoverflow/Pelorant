// The states every screen shares: reading, not found, refused and unreachable.
import { Link, useRouter } from "@tanstack/react-router";
import { Problem } from "../lib/api";

export const Reading = () => (
  <main className="problem" aria-busy="true">
    <p>Reading.</p>
  </main>
);

export function Failed({ error }: { error: unknown }) {
  const router = useRouter();
  const problem = error instanceof Problem ? error : null;
  const title =
    problem?.status === 404
      ? "There is nothing here by that name."
      : problem?.status === 403
        ? "Your role doesn't allow this."
        : "This could not be read.";
  return (
    <main className="problem">
      <h1>{title}</h1>
      <p>{error instanceof Error ? error.message : "Unknown error."}</p>
      {problem?.status === 401 ? (
        <Link to="/signin" className="button primary">
          Sign in
        </Link>
      ) : (
        <p>
          <button type="button" className="button primary" onClick={() => void router.invalidate()}>
            Try again
          </button>{" "}
          <Link to="/">Back to the start</Link>
        </p>
      )}
    </main>
  );
}
