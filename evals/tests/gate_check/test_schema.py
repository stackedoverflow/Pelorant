import copy
import json
from pathlib import Path
from typing import Any

import jsonschema
from hypothesis import given, settings
from hypothesis import strategies as st
from pelorant_evals.gate_check import decide, schema_errors

from .cases import better, data

SCHEMA = json.loads((Path(__file__).resolve().parents[3] / "contracts" / "records.schema.json").read_text())
INPUT = data(better(4))
VALID = {"gate_input": INPUT, "gate_decision": decide(INPUT)}
junk: st.SearchStrategy[object] = st.sampled_from([None, True, 3, 0.5, "x", "hold", [], {}, {"extra": 1}])


def paths(value: object, path: tuple[Any, ...] = ()) -> list[tuple[Any, ...]]:
    children = (
        value.items() if isinstance(value, dict) else enumerate(value) if isinstance(value, list) else ()
    )
    return [path, *(found for key, child in children for found in paths(child, (*path, key)))]


@settings(max_examples=300, deadline=None)
@given(st.sampled_from(sorted(VALID)), st.data())
def test_agrees_with_jsonschema_on_damaged_records(definition: str, draw: st.DataObject) -> None:
    damaged: Any = copy.deepcopy(VALID[definition])
    *parents, last = draw.draw(st.sampled_from(paths(damaged)[1:]))
    target = damaged
    for key in parents:
        target = target[key]
    if draw.draw(st.booleans()):
        del target[last]
    else:
        target[last] = draw.draw(junk)
    reference = jsonschema.Draft202012Validator({"$ref": f"#/$defs/{definition}", "$defs": SCHEMA["$defs"]})
    assert (schema_errors(damaged, definition) == []) == reference.is_valid(damaged)


def test_valid_records_pass() -> None:
    for definition, value in VALID.items():
        assert schema_errors(value, definition) == []
