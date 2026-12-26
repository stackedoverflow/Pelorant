"""What a release would pin, and its three IDs (contracts/canonical-json.md, releases.md)."""

import hashlib
import json
import os
import unicodedata
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from uuid import UUID

import rfc8785
from sqlalchemy.ext.asyncio import AsyncConnection

from pelorant_platform.core import config
from pelorant_platform.core.errors import Conflict, Invalid
from pelorant_platform.core.settings import REPO_ROOT
from pelorant_platform.ingest import chunk
from pelorant_platform.ingest.db import ALIVE, Record, run
from pelorant_platform.ingest.models import Connection
from pelorant_platform.parse.text import PARSER_NAME, PARSER_SETTINGS, PARSER_VERSION

from .schemas import Origin

PROMPT_ID = "answer.v1"
NO_THRESHOLD = -100_000_000
SPARSE = {"name": "bm25", "k1_milli": 1200, "b_milli": 750, "language": "english"}
_INDEX_KEYS = ("documents", "parser", "chunker", "embedding", "sparse")

# One state for a version, from whether it is parsed and what its job is doing.
VERSION_STATE = (
    "CASE WHEN p.version IS NOT NULL THEN 'ready' WHEN j.state = 'failed' THEN 'failed' "
    "WHEN j.state = 'running' THEN 'parsing' ELSE 'waiting' END"
)
VERSION_JOINS = (
    "LEFT JOIN parsed_versions p ON p.org_id = v.org_id AND p.document_id = v.document_id "
    "AND p.version = v.version AND p.parser = :parser "
    "LEFT JOIN jobs j ON j.org_id = v.org_id AND j.dedupe_key = "
    "'parse:' || v.document_id || ':' || encode(sha256(convert_to(v.version, 'UTF8')), 'hex')"
)


def prompt_body() -> str:
    folder = Path(os.environ.get("PELORANT_PROMPTS_DIR", REPO_ROOT / "prompts"))
    return (folder / f"{PROMPT_ID}.md").read_text(encoding="utf-8")


def _nfc(value: Record) -> Record:
    if isinstance(value, str):
        return unicodedata.normalize("NFC", value)
    if isinstance(value, list):
        return [_nfc(v) for v in value]
    if isinstance(value, dict):
        return {_nfc(k): _nfc(v) for k, v in value.items()}
    if isinstance(value, float):
        raise ValueError("a manifest holds whole numbers only")
    return value


def digest(value: object) -> str:
    return hashlib.sha256(rfc8785.dumps(_nfc(value))).hexdigest()


@dataclass(frozen=True)
class Ids:
    release_id: str
    config_id: str
    index_id: str


def ids(manifest: dict[str, Any]) -> Ids:
    return Ids(
        digest(manifest),
        digest({k: v for k, v in manifest.items() if k != "documents"}),
        digest({k: manifest[k] for k in _INDEX_KEYS}),
    )


@dataclass(frozen=True)
class Setting:
    default: int | str
    low: int = 0
    high: int = 0
    choices: tuple[str, ...] = ()
    config_key: str | None = None


SETTINGS: dict[str, Setting] = {
    "chunker.max_tokens": Setting(chunk.MAX_TOKENS, 100, 2_000),
    # The model layer reranks at most 200 passages at once: both lists together.
    "index_settings.dense_limit": Setting(40, 1, 100, config_key="retrieval.rerank_passages_in"),
    "index_settings.keyword_limit": Setting(40, 1, 100, config_key="retrieval.rerank_passages_in"),
    "index_settings.hnsw_ef": Setting(128, 16, 1_024),
    "fusion.k": Setting(60, 1, 1_000, config_key="retrieval.fusion_k"),
    "fusion.dense_weight_bp": Setting(10_000, 0, 10_000, config_key="retrieval.dense_weight_bp"),
    "fusion.keyword_weight_bp": Setting(10_000, 0, 10_000, config_key="retrieval.keyword_weight_bp"),
    "reranker.candidates": Setting(30, 5, 200),
    "reranker.keep": Setting(8, 1, 100, config_key="retrieval.rerank_passages_out"),
    "reranker.degraded_policy": Setting(
        "refuse", choices=("answer", "refuse"), config_key="answer.degraded_policy"
    ),
    "refusal_threshold": Setting(
        NO_THRESHOLD, NO_THRESHOLD, 100_000_000, config_key="answer.refusal_threshold_micro"
    ),
    "token_budget": Setting(4_000, 100, 100_000, config_key="retrieval.context_token_budget"),
    "generation.max_output_tokens": Setting(400, 50, 1_000),
    "generation.reasoning": Setting("none", choices=("none", "low", "medium", "high")),
}


