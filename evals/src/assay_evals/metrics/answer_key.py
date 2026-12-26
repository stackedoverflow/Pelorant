"""Check an answer against its typed key (contracts/answer-format.md).

This is a judge, so it says what it read and why, and `answer_key_cases.jsonl` tests it.
Anything it can't settle is `unclear`, which never counts as right.
"""

import itertools
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from enum import StrEnum
from fractions import Fraction
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter

from .quantities import DateRead, Quantity, is_negated, is_old_value, read_dates, read_quantities
from .records import Outcome
from .text import clean, normalise, split_lead
from .units import ALIASES_OF, COUNTED, UNITS, Unit, compatible

SENTINEL = "NOT_IN_SOURCES"


class _Key(BaseModel):
    model_config = ConfigDict(strict=True, frozen=True, extra="forbid")


class NumberKey(_Key):
    type: Literal["number"]
    value: str = Field(pattern=r"^-?[0-9]+(\.[0-9]+)?$")
    unit: str | None = None
    scale: Literal["one", "thousand", "million", "billion"] = "one"
    tolerance: str = Field(default="0", pattern=r"^[0-9]+(\.[0-9]+)?$")


class DateKey(_Key):
    type: Literal["date"]
    value: str = Field(pattern=r"^[0-9]{4}(-[0-9]{2}(-[0-9]{2})?)?$")


class IdKey(_Key):
    type: Literal["id"]
    value: str = Field(min_length=1)


class ChoiceKey(_Key):
    type: Literal["choice"]
    value: str
    options: dict[str, tuple[str, ...]] = Field(min_length=2)


class ListKey(_Key):
    type: Literal["list"]
    items: tuple[tuple[str, ...], ...] = Field(min_length=2)
    ordered: bool


class RefusalKey(_Key):
    type: Literal["refusal"]
    reason: Literal["not_in_sources", "no_access"]


class TextKey(_Key):
    type: Literal["text"]
    facts: tuple[str, ...] = Field(min_length=1)


AnswerKey = Annotated[
    NumberKey | DateKey | IdKey | ChoiceKey | ListKey | RefusalKey | TextKey, Field(discriminator="type")
]
_ADAPTER: TypeAdapter[AnswerKey] = TypeAdapter(AnswerKey)


def parse_key(data: Mapping[str, object]) -> AnswerKey:
    # JSON mode, so arrays become tuples without loosening strictness.
    return _ADAPTER.validate_json(TypeAdapter(dict[str, object]).dump_json(dict(data)))


class VerdictKind(StrEnum):
    RIGHT = "right"
    WRONG = "wrong"
    UNCLEAR = "unclear"


class Why(StrEnum):
    MATCH = "matches_key"
    MISMATCH = "does_not_match_key"
    VALUE_NOT_FIRST = "right_value_is_not_the_first"
    NOTHING_COMPATIBLE = "no_quantity_with_a_compatible_unit"
    NO_DATE = "no_date_read"
    OTHER_CODE_TOO = "another_code_of_the_same_shape_appears"
    CODE_ABSENT = "code_not_in_lead"
    NOT_YES_OR_NO = "first_word_is_not_yes_or_no"
    NO_OPTION = "no_option_matched"
    SEVERAL_OPTIONS = "several_options_matched"
    SOME_ITEMS = "some_list_items_missing"
    NO_ITEMS = "no_list_item_matched"
    WRONG_ORDER = "list_out_of_order"
    REFUSED_AS_EXPECTED = "refused_as_expected"
    ANSWERED_UNANSWERABLE = "answered_a_question_that_should_be_refused"
    WRONG_REFUSAL = "refused_an_answerable_question"
    FAILED = "request_failed"
    EMPTY = "empty_answer"
    NEEDS_JUDGE = "text_key_needs_a_judge"
    UNKNOWN_UNIT = "key_unit_not_in_the_table"


@dataclass(frozen=True, slots=True)
class Verdict:
    verdict: VerdictKind
    why: Why
    expected: str
    read: tuple[str, ...] = ()
    lead: str = ""
    wrong_refusal: bool = False

    @property
    def score(self) -> float:
        return float(self.verdict is VerdictKind.RIGHT)


@dataclass(frozen=True, slots=True)
class _Judged:
    verdict: VerdictKind
    why: Why
    read: tuple[str, ...] = ()


RIGHT, WRONG, UNCLEAR = VerdictKind.RIGHT, VerdictKind.WRONG, VerdictKind.UNCLEAR


def _names(unit: Unit, question: str) -> bool:
    return any(
        re.search(rf"(?<![a-z]){re.escape(alias)}(?![a-z])", question)
        for alias in ALIASES_OF[unit.name]
        if len(alias) > 1 or not alias.isalpha()
    )


