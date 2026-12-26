"""Parses one file in its own process: `python -m pelorant_platform.parse.child <type> <file> <result>`.

The parent limits its time and memory and gives it no secrets. Network calls are refused here,
and every model is read from a folder filled at build time.
"""

import json
import os
import re
import resource
import sys
import zipfile
from collections import Counter
from collections.abc import Iterable
from io import BytesIO
from pathlib import Path
from typing import Any
from xml.etree import ElementTree

from .text import (
    DOCX,
    PDF,
    Problem,
    agreement,
    find_span,
    missing_words,
    normalise,
    problem,
    text_problems,
    words,
)

MAX_PAGES = 500
MAX_CHARS = 5_000_000
# A table row longer than this can't be read whole by the reranker.
LONG_ROW_CHARS = 1_600


class Failed(Exception):
    pass


Block = dict[str, Any]
# A docling object: its types are only importable where docling is used.
DoclingItem = Any


class Builder:
    """The normalised text and where each block sits in it."""

    def __init__(self) -> None:
        self.parts: list[str] = []
        self.length = 0
        self.blocks: list[Block] = []

    def add(
        self, kind: str, text: str, page: int | None = None, box: list[int] | None = None, **extra: object
    ) -> Block | None:
        text = normalise(text)
        if not text.strip():
            return None
        if self.parts:
            self.parts.append("\n\n")
            self.length += 2
        block = {
            "kind": kind,
            "start": self.length,
            "end": self.length + len(text),
            "page": page,
            "box": box,
            **extra,
        }
        self.parts.append(text)
        self.length += len(text)
        if self.length > MAX_CHARS:
            raise Failed("too_much_text")
        self.blocks.append(block)
        return block

    def table(self, rows: list[str], header_rows: int, page: int | None, box: list[int] | None) -> None:
        rows = [normalise(row).replace("\n", " ") for row in rows]
        block = self.add("table", "\n".join(rows), page, box)
        if block is None:
            return
        at, spans = block["start"], []
        for row in rows:
            spans.append([at, at + len(row)])
            at += len(row) + 1
        block["rows"] = spans
        block["header_rows"] = header_rows

    @property
    def text(self) -> str:
        return "".join(self.parts)


def _box(bbox: DoclingItem, size: DoclingItem, page: int) -> list[int]:
    top_left = bbox.to_top_left_origin(size.height)

    def mil(value: float, whole: float) -> int:
        return max(0, min(1000, round(value * 1000 / whole)))

    return [
        page,
        mil(top_left.l, size.width),
        mil(top_left.t, size.height),
        mil(top_left.r, size.width),
        mil(top_left.b, size.height),
    ]


def docling(
    path: Path, media_type: str, models: Path
) -> tuple[Builder, dict[int, tuple[float, float]], Counter[str]]:
    from docling.datamodel.accelerator_options import AcceleratorDevice, AcceleratorOptions
    from docling.datamodel.base_models import ConversionStatus, InputFormat
    from docling.datamodel.pipeline_options import PdfPipelineOptions
    from docling.document_converter import DocumentConverter, PdfFormatOption
    from docling_core.types.doc.common.content_layer import ContentLayer
    from docling_core.types.doc.items.table.table import TableItem
    from docling_core.types.doc.items.text import ListItem, SectionHeaderItem, TitleItem
    from docling_core.types.doc.labels import DocItemLabel

    options = PdfPipelineOptions(
        artifacts_path=models,
        do_ocr=False,
        do_table_structure=True,
        enable_remote_services=False,
        allow_external_plugins=False,
        accelerator_options=AcceleratorOptions(device=AcceleratorDevice.CPU, num_threads=4),
    )
    converter = DocumentConverter(
        allowed_formats=[InputFormat.PDF, InputFormat.DOCX],
        format_options={InputFormat.PDF: PdfFormatOption(pipeline_options=options)},
    )
    result = converter.convert(path, raises_on_error=False)
    # A partial result has lost something, so it is a failure, not a smaller document.
    if result.status is not ConversionStatus.SUCCESS:
        raise Failed("unreadable_file")
    document = result.document
    sizes = {n: (p.size.width, p.size.height) for n, p in document.pages.items()}
    built = Builder()
    furniture: set[str] = set()
    repeats: Counter[str] = Counter()
    done: set[str] = set()

    def place(item: DoclingItem) -> tuple[int | None, list[int] | None]:
        if not item.prov or item.prov[0].page_no not in document.pages:
            return None, None
        number = item.prov[0].page_no
        return number, _box(item.prov[0].bbox, document.pages[number].size, number)

    layers = set(ContentLayer)
    for item, _level in document.iterate_items(
        with_groups=False, traverse_pictures=True, included_content_layers=layers
    ):
        if item.self_ref in done:
            continue
        if isinstance(item, TableItem):
            for ref in item.captions:
                caption = ref.resolve(document)
                done.add(caption.self_ref)
                built.add("caption", caption.text, *place(caption))
            rows, header = [], 0
            for n, row in enumerate(item.data.grid):
                cells, previous = [], None
                for cell in row:
                    # A merged cell repeats across the grid; write it once.
                    if previous is None or cell != previous:
                        cells.append(" ".join(cell.text.split()))
                    previous = cell
                rows.append(" | ".join(cells))
                if n == header and any(c.column_header for c in row):
                    header += 1
            built.table(rows, header or 1, *place(item))
            continue
        text = getattr(item, "text", "")
        if not text:
            continue
        # A running header or footer is kept once, so nothing unique in it is lost.
        if item.content_layer is ContentLayer.FURNITURE:
            if text in furniture:
                repeats += words(text)
                continue
            furniture.add(text)
        page, box = place(item)
        if isinstance(item, TitleItem):
            built.add("heading", text, page, box, level=1)
        elif isinstance(item, SectionHeaderItem):
            built.add("heading", text, page, box, level=item.level + 1)
        elif isinstance(item, ListItem):
            built.add("list_item", f"{item.marker or '-'} {text}", page, box)
        else:
            kind = "caption" if getattr(item, "label", None) == DocItemLabel.CAPTION else "paragraph"
            built.add(kind, text, page, box)
    return built, sizes, repeats


