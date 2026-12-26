"""The seven checks in contracts/fixtures.md."""

import argparse
import json
import math
import re
import sys
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import jsonschema
import yaml

from . import domain as dom
from .fonts import missing_glyphs
from .source import NOTICE, Block, Document, SourceError, as_date, normalise, parse, quoted
from .values import states

TYPES = ("lookup", "multi_step", "comparison", "numeric", "time_sensitive", "conflicting_source",
         "unanswerable", "access_restricted")
GROUPS = ("all-staff", "managers", "hr-team", "engineers", "signal-leads")
STOPWORDS = frozenset(
    "a an the is are was be been do does did of to in on for and or at by with from it its this that these "
    "those what which when where who how why can could should would will i we you me my our your if as "
    "there any so but not no than then into about per please just need tell".split()
)
QUESTION_FIELDS = {"question_id", "text", "type", "difficulty", "asker_groups", "as_of", "key", "evidence",
                   "evidence_mode", "cluster_id", "near_miss", "origin", "accepted_by"}
REQUIRED = QUESTION_FIELDS - {"cluster_id", "near_miss", "accepted_by"}


@dataclass
class Report:
    errors: list[tuple[int, str]] = field(default_factory=list)
    review: list[str] = field(default_factory=list)

    def fail(self, check: int, where: str, message: str) -> None:
        self.errors.append((check, f"check {check}: {where}: {message}"))


def words(text: str) -> frozenset[str]:
    return frozenset(re.findall(r"[a-z0-9]+(?:[-.][a-z0-9]+)*", text.lower())) - STOPWORDS


def _key_errors(validator: jsonschema.Draft202012Validator, key: Any) -> str:
    error = jsonschema.exceptions.best_match(validator.iter_errors(key))
    if error:
        return f"{'.'.join(map(str, error.path)) or 'key'}: {error.message[:200]}"
    if key["type"] == "choice" and key["value"] not in key["options"]:
        return f"value {key['value']!r} is not one of the options"
    return ""


def _cell(table: Block, row: Any, column: Any) -> str | None:
    """Row 0 is the header. A row or column may also be named by its first cell or its header."""
    rows = table.rows
    if isinstance(column, str):
        heads = [h.casefold() for h in rows[0]]
        column = heads.index(column.casefold()) if column.casefold() in heads else -1
    if isinstance(row, str):
        row = next((n for n, r in enumerate(rows) if n and r[0].casefold() == row.casefold()), -1)
    if not isinstance(row, int) or not isinstance(column, int):
        return None
    if not (0 < row < len(rows) and 0 <= column < len(rows[0])):
        return None
    return rows[row][column]


