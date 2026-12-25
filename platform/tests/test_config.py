"""Each value says where it came from and what it overrides."""

from typing import Any

from tests.support import Api, World


async def test_values_inherit_platform_organisation_then_domain(api: Api, world: World) -> None:
    tenant = await world.tenant()
    admin = await api.headers(tenant.users["org_admin"])
    org = f"/organisations/{tenant.org_id}"
    domain = f"{org}/domains/{tenant.domain}"
    key = "retrieval.rerank_passages_out"

    async def read(url: str) -> dict[str, dict[str, Any]]:
        return {v["key"]: v for v in (await api.call("GET", f"{url}/config", admin)).json()}

    def levels(value: dict[str, Any]) -> list[tuple[str, Any, bool]]:
        return [(o["level"], o["value"], o["stored"]) for o in value["overrides"]]

    start = (await read(domain))[key]
    assert (start["value"], start["origin"], start["overrides"]) == (8, "platform", [])
    unset = (await read(domain))["answer.refusal_threshold_micro"]
    assert (unset["value"], unset["origin"]) == (None, None)

    await api.call("PUT", f"{org}/config/{key}", admin, {"value": 6})
    value = (await read(domain))[key]
    assert (value["value"], value["origin"]) == (6, "organisation")
    assert levels(value) == [("platform", 8, False)]

    await api.call("PUT", f"{domain}/config/{key}", admin, {"value": 4})
    value = (await read(domain))[key]
    assert (value["value"], value["origin"]) == (4, "domain")
    assert levels(value) == [("organisation", 6, True), ("platform", 8, False)]
    # The organisation and a sibling domain don't see the domain's value.
    assert (await read(org))[key]["value"] == 6
    assert (await read(f"{org}/domains/{tenant.other_domain}"))[key]["value"] == 6

    await api.call("DELETE", f"{domain}/config/{key}", admin)
    assert (await read(domain))[key]["value"] == 6
    assert (await api.call("DELETE", f"{domain}/config/{key}", admin)).status_code == 404


async def test_a_stored_platform_value_replaces_the_built_in_one(api: Api, world: World) -> None:
    tenant = await world.tenant()
    admin = await api.headers(tenant.users["org_admin"])
    await world.sql(
        "INSERT INTO config_values (key, value) VALUES ('retrieval.context_token_budget', '3000') "
        "ON CONFLICT DO NOTHING"
    )
    values = (await api.call("GET", f"/organisations/{tenant.org_id}/config", admin)).json()
    found = next(v for v in values if v["key"] == "retrieval.context_token_budget")
    assert (found["value"], found["origin"]) == (3000, "platform")


async def test_unknown_keys_and_bad_values_are_refused(api: Api, world: World) -> None:
    tenant = await world.tenant()
    admin = await api.headers(tenant.users["org_admin"])
    url = f"/organisations/{tenant.org_id}/config"
    assert (await api.call("PUT", f"{url}/anything.else", admin, {"value": 1})).status_code == 404
    for key, value in (
        ("retrieval.fusion_k", 0),
        ("retrieval.fusion_k", True),
        ("retrieval.fusion_k", 1.5),
        ("retrieval.fusion_k", "5"),
        ("answer.degraded_policy", "maybe"),
    ):
        reply = await api.call("PUT", f"{url}/{key}", admin, {"value": value})
        assert reply.status_code == 422, (key, value)
