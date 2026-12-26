"""The browser's sign-in: what the cookie allows, another site's requests and a stolen cookie."""

from collections.abc import AsyncIterator

import httpx
import pytest
from pelorant_platform.core.app import create_app
from pelorant_platform.core.settings import Settings

from tests.support import PASSWORD, Tenant, World

OURS = {"X-Pelorant": "1"}


def browser(transport: _Mounted, host: str = "127.0.0.1") -> httpx.AsyncClient:
    # The site serves this API under /api, which is where the cookie's path points.
    return httpx.AsyncClient(transport=transport, base_url=f"http://{host}/api")


class _Mounted(httpx.ASGITransport):
    """Strips /api, as the web server does."""

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        url = request.url.copy_with(path=request.url.path.removeprefix("/api"))
        return await super().handle_async_request(
            httpx.Request(request.method, url, headers=request.headers, content=request.content)
        )


@pytest.fixture
async def web(settings: Settings) -> AsyncIterator[_Mounted]:
    app = create_app(settings)
    yield _Mounted(app=app)
    await app.state.services.db.close()


async def signed_in(client: httpx.AsyncClient, world: World) -> tuple[Tenant, httpx.Response]:
    tenant = await world.tenant()
    email = tenant.users["member"].email
    reply = await client.post("/session", json={"email": email, "password": PASSWORD})
    assert reply.status_code == 200, reply.text
    return tenant, reply


async def test_the_refresh_token_is_only_in_a_cookie_the_page_cannot_read(
    web: _Mounted, world: World
) -> None:
    async with browser(web) as client:
        _, reply = await signed_in(client, world)
    body = reply.json()
    assert set(body) == {"access_token", "gateway_token", "expires_at"}
    value = client.cookies["pelorant_refresh"]
    assert value not in reply.text
    cookie = reply.headers["set-cookie"].lower()
    for part in ("httponly", "samesite=strict", "path=/api/session", "max-age=1209600"):
        assert part in cookie
    assert "secure" not in cookie, "a loopback address has no TLS to require"
    assert "domain=" not in cookie
    assert reply.headers["cache-control"] == "no-store"


@pytest.mark.parametrize(
    ("host", "secure"),
    [("localhost", False), ("[::1]", False), ("pelorant.example.com", True), ("127.0.0.1.example.com", True), ("192.168.1.4", True)],
)  # fmt: skip
async def test_the_cookie_needs_tls_except_on_a_loopback_address(
    web: _Mounted, world: World, host: str, secure: bool
) -> None:
    async with browser(web, host) as client:
        _, reply = await signed_in(client, world)
    assert ("; secure" in reply.headers["set-cookie"].lower()) is secure


async def test_a_refresh_rotates_the_cookie_and_signing_out_ends_it(web: _Mounted, world: World) -> None:
    async with browser(web) as client:
        tenant, _ = await signed_in(client, world)
        old = client.cookies["pelorant_refresh"]
        reply = await client.post("/session/refresh", headers=OURS)
        assert reply.status_code == 200, reply.text
        new = client.cookies["pelorant_refresh"]
        assert new != old
        me = await client.get("/me", headers={"Authorization": f"Bearer {reply.json()['access_token']}"})
        assert me.json()["user"]["email"] == tenant.users["member"].email

        ended = await client.delete("/session", headers=OURS)
        assert ended.status_code == 204
        assert "max-age=0" in ended.headers["set-cookie"].lower()
        assert "pelorant_refresh" not in client.cookies
        client.cookies.set("pelorant_refresh", new, domain="127.0.0.1", path="/api/session")
        assert (await client.post("/session/refresh", headers=OURS)).status_code == 401
        gone = await client.get("/me", headers={"Authorization": f"Bearer {reply.json()['access_token']}"})
        assert gone.status_code == 401


async def test_a_stolen_cookie_used_after_its_owner_ends_both_sessions(web: _Mounted, world: World) -> None:
    async with browser(web) as owner, browser(web) as thief:
        await signed_in(owner, world)
        stolen = owner.cookies["pelorant_refresh"]
        current = (await owner.post("/session/refresh", headers=OURS)).json()["access_token"]
        thief.cookies.set("pelorant_refresh", stolen, domain="127.0.0.1", path="/api/session")

        refused = await thief.post("/session/refresh", headers=OURS)
        assert refused.status_code == 401
        assert "max-age=0" in refused.headers["set-cookie"].lower()
        # The whole family is gone, so the owner signs in again and the thief has nothing.
        assert (await owner.post("/session/refresh", headers=OURS)).status_code == 401
        assert (await owner.get("/me", headers={"Authorization": f"Bearer {current}"})).status_code == 401


async def test_a_thief_who_refreshes_first_is_cut_off_when_the_owner_does(
    web: _Mounted, world: World
) -> None:
    async with browser(web) as owner, browser(web) as thief:
        await signed_in(owner, world)
        thief.cookies.set(
            "pelorant_refresh", owner.cookies["pelorant_refresh"], domain="127.0.0.1", path="/api/session"
        )
        assert (await thief.post("/session/refresh", headers=OURS)).status_code == 200
        assert (await owner.post("/session/refresh", headers=OURS)).status_code == 401
        assert (await thief.post("/session/refresh", headers=OURS)).status_code == 401


async def test_another_site_cannot_spend_or_end_the_session(web: _Mounted, world: World) -> None:
    async with browser(web) as client:
        tenant, _ = await signed_in(client, world)
        kept = client.cookies["pelorant_refresh"]
        # A form or an image on another site can send the request but not the header.
        for method, path in (("POST", "/session/refresh"), ("DELETE", "/session")):
            for headers in ({}, {"X-Pelorant": "0"}, {"Origin": "https://evil.example"}):
                reply = await client.request(method, path, headers=headers)
                assert reply.status_code == 403, (method, headers)
                assert "set-cookie" not in reply.headers
        # A script there can't add the header: its browser asks first, and gets no permission.
        asked = await client.options(
            "/session/refresh",
            headers={"Origin": "https://evil.example", "Access-Control-Request-Method": "POST",
                     "Access-Control-Request-Headers": "x-pelorant"},
        )  # fmt: skip
        assert not [h for h in asked.headers if h.lower().startswith("access-control-")]
        assert client.cookies["pelorant_refresh"] == kept
        assert (await client.post("/session/refresh", headers=OURS)).status_code == 200

    # Nor can it sign a visitor in to an account of its choosing: a form can't send JSON.
    body = f'{{"email": "{tenant.users["member"].email}", "password": "{PASSWORD}"}}'
    async with browser(web) as visitor:
        for kind in ("text/plain", "application/x-www-form-urlencoded", "multipart/form-data"):
            reply = await visitor.post("/session", content=body, headers={"Content-Type": kind})
            assert reply.status_code >= 400, kind
            assert "set-cookie" not in reply.headers


async def test_no_cookie_and_a_wrong_password_say_nothing_more(web: _Mounted, world: World) -> None:
    tenant = await world.tenant()
    async with browser(web) as client:
        assert (await client.post("/session/refresh", headers=OURS)).status_code == 401
        assert (await client.delete("/session", headers=OURS)).status_code == 204
        wrong = await client.post("/session", json={"email": tenant.users["member"].email, "password": "no"})
        unknown = await client.post("/session", json={"email": "nobody@example.test", "password": "no"})
    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json() == unknown.json()
    assert "set-cookie" not in wrong.headers
