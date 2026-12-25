"""The results file `assay gate` reads. Result rows are `question_result` records."""

from typing import Literal, Self

from pydantic import Field, model_validator

from assay_evals.gate.config import GateConfig, Strict

Role = Literal["live", "candidate"]


class Question(Strict):
    """One planned question. `unit_id` is its cluster or session, or the question itself."""

    question_id: str = Field(min_length=1)
    unit_id: str = Field(min_length=1)
    groups: list[str]
    accepted: bool


class Result(Strict):
    """A `question_result` record from contracts/records.schema.json."""

    run_id: str
    question_id: str
    unit_id: str
    order: int
    release_role: Role
    trace_id: str
    scores: dict[str, float | None]
    groups: list[str]
    failed: str | None

    @model_validator(mode="after")
    def scores_are_proportions(self) -> Self:
        for name, value in self.scores.items():
            # `rerank.ndcg_change` runs from -1 to 1; the gate refuses it as a metric elsewhere.
            if value is not None and not -1.0 <= value <= 1.0:
                raise ValueError(f"Score {name} of question {self.question_id} is out of range: {value}.")
        return self


class HumanScore(Strict):
    """A person's score for one answer, needed for judge-scored metrics."""

    question_id: str
    release_role: Role
    score: float = Field(ge=0.0, le=1.0)


class Judge(Strict):
    judge_family: str = Field(min_length=1)
    answer_family: str = Field(min_length=1)


class HardCheck(Strict):
    check: str
    state: Literal["pass", "fail", "not_run"]
    detail: str | None = None
    attempts: int | None = None
    run_id: str | None = None


class RunInput(Strict):
    schema_version: Literal[1]
    run_id: str = Field(min_length=1)
    stage: Literal["offline", "canary"]
    state: Literal["running", "complete", "incomplete"]
    incomplete_reason: str | None = None
    config: GateConfig
    questions: list[Question]
    results: list[Result]
    latency_ms: dict[str, int]
    human_scores: list[HumanScore] = Field(default_factory=list)
    judge: Judge | None = None
    hard_checks: list[HardCheck] = Field(default_factory=list)
    group_labels: dict[str, str] = Field(default_factory=dict)
