import { getRouteApi } from "@tanstack/react-router";
import type { Me } from "../lib/record";

export interface Scope {
  me: Me;
  domain: Me["domains"][number];
  /** `/organisations/{org}/domains/{domain}`, the start of every API path here. */
  base: string;
}

const layout = getRouteApi("/d/$domain");
export const useScope = (): Scope => layout.useRouteContext().scope;
