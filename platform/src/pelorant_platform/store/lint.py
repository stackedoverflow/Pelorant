"""Fails when Qdrant is reached from outside `store/`, or without a tenant inside it.

`python -m pelorant_platform.store.lint` prints what it finds; a test runs it on every build.
"""

import ast
import sys
from pathlib import Path

PACKAGE = Path(__file__).resolve().parents[1]
# Opening, naming and closing the connection touch no tenant's points.
_NO_DATA = {"__init__", "from_env", "close"}


def problems(name: str, source: str) -> list[str]:
    tree = ast.parse(source)
    found = []
    inside = name.startswith("store/")
    for node in ast.walk(tree):
        line = getattr(node, "lineno", 0)
        if not inside:
            imported = []
            if isinstance(node, ast.Import):
                imported = [a.name for a in node.names]
            elif isinstance(node, ast.ImportFrom):
                imported = [node.module or ""]
            elif isinstance(node, ast.Constant) and node.value == "qdrant_client":
                imported = ["qdrant_client"]
            if any(m.split(".")[0] == "qdrant_client" for m in imported):
                found.append(f"{name}:{line}: Qdrant is used outside store/")
            if (
                isinstance(node, ast.Attribute)
                and node.attr == "_client"
                and "vectors" in ast.unparse(node.value)
            ):
                found.append(f"{name}:{line}: reaches past the scoped client")
        elif isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef) and node.name not in _NO_DATA:
            calls = any(isinstance(n, ast.Attribute) and n.attr == "_client" for n in ast.walk(node))
            params = [*node.args.posonlyargs, *node.args.args, *node.args.kwonlyargs]
            scoped = any(p.annotation and ast.unparse(p.annotation) == "Tenant" for p in params)
            if calls and not scoped:
                found.append(f"{name}:{node.lineno}: {node.name} calls Qdrant without a Tenant")
    return found


def check(package: Path = PACKAGE) -> list[str]:
    return [
        p
        for path in sorted(package.rglob("*.py"))
        for p in problems(path.relative_to(package).as_posix(), path.read_text(encoding="utf-8"))
    ]


if __name__ == "__main__":
    found = check()
    print("\n".join(found) or "Qdrant is used only in store/, and every call takes a tenant.")
    sys.exit(1 if found else 0)
