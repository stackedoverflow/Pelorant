"""Gathers one run's stored results and traces; the sums are `pelorant_evals.metrics.refusal_line`.

A reader who can't open every document is given what the run's questions endpoint gives them:
only the questions whose sources they may open, and whose answer's trace they may read. All the
numbers are worked out from those alone, so none of them can tell of a hidden question.
"""

import asyncio
import json
from collections.abc import Mapping
from dataclasses import asdict
from typing import Any, Literal
from uuid import UUID

from pelorant_evals.metrics.refusal_line import Question, RefusalLine, question, refusal_line
from pydantic import BaseModel
from sqlalchemy import text

from pelorant_platform.core.context import RequestContext
from pelorant_platform.core.errors import AppError, NotFound
from pelorant_platform.core.permissions import Level, authorize

from . import shapes
from .common import QUESTION_IS_READABLE, Texts, release_numbers, release_ref

# What a release without a tuned line holds (releases.md): it never refuses on score.
_NO_LINE = -100_000_000
_PRIMARY = "answer.correct"


class NotForTuning(AppError):
    status = 409
    code = "not_for_tuning"
    message = (
        "A refusal line is chosen from a finished run of one release on the dev set. "
        "Start such a run, or open one."
    )


class QuestionsUnreadable(AppError):
    status = 409
    code = "questions_unreadable"
    message = "This run's copy of its questions can't be read, so it can't be used. Start a new run."


class RefusalCounts(BaseModel):
    line: int | None
    right: int
    wrong_shown: int
    wrongly_refused: int
    failed: int


class RefusalSuggestion(BaseModel):
    line: int
    counts: RefusalCounts
    gain: float
    lower: float
    upper: float
    clear: bool


class RefusalPoint(BaseModel):
    question_id: str
    trace_id: UUID
    score: int
    should_refuse: bool
    right: bool


class RefusalReply(BaseModel):
    """`RefusalLine` of api.d.ts."""

    run_id: UUID
    release: shapes.ReleaseRef
    data: Literal["measured", "fixture"]
    questions: int
    out_of_reach: int
    without_score: int
    line_now: int | None
    lowest_line: int | None
    now: RefusalCounts
    lines: list[RefusalCounts]
    suggested: RefusalSuggestion | None
    points: list[RefusalPoint]


async def read(ctx: RequestContext, texts: Texts, domain_id: UUID, run_id: UUID) -> RefusalReply:
    values = {"o": ctx.org, "d": domain_id, "r": run_id}
    run = (
        await ctx.conn.execute(
            text(
                "SELECT kind, state, test_set, test_set_version, live_release, record, config FROM eval_runs "
                "WHERE org_id = :o AND domain_id = :d AND run_id = :r"
            ),
            values,
        )
    ).first()
    if run is None:
        raise NotFound
    if (run.kind, run.state, run.test_set) != ("single", "complete", "dev"):
        raise NotForTuning

    numbers = await release_numbers(ctx, domain_id)
    release = release_ref(numbers, run.live_release)
    if release is None:
        raise NotFound
    threshold = (
        await ctx.conn.execute(
            text(
                "SELECT (manifest->>'refusal_threshold')::bigint FROM releases "
                "WHERE org_id = :o AND domain_id = :d AND release_id = :id"
            ),
            {**values, "id": run.live_release},
        )
    ).scalar_one()
    line_now = None if threshold == _NO_LINE else threshold

    # The questions as the run asked them, not as they have been edited since.
    snapshot = await texts.read("artifact", run.test_set_version)
    if snapshot is None:
        raise QuestionsUnreadable
    should_refuse = {b["question_id"]: b["key"]["type"] == "refusal" for b in json.loads(snapshot)}

    everything = authorize(ctx.subject, "trace.read_all", domain_id) is Level.FULL
    # Both pieces are fixed text; every value is bound.
    readable = (
        ""
        if everything
        else " AND EXISTS (SELECT 1 FROM test_questions q WHERE q.org_id = r.org_id AND q.domain_id = :d "  # noqa: S608
        f"AND q.question_id = r.question_id AND {QUESTION_IS_READABLE})"
    )
    rows = await ctx.conn.execute(
        # The join is inner: a trace row security hides takes its question with it, rather than
        # leaving one that looks as if it had no score.
        text(
            "SELECT r.question_id, r.unit_id, r.failed, r.scores, t.trace_id, t.outcome, t.best_score "
            "FROM question_results r JOIN traces t ON t.org_id = r.org_id AND t.trace_id = r.trace_id "
            "WHERE r.org_id = :o AND r.run_id = :r AND r.release_role = 'live'" + readable
        ),
        values,
    )
    found = rows.mappings().all()
    asked = (
        await ctx.conn.execute(
            text(
                "SELECT count(*) FROM question_results "
                "WHERE org_id = :o AND run_id = :r AND release_role = 'live'"
            ),
            values,
        )
    ).scalar_one()
    seed = run.config["seed"]

    def work_out() -> tuple[RefusalLine, list[RefusalPoint]]:
        made = [_question(row, should_refuse[row["question_id"]]) for row in found]
        points = [
            RefusalPoint(
                question_id=q.question_id,
                trace_id=row["trace_id"],
                score=q.score,
                should_refuse=should_refuse[q.question_id],
                right=q.kept == "right",
            )
            for q, row in sorted(zip(made, found, strict=True), key=lambda p: p[0].question_id)
            if q.score is not None
        ]
        return refusal_line(made, line_now, seed), points

    result, points = await asyncio.to_thread(work_out)
    return RefusalReply.model_validate(
        {
            **asdict(result),
            "now": {**asdict(result.now), "line": line_now},
            "out_of_reach": asked - len(found),
            "run_id": run_id,
            "release": release,
            "data": run.record["data"],
            "line_now": line_now,
            "points": points,
        }
    )


def _question(row: Mapping[Any, Any], should_refuse: bool) -> Question:
    return question(
        row["question_id"],
        row["unit_id"],
        row["best_score"],
        right=row["scores"].get(_PRIMARY) == 1,
        failed=row["failed"],
        refused=row["outcome"] == "refused",
        should_refuse=should_refuse,
    )
