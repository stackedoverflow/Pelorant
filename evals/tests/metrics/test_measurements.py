import json
from collections.abc import Callable
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from pelorant_evals.metrics.answer_key import Verdict, VerdictKind, Why
from pelorant_evals.metrics.measurements import (
    COST_EDGES_NANO,
    MEASUREMENTS,
    TIME_EDGES_MS,
    TRACE_CAP,
    Filter,
    Observation,
    histogram,
    measure,
    series,
)  # fmt: skip

Make = Callable[..., Any]
CONTRACT = json.loads((Path(__file__).parents[3] / "contracts" / "metrics.json").read_text())


def call(input_tokens: int, output: int, source: str = "provider") -> dict[str, Any]:
    return {
        "call_id": "c", "job": "answer", "provider": "stub", "model": "m", "model_reported": None,
        "input_tokens": input_tokens, "cached_tokens": 7, "output_tokens": output, "reasoning_tokens": 0,
        "usage_source": source, "cost_nano": 1, "attempts": 1, "total_ms": 1,
    }  # fmt: skip


@pytest.fixture
def observe(make_trace: Make) -> Callable[..., Observation]:
    def build(
        trace_id: str, groups: tuple[str, ...] = (), verdict: Verdict | None = None, **kw: Any
    ) -> Observation:
        passages = kw.pop("passages", [])
        return Observation(make_trace(passages, trace_id=trace_id, **kw), groups, verdict)

    return build


def test_the_list_matches_the_contract() -> None:
    listed = CONTRACT["measurements"]
    assert set(MEASUREMENTS) == set(listed)
    for name, spec in MEASUREMENTS.items():
        entry = listed[name]
        assert (spec.unit, list(spec.statistics), spec.better) == (
            entry["unit"], entry["statistics"], entry["better"],
        ), name  # fmt: skip


def test_times_link_to_the_slowest_first(observe: Make) -> None:
    items = [observe(f"t{i:03}", total_us=i * 1000) for i in range(1, 101)]
    [row] = measure(items, "time.total")
    assert row.value("p50") == 50.5
    assert row.value("p95") == pytest.approx(95.05)
    assert row.value("p99") == pytest.approx(99.01)
    assert (row.samples, row.behind, len(row.trace_ids)) == (100, 100, TRACE_CAP)
    assert row.trace_ids[:2] == ("t100", "t099")
    assert row.traffic == ("simulated",)


def test_first_token_counts_what_is_missing(observe: Make) -> None:
    items = [observe("a", first_token_us=3000), observe("b", first_token_us=None)]
    [row] = measure(items, "time.first_token")
    assert (row.value("p50"), row.samples, row.missing, row.trace_ids) == (3.0, 1, 1, ("a",))


def test_stage_times_leave_skipped_stages_out(observe: Make) -> None:
    rows = measure([observe("a", statuses={"rerank": "skipped"})], "time.stage")
    assert [r.stage for r in rows][:3] == ["auth", "scope", "release"]
    assert "rerank" not in {r.stage for r in rows}
    assert rows[0].value("p50") == 0.01


def test_gateway_time_is_what_is_left_after_waiting_for_others(observe: Make) -> None:
    items = [
        observe("a", total_us=2_000_000, upstream_wait_us=1_950_000),
        observe("b", upstream_wait_us=None),
    ]
    [row] = measure(items, "time.gateway")
    assert (row.value("p50"), row.samples, row.missing) == (50.0, 1, 1)
    [unknown] = measure(items[1:], "time.gateway")
    assert [v for _, v in unknown.values] == [None, None, None]
    assert unknown.reason == "these traces don't record time spent waiting for other services"


