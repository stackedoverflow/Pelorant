"""Bitstream Vera ships inside ReportLab. Its licence allows embedding and redistribution."""

from functools import cache
from pathlib import Path

import reportlab
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont

FACES = {"Vera": "Vera.ttf", "Vera-Bold": "VeraBd.ttf"}


@cache
def register() -> None:
    folder = Path(reportlab.__file__).parent / "fonts"
    for name, filename in FACES.items():
        pdfmetrics.registerFont(TTFont(name, str(folder / filename)))
    pdfmetrics.registerFontFamily("Vera", normal="Vera", bold="Vera-Bold")


def missing_glyphs(text: str) -> list[str]:
    register()
    covered = [pdfmetrics.getFont(name).face.charToGlyph  # type: ignore[attr-defined]
               for name in FACES]
    return sorted({c for c in text if c not in "\n\t\r" and not all(ord(c) in table for table in covered)})
