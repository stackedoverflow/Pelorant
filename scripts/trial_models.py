"""Model trial (phase 0): compare embedding models, rerankers and reasoning settings on HR dev questions.

Uses dev questions only. The sealed set must never influence a choice.
Paid parts need the model layer running with paid calls on, which only the reviewer does.

    uv run python scripts/trial_models.py search            # embeddings and rerankers
    uv run python scripts/trial_models.py answer --n 10     # answers, saved after every question
"""

import argparse
import asyncio
import hashlib
import json
import os
import random
import re
import time
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import httpx
import numpy as np

ROOT = Path(__file__).resolve().parent.parent
HR = ROOT / "fixtures/halden-rail/hr-policy"
OUT = ROOT / "evals/runs/trial"
MODELS = os.environ.get("PELORANT_MODELS_URL", "http://127.0.0.1:58090")
SEED = 20261225
Json = dict[str, Any]


def documents() -> list[Json]:
    """Read every document version with its dates and access groups."""
    import yaml

    ledger = yaml.safe_load((HR / "facts.yaml").read_text())
    found = []
    for doc in ledger["documents"]:
        versions = sorted(doc["versions"], key=lambda v: v["version"])
        for i, version in enumerate(versions):
            after = str(versions[i + 1]["effective_from"]) if i + 1 < len(versions) else "9999-12-31"
            path = HR / "docs" / f"{doc['doc_id']}.v{version['version']}.md"
            body = path.read_text().split("---\n", 2)[2]
            found.append(
                {
                    "doc_id": doc["doc_id"],
                    "title": doc["title"],
                    "version": version["version"],
                    "from": str(version["effective_from"]),
                    "before": after,
                    "access": doc["access"],
                    "text": body,
                }
            )
    return found


def chunks(docs: list[Json], limit: int = 220) -> list[Json]:
    """Split at headings, then at blank lines. Tables stay whole, with their caption."""
    made = []
    for doc in docs:
        heading = ""
        for section in re.split(r"(?m)^(?=## )", doc["text"]):
            blocks = [b.strip() for b in re.split(r"\n\s*\n", section) if b.strip()]
            joined: list[str] = []
            for block in blocks:
                if block.startswith("#"):
                    first, _, block = block.partition("\n")
                    heading = first.lstrip("# ")
                    if not block.strip():
                        continue
                if joined and (joined[-1].startswith("Table:") or len((joined[-1] + block).split()) <= limit):
                    joined[-1] += "\n\n" + block
                else:
                    joined.append(block)
            made += [
                {
                    **{k: doc[k] for k in ("doc_id", "title", "version", "from", "before", "access")},
                    "text": f"{doc['title']}, version {doc['version']}. {heading}\n{text}",
                }
                for text in joined
            ]
    for i, chunk in enumerate(made):
        chunk["chunk_id"] = f"c{i:04}"
    words_in = sum(len(re.sub(r"(?m)^#.*$", "", doc["text"]).split()) for doc in docs)
    words_out = sum(len(chunk["text"].split("\n", 1)[1].split()) for chunk in made)
    if words_in != words_out:
        raise SystemExit(f"Chunking lost text: {words_in} words in, {words_out} out")
    return made


def plain(text: str) -> str:
    return re.sub(r"\s+", " ", text.replace("**", "").replace("|", " ")).strip().casefold()


def holds(chunk: Json, evidence: Json) -> bool:
    same = chunk["doc_id"] == evidence["doc_id"] and str(chunk["version"]) == str(evidence["version"])
    return same and plain(evidence["quote"]) in plain(chunk["text"])


def questions() -> list[Json]:
    return [json.loads(line) for line in (HR / "questions.dev.jsonl").read_text().splitlines()]


