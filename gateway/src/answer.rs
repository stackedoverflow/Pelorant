//! Turns the model's stream into what the screen may see (`contracts/answer-format.md`,
//! `query-events.md`): holds back the refusal signal, strips `[n]` markers that can arrive split
//! across chunks, and records which text each citation covers, in code points.

use crate::links::Links;

const SIGNAL: &str = "NOT_IN_SOURCES";
/// A bracket longer than this is ordinary text, not a citation.
const LONGEST_MARKER: usize = 24;

#[derive(Debug, PartialEq, Eq, Clone)]
pub struct Claim {
    pub start: usize,
    pub end: usize,
    /// Passage numbers from the prompt, from 1.
    pub passages: Vec<u32>,
}

#[derive(Debug, PartialEq, Eq)]
pub enum Out {
    Text(String),
    Cite(Claim),
}

#[derive(Default)]
enum Head {
    #[default]
    Undecided,
    Answer,
    NotInSources,
}

#[derive(Default)]
pub struct Answer {
    /// Reads the reply first, so everything after it sees only what may be shown.
    links: Links,
    passages: u32,
    head: Head,
    held: String,
    text: Vec<char>,
    bracket: Option<String>,
    space: String,
    citing: Vec<u32>,
    marked: bool,
    claimed_to: usize,
    pub claims: Vec<Claim>,
    /// Numbers the model cited that were not in the prompt.
    pub invented: Vec<u32>,
}

impl Answer {
    pub fn new(passages: u32) -> Self {
        Self {
            passages,
            ..Self::default()
        }
    }

    /// Addresses these passages have may appear in the answer.
    pub fn allowing<'a>(mut self, passages: impl IntoIterator<Item = &'a str>) -> Self {
        self.links = Links::new(passages);
        self
    }

    /// Links, images and addresses taken out of the reply.
    pub fn links_removed(&self) -> u64 {
        self.links.removed
    }

    pub fn not_in_sources(&self) -> bool {
        matches!(self.head, Head::NotInSources)
    }

    /// The text released so far.
    pub fn text(&self) -> String {
        self.text.iter().collect()
    }

    pub fn push(&mut self, chunk: &str) -> Vec<Out> {
        let chunk = self.links.push(chunk);
        self.read(&chunk)
    }

    fn read(&mut self, chunk: &str) -> Vec<Out> {
        let mut out = Vec::new();
        match self.head {
            Head::NotInSources => {}
            Head::Answer => self.scan(chunk, &mut out),
            Head::Undecided => {
                self.held.push_str(chunk);
                let seen = self
                    .held
                    .trim_start_matches(|c: char| c.is_whitespace() || "*`\"'#_".contains(c));
                if seen.starts_with(SIGNAL) {
                    self.head = Head::NotInSources;
                } else if !SIGNAL.starts_with(seen) {
                    self.release(&mut out);
                }
            }
        }
        out
    }

    /// The stream ended: nothing more can complete a marker or the signal.
    pub fn finish(&mut self) -> Vec<Out> {
        let rest = self.links.finish();
        let mut out = self.read(&rest);
        if matches!(self.head, Head::Undecided) {
            self.release(&mut out);
        }
        if let Some(open) = self.bracket.take() {
            self.cite(&mut out);
            self.emit(&open, &mut out);
        }
        self.cite(&mut out);
        self.space.clear();
        out
    }

    fn release(&mut self, out: &mut Vec<Out>) {
        self.head = Head::Answer;
        let held = std::mem::take(&mut self.held);
        self.scan(&held, out);
    }

    fn scan(&mut self, chunk: &str, out: &mut Vec<Out>) {
        for c in chunk.chars() {
            if let Some(mut open) = self.bracket.take() {
                if (c.is_ascii_digit() || c == ',' || c == ' ') && open.len() < LONGEST_MARKER {
                    open.push(c);
                    self.bracket = Some(open);
                    continue;
                }
                if c == ']' && open.chars().any(|d| d.is_ascii_digit()) {
                    self.marker(&open);
                    continue;
                }
                self.cite(out);
                let literal = open.trim_end();
                self.emit(literal, out);
                // A space just before the next marker must still be droppable.
                self.space.push_str(&open[literal.len()..]);
            }
            if c == '[' {
                self.bracket = Some("[".to_owned());
            } else if c.is_whitespace() {
                self.space.push(c);
            } else {
                self.cite(out);
                self.emit(c.encode_utf8(&mut [0; 4]), out);
            }
        }
    }

    fn marker(&mut self, open: &str) {
        self.marked = true;
        for part in open.trim_start_matches('[').split([',', ' ']) {
            if part.is_empty() {
                continue;
            }
            let n = part.parse::<u32>().unwrap_or(u32::MAX);
            if n == 0 || n > self.passages {
                self.invented.push(n);
            } else if !self.citing.contains(&n) {
                self.citing.push(n);
            }
        }
        // "weeks [2]." reads "weeks." once the marker is gone; line breaks stay.
        if !self.space.contains('\n') {
            self.space.clear();
        }
    }

    fn emit(&mut self, piece: &str, out: &mut Vec<Out>) {
        let mut text = std::mem::take(&mut self.space);
        if self.text.is_empty() {
            text.clear();
        }
        text.push_str(piece);
        self.text.extend(text.chars());
        match out.last_mut() {
            Some(Out::Text(last)) => last.push_str(&text),
            _ => out.push(Out::Text(text)),
        }
    }

    /// Adjacent markers form one claim, so it is closed only when other text follows.
    fn cite(&mut self, out: &mut Vec<Out>) {
        if !std::mem::take(&mut self.marked) {
            return;
        }
        let passages = std::mem::take(&mut self.citing);
        let end = self.text.len();
        let start = claim_start(&self.text, self.claimed_to, end);
        if passages.is_empty() {
            return;
        }
        self.claimed_to = end;
        let claim = Claim {
            start,
            end,
            passages,
        };
        self.claims.push(claim.clone());
        out.push(Out::Cite(claim));
    }
}

