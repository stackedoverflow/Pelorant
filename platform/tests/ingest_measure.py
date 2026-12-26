"""Parses every fixture PDF and looks for every answer-key quote in the parsed text and passages.

`uv run python platform/tests/ingest_measure.py`, after `make fixtures`. Prints what one run found.
Not a test: it takes minutes and its numbers are for the evidence file.
"""

import asyncio
import json
import platform
import re
import time
from typing import Any

import yaml  # type: ignore[import-untyped]
from pelorant_platform.core.settings import REPO_ROOT
from pelorant_platform.ingest.chunk import chunk, uncovered
from pelorant_platform.parse.run import parse

FIXTURES = REPO_ROOT / "fixtures"


def squash(text: str) -> str:
    """One space between words and none around table bars, so padding doesn't matter."""
    return re.sub(r" ?\| ?", "|", " ".join(text.split()))


def quotes() -> dict[tuple[str, str, int], list[tuple[str, str]]]:
    """(domain, document, version) to the quotes said to be in it, as (kind, quote)."""
    wanted: dict[tuple[str, str, int], set[tuple[str, str]]] = {}
    for domain in ("hr-policy", "signal-maintenance"):
        folder = FIXTURES / "halden-rail" / domain
        for fact in yaml.safe_load((folder / "facts.yaml").read_text(encoding="utf-8"))["facts"]:
            wanted.setdefault((domain, fact["doc_id"], fact["version"]), set()).add(("fact", fact["quote"]))
        for path in folder.glob("questions.*.jsonl"):
            for line in path.read_text(encoding="utf-8").splitlines():
                for e in json.loads(line)["evidence"]:
                    wanted.setdefault((domain, e["doc_id"], e["version"]), set()).add(
                        ("evidence", e["quote"])
                    )
    return {key: sorted(found) for key, found in wanted.items()}


async def main() -> None:
    wanted = quotes()
    counts: dict[str, dict[str, int]] = {}
    documents: list[dict[str, Any]] = []
    missing: list[str] = []
    for path in sorted((FIXTURES / "build" / "halden-rail").glob("*/*.pdf")):
        document, version = path.stem.split(".v")
        domain = path.parent.name
        began = time.monotonic()
        result = await parse("application/pdf", path.read_bytes())
        passages = chunk(result["text"], result["blocks"], document)
        documents.append(
            {
                "seconds": time.monotonic() - began,
                "peak": result["peak_rss_bytes"],
                "passages": len(passages),
                "problems": len(result["problems"]),
                "lost": uncovered(result["text"], [(c.start, c.end) for c in passages]),
                "shared_bp": result["checks"]["shared_bp"],
            }
        )
        text, pieces = squash(result["text"]), [squash(c.text) for c in passages]
        for kind, quote in wanted.pop((domain, document, int(version)), []):
            count = counts.setdefault(
                kind, {"total": 0, "as_written": 0, "without_outer_bars": 0, "inside_one_passage": 0}
            )
            count["total"] += 1
            count["as_written"] += squash(quote) in text
            # A quoted table row is written "| a | b |"; parsed text writes it "a | b".
            bare = squash(quote).strip("|")
            count["without_outer_bars"] += bare in text
            inside = any(bare in piece for piece in pieces)
            count["inside_one_passage"] += inside
            if not inside:
                missing.append(f"{domain}/{path.name}: {quote[:90]}")
    seconds = sorted(d["seconds"] for d in documents)
    print(f"machine: {platform.system()} {platform.machine()}")
    print(f"documents: {len(documents)}, passages: {sum(d['passages'] for d in documents)}")
    print(f"characters in no passage: {sum(d['lost'] for d in documents)}")
    print(f"documents with problems: {sum(d['problems'] > 0 for d in documents)}")
    print(f"lowest words shared with the plain parser: {min(d['shared_bp'] for d in documents)} bp")
    print(f"seconds per document, median and slowest: {seconds[len(seconds) // 2]:.1f}, {seconds[-1]:.1f}")
    print(f"highest peak memory of a parser process: {max(d['peak'] for d in documents)} bytes")
    print(f"quoted versions with no PDF: {len(wanted)}")
    for kind, count in sorted(counts.items()):
        print(f"{kind} quotes: {count}")
    for line in sorted(set(missing)):
        print("not inside one passage:", line)


if __name__ == "__main__":
    asyncio.run(main())
