"""Sign-in, tokens, refresh rotation and reuse."""

import asyncio
import base64
import json
import time
from typing import Any
from uuid import UUID, uuid7

import httpx
import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from joserfc import jwt
from joserfc.jwk import OctKey
from pelorant_platform.core import passwords
from pelorant_platform.core.errors import TooManyAttempts, Unauthorised
from pelorant_platform.core.limits import PER_ADDRESS, PER_EMAIL, SignInLimiter
from pelorant_platform.core.settings import Settings
from pelorant_platform.core.tokens import Identity, TokenKeys

from tests.support import PASSWORD, Api, World


def claims_of(token: str) -> dict[str, Any]:
    part = token.split(".")[1]
    data: dict[str, Any] = json.loads(base64.urlsafe_b64decode(part + "=" * (-len(part) % 4)))
    return data


async def test_tokens_carry_identity_only(api: Api, world: World) -> None:
    tenant = await world.tenant()
    admin = tenant.users["org_admin"]
    pair = await api.sign_in(admin.email.upper())
    for name, audience in (("access_token", "platform"), ("gateway_token", "gateway")):
        claims = claims_of(pair[name])
        assert set(claims) == {"sub", "org", "sid", "iat", "exp", "iss", "aud"}
        assert claims["aud"] == audience
        assert claims["sub"] == str(admin.user_id)
        assert claims["org"] == str(tenant.org_id)
        assert claims["iss"] == "pelorant"
        assert claims["exp"] - claims["iat"] == 900
    platform = await api.sign_in((await world.user(None)).email)
    assert platform["gateway_token"] is None
    assert "org" not in claims_of(platform["access_token"])


async def test_refresh_tokens_are_stored_only_as_hashes(api: Api, world: World) -> None:
    user = (await world.tenant()).users["member"]
    pair = await api.sign_in(user.email)
    (row,) = await world.sql("SELECT token_sha256 FROM auth_sessions WHERE user_id = :u", u=user.user_id)
    assert row[0] != pair["refresh_token"]
    assert len(row[0]) == 64


