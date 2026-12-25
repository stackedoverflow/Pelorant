"""The fixed table of unit names, symbols and exact conversions."""

from dataclasses import dataclass
from fractions import Fraction


@dataclass(frozen=True, slots=True)
class Unit:
    name: str
    dimension: str
    factor: Fraction = Fraction(1)
    variant: str | None = None


def _u(name: str, dimension: str | None = None, factor: str = "1", variant: str | None = None) -> Unit:
    return Unit(name, dimension or name, Fraction(factor), variant)


# Only the conversions the contract lists, plus metric prefixes (pence are a hundredth of a pound).
_TABLE: tuple[tuple[Unit, tuple[str, ...]], ...] = (
    (_u("day"), ("day", "days")),
    (_u("working day", "day", variant="working"), ("working day", "working days", "business day", "business days", "workday", "workdays")),
    (_u("calendar day", "day", variant="calendar"), ("calendar day", "calendar days")),
    (_u("week", "day", "7"), ("week", "weeks", "wk", "wks")),
    (_u("month"), ("month", "months", "mth", "mths")),
    (_u("year", "month", "12"), ("year", "years", "yr", "yrs")),
    (_u("minute"), ("minute", "minutes", "min", "mins")),
    (_u("hour", "minute", "60"), ("hour", "hours", "hr", "hrs", "h")),
    (_u("second"), ("second", "seconds", "sec", "secs", "s")),
    (_u("millisecond", "second", "1/1000"), ("millisecond", "milliseconds", "ms")),
    (_u("metre"), ("metre", "metres", "meter", "meters", "m")),
    (_u("millimetre", "metre", "1/1000"), ("millimetre", "millimetres", "millimeter", "millimeters", "mm")),
    (_u("centimetre", "metre", "1/100"), ("centimetre", "centimetres", "cm")),
    (_u("kilometre", "metre", "1000"), ("kilometre", "kilometres", "km")),
    (_u("square millimetre"), ("square millimetre", "square millimetres", "sq mm", "mm2", "mm^2")),
    (_u("gbp"), ("gbp", "pound", "pounds", "£")),
    (_u("pence", "gbp", "1/100"), ("pence", "penny", "p")),
    (_u("usd"), ("usd", "dollar", "dollars", "$")),
    (_u("eur"), ("eur", "euro", "euros", "€")),
    (_u("percent"), ("percent", "per cent", "%", "pct")),
    (_u("newton metre"), ("newton metre", "newton metres", "newton meter", "newton meters", "n·m", "n.m", "n-m", "n m", "nm")),
    (_u("volt"), ("volt", "volts", "v")),
    (_u("millivolt", "volt", "1/1000"), ("millivolt", "millivolts", "mv")),
    (_u("kilovolt", "volt", "1000"), ("kilovolt", "kilovolts", "kv")),
    (_u("ampere"), ("ampere", "amperes", "amp", "amps", "a")),
    (_u("milliampere", "ampere", "1/1000"), ("milliampere", "milliamperes", "milliamp", "milliamps", "ma")),
    (_u("ohm"), ("ohm", "ohms", "ω")),
    (_u("milliohm", "ohm", "1/1000"), ("milliohm", "milliohms")),
    (_u("megohm", "ohm", "1000000"), ("megohm", "megohms", "megaohm", "megaohms")),
    (_u("hertz"), ("hertz", "hz")),
    (_u("kilohertz", "hertz", "1000"), ("kilohertz", "khz")),
    (_u("litre"), ("litre", "litres", "liter", "liters", "l")),
    (_u("millilitre", "litre", "1/1000"), ("millilitre", "millilitres", "ml")),
    (_u("microgram", "gram", "1/1000000"), ("microgram", "micrograms", "µg", "μg", "mcg", "ug")),
    (_u("milligram", "gram", "1/1000"), ("milligram", "milligrams", "mg")),
    (_u("gram"), ("gram", "grams", "g")),
    (_u("kilogram", "gram", "1000"), ("kilogram", "kilograms", "kg")),
    (_u("decibel"), ("decibel", "decibels", "db", "dba", "db(a)")),
    (_u("degree"), ("degree", "degrees", "°")),
    (_u("bar"), ("bar", "bars")),
    (_u("times"), ("times", "x")),
    (_u("occasion"), ("occasion", "occasions")),
    (_u("shift"), ("shift", "shifts")),
    (_u("night"), ("night", "nights")),
    (_u("request"), ("request", "requests")),
    (_u("claim"), ("claim", "claims", "declaration", "declarations")),
    (_u("case"), ("case", "cases")),
    (_u("person"), ("person", "persons", "people", "member", "members")),
    (_u("item"), ("item", "items")),
    (_u("appointment"), ("appointment", "appointments")),
    (_u("attempt"), ("attempt", "attempts", "go", "goes")),
    (_u("session"), ("session", "sessions")),
)  # fmt: skip

UNITS: dict[str, Unit] = {unit.name: unit for unit, _ in _TABLE}
ALIASES: dict[str, Unit] = {alias: unit for unit, aliases in _TABLE for alias in aliases}
ALIASES_OF: dict[str, tuple[str, ...]] = {unit.name: aliases for unit, aliases in _TABLE}
# Short symbols that are also ordinary words or scales. Read them only when written against the
# number, or when the key measures the same thing.
AMBIGUOUS = frozenset({"a", "m", "p", "v", "s", "h", "l", "g", "x", "go"})
COUNTED = frozenset(
    {
        "occasion",
        "shift",
        "night",
        "request",
        "claim",
        "case",
        "person",
        "item",
        "appointment",
        "attempt",
        "session",
    }
)


def compatible(found: Unit, key: Unit) -> bool:
    if "times" in (found.name, key.name):
        return {found.name, key.name} <= {"times", "occasion"}
    if found.dimension != key.dimension:
        return False
    if {found.variant, key.variant} == {"working", "calendar"}:
        return False
    # A week is seven calendar days, never a number of working days.
    return "working" not in (found.variant, key.variant) or found.factor == key.factor