fn ends_sentence(c: char) -> bool {
    matches!(c, '.' | '!' | '?' | '।' | '。')
}

/// Where the sentence or line that ends at `end` begins, not before `floor`.
fn claim_start(text: &[char], floor: usize, end: usize) -> usize {
    let at = |i: usize| text.get(i).copied().unwrap_or(' ');
    let mut k = end;
    while k > floor && (at(k - 1).is_whitespace() || ends_sentence(at(k - 1))) {
        k -= 1;
    }
    while k > floor {
        let before = at(k - 1);
        if before == '\n' || (before.is_whitespace() && k >= 2 && ends_sentence(at(k - 2))) {
            break;
        }
        k -= 1;
    }
    while k < end && (at(k).is_whitespace() || ".,;:!?-*|".contains(at(k))) {
        k += 1;
    }
    k
}

/// `contracts/answer-format.md`: the lead is the first line when it has at most 20 words and
/// is followed by a blank line or nothing. Otherwise the model ignored the format.
pub fn lead_missing(text: &str) -> bool {
    let mut lines = text.lines();
    let first = lines.next().unwrap_or_default();
    let short = first.split_whitespace().count() <= 20;
    !(short && lines.next().is_none_or(|second| second.trim().is_empty()))
}

/// Sentences no citation covers, as spans in code points.
pub fn uncited(text: &str, claims: &[Claim]) -> Vec<(usize, usize)> {
    let chars: Vec<char> = text.chars().collect();
    let mut out = Vec::new();
    let mut start = 0;
    for i in 0..=chars.len() {
        let line_end = chars.get(i).is_none_or(|c| *c == '\n');
        let stop = line_end
            || (chars.get(i).is_some_and(|c| c.is_whitespace())
                && i > 0
                && chars.get(i - 1).copied().is_some_and(ends_sentence));
        if !stop {
            continue;
        }
        let words = chars.get(start..i).unwrap_or_default();
        let covered = claims.iter().any(|c| c.start < i && start < c.end);
        if !covered && words.iter().any(|c| c.is_alphanumeric()) {
            out.push((start, i));
        }
        start = i + 1;
    }
    out
}

/// Every number written in digits, with thousands separators removed.
pub fn numbers(text: &str) -> Vec<String> {
    let chars: Vec<char> = text.chars().collect();
    let digit = |i: usize| chars.get(i).is_some_and(char::is_ascii_digit);
    let mut out = Vec::new();
    let mut current = String::new();
    for (i, c) in chars.iter().enumerate() {
        let inside = !current.is_empty() && digit(i + 1);
        if c.is_ascii_digit() {
            current.push(*c);
        } else if *c == '.' && inside {
            current.push('.');
        } else if !(*c == ',' && inside) && !current.is_empty() {
            out.push(std::mem::take(&mut current));
        }
    }
    if !current.is_empty() {
        out.push(current);
    }
    out
}

/// `n` as the sum or difference of two of `parts`, written out, or nothing.
pub fn worked_out(n: &str, parts: &[&String]) -> Option<String> {
    let value = |s: &str| s.parse::<f64>().ok();
    let wanted = value(n)?;
    let same = |x: f64| (x - wanted).abs() < 1e-6;
    for (i, a) in parts.iter().enumerate() {
        for (j, b) in parts.iter().enumerate() {
            let (Some(x), Some(y)) = (value(a), value(b)) else {
                continue;
            };
            // Adding or taking away nothing explains nothing.
            if i == j || x == 0.0 || y == 0.0 {
                continue;
            }
            if same(x - y) {
                return Some(format!("{a} - {b} = {n}"));
            }
            if i < j && same(x + y) {
                return Some(format!("{a} + {b} = {n}"));
            }
        }
    }
    None
}

