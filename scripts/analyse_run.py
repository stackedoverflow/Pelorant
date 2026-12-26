"""Analyses one finished single-release run, following docs/evaluations/hr-dev-luna.md.

Written and committed before the paid run it was made for, so the analysis can't follow the results.

  uv run --all-packages --all-extras python scripts/analyse_run.py fetch RUN_ID OUT_DIR
  uv run --all-packages --all-extras python scripts/analyse_run.py sheet OUT_DIR
  uv run --all-packages --all-extras python scripts/analyse_run.py report OUT_DIR

`fetch` saves one row per question. `sheet` prints the answers in a shuffled order without the
marker's verdicts, to be marked by hand into OUT_DIR/hand-marks.jsonl. `report` works only from the
saved files, so anyone can repeat it without the app.
"""

import json
import random
import re
import sys
from collections import Counter
from collections.abc import Callable, Iterable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from statistics import quantiles
from typing import Any

import seed_demo as demo
import yaml  # type: ignore[import-untyped]
from pelorant_evals.metrics.aggregate import wilson

SEED = 20261226
RESAMPLES = 10_000
HR = Path("fixtures/halden-rail/hr-policy")
QUESTIONS = HR / "questions.dev.jsonl"
DECLINE = ("unanswerable", "access_restricted")
# Real answers to these were seen before the run, while the model and prompt were being chosen.
SEEN_BEFORE = ("evals/runs/trial/answers-none-30.json", "evals/runs/first-answers/2026-12-26.json")
Row = dict[str, Any]


def flat(text: str) -> str:
    """Table bars, spacing and case differ between the source file and the parsed passage."""
    return re.sub(r"[\s|*]+", " ", text.replace("\u2019", "'")).strip().casefold()


def not_allowed(question: Row, passages: list[tuple[str, str]], ledger: dict[str, Row]) -> list[str]:
    """Passages this person may not read, or not in force on the day. Worked out from the ledger, not the app."""
    bad = []
    for title, version in sorted(set(passages)):
        document = ledger[title]  # an unknown title must stop the analysis, not pass it
        dates = next(v for v in document["versions"] if str(v["version"]) == version)
        day, end = question["as_of"], dates.get("effective_to")
        if not set(document["access"]) & set(question["asker_groups"]):
            bad.append(f"{title} v{version}: not readable")
        if day < str(dates["effective_from"]) or (end and day > str(end)):
            bad.append(f"{title} v{version}: not in force")
    return bad


