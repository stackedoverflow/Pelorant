"""Draws one PDF page: `python -m pelorant_platform.parse.render <file> <page> <target>`."""

import sys

import pypdfium2 as pdfium  # type: ignore[import-untyped]

WIDTH = 1200  # pixels; the longer side is capped at twice this


def main(source: str, number: str, target: str) -> None:
    document = pdfium.PdfDocument(source)
    if not 1 <= int(number) <= len(document):
        return
    page = document[int(number) - 1]
    width, height = page.get_size()
    scale = min(WIDTH / width, 2 * WIDTH / height)
    page.render(scale=scale).to_pil().save(target, "PNG")


if __name__ == "__main__":
    main(*sys.argv[1:4])