async def test_unknown_email_and_wrong_password_look_the_same(
    api: Api, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    user = (await world.tenant()).users["member"]
    off = (await world.tenant()).users["member"]
    await world.sql("UPDATE users SET active = false WHERE user_id = :u", u=off.user_id)
    checks: list[str] = []
    real = passwords._verify

    def counting(stored: str, password: str) -> bool:
        checks.append(stored.split("$")[3])  # the argon2 cost parameters
        return real(stored, password)

    monkeypatch.setattr(passwords, "_verify", counting)
    attempts = [
        (user.email, "not the password"),
        ("nobody@example.test", "not the password"),
        (off.email, "correct horse battery staple"),
    ]
    replies = [await api.client.post("/auth/sign-in", json={"email": e, "password": p}) for e, p in attempts]
    assert {r.status_code for r in replies} == {401}
    assert len({r.content for r in replies}) == 1
    # One verification each, at the same cost: that is what makes the timing alike.
    assert len(checks) == 3
    assert len(set(checks)) == 1


async def _refresh(api: Api, token: str) -> int:
    return (await api.client.post("/auth/refresh", json={"refresh_token": token})).status_code


async def _me(api: Api, access: str) -> int:
    return (await api.client.get("/me", headers={"Authorization": f"Bearer {access}"})).status_code


async def _rotate(api: Api, token: str) -> dict[str, Any]:
    response = await api.client.post("/auth/refresh", json={"refresh_token": token})
    assert response.status_code == 200, response.text
    data: dict[str, Any] = response.json()
    return data


async def test_reuse_of_a_rotated_token_ends_that_family_only(api: Api, world: World) -> None:
    user = (await world.tenant()).users["member"]
    first, elsewhere = await api.sign_in(user.email), await api.sign_in(user.email)
    second = await _rotate(api, first["refresh_token"])
    assert second["refresh_token"] != first["refresh_token"]
    assert await _me(api, second["access_token"]) == 200
    # The rotated token comes back: someone has a copy.
    assert await _refresh(api, first["refresh_token"]) == 401
    assert await _refresh(api, second["refresh_token"]) == 401
    for access in (first["access_token"], second["access_token"]):
        assert await _me(api, access) == 401
    assert await _me(api, elsewhere["access_token"]) == 200
    assert await _refresh(api, elsewhere["refresh_token"]) == 200
    actions = await world.sql("SELECT action FROM audit_log WHERE actor_id = :u", u=user.user_id)
    assert [a[0] for a in actions] == ["auth.refresh_reuse"]


async def test_reuse_is_noticed_after_the_old_token_has_expired(api: Api, world: World) -> None:
    user = (await world.tenant()).users["member"]
    first = await api.sign_in(user.email)
    second = await _rotate(api, first["refresh_token"])
    await world.sql(
        "UPDATE auth_sessions SET expires_at = now() - interval '1 day' WHERE user_id = :u AND revoked_at IS NOT NULL",
        u=user.user_id,
    )
    await api.sign_in(user.email)  # signing in cleans up, and must keep the evidence
    assert await _refresh(api, first["refresh_token"]) == 401
    assert await _refresh(api, second["refresh_token"]) == 401


async def test_a_family_lasts_ninety_days_at_most(api: Api, world: World) -> None:
    user = (await world.tenant()).users["member"]
    pair = await api.sign_in(user.email)
    age = "UPDATE auth_sessions SET family_started_at = now() - make_interval(days => :d) WHERE user_id = :u"
    await world.sql(age, d=85, u=user.user_id)
    pair = await _rotate(api, pair["refresh_token"])
    days = await world.scalar(
        "SELECT extract(epoch FROM expires_at - now()) / 86400 FROM auth_sessions "
        "WHERE user_id = :u AND revoked_at IS NULL",
        u=user.user_id,
    )
    assert 4.9 < days < 5.1  # cut to the family's end, not another 14 days
    starts = await world.sql(
        "SELECT DISTINCT family_id FROM auth_sessions WHERE user_id = :u", u=user.user_id
    )
    assert len(starts) == 1
    await world.sql(age, d=91, u=user.user_id)
    assert await _refresh(api, pair["refresh_token"]) == 401


async def test_sign_out_everywhere(api: Api, world: World) -> None:
    tenant = await world.tenant()
    user, other = tenant.users["member"], tenant.users["reviewer"]
    first, second, theirs = [await api.sign_in(u.email) for u in (user, user, other)]
    headers = {"Authorization": f"Bearer {first['access_token']}"}
    assert (await api.client.post("/auth/sign-out-everywhere", headers=headers)).status_code == 204
    for pair in (first, second):
        assert await _me(api, pair["access_token"]) == 401
        assert await _refresh(api, pair["refresh_token"]) == 401
    assert await _me(api, theirs["access_token"]) == 200


async def test_changing_a_password_needs_the_old_one_and_ends_other_sessions(api: Api, world: World) -> None:
    user = (await world.tenant()).users["member"]
    here, there = await api.sign_in(user.email), await api.sign_in(user.email)
    headers = {"Authorization": f"Bearer {here['access_token']}"}
    new = "an entirely different password"
    wrong = {"current_password": "not it at all", "new_password": new}
    refused = await api.call("POST", "/auth/password", headers, wrong)
    assert (refused.status_code, refused.json()["error"]["code"]) == (422, "wrong_password")
    assert await _me(api, there["access_token"]) == 200
    short = {"current_password": PASSWORD, "new_password": "short"}
    assert (await api.call("POST", "/auth/password", headers, short)).status_code == 422

    body = {"current_password": PASSWORD, "new_password": new}
    assert (await api.call("POST", "/auth/password", headers, body)).status_code == 204
    assert await _me(api, here["access_token"]) == 200
    assert await _refresh(api, here["refresh_token"]) == 200
    assert await _me(api, there["access_token"]) == 401
    assert await _refresh(api, there["refresh_token"]) == 401
    old = await api.client.post("/auth/sign-in", json={"email": user.email, "password": PASSWORD})
    assert old.status_code == 401
    await api.sign_in(user.email, new)
    actions = await world.sql("SELECT action FROM audit_log WHERE actor_id = :u", u=user.user_id)
    assert [a[0] for a in actions] == ["auth.password_change"]


async def test_a_sign_in_that_loses_a_race_with_a_password_change_opens_nothing(
    api: Api, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    user = (await world.tenant()).users["member"]
    real = passwords.verify_password

    async def change_meanwhile(stored: str | None, password: str) -> bool:
        matched = await real(stored, password)
        await world.sql("UPDATE users SET password_hash = 'changed' WHERE user_id = :u", u=user.user_id)
        return matched

    monkeypatch.setattr("pelorant_platform.core.auth.verify_password", change_meanwhile)
    reply = await api.client.post("/auth/sign-in", json={"email": user.email, "password": PASSWORD})
    assert reply.status_code == 401
    assert await world.scalar("SELECT count(*) FROM auth_sessions WHERE user_id = :u", u=user.user_id) == 0


async def _guess(api: Api, email: str, password: str | None = None) -> httpx.Response:
    return await api.client.post(
        "/auth/sign-in", json={"email": email, "password": password or "a wrong one"}
    )


async def test_guessing_is_limited_the_same_way_with_or_without_an_account(api: Api, world: World) -> None:
    user = (await world.tenant()).users["member"]
    replies = {}
    for email in (user.email, "nobody@example.test"):
        statuses = [(await _guess(api, email)).status_code for _ in range(PER_EMAIL)]
        assert statuses == [401] * PER_EMAIL
        replies[email] = await _guess(api, email.upper())
    first, second = replies.values()
    assert first.status_code == second.status_code == 429
    assert first.content == second.content
    assert 0 < int(first.headers["Retry-After"]) <= 900
    # Even the right password waits.
    assert (await _guess(api, user.email, PASSWORD)).status_code == 429


async def test_successful_sign_ins_do_not_count(api: Api, world: World) -> None:
    user = (await world.tenant()).users["member"]
    for _ in range(PER_EMAIL + 2):
        await api.sign_in(user.email)


async def test_one_address_is_limited_across_emails(api: Api) -> None:
    statuses = await asyncio.gather(*[_guess(api, f"x{i}@example.test") for i in range(PER_ADDRESS + 5)])
    assert sorted(r.status_code for r in statuses) == [401] * PER_ADDRESS + [429] * 5


def test_the_limit_window_passes() -> None:
    now = [0.0]
    limiter = SignInLimiter(clock=lambda: now[0])
    for _ in range(PER_EMAIL):
        now[0] += 1
        limiter.take("a@example.test")
    with pytest.raises(TooManyAttempts) as caught:
        limiter.take("a@example.test")
    assert caught.value.retry_after == 891
    now[0] = 902
    limiter.take("a@example.test")


async def test_two_uses_of_one_token_at_once_give_at_most_one_session(api: Api, world: World) -> None:
    user = (await world.tenant()).users["member"]
    for _ in range(5):
        pair = await api.sign_in(user.email)
        replies = await asyncio.gather(
            *[
                api.client.post("/auth/refresh", json={"refresh_token": pair["refresh_token"]})
                for _ in range(4)
            ]
        )
        assert sorted(r.status_code for r in replies) == [200, 401, 401, 401]
        winner = next(r for r in replies if r.status_code == 200).json()
        # The others were reuse, so even the winner's new token is gone.
        assert await _refresh(api, winner["refresh_token"]) == 401


async def test_sign_out_ends_that_session_only(api: Api, world: World) -> None:
    user = (await world.tenant()).users["member"]
    first, second = await api.sign_in(user.email), await api.sign_in(user.email)
    out = await api.client.post("/auth/sign-out", json={"refresh_token": first["refresh_token"]})
    assert out.status_code == 204
    assert await _me(api, first["access_token"]) == 401
    assert await _refresh(api, first["refresh_token"]) == 401
    assert await _me(api, second["access_token"]) == 200
    assert await _refresh(api, second["refresh_token"]) == 200
    unknown = await api.client.post("/auth/sign-out", json={"refresh_token": "nothing"})
    assert unknown.status_code == 204


async def test_expired_and_deactivated_sessions_cannot_refresh(api: Api, world: World) -> None:
    user = (await world.tenant()).users["member"]
    pair = await api.sign_in(user.email)
    await world.sql("UPDATE auth_sessions SET expires_at = now() WHERE user_id = :u", u=user.user_id)
    assert await _refresh(api, pair["refresh_token"]) == 401
    pair = await api.sign_in(user.email)
    await world.sql("UPDATE users SET active = false WHERE user_id = :u", u=user.user_id)
    assert await _refresh(api, pair["refresh_token"]) == 401
    assert await _me(api, pair["access_token"]) == 401


def test_only_a_correct_eddsa_token_is_accepted(settings: Settings) -> None:
    keys = TokenKeys(settings.key("token_signing"))
    identity = Identity(uuid7(), uuid7(), uuid7())
    good = keys.issue(identity, "platform")
    assert keys.verify(good, "platform") == identity

    head, body, signature = good.split(".")
    private = keys._private
    now = int(time.time())
    base = {**claims_of(good)}

    def signed(**changes: object) -> str:
        claims = {k: v for k, v in {**base, **changes}.items() if v is not None}
        return jwt.encode({"alg": "EdDSA"}, claims, private, algorithms=["EdDSA"])

    def segment(value: object) -> str:
        return base64.urlsafe_b64encode(json.dumps(value).encode()).rstrip(b"=").decode()

    other = TokenKeys(Ed25519PrivateKey.generate().private_bytes_raw())
    bad = {
        "unsigned": f"{segment({'alg': 'none'})}.{body}.",
        "hmac": jwt.encode({"alg": "HS256"}, base, OctKey.import_key(b"k" * 32), algorithms=["HS256"]),
        "other key": other.issue(identity, "platform"),
        "tampered": f"{head}.{segment({**base, 'org': str(uuid7())})}.{signature}",
        "gateway audience": keys.issue(identity, "gateway"),
        "both audiences": signed(aud=["platform", "gateway"]),
        "expired": keys.issue(identity, "platform", now=now - 2000),
        "too long": signed(exp=now + 3600),
        "extra claim": signed(role="org_admin"),
        "other issuer": signed(iss="someone"),
        "no session": signed(sid=None),
        "no expiry": signed(exp=None),
        "bad subject": signed(sub="not-an-id"),
        "garbage": "a.b.c",
    }
    for name, token in bad.items():
        try:
            keys.verify(token, "platform")
        except Unauthorised:
            continue
        pytest.fail(f"accepted: {name}")
    assert isinstance(identity.user_id, UUID)


async def test_requests_without_a_valid_token_are_refused(api: Api) -> None:
    for headers in ({}, {"Authorization": "Bearer nonsense"}, {"Authorization": "Basic x"}):
        assert (await api.client.get("/me", headers=headers)).status_code == 401
