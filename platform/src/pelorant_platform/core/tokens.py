"""Access tokens (contracts/scope.md) and refresh tokens."""

import hashlib
import secrets
import time
import warnings
from dataclasses import dataclass
from typing import Literal
from uuid import UUID

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from joserfc import jwt
from joserfc.errors import JoseError, SecurityWarning
from joserfc.jwk import OKPKey

from .errors import Unauthorised

Audience = Literal["gateway", "platform"]
ISSUER = "pelorant"
ACCESS_SECONDS = 900
LEEWAY_SECONDS = 30
_ALGORITHMS = ["EdDSA"]
_CLAIMS = {"sub", "org", "sid", "iat", "exp", "iss", "aud"}
# RFC 9864 renames the algorithm to "Ed25519"; contracts/scope.md still says "EdDSA".
warnings.filterwarnings("ignore", message="EdDSA is deprecated", category=SecurityWarning)


@dataclass(frozen=True)
class Identity:
    """What a verified token says, and nothing more: no role, group or domain."""

    user_id: UUID
    org_id: UUID | None  # None only for platform admins, whose token has no `org`
    session_id: UUID


class TokenKeys:
    def __init__(self, seed: bytes) -> None:
        private = Ed25519PrivateKey.from_private_bytes(seed)
        self._private = OKPKey.import_key(
            private.private_bytes(
                serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
            )
        )
        self._public = OKPKey.import_key(
            private.public_key().public_bytes(
                serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo
            )
        )

    def issue(self, identity: Identity, audience: Audience, *, now: int | None = None) -> str:
        issued = int(time.time()) if now is None else now
        claims: dict[str, str | int] = {
            "sub": str(identity.user_id),
            "sid": str(identity.session_id),
            "iat": issued,
            "exp": issued + ACCESS_SECONDS,
            "iss": ISSUER,
            "aud": audience,
        }
        if identity.org_id is not None:
            claims["org"] = str(identity.org_id)
        return jwt.encode({"alg": "EdDSA"}, claims, self._private, algorithms=_ALGORITHMS)

    def verify(self, token: str, audience: Audience) -> Identity:
        try:
            claims = jwt.decode(token, self._public, algorithms=_ALGORITHMS).claims
            jwt.JWTClaimsRegistry(
                leeway=LEEWAY_SECONDS,
                sub={"essential": True},
                sid={"essential": True},
                iat={"essential": True},
                exp={"essential": True},
                iss={"essential": True, "value": ISSUER},
                aud={"essential": True, "value": audience},
            ).validate(claims)
            # A list of audiences would let one token serve both services.
            if claims["aud"] != audience or set(claims) - _CLAIMS:
                raise Unauthorised
            if not 0 < claims["exp"] - claims["iat"] <= ACCESS_SECONDS:
                raise Unauthorised
            org = claims.get("org")
            return Identity(UUID(claims["sub"]), UUID(org) if org else None, UUID(claims["sid"]))
        except (JoseError, ValueError, TypeError, KeyError, AttributeError) as error:
            raise Unauthorised from error


def new_refresh_token() -> str:
    return secrets.token_urlsafe(32)


def refresh_hash(token: str) -> str:
    # The token is 256 random bits, so a fast hash is enough; only this is stored.
    return hashlib.sha256(token.encode()).hexdigest()