class Layer:
    """Calls the model layer. Knows jobs and connection names, never a provider."""

    def __init__(self) -> None:
        token = (ROOT / ".data/secrets/models_token").read_text()
        self.http = httpx.AsyncClient(
            base_url=MODELS, headers={"Authorization": f"Bearer {token}"}, timeout=90
        )
        self.count = 0

    async def post(self, path: str, body: Json) -> Json:
        self.count += 1
        shared = {
            "request_id": f"trial-{int(time.time() * 1000)}-{self.count}",
            "purpose": "trial",
            "deadline_ms": 60000,
        }
        reply = await self.http.post(path, json=shared | body)
        if reply.status_code != 200:
            raise SystemExit(f"{path}: {reply.status_code} {reply.text[:300]}")
        data: Json = reply.json()
        return data

    async def embed(self, texts: list[str], kind: str, connection: str) -> tuple[Any, int]:
        cache = ROOT / ".data/trial-vectors" / connection
        cache.mkdir(parents=True, exist_ok=True)
        names = [cache / f"{hashlib.sha256((kind + text).encode()).hexdigest()}.npy" for text in texts]
        todo = [i for i, name in enumerate(names) if not name.exists()]
        cost = 0
        for start in range(0, len(todo), 100):
            part = todo[start : start + 100]
            reply = await self.post(
                "/v1/embed",
                {
                    "texts": [texts[i] for i in part],
                    "kind": kind,
                    "budget": "embeddings",
                    "connection": connection,
                },
            )
            cost += reply["call"]["cost_nano"]
            for i, vector in zip(part, reply["vectors"], strict=True):
                np.save(names[i], np.asarray(vector, dtype=np.float32))
        vectors = np.stack([np.load(name) for name in names])
        return vectors / np.linalg.norm(vectors, axis=1, keepdims=True), cost


def readable(chunk: Json, question: Json) -> bool:
    today = str(date.fromisoformat(question["as_of"]))
    return chunk["from"] <= today < chunk["before"] and bool(
        set(chunk["access"]) & set(question["asker_groups"])
    )


def ranked(vectors: Any, asked: Any, parts: list[Json], question: Json, keep: int) -> list[Json]:
    scores = vectors @ asked
    order = np.argsort(-scores, kind="stable")
    return [parts[i] for i in order if readable(parts[i], question)][:keep]


async def rerank(address: str, question: str, found: list[Json]) -> tuple[list[Json], float]:
    """Talk to a local reranker directly, so two can be compared. Free."""
    start = time.perf_counter()
    async with httpx.AsyncClient(timeout=60) as http:
        reply = await http.post(
            f"{address}/rerank",
            json={"query": question, "texts": [c["text"] for c in found], "truncate": False},
        )
    reply.raise_for_status()
    order = sorted(reply.json(), key=lambda r: (-r["score"], r["index"]))
    return [found[r["index"]] | {"rerank": r["score"]} for r in order], time.perf_counter() - start


def score(found: list[Json], evidence: list[Json]) -> dict[str, float]:
    ranks = [next((i for i, c in enumerate(found, 1) if holds(c, e)), None) for e in evidence]
    first = min((r for r in ranks if r), default=None)
    return {f"recall@{k}": sum(1 for r in ranks if r and r <= k) / len(ranks) for k in (3, 5, 8, 20)} | {
        "mrr": 1 / first if first else 0.0
    }


def save(name: str, data: Json) -> Path:
    OUT.mkdir(parents=True, exist_ok=True)
    path = OUT / f"{name}.json"
    path.write_text(
        json.dumps(
            {
                "made_at": datetime.now(UTC).isoformat(timespec="seconds"),
                "seed": SEED,
                "question_set": "hr-policy dev, drafts not accepted by a person",
            }
            | data,
            indent=1,
            ensure_ascii=False,
        )
        + "\n"
    )
    return path


async def search(rerankers: dict[str, str], embeddings: list[str]) -> None:
    parts, layer = chunks(documents()), Layer()
    asked = [q for q in questions() if q["evidence"] and q["type"] not in ("access_restricted",)]
    # Evidence the asker's date rules out can't be found by design, so only count what is in force.
    for q in asked:
        q["wanted"] = [e for e in q["evidence"] if any(holds(c, e) and readable(c, q) for c in parts)]
    usable = [q for q in asked if q["wanted"]]
    lost = [e["quote"] for q in asked for e in q["evidence"] if not any(holds(c, e) for c in parts)]
    if lost:
        print(f"{len(lost)} evidence quotes are not whole in any chunk, for example: {lost[:3]}")
    print(f"{len(parts)} chunks, {len(usable)} of {len(asked)} questions have findable evidence")
    rows, costs = {}, {}
    for connection in embeddings:
        body, cost_a = await layer.embed([c["text"] for c in parts], "document", connection)
        query, cost_b = await layer.embed([q["text"] for q in usable], "query", connection)
        costs[connection] = cost_a + cost_b
        lists = [ranked(body, query[i], parts, q, 20) for i, q in enumerate(usable)]
        rows[connection] = [score(found, q["wanted"]) for found, q in zip(lists, usable, strict=True)]
        for name, address in rerankers.items():
            done = [await rerank(address, q["text"], found) for found, q in zip(lists, usable, strict=True)]
            rows[f"{connection} + {name}"] = [
                score(found, q["wanted"]) | {"seconds": s} for (found, s), q in zip(done, usable, strict=True)
            ]
    summary = {
        name: {k: round(float(np.mean([r[k] for r in values])), 4) for k in values[0]}
        for name, values in rows.items()
    }
    print(json.dumps(summary, indent=1), "cost in dollars:", {k: v / 1e9 for k, v in costs.items()})
    print(
        "saved",
        save(
            f"search-{'-'.join(rerankers)}",
            {
                "questions": len(usable),
                "chunks": len(parts),
                "summary": summary,
                "cost_nano": costs,
                "rows": {
                    k: [{"question_id": q["question_id"]} | r for q, r in zip(usable, v, strict=True)]
                    for k, v in rows.items()
                },
            },
        ),
    )