def _number(key: NumberKey, lead: str, detail: str, question: str) -> _Judged:
    unit = None
    if key.unit is not None:
        unit = UNITS.get(key.unit)
        if unit is None:
            return _Judged(UNCLEAR, Why.UNKNOWN_UNIT)
    scale = {"one": 1, "thousand": 10**3, "million": 10**6, "billion": 10**9}[key.scale]
    expected, tolerance = Fraction(key.value) * scale, Fraction(key.tolerance) * scale
    money = key.scale != "one"

    def usable(q: Quantity) -> bool:
        if q.negated:
            return False
        if unit is None:
            return q.unit is None or q.unit.name == "times" or _names(q.unit, question)
        if q.unit is None:
            # A counted thing may be named by its own noun: "9 shirts" for a question on shirts.
            noun = unit.name in COUNTED and any(w in question.split() for w in q.following[:2] if len(w) > 2)
            return _names(unit, question) or noun
        return compatible(q.unit, unit)

    def equal(q: Quantity) -> bool:
        if q.value is None:
            return False
        value = q.value
        if unit is not None and q.unit is not None and q.unit.name != "times":
            value = value * q.unit.factor / unit.factor
        return abs(value - expected) <= tolerance

    in_lead = [q for q in read_quantities(lead, unit, money) if usable(q)]
    in_detail = [q for q in read_quantities(detail, unit, money) if usable(q)]
    if not all(q.article for q in in_lead):
        in_lead = [q for q in in_lead if not q.article]
        in_detail = [q for q in in_detail if not q.article]
    read = tuple(q.text for q in in_lead)
    if in_lead and equal(in_lead[0]):
        return _Judged(RIGHT, Why.MATCH, read)
    if any(map(equal, [*in_lead[1:], *in_detail])):
        return _Judged(UNCLEAR, Why.VALUE_NOT_FIRST, read)
    return _Judged(WRONG, Why.MISMATCH if in_lead else Why.NOTHING_COMPATIBLE, read)


def _date(key: DateKey, lead: str, detail: str) -> _Judged:
    want = [int(part) for part in key.value.split("-")]

    def equal(d: DateRead) -> bool:
        return [d.year, d.month, d.day][: len(want)] == want

    def claimed(text: str) -> list[DateRead]:
        found = read_dates(text)
        old = {
            a.start
            for a, b in itertools.pairwise(found)
            if is_old_value(text, a.start, text[a.end : b.start])
        }
        return [d for d in found if d.start not in old and not is_negated(text, d.start)]

    in_lead, in_detail = claimed(lead), claimed(detail)
    read = tuple(d.text for d in in_lead)
    if in_lead and equal(in_lead[0]):
        return _Judged(RIGHT, Why.MATCH, read)
    if any(map(equal, [*in_lead[1:], *in_detail])):
        return _Judged(UNCLEAR, Why.VALUE_NOT_FIRST, read)
    return _Judged(WRONG, Why.MISMATCH if in_lead else Why.NO_DATE, read)


def _shape(code: str) -> str:
    return re.sub(r"[a-z]+", "a", re.sub(r"\d+", "9", code.lower()))


def _id(key: IdKey, lead: str) -> _Judged:
    """`lead` keeps its case: a letters-only code can only be told apart by being in capitals."""
    wanted = "".join(normalise(key.value).split())
    letters_only = wanted.isalpha()
    pattern = r"\s*".join(map(re.escape, wanted))
    after = r"(?![\w])" if letters_only else r"(?![\w]|-\w)"
    found = [m.group() for m in re.finditer(rf"(?<![\w-]){pattern}{after}", lead, re.IGNORECASE)]
    joined = re.sub(r"(?<=\w) ?- ?(?=\w)", "-", lead)
    tokens = re.findall(r"[A-Za-z0-9]+(?:-[A-Za-z0-9]+)*", joined)
    if letters_only:
        others = [
            t for t in tokens if t.isalpha() and t.isupper() and len(t) == len(wanted) and t.lower() != wanted
        ]
    else:
        others = [t for t in tokens if _shape(t) == _shape(wanted) and t.lower() != wanted]
    read = tuple(found + others)
    if not found:
        return _Judged(WRONG, Why.CODE_ABSENT, read)
    if others:
        return _Judged(UNCLEAR, Why.OTHER_CODE_TOO, read)
    return _Judged(RIGHT, Why.MATCH, read)


_NEVER_PLURALS = frozenset({"news"})


def _plurals(phrase: str) -> set[str]:
    """The phrase with its last word's plain plural added or removed."""
    match = re.search(r"[a-z]+$", phrase)
    if match is None or len(match[0]) < 3 or match[0] in _NEVER_PLURALS:
        return {phrase}
    head, word = phrase[: match.start()], match[0]
    sibilant = ("ss", "us", "x", "z", "ch", "sh")
    forms = {word}
    if word.endswith(sibilant):
        forms.add(word + "es")
    elif not word.endswith("s"):
        forms.add(word + "s")
    elif len(word) > 3 and not word.endswith("is"):
        forms.add(word[:-1])
    if word.endswith("es") and word[:-2].endswith(sibilant):
        forms.add(word[:-2])
    return {head + form for form in forms - _NEVER_PLURALS}


