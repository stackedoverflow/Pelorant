import { useRouteContext } from "@tanstack/react-router";
import type { Me } from "../lib/record";

export interface Scope {
  me: Me;
  domain: Me["domains"][number];
  /** `/organisations/{org}/domains/{domain}`, the start of every API path here. */
  base: string;
}

// Read from whichever route is showing: the overview has a scope too, outside any domain's address.
export const useScope = (): Scope =>
  useRouteContext({ strict: false, select: (c) => (c as { scope: Scope }).scope });

/** Whether the overview has anything for this person: it covers the domains whose answers they review. */
export const reviews = (me: Me) => me.domains.some((d) => (d.actions["trace.read_all"] ?? "no") !== "no");

/** Whether this person may do something here. The server checks again. */
export const can = (scope: Scope, action: string) => (scope.domain.actions[action] ?? "no") !== "no";
