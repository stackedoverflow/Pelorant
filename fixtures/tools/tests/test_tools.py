"""Each check gets one deliberately broken example and must catch it."""

import json
from pathlib import Path
from typing import Any

import pytest
import yaml

from pelorant_fixtures import check, render, stats
from pelorant_fixtures.source import parse
from pelorant_fixtures.values import states

DOC = """---
doc_id: SM-T-{n}
title: Test procedure {n}
version: 1
effective_from: 2026-01-01
access: [{access}]
fictional: true
---

## Torque

Check the lamp unit every **12 weeks**.

1. Isolate the supply.
2. Remove the cover.

Table: T1 Fastener torque

| Fastener | Torque (Nm) |
|---|---|
| Lid screw | {torque} |
"""


def document(n: int, split: str, access: str) -> dict[str, Any]:
    return {"doc_id": f"SM-T-{n}", "title": f"Test procedure {n}", "family": f"fam-{n}", "split": split,
            "versions": [{"version": 1, "effective_from": "2026-01-01"}], "access": [access]}


def question(**changes: Any) -> dict[str, Any]:
    base = {
        "question_id": "toy-dev-0001", "text": "lid screw torque?", "type": "lookup", "difficulty": "easy",
        "asker_groups": ["all-staff"], "as_of": "2026-06-01",
        "key": {"type": "number", "value": "6", "unit": "newton metre"},
        "evidence": [{"doc_id": "SM-T-1", "version": 1, "quote": "| Lid screw | 6 |"}],
        "evidence_mode": "all", "cluster_id": "c1", "origin": "generated", "accepted_by": None,
    }
    return base | changes


class Toy:
    def __init__(self, root: Path) -> None:
        self.path = root / "halden-rail" / "toy"
        (self.path / "docs").mkdir(parents=True)
        for n, torque in ((1, 6), (2, 9)):
            (self.path / f"docs/SM-T-{n}.v1.md").write_text(DOC.format(n=n, access="all-staff",
                                                                       torque=torque))
        self.ledger = {
            "documents": [document(1, "dev", "all-staff"), document(2, "sealed", "all-staff")],
            "facts": [{"fact_id": "F1", "doc_id": "SM-T-1", "version": 1, "topic": "torque",
                       "statement": "The lid screw torque is 6 Nm.", "quote": "Lid screw | 6",
                       "key": {"type": "number", "value": "6"},
                       "table": {"table_id": "T1", "row": "Lid screw", "column": "Torque (Nm)"}}],
        }
        self.questions = [question()]

    def errors(self) -> list[tuple[int, str]]:
        (self.path / "facts.yaml").write_text(yaml.safe_dump(self.ledger))
        (self.path / "questions.dev.jsonl").write_text("".join(json.dumps(q) + "\n" for q in self.questions))
        return check.check_domain(self.path).errors


@pytest.fixture
def toy(tmp_path: Path) -> Toy:
    return Toy(tmp_path)


def assert_caught(toy: Toy, number: int, *fragments: str) -> None:
    errors = toy.errors()
    assert any(n == number and all(f in text for f in fragments) for n, text in errors), errors


def test_valid_toy_passes(toy: Toy) -> None:
    assert toy.errors() == []


def test_check_1_bad_key(toy: Toy) -> None:
    toy.questions[0]["key"] = {"type": "number", "value": 6}
    assert_caught(toy, 1, "questions.dev.jsonl:1", "key")


def test_check_1_empty_question_file(toy: Toy) -> None:
    toy.questions = []
    assert_caught(toy, 1, "questions.dev.jsonl", "has no questions")


def test_check_2_value_not_in_quote(toy: Toy) -> None:
    toy.ledger["facts"][0]["key"]["value"] = "7"
    assert_caught(toy, 2, "facts.yaml", "F1", "value")


def test_check_3_quote_not_in_document(toy: Toy) -> None:
    toy.questions[0]["evidence"][0]["quote"] = "Lid screw | 9"
    assert_caught(toy, 3, "questions.dev.jsonl:1", "evidence[0]", "quote")


def test_check_4_family_in_both_splits(toy: Toy) -> None:
    toy.ledger["documents"][1]["family"] = "fam-1"
    assert_caught(toy, 4, "fam-1")