def _matches(text: str, phrases: Mapping[str, Sequence[str]]) -> list[tuple[int, str]]:
    """Positions of claimed phrases. A longer match beats a shorter one inside it."""
    spans: list[tuple[int, int, str]] = []
    for label, wordings in phrases.items():
        for wording in wordings:
            plain = normalise(wording)
            if not plain:
                continue
            for form in _plurals(plain):
                pattern = rf"(?<![\w-])(?<!\d[.,]){re.escape(form)}(?![\w-]|[.,]\d)"
                spans += [(m.start(), m.end(), label) for m in re.finditer(pattern, text)]
    kept = [
        (a, b, label)
        for a, b, label in spans
        if not any(c <= a and b <= d and d - c > b - a for c, d, _ in spans)
    ]
    return sorted((a, label) for a, _, label in kept if not is_negated(text, a))


def _choice(key: ChoiceKey, lead: str) -> _Judged:
    if {o.lower() for o in key.options} == {"yes", "no"}:
        first = re.match(r"\W*([a-z']+)", lead)
        word = first[1] if first else ""
        said = [o for o, wordings in key.options.items() if word in map(normalise, wordings)]
        if len(said) != 1:
            return _Judged(UNCLEAR, Why.NOT_YES_OR_NO, (word,))
    else:
        said = sorted({label for _, label in _matches(lead, key.options)})
        if len(said) != 1:
            return _Judged(UNCLEAR, Why.SEVERAL_OPTIONS if said else Why.NO_OPTION, tuple(said))
    if said[0] == key.value:
        return _Judged(RIGHT, Why.MATCH, tuple(said))
    return _Judged(WRONG, Why.MISMATCH, tuple(said))


def _list(key: ListKey, whole: str) -> _Judged:
    found = _matches(whole, {str(i): wordings for i, wordings in enumerate(key.items)})
    first: dict[str, int] = {}
    for position, label in found:
        first.setdefault(label, position)
    read = tuple(key.items[int(label)][0] for label in sorted(first, key=first.__getitem__))
    if not first:
        return _Judged(WRONG, Why.NO_ITEMS, read)
    if len(first) < len(key.items):
        return _Judged(UNCLEAR, Why.SOME_ITEMS, read)
    positions = [first[str(i)] for i in range(len(key.items))]
    if key.ordered and positions != sorted(positions):
        return _Judged(WRONG, Why.WRONG_ORDER, read)
    return _Judged(RIGHT, Why.MATCH, read)


_SIGNS = {"gbp": "£", "usd": "$", "eur": "€"}


def _amount(key: NumberKey) -> str:
    minus = "-" if key.value.startswith("-") else ""
    whole, point, rest = key.value.removeprefix("-").partition(".")
    scale = "" if key.scale == "one" else f" {key.scale}"
    number = f"{int(whole):,}{point}{rest}{scale}"
    unit = key.unit or ""
    if sign := _SIGNS.get(unit):
        return f"{minus}{sign}{number}"
    number = f"{minus}{number}"
    if unit == "percent":
        return f"{number}%"
    if (key.value, key.scale) != ("1", "one"):
        # Only units whose plural is in the table have one: "hertz" and "pence" stay as they are.
        plural = "people" if unit == "person" else f"{unit}s"
        unit = plural if plural in ALIASES_OF.get(unit, ()) else unit
    return f"{number} {unit}".strip()


def in_words(key: AnswerKey) -> str:
    """The expected answer as a person reads it. Every place that shows one uses this wording,
    and none reads it back: whether to refuse is a fact of its own."""
    match key:
        case NumberKey():
            return _amount(key)
        case DateKey() | IdKey():
            return key.value
        case ChoiceKey():
            return key.value.replace("_", " ")
        case ListKey():
            return (" then " if key.ordered else ", ").join(item[0] for item in key.items)
        case RefusalKey():
            return "Decline to answer"
        case TextKey():
            return "; ".join(key.facts)


def check(key: AnswerKey, outcome: Outcome, answer: str, question: str = "") -> Verdict:
    """Give the verdict for one answer. `question` matters only for bare numbers."""
    expected = in_words(key)
    if outcome not in ("answered", "refused"):
        return Verdict(WRONG, Why.FAILED, expected)
    if outcome == "refused" or answer.strip() == SENTINEL:
        if isinstance(key, RefusalKey):
            return Verdict(RIGHT, Why.REFUSED_AS_EXPECTED, expected)
        return Verdict(WRONG, Why.WRONG_REFUSAL, expected, wrong_refusal=True)
    if not answer.strip():
        return Verdict(WRONG, Why.EMPTY, expected)
    if isinstance(key, RefusalKey):
        return Verdict(WRONG, Why.ANSWERED_UNANSWERABLE, expected)
    if isinstance(key, TextKey):
        return Verdict(UNCLEAR, Why.NEEDS_JUDGE, expected)
    lead_raw, detail_raw = split_lead(answer)
    lead, detail = normalise(lead_raw), normalise(detail_raw)
    match key:
        case NumberKey():
            judged = _number(key, lead, detail, normalise(question))
        case DateKey():
            judged = _date(key, lead, detail)
        case IdKey():
            judged = _id(key, clean(lead_raw))
        case ChoiceKey():
            judged = _choice(key, lead)
        case ListKey():
            judged = _list(key, f"{lead} {detail}")
    return Verdict(judged.verdict, judged.why, expected, judged.read, clean(lead_raw))
