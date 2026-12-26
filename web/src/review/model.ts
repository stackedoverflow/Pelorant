/** The part of a document around a quote, cut at line breaks, with the quote itself set apart. */
export function around(text: string, quote: string, reach = 600) {
  const at = quote ? text.indexOf(quote) : -1;
  if (at === -1) return null;
  const end = at + quote.length;
  let from = Math.max(0, at - reach);
  let to = Math.min(text.length, end + reach);
  // Whole lines, so the reader never starts in the middle of a word or a table row.
  if (from > 0) {
    const next = text.indexOf("\n", from);
    if (next !== -1 && next < at) from = next + 1;
  }
  if (to < text.length) {
    const last = text.lastIndexOf("\n", to);
    if (last >= end) to = last;
  }
  return {
    before: text.slice(from, at),
    quote,
    after: text.slice(end, to),
    cut: { start: from > 0, end: to < text.length },
  };
}
