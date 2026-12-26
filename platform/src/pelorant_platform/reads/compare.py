"""Two answers stage by stage, and the first place they went different ways (SPEC 4.10)."""

import json
from collections.abc import Callable
from typing import Any
from uuid import UUID

from sqlalchemy import text

from pelorant_platform.core.context import RequestContext
from pelorant_platform.core.errors import NotFound

from . import shapes
from .answers import answer_rows, stored_rows
from .common import Texts
from .trace import _titles, stored
from .why import score, stage_name

Record = dict[str, Any]
STAGES = (
    "auth", "scope", "release", "access_filter", "embed", "dense", "keyword",
    "fusion", "rerank", "pack", "refusal", "generate", "citations",
)  # fmt: skip


def _stage(record: Record, name: str) -> Record | None:
    return next((s for s in record["stages"] if s["name"] == name), None)


def _status(record: Record, name: str) -> str:
    found = _stage(record, name)
    return "missing" if found is None else str(found["status"])


def _by_chunk(record: Record, *fields: str) -> dict[str, tuple[Any, ...]]:
    """These fields of every passage that has a value in at least one of them."""
    found = {p["chunk_id"]: tuple(p[f] for f in fields) for p in record["passages"]}
    return {chunk: values for chunk, values in found.items() if any(v is not None for v in values)}


def _only(a: dict[str, Any], b: dict[str, Any]) -> str:
    return f"{len(a.keys() - b.keys())} only in the first, {len(b.keys() - a.keys())} only in the second"


def _question(a: Record, b: Record) -> str | None:
    refs = (a["question_ref"], b["question_ref"])
    if "" in refs:
        return "One question's text is no longer stored, so it can't be said whether they were the same."
    return None if refs[0] == refs[1] else "They are answers to different questions."


def _date(a: Record, b: Record) -> str | None:
    if a["as_of"] == b["as_of"]:
        return None
    return f"They were asked as of different dates: {a['as_of']} and {b['as_of']}."


def _release(a: Record, b: Record, names: Callable[[str], str]) -> str | None:
    first, second = a["used"]["release_id"], b["used"]["release_id"]
    if first == second:
        return None
    return f"Different releases answered: {names(first)} and {names(second)}."


def _access(a: Record, b: Record) -> str | None:
    if a["access"]["access_hash"] != b["access"]["access_hash"]:
        return "The access in force was different: the two were not asked with the same groups."
    if a["access"]["tombstone_version"] != b["access"]["tombstone_version"]:
        return "A document was deleted or its access changed between the two."
    blocked = [{p["chunk_id"] for p in r["passages"] if p["fate"] == "access_blocked"} for r in (a, b)]
    if blocked[0] != blocked[1]:
        return "The second access check blocked different passages."
    return None


def _search(a: Record, b: Record) -> str | None:
    for name in ("embed", "dense", "keyword", "fusion"):
        if _status(a, name) != _status(b, name):
            return f"{stage_name(name)} was {_status(a, name)} in the first and {_status(b, name)} in the second."
    ranks = [_by_chunk(r, "dense_rank", "keyword_rank", "fused_rank") for r in (a, b)]
    if ranks[0].keys() != ranks[1].keys():
        return f"Search found different passages: {_only(*ranks)}."
    if ranks[0] != ranks[1]:
        return "Search found the same passages but ranked them differently."
    return None


def _reranking(a: Record, b: Record) -> str | None:
    if _status(a, "rerank") != _status(b, "rerank"):
        return f"Reranking was {_status(a, 'rerank')} in the first and {_status(b, 'rerank')} in the second."
    if _by_chunk(a, "rerank_rank", "rerank_score") != _by_chunk(b, "rerank_rank", "rerank_score"):
        return "Reranking scored or ordered the passages differently."
    return None


def _packing(a: Record, b: Record) -> str | None:
    packed = [_by_chunk(r, "prompt_position") for r in (a, b)]
    if packed[0].keys() != packed[1].keys():
        return f"Different passages reached the prompt: {_only(*packed)}."
    if packed[0] != packed[1]:
        return "The same passages reached the prompt in a different order."
    return None


