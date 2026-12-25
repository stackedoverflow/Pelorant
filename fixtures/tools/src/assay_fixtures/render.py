"""Writes one PDF and one gold file per document version, both from the parsed source."""

import argparse
import hashlib
import json
from collections.abc import Iterable
from pathlib import Path
from typing import Any

from reportlab import rl_config
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase.pdfmetrics import stringWidth
from reportlab.pdfgen.canvas import Canvas
from reportlab.platypus import (
    CondPageBreak,
    Flowable,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

from . import domain as dom
from .fonts import register
from .source import NOTICE, Block, Document, parse

FOOTER = f"{NOTICE}. Not for real-world use."
MARGIN = 20 * mm
WIDTH = A4[0] - 2 * MARGIN
INK = colors.HexColor("#1a1f24")
RULE = colors.HexColor("#8b949c")
BAND = colors.HexColor("#e8ebee")


def _style(name: str, size: float, **extra: Any) -> ParagraphStyle:
    values: dict[str, Any] = {"fontName": "Vera", "fontSize": size, "leading": size * 1.42,
                              "textColor": INK, "spaceAfter": 5} | extra
    return ParagraphStyle(name, **values)


BODY = _style("body", 9.5)
TITLE = _style("title", 17, fontName="Vera-Bold", spaceAfter=3)
META = _style("meta", 8, textColor=colors.HexColor("#55606a"), spaceAfter=10)
HEADINGS = {
    n: _style(f"h{n}", size, fontName="Vera-Bold", spaceBefore=before, keepWithNext=1)
    for n, size, before in ((1, 13, 10), (2, 11.5, 9), (3, 10, 6))
}
LISTS = {level: _style(f"list{level}", 9.5, leftIndent=20 + 16 * level, bulletIndent=2 + 16 * level,
                       bulletFontName="Vera", spaceAfter=3) for level in (0, 1)}
WARNING = _style("warning", 9.5, borderColor=INK, borderWidth=1.2, borderPadding=6, leftIndent=8,
                 rightIndent=8, spaceBefore=8, spaceAfter=12)
CAPTION = _style("caption", 8.5, fontName="Vera-Bold", spaceBefore=6, spaceAfter=3)


def _tracked(base: type, pages: list[int], **kwargs: Any) -> type:
    """A flowable class that records the pages it lands on. Split parts keep the class."""

    def drawOn(self: Any, canvas: Canvas, x: float, y: float, _sW: float = 0) -> None:
        if canvas.getPageNumber() not in pages:
            pages.append(canvas.getPageNumber())
        base.drawOn(self, canvas, x, y, _sW)  # type: ignore[attr-defined]

    return type(f"Tracked{base.__name__}", (base,), {"drawOn": drawOn} | kwargs)


def column_widths(rows: list[list[str]], size: float) -> list[float]:
    """Never narrower than the longest word, so a part number is never broken across lines."""
    least, want = [], []
    for column in zip(*rows, strict=True):
        texts = [(c, "Vera-Bold" if n == 0 else "Vera") for n, c in enumerate(column)]
        least.append(max(stringWidth(w, f, size) for c, f in texts for w in c.split() or [""]) + 10)
        want.append(max(stringWidth(c, f, size) for c, f in texts) + 10)
    if sum(want) <= WIDTH:
        return [w * WIDTH / sum(want) for w in want] if sum(want) > WIDTH * 0.6 else want
    if sum(least) > WIDTH:
        raise ValueError("table is too wide for the page")
    spare = WIDTH - sum(least)
    extra = [w - m for w, m in zip(want, least, strict=True)]
    return [m + spare * e / sum(extra) for m, e in zip(least, extra, strict=True)]


def _table(block: Block, pages: list[int]) -> Flowable:
    size = 8.5
    try:
        widths = column_widths(block.rows, size)
    except ValueError:
        size = 7.5
        widths = column_widths(block.rows, size)
    cell = _style("cell", size, spaceAfter=0, splitLongWords=0)
    head = _style("head", size, spaceAfter=0, splitLongWords=0, fontName="Vera-Bold")
    data = [[Paragraph(c.replace("&", "&amp;").replace("<", "&lt;"), head if n == 0 else cell) for c in row]
            for n, row in enumerate(block.rows)]
    table: Table = _tracked(Table, pages)(data, colWidths=widths, repeatRows=1, hAlign="LEFT")
    table.setStyle(TableStyle([
        ("GRID", (0, 0), (-1, -1), 0.5, RULE), ("BACKGROUND", (0, 0), (-1, 0), BAND),
        ("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 5),
        ("RIGHTPADDING", (0, 0), (-1, -1), 5), ("TOPPADDING", (0, 0), (-1, -1), 3),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
    ]))
    return table


def meta_line(meta: dict[str, Any]) -> str:
    access = meta["access"] if isinstance(meta["access"], list) else [meta["access"]]
    return (f"Document {meta['doc_id']}, version {meta['version']}. In force from "
            f"{meta['effective_from']:%-d %B %Y}. Access: {', '.join(access)}.")


def build(source: Document, out: Path) -> dict[str, Any]:
    """Writes the PDF to `out` and returns its gold record."""
    register()
    meta = source.meta
    header = f"Halden Rail  |  {meta['doc_id']}  |  Version {meta['version']}" \
        if "halden-rail" in source.path.parts else f"{meta['doc_id']}  |  Version {meta['version']}"
    story: list[Flowable] = []
    records: list[dict[str, Any]] = []

    def text_block(kind: str, text: str, markup: str, style: ParagraphStyle, **bullet: str) -> None:
        pages: list[int] = []
        story.append(_tracked(Paragraph, pages)(markup, style, **bullet))
        records.append({"kind": kind, "text": text, "pages": pages})

    text_block("title", meta["title"], str(meta["title"]).replace("&", "&amp;"), TITLE)
    text_block("meta", meta_line(meta), meta_line(meta), META)
    after: list[Block | None] = [*source.blocks[1:], None]
    built: dict[str, tuple[Flowable, list[int], float]] = {}
    for block in source.blocks:
        if block.kind == "table":
            pages: list[int] = []
            table = _table(block, pages)
            height = table.wrap(WIDTH, A4[1])[1]
            # A short table moves to the next page whole; a long one may split after a few rows.
            built[block.table_id] = (table, pages, height + 10 * mm if height < 90 * mm else 28 * mm)
    previous = ""
    for block, following in zip(source.blocks, after, strict=True):
        # keepWithNext would push a long table to a new page, so reserve room ahead of it instead.
        if block.kind == "heading" and following and following.kind == "table":
            story.append(CondPageBreak(built[following.table_id][2] + 12 * mm))
        if previous in ("bullet", "step") and block.kind not in ("bullet", "step"):
            story.append(Spacer(1, 4))
        previous = block.kind
        if block.kind == "table":
            table, pages, room = built[block.table_id]
            story.append(CondPageBreak(room))
            caption = f"Table {block.table_id}. {block.text}"
            text_block("table_caption", caption, f"Table {block.table_id}. {block.markup}", CAPTION)
            story += [table, Spacer(1, 8)]
            records.append({"kind": "table", "table_id": block.table_id, "caption": block.text,
                            "rows": block.rows, "pages": pages})
        elif block.kind == "heading":
            text_block("heading", block.text, block.markup, HEADINGS[min(block.level, 3)])
            records[-1]["level"] = block.level
        elif block.kind in ("bullet", "step"):
            text_block(block.kind, block.text, block.markup, LISTS[block.level], bulletText=block.marker)
            records[-1] |= {"marker": block.marker, "level": block.level}
        else:
            text_block(block.kind, block.text, block.markup, WARNING if block.kind == "warning" else BODY)

    total = [0]

    def furniture(canvas: Canvas, _doc: Any) -> None:
        total[0] = canvas.getPageNumber()
        canvas.saveState()
        canvas.setFillColor(INK)
        canvas.setStrokeColor(RULE)
        canvas.setLineWidth(0.5)
        canvas.setFont("Vera", 8)
        canvas.drawString(MARGIN, A4[1] - 12 * mm, header)
        canvas.drawRightString(A4[0] - MARGIN, A4[1] - 12 * mm, str(meta["title"]))
        canvas.line(MARGIN, A4[1] - 14 * mm, A4[0] - MARGIN, A4[1] - 14 * mm)
        canvas.line(MARGIN, 15 * mm, A4[0] - MARGIN, 15 * mm)
        canvas.drawString(MARGIN, 10 * mm, FOOTER)
        canvas.drawRightString(A4[0] - MARGIN, 10 * mm, f"Page {canvas.getPageNumber()}")
        canvas.restoreState()

    rl_config.invariant = 1
    out.parent.mkdir(parents=True, exist_ok=True)
    SimpleDocTemplate(
        str(out), pagesize=A4, leftMargin=MARGIN - 6, rightMargin=MARGIN - 6, topMargin=20 * mm,
        bottomMargin=20 * mm, title=str(meta["title"]), author=NOTICE,
    ).build(story, onFirstPage=furniture, onLaterPages=furniture)
    return gold(source, records, header, total[0], out)


def _lines(records: Iterable[dict[str, Any]]) -> Iterable[str]:
    for record in records:
        if record["kind"] == "table":
            yield from (" | ".join(row) for row in record["rows"])
        elif record["kind"] == "step" or record["kind"] == "bullet":
            yield f"{record['marker']} {record['text']}"
        else:
            yield record["text"]


def gold(source: Document, records: list[dict[str, Any]], header: str, pages: int,
         pdf: Path) -> dict[str, Any]:
    tables = [
        {"table_id": r["table_id"], "caption": r["caption"], "pages": r["pages"],
         "row_count": len(r["rows"]), "column_count": len(r["rows"][0]),
         "cells": [{"row": i, "column": j, "header": i == 0, "text": text}
                   for i, row in enumerate(r["rows"]) for j, text in enumerate(row)]}
        for r in records if r["kind"] == "table"
    ]
    return {
        "doc_id": source.meta["doc_id"], "version": source.meta["version"], "title": source.meta["title"],
        "page_count": pages, "pdf_sha256": hashlib.sha256(pdf.read_bytes()).hexdigest(),
        "page_header": [header, source.meta["title"]], "page_footer": [FOOTER, "Page {n}"],
        # Reading order without running headers, footers or table header rows repeated on later pages.
        "text": "\n".join(_lines(records)),
        "blocks": [{k: v for k, v in r.items() if k != "rows"} for r in records],
        "tables": tables,
    }


def render_domain(domain: Path, build_root: Path) -> int:
    out = build_root / domain.parent.name / domain.name
    count = 0
    for path in sorted((domain / "docs").glob("*.md")):
        record = build(parse(path), out / f"{path.stem}.pdf")
        (out / f"{path.stem}.gold.json").write_text(
            json.dumps(record, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
        count += 1
    return count


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Render fixture documents to PDF with gold files")
    parser.add_argument("domains", nargs="*", help="domain folders (default: all)")
    parser.add_argument("--out", type=Path, default=dom.FIXTURES / "build")
    args = parser.parse_args(argv)
    for domain in dom.find_domains(args.domains):
        print(f"{domain.parent.name}/{domain.name}: rendered {render_domain(domain, args.out)} PDFs")