async def answer(n: int, reasoning: str, address: str, connection: str) -> None:
    parts, layer = chunks(documents()), Layer()
    pool = [q for q in questions() if q["type"] != "access_restricted"]
    random.Random(SEED).shuffle(pool)
    prompt = (ROOT / "prompts/answer.v1.md").read_text()
    body, _ = await layer.embed([c["text"] for c in parts], "document", "openai-embed-small")
    results: list[Json] = []
    for q in pool[:n]:
        query, _ = await layer.embed([q["text"]], "query", "openai-embed-small")
        found, _ = await rerank(address, q["text"], ranked(body, query[0], parts, q, 20))
        packed = found[:6]
        passages = "\n\n".join(f"[{i}] {c['text']}" for i, c in enumerate(packed, 1))
        user = f"Date of the question: {q['as_of']}\nThe person belongs to: {', '.join(q['asker_groups'])}\n\nPassages:\n<passages>\n{passages}\n</passages>\n\nQuestion: {q['text']}"
        reply = await layer.post(
            "/v1/generate",
            {
                "job": "answer",
                "budget": "trial",
                "connection": connection,
                "messages": [{"role": "system", "content": prompt}, {"role": "user", "content": user}],
                "max_output_tokens": 700,
                "reasoning": reasoning,
                "stream": False,
            },
        )
        in_prompt = all(any(holds(c, e) for c in packed) for e in q["evidence"]) if q["evidence"] else None
        results.append(
            {
                "question_id": q["question_id"],
                "type": q["type"],
                "question": q["text"],
                "key": q["key"],
                "evidence_in_prompt": in_prompt,
                "best_rerank": packed[0]["rerank"] if packed else None,
                "answer": reply["text"],
                "finish": reply["finish"],
                "call": reply["call"],
            }
        )
        save(f"answers-{reasoning}-{n}", {"reasoning": reasoning, "prompt": "answer.v1", "results": results})
        print(
            f"\n[{q['type']}] {q['text']}\n  key: {json.dumps(q['key'], ensure_ascii=False)[:150]} evidence in prompt: {in_prompt}\n  {reply['text'][:330]}"
        )
    calls = [r["call"] for r in results]
    print(
        "\nmean cost in dollars:",
        np.mean([c["cost_nano"] for c in calls]) / 1e9,
        "| tokens in, out, reasoning:",
        [round(float(np.mean([c["usage"][k] for c in calls]))) for k in ("input", "output", "reasoning")],
        "| median seconds:",
        float(np.median([c["timing"]["total_ms"] for c in calls])) / 1000,
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("what", choices=["search", "answer"])
    parser.add_argument("--n", type=int, default=10)
    parser.add_argument("--reasoning", default="none")
    parser.add_argument("--connection", default="openai-luna")
    parser.add_argument("--reranker", action="append", default=[], help="name=address of a local reranker")
    parser.add_argument("--embedding", action="append", default=[], help="connection name; default is both")
    options = parser.parse_args()
    rerankers = dict(r.split("=", 1) for r in options.reranker) or {"minilm": "http://127.0.0.1:58080"}
    if options.what == "search":
        asyncio.run(search(rerankers, options.embedding or ["openai-embed-small", "openai-embed-large"]))
    else:
        asyncio.run(answer(options.n, options.reasoning, next(iter(rerankers.values())), options.connection))


if __name__ == "__main__":
    main()
