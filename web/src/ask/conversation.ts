// The last question of each domain, kept while the app is open so that going to its trace and
// back doesn't lose it. It never goes into storage, and a tenant switch drops it.
import { useSyncExternalStore } from "react";
import { onForget } from "../app/session";
import { problemFrom, token } from "../lib/api";
import { eventParser } from "../lib/sse";
import { apply, cut, type Exchange, start } from "./state";

const kept = new Map<string, Exchange>();
const running = new Map<string, AbortController>();
const listeners = new Set<() => void>();

function put(domain: string, next: Exchange) {
  kept.set(domain, next);
  for (const l of listeners) l();
}

onForget(() => {
  for (const c of running.values()) c.abort("forgotten");
  running.clear();
  kept.clear();
});

export function useExchange(domain: string) {
  return useSyncExternalStore(
    (l) => {
      listeners.add(l);
      return () => void listeners.delete(l);
    },
    () => kept.get(domain),
  );
}

export const stop = (domain: string) => running.get(domain)?.abort("stopped");

export async function ask(domain: string, question: string) {
  running.get(domain)?.abort("replaced");
  const controller = new AbortController();
  running.set(domain, controller);
  let x = start(question);
  const mine = () => running.get(domain) === controller;
  const set = (next: Exchange) => {
    x = next;
    if (mine()) put(domain, x);
  };
  set(x);
  try {
    const response = await fetch("/v1/ask", {
      method: "POST",
      headers: { authorization: `Bearer ${await token("gateway")}`, "content-type": "application/json" },
      body: JSON.stringify({ domain_id: domain, question }),
      signal: controller.signal,
    });
    if (!response.ok || !response.body) {
      const p = await problemFrom(response);
      const failure = { code: p.code, message: p.message, ...(p.retryAfter && { retryAfter: p.retryAfter }) };
      set({ ...x, phase: "failed", failure });
      return;
    }
    const feed = eventParser((event, data) => set(apply(x, event, data)));
    const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
    for (;;) {
      const { done, value } = await reader.read();
      if (done) break;
      feed(value);
    }
    set(cut(x, false));
  } catch (error) {
    if (x.phase === "streaming" || controller.signal.aborted)
      set(cut(x, controller.signal.reason === "stopped"));
    else {
      const message = error instanceof Error ? error.message : "The question could not be sent.";
      set({ ...x, phase: "failed", failure: { code: "offline", message } });
    }
  }
}