def markdown(source: str) -> Builder:
    """The file's own text is the parsed text, so nothing can go missing; only blocks are found."""
    text = normalise(source)
    built = Builder()
    built.parts, built.length = [text], len(text)
    if built.length > MAX_CHARS:
        raise Failed("too_much_text")
    lines, at = [], 0
    for line in text.split("\n"):
        lines.append((at, at + len(line), line))
        at += len(line) + 1
    group: list[tuple[int, int, str]] = []

    def flush() -> None:
        if not group:
            return
        start, end = group[0][0], group[-1][1]
        first = group[0][2].lstrip()
        kind = (
            "table"
            if first.startswith("|")
            else "list_item"
            if re.match(r"([-*+]|\d+[.)]) ", first)
            else "paragraph"
        )
        block: Block = {"kind": kind, "start": start, "end": end, "page": None, "box": None}
        if kind == "table":
            block["rows"] = [[s, e] for s, e, _ in group]
            block["header_rows"] = 2 if len(group) > 1 and set(group[1][2]) <= set("|-: ") else 1
        built.blocks.append(block)
        group.clear()

    for start, end, line in lines:
        if not line.strip():
            flush()
            continue
        if heading := re.match(r"(#{1,6}) ", line):
            flush()
            built.blocks.append(
                {
                    "kind": "heading",
                    "start": start,
                    "end": end,
                    "page": None,
                    "box": None,
                    "level": len(heading[1]),
                }
            )
            continue
        if group and group[0][2].lstrip().startswith("|") != line.lstrip().startswith("|"):
            flush()
        group.append((start, end, line))
    flush()
    return built


_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
_WP = "{http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing}"
_DOCX_PARTS = re.compile(r"word/(document|header\d*|footer\d*|footnotes|endnotes)\.xml")


def docx_plain(data: bytes) -> tuple[str, list[str], int]:
    """Every run of text in the file, the runs marked hidden, and the number of large pictures."""
    paragraphs: list[str] = []
    hidden: list[str] = []
    pictures = 0
    seen_edges: set[str] = set()
    with zipfile.ZipFile(BytesIO(data)) as archive:
        for name in sorted(archive.namelist()):
            if not _DOCX_PARTS.fullmatch(name):
                continue
            xml = archive.read(name)
            # No entity of ours needs a DTD, and one could be used to blow up memory.
            if b"<!DOCTYPE" in xml or b"<!ENTITY" in xml:
                raise Failed("unreadable_file")
            root = ElementTree.fromstring(xml)  # noqa: S314 (no DTD, checked above)
            # A picture larger than about a quarter of a page, in EMUs.
            pictures += sum(
                int(e.get("cx", "0")) * int(e.get("cy", "0")) > 1.6e13 for e in root.iter(f"{_WP}extent")
            )
            for paragraph in root.iter(f"{_W}p"):
                runs = []
                for run in paragraph.iter(f"{_W}r"):
                    said = "".join(
                        (t.text or "") if t.tag == f"{_W}t" else " "
                        for t in run
                        if t.tag in (f"{_W}t", f"{_W}tab", f"{_W}br")
                    )
                    runs.append(said)
                    properties = run.find(f"{_W}rPr")
                    if said.strip() and properties is not None and _is_hidden(properties):
                        hidden.append(said)
                line = "".join(runs)
                if "header" in name or "footer" in name:
                    if line in seen_edges:
                        continue
                    seen_edges.add(line)
                if line.strip():
                    paragraphs.append(line)
    return "\n".join(paragraphs), hidden, pictures


