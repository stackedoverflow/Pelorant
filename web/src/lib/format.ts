export const MINUS = "−";
export const NOT_MEASURED = "Not measured";

const whole = new Intl.NumberFormat("en-GB", { maximumFractionDigits: 0 });
export const count = (n: number) => whole.format(n).replace("-", MINUS);

/** A change between two shares, in points. Zero has no sign, however it was rounded. */
export function points(value: number | null, digits = 1): string {
  if (value === null) return NOT_MEASURED;
  const text = Math.abs(value * 100).toFixed(digits);
  if (Number(text) === 0) return text;
  return `${value < 0 ? MINUS : "+"}${text}`;
}

/**
 * A bound shown beside the line it is judged against. Adds decimals until rounding can no longer
 * make a bound look as if it sits on, or across, a line it doesn't.
 */
export function against(value: number, line: number): string {
  let digits = 1;
  while (digits < 4 && value !== line && points(value, digits) === points(line, digits)) digits++;
  // A bound a hair from zero must keep its sign.
  while (digits < 4 && value !== 0 && Number((value * 100).toFixed(digits)) === 0) digits++;
  return points(value, digits);
}

export const interval = (lower: number, upper: number) => `${points(lower)} to ${points(upper)}`;

export const percent = (value: number | null) =>
  value === null ? NOT_MEASURED : `${(value * 100).toFixed(1)}%`;

/** A gate margin, in the words of the gate form. */
export const marginPoints = (bp: number) => `${bp / 100} ${bp === 100 ? "point" : "points"}`;

export const basisPoints = (bp: number) => `${(bp / 100).toFixed(bp % 100 === 0 ? 0 : 1)}%`;

export function measure(value: number | null, unit: "ms" | "nano_usd" | "tokens"): string {
  if (value === null) return NOT_MEASURED;
  if (unit === "ms") return `${count(value)} ms`;
  if (unit === "tokens") return count(value);
  // Nano dollars, shown to the two significant figures a per-answer cost has.
  const dollars = value / 1e9;
  return `$${dollars === 0 ? "0" : dollars.toFixed(Math.max(2, 1 - Math.floor(Math.log10(dollars))))}`;
}

export function moment(iso: string | null): string {
  if (iso === null) return "Not finished";
  const d = new Date(iso);
  const date = new Intl.DateTimeFormat("en-GB", { dateStyle: "medium", timeZone: "UTC" }).format(d);
  return `${date}, ${iso.slice(11, 16)} UTC`;
}
