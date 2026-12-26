"""Reads document sources. The PDF and the gold file are both built from this one parse."""

import re
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Any

import yaml

NOTICE = "Fictional document for the Pelorant demo"


class SourceError(Exception):
    def __init__(self, path: Path, line: int, message: str) -> None:
        super().__init__(f"{path}:{line}: {message}")


@dataclass
class Block:
    kind: str  # heading, paragraph, bullet, step, warning or table
    line: int
    text: str = ""  # plain text, exactly as the PDF shows it
    markup: str = ""
    level: int = 0
    marker: str = ""
    table_id: str = ""
    rows: list[list[str]] = field(default_factory=list)  # row 0 is the header


@dataclass
class Document:
    path: Path
    meta: dict[str, Any]
    blocks: list[Block]
    raw: str

    def table(self, table_id: str) -> Block | None:
        return next((b for b in self.blocks if b.table_id == table_id), None)


def plain(text: str) -> str:
    return text.replace("**", "")


def markup(text: str) -> str:
    escaped = text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    return re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", escaped)


def as_date(value: object) -> date | None:
    if isinstance(value, date):
        return value
    try:
        return date.fromisoformat(str(value))
    except ValueError:
        return None


def _cells(line: str) -> list[str]:
    return [c.strip() for c in line.strip().strip("|").split("|")]


UNSUPPORTED = re.compile(r"```|`|!\[|\]\(|</?[a-zA-Z]+[ />]|^#{4,}")
LIST_ITEM = re.compile(r"^(\s*)(?:([-*])|(\d+[.)]))\s+(.*)$")


def parse(path: Path) -> Document:
    raw = path.read_text(encoding="utf-8")
    lines = raw.split("\n")
    if not lines or lines[0] != "---" or "---" not in lines[1:]:
        raise SourceError(path, 1, "front matter must start and end with ---")
    end = lines.index("---", 1)
    try:
        meta = yaml.safe_load("\n".join(lines[1:end]))
    except yaml.YAMLError as error:
        raise SourceError(path, 1, f"front matter is not valid YAML: {error}") from error
    if not isinstance(meta, dict):
        raise SourceError(path, 1, "front matter must be a mapping")

    blocks: list[Block] = []
    open_block: Block | None = None  # paragraph, list item or warning that may wrap onto more lines
    i = end + 1
    while i < len(lines):
        line, number = lines[i], i + 1
        stripped = line.strip()
        if UNSUPPORTED.search(line):
            raise SourceError(path, number, "unsupported Markdown (code, link, image, HTML or #### heading)")
        item = LIST_ITEM.match(line)
        if not stripped:
            open_block = None
        elif stripped.startswith("#"):
            marks, _, title = stripped.partition(" ")
            blocks.append(Block("heading", number, plain(title), markup(title), level=len(marks)))
            open_block = None
        elif stripped.startswith("Table:"):
            parts = stripped.split(None, 2)
            top = i + 1
            while top < len(lines) and not lines[top].strip():
                top += 1
            if len(parts) < 3 or top + 1 >= len(lines) or not lines[top].startswith("|"):
                raise SourceError(path, number, "expected 'Table: <id> <caption>' just above a pipe table")
            if not re.fullmatch(r"[\s|:-]+", lines[top + 1]):
                raise SourceError(path, top + 2, "the second table line must be the |---| divider")
            rows = [_cells(lines[top])]
            j = top + 2
            while j < len(lines) and lines[j].startswith("|"):
                rows.append(_cells(lines[j]))
                if len(rows[-1]) != len(rows[0]):
                    cells = f"row has {len(rows[-1])} cells, header has {len(rows[0])}"
                    raise SourceError(path, j + 1, cells)
                j += 1
            if len(rows) < 2:
                raise SourceError(path, number, "table has no data rows")
            if any(b.table_id == parts[1] for b in blocks):
                raise SourceError(path, number, f"table_id {parts[1]} is used twice")
            blocks.append(
                Block("table", number, plain(parts[2]), markup(parts[2]), table_id=parts[1],
                      rows=[[plain(c) for c in r] for r in rows])
            )
            open_block = None
            i = j
            continue
        elif stripped.startswith("|"):
            raise SourceError(path, number, "table has no 'Table:' caption line just above it")
        elif stripped.startswith(">"):
            body = stripped[1:].strip()
            if open_block and open_block.kind == "warning":
                open_block.text += " " + plain(body)
                open_block.markup += " " + markup(body)
            else:
                open_block = Block("warning", number, plain(body), markup(body))
                blocks.append(open_block)
        elif item:
            indent, bullet, step, body = item.groups()
            open_block = Block("bullet" if bullet else "step", number, plain(body), markup(body),
                               level=1 if indent else 0, marker="•" if bullet else step)
            blocks.append(open_block)
        elif open_block:
            open_block.text += " " + plain(stripped)
            open_block.markup += " " + markup(stripped)
        else:
            open_block = Block("paragraph", number, plain(stripped), markup(stripped))
            blocks.append(open_block)
        i += 1
    return Document(path, meta, blocks, raw)


def normalise(text: str) -> str:
    """Folds layout differences so a quote can be written as raw Markdown or as the visible words."""
    kept = []
    for line in text.replace("**", "").split("\n"):
        line = re.sub(r"^\s*>\s?", "", line.strip())
        line = re.sub(r"^#+\s+", "", line)
        if re.fullmatch(r"[\s|:-]*", line):
            continue
        if line.startswith("|"):
            line = line.strip("|")
        kept.append(re.sub(r"\s*\|\s*", " | ", line))
    return " ".join(" ".join(kept).split())


def quoted(quote: str, doc: Document) -> bool:
    needle = normalise(quote)
    return bool(needle) and needle in normalise(doc.raw)
