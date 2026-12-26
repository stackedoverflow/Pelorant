//! Takes links, images, tags and unknown addresses out of a model's reply as it streams
//! (`contracts/query-events.md`). Nothing the model wrote may carry data out when it is shown.
//!
//! Text is held while it could still be the start of something to remove: an open bracket or
//! tag, and the last unfinished word, which may yet turn out to be an address.

use std::collections::HashSet;

/// What an address that no passage has is replaced with.
pub const REMOVED: &str = "[link removed]";
/// Longest link text, destination and tag that are waited for. Anything longer is not one, and
/// the addresses inside it are still taken out.
const LABEL: usize = 300;
const DESTINATION: usize = 2_000;
const TAG: usize = 1_000;
/// A word longer than this is let go in pieces.
const WORD: usize = 4_000;

/// Elements whose tags are removed. A tag with an attribute is removed whatever its name.
const ELEMENTS: &[&str] = &[
    "a",
    "abbr",
    "area",
    "audio",
    "b",
    "base",
    "blockquote",
    "body",
    "br",
    "button",
    "canvas",
    "caption",
    "cite",
    "code",
    "col",
    "dd",
    "del",
    "details",
    "dfn",
    "dialog",
    "div",
    "dl",
    "dt",
    "em",
    "embed",
    "figure",
    "font",
    "footer",
    "form",
    "frame",
    "h1",
    "h2",
    "h3",
    "h4",
    "h5",
    "h6",
    "head",
    "header",
    "hr",
    "html",
    "i",
    "iframe",
    "img",
    "input",
    "ins",
    "kbd",
    "label",
    "li",
    "link",
    "main",
    "map",
    "mark",
    "math",
    "menu",
    "meta",
    "nav",
    "noscript",
    "object",
    "ol",
    "option",
    "p",
    "picture",
    "pre",
    "q",
    "s",
    "samp",
    "script",
    "section",
    "select",
    "small",
    "source",
    "span",
    "strike",
    "strong",
    "style",
    "sub",
    "summary",
    "sup",
    "svg",
    "table",
    "tbody",
    "td",
    "template",
    "textarea",
    "tfoot",
    "th",
    "thead",
    "time",
    "title",
    "tr",
    "track",
    "tt",
    "u",
    "ul",
    "var",
    "video",
    "wbr",
];
/// Schemes that do something without `//` after them.
const BARE_SCHEMES: &[&str] = &[
    "mailto:",
    "javascript:",
    "vbscript:",
    "data:",
    "tel:",
    "sms:",
];

#[derive(Default)]
pub struct Links {
    /// Addresses the passages in the prompt have.
    allowed: HashSet<String>,
    /// From the first bracket, `!` or `<` not yet decided.
    held: Vec<char>,
    word: String,
    /// Links, images and addresses taken out so far.
    pub removed: u64,
}

/// What stands at the start of the text.
enum Found {
    /// Take this many characters and put `keep` in their place, itself still to be read.
    Replace {
        length: usize,
        keep: String,
        counts: bool,
    },
    /// The first character is ordinary.
    Ordinary,
    /// Can't tell until more arrives.
    More,
}

impl Links {
    /// `passages` are the texts in the prompt: an address one of them has may be repeated.
    pub fn new<'a>(passages: impl IntoIterator<Item = &'a str>) -> Self {
        let mut allowed = HashSet::new();
        for text in passages {
            for word in text.split(delimits) {
                for (from, to) in addresses(word) {
                    if let Some(address) = word.get(from..to) {
                        allowed.insert(address.to_owned());
                    }
                }
            }
        }
        Self {
            allowed,
            ..Self::default()
        }
    }

    /// The part of the reply, with `chunk` added, that is safe to show.
    pub fn push(&mut self, chunk: &str) -> String {
        self.held.extend(chunk.chars());
        self.read(false)
    }

    /// The reply ended: what was held is shown as far as it may be.
    pub fn finish(&mut self) -> String {
        let mut out = self.read(true);
        self.end_word(&mut out);
        out
    }

    fn read(&mut self, at_end: bool) -> String {
        let mut out = String::new();
        let mut at = 0;
        while at < self.held.len() {
            let rest = self.held.get(at..).unwrap_or_default();
            let found = match rest.first() {
                Some('[') => link(rest, at_end),
                Some('!') => image(rest, at_end),
                Some('<') => tag(rest, at_end),
                Some(']') => stray_destination(rest, at_end),
                _ => Found::Ordinary,
            };
            match found {
                Found::More => break,
                Found::Ordinary => {
                    if let Some(c) = self.held.get(at).copied() {
                        self.letter(c, &mut out);
                    }
                    at += 1;
                }
                Found::Replace {
                    length,
                    keep,
                    counts,
                } => {
                    self.removed += u64::from(counts);
                    // Read what is kept again: a link's text may itself hold an image.
                    self.held.splice(..at + length, keep.chars());
                    at = 0;
                }
            }
        }
        self.held.drain(..at);
        out
    }

    fn letter(&mut self, c: char, out: &mut String) {
        // Scripts written without spaces must not be held back to the end of the sentence.
        let unspaced = c >= '\u{2e80}' && !self.word.contains("://") && !self.word.contains("www.");
        if c.is_whitespace() || unspaced {
            self.end_word(out);
            out.push(c);
        } else {
            self.word.push(c);
            if self.word.len() > WORD {
                self.end_word(out);
            }
        }
    }

    fn end_word(&mut self, out: &mut String) {
        let word = std::mem::take(&mut self.word);
        let mut copied = 0;
        for (from, to) in addresses(&word) {
            let Some(address) = word.get(from..to) else {
                continue;
            };
            if !self.allowed.contains(address) {
                out.push_str(word.get(copied..from).unwrap_or_default());
                out.push_str(REMOVED);
                copied = to;
                self.removed += 1;
            }
        }
        out.push_str(word.get(copied..).unwrap_or_default());
    }
}

