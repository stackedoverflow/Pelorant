"""What a file is, decided by its bytes. The name only chooses between Markdown and plain text."""

import io
import re
import zipfile

from .text import DOCX, MARKDOWN, PDF, TEXT

MAX_BYTES = 50 * 1024 * 1024
MAX_UNPACKED = 200 * 1024 * 1024
MAX_ENTRIES = 5_000


class Refused(Exception):
    """`code` says why the file can't be taken."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


def sniff(data: bytes, filename: str) -> str:
    if not data:
        raise Refused("empty_file")
    if len(data) > MAX_BYTES:
        raise Refused("too_large")
    if data.startswith(b"%PDF-"):
        return PDF
    if data.startswith(b"PK\x03\x04"):
        try:
            entries = zipfile.ZipFile(io.BytesIO(data)).infolist()
        except (zipfile.BadZipFile, NotImplementedError, ValueError) as error:
            raise Refused("unsupported_type") from error
        # Readers stop at the declared size, so the declared sizes bound what gets unpacked.
        if len(entries) > MAX_ENTRIES or sum(e.file_size for e in entries) > MAX_UNPACKED:
            raise Refused("unpacks_too_large")
        if any(e.filename == "word/document.xml" for e in entries):
            return DOCX
        raise Refused("unsupported_type")
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError as error:
        raise Refused("unsupported_type") from error
    if "\0" in text:
        raise Refused("unsupported_type")
    looks_marked = re.search(r"(?m)^(#{1,6} |\|.*\|\s*$|---\s*$)", text[:20_000])
    return MARKDOWN if filename.lower().endswith((".md", ".markdown")) or looks_marked else TEXT
