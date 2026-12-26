"""Check JSON against contracts/records.schema.json.

Covers only the keywords the gate's records use and raises on any other, so a new one can't pass unread.
``jsonschema`` is a development dependency, so it isn't available where the package runs.
"""

import json
import math
from collections.abc import Mapping
from functools import cache
from pathlib import Path
from typing import Any

CONTRACTS = Path(__file__).resolve().parents[4] / "contracts"
# `format` is an annotation in JSON Schema 2020-12, not an assertion.
_IGNORED = {"description", "title", "format"}
_KEYWORDS = {"$ref", "anyOf", "const", "enum", "type", "required", "properties", "additionalProperties"}
_KEYWORDS |= {"items", "minItems"}


@cache
def _definitions() -> Mapping[str, Any]:
    text = (CONTRACTS / "records.schema.json").read_text(encoding="utf-8")
    definitions: Mapping[str, Any] = json.loads(text)["$defs"]
    return definitions


def _is(value: object, kind: str) -> bool:
    if kind == "null":
        return value is None
    if kind == "boolean":
        return isinstance(value, bool)
    if isinstance(value, bool):
        return False
    if kind == "integer":
        return isinstance(value, int)
    if kind == "number":
        return isinstance(value, int | float) and math.isfinite(value)
    python: dict[str, type] = {"string": str, "array": list, "object": dict}
    return isinstance(value, python[kind])


def _equal(value: object, wanted: object) -> bool:
    # JSON tells true from 1, which Python's == does not.
    return isinstance(value, bool) == isinstance(wanted, bool) and value == wanted


def _errors(value: object, schema: Mapping[str, Any], path: str) -> list[str]:
    unknown = schema.keys() - _KEYWORDS - _IGNORED
    if unknown:
        raise ValueError(f"The schema checker doesn't know {sorted(unknown)}.")
    if "$ref" in schema:
        return _errors(value, _definitions()[schema["$ref"].removeprefix("#/$defs/")], path)
    if "anyOf" in schema:
        found = [_errors(value, option, path) for option in schema["anyOf"]]
        if not all(found):
            return []
        # "X or null": say what is wrong with the X.
        shaped = [e for option, e in zip(schema["anyOf"], found, strict=True) if option.get("type") != "null"]
        return shaped[0] if len(shaped) == 1 else [f"{path} matches none of the allowed shapes"]
    if "const" in schema and not _equal(value, schema["const"]):
        return [f"{path} must be {schema['const']!r}"]
    if "enum" in schema and not any(_equal(value, wanted) for wanted in schema["enum"]):
        return [f"{path} must be one of {schema['enum']}"]
    if "type" in schema:
        kinds = schema["type"] if isinstance(schema["type"], list) else [schema["type"]]
        if not any(_is(value, kind) for kind in kinds):
            return [f"{path} must be {' or '.join(kinds)}"]

    errors: list[str] = []
    if isinstance(value, dict):
        errors += [f"{path}.{name} is missing" for name in schema.get("required", []) if name not in value]
        properties = schema.get("properties", {})
        extra = schema.get("additionalProperties", True)
        for name, item in value.items():
            if name in properties:
                errors += _errors(item, properties[name], f"{path}.{name}")
            elif extra is False:
                errors.append(f"{path}.{name} is not allowed")
            elif isinstance(extra, dict):
                errors += _errors(item, extra, f"{path}.{name}")
    if isinstance(value, list):
        if len(value) < schema.get("minItems", 0):
            errors.append(f"{path} needs at least {schema['minItems']} items")
        for number, item in enumerate(value):
            errors += _errors(item, schema.get("items", {}), f"{path}[{number}]")
    return errors


def schema_errors(value: object, definition: str) -> list[str]:
    """Every way ``value`` differs from the named definition; empty when it matches."""
    return _errors(value, _definitions()[definition], definition)
