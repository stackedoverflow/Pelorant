// Shape, not colour, tells the tones apart: a tick, a pause, a cross.
const PATHS = {
  pass: "M5 12.5l4.5 4.5L19 7.5",
  hold: "M9 6v12M15 6v12",
  fail: "M6.5 6.5l11 11M17.5 6.5l-11 11",
  // The rail's own marks, for when it has no room for words.
  report: "M7 4h10v16H7zM10 9h4M10 13h4",
  commands: "M10 5a6 6 0 1 0 0 12 6 6 0 0 0 0-12zM14.5 15.5L20 21",
  ask: "M4 5h16v11H10l-5 4v-4H4z",
  out: "M10 5H5v14h5M10 12h10M16 8l4 4-4 4",
  theme: "M12 4a8 8 0 1 0 0 16zM12 4a8 8 0 0 1 0 16",
};

export function Icon({ name, size = 20 }: { name: keyof typeof PATHS; size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" aria-hidden="true" className={`icon icon-${name}`}>
      <path d={PATHS[name]} fill="none" stroke="currentColor" strokeWidth="2" />
    </svg>
  );
}
