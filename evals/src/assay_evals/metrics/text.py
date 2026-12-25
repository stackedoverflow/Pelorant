"""The reading rules of contracts/answer-format.md that apply before any matching."""

import re
import unicodedata

_FRACTIONS = {"½": ".5", "¼": ".25", "¾": ".75", "⅓": ".333333", "⅔": ".666667", "⅕": ".2", "⅛": ".125"}
# Written as escapes: curly quotes, the Unicode dashes and minus, and dot operators.
_PUNCTUATION = str.maketrans(
    dict.fromkeys("\u2018\u2019\u201a", "'")
    | dict.fromkeys("\u201c\u201d\u201e", '"')
    | dict.fromkeys("\u2010\u2011\u2012\u2013\u2014\u2015\u2212", "-")
    | dict.fromkeys("\u22c5\u2022", "\u00b7")
)
MARKER = re.compile(r"\[\s*\d+(?:\s*,\s*\d+)*\s*\]")
_ABBREVIATION = re.compile(r"(?:\b(?:e\.g|i\.e|approx|mr|mrs|ms|dr|st|vs|etc|incl|no))\.$", re.IGNORECASE)


def clean(text: str) -> str:
    """Everything but lower-casing, which codes that are only letters need to see."""
    for sign, decimal in _FRACTIONS.items():
        # NFKC would turn "2½" into "21/2", a different number.
        text = re.sub(rf"(?<=\d)\s*{sign}", decimal, text).replace(sign, "0" + decimal)
    text = unicodedata.normalize("NFKC", text).translate(_PUNCTUATION)
    # Capital M is a million and small m a thousandth, so spell these out before lower-casing.
    text = re.sub(r"(?<![A-Za-z])M(?:Ω|[Oo]hms?)(?![A-Za-z])", " megohm", text)
    text = re.sub(r"(?<![A-Za-z])m(?:Ω|[Oo]hms?)(?![A-Za-z])", " milliohm", text)
    text = MARKER.sub(" ", text).replace("**", "").replace("__", "")
    return " ".join(text.split())


def normalise(text: str) -> str:
    return clean(text).lower()


def _first_sentence(text: str) -> tuple[str, str]:
    for end in re.finditer(r"[.!?](?=\s|$)|\n\s*\n", text):
        head = text[: end.end()]
        if not _ABBREVIATION.search(head):
            return head.strip(), text[end.end() :].strip()
    return text.strip(), ""


def split_lead(answer: str) -> tuple[str, str]:
    """The first line when it follows the format, else the first sentence."""
    text = answer.strip()
    lines = text.split("\n")
    short = len(MARKER.sub(" ", lines[0]).split()) <= 20
    if short and (len(lines) == 1 or not lines[1].strip()):
        return lines[0].strip(), "\n".join(lines[1:]).strip()
    return _first_sentence(text)
