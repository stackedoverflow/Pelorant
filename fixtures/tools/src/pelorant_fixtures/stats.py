"""Question counts by set, type, difficulty and document."""

import argparse
from collections import Counter
from pathlib import Path

from . import domain as dom
from .check import TYPES


def table(title: str, rows: list[str], sets: list[str], counts: Counter[tuple[str, str]]) -> str:
    out = [f"\n{title:<22}" + "".join(f"{s:>9}" for s in sets) + f"{'total':>9}"]
    for row in rows:
        values = [counts[row, s] for s in sets]
        out.append(f"{row:<22}" + "".join(f"{v:>9}" for v in values) + f"{sum(values):>9}")
    return "\n".join(out)


def describe(domain: Path) -> str:
    ledger = dom.load_ledger(domain)
    by_type: Counter[tuple[str, str]] = Counter()
    by_level: Counter[tuple[str, str]] = Counter()
    by_doc: Counter[tuple[str, str]] = Counter()
    totals: Counter[tuple[str, str]] = Counter()
    sets = []
    for name, path in dom.question_files(domain):
        sets.append(name)
        for line in dom.read_jsonl(path):
            q = line.data
            totals["questions", name] += 1
            by_type[q["type"], name] += 1
            by_level[q["difficulty"], name] += 1
            # An unanswerable question is counted against the document that looks relevant.
            near = q.get("near_miss")
            used = {e["doc_id"] for e in q["evidence"]}
            if isinstance(near, dict):
                used.add(near["doc_id"])
            for doc_id in used:
                by_doc[doc_id, name] += 1
    documents = [d["doc_id"] for d in ledger["documents"]]
    versions = sum(len(d["versions"]) for d in ledger["documents"])
    return "\n".join([
        f"{domain.parent.name}/{domain.name}: {len(documents)} documents, {versions} versions, "
        f"{len(ledger['facts'])} facts",
        table("set", ["questions"], sets, totals),
        table("type", list(TYPES), sets, by_type),
        table("difficulty", ["easy", "medium", "hard"], sets, by_level),
        table("document", documents, sets, by_doc),
    ])


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Count fixture questions")
    parser.add_argument("domains", nargs="*", help="domain folders (default: all)")
    args = parser.parse_args(argv)
    print("\n\n".join(describe(d) for d in dom.find_domains(args.domains)))
