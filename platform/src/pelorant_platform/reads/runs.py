"""Evaluation runs and their reports, as stored by the runs themselves."""

import asyncio
from collections.abc import Mapping
from typing import Any, Literal
from uuid import UUID

from pelorant_evals.metrics import AnswerKey, check, in_words, parse_key
from pydantic import ValidationError
from sqlalchemy import text

from pelorant_platform.core.context import RequestContext
from pelorant_platform.core.errors import AppError, Invalid, NotFound
from pelorant_platform.core.permissions import Level, authorize

from . import shapes
from .common import QUESTION_IS_READABLE, Texts, release_numbers, release_ref

_PRIMARY = "answer.correct"
# The gate calls its first stage "offline"; the screens call it the comparison.
_STAGES: dict[str, Literal["comparison", "canary"]] = {"offline": "comparison", "canary": "canary"}
# The order of a page: what the candidate broke comes first.
_CHANGES = ("introduced", "still_failing", "fixed", "still_right", "not_compared")


class NoReport(AppError):
    status = 409
    code = "no_report"
    message = "This run has no report yet. Check back when it has made a decision or finished."


async def run_rows(ctx: RequestContext, domain_id: UUID) -> list[shapes.RunRow]:
    rows = await ctx.conn.execute(
        text(
            "SELECT r.run_id, r.kind, r.state, r.live_release, r.candidate_release, r.test_set, r.created_at, "
            "r.record, r.config, r.report->'rows' AS rows, g.record AS decision, "
            "(SELECT count(DISTINCT unit_id) FROM question_results q WHERE q.org_id = r.org_id AND q.run_id = r.run_id) AS units "
            "FROM eval_runs r LEFT JOIN LATERAL (SELECT record FROM gate_decisions g WHERE g.org_id = r.org_id "
            "AND g.run_id = r.run_id ORDER BY look DESC LIMIT 1) g ON true "
            "WHERE r.org_id = :o AND r.domain_id = :d ORDER BY r.created_at DESC, r.run_id"
        ),
        {"o": ctx.org, "d": domain_id},
    )
    numbers = await release_numbers(ctx, domain_id)
    return [_run_row(r, numbers) for r in rows.mappings()]


def _run_row(row: Mapping[Any, Any], numbers: dict[str, int]) -> shapes.RunRow:
    record, decision, config = row["record"], row["decision"] or {}, row["config"] or {}
    report_rows = row["rows"] or []
    overall: dict[str, Any] = next((r for r in report_rows if r["group"] == "all"), {})
    groups = [r for r in report_rows if r["group"] != "all" and r["change"] is not None]
    worst = min(groups, key=lambda r: r["change"], default=None)
    return shapes.RunRow(
        run_id=row["run_id"],
        kind=row["kind"],
        state=row["state"],
        live=release_ref(numbers, row["live_release"]),
        candidate=release_ref(numbers, row["candidate_release"]),
        decision=decision.get("decision"),
        stage=_STAGES.get(decision.get("stage", "")),
        test_set=row["test_set"],
        units=decision.get("units", row["units"]),
        max_units=config.get("max_units"),
        change=overall.get("change"),
        lower=overall.get("lower"),
        upper=overall.get("upper"),
        worst_group=None if worst is None else shapes.Group(label=worst["label"], change=worst["change"]),
        reasons=[shapes.Reason(**r) for r in decision.get("reasons", [])],
        started_at=record.get("started_at") or row["created_at"],
        finished_at=record.get("finished_at"),
        cost_nano=record.get("cost_nano", 0),
        data=record["data"],
    )


async def _run(ctx: RequestContext, domain_id: UUID, run_id: UUID) -> Mapping[Any, Any]:
    found = await ctx.conn.execute(
        text("SELECT report FROM eval_runs WHERE org_id = :o AND domain_id = :d AND run_id = :r"),
        {"o": ctx.org, "d": domain_id, "r": run_id},
    )
    row = found.mappings().first()
    if row is None:
        raise NotFound
    return row


async def report(ctx: RequestContext, domain_id: UUID, run_id: UUID) -> dict[str, Any]:
    found: dict[str, Any] | None = (await _run(ctx, domain_id, run_id))["report"]
    if found is None:
        raise NoReport
    return found


def _change(live: Mapping[str, Any] | None, candidate: Mapping[str, Any] | None) -> str:
    scores = [None if s is None else s["scores"].get(_PRIMARY) for s in (live, candidate)]
    if scores[0] is None or scores[1] is None:
        return "not_compared"
    before, after = scores[0] == 1, scores[1] == 1
    if before:
        return "still_right" if after else "introduced"
    return "fixed" if after else "still_failing"