def _is_hidden(properties: ElementTree.Element) -> bool:
    vanish = properties.find(f"{_W}vanish")
    if vanish is not None and vanish.get(f"{_W}val") not in ("0", "false"):
        return True
    colour = properties.find(f"{_W}color")
    size = properties.find(f"{_W}sz")
    white = colour is not None and colour.get(f"{_W}val", "").upper() == "FFFFFF"
    tiny = size is not None and int(size.get(f"{_W}val", "24")) <= 4  # half points
    return white or tiny


def pdf_pages(path: Path) -> list[dict[str, Any]]:
    """The plain parser: pdfium's text per page, the text a person can't see, and the pictures."""
    import ctypes

    import pypdfium2 as pdfium  # type: ignore[import-untyped]
    import pypdfium2.raw as raw  # type: ignore[import-untyped]

    try:
        document = pdfium.PdfDocument(path)
    except pdfium.PdfiumError as error:
        raise Failed("encrypted_or_damaged") from error
    if len(document) > MAX_PAGES:
        raise Failed("too_many_pages")
    pages = []
    for number in range(len(document)):
        page = document[number]
        width, height = page.get_size()
        textpage = page.get_textpage()
        text = textpage.get_text_bounded()
        hidden: list[str] = []
        picture_area = 0.0
        for thing in page.get_objects(textpage=textpage):
            kind = raw.FPDFPageObj_GetType(thing)
            if kind == raw.FPDF_PAGEOBJ_IMAGE:
                left, bottom, right, top = thing.get_bounds()
                picture_area += max(0.0, right - left) * max(0.0, top - bottom)
            if kind != raw.FPDF_PAGEOBJ_TEXT:
                continue
            size = ctypes.c_float()
            raw.FPDFTextObj_GetFontSize(thing, size)
            matrix = thing.get_matrix()
            colour = [ctypes.c_uint() for _ in range(4)]
            raw.FPDFPageObj_GetFillColor(thing, *colour)
            red, green, blue, alpha = (c.value for c in colour)
            left, bottom, right, top = thing.get_bounds()
            if (
                raw.FPDFTextObj_GetTextRenderMode(thing) == raw.FPDF_TEXTRENDERMODE_INVISIBLE
                or alpha == 0
                or min(red, green, blue) >= 250
                or size.value * abs(matrix.d or matrix.b) < 2
                or right < 0
                or top < 0
                or left > width
                or bottom > height
            ):
                length = raw.FPDFTextObj_GetText(thing, textpage, None, 0)
                buffer = (ctypes.c_ushort * (length // 2 + 1))()
                raw.FPDFTextObj_GetText(thing, textpage, buffer, length)
                said = bytes(buffer)[: max(0, length - 2)].decode("utf-16-le", "replace")
                if said.strip():
                    hidden.append(said)
        pages.append(
            {
                "width": width,
                "height": height,
                "text": text,
                "hidden": hidden,
                "picture_bp": min(10_000, int(picture_area * 10_000 / (width * height or 1))),
            }
        )
    return pages


def _hidden_problems(text: str, hidden: Iterable[str], page: int | None) -> list[Problem]:
    runs = list(hidden)
    if not runs:
        return []
    return [
        problem(
            "hidden_text",
            f"{len(runs)} pieces of text a reader would not see (white, tiny, off the page or marked hidden). "
            "They are kept and can be quoted. Check that they belong in this document.",
            page,
            find_span(text, " ".join(runs[:3])) or find_span(text, runs[0]),
        )
    ]


def parse(media_type: str, path: Path, models: Path) -> Block:
    data = path.read_bytes()
    problems: list[Problem] = []
    pages: list[dict[str, Any]] = []
    repeats: Counter[str] = Counter()  # running headers and footers left out on purpose
    if media_type == PDF:
        seen = pdf_pages(path)
        built, sizes, repeats = docling(path, media_type, models)
        text = built.text
        for n, page in enumerate(seen, 1):
            here = [b for b in built.blocks if b["page"] == n]
            spans = [(b["start"], b["end"]) for b in here]
            own = Counter[str]()
            for start, end in spans:
                own += words(text[start:end])
            plain_words = words(page["text"])
            count = sum(own.values())
            pages.append(
                {
                    "page": n,
                    "start": min((s for s, _ in spans), default=0),
                    "end": max((e for _, e in spans), default=0),
                    "width": round(sizes.get(n, (page["width"], 0))[0]),
                    "height": round(sizes.get(n, (0, page["height"]))[1]),
                    "words": count,
                }
            )
            few = sum(plain_words.values()) < 10
            if page["picture_bp"] >= 2_500:
                problems.append(
                    problem(
                        "scanned_page",
                        "This page is mostly a picture and nothing reads pictures here. Upload a copy with real text."
                        if few
                        else "A large picture on this page may hold text that was not read.",
                        n,
                    )
                )
            elif not plain_words and not own:
                problems.append(problem("empty_page", "No text was found on this page.", n))
            # Repeated headers and footers were left out here on purpose, so they don't count.
            if found := agreement(own, plain_words - repeats, n):
                problems.append(found)
            problems += _hidden_problems(text, page["hidden"], n)
        plain = normalise("\n\n".join(p["text"] for p in seen))
    elif media_type == DOCX:
        plain, hidden, pictures = docx_plain(data)
        plain = normalise(plain)
        built, _, repeats = docling(path, media_type, models)
        text = built.text
        repeats = Counter()  # the plain reader already keeps each header and footer once
        if found := agreement(words(text), words(plain), None):
            problems.append(found)
        if pictures:
            problems.append(
                problem("scanned_page", f"{pictures} large pictures may hold text that was not read.")
            )
        problems += _hidden_problems(text, hidden, None)
    else:
        try:
            source = data.decode("utf-8-sig")
        except UnicodeDecodeError as error:
            raise Failed("unreadable_file") from error
        built = markdown(source)
        text = plain = built.text
        comments = re.findall(r"<!--(.*?)-->", text, re.DOTALL)
        problems += _hidden_problems(text, comments, None)
    if not text.strip():
        problems.append(problem("empty_page", "No text was found in this file."))
    for block in built.blocks:
        if block["kind"] != "table":
            continue
        if any(e - s > LONG_ROW_CHARS for s, e in block["rows"]):
            problems.append(
                problem(
                    "broken_table",
                    "A table row is too long to be ranked whole. Check how the table was read.",
                    block["page"],
                    (block["start"], block["end"]),
                )
            )
        elif not re.search(r"\w", text[block["start"] : block["end"]]):
            problems.append(
                problem("broken_table", "A table was found with no readable cells.", block["page"])
            )
    problems += text_problems(text)
    plain_words, own_words = words(plain) - repeats, words(text)
    return {
        "text": text,
        "blocks": built.blocks,
        "pages": pages,
        "problems": problems,
        "plain": plain,
        "words": sum(len(piece.split()) for piece in text.split("\n")),
        "plain_words": sum(len(piece.split()) for piece in plain.split("\n")),
        "checks": {
            "other_parser": "plain",
            "words_here": sum(own_words.values()),
            "words_there": sum(plain_words.values()),
            "shared_bp": missing_words(own_words, plain_words)[2],
        },
    }


def _refuse_network(event: str, _args: tuple[Any, ...]) -> None:
    if event in ("socket.connect", "socket.getaddrinfo", "socket.sendto", "socket.bind"):
        raise RuntimeError("parsing has no network")


def main(media_type: str, source: str, target: str) -> None:
    sys.addaudithook(_refuse_network)
    try:
        result = parse(media_type, Path(source), Path(os.environ["PELORANT_PARSER_MODELS"]))
    except Failed as error:
        result = {"error": str(error)}
    except MemoryError:
        result = {"error": "parser_out_of_memory"}
    except Exception as error:
        # The type only: a message could quote the document.
        print(f"parser failed: {type(error).__name__}", file=sys.stderr)
        result = {"error": "unreadable_file"}
    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    result["peak_rss_bytes"] = peak if sys.platform == "darwin" else peak * 1024
    Path(target).write_text(json.dumps(result), encoding="utf-8")


if __name__ == "__main__":
    main(*sys.argv[1:4])
