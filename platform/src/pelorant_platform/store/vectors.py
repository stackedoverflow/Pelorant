"""The only code in the platform that touches Qdrant (contracts/scope.md).

The client is private. Every operation takes a `Tenant` and is limited to it: nothing here can
read, change or delete another tenant's points, and nothing fetches a point by ID.
"""

import datetime
import hashlib
import os
from collections.abc import Sequence
from dataclasses import dataclass
from uuid import UUID, uuid5

from qdrant_client import AsyncQdrantClient, models
from qdrant_client.http.exceptions import UnexpectedResponse

_NAMESPACE = UUID("6f1d6f3e-6a55-5c38-9a35-1f0f3a1c7d21")
_EPOCH = datetime.date(1970, 1, 1)


@dataclass(frozen=True)
class Tenant:
    """One organisation's domain. Built from a verified request or a claimed job, never from input."""

    org_id: UUID
    domain_id: UUID

    @property
    def key(self) -> str:
        return f"{self.org_id}:{self.domain_id}"


@dataclass(frozen=True)
class Point:
    chunk_id: str
    document_id: UUID
    version: str
    access: Sequence[UUID]
    effective_from: datetime.date
    effective_to: datetime.date | None
    dense: list[float]
    text: str  # for the built-in keyword index; never stored in the payload


@dataclass(frozen=True)
class Keyword:
    k1_milli: int
    b_milli: int
    language: str


def collection_name(provider: str, model: str, dimensions: int) -> str:
    return "chunks_" + hashlib.sha256(f"{provider}/{model}/{dimensions}".encode()).hexdigest()[:12]


def point_id(index_id: str, chunk_id: str) -> str:
    return str(uuid5(_NAMESPACE, f"{index_id}:{chunk_id}"))


def _match(key: str, value: str) -> models.FieldCondition:
    return models.FieldCondition(key=key, match=models.MatchValue(value=value))


def _filter(
    tenant: Tenant, index_id: str | None = None, document_id: UUID | None = None, version: str | None = None
) -> models.Filter:
    wanted = {"tenant": tenant.key, "index_id": index_id, "version": version}
    wanted["document_id"] = None if document_id is None else str(document_id)
    return models.Filter(must=[_match(k, v) for k, v in wanted.items() if v is not None])


class Vectors:
    def __init__(self, url: str, key: str) -> None:
        # cloud_inference sends keyword text to Qdrant's own BM25, as the gateway does with questions.
        self._client = AsyncQdrantClient(
            url=url, api_key=key, cloud_inference=True, check_compatibility=False, timeout=60
        )

    @classmethod
    def from_env(cls, key: str) -> Vectors:
        return cls(os.environ.get("PELORANT_QDRANT_URL", "http://127.0.0.1:56333"), key)

    async def close(self) -> None:
        await self._client.close()

    async def ensure_collection(self, tenant: Tenant, name: str, dimensions: int) -> None:
        """One collection per embedding model, shared by tenants and filtered by the `tenant` field."""
        if not await self._client.collection_exists(name):
            try:
                await self._client.create_collection(
                    name,
                    vectors_config={
                        "dense": models.VectorParams(size=dimensions, distance=models.Distance.COSINE)
                    },
                    sparse_vectors_config={
                        "keyword": models.SparseVectorParams(modifier=models.Modifier.IDF)
                    },
                )
            except UnexpectedResponse as error:
                if error.status_code != 409:  # another worker made it first
                    raise
        keyword = models.PayloadSchemaType.KEYWORD
        await self._client.create_payload_index(
            name, "tenant", models.KeywordIndexParams(type=models.KeywordIndexType.KEYWORD, is_tenant=True)
        )
        for field in ("org_id", "domain_id", "index_id", "document_id", "version", "chunk_id", "access"):
            await self._client.create_payload_index(name, field, keyword)
        for field in ("effective_from", "effective_to"):
            await self._client.create_payload_index(name, field, models.PayloadSchemaType.INTEGER)

    async def upsert(
        self, tenant: Tenant, collection: str, index_id: str, keyword: Keyword, points: list[Point]
    ) -> None:
        options = {"k": keyword.k1_milli / 1000, "b": keyword.b_milli / 1000, "language": keyword.language}
        structs = []
        for p in points:
            payload: dict[str, object] = {
                "tenant": tenant.key,
                "org_id": str(tenant.org_id),
                "domain_id": str(tenant.domain_id),
                "index_id": index_id,
                "document_id": str(p.document_id),
                "version": p.version,
                "chunk_id": p.chunk_id,
                "access": [str(g) for g in p.access],
                "effective_from": (p.effective_from - _EPOCH).days,
            }
            if p.effective_to is not None:
                payload["effective_to"] = (p.effective_to - _EPOCH).days
            sparse = models.Document(text=p.text, model="qdrant/bm25", options=options)
            structs.append(
                models.PointStruct(
                    id=point_id(index_id, p.chunk_id),
                    payload=payload,
                    vector={"dense": p.dense, "keyword": sparse},
                )
            )
        if structs:
            await self._client.upsert(collection, structs, wait=True)

    async def count(
        self,
        tenant: Tenant,
        collection: str,
        *,
        index_id: str | None = None,
        document_id: UUID | None = None,
        version: str | None = None,
    ) -> int:
        if not await self._client.collection_exists(collection):
            return 0
        where = _filter(tenant, index_id, document_id, version)
        return (await self._client.count(collection, count_filter=where, exact=True)).count

    async def delete_document(
        self, tenant: Tenant, collection: str, document_id: UUID, version: str | None = None
    ) -> None:
        if await self._client.collection_exists(collection):
            where = models.FilterSelector(filter=_filter(tenant, document_id=document_id, version=version))
            await self._client.delete(collection, where, wait=True)

    async def set_access(
        self, tenant: Tenant, collection: str, document_id: UUID, groups: Sequence[UUID]
    ) -> None:
        if await self._client.collection_exists(collection):
            await self._client.set_payload(
                collection,
                {"access": [str(g) for g in groups]},
                points=_filter(tenant, document_id=document_id),
                wait=True,
            )
