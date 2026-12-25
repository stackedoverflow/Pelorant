"""Check every component in docs/stack.md: archived, withdrawn or deprecated fails; newer releases are listed."""

import json
import re
import subprocess
import sys
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

ROW = re.compile(r"^\| \[([^\]]+)\]\(https://github\.com/([\w.-]+/[\w.-]+)\) \| ([\w.]+)")
KINDS = {
    "Rust libraries": "rust",
    "Python libraries": "python",
    "Web libraries": "npm",
    "Services": "service",
}


def fetch(url: str) -> Any:
    request = urllib.request.Request(url, headers={"User-Agent": "stack-check"})
    with urllib.request.urlopen(request, timeout=30) as reply:
        return json.load(reply)


def check(item: tuple[str, str, str, str]) -> tuple[str, list[str], str]:
    """Return the name, its problems, and the newest version if ours is older."""
    kind, name, repo, version = item
    bad, newest = [], ""
    try:
        reply = subprocess.run(
            ["gh", "api", f"repos/{repo}", "--jq", ".archived"], capture_output=True, text=True, check=False
        )
        if reply.returncode:
            bad.append("could not read its repository")
        elif reply.stdout.strip() == "true":
            bad.append("ARCHIVED")
        if kind == "rust":
            data = fetch(f"https://crates.io/api/v1/crates/{name}")
            newest = data["crate"]["max_stable_version"]
            ours = next((v for v in data["versions"] if v["num"] == version), None)
            bad += ["version not found"] if ours is None else ["WITHDRAWN"] if ours["yanked"] else []
        elif kind == "python":
            newest = fetch(f"https://pypi.org/pypi/{name}/json")["info"]["version"]
            bad += (
                ["WITHDRAWN"]
                if fetch(f"https://pypi.org/pypi/{name}/{version}/json")["info"]["yanked"]
                else []
            )
        elif kind == "npm":
            data = fetch("https://registry.npmjs.org/" + urllib.parse.quote(name, safe="@"))
            newest = data["dist-tags"]["latest"]
            bad += ["DEPRECATED"] if data["versions"][version].get("deprecated") else []
    except Exception as error:  # any failure means "not checked", which must not look like a pass
        bad.append(f"not checked: {type(error).__name__}")
    return name, bad, newest if newest != version else ""


def main() -> int:
    kind, items = "", []
    for line in (Path(__file__).parent.parent / "docs/stack.md").read_text().splitlines():
        if line.startswith("## "):
            kind = next((v for k, v in KINDS.items() if line[3:].startswith(k)), "")
        elif kind and (row := ROW.match(line)):
            items.append((kind, *row.groups()))
    with ThreadPoolExecutor(8) as pool:
        results = list(pool.map(check, items))
    for name, _, newest in results:
        if newest:
            print(f"newer release: {name} {newest}")
    failed = [(name, bad) for name, bad, _ in results if bad]
    for name, bad in failed:
        print(f"PROBLEM: {name}: {', '.join(bad)}")
    print(f"Checked {len(results)} components, {len(failed)} with problems.")
    return 1 if failed or not results else 0


if __name__ == "__main__":
    sys.exit(main())
