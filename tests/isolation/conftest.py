"""The attacks attach to the stack `run.py` built. Run that, not pytest."""

import json
import os
import secrets
import sys
from collections.abc import Iterator
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

from client import Site
from world import World

if "ISO_STATE" not in os.environ:
    collect_ignore_glob = ["test_*.py"]


@pytest.fixture(scope="session")
def state() -> dict[str, object]:
    found: dict[str, object] = json.loads((Path(os.environ["ISO_STATE"]) / "world.json").read_text())
    return found


@pytest.fixture(scope="session")
def world(state: dict[str, object]) -> World:
    return World.load(state["world"])  # type: ignore[arg-type]


@pytest.fixture(scope="session")
def site(state: dict[str, object], world: World) -> Iterator[Site]:
    made = Site(str(state["url"]), world.markers)
    yield made
    out = Path(os.environ["ISO_STATE"]) / f"attempts-{secrets.token_hex(4)}.json"
    out.write_text(json.dumps(made.attempts))