def test_check_5_near_duplicate(toy: Toy) -> None:
    toy.questions.append(question(question_id="toy-dev-0002", text="what is the lid screw torque",
                                  cluster_id="c2"))
    assert_caught(toy, 5, "questions.dev.jsonl:2", "near duplicate")
    toy.questions[1]["cluster_id"] = "c1"
    assert toy.errors() == []


def test_check_6_a_fact_answers_it(toy: Toy) -> None:
    toy.questions[0] = question(
        text="what is the lid screw torque in Nm", type="unanswerable", evidence=[],
        key={"type": "refusal", "reason": "not_in_sources"},
        near_miss={"doc_id": "SM-T-1", "reason": "says nothing"})
    assert_caught(toy, 6, "F1")


def test_check_7_accepted(toy: Toy) -> None:
    toy.questions[0]["accepted_by"] = "someone"
    assert_caught(toy, 7, "questions.dev.jsonl:1", "accepted_by")


def test_check_8_version_not_in_force(toy: Toy) -> None:
    toy.questions[0]["as_of"] = "2025-06-01"
    assert [n for n, _ in toy.errors()] == [8]


def test_check_8_old_version_after_a_newer_one(toy: Toy) -> None:
    toy.ledger["documents"][0]["versions"].append({"version": 2, "effective_from": "2026-05-01"})
    source = (toy.path / "docs/SM-T-1.v1.md").read_text()
    changed = source.replace("version: 1", "version: 2").replace("2026-01-01", "2026-05-01")
    (toy.path / "docs/SM-T-1.v2.md").write_text(changed)
    assert [n for n, _ in toy.errors()] == [8]
    toy.questions[0]["as_of"] = "2026-04-30"
    assert toy.errors() == []


def test_access_rules(toy: Toy) -> None:
    toy.questions[0]["type"] = "access_restricted"
    toy.questions[0]["key"] = {"type": "refusal", "reason": "no_access"}
    assert_caught(toy, 1, "not restricted")


def test_exit_code(toy: Toy) -> None:
    toy.questions[0]["accepted_by"] = "someone"
    toy.errors()
    with pytest.raises(SystemExit) as stop:
        check.main([str(toy.path)])
    assert stop.value.code == 1


@pytest.mark.parametrize(("key", "text", "want"), [
    ({"type": "number", "value": "1200"}, "at least 1,200 ohm", True),
    ({"type": "number", "value": "-5"}, "from -5 °C", True),
    ({"type": "number", "value": "5"}, "part HR-5120", False),
    ({"type": "number", "value": "24"}, "within twenty-four hours", True),
    ({"type": "date", "value": "2026-03-01"}, "from 1 March 2026", True),
    ({"type": "id", "value": "kv-4471b"}, "fit KV-4471B only", True),
    ({"type": "list", "ordered": True, "items": [["isolate"], ["test"]]}, "test, then isolate", False),
])
def test_values(key: dict[str, Any], text: str, want: bool) -> None:
    assert states(key, text) is want


def test_render_and_gold(toy: Toy, tmp_path: Path) -> None:
    assert render.render_domain(toy.path, tmp_path / "build") == 2
    out = tmp_path / "build/halden-rail/toy"
    assert (out / "SM-T-1.v1.pdf").read_bytes().startswith(b"%PDF")
    gold = json.loads((out / "SM-T-1.v1.gold.json").read_text())
    assert "1. Isolate the supply." in gold["text"]
    assert "Lid screw | 6" in gold["text"]
    assert {"row": 1, "column": 1, "header": False, "text": "6"} in gold["tables"][0]["cells"]
    assert gold["page_count"] == 1 and gold["tables"][0]["pages"] == [1]


def test_long_table_repeats_and_records_pages(toy: Toy, tmp_path: Path) -> None:
    path = toy.path / "docs/SM-T-1.v1.md"
    path.write_text(path.read_text() + "".join(f"| Screw {n} | {n} |\n" for n in range(80)))
    record = render.build(parse(path), tmp_path / "long.pdf")
    assert record["tables"][0]["pages"] == list(range(1, record["page_count"] + 1))
    assert record["page_count"] > 1


def test_stats(toy: Toy) -> None:
    toy.errors()
    assert "lookup" in stats.describe(toy.path)
