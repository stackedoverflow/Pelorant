"""The running API returns exactly the shapes of contracts/api.d.ts, and takes its parameters.

FastAPI validates and filters every reply through the model its OpenAPI file describes, so
comparing that file with api.d.ts compares what is really sent. Run records are passed through
as stored; test_reads.py checks them against contracts/records.schema.json.
"""

import copy
import re
from typing import Any

import pytest
from pelorant_platform.core.app import build_app
from pelorant_platform.core.settings import REPO_ROOT

from tests.reads_shapes import Declarations, differences, from_openapi

SOURCE = (REPO_ROOT / "contracts" / "api.d.ts").read_text(encoding="utf-8")
_D = "/organisations/{org_id}/domains/{domain_id}"
# Route, method and the type api.d.ts names for its reply.
REPLIES = (
    ("/session", "post", "Session"),
    ("/session/refresh", "post", "Session"),
    ("/me", "get", "Me"),
    ("/organisations/{org_id}/overview", "get", "DomainOverview[]"),
    (f"{_D}/answers", "get", "Page<AnswerRow> & { searched: number | null; total: number }"),
    (f"{_D}/traces/{{trace_id}}", "get", "TraceView"),
    (f"{_D}/traces/{{trace_id}}/compare", "get", "TraceComparison"),
    (f"{_D}/analytics", "get", "Analytics"),
    (f"{_D}/runs", "get", "RunRow[]"),
    (f"{_D}/runs/{{run_id}}/refusal-line", "get", "RefusalLine"),
    ("/organisations/{org_id}/models", "get", "{ connections: { job: string, provider: string, model: string, "
     "hosted: boolean, pinned: boolean }[], local_models_only: boolean }"),
)  # fmt: skip


# /me was built before api.d.ts typed it. It sends more than is declared, and says which levels
# `actions` can hold where the file says any string. Listed exactly, so anything further fails.
KNOWN = {
    "GET /me.actions[]: api.d.ts says string, the platform says literal",
    "GET /me.domains[].actions[]: api.d.ts says string, the platform says literal",
    "GET /me.organisation.created_at: not in api.d.ts",
    "GET /me.organisation.local_models_only: not in api.d.ts",
    "GET /me.organisation.share_aggregates: not in api.d.ts",
}


def problems(source: str, api: dict[str, Any]) -> list[str]:
    declared = Declarations(source)
    out = []
    for route, method, name in REPLIES:
        schema = api["paths"][route][method]["responses"]["200"]["content"]["application/json"]["schema"]
        found = from_openapi(schema, api["components"]["schemas"])
        out += [f"{method.upper()} {route}{d}" for d in differences(declared.shape(name), found)]
    return [p for p in out if p not in KNOWN]


def test_every_reply_is_the_shape_api_d_ts_declares() -> None:
    api = build_app().openapi()
    assert problems(SOURCE, api) == []


@pytest.mark.parametrize(
    ("old", "new"),
    [
        ("sources: number; claims: number;", "sources: number; claim_count: number;"),
        ("best_score: number | null; cached", "best_score: number; cached"),
        ('"wrong" | "unclear"; lost_at', '"wrong"; lost_at'),
        ("read: number; matched: number;", "read: number; matched?: number;"),
        ("platform_admin: boolean };", "admin: boolean };"),
        ("waiting_us: number | null;", "waiting_us: number;"),
        ("met: boolean; value?", "met: boolean; values?"),
        ("values: Record<string, number | null>", "values: Record<string, number>"),
    ],
)
def test_a_planted_difference_in_api_d_ts_is_caught(old: str, new: str) -> None:
    assert old in SOURCE
    assert problems(SOURCE.replace(old, new), build_app().openapi())


def test_a_planted_difference_in_the_platform_is_caught() -> None:
    api = build_app().openapi()
    changed = copy.deepcopy(api)
    del changed["components"]["schemas"]["AnswerRow"]["properties"]["lead"]
    assert any("lead: missing from the platform" in p for p in problems(SOURCE, changed))


def test_the_parameters_are_the_ones_api_d_ts_lists() -> None:
    paths = build_app().openapi()["paths"]

    def listed(comment: str) -> set[str]:
        found = re.search(comment, SOURCE, re.S)
        assert found, comment
        return set(re.findall(r"[?&](\w+)=", found[1]))

    def taken(route: str) -> set[str]:
        return {p["name"] for p in paths[f"{_D}{route}"]["get"]["parameters"] if p["in"] == "query"}

    assert taken("/answers") == listed(r"(\?outcome=.*?)\n//\s+sort:") | {"limit"}
    assert taken("/analytics") == listed(r"(\?metric=.*?)->")
    assert taken("/traces/{trace_id}/compare") == {"with"}
    assert taken("/runs/{run_id}/questions") - {"limit"} == {"group", "change", "lost", "cursor"}
    for route, method, header in (
        ("/session/refresh", "post", "x-pelorant"),
        ("/session", "delete", "x-pelorant"),
    ):
        assert header in {p["name"] for p in paths[route][method]["parameters"] if p["in"] == "header"}


def test_every_endpoint_api_d_ts_lists_for_reading_exists() -> None:
    paths = build_app().openapi()["paths"]
    for route, method, _ in REPLIES:
        assert method in paths[route]
    assert "delete" in paths["/session"]
    for route in ("/traces/{trace_id}/export", "/runs/{run_id}", "/runs/{run_id}/questions"):
        assert "get" in paths[f"{_D}{route}"]
