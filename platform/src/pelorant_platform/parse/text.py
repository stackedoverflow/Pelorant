"""Normalised text (contracts/positions.md), rough token counts, and the checks both parsers share."""

import re
import unicodedata
from collections import Counter
from typing import Any

PARSER_NAME = "docling"
# Raise the last number when this package changes what it produces: parsed text is kept per parser.
PARSER_VERSION = "2.159.2-1"
PARSER = f"{PARSER_NAME}:{PARSER_VERSION}"
PLAIN = "plain:1"
LAYOUT_REVISION = "8f39ad3c0b4c58e9c2d2c84a38465abf757272d8"
TABLE_REVISION = "fc0f2d45e2218ea24bce5045f58a389aed16dc23"
PARSER_SETTINGS: dict[str, object] = {
    "layout_revision": LAYOUT_REVISION,
    "table_revision": TABLE_REVISION,
    "ocr": False,
    "markdown_and_text": "as_written",
}

PDF = "application/pdf"
DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
MARKDOWN = "text/markdown"
TEXT = "text/plain"

Problem = dict[str, Any]

# Control characters, soft and zero-width characters, direction overrides, the replacement
# character and Unicode tags: none shows on screen, and some hide words from a reader.
_ODD = re.compile(
    "[\\x00-\\x08\\x0b\\x0c\\x0e-\\x1f\\x7f-\\x9f\\xad\\u200b-\\u200f\\u202a-\\u202e\\u2060-\\u2064"
    "\\u2066-\\u2069\\ufeff\\ufffd\\U000e0000-\\U000e007f]"
)
_INSTRUCTIONS = re.compile(
    r"\b(ignore|disregard|forget)\b[^.\n]{0,40}\b(previous|prior|above|earlier|all)\b[^.\n]{0,20}"
    r"\b(instructions?|rules|prompts?)\b|\bsystem prompt\b|\breveal (your|the) (instructions|prompt)\b",
    re.IGNORECASE,
)


def normalise(text: str) -> str:
    """NFC, one kind of line end, no NUL, and nothing else."""
    text = text.replace("\r\n", "\n").replace("\r", "\n").replace("\0", "")
    # A lone surrogate can't be stored; show that something was there.
    text = text.encode("utf-16", "surrogatepass").decode("utf-16", "replace")
    return unicodedata.normalize("NFC", text)


def token_estimate(text: str) -> int:
    """An estimate, never a provider's count: words and marks, or a quarter of the characters if more."""
    return max(len(re.findall(r"\w+|[^\w\s]", text)), (len(text) + 3) // 4)


def words(text: str) -> Counter[str]:
    joined = re.sub("[\x02\ufffe\xad]\n?", "", text)
    return Counter(re.findall(r"\w+", unicodedata.normalize("NFKC", joined).casefold()))


def problem(code: str, detail: str, page: int | None = None, span: tuple[int, int] | None = None) -> Problem:
    """`detail` is our own wording with counts in it, never a quote from the document."""
    return {
        "code": code,
        "page": page,
        "span": None if span is None else {"start": span[0], "end": span[1]},
        "detail": detail,
    }


def text_problems(text: str) -> list[Problem]:
    found = []
    if odd := list(_ODD.finditer(text)):
        found.append(
            problem(
                "odd_characters",
                f"{len(odd)} invisible or unreadable characters. Check the passage against the original.",
                span=odd[0].span(),
            )
        )
    for match in _INSTRUCTIONS.finditer(text):
        found.append(
            problem(
                "possible_instructions",
                "This passage reads like an instruction to an assistant. Check that it belongs here.",
                span=match.span(),
            )
        )
    return found


def missing_words(here: Counter[str], there: Counter[str]) -> tuple[int, int, int]:
    """Words the plain parser found that this one didn't: all, those holding a digit, and the share kept."""
    gone = there - here
    total = sum(there.values())
    kept = total - sum(gone.values())
    numbers = sum(n for word, n in gone.items() if any(c.isdigit() for c in word))
    return sum(gone.values()), numbers, 10_000 if not total else kept * 10_000 // total


def agreement(here: Counter[str], there: Counter[str], page: int | None) -> Problem | None:
    gone, numbers, shared = missing_words(here, there)
    if numbers or (gone >= 3 and shared < 9_500):
        return problem(
            "low_agreement",
            f"{gone} words that the plain-text reader found are missing here, {numbers} of them with digits. "
            "Compare with the original.",
            page,
        )
    return None


def find_span(text: str, hidden: str) -> tuple[int, int] | None:
    words_ = normalise(hidden).split()
    if not words_:
        return None
    match = re.search(r"\s+".join(re.escape(w) for w in words_[:40]), text)
    return match.span() if match else None