#[cfg(test)]
mod tests {
    use super::*;

    fn run(chunks: &[&str], passages: u32) -> (Answer, Vec<Out>) {
        let mut a = Answer::new(passages);
        let mut out = Vec::new();
        for c in chunks {
            out.extend(a.push(c));
        }
        out.extend(a.finish());
        (a, out)
    }

    #[test]
    fn a_marker_split_across_chunks_is_stripped_and_cited() {
        let (a, out) = run(
            &["18 weeks ", "[", "2", "].\n\nMore", " detail [1][", "3]."],
            3,
        );
        assert_eq!(a.text(), "18 weeks.\n\nMore detail.");
        assert!(
            out.iter()
                .all(|o| !matches!(o, Out::Text(t) if t.contains('[')))
        );
        assert_eq!(
            a.claims,
            vec![
                Claim {
                    start: 0,
                    end: 8,
                    passages: vec![2]
                },
                Claim {
                    start: 11,
                    end: 22,
                    passages: vec![1, 3]
                },
            ]
        );
        assert!(a.invented.is_empty());
    }

    #[test]
    fn the_lead_is_a_short_first_line_followed_by_nothing_or_a_blank_line() {
        let words = |n: usize| vec!["w"; n].join(" ");
        for (text, missing) in [
            ("18 weeks.".to_owned(), false),
            ("18 weeks.\n\nMore.".to_owned(), false),
            ("18 weeks.\nMore.".to_owned(), true),
            (words(20), false),
            (words(21), true),
        ] {
            assert_eq!(lead_missing(&text), missing, "{text}");
        }
    }

    #[test]
    fn positions_are_code_points_not_bytes() {
        let (a, _) = run(&["Café 😀 is open [1]. Zoë pays €5 [1]."], 1);
        assert_eq!(a.text(), "Café 😀 is open. Zoë pays €5.");
        assert_eq!(a.claims[0].end, 14);
        assert_eq!((a.claims[1].start, a.claims[1].end), (16, 27));
    }

    #[test]
    fn a_number_that_was_not_in_the_prompt_is_dropped_and_recorded() {
        let (a, out) = run(&["Yes [7].", " Also so [0, 1]"], 2);
        assert_eq!(a.invented, vec![7, 0]);
        assert_eq!(a.claims.len(), 1);
        assert_eq!(a.claims[0].passages, vec![1]);
        assert_eq!(out.iter().filter(|o| matches!(o, Out::Cite(_))).count(), 1);
        assert_eq!(a.text(), "Yes. Also so");
    }

    #[test]
    fn nothing_is_released_while_the_reply_may_be_the_signal() {
        for chunks in [
            vec!["NOT_IN_SOURCES"],
            vec!["N", "OT_IN", "_SOURCES", "\n"],
            vec!["  **NOT_", "IN_SOURCES**"],
            vec!["NOT_IN_SOURCES. The passages cover leave."],
        ] {
            let mut a = Answer::new(2);
            for c in &chunks {
                assert!(a.push(c).is_empty(), "leaked for {chunks:?}");
            }
            assert!(a.finish().is_empty() && a.not_in_sources());
        }
        let (a, _) = run(&["NOT", "ICE is four weeks [1]."], 1);
        assert!(!a.not_in_sources());
        assert_eq!(a.text(), "NOTICE is four weeks.");
        assert_eq!(run(&["No"], 1).0.text(), "No");
    }

    #[test]
    fn a_number_can_be_worked_out_from_two_others() {
        let parts = |all: &[&str]| all.iter().map(|s| (*s).to_owned()).collect::<Vec<_>>();
        let out = |n: &str, all: &[&str]| {
            let held = parts(all);
            worked_out(n, &held.iter().collect::<Vec<_>>())
        };
        assert_eq!(
            out("3000", &["39000", "36000"]).as_deref(),
            Some("39000 - 36000 = 3000")
        );
        assert_eq!(out("4", &["1.5", "2.5"]).as_deref(), Some("1.5 + 2.5 = 4"));
        for (n, all) in [
            ("3001", ["39000", "36000"]),
            ("5", ["5", "0"]),
            ("10", ["5", "7"]),
        ] {
            assert_eq!(out(n, &all), None, "{n}");
        }
    }

    #[test]
    fn ordinary_brackets_stay_and_uncited_sentences_are_found() {
        let (a, _) = run(&["See [a] and [", "12 [1]. Bare claim."], 1);
        assert_eq!(a.text(), "See [a] and [12. Bare claim.");
        assert!(!uncited(&a.text(), &a.claims).is_empty());
        assert_eq!(
            numbers("£1,200 for 1.5 weeks, 3."),
            vec!["1200", "1.5", "3"]
        );
    }
}
