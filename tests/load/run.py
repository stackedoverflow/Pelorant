"""Does asking stay fast, and whole, while the worker reads documents? Run by hand, alone:

    scripts/heavy uv run python tests/load/run.py [--askers 1 2 4 8] [--seconds 45]

Each asker sends its next question as soon as the last is answered, through the public address.
For each number of askers: first with nothing else going on, then while documents are uploaded
and parsed, indexes built and releases promoted. An answer counts as whole only if it answered
and nothing fell back: a refusal, or passages left in search order, because reranking ran out of
time is not a success. On a shared machine every time here is an upper bound.

The reranker is the real local one, in a container of this run's own. Embedding and answering are
the stub, with no delay, so these are not the times a person would see with a hosted model.
"""

import argparse
import json
import statistics
import sys
import threading
import time
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "isolation"))

from client import Person, Site
from run import git, machine
from stack import REPO_ROOT, RERANK_MODEL, running, shared_dir
from world import Builder, Org, World, publish, settle, upload

DOMAIN = "hr-policy"
# Uploaded between two releases while questions are asked.
BATCH = 4
# Traces read back per level, to say which stage fell back and how long reranking took.
SAMPLE = 100


def spread(values: list[float]) -> dict[str, float] | None:
    if not values:
        return None
    ordered = sorted(values)

    def at(p: float) -> float:
        return round(ordered[min(len(ordered) - 1, int(p * len(ordered)))], 1)

    return {"n": len(ordered), "p50_ms": at(0.5), "p95_ms": at(0.95), "max_ms": at(1.0),
            "mean_ms": round(statistics.fmean(ordered), 1)}  # fmt: skip


def corpus() -> list[tuple[str, str]]:
    """The demo HR policies as Markdown, latest version of each: passages of a real length."""
    latest: dict[str, dict[str, Any]] = {}
    for path in (shared_dir().parent / "fixtures" / "build" / "halden-rail" / DOMAIN).glob("*.gold.json"):
        gold = json.loads(path.read_text())
        if gold["version"] >= latest.get(gold["doc_id"], gold)["version"]:
            latest[gold["doc_id"]] = gold
    return [(g["title"], g["text"].replace("\n", "\n\n")) for _, g in sorted(latest.items())]


def questions() -> list[str]:
    path = REPO_ROOT / "fixtures" / "halden-rail" / DOMAIN / "questions.dev.jsonl"
    return [json.loads(line)["text"] for line in path.read_text().splitlines() if line]


def add(site: Site, builder: Builder, org: Org, title: str, data: bytes, pdf_: bool = False) -> None:
    document = builder.document("staff", "policy", pdf_=pdf_)
    upload(site, org.people["owner"], org, "policy", "staff", document, data, title=title)


