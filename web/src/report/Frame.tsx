import { useState } from "react";
import { Button } from "react-aria-components/Button";
import { type Appearance, apply, savedAppearance } from "../lib/theme";
import type { Report } from "../lib/types";
import { Icon } from "../ui/Icon";
import { PickMenu } from "../ui/PickMenu";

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

/** The rail and the page grid. Under 1200 px the rail keeps only its marks. */
export function Frame({
  reportId,
  names,
  appearance,
  onCommands,
  docked,
  fixture,
  landed,
  children,
}: {
  reportId: string;
  names: Report["names"];
  appearance: ReturnType<typeof useAppearance>;
  onCommands: () => void;
  docked: boolean;
  fixture: boolean;
  landed: boolean;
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
            A<span>ssay</span>
          </p>
          <dl className="scope">
            <dt>Organisation</dt>
            <dd>{names.organisation}</dd>
            <dt>Domain</dt>
            <dd>{names.domain}</dd>
          </dl>
          <nav aria-label="Main">
            <a href={`/reports/${reportId}`} aria-current="page">
              <Icon name="report" />
              <span>Release report</span>
            </a>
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
          </div>
        </div>
      </header>
      {children}
    </div>
  );
}
