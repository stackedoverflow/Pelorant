"""Answer, citation, refusal, speed and trace metrics for one answer.

A failed request is never dropped. It takes the worst value of each metric that judges the
outcome: 0 where higher is better, 1 where lower is better, because an outage must not look
like good behaviour (contracts/gate.md, "Failures").
"""

from dataclasses import dataclass
from typing import Protocol

from .answer_key import Verdict
from .records import Gold, Trace
from .result import METRICS, MetricResult, Part, Reason, measured, not_measured


def failure(trace: Trace, answer: str | None) -> str | None:
    """Why this request counts as failed, or None. A refusal is not a failure."""
    if trace.outcome not in ("answered", "refused"):
        return f"outcome {trace.outcome}" + (f": {trace.error_code}" if trace.error_code else "")
    if trace.outcome == "answered" and (
        trace.answer is None or trace.answer.tokens == 0 or (answer is not None and not answer.strip())
    ):
        return "empty answer"
    return None


def _worst(metric: str, why: str) -> MetricResult:
    spec = METRICS[metric]
    value = spec.low if spec.higher_is_better else spec.high
    return measured(metric, value, 1, [Part(metric, value, f"failed, {why}")], "failed request")


def answer_correct(trace: Trace, verdict: Verdict) -> MetricResult:
    if why := failure(trace, None):
        return _worst("answer.correct", why)
    note = f"{verdict.verdict}: {verdict.why}; expected {verdict.expected}; read {', '.join(verdict.read) or 'nothing'}"
    return measured("answer.correct", verdict.score, 1, [Part(trace.trace_id, verdict.score, note)], note)


def citation_recall(trace: Trace) -> MetricResult:
    metric = "citation.recall"
    if why := failure(trace, None):
        return _worst(metric, why)
    if trace.outcome == "refused":
        return not_measured(metric, Reason.REFUSED)
    if not trace.claims:
        return not_measured(metric, Reason.NO_CLAIMS)
    parts = []
    for claim in trace.claims:
        # A citation to a source that doesn't exist cites nothing.
        invented = any(c.check == "source_exists" and c.result == "fail" for c in claim.checks)
        cited = bool(claim.passages) and not invented
        note = (
            "cites " + ", ".join(claim.passages)
            if cited
            else ("invented source" if invented else "no citation")
        )
        parts.append(Part(f"claim {claim.index}", float(cited), note))
    return measured(metric, sum(p.credit for p in parts), len(parts), parts)


def citation_right_source(trace: Trace, gold: Gold) -> MetricResult:
    metric = "citation.right_source"
    if not gold.units():
        return not_measured(metric, Reason.NO_RELEVANT)
    if why := failure(trace, None):
        return _worst(metric, why)
    if trace.outcome == "refused":
        return not_measured(metric, Reason.REFUSED)
    right = {(e.document_id, e.version) for e in gold.evidence}
    sources = {p.chunk_id: (p.document_id, p.version) for p in trace.passages}
    parts = []
    for claim in trace.claims:
        for chunk in claim.passages:
            source = sources.get(chunk)
            note = "passage not in the record" if source is None else f"{source[0]} version {source[1]}"
            parts.append(Part(f"claim {claim.index}, chunk {chunk}", float(source in right), note))
    if not parts:
        return not_measured(metric, Reason.NO_CITATIONS)
    return measured(metric, sum(p.credit for p in parts), len(parts), parts)


def wrong_refusal(trace: Trace, gold: Gold) -> MetricResult:
    metric = "refusal.wrong_refusal"
    if not gold.answerable:
        return not_measured(metric, Reason.NOT_APPLICABLE)
    if why := failure(trace, None):
        return _worst(metric, why)
    refused = trace.outcome == "refused"
    note = "refused an answerable question" if refused else "answered"
    return measured(metric, float(refused), 1, [Part(trace.trace_id, float(refused), note)])


def wrong_answer(trace: Trace, gold: Gold) -> MetricResult:
    metric = "refusal.wrong_answer"
    if gold.answerable:
        return not_measured(metric, Reason.NOT_APPLICABLE)
    if why := failure(trace, None):
        return _worst(metric, why)
    answered = trace.outcome != "refused"
    note = "answered without evidence" if answered else "refused"
    return measured(metric, float(answered), 1, [Part(trace.trace_id, float(answered), note)])


def over_budget(trace: Trace, budget_ms: int) -> MetricResult:
    metric = "speed.over_budget"
    if why := failure(trace, None):
        return _worst(metric, why)
    over = trace.total_us > budget_ms * 1000
    note = f"took {trace.total_us / 1000} ms of {budget_ms} ms"
    return measured(metric, float(over), 1, [Part(trace.trace_id, float(over), note)])


def trace_complete(trace: Trace) -> MetricResult:
    ok = trace.complete and not trace.missing
    parts = [Part(stage, 0.0, "stage did not report") for stage in trace.missing]
    return measured("trace.complete", float(ok), 1, parts, "complete" if ok else "incomplete trace")


@dataclass(frozen=True, slots=True)
class Judgement:
    """One judged item. The quote must exist in the source before the score is used."""

    ref: str
    score: float
    quote: str
    judge_version: str


class Judge(Protocol):
    def judge(self, metric: str, trace: Trace, answer: str) -> list[Judgement]: ...


JUDGED = tuple(name for name, spec in METRICS.items() if spec.scored_by == "judge")


def judged(metric: str) -> MetricResult:
    """No judge is wired up here, so these read "Not measured" rather than a stand-in score."""
    if metric not in JUDGED:
        raise ValueError(f"{metric} is scored by code")
    return not_measured(metric, Reason.JUDGE_NOT_RUN)
