"""Calls to the model layer (contracts/model-layer.md). Callers name a job, never a provider."""

import os
from dataclasses import dataclass
from typing import Any
from uuid import UUID, uuid7

import httpx

from assay_platform.core.settings import Settings

DEADLINE_MS = 120_000


class ModelFailed(Exception):
    """`code` is the model layer's own error code."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


@dataclass(frozen=True)
class Connection:
    provider: str
    model: str
    revision: str
    dimensions: int | None
    pinned: bool
    hosted: bool
    input_price_nano: int

    @property
    def embedding_key(self) -> str:
        return f"{self.provider}/{self.model}/{self.revision}/{self.dimensions}"


def _connection(found: dict[str, Any]) -> Connection:
    model, at, revision = str(found["model"]).partition("@")
    # A pinned model without a revision in its name is identified by the name alone.
    if not at:
        revision = "pinned" if found["pinned"] else "unpinned"
    price = found.get("price") or {}
    return Connection(
        found["provider"],
        model,
        revision,
        found.get("dimensions"),
        found["pinned"],
        found["hosted"],
        int(price.get("input", 0)),
    )


class ModelLayer:
    def __init__(self, url: str, token: str) -> None:
        self.url = url
        self._headers = {"Authorization": f"Bearer {token}"}

    @classmethod
    def from_env(cls, settings: Settings) -> ModelLayer:
        return cls(
            os.environ.get("ASSAY_MODELS_URL", "http://127.0.0.1:58090"), settings.secret("models_token")
        )

    async def _call(self, method: str, path: str, body: object = None) -> dict[str, Any]:
        try:
            async with httpx.AsyncClient(base_url=self.url, timeout=DEADLINE_MS / 1000 + 5) as client:
                response = await client.request(method, path, json=body, headers=self._headers)
            data: dict[str, Any] = response.json()
        except (httpx.HTTPError, ValueError) as error:
            raise ModelFailed("models_unreachable") from error
        if response.status_code != 200:
            raise ModelFailed(str(data.get("error", {}).get("code", "provider_error")))
        return data

    async def connections(self) -> dict[str, Connection]:
        """What answers each job now: `answer`, `embed`, `rerank` and the others that are set."""
        data = await self._call("GET", "/v1/connections")
        return {job: _connection(data["connections"][name]) for job, name in data["jobs"].items()}

    async def embed(
        self, texts: list[str], *, expected: Connection, org_id: UUID, local_only: bool
    ) -> list[list[float]]:
        body: dict[str, object] = {
            "request_id": str(uuid7()),
            "purpose": "live",
            "org_id": str(org_id),
            "local_only": local_only,
            "deadline_ms": DEADLINE_MS,
            "texts": texts,
            "kind": "document",
        }
        if expected.input_price_nano:
            body["budget"] = "embeddings"
        data = await self._call("POST", "/v1/embed", body)
        call = data["call"]
        if (call["provider"], call["model"].partition("@")[0]) != (expected.provider, expected.model):
            raise ModelFailed("embedding_model_changed")
        vectors: list[list[float]] = data["vectors"]
        if len(vectors) != len(texts) or any(len(v) != expected.dimensions for v in vectors):
            raise ModelFailed("bad_vectors")
        return vectors
