"""Times the list and the dashboard on 100,000 stored traces. Run by name, not with the others:

PELORANT_SCALE=1 uv run pytest platform/tests/test_reads_scale.py -s

One trace is written by the real gateway, then copied in SQL with its times, outcomes, costs and
askers varied. The numbers say how long the reads take, not anything about answers.
"""

import os
import platform
import statistics
import time
from datetime import UTC, datetime, timedelta
from urllib.parse import urlencode

import pytest

from tests.reads_stack import Publisher

pytestmark = pytest.mark.skipif(os.environ.get("PELORANT_SCALE") != "1", reason="set PELORANT_SCALE=1")

TRACES = 100_000
DAYS = 30
REPEATS = 5

_COPY = """
INSERT INTO traces (org_id, trace_id, domain_id, session_id, user_id, run_id, question_id, kind, traffic,
  role, release_id, started_at, outcome, complete, degraded, total_us, first_token_us, cost_nano,
  slowest_stage, documents, best_score, record)
SELECT t.org_id, n.id, t.domain_id, t.session_id, CASE WHEN i % 10 = 0 THEN CAST(:other AS uuid) ELSE t.user_id END,
  NULL, NULL, 'live', t.traffic, t.role, t.release_id, n.at, n.outcome, true, false, n.total, t.first_token_us,
  n.cost, t.slowest_stage, t.documents, (CAST(i AS bigint) * 31337) % 1000000,
  t.record || jsonb_build_object('trace_id', n.id, 'total_us', n.total, 'cost_nano', n.cost, 'outcome', n.outcome,
    'started_at', to_char(n.at AT TIME ZONE 'UTC', 'YYYY-MM-DD"T"HH24:MI:SS.US"Z"'))
FROM traces t, generate_series(1, :n) i,
  LATERAL (SELECT uuidv7() AS id, CAST(:end AS timestamptz) - (i * (CAST(:span AS interval) / :n)) AS at,
    (ARRAY['answered','answered','answered','answered','refused','error'])[1 + i % 6] AS outcome,
    20000 + (CAST(i AS bigint) * 7919) % 4000000 AS total, (CAST(i AS bigint) * 104729) % 900000 AS cost) n
WHERE t.trace_id = CAST(:seed AS uuid)
"""


async def test_reading_100000_traces_stubbed_models(reader: Publisher) -> None:
    org = await reader.organisation()
    seed = await reader.ask(org, "member", "How many weeks of parental leave do staff get?")
    end = datetime.now(UTC)
    began = time.perf_counter()
    await reader.world.sql(
        _COPY,
        seed=seed,
        n=TRACES - 1,
        end=end,
        span=timedelta(days=DAYS),
        other=org.user("manager").user_id,
    )
    await reader.world.sql("ANALYZE traces")
    print(f"\nwrote {TRACES:,} traces over {DAYS} days in {time.perf_counter() - began:.0f} s")
    print(f"machine: {platform.machine()}, {os.cpu_count()} CPUs; Postgres in Docker; {REPEATS} runs each")

    day = {"from": (end - timedelta(days=1)).isoformat(), "to": end.isoformat(), "by": "hour"}
    month = {"from": (end - timedelta(days=DAYS)).isoformat(), "to": end.isoformat(), "by": "day"}
    for role in ("org_admin", "member"):
        headers = await reader.api.headers(org.user(role))
        paths = {
            "answers, newest page of 50": "/answers",
            "answers, only errors": "/answers?outcome=error",
            "answers, slowest": "/answers?sort=slowest",
            "answers, lowest score": "/answers?sort=lowest_score",
            "answers, searched text": "/answers?q=parental",
            "one trace": f"/traces/{seed}",
        }
        if role == "org_admin":
            for metric in ("time.total", "time.stage", "cost.answer", "rerank.changed_prompt"):
                paths[f"analytics, one day, {metric}"] = f"/analytics?{urlencode({'metric': metric, **day})}"
            paths["analytics, 30 days, time.total"] = (
                f"/analytics?{urlencode({'metric': 'time.total', **month})}"
            )
        print(f"\nas {role}:")
        for name, path in paths.items():
            times = []
            for _ in range(REPEATS):
                start = time.perf_counter()
                reply = await reader.api.call("GET", org.base + path, headers)
                times.append((time.perf_counter() - start) * 1000)
                assert reply.status_code == 200, reply.text
            body = reply.json()
            size = f"total {body['total']:,}" if "searched" in body else ""
            if "matched" in body:
                size = f"read {body['read']:,} of {body['matched']:,}"
            print(
                f"  {name:42} median {statistics.median(times):7.0f} ms, worst {max(times):7.0f} ms  {size}"
            )
