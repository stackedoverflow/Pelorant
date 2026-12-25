// Who is signed in, and everything that must be forgotten when that or the domain changes.
import { get, refresh, signedIn } from "../lib/api";
import type { Me } from "../lib/record";

let me: Promise<Me> | null = null;
const forget = new Set<() => void>();

export const onForget = (clear: () => void) => void forget.add(clear);
export function forgetAll() {
  me = null;
  for (const clear of forget) clear();
}

/** Null when there is no sign-in to resume. */
export async function whoAmI(): Promise<Me | null> {
  if (!signedIn() && !(await refresh())) return null;
  me ??= get<Me>("/me").catch((error: unknown) => {
    me = null;
    throw error;
  });
  return me;
}
