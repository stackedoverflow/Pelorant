"""Sign-in, tokens, refresh rotation and reuse."""

import asyncio
import base64
import json
import time
from typing import Any
from uuid import UUID, uuid7

import pytest
from assay_platform.core import passwords
from assay_platform.core.errors import Unauthorised
from assay_platform.core.settings import Settings
from assay_platform.core.tokens import Identity, TokenKeys
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from joserfc import jwt
from joserfc.jwk import OctKey

from tests.support import Api, World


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
        assert claims["iss"] == "assay"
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


async def test_rotation_and_reuse_revoke_every_session(api: Api, world: World) -> None:
    user = (await world.tenant()).users["member"]
    first, elsewhere = await api.sign_in(user.email), await api.sign_in(user.email)
    second = (await api.client.post("/auth/refresh", json={"refresh_token": first["refresh_token"]})).json()
    assert second["refresh_token"] != first["refresh_token"]
    assert await _me(api, second["access_token"]) == 200
    # The rotated token comes back: someone has a copy.
    assert await _refresh(api, first["refresh_token"]) == 401
    assert await _refresh(api, second["refresh_token"]) == 401
    assert await _refresh(api, elsewhere["refresh_token"]) == 401
    for access in (first["access_token"], second["access_token"], elsewhere["access_token"]):
        assert await _me(api, access) == 401
    actions = await world.sql("SELECT action FROM audit_log WHERE actor_id = :u", u=user.user_id)
    assert [a[0] for a in actions] == ["auth.refresh_reuse"]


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
