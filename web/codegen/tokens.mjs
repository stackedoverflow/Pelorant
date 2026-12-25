// SPEC.md 5.2 is the only place colours are written. This turns its table into CSS variables.
// `--check` fails when tokens.css no longer matches the spec.
import { readFileSync, writeFileSync } from "node:fs";

const spec = readFileSync(new URL("../../SPEC.md", import.meta.url), "utf8");
const rows = [...spec.matchAll(/^\| `([a-z0-9-]+)` \| `(#[0-9A-F]{6})` \| `(#[0-9A-F]{6})` \|/gm)];
if (rows.length !== 13) throw new Error(`Expected 13 colour tokens in SPEC.md, found ${rows.length}`);

const block = (column) => rows.map((row) => `  --${row[1]}: ${row[column].toLowerCase()};`).join("\n");
// High contrast keeps each hue's meaning and pushes text and marks away from the page.
const contrast = {
  light: {
    canvas: "#ffffff",
    surface: "#ffffff",
    ink: "#000000",
    "ink-2": "#1f2b2f",
    "ink-3": "#2f3d42",
    control: "#3c4a4f",
    live: "#0f4488",
    candidate: "#7a5200",
    third: "#6b2560",
    pass: "#0c4a2d",
    hold: "#643b00",
    fail: "#7f1616",
  },
  dark: {
    canvas: "#000000",
    surface: "#000000",
    ink: "#ffffff",
    "ink-2": "#e3eaec",
    "ink-3": "#cfd9dc",
    control: "#b4c1c5",
    live: "#8fbdf5",
    candidate: "#eab54a",
    third: "#dd9bd1",
    pass: "#9be3b9",
    hold: "#f5cb7f",
    fail: "#ffb3ad",
  },
};
const strong = (theme) =>
  Object.entries(contrast[theme])
    .map(([name, value]) => `  --${name}: ${value};`)
    .join("\n");
const indent = (text) => text.replace(/^/gm, "  ");

const css = `/* Generated from SPEC.md 5.2 by codegen/tokens.mjs. Do not edit. */
:root {
  color-scheme: light;
${block(2)}
}

/* A document's page is paper in every theme, and what is marked on it keeps the light colours. */
.paper {
  color-scheme: light;
${block(2)}
}

:root[data-theme="dark"] {
  color-scheme: dark;
${block(3)}
}

@media (prefers-color-scheme: dark) {
  :root:not([data-theme]) {
    color-scheme: dark;
${indent(block(3))}
  }
}

:root[data-contrast="more"] {
${strong("light")}
}

:root[data-theme="dark"][data-contrast="more"] {
${strong("dark")}
}

@media (prefers-color-scheme: dark) {
  :root:not([data-theme])[data-contrast="more"] {
${indent(strong("dark"))}
  }
}
`;
const file = new URL("../src/styles/tokens.css", import.meta.url);
if (process.argv.includes("--check")) {
  if (readFileSync(file, "utf8") !== css)
    throw new Error("tokens.css differs from SPEC.md. Run `npm run tokens`.");
} else writeFileSync(file, css);

// Contrast is checked here, so a spec edit that breaks it fails the build.
const lum = (hex) => {
  const [r, g, b] = [1, 3, 5].map((i) => {
    const c = Number.parseInt(hex.slice(i, i + 2), 16) / 255;
    return c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
  });
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
};
const ratio = (a, b) => {
  const [hi, lo] = [lum(a), lum(b)].sort((x, y) => y - x);
  return (hi + 0.05) / (lo + 0.05);
};
const base = (column) => Object.fromEntries(rows.map((row) => [row[1], row[column]]));
const themes = {
  light: base(2),
  dark: base(3),
  "light, high contrast": { ...base(2), ...contrast.light },
  "dark, high contrast": { ...base(3), ...contrast.dark },
};
const failures = [];
for (const [theme, t] of Object.entries(themes)) {
  const strongTheme = theme.includes("high");
  for (const text of ["ink", "ink-2", "ink-3", "pass", "hold", "fail"])
    for (const ground of ["canvas", "surface"])
      if (ratio(t[text], t[ground]) < (strongTheme ? 7 : 4.5))
        failures.push(`${theme}: ${text} on ${ground} ${ratio(t[text], t[ground]).toFixed(2)}`);
  for (const mark of ["live", "candidate", "third", "control"])
    if (ratio(t[mark], t.surface) < (strongTheme ? 4.5 : 3))
      failures.push(`${theme}: ${mark} on surface ${ratio(t[mark], t.surface).toFixed(2)}`);
}
if (failures.length) throw new Error(`Contrast too low:\n${failures.join("\n")}`);
console.log("Tokens match SPEC.md and pass contrast in four themes.");