def asking(site: Site, member: Person, org: Org, askers: int, seconds: float) -> dict[str, Any]:
    domain, asked = org.domains["policy"].id, questions()
    kinds: Counter[str] = Counter()
    first_words: list[float] = []
    whole: list[float] = []
    traces: list[str] = []
    lock = threading.Lock()
    until = time.monotonic() + seconds

    def asker(number: int) -> None:
        turn = 0
        while time.monotonic() < until:
            turn += 1
            # A reference nobody used before, so no answer comes from the cache.
            question = f"{asked[(number + turn * askers) % len(asked)]} (ref {time.monotonic_ns()})"
            try:
                answer = site.ask(member, {"domain_id": domain, "question": question})
            except httpx.HTTPError as error:
                with lock:
                    kinds[f"error: {type(error).__name__}"] += 1
                continue
            done, delta = answer.first("done"), answer.first("delta")
            with lock:
                if done is None:
                    failed = answer.first("error")
                    kinds[f"error: {failed.data['code'] if failed else answer.status}"] += 1
                    continue
                degraded = " degraded" if done.data.get("degraded") else ""
                kinds[f"{done.data['outcome']}{degraded}"] += 1
                traces.append(answer.trace_id)
                whole.append((done.at - answer.sent_at) * 1000)
                if delta:
                    first_words.append((delta.at - answer.sent_at) * 1000)

    threads = [threading.Thread(target=asker, args=(n,)) for n in range(askers)]
    started = time.monotonic()
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    took = time.monotonic() - started
    sent = sum(kinds.values())

    def share(match: str) -> float:
        return round(sum(n for kind, n in kinds.items() if match in kind) / max(sent, 1), 4)

    rerank: list[float] = []
    queued: list[float] = []
    ranking: list[float] = []
    ranked: list[float] = []
    fell_back: Counter[str] = Counter()
    time.sleep(2)  # records are written after the answer
    for trace in traces[:: max(1, len(traces) // SAMPLE)][:SAMPLE]:
        reply = site.call(member, "GET", f"{org.url('policy')}/traces/{trace}")
        if reply.status_code != 200:
            continue
        record = reply.json()
        record = record.get("record", record)
        fell_back.update(record["degraded"])
        for stage in record["stages"]:
            if stage["name"] != "rerank":
                continue
            took_ms = stage["duration_us"] / 1000
            rerank.append(took_ms)
            # Not known when the gateway gave up before the model layer answered.
            if (waited := stage["settings"].get("waited_ms")) is not None:
                queued.append(waited)
                if stage["status"] == "ok":
                    ranking.append(took_ms - waited)
            ranked.append(stage["in_count"])
    return {
        "askers": askers,
        "seconds": round(took, 1),
        "sent": sent,
        "answers_per_second": round(sent / took, 2),
        "outcomes": dict(kinds),
        "share_answered_whole": round(kinds["answered"] / max(sent, 1), 4),
        "share_degraded": share("degraded"),
        "share_incomplete": share("incomplete"),
        "share_refused": share("refused"),
        "share_error": share("error:"),
        "first_words": spread(first_words),
        "whole_answer": spread(whole),
        "sampled": {
            "traces": min(len(traces), SAMPLE),
            "stages_that_fell_back": dict(fell_back),
            "rerank_stage": spread(rerank),
            "waiting_for_a_turn": spread(queued),
            "ranking_itself": spread(ranking),
            "passages_ranked": round(statistics.fmean(ranked), 1) if ranked else None,
        },
    }


def keep_publishing(
    site: Site, builder: Builder, org: Org, stop: threading.Event, done: Counter[str]
) -> None:
    """Upload, wait for parsing, build an index, promote; again, until told to stop."""
    owner = org.people["owner"]
    folder = shared_dir().parent / "fixtures" / "build" / "halden-rail" / "signal-maintenance"
    pdfs = sorted(folder.glob("*.pdf"))
    documents = corpus()
    round_ = 0
    while not stop.is_set():
        for n in range(BATCH):
            # One PDF a round: the parser that reads them is the heavy one.
            if n == 0 and pdfs:
                data = pdfs[round_ % len(pdfs)].read_bytes() + f"\n%{round_}\n".encode()
                add(site, builder, org, f"Signals {round_}", data, pdf_=True)
                done["pdfs_uploaded"] += 1
            else:
                title, text = documents[(round_ * BATCH + n) % len(documents)]
                data = f"# {title}, notice {round_}.{n}\n\n{text}\n".encode()
                add(site, builder, org, f"{title} notice {round_}.{n}", data)
                done["markdown_uploaded"] += 1
        round_ += 1
        settle(site, owner, org.url("policy"), seconds=900)
        publish(site, owner, org, "policy")
        done["releases_promoted"] += 1


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--askers", type=int, nargs="+", default=[1, 2, 4, 8])
    parser.add_argument("--seconds", type=float, default=45)
    options = parser.parse_args()
    with running(rerank=True) as stack:
        site = Site(stack.url, set())
        site.http = httpx.Client(base_url=stack.url, timeout=60)
        world = World(
            {}, Person("operator", "operator@isolation.example", "a long test password, made up"), set()
        )
        builder = Builder(site, world)
        site.sign_in(world.operator)
        org = builder.organisation("load", ("policy",), ("admin", "owner", "member"))
        owner, member = org.people["owner"], org.people["member"]
        site.sign_in(owner)
        documents = corpus()
        for title, text in documents:
            add(site, builder, org, title, f"# {title}\n\n{text}\n".encode())
        settle(site, owner, org.url("policy"), seconds=900)
        first = publish(site, owner, org, "policy")
        release = site.ok(owner, "GET", f"{org.url('policy')}/releases/{first}")
        site.markers = set()  # one organisation: there is nobody to leak to
        site.sign_in(member)
        record: dict[str, Any] = {
            "commit": git("rev-parse", "--short", "HEAD"),
            "uncommitted_changes": bool(
                git("status", "--porcelain", "--", "gateway", "platform", "models", "tests")
            ),
            "date_utc": datetime.now(UTC).isoformat(timespec="seconds"),
            "machine": machine(),
            "stubbed": ["embedding: stub, no delay", "answering: stub, no delay"],
            "reranker": f"real, {RERANK_MODEL}, in its own container on 4 cores",
            "path": "askers -> Caddy (container) -> gateway, platform and worker (processes) -> shared Postgres, Qdrant, SeaweedFS",
            "documents_at_start": len(documents),
            "release": {
                k: release["manifest"]["reranker"][k] for k in ("candidates", "keep", "degraded_policy")
            },
            "asking_alone": [asking(site, member, org, n, options.seconds) for n in options.askers],
        }
        stop, worker = threading.Event(), Counter[str]()
        failed: list[str] = []

        def publisher() -> None:
            try:
                keep_publishing(site, builder, org, stop, worker)
            except Exception as error:
                failed.append(str(error)[:300])

        thread = threading.Thread(target=publisher)
        thread.start()
        busy = []
        try:
            for n in options.askers:
                before = Counter(worker)
                level = asking(site, member, org, n, options.seconds)
                busy.append(level | {"worker_did_meanwhile": dict(worker - before)})
        finally:
            stop.set()
            thread.join()
        record["asking_while_publishing"] = busy
        record["publisher_errors"] = failed
        record["load_average_after"] = machine()["load_average"]
    out = (
        REPO_ROOT / "evals" / "runs" / "isolation" / f"load-{record['date_utc'][:10]}-{record['commit']}.json"
    )
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(record, indent=2) + "\n")
    print(json.dumps(record, indent=2))
    print(f"recorded in {out.relative_to(REPO_ROOT)}")
    # Fails only if something broke. Degraded answers are the finding, not a fault of the run.
    errors = [
        k
        for p in ("asking_alone", "asking_while_publishing")
        for lv in record[p]
        for k in lv["outcomes"]
        if k.startswith("error")
    ]
    return 1 if errors or failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
