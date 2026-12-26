export type Theme = "system" | "light" | "dark";
export interface Appearance {
  theme: Theme;
  contrast: boolean;
}

const KEY = "pelorant-appearance";

export function savedAppearance(): Appearance {
  try {
    const stored = JSON.parse(localStorage.getItem(KEY) ?? "null") as Partial<Appearance> | null;
    const theme = stored?.theme;
    return {
      theme: theme === "light" || theme === "dark" ? theme : "system",
      contrast: stored?.contrast === true,
    };
  } catch {
    return { theme: "system", contrast: false };
  }
}

export function show({ theme, contrast }: Appearance) {
  const root = document.documentElement;
  if (theme === "system") delete root.dataset.theme;
  else root.dataset.theme = theme;
  if (contrast) root.dataset.contrast = "more";
  else delete root.dataset.contrast;
}

export function apply(appearance: Appearance) {
  show(appearance);
  try {
    localStorage.setItem(KEY, JSON.stringify(appearance));
  } catch {
    // Private windows can refuse storage; the choice then lasts until the page closes.
  }
}

/** Paper is white, so print in the light theme whatever the screen uses. */
export function printInLight() {
  addEventListener("beforeprint", () => show({ ...savedAppearance(), theme: "light" }));
  addEventListener("afterprint", () => show(savedAppearance()));
}