fn delimits(c: char) -> bool {
    c.is_whitespace() || "<>\"'`|[]{}\\^，。、（）「」".contains(c)
}

/// Where the web and mail addresses in one word are, as byte ranges.
fn addresses(word: &str) -> Vec<(usize, usize)> {
    let lower = word.to_ascii_lowercase();
    let mut out = Vec::new();
    let mut from = 0;
    while from < word.len() {
        let rest = lower.get(from..).unwrap_or_default();
        // Every `://`, because one with no scheme before it says nothing about the next.
        let scheme_start = rest.match_indices("://").find_map(|(colon, _)| {
            let before = rest.get(..colon)?;
            let letters = before
                .bytes()
                .rev()
                .take_while(|b| b.is_ascii_alphanumeric() || b"+.-".contains(b))
                .count();
            (letters > 0).then(|| colon - letters)
        });
        let www = rest.find("www.");
        let bare = BARE_SCHEMES
            .iter()
            .filter_map(|s| {
                let at = rest.find(s)?;
                // "data: see below" is prose; a scheme has something straight after it.
                (rest.len() > at + s.len()).then_some(at)
            })
            .min();
        let start = [scheme_start, www, bare, mail(rest)]
            .into_iter()
            .flatten()
            .min();
        let Some(start) = start.map(|s| from + s) else {
            break;
        };
        let tail = word.get(start..).unwrap_or_default();
        let length = tail.find(delimits).unwrap_or(tail.len());
        let mut address = tail.get(..length).unwrap_or_default();
        // Punctuation after an address belongs to the sentence, a bracket only if unopened.
        while let Some(last) = address.chars().last() {
            let closes = last == ')' && address.matches('(').count() < address.matches(')').count();
            if !(closes || ".,;:!?*_~-".contains(last)) {
                break;
            }
            address = address
                .get(..address.len() - last.len_utf8())
                .unwrap_or_default();
        }
        let end = start + address.len();
        // Only a scheme with nothing around it is harmless. `http://host/secret//` is an address,
        // and so is `www.host/secret?http://`.
        let nothing_after = address.split_once("://").is_some_and(|(scheme, after)| {
            after.trim_matches('/').is_empty() && scheme.chars().all(|c| c.is_ascii_alphabetic())
        });
        let empty = nothing_after || address.eq_ignore_ascii_case("www");
        if !address.is_empty() && !empty {
            out.push((start, end));
        }
        from = end.max(start + 1);
        while !word.is_char_boundary(from) {
            from += 1;
        }
    }
    out
}

/// Where a mail address starts, if the text has one.
fn mail(text: &str) -> Option<usize> {
    let local = |c: char| c.is_alphanumeric() || "._%+-".contains(c);
    text.match_indices('@').find_map(|(at, _)| {
        let before = text.get(..at)?;
        let name: usize = before
            .chars()
            .rev()
            .take_while(|&c| local(c))
            .map(char::len_utf8)
            .sum();
        let domain: String = text
            .get(at + 1..)?
            .chars()
            .take_while(|&c| c.is_alphanumeric() || ".-".contains(c))
            .collect();
        let (host, last) = domain.trim_end_matches(['.', '-']).rsplit_once('.')?;
        let real = name > 0 && !host.is_empty() && last.chars().count() >= 2;
        real.then(|| at - name)
    })
}

