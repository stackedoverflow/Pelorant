import json
from collections.abc import Callable
from pathlib import Path
from typing import Any, get_args

import jsonschema
import pytest
from pelorant_evals.metrics import records
from pelorant_evals.metrics.aggregate import Score, aggregate
from pelorant_evals.metrics.outcomes import JUDGED, judged
from pelorant_evals.metrics.result import METRICS, MetricResult, Reason, measured
from pydantic import BaseModel, ValidationError

CONTRACTS = Path(__file__).parents[3] / "contracts"
TRACE = json.loads((CONTRACTS / "trace.schema.json").read_text())


def test_registry_matches_the_contract_exactly() -> None:
    listed = json.loads((CONTRACTS / "metrics.json").read_text())["metrics"]
    assert set(METRICS) == set(listed)
    for name, spec in METRICS.items():
        entry = listed[name]
        assert (spec.stage, spec.scored_by) == (entry["stage"], entry["scored_by"]), name
        assert spec.higher_is_better == (entry["better"] == "higher"), name
        assert [spec.low, spec.high] == entry["range"], name


MODELLED: list[tuple[type[BaseModel], dict[str, Any]]] = [
    (records.Trace, TRACE),
    (records.Passage, TRACE["$defs"]["passage"]),
    (records.Stage, TRACE["$defs"]["stage"]),
    (records.Used, TRACE["$defs"]["used"]),
    (records.Claim, TRACE["$defs"]["claim"]),
    (records.Check, TRACE["$defs"]["claim"]["properties"]["checks"]["items"]),
    (records.Answer, TRACE["$defs"]["answer"]),
    (records.Call, TRACE["$defs"]["call"]),
    (records.Span, TRACE["$defs"]["claim"]["properties"]["span"]),
]


@pytest.mark.parametrize(("model", "schema"), MODELLED, ids=[m.__name__ for m, _ in MODELLED])
def test_modelled_fields_exist_in_the_schema(model: type[BaseModel], schema: dict[str, Any]) -> None:
    assert set(model.model_fields) <= set(schema["properties"])


@pytest.mark.parametrize(
    ("literal", "schema"),
    [
        (records.StageName, TRACE["$defs"]["stage"]["properties"]["name"]),
        (records.StageStatus, TRACE["$defs"]["stage"]["properties"]["status"]),
        (records.Fate, TRACE["$defs"]["passage"]["properties"]["fate"]),
        (records.Outcome, TRACE["properties"]["outcome"]),
    ],
)
def test_enums_match_the_schema(literal: Any, schema: dict[str, Any]) -> None:
    assert list(get_args(literal)) == schema["enum"]


def test_the_test_traces_are_valid_against_the_schema_and_parse(
    make_passage: Callable[..., Any], make_raw: Callable[..., Any]
) -> None:
    data = make_raw([make_passage("a", fused_rank=1, fate="cited", prompt_position=1)])
    jsonschema.Draft202012Validator(TRACE).validate(data)
    assert records.parse_trace(data).passages[0].spans[0].end == 10


@pytest.mark.parametrize(
    "change",
    [{"total_us": "5"}, {"outcome": "ok"}, {"complete": 1}, {"total_us": 1.5}],
)
def test_the_trace_is_never_coerced(make_raw: Callable[..., Any], change: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        records.parse_trace(make_raw([]) | change)


def test_a_chunk_listed_twice_is_a_corrupt_record(
    make_passage: Callable[..., Any], make_raw: Callable[..., Any]
) -> None:
    with pytest.raises(ValidationError, match="twice"):
        records.parse_trace(make_raw([make_passage("a"), make_passage("a")]))


@pytest.mark.parametrize("value", [float("nan"), float("inf"), 1.01, -0.01])
def test_impossible_values_are_rejected(value: float) -> None:
    with pytest.raises(ValueError, match="outside"):
        MetricResult("answer.correct", value, None, value, 1)


def test_a_value_and_a_reason_never_go_together() -> None:
    with pytest.raises(ValueError, match="either"):
        MetricResult("answer.correct", 1.0, Reason.REFUSED, 1, 1)
    with pytest.raises(ValueError, match="either"):
        MetricResult("answer.correct", None, None, None, None)


def test_judge_metrics_read_not_measured() -> None:
    assert set(JUDGED) == {"answer.complete", "answer.supported", "citation.precision"}
    for name in JUDGED:
        result = judged(name)
        assert (result.value, result.reason) == (None, Reason.JUDGE_NOT_RUN)
    summary = aggregate([Score("q", None, judged(JUDGED[0]))], JUDGED[0], "all", seed=1)
    assert (summary.value, summary.method, summary.questions) == (None, "none", 0)
    with pytest.raises(ValueError, match="by code"):
        judged("answer.correct")


def test_change_metric_may_be_negative() -> None:
    assert measured("rerank.ndcg_change", -0.5, 1).value == -0.5