class Domain:
    def __init__(self, path: Path, report: Report) -> None:
        self.path, self.report = path, report
        self.documents: dict[str, dict[str, Any]] = {}
        self.sources: dict[tuple[str, int], Document] = {}
        self.facts: list[dict[str, Any]] = []
        schema = json.loads((dom.REPO / "contracts/answer-key.schema.json").read_text())
        self.validator = jsonschema.Draft202012Validator(schema)

    def where(self, name: str, detail: str = "") -> str:
        return f"{self.path.name}/{name}" + (f": {detail}" if detail else "")

    def load_ledger(self) -> None:
        fail = self.report.fail
        try:
            ledger = dom.load_ledger(self.path)
        except (OSError, yaml.YAMLError) as error:
            fail(1, self.where("facts.yaml"), str(error))
            return
        if not isinstance(ledger, dict) or not all(isinstance(ledger.get(k), list)
                                                   for k in ("documents", "facts")):
            fail(1, self.where("facts.yaml"), "needs a 'documents' list and a 'facts' list")
            return
        for n, doc in enumerate(ledger["documents"]):
            at = self.where("facts.yaml", f"documents[{n}] {doc.get('doc_id', '')}")
            bad = [k for k in ("doc_id", "title", "family", "split", "versions", "access") if not doc.get(k)]
            if bad:
                fail(1, at, f"missing {', '.join(bad)}")
                continue
            if doc["split"] not in ("dev", "sealed"):
                fail(1, at, f"split: {doc['split']!r} is not dev or sealed")
            if set(doc["access"]) - set(GROUPS):
                fail(1, at, f"access: unknown group in {doc['access']}")
            if doc["doc_id"] in self.documents:
                fail(1, at, "doc_id is used twice")
            self.documents[doc["doc_id"]] = doc
            for version in doc["versions"]:
                self.load_source(doc, version, at)
        listed = {f"{d}.v{v}.md" for d, v in self.sources}
        for path in sorted((self.path / "docs").glob("*.md")):
            if path.name not in listed and not any(path.name in e for _, e in self.report.errors):
                fail(1, self.where(f"docs/{path.name}"), "file is not listed in facts.yaml")
        seen: set[str] = set()
        for n, fact in enumerate(ledger["facts"]):
            at = self.where("facts.yaml", f"facts[{n}] {fact.get('fact_id', '')}")
            bad = [k for k in ("fact_id", "doc_id", "version", "statement", "quote", "key", "topic")
                   if fact.get(k) in (None, "")]
            if bad:
                fail(1, at, f"missing {', '.join(bad)}")
                continue
            if fact["fact_id"] in seen:
                fail(1, at, "fact_id is used twice")
            seen.add(fact["fact_id"])
            problem = _key_errors(self.validator, fact["key"])
            if problem:
                fail(1, at, f"key: {problem}")
                continue
            self.facts.append(fact)

    def load_source(self, doc: dict[str, Any], version: dict[str, Any], at: str) -> None:
        fail = self.report.fail
        number = version.get("version")
        start = as_date(version.get("effective_from"))
        if not isinstance(number, int) or start is None:
            fail(1, at, "versions: each needs a whole-number version and an effective_from date")
            return
        end = version.get("effective_to")
        if end is not None and ((as_date(end) or start) <= start):
            fail(1, at, f"versions: v{number} effective_to must be a date after effective_from")
        name = f"{doc['doc_id']}.v{number}.md"
        where = self.where(f"docs/{name}")
        try:
            source = parse(self.path / "docs" / name)
        except (OSError, SourceError) as error:
            fail(1, where, str(error))
            return
        meta = source.meta
        for key, want in (("doc_id", doc["doc_id"]), ("title", doc["title"]), ("version", number),
                          ("fictional", True)):
            if meta.get(key) != want:
                fail(1, where, f"front matter {key}: {meta.get(key)!r}, expected {want!r}")
        if as_date(meta.get("effective_from")) != start:
            fail(1, where, f"front matter effective_from differs from facts.yaml ({start})")
        access = meta.get("access")
        if sorted([access] if isinstance(access, str) else access or []) != sorted(doc["access"]):
            fail(1, where, f"front matter access differs from facts.yaml ({doc['access']})")
        text = f"{NOTICE} {meta.get('title')} " + source.raw
        if missing := missing_glyphs(text):
            fail(1, where, f"the PDF font has no glyph for {' '.join(missing)}")
        self.sources[doc["doc_id"], number] = source

    def check_facts(self) -> None:
        for fact in self.facts:
            at = self.where("facts.yaml", fact["fact_id"])
            source = self.sources.get((fact["doc_id"], fact["version"]))
            if source is None:
                self.report.fail(2, at, f"doc_id/version: no source for {fact['doc_id']} "
                                        f"v{fact['version']}")
                continue
            if not quoted(fact["quote"], source):
                self.report.fail(2, at, f"quote: not found in {source.path.name}")
            if fact["key"]["type"] == "refusal":
                self.report.fail(2, at, "key: a fact cannot be a refusal")
            elif not states(fact["key"], fact["quote"]):
                self.report.fail(2, at, "key: the value does not appear in the quote")
            if place := fact.get("table"):
                table = source.table(str(place.get("table_id")))
                cell = _cell(table, place.get("row"), place.get("column")) if table else None
                if cell is None:
                    self.report.fail(2, at, f"table: no cell {place} in {source.path.name}")
                elif not states(fact["key"], cell):
                    self.report.fail(2, at, f"table: the value is not in the named cell ({cell!r})")

    def questions(self) -> list[tuple[str, dom.Line]]:
        out = []
        for set_name, path in dom.question_files(self.path):
            if set_name not in dom.SETS:
                self.report.fail(1, self.where(path.name), f"unknown question set {set_name!r}")
            lines = dom.read_jsonl(path)
            if not lines:
                # Every later check passes on nothing, so an emptied file would look clean.
                self.report.fail(1, self.where(path.name), "has no questions")
            out += [(set_name, line) for line in lines]
        return out

    def check_question(self, set_name: str, line: dom.Line, seen: set[str]) -> bool:
        """Format check. Returns False when the line is too broken for the later checks."""
        at = self.where(f"{line.path.name}:{line.number}")
        fail = self.report.fail
        q = line.data
        if not isinstance(q, dict):
            fail(1, at, line.error or "each line must be a JSON object")
            return False
        if "accepted_by" not in q:
            fail(7, at, "accepted_by: missing, it must be present and null")
        elif q["accepted_by"] is not None:
            fail(7, at, f"accepted_by: {q['accepted_by']!r}, must be null until a person accepts it")
        if missing := sorted(REQUIRED - q.keys()):
            fail(1, at, f"missing field {', '.join(missing)}")
            return False
        if unknown := sorted(q.keys() - QUESTION_FIELDS):
            fail(1, at, f"unknown field {', '.join(unknown)}")
        if not re.fullmatch(rf"{re.escape(self.path.name)}-{set_name}-\d{{4}}", str(q["question_id"])):
            fail(1, at, f"question_id: expected {self.path.name}-{set_name}-0001 style")
        if q["question_id"] in seen:
            fail(1, at, f"question_id: {q['question_id']} is used twice")
        seen.add(q["question_id"])
        for name, allowed in (("type", TYPES), ("difficulty", ("easy", "medium", "hard")),
                              ("evidence_mode", ("all", "any")), ("origin", ("generated",))):
            if q[name] not in allowed:
                fail(1, at, f"{name}: {q[name]!r} is not one of {', '.join(allowed)}")
        if not str(q["text"]).strip():
            fail(1, at, "text: empty")
        groups = q["asker_groups"]
        if not isinstance(groups, list) or not groups or set(groups) - set(GROUPS):
            fail(1, at, f"asker_groups: expected a list from {', '.join(GROUPS)}")
            return False
        if as_date(q["as_of"]) is None:
            fail(1, at, "as_of: not a date like 2026-03-01")
        if problem := _key_errors(self.validator, q["key"]):
            fail(1, at, f"key: {problem}")
            return False
        evidence = q["evidence"]
        if not isinstance(evidence, list) or any(
            not isinstance(e, dict) or set(e) != {"doc_id", "version", "quote"} for e in evidence
        ):
            fail(1, at, "evidence: expected a list of doc_id, version, quote")
            return False
        self.check_type_rules(set_name, q, at)
        return True

    def check_type_rules(self, set_name: str, q: dict[str, Any], at: str) -> None:
        fail = self.report.fail
        kind, evidence = q["type"], q["evidence"]
        refusal = q["key"].get("reason") if q["key"]["type"] == "refusal" else None
        if kind == "unanswerable":
            if evidence:
                fail(1, at, "evidence: must be empty for unanswerable")
            if refusal != "not_in_sources":
                fail(1, at, "key: unanswerable needs a not_in_sources refusal")
            if not q.get("near_miss"):
                fail(1, at, "near_miss: name the document that looks relevant and why it doesn't answer")
            return
        if q.get("near_miss"):
            fail(1, at, "near_miss: only for unanswerable")
        if not evidence:
            fail(1, at, "evidence: empty")
        allowed = [bool(set(q["asker_groups"]) & set(self.documents[e["doc_id"]]["access"]))
                   for e in evidence if e["doc_id"] in self.documents]
        if kind == "access_restricted":
            if refusal != "no_access":
                fail(1, at, "key: access_restricted needs a no_access refusal")
            if any(allowed):
                fail(1, at, "asker_groups: may read the evidence, so access is not restricted")
        else:
            if refusal:
                fail(1, at, f"key: a {kind} question cannot be a refusal")
            ok = all(allowed) if q["evidence_mode"] == "all" else any(allowed)
            if allowed and not ok:
                fail(1, at, "asker_groups: may not read the evidence of this answerable question")

    def check_evidence(self, line: dom.Line) -> None:
        for n, item in enumerate(line.data["evidence"]):
            at = self.where(f"{line.path.name}:{line.number}", f"evidence[{n}]")
            source = self.sources.get((item["doc_id"], item["version"]))
            if source is None:
                self.report.fail(3, at, f"doc_id/version: no source for {item['doc_id']} "
                                        f"v{item['version']}")
            elif not quoted(item["quote"], source):
                self.report.fail(3, at, f"quote: not found in {source.path.name}")

    def check_in_force(self, questions: list[tuple[str, dom.Line]]) -> None:
        """Each cited document needs one cited version in force on the question's date.

        Questions that compare versions may cite old ones too, but not only old ones.
        """
        for _, line in questions:
            asked = as_date(line.data["as_of"])
            cited: dict[str, set[Any]] = {}
            for item in line.data["evidence"]:
                cited.setdefault(item["doc_id"], set()).add(item["version"])
            for doc_id, versions in cited.items():
                known = self.documents.get(doc_id, {}).get("versions", [])
                live = {v["version"] for v in known
                        if asked and (start := as_date(v["effective_from"])) and start <= asked
                        and (not (end := as_date(v.get("effective_to"))) or asked <= end)}
                # Without an end date, the newest version that has started is the one in force.
                live = {max(live)} if live else live
                if known and not versions & live:
                    self.report.fail(8, self.where(f"{line.path.name}:{line.number}", "as_of"),
                                     f"{doc_id} v{sorted(versions)} was not in force on {line.data['as_of']}")

    def check_split(self, questions: list[tuple[str, dom.Line]]) -> None:
        splits: dict[str, set[str]] = {}
        for doc in self.documents.values():
            splits.setdefault(doc["family"], set()).add(doc["split"])
        for family, found in sorted(splits.items()):
            if len(found) > 1:
                self.report.fail(4, self.where("facts.yaml"), f"family {family!r} is in both dev and sealed")
        for set_name, line in questions:
            if set_name not in ("dev", "sealed"):
                continue
            used = {e["doc_id"] for e in line.data["evidence"]}
            near = line.data.get("near_miss")
            if near:
                text = json.dumps(near)
                used |= {d for d in self.documents if re.search(rf"\b{re.escape(d)}\b", text)}
            for doc_id in sorted(used & self.documents.keys()):
                if self.documents[doc_id]["split"] != set_name:
                    self.report.fail(4, self.where(f"{line.path.name}:{line.number}"),
                                     f"{doc_id} belongs to the {self.documents[doc_id]['split']} split")

    def check_duplicates(self, questions: list[tuple[str, dom.Line]]) -> None:
        bags = [(line, words(line.data["text"])) for _, line in questions]
        for i, (a, left) in enumerate(bags):
            for b, right in bags[i + 1:]:
                cluster = a.data.get("cluster_id")
                if cluster and cluster == b.data.get("cluster_id"):
                    continue
                union = left | right
                if union and len(left & right) / len(union) >= 0.8:
                    self.report.fail(5, self.where(f"{b.path.name}:{b.number}", "text"),
                                     f"near duplicate of {a.path.name}:{a.number}: {a.data['text']!r}")

    def check_unanswerable(self, questions: list[tuple[str, dom.Line]]) -> None:
        bags = [(f, words(f"{f['statement']} {f['quote']} {f['topic']}")) for f in self.facts]
        count = Counter(w for _, bag in bags for w in bag)

        def weight(word: str) -> float:
            return math.log((len(bags) + 1) / (count[word] + 0.5))

        for _, line in questions:
            q = line.data
            if q["type"] != "unanswerable":
                continue
            asked = words(q["text"])
            total = sum(map(weight, asked)) or 1.0
            ranked = sorted(((sum(map(weight, asked & bag)) / total, f["fact_id"], f, bag)
                             for f, bag in bags), key=lambda r: (-r[0], r[1]))[:5]
            self.report.review.append(f"{q['question_id']}: {q['text']}")
            self.report.review += [f"    {score:.2f} {fid}: {f['statement']}" for score, fid, f, _ in ranked]
            # Word overlap cannot prove a fact answers a question, so only near-total cover fails.
            for _, fid, f, _bag in ranked:
                stated = words(f["statement"])
                if len(asked) >= 4 and len(asked & stated) / len(asked) >= 0.8:
                    self.report.fail(6, self.where(f"{line.path.name}:{line.number}", "text"),
                                     f"fact {fid} appears to answer it: {normalise(f['statement'])!r}")

    def run(self) -> None:
        self.load_ledger()
        self.check_facts()
        seen: set[str] = set()
        questions = [(s, line) for s, line in self.questions() if self.check_question(s, line, seen)]
        for _, line in questions:
            self.check_evidence(line)
        self.check_split(questions)
        self.check_duplicates(questions)
        self.check_unanswerable(questions)
        self.check_in_force(questions)


def check_domain(path: Path) -> Report:
    report = Report()
    if not (path / "facts.yaml").is_file():
        report.fail(1, str(path), "no facts.yaml here")
        return report
    Domain(path, report).run()
    return report


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Run the fixture checks")
    parser.add_argument("domains", nargs="*", help="domain folders (default: all)")
    parser.add_argument("--closest", action="store_true",
                        help="also print the five closest facts for each unanswerable question")
    args = parser.parse_args(argv)
    failed = False
    domains = dom.find_domains(args.domains)
    if not domains:
        sys.exit("No domains found under fixtures/.")
    for path in domains:
        report = check_domain(path)
        if args.closest:
            print("\n".join(report.review))
        for _, message in sorted(report.errors):
            print(message)
        print(f"{path.parent.name}/{path.name}: "
              + (f"{len(report.errors)} failures" if report.errors else "all 8 checks passed"))
        failed |= bool(report.errors)
    sys.exit(1 if failed else 0)