async def questions(
    ctx: RequestContext,
    texts: Texts,
    domain_id: UUID,
    run_id: UUID,
    *,
    group: str,
    change: str | None,
    lost: str | None,
    cursor: str | None,
    limit: int,
) -> dict[str, Any]:
    """`report_questions` of records.schema.json. The cursor is the number of items already read."""
    await _run(ctx, domain_id, run_id)
    if cursor is not None and not (cursor.isascii() and cursor.isdigit() and len(cursor) < 9):
        raise Invalid("The cursor is the number of questions already read.")
    # Reviewers read what their groups allow; owners and admins read every document.
    every = authorize(ctx.subject, "trace.read_all", domain_id) is Level.FULL
    sql = (
        "SELECT r.question_id, r.release_role, r.scores, r.groups, r.failed, r.lost_at, r.trace_id, q.body, "
        "t.record->>'question_ref' AS question_ref, t.record->'answer'->>'text_ref' AS answer_ref, t.outcome "
        "FROM question_results r JOIN test_questions q ON q.org_id = r.org_id AND q.domain_id = :d "
        "AND q.question_id = r.question_id "
        "LEFT JOIN traces t ON t.org_id = r.org_id AND t.trace_id = r.trace_id "
        "WHERE r.org_id = :o AND r.run_id = :r" + ("" if every else f" AND {QUESTION_IS_READABLE}")
    )
    found: dict[str, dict[str, Mapping[Any, Any]]] = {}
    for row in (await ctx.conn.execute(text(sql), {"o": ctx.org, "d": domain_id, "r": run_id})).mappings():
        found.setdefault(row["question_id"], {})[row["release_role"]] = row
    compared = []
    for question_id, sides in found.items():
        moved = _change(sides.get("live"), sides.get("candidate"))
        groups = next(iter(sides.values()))["groups"]
        if (
            (group == "all" or group in groups)
            and change in (None, moved)
            and lost in (None, _lost_at(sides))
        ):
            compared.append((_CHANGES.index(moved), question_id, moved, sides))
    compared.sort(key=lambda c: c[:2])
    start = int(cursor or 0)
    page = compared[start : start + limit]
    items = await asyncio.gather(*(_question(texts, q, moved, sides) for _, q, moved, sides in page))
    total = sum(1 for c in compared if c[2] != "not_compared")
    out: dict[str, Any] = {"group": group, "total": total, "items": items}
    if start + limit < len(compared):
        out["next_cursor"] = str(start + limit)
    return out


def _lost_at(sides: Mapping[str, Mapping[Any, Any]]) -> str | None:
    """The first step that lost the evidence, as the run recorded it: the candidate's, if there is one."""
    found = sides.get("candidate") or sides.get("live")
    return None if found is None else found["lost_at"]


async def _side(
    texts: Texts, row: Mapping[Any, Any] | None, key: AnswerKey | None, question: str
) -> dict[str, Any]:
    """One release's answer: the verdict, and what the marker took the answer to be."""
    if row is None:
        return {"verdict": "not_run", "read": "", "trace_id": None, "score": None}
    score = row["scores"].get(_PRIMARY)
    trace_id = None if row["trace_id"] is None else str(row["trace_id"])
    out: dict[str, Any] = {"verdict": "failed", "read": "", "trace_id": trace_id, "score": score}
    if row["failed"] is not None:
        return out
    if row["outcome"] is not None:
        out["declined"] = row["outcome"] == "refused"
    answer = await texts.read("artifact", row["answer_ref"])
    marked = None
    if key is not None and answer is not None and row["outcome"] is not None:
        marked = check(key, row["outcome"], answer, question)
        out["read"] = ", ".join(marked.read)
    if score == 1:
        out["verdict"] = "right"
    elif score is None or (marked is not None and marked.verdict == "unclear"):
        out["verdict"] = "unclear"
    else:
        out["verdict"] = "wrong"
    return out


async def _question(
    texts: Texts, question_id: str, change: str, sides: dict[str, Mapping[Any, Any]]
) -> dict[str, Any]:
    first = next(iter(sides.values()))
    question = first["body"].get("text", "")
    try:
        key = parse_key(first["body"]["key"])
    except KeyError, ValidationError:
        key = None
    live = await _side(texts, sides.get("live"), key, question)
    candidate = await _side(texts, sides.get("candidate"), key, question)
    return {
        "question_id": question_id,
        "question": question,
        "groups": first["groups"],
        # From the key itself, so a question whose answer failed still says what was expected.
        "expected": "" if key is None else in_words(key),
        "should_refuse": key is not None and key.type == "refusal",
        "live": live,
        "candidate": candidate,
        "change": change,
        "lost_at": _lost_at(sides),
        "not_compared_because": "result_missing" if change == "not_compared" else None,
    }
