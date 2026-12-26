"""Read quantities and dates from a normalised, lower-case piece of an answer."""

import re
from dataclasses import dataclass, replace
from fractions import Fraction

from .units import ALIASES, AMBIGUOUS, Unit

_MONTHS = {
    name: number
    for number, names in enumerate(
        (
            "january jan", "february feb", "march mar", "april apr", "may", "june jun", "july jul",
            "august aug", "september sept sep", "october oct", "november nov", "december dec",
        ),
        1,
    )
    for name in names.split()
}  # fmt: skip
_MONTH = "(?:" + "|".join(sorted(_MONTHS, key=len, reverse=True)) + r")(?![a-z])\.?"
_DAY = r"(?<![\d.])(?:0?[1-9]|[12]\d|3[01])(?![\d.]\d|\d)(?:st|nd|rd|th)?"
_YEAR = r"(?:19|20)\d\d(?!\d)"
_DATE = re.compile(
    rf"(?<![\w-])(?P<iy>{_YEAR})-(?P<im>\d\d)(?:-(?P<id>\d\d))?(?![\w-])"
    rf"|(?<![\w/])(?P<sd>\d\d?)/(?P<sm>\d\d?)/(?P<sy>{_YEAR})"
    rf"|(?P<d1>{_DAY})(?: of)? (?P<m1>{_MONTH})(?:,? (?P<y1>{_YEAR}))?"
    rf"|(?<![a-z])(?P<m2>{_MONTH}) (?P<d2>{_DAY}),?(?: (?P<y2>{_YEAR}))"
    rf"|(?<![a-z])(?P<m3>{_MONTH}),? (?P<y3>{_YEAR})"
    rf"|(?:(?<=in )|(?<=since )|(?<=from )|(?<=until )|(?<=by )|(?<=during )|(?<=year ))(?P<y4>{_YEAR})(?![.,]\d)"
)
_DATE_LEAD_IN = re.compile(r"(?<![a-z])(?:on|by|from|until|since|before|after) (?:the )?$")
_NEGATION = re.compile(r"(?<![\w-])(?:not|never|no longer|isn't|isnt) (?:(?:£|\$|€|gbp|usd|eur) ?)?$")


_CHANGED_FROM = re.compile(
    r"(?<![a-z])(?:raised|increased|went up|reduced|cut|lowered|dropped|changed|moved) from $"
)


def is_old_value(text: str, start: int, gap: str) -> bool:
    """The A of "raised from A to B": what it was, not what it is, so not a range either."""
    return gap.strip() == "to" and _CHANGED_FROM.search(text[:start]) is not None


def is_negated(text: str, start: int) -> bool:
    """A phrase directly after "not", "never", "no longer" or "isn't" is not claimed."""
    return _NEGATION.search(text[:start]) is not None


@dataclass(frozen=True, slots=True)
class DateRead:
    year: int | None
    month: int | None
    day: int | None
    start: int
    end: int
    text: str


def read_dates(text: str) -> list[DateRead]:
    """Numeric dates are day first: the organisations are British."""
    found = []
    for match in _DATE.finditer(text):
        g = match.groupdict()
        year = g["iy"] or g["sy"] or g["y1"] or g["y2"] or g["y3"] or g["y4"]
        month = g["im"] or g["sm"] or g["m1"] or g["m2"] or g["m3"]
        day = g["id"] or g["sd"] or g["d1"] or g["d2"]
        # "up to 5 may be carried over" is a verb, not the fifth of May.
        if g["m1"] == "may" and year is None and not _DATE_LEAD_IN.search(text[: match.start()]):
            continue
        month_number = None if month is None else _MONTHS.get(month.rstrip("."), 0) or int(month)
        found.append(
            DateRead(
                int(year) if year else None,
                month_number,
                int(re.sub(r"\D", "", day)) if day else None,
                match.start(),
                match.end(),
                match.group(),
            )
        )
    return found


