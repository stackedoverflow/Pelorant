import { Link } from "@tanstack/react-router";
import { useState } from "react";
import { Button } from "react-aria-components/Button";
import { type Appearance, apply, savedAppearance } from "../lib/theme";
import { Icon } from "./Icon";
import { PickMenu } from "./PickMenu";

const THEMES = [
  { id: "system", label: "Follow the system" },
  { id: "light", label: "Light" },
  { id: "dark", label: "Dark" },
  { id: "contrast", label: "High contrast" },
];

export function useAppearance() {
  const [appearance, setAppearance] = useState<Appearance>(savedAppearance);
  return {
    items: THEMES,
    selected: [appearance.theme, ...(appearance.contrast ? ["contrast"] : [])],
    choose(choice: string) {
      const next =
        choice === "contrast"
          ? { ...appearance, contrast: !appearance.contrast }
          : { ...appearance, theme: choice as Appearance["theme"] };
      apply(next);
      setAppearance(next);
    },
  };
}

export interface NavItem {
  label: string;
  href: string;
  icon: "report" | "ask" | "overview" | "answers" | "documents" | "releases" | "testsets" | "analytics";
  current?: boolean;
  /** What these entries are for. Entries with the same words sit together. */
  group?: string;
}

export interface Rail {
  organisation: string;
  domain: string;
  nav: NavItem[];
  /** More than one domain to choose from. */
  domains?: { id: string; label: string }[];
  onDomain?: (slug: string) => void;
  onSignOut?: () => void;
}

/** The rail and the page grid. Under 1200 px the rail keeps only its marks. */
export function Shell({
  rail,
  appearance,
  onCommands,
  docked,
  fixture,
  landed,
  children,
}: {
  rail: Rail;
  appearance: ReturnType<typeof useAppearance>;
  onCommands: () => void;
  docked?: boolean;
  fixture?: boolean;
  landed?: boolean;
  children: React.ReactNode;
}) {
  return (
    <div
      className="app"
      data-docked={docked || undefined}
      data-fixture={fixture || undefined}
      data-landed={landed || undefined}
    >
      <header className="rail">
        <div className="rail-inner">
          <p className="wordmark">
            P<span>elorant</span>
          </p>
          <dl className="scope">
            <dt>Organisation</dt>
            <dd>{rail.organisation}</dd>
            <dt>Domain</dt>
            <dd>
              {rail.domains && rail.onDomain ? (
                <PickMenu
                  className="link scope-pick"
                  label={rail.domain}
                  items={rail.domains}
                  selected={rail.domains.filter((d) => d.label === rail.domain).map((d) => d.id)}
                  onPick={rail.onDomain}
                />
              ) : (
                rail.domain
              )}
            </dd>
          </dl>
          <nav aria-label="Main">
            {[...new Set(rail.nav.map((item) => item.group ?? ""))].map((group) => (
              <ul key={group} aria-label={group || undefined}>
                {group && (
                  <li className="rail-group" aria-hidden="true">
                    {group}
                  </li>
                )}
                {rail.nav
                  .filter((item) => (item.group ?? "") === group)
                  .map((item) => (
                    <li key={item.href}>
                      <Link
                        to={item.href}
                        aria-current={item.current ? "page" : undefined}
                        title={item.label}
                      >
                        <Icon name={item.icon} />
                        <span>{item.label}</span>
                      </Link>
                    </li>
                  ))}
              </ul>
            ))}
          </nav>
          <div className="rail-tools">
            <Button className="button" onPress={onCommands}>
              <Icon name="commands" />
              <span>Commands</span>
              <kbd>⌘K</kbd>
            </Button>
            <PickMenu
              label={
                <>
                  <Icon name="theme" />
                  <span>Theme</span>
                </>
              }
              items={appearance.items}
              selected={appearance.selected}
              onPick={appearance.choose}
            />
            {rail.onSignOut && (
              <Button className="button" onPress={rail.onSignOut}>
                <Icon name="out" />
                <span>Sign out</span>
              </Button>
            )}
          </div>
        </div>
      </header>
      {children}
    </div>
  );
}