async def settings(
    conn: AsyncConnection, org_id: UUID, domain_id: UUID, changes: dict[str, object]
) -> dict[str, tuple[int | str, Origin]]:
    """Each setting's value and where it came from. `changes` apply to this release only."""
    if unknown := set(changes) - set(SETTINGS):
        raise Invalid(f"These settings can't be changed: {', '.join(sorted(unknown))}.")
    resolved = {r.key: r for r in await config.resolve(conn, org_id, domain_id)}
    platform = {r.key for r in await run(conn, "SELECT key FROM config_values WHERE org_id IS NULL")}
    out: dict[str, tuple[int | str, Origin]] = {}
    for path, spec in SETTINGS.items():
        value: int | str = spec.default
        origin: Origin = "built_in"
        found = resolved.get(spec.config_key or "")
        # A platform value with no stored row is the built-in default.
        if found and found.value is not None and (found.origin != "platform" or found.key in platform):
            assert isinstance(found.value, int | str)  # noqa: S101 (config.Key allows nothing else here)
            value, origin = found.value, found.origin or "built_in"
            if isinstance(value, int):
                value = min(max(value, spec.low), spec.high)
        if path in changes:
            wanted = changes[path]
            chosen = spec.choices and isinstance(wanted, str) and wanted in spec.choices
            numbered = not spec.choices and type(wanted) is int and spec.low <= wanted <= spec.high
            if not (chosen or numbered):
                allowed = ", ".join(spec.choices) or f"{spec.low} to {spec.high}"
                raise Invalid(f"{path} takes {allowed}.")
            assert isinstance(wanted, int | str)  # noqa: S101 (checked just above)
            value, origin = wanted, "domain"
        out[path] = (value, origin)
    # Built in, what to do without a score follows whether the score decides anything: answer
    # while no line is tuned, refuse once one is. A value somebody set stands.
    if out["reranker.degraded_policy"][1] == "built_in":
        untuned = out["refusal_threshold"][0] == NO_THRESHOLD
        out["reranker.degraded_policy"] = ("answer" if untuned else "refuse", "built_in")
    return out


@dataclass
class Draft:
    manifest: dict[str, Any]
    settings: dict[str, tuple[int | str, Origin]]
    not_ready: list[dict[str, Any]]
    lost_text: bool
    used: dict[str, Connection]


async def draft(
    conn: AsyncConnection,
    org_id: UUID,
    domain_id: UUID,
    connections: dict[str, Connection],
    changes: dict[str, object],
) -> Draft:
    """The manifest a release made now would have: every version that isn't deleted."""
    missing = [job for job in ("answer", "embed", "rerank") if job not in connections]
    if missing:
        raise Conflict(
            f"No model is set for: {', '.join(missing)}. Ask whoever runs Pelorant to set one.",
            code="not_configured",
        )
    chosen = await settings(conn, org_id, domain_id, changes)
    rows = await run(
        conn,
        "SELECT d.document_id, d.title, v.version, v.content_sha256, "  # noqa: S608
        f"{VERSION_STATE} AS state, coalesce(p.problems, '[]') @> '[{{\"code\":\"text_lost_in_chunks\"}}]' AS lost "
        f"FROM documents d JOIN document_versions v ON v.org_id = d.org_id AND v.document_id = d.document_id "
        f"{VERSION_JOINS} WHERE d.domain_id = :dm AND d.deleted_at IS NULL AND {ALIVE} "
        'ORDER BY d.document_id, v.version COLLATE "C"',
        dm=domain_id,
        parser=f"{PARSER_NAME}:{PARSER_VERSION}",
    )
    not_ready = {
        r.document_id: {"document_id": r.document_id, "title": r.title, "state": r.state}
        for r in rows
        if r.state != "ready"
    }
    answer, embed, rerank = connections["answer"], connections["embed"], connections["rerank"]
    body = prompt_body()

    def part(prefix: str) -> dict[str, int | str]:
        return {k.removeprefix(prefix): v for k, (v, _) in chosen.items() if k.startswith(prefix)}

    manifest: dict[str, Any] = {
        "schema_version": 1,
        "documents": [
            {"document_id": str(r.document_id), "version": r.version, "content_sha256": r.content_sha256}
            for r in rows
            if r.state == "ready"
        ],
        "parser": {"name": PARSER_NAME, "version": PARSER_VERSION, "settings": PARSER_SETTINGS},
        "chunker": {
            "name": chunk.NAME,
            "version": chunk.VERSION,
            "max_tokens": chosen["chunker.max_tokens"][0],
            "overlap_tokens": 0,
        },
        "embedding": {
            "provider": embed.provider,
            "model": embed.model,
            "revision": embed.revision,
            "dimensions": embed.dimensions,
        },
        "sparse": dict(SPARSE),
        "index_settings": part("index_settings."),
        "fusion": part("fusion."),
        "reranker": {
            "provider": rerank.provider,
            "model": rerank.model,
            "revision": rerank.revision,
            **part("reranker."),
        },
        "prompt": {"prompt_id": PROMPT_ID, "sha256": hashlib.sha256(body.encode()).hexdigest()},
        "generation": {
            "provider": answer.provider,
            "model": answer.model,
            "revision": answer.revision,
            **part("generation."),
        },
        "refusal_threshold": chosen["refusal_threshold"][0],
        "token_budget": chosen["token_budget"][0],
    }
    return Draft(manifest, chosen, list(not_ready.values()), any(r.lost for r in rows), connections)


def flatten(manifest: dict[str, Any], prefix: str = "") -> dict[str, str]:
    """Every setting as `path -> text`; documents are compared on their own."""
    out: dict[str, str] = {}
    for key, value in manifest.items():
        if key == "documents" and not prefix:
            continue
        if isinstance(value, dict):
            out |= flatten(value, f"{prefix}{key}.")
        else:
            out[f"{prefix}{key}"] = value if isinstance(value, str) else json.dumps(value)
    return out
