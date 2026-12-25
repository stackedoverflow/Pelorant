# Text and positions

- **Normalised text** is the parser's output after: Unicode NFC, `\r\n` and `\r` to `\n`, and removal of U+0000. Nothing else changes. Store it once per document version and parser, and never edit it.
- **A position** is a count of Unicode code points from the start of normalised text. **A span** is `[start, end)`.
- Rust strings count bytes and JavaScript strings count UTF-16 units. Convert at the edge, never store those counts.
- A chunk stores its spans, and its text must equal those spans joined by `\n`. Added context, such as a repeated table header, is a separate `context` field that is never citable.
- Page boxes are `[page, x0, y0, x1, y1]` in thousandths of the page's width and height, whole numbers, origin top left, first page 1.
- **Answer positions** use the same counting, on the final answer text.

Test vectors: `golden/positions.json`.