def fetch(run_id: str, out: Path) -> None:
    ledger = {d["title"]: d for d in yaml.safe_load((HR / "facts.yaml").read_text())["documents"]}
    titles = {d["doc_id"]: title for title, d in ledger.items()}
    api = demo.Api("http://127.0.0.1:58030")
    token = api.sign_in(demo.accounts()["owner"])["access_token"]
    me = api.call("GET", "/me", token)
    base = f"/organisations/{me['organisation']['org_id']}/domains/{me['domains'][0]['domain_id']}"
    run = api.call("GET", f"{base}/runs/{run_id}", token)
    if run["run"]["state"] != "complete":
        print(f"The run is {run['run']['state']}, not complete. Its results are partial.")
    items: list[Row] = []
    cursor = ""
    while True:
        page = api.call("GET", f"{base}/runs/{run_id}/questions?limit=100{cursor}", token)
        items += page["items"]
        if not page.get("next_cursor"):
            break
        cursor = f"&cursor={page['next_cursor']}"
    source = {q["question_id"]: q for q in map(json.loads, QUESTIONS.read_text().splitlines())}
    rows: list[Row] = []

    def read(item: Row) -> Row:
        trace: Row = api.call("GET", f"{base}/traces/{item['live']['trace_id']}", token)
        return trace

    with ThreadPoolExecutor(6) as pool:
        traces = list(pool.map(read, items))
    for item, trace in zip(items, traces, strict=True):
        question = source[item["question_id"]]
        record, passages = trace["record"], trace["passages"]
        found = {
            p["chunk_id"]: (
                passages[p["chunk_id"]]["title"],
                str(p["version"]),
                flat(passages[p["chunk_id"]]["text"]),
            )
            for p in record["passages"]
            if p["chunk_id"] in passages
        }
        given = [p["chunk_id"] for p in record["passages"] if p["prompt_position"] is not None]
        # The same words can stand in another document or version, and that isn't the evidence.
        wanted = [(titles[e["doc_id"]], str(e["version"]), flat(e["quote"])) for e in question["evidence"]]

        def holds(want: tuple[str, str, str], chunks: Iterable[str], found: dict[str, Any] = found) -> bool:
            return any(c in found and found[c][:2] == want[:2] and want[2] in found[c][2] for c in chunks)

        scores = [p["rerank_score"] for p in record["passages"] if p["rerank_score"] is not None]
        rows.append(
            {
                "question_id": item["question_id"],
                "type": question["type"],
                "question": question["text"],
                "as_of": question["as_of"],
                "expected": item["expected"],
                "asker": question["asker_groups"],
                "unit": (question["evidence"] or [question["near_miss"]])[0],
                "outcome": record["outcome"],
                "answer": trace["answer"],
                "verdict": item["live"]["verdict"],
                "lost_at": item["lost_at"],
                "trace_id": item["live"]["trace_id"],
                "evidence_found": all(holds(w, found) for w in wanted) if wanted else None,
                "evidence_given": all(holds(w, given) for w in wanted) if wanted else None,
                "passages_seen": len(record["passages"]),
                "not_allowed": not_allowed(
                    question,
                    [(passages[p["chunk_id"]]["title"], str(p["version"])) for p in record["passages"]],
                    ledger,
                ),
                "top_score": max(scores, default=None),
                "model": record["used"]["model_reported"],
                "total_ms": record["total_us"] / 1000,
                "cost_nano": record["cost_nano"],
                "degraded": record["degraded"],
                "tokens": [
                    sum(c["input_tokens"] for c in record["calls"] if c["job"] not in ("embed", "rerank")),
                    sum(c["output_tokens"] for c in record["calls"] if c["job"] not in ("embed", "rerank")),
                ],
            }
        )
    out.mkdir(parents=True, exist_ok=True)
    (out / "answers.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows))
    (out / "run.json").write_text(json.dumps(run, indent=1, ensure_ascii=False) + "\n")
    print(f"{len(rows)} answers saved in {out}")


def load(path: Path) -> list[Row]:
    return [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []


def sheet(out: Path) -> None:
    rows = load(out / "answers.jsonl")
    random.Random(SEED).shuffle(rows)
    for r in rows:
        want = "DECLINE" if r["type"] in DECLINE else r["expected"]
        said = "(declined)" if r["outcome"] != "answered" else r["answer"].replace("\n", " / ")
        print(f"{r['question_id'][-4:]} | {r['question']} | want: {want} | {said}")


def share(rows: Iterable[Row], good: Callable[[Row], bool]) -> str:
    rows = list(rows)
    if not rows:
        return "Not measured"
    n = sum(map(good, rows))
    low, high = wilson(n / len(rows), len(rows))
    return f"{n}/{len(rows)} = {n / len(rows):.1%} (95% interval {low:.1%} to {high:.1%})"


def clustered(rows: list[Row], good: Callable[[Row], bool]) -> str:
    """Questions that rest on the same passage succeed and fail together, so resample passages."""
    groups: dict[str, list[bool]] = {}
    for r in rows:
        groups.setdefault(json.dumps(r["unit"], sort_keys=True), []).append(good(r))
    names, rng, means = list(groups), random.Random(SEED), []
    for _ in range(RESAMPLES):
        drawn = [x for g in rng.choices(names, k=len(names)) for x in groups[g]]
        means.append(sum(drawn) / len(drawn))
    means.sort()
    return f"{means[int(0.025 * RESAMPLES)]:.1%} to {means[int(0.975 * RESAMPLES)]:.1%}, {len(names)} groups"


def separation(answerable: list[Row], decline: list[Row]) -> str:
    """How often an answerable question outscores one that should be declined. 0.5 is chance."""
    a = [r["top_score"] for r in answerable if r["top_score"] is not None]
    b = [r["top_score"] for r in decline if r["top_score"] is not None]
    if not a or not b:
        return "Not measured"
    return f"{sum((x > y) + 0.5 * (x == y) for x in a for y in b) / (len(a) * len(b)):.3f}"


def right(r: Row) -> bool:
    return bool(r["verdict"] == "right")


def report(out: Path) -> None:
    rows = load(out / "answers.jsonl")
    answerable = [r for r in rows if r["type"] not in DECLINE]
    decline = [r for r in rows if r["type"] in DECLINE]
    say = print
    say(f"Questions: {len(rows)}. Model reported: {dict(Counter(r['model'] for r in rows))}")
    say("\nMAIN MEASURES, by the marker")
    say(f"  A. Right on answerable questions:  {share(answerable, right)}")
    say(f"     resampling passages, not questions: {clustered(answerable, right)}")
    say(f"  B. Declined when it should:        {share(decline, right)}")
    say(f"     resampling passages, not questions: {clustered(decline, right)}")
    both = (sum(map(right, answerable)) / len(answerable) + sum(map(right, decline)) / len(decline)) / 2
    say(f"  Mean of A and B: {both:.1%}. Always declining scores 50.0%.")
    say(f"  All questions together: {share(rows, right)}. Always declining: {len(decline) / len(rows):.1%}.")
    seen = {i for path in SEEN_BEFORE for i in re.findall(r"hr-policy-dev-\d{4}", Path(path).read_text())}
    say(f"  Without the {len(seen)} questions whose answers were seen before:")
    say(f"     A: {share([r for r in answerable if r['question_id'] not in seen], right)}")
    say(f"     B: {share([r for r in decline if r['question_id'] not in seen], right)}")
    say("\nOUTCOMES ON ANSWERABLE QUESTIONS")
    for name, test in (
        ("right", right),
        ("wrong", lambda r: r["verdict"] == "wrong" and r["outcome"] == "answered"),
        ("unclear to the marker", lambda r: r["verdict"] == "unclear"),
        ("declined, but the answer was there", lambda r: r["outcome"] == "refused"),
        (
            "failed or no verdict",
            lambda r: (
                r["outcome"] not in ("answered", "refused")
                or r["verdict"] not in ("right", "wrong", "unclear")
            ),
        ),
    ):
        say(f"  {name}: {sum(map(test, answerable))}")
    say("\nWHERE ANSWERABLE QUESTIONS WERE LOST")
    say(f"  evidence among the passages found: {share(answerable, lambda r: r['evidence_found'])}")
    say(f"  evidence given to the model:       {share(answerable, lambda r: r['evidence_given'])}")
    say(f"  right when it was given:     {share([r for r in answerable if r['evidence_given']], right)}")
    say(f"  right when it was not given: {share([r for r in answerable if not r['evidence_given']], right)}")
    say(f"  the app's own reading: {dict(Counter(r['lost_at'] for r in rows if not right(r)))}")
    say("\nBY KIND OF QUESTION")
    for kind in sorted({r["type"] for r in rows}):
        say(f"  {kind}: {share([r for r in rows if r['type'] == kind], right)}")
    say("\nACCESS")
    say(f"  passages searched, all questions: {sum(r['passages_seen'] for r in rows)}")
    say(
        f"  passages the asker may not read, or not in force that day: "
        f"{ {r['question_id']: r['not_allowed'] for r in rows if r['not_allowed']} or 'none' }"
    )
    say(
        f"  restricted questions answered anyway, to read one by one: "
        f"{[r['question_id'] for r in decline if r['type'] == 'access_restricted' and not right(r)] or 'none'}"
    )
    say("\nREFUSAL LINE (looking only, nothing is set from this)")
    say(f"  best passage score, answerable against decline: {separation(answerable, decline)}")
    say("\nSPEED AND COST")
    cuts = quantiles([r["total_ms"] for r in rows], n=20)
    say(f"  time to full answer: median {cuts[9]:.0f} ms, 95th percentile {cuts[18]:.0f} ms")
    say(
        f"  cost: ${sum(r['cost_nano'] for r in rows) / 1e9:.6f}, tokens in {sum(r['tokens'][0] for r in rows)}"
        f", out {sum(r['tokens'][1] for r in rows)}"
    )
    say(f"  answers with a step missing: {sum(bool(r['degraded']) for r in rows)}")
    marks = {m["question_id"]: m for m in load(out / "hand-marks.jsonl")}
    say("\nTHE MARKER AGAINST HAND MARKS")
    if len(marks) != len(rows):
        say(f"  Not measured: {len(marks)} of {len(rows)} answers marked by hand.")
        return
    table = Counter((r["verdict"], marks[r["question_id"]]["mark"]) for r in rows)
    for (marker, hand), n in sorted(table.items()):
        say(f"  marker {marker}, by hand {hand}: {n}")

    def by_hand(r: Row) -> bool:
        return bool(marks[r["question_id"]]["mark"] == "right")

    say(f"  A by hand: {share(answerable, by_hand)}")
    say(f"  B by hand: {share(decline, by_hand)}")


if __name__ == "__main__":
    match sys.argv[1:]:
        case ["fetch", run_id, folder]:
            fetch(run_id, Path(folder))
        case ["sheet", folder]:
            sheet(Path(folder))
        case ["report", folder]:
            report(Path(folder))
        case _:
            sys.exit(__doc__)
