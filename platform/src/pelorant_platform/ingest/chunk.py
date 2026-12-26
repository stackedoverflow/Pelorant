"""Cuts normalised text into passages that keep their headings and table headers.

A passage is one span of the text, so it can never drop something from its middle. Tables are
cut only between rows, and a repeated header travels in `context`, which is never citable.
"""

import hashlib
import re
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any

from pelorant_platform.parse.text import token_estimate

NAME, VERSION = "blocks", "1"
MAX_TOKENS = 400


def chunker_id(max_tokens: int) -> str:
    # No overlap: a claim is cited from one passage, and packing drops contained ones anyway.
    return f"{NAME}:{VERSION}:{max_tokens}:0"


@dataclass(frozen=True)
class Chunk:
    ordinal: int
    start: int
    end: int
    text: str
    context: str
    page: int | None
    boxes: list[list[int]]
    tokens: int
    sha256: str


@dataclass(frozen=True)
class _Unit:
    start: int
    end: int
    block: dict[str, Any]
    path: tuple[str, ...]  # headings above this unit
    header: str = ""  # table header to repeat when a passage starts here
    heading: bool = False


def _pieces(text: str, start: int, end: int, limit: int) -> Iterator[tuple[int, int]]:
    """Sentences, and for a sentence that is still too long, runs of words."""
    for sentence in re.finditer(r"[^.!?\n]*[.!?\n]+[\s]*|[^.!?\n]+\Z", text[start:end]):
        first, last = start + sentence.start(), start + sentence.end()
        if token_estimate(text[first:last]) <= limit:
            yield first, last
            continue
        width = limit * 2  # characters: comfortably under the limit for any script
        while last - first > width:
            space = text.rfind(" ", first + width // 2, first + width)
            cut = space + 1 if space > 0 else first + width
            yield first, cut
            first = cut
        yield first, last


def _units(text: str, blocks: list[dict[str, Any]], limit: int) -> Iterator[_Unit]:
    headings: list[tuple[int, str]] = []
    caption: dict[str, Any] | None = None
    for n, block in enumerate(blocks):
        path = tuple(title for _, title in headings)
        kind, start, end = block["kind"], block["start"], block["end"]
        if kind == "caption" and n + 1 < len(blocks) and blocks[n + 1]["kind"] == "table":
            caption = block
            continue
        if kind == "heading":
            level = block.get("level", 1)
            headings = [h for h in headings if h[0] < level]
            yield _Unit(start, end, block, tuple(t for _, t in headings), heading=True)
            headings.append((level, text[start:end].lstrip("# ").strip()))
        elif kind == "table":
            rows = block["rows"]
            head = min(block.get("header_rows", 1), len(rows) - 1)
            first = caption["start"] if caption else start
            # The header stays with the first row under it.
            yield _Unit(first, rows[head][1], block, path)
            header = text[first : rows[head - 1][1]] if head else ""
            for row_start, row_end in rows[head + 1 :]:
                yield _Unit(row_start, row_end, block, path, header)
            caption = None
        elif token_estimate(text[start:end]) > limit:
            for piece_start, piece_end in _pieces(text, start, end, limit):
                yield _Unit(piece_start, piece_end, block, path)
        else:
            yield _Unit(start, end, block, path)


def chunk(text: str, blocks: list[dict[str, Any]], title: str, max_tokens: int = MAX_TOKENS) -> list[Chunk]:
    def context(unit: _Unit) -> str:
        line = " > ".join((title, *unit.path))
        return f"{line}\n{unit.header}" if unit.header else line

    groups: list[list[_Unit]] = []
    current: list[_Unit] = []
    size = 0
    for unit in _units(text, blocks, max_tokens - token_estimate(title) - 40):
        cost = token_estimate(text[unit.start : unit.end])
        full = current and size + cost > max_tokens
        # A new section starts a new passage, unless the one in hand is still very short.
        new_section = unit.heading and size >= max_tokens // 4 and not current[-1].heading
        if full or new_section:
            carried: list[_Unit] = []
            while len(current) > 1 and current[-1].heading:
                carried.insert(0, current.pop())
            groups.append(current)
            current = carried
            size = sum(token_estimate(text[u.start : u.end]) for u in current)
        if not current:
            size = token_estimate(context(unit))
        current.append(unit)
        size += cost
    if current:
        groups.append(current)

    out = []
    for ordinal, group in enumerate(groups):
        start, end = group[0].start, group[-1].end
        start += len(text[start:end]) - len(text[start:end].lstrip())
        end -= len(text[start:end]) - len(text[start:end].rstrip())
        if start >= end:
            continue
        said, above = text[start:end], context(group[0])
        sent = f"{above}\n{said}" if above else said
        boxes = list({tuple(u.block["box"]): u.block["box"] for u in group if u.block.get("box")}.values())
        out.append(
            Chunk(
                ordinal,
                start,
                end,
                said,
                above,
                group[0].block.get("page"),
                boxes,
                token_estimate(sent),
                hashlib.sha256(sent.encode()).hexdigest(),
            )
        )
    return out


def sent_text(context: str, text: str) -> str:
    """What is embedded, searched by keyword, reranked and put in the prompt."""
    return f"{context}\n{text}" if context else text


def chunk_id(document_id: object, version: str, parser: str, chunker: str, ordinal: int) -> str:
    return hashlib.sha256(f"{document_id}:{version}:{parser}:{chunker}:{ordinal}".encode()).hexdigest()[:32]


def uncovered(text: str, spans: list[tuple[int, int]]) -> int:
    """Characters other than spaces that no passage holds. Anything above zero is lost text."""
    at, lost = 0, 0
    for start, end in [*sorted(spans), (len(text), len(text))]:
        if start > at:
            lost += len("".join(text[at:start].split()))
        at = max(at, end)
    return lost