def test_cost_and_tokens_sum_exactly_and_say_when_estimated(observe: Make) -> None:
    free = call(0, 0, "estimate") | {"cost_nano": 0, "cached_tokens": 0}
    items = [
        # The free call has only an estimate of nothing, so the total is still the provider's.
        observe("cheap", cost_nano=1, calls=[call(10, 1), free]),
        observe("dear", cost_nano=999_999_999_999, calls=[call(20, 2, "estimate"), call(5, 0)]),
    ]
    [cost] = measure(items, "cost.answer")
    assert cost.value("sum") == 1_000_000_000_000
    assert cost.trace_ids == ("dear", "cheap")
    assert cost.estimated == 1
    assert measure(items, "tokens.input")[0].value("sum") == 35
    assert measure(items, "tokens.cached")[0].value("sum") == 21
    assert measure(items, "tokens.output")[0].value("mean") == 1.5


def test_shares_link_to_the_answers_counted(observe: Make) -> None:
    items = [
        observe("ok"),
        observe("no-slow", outcome="refused", total_us=9_000_000),
        observe("no", outcome="refused", total_us=1),
        observe("bad", outcome="error", degraded=["rerank"]),
        observe("cut", outcome="incomplete", cached_from="ok"),
    ]
    values = {n: measure(items, n)[0] for n in MEASUREMENTS if n.startswith(("outcome.", "cache."))}
    assert {n: r.value("share") for n, r in values.items()} == {
        "outcome.answered": 0.2, "outcome.refused": 0.4, "outcome.incomplete": 0.2,
        "outcome.error": 0.2, "outcome.degraded": 0.2, "cache.hit": 0.2,
    }  # fmt: skip
    assert values["outcome.refused"].trace_ids == ("no-slow", "no")
    assert values["outcome.refused"].behind == 2
    assert measure(items, "traffic.questions")[0].value("sum") == 5


def test_the_best_score_is_over_packed_passages_and_null_is_missing(
    observe: Make, make_passage: Make
) -> None:
    def passage(name: str, score: int | None, position: int | None) -> dict[str, Any]:
        return dict(make_passage(name, rerank_score=score, prompt_position=position))

    items = [
        # A higher score that wasn't packed doesn't count.
        observe("a", passages=[passage("x", 900, None), passage("y", -200, 1), passage("z", -500, 2)]),
        observe("b", passages=[passage("x", 400, 1)]),
        observe("unscored", passages=[passage("x", None, 1)]),
        observe("nothing", passages=[]),
    ]
    [row] = measure(items, "score.best")
    assert (row.value("p50"), row.samples, row.missing) == (100.0, 2, 2)
    assert row.trace_ids == ("b", "a")
    [none] = measure(items[2:], "score.best")
    assert [v for _, v in none.values] == [None, None]
    assert none.reason


def test_reranking_changed_the_prompt_only_counts_where_it_ran(observe: Make, make_passage: Make) -> None:
    def passages(reranked_first: str) -> list[dict[str, Any]]:
        return [
            make_passage(
                name, fused_rank=i, rerank_rank=1 if name == reranked_first else 2, document_id=name,
                fate="in_prompt" if name == reranked_first else "dropped_by_reranker",
            )
            for i, name in enumerate(("a", "b"), 1)
        ]  # fmt: skip

    items = [
        observe("moved", passages=passages("b"), keep=1),
        observe("same", passages=passages("a"), keep=1),
        observe("off", passages=passages("a"), keep=1, statuses={"rerank": "timed_out"}),
    ]
    [row] = measure(items, "rerank.changed_prompt")
    assert (row.value("share"), row.samples, row.missing, row.trace_ids) == (0.5, 2, 1, ("moved",))


def test_unclear_needs_a_verdict(observe: Make) -> None:
    def verdict(kind: VerdictKind) -> Verdict:
        return Verdict(kind, Why.MATCH, "x")

    items = [
        observe("a", verdict=verdict(VerdictKind.UNCLEAR)),
        observe("b", verdict=verdict(VerdictKind.WRONG)),
        observe("c"),
    ]
    [row] = measure(items, "check.unclear")
    assert (row.value("share"), row.samples, row.trace_ids) == (0.5, 2, ("a",))
    [none] = measure([observe("c")], "check.unclear")
    assert (none.value("share"), none.samples) == (None, 0)


