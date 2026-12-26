"""Does a quote actually state the value in an answer key?"""

import re
from collections.abc import Mapping
from decimal import Decimal
from typing import Any

from .source import normalise

_UNITS = (
    "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen "
    "sixteen seventeen eighteen nineteen"
).split()
_TENS = "twenty thirty forty fifty sixty seventy eighty ninety".split()
WORDS = {word: n for n, word in enumerate(_UNITS)}
for _i, _ten in enumerate(_TENS):
    WORDS[_ten] = 20 + 10 * _i
    for _j in range(1, 10):
        WORDS[f"{_ten}-{_UNITS[_j]}"] = 20 + 10 * _i + _j
MONTHS = "january february march april may june july august september october november december".split()


def numbers(text: str) -> set[Decimal]:
    # A hyphen is a minus sign only at the start of a token, never inside a part number or a range.
    found = {
        Decimal(m.replace(",", "").replace("−", "-"))
        for m in re.findall(r"(?:(?<![\w.])[-−])?\d+(?:,\d{3})*(?:\.\d+)?", text)
    }
    found |= {Decimal(WORDS[w]) for w in re.findall(r"[a-z]+(?:-[a-z]+)?", text.lower()) if w in WORDS}
    return found


def _squash(text: str) -> str:
    return "".join(normalise(text).split()).casefold()


def _date_in(value: str, text: str) -> bool:
    year, *rest = value.split("-")
    low = text.lower()
    if value in low:
        return True
    if not rest:
        return re.search(rf"\b{year}\b", low) is not None
    month = MONTHS[int(rest[0]) - 1] if 1 <= int(rest[0]) <= 12 else "?"
    name = rf"(?:{month}|{month[:3]})"
    if len(rest) == 1:
        return re.search(rf"\b{name}\.? {year}\b", low) is not None
    day = int(rest[1])
    return re.search(
        rf"\b0?{day}(?:st|nd|rd|th)? {name}\.? {year}\b|\b{name}\.? {day}(?:st|nd|rd|th)?,? {year}\b", low
    ) is not None


def _positions(phrasings: list[str], text: str) -> list[int]:
    low = normalise(text).casefold()
    found = []
    for phrase in phrasings:
        match = re.search(rf"(?<![\w.-]){re.escape(normalise(phrase).casefold())}(?![\w-]|\.\d)", low)
        if match:
            found.append(match.start())
    return found


def states(key: Mapping[str, Any], text: str) -> bool:
    kind = key["type"]
    if kind == "number":
        return Decimal(key["value"]) in numbers(text)
    if kind == "date":
        return _date_in(key["value"], text)
    if kind == "id":
        return _squash(key["value"]) in _squash(text)
    if kind == "choice":
        return bool(_positions(list(key["options"].get(key["value"], [])), text))
    if kind == "list":
        firsts = [_positions(item, text) for item in key["items"]]
        if not all(firsts):
            return False
        order = [min(p) for p in firsts]
        return not bool(key["ordered"]) or order == sorted(order)
    return bool(kind == "text")