_SMALL = dict(
    zip(
        "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen "  # noqa: SIM905
        "fifteen sixteen seventeen eighteen nineteen".split(),
        range(20),
        strict=True,
    )
)
_TENS = dict(
    zip(
        ["twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety"],
        range(20, 100, 10),
        strict=True,
    )
)
_ATOM = "|".join(sorted([*_SMALL, *_TENS], key=len, reverse=True))
_BELOW_100 = rf"(?:(?:{'|'.join(_TENS)})(?:[ -](?:one|two|three|four|five|six|seven|eight|nine))?|{_ATOM})"
_WORDS = rf"(?:(?:{_BELOW_100}|a) (?:hundred|thousand)(?:(?: and)? {_BELOW_100})?|{_BELOW_100})"
_NUMBER = re.compile(
    r"(?P<digits>(?:(?<![\w.,])-)?(?<![\w.,])(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?)(?!\d|\.\d|,\d{3}|st\b|nd\b|rd\b|th\b)"
    rf"|(?<![\w-])(?P<words>{_WORDS})(?![\w])"
    r"|(?<![\w-])(?<!quarter of )(?P<article>an?)(?= (?:day(?![ -]shift)|week|month|year|hour)(?![a-z]))"
    r"|(?<![\w-])(?P<half>half)(?= an? |[ -](?:day|week|month|year|hour)s?(?![a-z]))"
    r"|(?<![\w-])(?P<twice>twice|once(?= (?:a|an|per|every|in)\b))(?![\w-])"
)
# "3 days a year": up to two nouns may sit between a count and the period it recurs over.
_RATE_GAP = re.compile(
    r"(?: (?!(?:or|and|to|then|within|after|before|for|than|but|not|plus|from|about|up|is)(?![a-z]))[a-z']+){0,2} "
)
_LABELS = re.compile(
    r"(?<![\w-])(?:grade|stage|level|section|version|step|page|form|clause|release|part|band|phase|class|type|"
    r"category|tier|option|table|appendix|paragraph|(?:from|on|by|since) (?:day|week))s? \d+(?:\.\d+)*"
    r"(?:(?: to | and |-)\d+(?![\d.]| ?(?:day|week|month|year|hour|minute)))*"
)
_TIMES_OF_DAY = re.compile(r"(?<![\w.])\d{1,2}(?::\d\d(?: ?[ap]m)?| ?[ap]m)(?![\w])")
# Letters before digits make a code (SM-104, F4, HR-SA1), not a quantity.
_CODE = re.compile(r"(?<![\w.])(?!(?:gbp|usd|eur)\d|mm\^?2(?!\d))[a-z]+-?\d[\w-]*")
_SCALES = {"thousand": 10**3, "k": 10**3, "million": 10**6, "m": 10**6, "billion": 10**9, "bn": 10**9}
_CURRENCY_BEFORE = re.compile(r"(£|\$|€|(?<![a-z])(?:gbp|usd|eur)) ?$")
_MODIFIERS = [
    "working",
    "calendar",
    "consecutive",
    "full",
    "paid",
    "unpaid",
    "extra",
    "more",
    "further",
    "additional",
    "clear",
    "whole",
    "continuous",
    "annual",
    "separate",
    "early",
    "late",
    "night",
    "day",
    "shift",
    "counselling",
    "interview",
    "medical",
    "business",
    "volunteering",
    "antenatal",
    "other",
    "formal",
    "flexible",
    "open",
    "hr",
    "days'",
]
_UNIT_NAMES = "|".join(re.escape(a) for a in sorted(ALIASES, key=len, reverse=True))


@dataclass(frozen=True, slots=True)
class Quantity:
    """One number, or one range, with the unit written beside it.

    `value` is in the written unit, scale applied. A range has no value: it equals no number.
    """

    value: Fraction | None
    unit: Unit | None
    start: int
    end: int
    text: str
    following: tuple[str, ...] = ()
    negated: bool = False
    # "a week": one week, but only when nothing else in the lead measures the same thing.
    article: bool = False


def _word_value(words: str) -> int:
    total = current = 0
    for word in re.split(r"[ -]", words):
        if word == "hundred":
            current = max(current, 1) * 100
        elif word == "thousand":
            total += max(current, 1) * 1000
            current = 0
        elif word == "a":
            current += 1
        elif word != "and":
            current += _SMALL.get(word, _TENS.get(word, 0))
    return total + current


def _mask(text: str, spans: list[tuple[int, int]]) -> str:
    chars = list(text)
    for start, end in spans:
        chars[start:end] = "#" * (end - start)
    return "".join(chars)


def _read_unit(text: str, at: int, money: bool, key: Unit | None) -> tuple[Unit | None, int]:
    """The unit written after a number, looking past words like "consecutive" and "night"."""
    cursor = at
    for _ in range(4):
        match = re.compile(rf"(?P<gap>[ -]?)(?P<unit>{_UNIT_NAMES})(?![a-z0-9^])").match(text, cursor)
        if match:
            alias = match["unit"]
            unit = ALIASES[alias]
            skipped = text[at:cursor]
            same_kind = key is not None and key.dimension == unit.dimension
            # "3 a day" is an article; "0.33 a" against a current is amps.
            article = alias == "a" and re.compile(r" (?:day|week|month|year|night|shift|time|person)").match(
                text, match.end()
            )
            usable = alias not in AMBIGUOUS or match["gap"] == "" or (same_kind and not article)
            # "day shifts" and "night shifts" count shifts.
            compound = alias in ("day", "night") and re.compile(r"[ -]shifts?\b").match(text, match.end())
            if usable and not compound and not (money and alias in ("m",)):
                if unit.name == "day" and re.search(r"\bworking\b", skipped):
                    unit = ALIASES["working day"]
                elif unit.name == "day" and re.search(r"\bcalendar\b", skipped):
                    unit = ALIASES["calendar day"]
                return unit, match.end()
        word = re.compile(r"[ -]?([a-z']+)").match(text, cursor)
        if not word or word[1] not in _MODIFIERS:
            break
        cursor = word.end()
    return None, at


