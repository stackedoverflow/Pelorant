"""Parses a few fixture PDFs inside the image, with no network, and reports time and memory.

Run by the evidence list. The files are the first of each domain and the ones that needed the
most memory in `ingest_measure.py`.
"""

import asyncio
import time
from pathlib import Path

from pelorant_platform.parse.run import parse, render_page

FILES = (
    "hr-policy/AWAY.v1.pdf",
    "hr-policy/SICK.v1.pdf",
    "signal-maintenance/SM-101.v1.pdf",
    "signal-maintenance/SM-101.v2.pdf",
)


async def main() -> None:
    for name in FILES:
        data = Path("/fixtures", name).read_bytes()  # noqa: ASYNC240
        began = time.monotonic()
        result = await parse("application/pdf", data)
        print(
            f"{name}: {time.monotonic() - began:.1f} s, parser peak {result['peak_rss_bytes']} bytes, "
            f"{result['words']} words, problems {len(result['problems'])}"
        )
    began = time.monotonic()
    image = await render_page(data, 1)
    print(f"page image: {time.monotonic() - began:.1f} s, {len(image or b'')} bytes")
    print(f"container memory peak: {Path('/sys/fs/cgroup/memory.peak').read_text().strip()} bytes")  # noqa: ASYNC240


if __name__ == "__main__":
    asyncio.run(main())
