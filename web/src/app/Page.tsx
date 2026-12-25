// The frame around every screen of the app: the rail, the path back, and ⌘K over real things.
import { Link, useRouter, useRouterState } from "@tanstack/react-router";
import { Suspense, useEffect, useState } from "react";
import type { AnswerRow, Page as Listed, RunRow } from "../../../contracts/api";
import { get, signOut } from "../lib/api";
import type { Command } from "../ui/CommandMenu";
import { later } from "../ui/later";
import { type Rail, Shell, useAppearance } from "../ui/Shell";
import { type Scope, useScope } from "./scope";
import { forgetAll } from "./session";

const CommandMenu = later(() => import("../ui/CommandMenu"));

export interface Crumb {
  label: string;
  /** Absent on the screen being shown. */
  to?: string;
}

export function useRail(): { rail: Rail; scope: Scope } {
  const scope = useScope();
  const router = useRouter();
  const path = useRouterState({ select: (s) => s.location.pathname });
  const root = `/d/${scope.domain.slug}`;
  const at = (part: string) => path.startsWith(`${root}/${part}`);
  const rail: Rail = {
    organisation: scope.me.organisation?.name ?? "No organisation",
    domain: scope.domain.name,
    nav: [
      { label: "Ask", href: `${root}/ask`, icon: "ask", current: at("ask") },
      { label: "Reports", href: `${root}/reports`, icon: "report", current: at("reports") },
    ],
    onSignOut: () => {
      void signOut().finally(() => {
        forgetAll();
        router.clearCache();
        void router.navigate({ to: "/signin" });
      });
    },
    ...(scope.me.domains.length > 1 && {
      domains: scope.me.domains.map((d) => ({ id: d.slug, label: d.name })),
      onDomain: (slug: string) => {
        // The last domain's data is gone before the next screen paints.
        forgetAll();
        router.clearCache();
        void router.navigate({ to: `/d/${slug}/ask` });
      },
    }),
  };
  return { rail, scope };
}

/** Real objects to jump to, read when the menu first opens. */
function useObjects(open: boolean, scope: Scope): Command[] {
  const router = useRouter();
  const [found, setFound] = useState<Command[]>([]);
  useEffect(() => {
    if (!open) return;
    const root = `/d/${scope.domain.slug}`;
    const go = (id: string, section: string, label: string, to: string): Command => ({
      id,
      section,
      label,
      run: () => void router.navigate({ to }),
    });
    // A list the role may not read is simply not offered.
    void Promise.all([
      get<Listed<AnswerRow>>(`${scope.base}/answers?limit=30`).catch(() => null),
      get<RunRow[]>(`${scope.base}/runs`).catch(() => null),
    ]).then(([answers, runs]) =>
      setFound([
        ...(answers?.items ?? []).map((a) =>
          go(
            a.trace_id,
            "Recent answers",
            a.question ?? `Answer ${a.trace_id}`,
            `${root}/traces/${a.trace_id}`,
          ),
        ),
        ...(runs ?? []).map((r) =>
          go(
            r.run_id,
            "Reports",
            `Release ${r.candidate?.number ?? "?"} against ${r.live?.number ?? "none"}: ${r.test_set}`,
            `${root}/reports/${r.run_id}`,
          ),
        ),
      ]),
    );
  }, [open, scope, router]);
  return [
    {
      id: "ask",
      section: "Go to",
      label: "Ask a question",
      run: () => void router.navigate({ to: `/d/${scope.domain.slug}/ask` }),
    },
    {
      id: "reports",
      section: "Go to",
      label: "Release reports",
      run: () => void router.navigate({ to: `/d/${scope.domain.slug}/reports` }),
    },
    ...found,
  ];
}

export function Page({
  crumbs,
  commands = [],
  docked,
  children,
}: {
  crumbs: Crumb[];
  commands?: Command[];
  docked?: boolean;
  children: React.ReactNode;
}) {
  const { rail, scope } = useRail();
  const appearance = useAppearance();
  const [open, setOpen] = useState(false);
  const objects = useObjects(open, scope);
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key.toLowerCase() === "k" && (e.metaKey || e.ctrlKey)) {
        e.preventDefault();
        setOpen(true);
      }
    };
    addEventListener("keydown", onKey);
    CommandMenu.preload();
    return () => removeEventListener("keydown", onKey);
  }, []);
  const themes = appearance.items.map((t) => ({
    id: `theme:${t.id}`,
    section: "Appearance",
    label: t.id === "contrast" ? "Turn high contrast on or off" : `Theme: ${t.label.toLowerCase()}`,
    run: () => appearance.choose(t.id),
  }));
  return (
    <Shell rail={rail} appearance={appearance} onCommands={() => setOpen(true)} docked={!!docked}>
      <main className="page app-page">
        <nav aria-label="Path" className="title">
          <ol className="path">
            {[{ label: scope.domain.name, to: `/d/${scope.domain.slug}/ask` }, ...crumbs].map((c) => (
              <li key={c.label}>
                {c.to ? <Link to={c.to}>{c.label}</Link> : <span aria-current="page">{c.label}</span>}
              </li>
            ))}
          </ol>
        </nav>
        {children}
      </main>
      {open && (
        <Suspense>
          <CommandMenu commands={[...commands, ...objects, ...themes]} isOpen onOpenChange={setOpen} />
        </Suspense>
      )}
    </Shell>
  );
}