def read_quantities(text: str, key: Unit | None = None, money: bool = False) -> list[Quantity]:
    """Every quantity in order. `key` and `money` only settle what "m", "k" and "p" mean."""
    text = re.sub(r"(?<![a-z])(gbp|usd|eur)(?=\d)", r"\1 ", text)
    money = money or (key is not None and key.dimension in ("gbp", "usd", "eur"))
    masked = _mask(text, [(d.start, d.end) for d in read_dates(text)])
    for pattern in (_TIMES_OF_DAY, _LABELS, _CODE):
        masked = _mask(masked, [m.span() for m in pattern.finditer(masked)])
    found: list[Quantity] = []
    consumed = 0
    for match in _NUMBER.finditer(masked):
        start, end = match.span()
        if start < consumed:
            continue
        unit: Unit | None = None
        article = bool(match["article"])
        if article:
            if found and _RATE_GAP.fullmatch(masked, found[-1].end, start):
                continue
            value = Fraction(1)
        elif match["digits"]:
            value = Fraction(match["digits"].replace(",", ""))
        elif match["words"]:
            # "one of the managers" counts nothing.
            if match["words"] == "one" and (
                masked[end:].startswith(" of ") or masked[:start].endswith(("no ", "any "))
            ):
                continue
            value = Fraction(_word_value(match["words"]))
        elif match["half"]:
            value = Fraction(1, 2)
            after_half = re.compile(r" an?(?= )").match(masked, end)
            end = after_half.end() if after_half else end
        else:
            value = Fraction(2 if match["twice"] == "twice" else 1)
            unit = ALIASES["occasion"]
        halves = re.compile(r" and a half(?![\w-])")
        if extra := halves.match(masked, end):
            value, end = value + Fraction(1, 2), extra.end()
        currency = _CURRENCY_BEFORE.search(masked[:start])
        begin = currency.start() if currency else start
        scale = re.compile(r" ?(thousand|million|billion|bn|k|m)(?![a-z0-9^·])").match(masked, end)
        if scale and (scale[1] != "m" or currency or money):
            value, end = value * _SCALES[scale[1]], scale.end()
        if currency:
            unit = ALIASES[currency[1]]
        elif unit is None:
            unit, end = _read_unit(masked, end, money, key)
        if unit is not None and (extra := halves.match(masked, end)):
            value, end = value + Fraction(1, 2), extra.end()
        following = tuple(re.findall(r"[a-z]+", masked[end : end + 40])[:3])
        found.append(
            Quantity(
                value,
                unit,
                begin,
                end,
                text[begin:end].strip(),
                following,
                is_negated(masked, begin),
                article,
            )
        )
        consumed = end
    return _join(masked, text, found)


def _join(masked: str, text: str, found: list[Quantity]) -> list[Quantity]:
    """Fold "1 hour and 30 minutes" into one amount, and "3 to 5 weeks" into one range."""
    out: list[Quantity] = []
    for item in found:
        last = out[-1] if out else None
        if last is None:
            out.append(item)
            continue
        gap = masked[last.end : item.start]
        span = text[last.start : item.end]
        between = gap.strip() == "and" and masked[: last.start].rstrip().endswith("between")
        if is_old_value(masked, last.start, gap):
            out[-1] = replace(item, unit=item.unit or last.unit)
        elif gap.strip() in ("-", "to") or between:
            out[-1] = replace(item, value=None, unit=item.unit or last.unit, start=last.start, text=span)
        elif (
            gap in (" ", " and ")
            and last.unit is not None
            and item.unit is not None
            and last.value is not None
            and item.value is not None
            and last.unit.dimension == item.unit.dimension
            and last.unit.factor > item.unit.factor
        ):
            total = item.value + last.value * last.unit.factor / item.unit.factor
            out[-1] = replace(
                item, value=total, start=last.start, text=span, negated=last.negated, article=last.article
            )
        else:
            out.append(item)
    return out
