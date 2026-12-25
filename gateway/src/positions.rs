//! Positions count Unicode code points (`contracts/positions.md`); Rust strings count bytes.

use unicode_normalization::UnicodeNormalization;

/// NFC, `\n` line ends, no U+0000.
pub fn normalise(raw: &str) -> String {
    raw.replace("\r\n", "\n")
        .replace('\r', "\n")
        .chars()
        .filter(|c| *c != '\0')
        .nfc()
        .collect()
}

pub fn len(text: &str) -> usize {
    text.chars().count()
}

/// The `[start, end)` code-point span of a byte range that lies on character boundaries.
pub fn span_of(text: &str, byte_start: usize, byte_end: usize) -> Option<(usize, usize)> {
    let start = len(text.get(..byte_start)?);
    Some((start, start + len(text.get(byte_start..byte_end)?)))
}