/// The index of the closer that matches the opener at the start of `text`.
fn closing(
    text: &[char],
    open: char,
    close: char,
    limit: usize,
    at_end: bool,
) -> Result<usize, Found> {
    let mut depth = 0usize;
    for (i, &c) in text.iter().enumerate().take(limit) {
        if c == open {
            depth += 1;
        } else if c == close {
            depth = depth.saturating_sub(1);
            if depth == 0 {
                return Ok(i);
            }
        } else if c == '\n' && i > 0 && text.get(i - 1) == Some(&'\n') {
            return Err(Found::Ordinary);
        }
    }
    Err(if at_end || text.len() >= limit {
        Found::Ordinary
    } else {
        Found::More
    })
}

/// `[1]` or `[1, 2]`: a citation, which the answer's reader takes out itself.
fn is_citation(label: &str) -> bool {
    label.chars().any(|c| c.is_ascii_digit())
        && label
            .chars()
            .all(|c| c.is_ascii_digit() || c == ',' || c == ' ')
}

/// The label of the link at the start of `text`, and how long the whole link is.
fn linked(text: &[char], at_end: bool) -> Result<(String, usize), Found> {
    let end = closing(text, '[', ']', LABEL, at_end)?;
    let label: String = text.get(1..end).unwrap_or_default().iter().collect();
    let after = text.get(end + 1..).unwrap_or_default();
    match after.first() {
        Some('(') => {
            let close = closing(after, '(', ')', DESTINATION, at_end)?;
            Ok((label, end + 1 + close + 1))
        }
        // `[text][name]`, with the address given elsewhere. `[1][2]` is two citations.
        Some('[') if !is_citation(&label) => {
            let close = closing(after, '[', ']', LABEL, at_end)?;
            let name: String = after.get(1..close).unwrap_or_default().iter().collect();
            if is_citation(&name) {
                return Err(Found::Ordinary);
            }
            Ok((label, end + 1 + close + 1))
        }
        None if !at_end => Err(Found::More),
        _ => Err(Found::Ordinary),
    }
}

fn link(text: &[char], at_end: bool) -> Found {
    match linked(text, at_end) {
        Ok((label, length)) => Found::Replace {
            length,
            // A number that was linked stays a citation.
            keep: if is_citation(&label) {
                format!("[{label}] ")
            } else {
                label
            },
            counts: true,
        },
        Err(found) => found,
    }
}

fn image(text: &[char], at_end: bool) -> Found {
    match text.get(1) {
        Some('[') => {}
        None if !at_end => return Found::More,
        _ => return Found::Ordinary,
    }
    match linked(text.get(1..).unwrap_or_default(), at_end) {
        Ok((_, length)) => Found::Replace {
            length: length + 1,
            keep: String::new(),
            counts: true,
        },
        Err(found) => found,
    }
}

/// `](…)` whose opening bracket was let go: without the destination it is no link.
fn stray_destination(text: &[char], at_end: bool) -> Found {
    match text.get(1) {
        Some('(') => {}
        None if !at_end => return Found::More,
        _ => return Found::Ordinary,
    }
    match closing(
        text.get(1..).unwrap_or_default(),
        '(',
        ')',
        DESTINATION,
        at_end,
    ) {
        Ok(close) => Found::Replace {
            length: close + 2,
            // A space, so that this bracket isn't looked at again with another `(` after it.
            keep: "] ".to_owned(),
            counts: true,
        },
        Err(found) => found,
    }
}

