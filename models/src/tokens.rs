//! Worst-case input token counts. The tokenizer library does not know gpt-6, so these
//! estimates use o200k plus a margin and are never above the byte length of the text.

use std::sync::OnceLock;

use tiktoken_rs::CoreBPE;

/// Role markers and separators that the provider adds around each message.
const PER_MESSAGE: u64 = 8;
const PER_REQUEST: u64 = 32;
/// Structured output adds its own instructions around the schema.
const PER_SCHEMA: u64 = 64;

fn o200k() -> Option<&'static CoreBPE> {
    static BPE: OnceLock<Option<CoreBPE>> = OnceLock::new();
    BPE.get_or_init(|| tiktoken_rs::o200k_base().ok()).as_ref()
}

fn cl100k() -> Option<&'static CoreBPE> {
    static BPE: OnceLock<Option<CoreBPE>> = OnceLock::new();
    BPE.get_or_init(|| tiktoken_rs::cl100k_base().ok()).as_ref()
}

/// Tokens as counted, without margin. Embedding models use cl100k, so take the larger.
/// Falls back to the byte length, which is always an upper bound.
pub fn count(text: &str) -> u64 {
    match (o200k(), cl100k()) {
        (Some(a), Some(b)) => a
            .encode_ordinary(text)
            .len()
            .max(b.encode_ordinary(text).len()) as u64,
        _ => text.len() as u64,
    }
}

/// The counted tokens plus 30%, capped at the byte length.
pub fn worst_case(text: &str) -> u64 {
    let n = count(text);
    (n + n * 3 / 10 + 4).min(text.len() as u64)
}

pub fn worst_case_chat<'a>(contents: impl Iterator<Item = &'a str>, schema: Option<&str>) -> u64 {
    let messages: u64 = contents.map(|c| worst_case(c) + PER_MESSAGE).sum();
    let schema = schema.map_or(0, |s| worst_case(s) + PER_SCHEMA);
    messages + schema + PER_REQUEST
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn estimate_has_a_margin_and_never_passes_the_byte_length() {
        for text in [
            "",
            "a",
            "hello world",
            "naïve café 東京 🚀",
            &"the cat ".repeat(500),
        ] {
            assert!(worst_case(text) <= text.len() as u64);
            assert!(worst_case(text) >= count(text).min(text.len() as u64));
        }
        let long = "the cat sat on the mat. ".repeat(200);
        assert!(worst_case(&long) > count(&long) * 12 / 10);
    }
}
