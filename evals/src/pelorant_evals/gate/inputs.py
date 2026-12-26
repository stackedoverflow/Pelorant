"""`gate_input` of contracts/records.schema.json: everything the gate reads."""

from datetime import datetime
from typing import Literal, Self

from pydantic import Field, model_validator

from pelorant_evals.gate.config import GateConfig, Strict

Role = Literal["live", "candidate"]
CheckState = Literal["pass", "fail", "not_run"]
RunState = Literal["running", "complete", "incomplete"]


class Side(Strict):
    """One release's result for one question."""

    score: float | None = Field(allow_inf_nan=False)
    """The primary metric as metrics.json defines it, not flipped. None: it doesn't apply."""
    latency_ms: float | None = Field(ge=0, allow_inf_nan=False)
    failed: str | None
    human: float | None = Field(ge=0.0, le=1.0)


class Question(Strict):
    question_id: str
    unit_id: str | None
    groups: list[str]
    accepted: bool
    live: Side | None
    candidate: Side | None

    @property
    def unit(self) -> str:
        return self.question_id if self.unit_id is None else self.unit_id


class Run(Strict):
    run_id: str
    decision_id: str
    stage: Literal["offline", "canary"]
    decided_at: str
    state: RunState
    judge_same_family: bool | None

    @model_validator(mode="after")
    def decided_at_is_a_time(self) -> Self:
        if datetime.fromisoformat(self.decided_at).tzinfo is None:
            raise ValueError("decided_at needs a time zone.")
        return self


class GateInput(Strict):
    config: GateConfig
    run: Run
    hard_checks: dict[str, CheckState]
    questions: list[Question]

    @model_validator(mode="after")
    def questions_are_listed_once(self) -> Self:
        if len({q.question_id for q in self.questions}) != len(self.questions):
            raise ValueError("A question is listed twice.")
        return self

    @property
    def has_results(self) -> bool:
        return any(q.live is not None or q.candidate is not None for q in self.questions)
