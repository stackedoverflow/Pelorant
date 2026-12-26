// The platform API and the two tokens. Tokens live in memory only; the refresh token is a
// cookie this page can't read (contracts/api.d.ts, Session).
import type { ApiError, Session } from "../../../contracts/api";

export class Problem extends Error {
  constructor(
    readonly status: number,
    readonly code: string,
    message: string,
    readonly retryAfter?: number,
  ) {
    super(message);
  }
}

let session: Session | null = null;
let asking: Promise<boolean> | null = null;

export async function problemFrom(response: Response): Promise<Problem> {
  const body = (await response.json().catch(() => null)) as ApiError | null;
  const wait = Number(response.headers.get("retry-after")) || undefined;
  return new Problem(
    response.status,
    body?.error.code ?? "unreachable",
    body?.error.message ?? `The server answered ${response.status}. Try again.`,
    wait,
  );
}

async function send(path: string, init: RequestInit): Promise<Response> {
  try {
    return await fetch(path, init);
  } catch {
    throw new Problem(0, "offline", "The server can't be reached. Check the connection and try again.");
  }
}

export async function signIn(email: string, password: string): Promise<void> {
  const response = await send("/api/session", {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: JSON.stringify({ email, password }),
  });
  if (!response.ok) throw await problemFrom(response);
  session = (await response.json()) as Session;
}

async function rotate(): Promise<boolean> {
  const response = await send("/api/session/refresh", { method: "POST", headers: { "x-assay": "1" } });
  if (response.status === 401) {
    session = null;
    return false;
  }
  if (!response.ok) throw await problemFrom(response);
  session = (await response.json()) as Session;
  return true;
}

/** One refresh at a time, across tabs too: a rotated token used twice ends the whole sign-in. */
export function refresh(): Promise<boolean> {
  asking ??= navigator.locks.request("assay-session", rotate).finally(() => {
    asking = null;
  }) as Promise<boolean>;
  return asking;
}

export async function signOut(): Promise<void> {
  session = null;
  await send("/api/session", { method: "DELETE", headers: { "x-assay": "1" } });
}

export const signedIn = () => session !== null;

/** A token with at least half a minute left, or a 401 the router turns into sign-in. */
export async function token(kind: "access" | "gateway"): Promise<string> {
  if (!session || Date.parse(session.expires_at) - Date.now() < 30_000) await refresh();
  const value = kind === "access" ? session?.access_token : session?.gateway_token;
  if (value) return value;
  if (session) throw new Problem(403, "forbidden", "This account can't ask questions.");
  throw new Problem(401, "unauthorised", "Your sign-in has ended. Sign in again.");
}

export async function get<T>(path: string, signal?: AbortSignal): Promise<T> {
  const call = async () =>
    send(`/api${path}`, {
      headers: { authorization: `Bearer ${await token("access")}` },
      ...(signal && { signal }),
    });
  let response = await call();
  if (response.status === 401 && (await refresh())) response = await call();
  if (!response.ok) throw await problemFrom(response);
  return (await response.json()) as T;
}
