"""Fail when code reaches past a boundary: providers, the vector store, file storage or the parser.

Each vendor may be used only in the folders listed for it (SPEC 3 and 3.1).
"""

import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CODE = {".rs", ".py", ".ts", ".tsx", ".js", ".toml", ".sh", ".yaml", ".yml", ".css"}
SKIP = ("contracts/", "docs/", "fixtures/", "scripts/")
RULES: list[tuple[str, str, tuple[str, ...]]] = [
    (
        "model provider",
        r"(?i)open_?ai|anthropic|gemini|mistral|cohere|gpt-\d|litellm|tiktoken|api\.[a-z]+\.com",
        ("models/", "config/models.toml", "Cargo.lock", "deny.toml", "compose.yaml"),
    ),
    ("provider key", r"OPENAI_API_KEY|key_env", ("models/", "config/models.toml", "compose.yaml")),
    (
        "vector store",
        r"qdrant_client|use qdrant|QdrantClient",
        ("gateway/src/store/", "gateway/tests/", "platform/src/pelorant_platform/store/", "platform/tests/"),
    ),
    (
        "file storage",
        r"\bboto3\b|aws_sdk_s3|aioboto",
        ("gateway/src/files/", "platform/src/pelorant_platform/files/", "platform/tests/"),
    ),
    (
        "document parser",
        r"\bdocling\b|pypdfium2",
        ("platform/src/pelorant_platform/parse/", "platform/tests/"),
    ),
]
MANIFESTS = {"pyproject.toml", "Cargo.toml"}


def problems(name: str, text: str) -> list[str]:
    """Return one message per line that breaks a rule."""
    found = []
    for what, pattern, allowed in RULES:
        if name.startswith(allowed) or (Path(name).name in MANIFESTS and what != "model provider"):
            continue
        for number, line in enumerate(text.splitlines(), 1):
            if re.search(pattern, line):
                found.append(f"{name}:{number}: {what} used outside {', '.join(allowed)}")
    return found


def main() -> int:
    files = subprocess.run(
        ["git", "ls-files", "-co", "--exclude-standard"], cwd=ROOT, capture_output=True, text=True, check=True
    ).stdout.split("\n")
    wanted = [
        f for f in files if f and Path(f).suffix in CODE and not f.startswith(SKIP) and (ROOT / f).is_file()
    ]
    found = [p for f in wanted for p in problems(f, (ROOT / f).read_text(encoding="utf-8", errors="replace"))]
    # A checker that can't fail proves nothing, so prove it catches a planted line first.
    if not problems("gateway/src/x.rs", 'let m = "gpt-6-luna";') or not problems(
        "platform/src/pelorant_platform/api.py", "import qdrant_client"
    ):
        print("The boundary checker itself is broken: it missed a planted violation.")
        return 2
    print("\n".join(found) or f"Boundaries hold in {len(wanted)} files.")
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
