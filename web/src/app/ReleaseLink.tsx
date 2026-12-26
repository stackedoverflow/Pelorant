// A release's name, as a link only for a role that may open it. Anyone else reads the same words.
import { Link } from "@tanstack/react-router";
import { can, useScope } from "./scope";

export function ReleaseLink({ id, children }: { id: string; children: React.ReactNode }) {
  const scope = useScope();
  if (!can(scope, "eval.read")) return <>{children}</>;
  return (
    <Link to="/d/$domain/releases/$release" params={{ domain: scope.domain.slug, release: id }}>
      {children}
    </Link>
  );
}