def _refusal(a: Record, b: Record) -> str | None:
    def decided(record: Record) -> tuple[Any, ...] | None:
        found = next((d for d in record["decisions"] if d["code"] == "answer_or_refuse"), None)
        return None if found is None else (found["result"], found.get("value"), found.get("line"))

    first, second = decided(a), decided(b)
    if first == second:
        return None

    def say(made: tuple[Any, ...] | None) -> str:
        if made is None:
            return "was not reached"
        result, value, line = made
        reached = "" if value is None else f" with a score of {score(value)}"
        needed = "" if line is None else f" against {score(line)}"
        return f"said {result}{reached}{needed}"

    return f"The refusal check {say(first)} in the first and {say(second)} in the second."


def _answer(a: Record, b: Record) -> str | None:
    if a["outcome"] != b["outcome"]:
        return f"The outcomes differ: {a['outcome']} and {b['outcome']}."
    refs = [r["answer"] and r["answer"]["text_ref"] for r in (a, b)]
    if refs[0] == refs[1]:
        return None
    if "" in refs:
        return "One answer's text is no longer stored, so the two can't be compared."
    return "Everything before it was the same, and the model wrote a different answer."


def first_difference(a: Record, b: Record, names: Callable[[str], str]) -> shapes.FirstDifference | None:
    checks: tuple[tuple[str, Callable[[], str | None]], ...] = (
        ("question", lambda: _question(a, b)),
        ("date", lambda: _date(a, b)),
        ("release", lambda: _release(a, b, names)),
        ("access", lambda: _access(a, b)),
        ("search", lambda: _search(a, b)),
        ("reranking", lambda: _reranking(a, b)),
        ("packing", lambda: _packing(a, b)),
        ("refusal check", lambda: _refusal(a, b)),
        ("answer", lambda: _answer(a, b)),
    )
    for stage, found in checks:
        if sentence := found():
            return shapes.FirstDifference(stage=stage, sentence=sentence)
    return None


def _stage_pair(a: Record, b: Record, name: str) -> shapes.StagePair:
    def did(record: Record) -> tuple[Any, ...]:
        found = _stage(record, name) or {}
        kept = tuple(
            found.get(k) for k in ("status", "in_count", "out_count", "dropped", "skip_reason", "error_code")
        )
        written = record["answer"] and record["answer"]["text_ref"] if name == "generate" else None
        return (*kept, written)

    first, second = _stage(a, name), _stage(b, name)
    return shapes.StagePair(
        stage=name,
        a=_status(a, name),
        b=_status(b, name),
        same=did(a) == did(b),
        a_us=None if first is None else first["duration_us"],
        b_us=None if second is None else second["duration_us"],
    )


def _journey(passage: Record | None) -> shapes.Journey | None:
    if passage is None:
        return None
    return shapes.Journey(
        dense=passage["dense_rank"],
        keyword=passage["keyword_rank"],
        fused=passage["fused_rank"],
        reranked=passage["rerank_rank"],
        prompt=passage["prompt_position"],
        fate=passage["fate"],
    )


def _passage_pairs(a: Record, b: Record, titles: dict[str, str]) -> list[shapes.PassagePair]:
    sides = [{p["chunk_id"]: p for p in r["passages"]} for r in (a, b)]

    def best(chunk_id: str) -> tuple[int, int, str]:
        found = [s[chunk_id] for s in sides if chunk_id in s]
        place = min((p["prompt_position"] for p in found if p["prompt_position"]), default=1_000_000)
        fused = min((p["fused_rank"] for p in found if p["fused_rank"]), default=1_000_000)
        return place, fused, chunk_id

    out = []
    for chunk_id in sorted(sides[0].keys() | sides[1].keys(), key=best):
        first, second = sides[0].get(chunk_id), sides[1].get(chunk_id)
        document = (first or second or {}).get("document_id", "")
        out.append(
            shapes.PassagePair(
                chunk_id=chunk_id, title=titles.get(document), a=_journey(first), b=_journey(second)
            )
        )
    return out


