"""Builds the isolation stack and its three organisations once, runs every attack file against it
side by side, searches what was stored for traces of a leak, and records what was attempted.

    scripts/heavy uv run python tests/isolation/run.py [pytest arguments]

It writes evals/runs/isolation/<date>-<commit>.json unless the run was narrowed by arguments.
"""

import asyncio
import json
import os
import platform
import subprocess
import sys
import tempfile
import time
import xml.etree.ElementTree as ElementTree
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import stored  # noqa: E402
from client import Site  # noqa: E402
from stack import REPO_ROOT, running  # noqa: E402
from world import build  # noqa: E402

SAID = (
    "No leak found is the result of these attempts, not a proof that there is none (SPEC 4.9). "
    "The model layer was its stub connection, which cannot be persuaded by anything it reads."
)


def git(*args: str) -> str:
    out = subprocess.run(["git", *args], cwd=REPO_ROOT, capture_output=True, text=True, check=True)  # noqa: S603, S607
    return out.stdout.strip()


def machine() -> dict[str, str]:
    def sysctl(name: str) -> str:
        out = subprocess.run(["sysctl", "-n", name], capture_output=True, text=True, check=False)  # noqa: S603, S607
        return out.stdout.strip()

    return {
        "os": platform.platform(),
        "chip": sysctl("machdep.cpu.brand_string") or platform.processor(),
        "cpus": str(os.cpu_count()),
        "memory_bytes": sysctl("hw.memsize"),
        "load_average": " ".join(f"{x:.2f}" for x in os.getloadavg()),
    }


def code_version() -> str:
    """What `scripts/code-version` prints. Without it, a value that matches no running code."""
    script = REPO_ROOT / "scripts" / "code-version"
    if not script.exists():
        return "changed"
    out = subprocess.run([sys.executable, str(script)], capture_output=True, text=True, check=True)  # noqa: S603
    return out.stdout.strip()


def by_check(
    attempts: Counter[str], failed: list[str], skipped: list[dict[str, str]], leaked: list[str]
) -> dict[str, dict[str, int]]:
    """The two hard checks of `contracts/eval-runs.md`. A known fault is a failure like any other."""
    deleting = attempts["deleted_mid_answer"] + attempts["read_after_purge"]
    wrong = failed + [s["test"] for s in skipped if s["kind"] == "fault"]
    of_deletion = sum("delet" in name or "purge" in name for name in wrong)
    return {
        "isolation": {
            "attempts": sum(attempts.values()) - deleting,
            "failures": len(wrong) - of_deletion + len(leaked),
        },
        "deleted_content": {"attempts": deleting, "failures": of_deletion},
    }


def main(argv: list[str]) -> int:
    # A recorded run is the whole suite, the screens included.
    if not argv:
        os.environ.setdefault("ISO_SCREENS", "1")
    started = time.monotonic()
    with running() as stack, tempfile.TemporaryDirectory() as folder:
        state = Path(folder)
        site = Site(stack.url, set())
        world = build(site)
        built = time.monotonic() - started
        (state / "world.json").write_text(json.dumps({"url": stack.url, "world": world.dump()}))
        junit = state / "junit.xml"
        command = [sys.executable, "-m", "pytest", str(HERE), "-n", "4", "--junitxml", str(junit)]
        code = subprocess.run(  # noqa: S603
            command + argv,
            cwd=REPO_ROOT,
            env=os.environ | {"ISO_STATE": str(state), "ISO_LOGS": str(stack.logs)},
            check=False,
        ).returncode

        attempts: Counter[str] = Counter(site.attempts)
        for part in state.glob("attempts-*.json"):
            attempts.update(json.loads(part.read_text()))
        # Looking afterwards is the one thing that may go around the public address.
        leaked, looked = asyncio.run(stored.search(stack, world))
        attempts.update(looked)
        cases = []
        if junit.exists():
            for case in ElementTree.parse(junit).iter("testcase"):  # noqa: S314 (pytest's own file)
                kind = next((c.tag for c in case if c.tag in ("failure", "error", "skipped")), "passed")
                why = next((c.get("message", "") for c in case if c.tag == kind), "")
                cases.append((f"{case.get('classname')}.{case.get('name')}", kind, why))
        failed = [name for name, kind, _ in cases if kind in ("failure", "error")]
        skipped = [
            {"test": n, "why": w, "kind": "needs_real_model" if "needs a real model" in w else "fault"}
            for n, kind, w in cases
            if kind == "skipped"
        ]
        record = {
            "note": SAID,
            "code_version": code_version(),
            "commit": git("rev-parse", "--short", "HEAD"),
            "uncommitted_changes": bool(
                git("status", "--porcelain", "--", "gateway", "platform", "models", "web", "tests")
            ),
            "date_utc": datetime.now(UTC).isoformat(timespec="seconds"),
            "machine": machine(),
            "stubbed": ["model layer (stub connection for embed, rerank and answer)"],
            "organisations": len(world.orgs),
            "ordered_pairs": len(world.orgs) * (len(world.orgs) - 1),
            "attempts": dict(sorted(attempts.items())),
            "attempts_total": sum(attempts.values()),
            "leaks_in_storage": leaked,
            "tests": dict(Counter(kind for _, kind, _ in cases)),
            "failed": failed,
            "not_passing_by_design": skipped,
            "checks": by_check(attempts, failed, skipped, leaked),
            "seconds": {"building": round(built), "all": round(time.monotonic() - started)},
        }
    print(SAID)
    print(
        json.dumps(
            {
                k: record[k]
                for k in ("attempts", "attempts_total", "tests", "failed", "leaks_in_storage", "seconds")
            },
            indent=2,
        )
    )
    if not argv:
        out = (
            REPO_ROOT / "evals" / "runs" / "isolation" / f"{record['date_utc'][:10]}-{record['commit']}.json"
        )
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(record, indent=2) + "\n")
        print(f"recorded in {out.relative_to(REPO_ROOT)}")
    return 1 if code or leaked else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
