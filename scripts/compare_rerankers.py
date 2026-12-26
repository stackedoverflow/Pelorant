"""Scores two running rerankers on the same passages: `compare_rerankers.py ORG_ID URL URL`.

Needs the demo's documents in the database. Results are kept in `evals/runs/reranker/`.
"""

import json
import math
import random
import re
import statistics
import subprocess
import sys
import urllib.request
from collections import Counter
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
QUESTIONS = ROOT / "fixtures/halden-rail/hr-policy/questions.dev.jsonl"
CANDIDATES, WANTED, KEEP = 40, 100, 8


def passages(org: str) -> list[dict[str, str]]:
    query = (
        "SELECT json_agg(x) FROM (SELECT DISTINCT ON (c.document_id, c.version, c.text) d.external_id AS doc, "
        "c.version AS version, c.context || E'\\n' || c.text AS text FROM chunks c "
        "JOIN documents d USING (org_id, document_id) WHERE c.org_id = :'org') x"
    )
    psql = [
        "docker",
        "exec",
        "-i",
        "pelorant-postgres-1",
        "psql",
        "-U",
        "pelorant_owner",
        "-d",
        "pelorant",
        "-At",
    ]
    done = subprocess.run(
        [*psql, "-v", f"org={org}"], input=query, capture_output=True, text=True, check=True
    )
    found: list[dict[str, str]] = json.loads(done.stdout)
    return found


def words(text: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", text.lower())


def as_parsed(quote: str) -> str:
    row = quote.strip()
    if row.startswith("|") and row.endswith("|") and "\n" not in row:
        return " | ".join(cell.strip() for cell in row[1:-1].split("|"))
    return quote


def ranked(url: str, question: str, texts: list[str]) -> list[int]:
    body = json.dumps({"query": question, "texts": texts, "truncate": True, "raw_scores": True}).encode()
    call = urllib.request.Request(f"{url}/rerank", body, {"Content-Type": "application/json"})
    with urllib.request.urlopen(call, timeout=60) as reply:
        scored: list[dict[str, Any]] = json.load(reply)
    return [x["index"] for x in sorted(scored, key=lambda x: -x["score"])]


def cases(rows: list[dict[str, str]]) -> list[tuple[str, list[str], set[int]]]:
    """Each question with the passages that hold its evidence and the closest others, shuffled."""
    newest: dict[str, str] = {}
    for r in rows:
        newest[r["doc"]] = max(newest.get(r["doc"], "0"), r["version"])
    seen = Counter(w for r in rows for w in set(words(r["text"])))
    questions = [json.loads(line) for line in QUESTIONS.read_text().splitlines()]
    random.Random(7).shuffle(questions)
    out: list[tuple[str, list[str], set[int]]] = []
    for q in questions:
        named = {e["doc_id"]: str(e["version"]) for e in q["evidence"]}
        pool = [r for r in rows if r["version"] == named.get(r["doc"], newest[r["doc"]])]
        right = [
            i
            for i, r in enumerate(pool)
            if any(e["doc_id"] == r["doc"] and as_parsed(e["quote"]) in r["text"] for e in q["evidence"])
        ]
        if not right:
            continue
        asked = set(words(q["text"])) & set(seen)
        shared = [sum(math.log(1 + len(rows) / seen[w]) for w in asked & set(words(r["text"]))) for r in pool]
        close = sorted(range(len(pool)), key=lambda i: -shared[i])
        order = list(dict.fromkeys(right + close))[:CANDIDATES]
        random.Random(1).shuffle(order)
        out.append((q["text"], [pool[i]["text"] for i in order], {order.index(i) for i in right}))
        if len(out) == WANTED:
            break
    return out


def main(org: str, urls: list[str]) -> None:
    asked = cases(passages(org))
    firsts: list[list[int]] = []
    for url in urls:
        orders = [(ranked(url, question, texts), right) for question, texts, right in asked]
        first = [min(order.index(i) for i in right) + 1 for order, right in orders]
        found = [sum(i in right for i in order[:KEEP]) / len(right) for order, right in orders]
        firsts.append(first)
        print(
            f"{url} questions={len(asked)} mrr={statistics.mean(1 / f for f in first):.3f} "
            f"first={sum(f == 1 for f in first)} recall@{KEEP}={statistics.mean(found):.3f}"
        )
    if len(firsts) == 2:
        pairs = list(zip(*firsts, strict=True))
        print(f"second better={sum(b < a for a, b in pairs)} worse={sum(b > a for a, b in pairs)}")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2:])