def _flat(value: object, path: str = "") -> dict[str, str]:
    if isinstance(value, dict):
        return {
            k: v
            for name, inner in value.items()
            for k, v in _flat(inner, f"{path}.{name}".lstrip(".")).items()
        }
    return {path: value if isinstance(value, str) else json.dumps(value)}


async def _settings(
    ctx: RequestContext, domain_id: UUID, a: Record, b: Record, titles: dict[str, str]
) -> list[shapes.Change]:
    """What was configured differently: the two manifests, and what the record saw at run time."""
    ids = [r["used"]["release_id"] for r in (a, b)]
    rows = await ctx.conn.execute(
        text(
            "SELECT release_id, manifest FROM releases WHERE org_id = :o AND domain_id = :d AND release_id = ANY(:ids)"
        ),
        {"o": ctx.org, "d": domain_id, "ids": ids},
    )
    manifests = {r.release_id: r.manifest for r in rows}
    changes = []
    if all(i in manifests for i in ids):
        flat = [_flat({k: v for k, v in manifests[i].items() if k != "documents"}) for i in ids]
        for path in sorted(flat[0].keys() | flat[1].keys()):
            if flat[0].get(path) != flat[1].get(path):
                changes.append(shapes.Change(path=path, before=flat[0].get(path), after=flat[1].get(path)))
        held = [{d["document_id"]: d["version"] for d in manifests[i]["documents"]} for i in ids]
        differ = sorted(k for k in held[0].keys() | held[1].keys() if held[0].get(k) != held[1].get(k))
        found = await ctx.conn.execute(
            text("SELECT document_id, title FROM documents WHERE org_id = :o AND document_id = ANY(:ids)"),
            {"o": ctx.org, "ids": [UUID(k) for k in differ]},
        )
        titles = titles | {str(r.document_id): r.title for r in found}
        for document in differ:
            # A document this reader can't open is not named at all.
            if not titles.get(document):
                continue
            version = held[1].get(document) or held[0][document]
            changes.append(
                shapes.Change(
                    path="documents",
                    before=held[0].get(document),
                    after=held[1].get(document),
                    document=shapes.ChangedDocument(
                        document_id=UUID(document), title=titles[document], version=version
                    ),
                )
            )
    for field in ("model_reported", "code_version"):
        first, second = a["used"][field], b["used"][field]
        if first != second:
            changes.append(shapes.Change(path=f"used.{field}", before=first, after=second))
    return changes


async def _keep(ctx: RequestContext, domain_id: UUID, record: Record) -> int | None:
    found: int | None = (
        await ctx.conn.execute(
            text(
                "SELECT (manifest->'reranker'->>'keep')::int FROM releases "
                "WHERE org_id = :o AND domain_id = :d AND release_id = :r"
            ),
            {"o": ctx.org, "d": domain_id, "r": record["used"]["release_id"]},
        )
    ).scalar()
    return found


async def compare(
    ctx: RequestContext, texts: Texts, domain_id: UUID, trace_id: UUID, other: UUID
) -> shapes.TraceComparison:
    a = (await stored(ctx, domain_id, trace_id))["record"]
    b = (await stored(ctx, domain_id, other))["record"]
    rows = await answer_rows(ctx, domain_id, await stored_rows(ctx, domain_id, [trace_id, other]), texts)
    by_id = {r.trace_id: r for r in rows}
    if trace_id not in by_id or other not in by_id:
        raise NotFound
    numbers = {r.release.release_id: r.release.number for r in rows if r.release}

    def name(release_id: str) -> str:
        return f"release {numbers[release_id]}" if release_id in numbers else f"release {release_id[:8]}"

    titles = await _titles(ctx, [a, b])
    return shapes.TraceComparison(
        a=by_id[trace_id],
        b=by_id[other],
        same_question=a["question_ref"] == b["question_ref"] != "",
        first_difference=first_difference(a, b, name),
        stages=[_stage_pair(a, b, s) for s in STAGES if _stage(a, s) or _stage(b, s)],
        passages=_passage_pairs(a, b, titles),
        settings=await _settings(ctx, domain_id, a, b, titles),
        keep=shapes.Kept(a=await _keep(ctx, domain_id, a), b=await _keep(ctx, domain_id, b)),
    )