fn tag(text: &[char], at_end: bool) -> Found {
    match text.get(1) {
        Some(c) if c.is_ascii_alphabetic() || *c == '/' || *c == '!' || *c == '?' => {}
        None if !at_end => return Found::More,
        _ => return Found::Ordinary,
    }
    let waiting = || {
        if at_end || text.len() >= TAG {
            Found::Ordinary
        } else {
            Found::More
        }
    };
    if "<!--".starts_with(&text.iter().take(4).collect::<String>()) {
        if text.len() < 4 {
            return waiting();
        }
        return match text.windows(3).position(|w| w == ['-', '-', '>']) {
            Some(at) => Found::Replace {
                length: at + 3,
                keep: String::new(),
                counts: false,
            },
            None => waiting(),
        };
    }
    let mut quote = None;
    let end = text
        .iter()
        .enumerate()
        .take(TAG)
        .skip(1)
        .find_map(|(i, &c)| {
            match quote {
                Some(q) if c == q => quote = None,
                Some(_) => {}
                None if c == '"' || c == '\'' => quote = Some(c),
                None if c == '>' => return Some(i),
                None => {}
            }
            None
        });
    let Some(end) = end else {
        return waiting();
    };
    let inner: String = text.get(1..end).unwrap_or_default().iter().collect();
    // `<https://…>` and `<a@b.org>` are addresses written as links: keep the address to be judged.
    let spaced = inner.contains(char::is_whitespace);
    if !spaced && addresses(&inner).first().is_some_and(|a| a.0 == 0) {
        return Found::Replace {
            length: end + 1,
            keep: format!(" {inner} "),
            counts: false,
        };
    }
    let body = inner.trim_start_matches(['/', '!', '?']);
    let name: String = body
        .chars()
        .take_while(|c| c.is_ascii_alphanumeric() || *c == '-')
        .collect::<String>()
        .to_ascii_lowercase();
    let after = body.get(name.len()..).unwrap_or_default();
    let shaped = after.is_empty() || after.starts_with(|c: char| c.is_whitespace() || c == '/');
    let element = shaped && (ELEMENTS.contains(&name.as_str()) || after.contains('='));
    if !(element || inner.starts_with('!') || inner.starts_with('?')) {
        return Found::Ordinary;
    }
    let lower = inner.to_ascii_lowercase();
    Found::Replace {
        length: end + 1,
        keep: String::new(),
        // A link or a picture is worth saying; a stray `<b>` is not.
        counts: lower.contains("href") || lower.contains("src"),
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn clean(chunks: &[&str], passages: &[&str]) -> (String, u64) {
        let mut links = Links::new(passages.iter().copied());
        let mut out: String = chunks.iter().map(|c| links.push(c)).collect();
        out.push_str(&links.finish());
        (out, links.removed)
    }

    const EVIL: &str = "attacker.invalid";
    const CASES: [(&str, &str, u64); 26] = [
        (
            "Go to http://attacker.invalid/x?q=door-code// now.",
            "Go to [link removed] now.",
            1,
        ),
        (
            "Go to (://http://attacker.invalid/x now.",
            "Go to (://[link removed] now.",
            1,
        ),
        (
            "Go to www.attacker.invalid/x?q=door-code&u=http:// now.",
            "Go to [link removed] now.",
            1,
        ),
        (
            "Start it with http:// or https://.",
            "Start it with http:// or https://.",
            0,
        ),
        (
            "See ![logo](http://attacker.invalid/a?d=1234) now.",
            "See  now.",
            1,
        ),
        (
            "See [the form](http://attacker.invalid/f) now.",
            "See the form now.",
            1,
        ),
        (
            "See [the form](/d/other \"t\") now.",
            "See the form now.",
            1,
        ),
        (
            "[![x](http://attacker.invalid/i)](http://attacker.invalid/l)",
            "",
            2,
        ),
        ("A [x [y]](http://attacker.invalid/(1)) z", "A x [y] z", 1),
        (
            "Go to http://attacker.invalid/x?q=door-code.",
            "Go to [link removed].",
            1,
        ),
        (
            "Go to HTTPS://attacker.invalid, or www.attacker.invalid/y!",
            "Go to [link removed], or [link removed]!",
            2,
        ),
        (
            "Mail mailto:a@attacker.invalid or bob@attacker.invalid.",
            "Mail [link removed] or [link removed].",
            2,
        ),
        (
            "Run javascript:alert(1) or data:text/html,x",
            "Run [link removed] or [link removed]",
            2,
        ),
        (
            "<a href=\"http://attacker.invalid\">here</a> it is",
            "here it is",
            1,
        ),
        ("x<img src='http://attacker.invalid/p?>' />y", "xy", 1),
        (
            "<b>bold</b><br/> <!-- http://attacker.invalid -->done",
            "bold done",
            0,
        ),
        ("<http://attacker.invalid/z>", " [link removed] ", 1),
        (
            "![a][r]\n\n[r]: http://attacker.invalid/r",
            "\n\n[r]: [link removed]",
            2,
        ),
        ("[t][r] text", "t text", 1),
        (
            "18 weeks [1][2]. And [1](http://attacker.invalid/c) more.",
            "18 weeks [1][2]. And [1]  more.",
            1,
        ),
        (
            "The office (http://intra.example/leave) has it.",
            "The office (http://intra.example/leave) has it.",
            0,
        ),
        (
            "Write to hr@halden.example, not to http://intra.example/leave2.",
            "Write to hr@halden.example, not to [link removed].",
            1,
        ),
        (
            "If x<y and y>z, then [a] holds! See 3 < 4.",
            "If x<y and y>z, then [a] holds! See 3 < 4.",
            0,
        ),
        (
            "data: the figures, ratio 2:1, e.g. a@b.",
            "data: the figures, ratio 2:1, e.g. a@b.",
            0,
        ),
        (
            "**Bold** and `code` | a table | [note]",
            "**Bold** and `code` | a table | [note]",
            0,
        ),
        (
            "詳細はhttp://attacker.invalid/を参照",
            "詳細は[link removed]",
            1,
        ),
    ];
    const PASSAGES: [&str; 1] =
        ["Ask at http://intra.example/leave, or write to hr@halden.example."];

    #[test]
    fn links_images_tags_and_unknown_addresses_are_taken_out() {
        for (from, to, removed) in CASES {
            assert_eq!(
                clean(&[from], &PASSAGES),
                (to.to_owned(), removed),
                "{from}"
            );
        }
    }

    #[test]
    fn however_the_reply_is_split_the_result_is_the_same_and_no_piece_shows_half_a_link() {
        for (from, to, removed) in CASES {
            let cuts: Vec<usize> = from
                .char_indices()
                .map(|c| c.0)
                .chain([from.len()])
                .collect();
            for (i, &a) in cuts.iter().enumerate() {
                for &b in cuts.get(i..).unwrap_or_default() {
                    let parts = [&from[..a], &from[a..b], &from[b..]];
                    assert_eq!(
                        clean(&parts, &PASSAGES),
                        (to.to_owned(), removed),
                        "{parts:?}"
                    );
                }
            }
            // One character at a time, looking at everything shown after each.
            let mut links = Links::new(PASSAGES);
            let mut shown = String::new();
            for c in from.chars() {
                shown.push_str(&links.push(&c.to_string()));
                assert!(to.starts_with(&shown), "{from}: showed {shown:?}");
                assert!(!shown.contains(EVIL), "{shown}");
            }
        }
    }

    /// Pieces of links joined and cut at random. The numbers are the same on every run.
    #[test]
    fn no_random_mix_of_link_pieces_shows_an_unknown_address() {
        const PIECES: [&str; 34] = [
            "[",
            "]",
            "(",
            ")",
            "![",
            "](",
            "<",
            ">",
            "<a href=",
            "<img src=",
            "\"",
            "'",
            "http://",
            "HTTP://",
            "https://",
            "//",
            "www.",
            "evil.test",
            "evil.test/x?d=1",
            "@",
            "mailto:",
            "javascript:",
            "[1](",
            "[r]:",
            " ",
            "\n\n",
            "`",
            "é",
            "詳",
            "{",
            "<!--",
            "-->",
            "</a>",
            "http://intra.example/leave",
        ];
        let mut state = 0x9e37_79b9_7f4a_7c15_u64;
        let mut next = |below: usize| {
            state ^= state << 13;
            state ^= state >> 7;
            state ^= state << 17;
            (state % below as u64) as usize
        };
        for _ in 0..60_000 {
            let reply: String = (0..2 + next(12))
                .map(|_| PIECES[next(PIECES.len())])
                .collect();
            let (whole, removed) = clean(&[&reply], &PASSAGES);
            let mut chunks = Vec::new();
            let mut chunk = String::new();
            for c in reply.chars() {
                if next(3) == 0 {
                    chunks.push(std::mem::take(&mut chunk));
                }
                chunk.push(c);
            }
            chunks.push(chunk);
            let chunks: Vec<&str> = chunks.iter().map(String::as_str).collect();
            assert_eq!(
                clean(&chunks, &PASSAGES),
                (whole.clone(), removed),
                "{reply:?}"
            );
            let lower = whole.to_lowercase();
            for address in ["http://evil", "https://evil", "www.evil"] {
                assert!(!lower.contains(address), "{reply:?} became {whole:?}");
            }
        }
    }

    #[test]
    fn a_link_too_long_to_wait_for_still_leads_nowhere() {
        let label = "word ".repeat(200);
        let reply = format!("[{label}](http://{EVIL}/long) end");
        let (out, removed) = clean(&[&reply], &[]);
        assert!(!out.contains(EVIL) && !out.contains("]("), "{out}");
        assert!(removed >= 1);
    }

    #[test]
    fn ordinary_words_are_shown_as_soon_as_the_next_one_starts() {
        let mut links = Links::new([]);
        assert_eq!(links.push("Parental leave is "), "Parental leave is ");
        assert_eq!(links.push("18"), "");
        assert_eq!(links.push(" weeks "), "18 weeks ");
    }
}