def test_filters(observe: Make) -> None:
    used = observe("x").trace.used
    other = observe("other")
    other = replace(
        other, trace=other.trace.model_copy(update={"used": used.model_copy(update={"release_id": "r2"})})
    )
    items = [
        other,
        observe("cand", role="candidate"),
        observe("grouped", groups=("numeric",)),
        observe("late", started_at="2026-03-01T00:00:00Z"),
        observe("what-if", kind="experiment"),
        observe("shadow", kind="shadow"),
    ]

    def ids(wanted: Filter) -> set[str]:
        return set(measure(items, "traffic.questions", wanted)[0].trace_ids)

    assert ids(Filter()) == {"other", "cand", "grouped", "late"}
    assert ids(Filter(kinds=("experiment",))) == {"what-if"}
    assert ids(Filter(release_id="r2")) == {"other"}
    assert ids(Filter(role="candidate")) == {"cand"}
    assert ids(Filter(group="numeric")) == {"grouped"}
    march = datetime(2026, 3, 1, tzinfo=UTC)
    assert ids(Filter(start=march)) == {"late"}
    assert ids(Filter(end=march)) == {"other", "cand", "grouped"}
    assert ids(Filter(traffic="real")) == set()
    with pytest.raises(ValueError, match="time zone"):
        Filter(start=datetime(2026, 1, 1))  # noqa: DTZ001
    with pytest.raises(ValueError, match="twice"):
        measure([observe("a"), observe("a")], "time.total")


@pytest.mark.parametrize("name", [n for n in MEASUREMENTS if n != "time.stage"])
def test_nothing_selected_is_null_never_0(name: str) -> None:
    [row] = measure([], name)
    assert all(v is None for _, v in row.values)
    assert (row.samples, row.trace_ids) == (0, ())
    assert row.reason


def test_a_series_keeps_empty_buckets_as_null(observe: Make) -> None:
    items = [
        observe("a", started_at="2026-01-01T10:59:59Z"),
        observe("b", started_at="2026-01-01T14:00:00+01:00"),
    ]
    points = series(items, "traffic.questions", "hour")
    assert [p.start.hour for p in points] == [10, 11, 12, 13]
    assert [p.rows[0].value("sum") for p in points] == [1, None, None, 1]
    days = series(items, "time.total", "day", Filter(end=datetime(2026, 1, 3, tzinfo=UTC)))
    assert [p.rows[0].value("p50") for p in days] == [2000.0, None]
    stages = series(items, "time.stage", "hour")
    assert len(stages[1].rows) == len(stages[0].rows) == 13
    assert stages[1].rows[0].value("p50") is None
    assert series([], "time.total", "hour") == []
    with pytest.raises(ValueError, match="buckets"):
        series(
            items, "time.total", "hour", Filter(start=datetime(2025, 1, 1, tzinfo=UTC) - timedelta(days=1))
        )


def test_histogram_edges_are_fixed_and_bars_link_to_traces(observe: Make) -> None:
    assert TIME_EDGES_MS[:4] == (1, 2, 5, 10)
    assert (TIME_EDGES_MS[-1], COST_EDGES_NANO[0], COST_EDGES_NANO[-1]) == (100_000, 1_000, 1_000_000_000)
    items = [observe(t, total_us=us) for t, us in [("a", 2_000_000), ("b", 4_999_999), ("c", 900_000_000)]]
    out = histogram(items, "time.total")
    assert out == histogram(list(reversed(items)), "time.total")
    assert [(b.lower, b.upper) for b in out.bars] == [
        (b.lower, b.upper) for b in histogram(items[:1], "time.total").bars
    ]
    filled = {(b.lower, b.upper): b.trace_ids for b in out.bars if b.count}
    assert filled == {(2000, 5000): ("b", "a"), (100_000, None): ("c",)}
    assert sum(b.count for b in out.bars) == out.samples == 3
    assert histogram([], "cost.answer").bars == ()
    assert histogram(items, "time.stage", stage="rerank").samples == 3
    with pytest.raises(ValueError, match="histograms"):
        histogram(items, "outcome.error")
