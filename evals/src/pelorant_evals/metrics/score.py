"""Every per-answer metric for one question, in pipeline order."""

from dataclasses import dataclass

from .answer_key import AnswerKey, RefusalKey, Verdict, check
from .outcomes import (
    JUDGED,
    answer_correct,
    citation_recall,
    citation_right_source,
    judged,
    over_budget,
    trace_complete,
    wrong_answer,
    wrong_refusal,
)  # fmt: skip
from .query import (
    Journey,
    context_metrics,
    fused_order,
    journeys,
    mrr,
    ndcg,
    recall,
    rerank_metrics,
)  # fmt: skip
from .records import Gold, Trace
from .result import MetricResult


@dataclass(frozen=True, slots=True)
class Scorecard:
    trace_id: str
    question_id: str
    verdict: Verdict
    results: tuple[MetricResult, ...]
    journeys: tuple[Journey, ...]

    def result(self, metric: str) -> MetricResult:
        return next(r for r in self.results if r.metric == metric)


def score_answer(
    trace: Trace, gold: Gold, key: AnswerKey, answer: str, question: str, budget_ms: int
) -> Scorecard:
    if isinstance(key, RefusalKey) == gold.answerable:
        raise ValueError(f"{gold.question_id}: the key and `answerable` disagree")
    if trace.question_id not in (None, gold.question_id):
        raise ValueError(f"trace {trace.trace_id} answers {trace.question_id}, not {gold.question_id}")
    verdict = check(key, trace.outcome, answer, question)
    # The record counts tokens; the text is what shows an answer of only spaces is empty.
    if trace.outcome == "answered" and not answer.strip():
        trace = trace.model_copy(update={"answer": None})
    candidates = fused_order(trace)
    results = (
        recall(trace, gold, candidates),
        ndcg(trace, gold, candidates),
        mrr(trace, gold, candidates),
        *rerank_metrics(trace, gold),
        *context_metrics(trace, gold),
        answer_correct(trace, verdict),
        *(judged(name) for name in JUDGED),
        citation_recall(trace),
        citation_right_source(trace, gold),
        wrong_refusal(trace, gold),
        wrong_answer(trace, gold),
        over_budget(trace, budget_ms),
        trace_complete(trace),
    )
    return Scorecard(trace.trace_id, gold.question_id, verdict, results, tuple(journeys(trace, gold)))
