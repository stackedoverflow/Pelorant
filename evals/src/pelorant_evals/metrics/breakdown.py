"""Where one answer's time and money went, as rows that add up exactly to the totals."""

from dataclasses import dataclass
from typing import get_args

from .records import StageName, Trace

UNEXPLAINED = "unexplained"


@dataclass(frozen=True, slots=True)
class Row:
    """One bar of the waterfall.

    Stages run side by side, so their durations can add up to more than the answer took.
    `charged_us` counts each moment once, for the stage that started first:
    duration = charged + overlapped + outside_total.
    """

    stage: str
    status: str | None
    start_us: int | None
    duration_us: int | None
    charged_us: int
    overlapped_us: int
    # Recorded past the end of the answer: a clock or instrumentation fault worth seeing.
    outside_total_us: int
    cost_nano: int
    # Only on the unexplained row: the stretches no stage accounts for.
    gaps: tuple[tuple[int, int], ...] = ()


@dataclass(frozen=True, slots=True)
class Breakdown:
    trace_id: str
    total_us: int
    cost_nano: int
    # Stages in start order, then the unexplained remainder, which is shown even when 0.
    rows: tuple[Row, ...]


def breakdown(trace: Trace) -> Breakdown:
    order = get_args(StageName)
    rows: list[Row] = []
    gaps: list[tuple[int, int]] = []
    reached = 0
    for stage in sorted(trace.stages, key=lambda s: (s.start_us, order.index(s.name))):
        start = min(stage.start_us, trace.total_us)
        end = min(stage.start_us + stage.duration_us, trace.total_us)
        if start > reached:
            gaps.append((reached, start))
        charged = max(0, end - max(start, reached))
        inside = end - start
        reached = max(reached, end)
        rows.append(
            Row(
                stage.name,
                stage.status,
                stage.start_us,
                stage.duration_us,
                charged,
                inside - charged,
                stage.duration_us - inside,
                stage.cost_nano,
            )
        )
    if reached < trace.total_us:
        gaps.append((reached, trace.total_us))
    rows.append(
        Row(
            UNEXPLAINED,
            None,
            None,
            None,
            trace.total_us - sum(r.charged_us for r in rows),
            0,
            0,
            # Negative when the stages claim more than the answer cost; that must show too.
            trace.cost_nano - sum(r.cost_nano for r in rows),
            tuple(gaps),
        )
    )
    return Breakdown(trace.trace_id, trace.total_us, trace.cost_nano, tuple(rows))
