"""Runs the parser, and page rendering, as separate processes with a time and a memory limit."""

import asyncio
import json
import logging
import os
import signal
import sys
import tempfile
from pathlib import Path
from typing import Any

from pelorant_platform.core.settings import REPO_ROOT

log = logging.getLogger("pelorant.parse")

PARSE_SECONDS = 600
PARSE_MEMORY_BYTES = 3 * 1024**3
RENDER_SECONDS = 30
RENDER_MEMORY_BYTES = 768 * 1024**2


class ParseFailed(Exception):
    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


def models_dir() -> Path:
    return Path(os.environ.get("PELORANT_PARSER_MODELS", REPO_ROOT / ".data" / "parser-models"))


async def _resident_bytes(pid: int) -> int:
    """Zero for a process that has just exited."""
    # Linux, where the slim image has no `ps`. Reading /proc is instant, so it needs no thread.
    if Path("/proc/self/status").exists():  # noqa: ASYNC240
        try:
            status = Path(f"/proc/{pid}/status").read_text()  # noqa: ASYNC240
        except FileNotFoundError, ProcessLookupError:
            return 0
        found = [line for line in status.splitlines() if line.startswith("VmRSS:")]
        return int(found[0].split()[1]) * 1024 if found else 0
    probe = await asyncio.create_subprocess_exec(
        "ps", "-o", "rss=", "-p", str(pid), stdout=asyncio.subprocess.PIPE
    )
    out, _ = await probe.communicate()
    return int(out.strip() or 0) * 1024


async def run_limited(module: str, args: list[str], *, seconds: float, memory: int, cwd: Path) -> None:
    """Start a module with no secrets in its environment, and kill it if it passes a limit."""
    env = {
        "PATH": os.environ.get("PATH", ""),
        "HOME": str(cwd),
        "HF_HOME": str(cwd / "hf"),
        "HF_HUB_OFFLINE": "1",
        "TRANSFORMERS_OFFLINE": "1",
        "OMP_NUM_THREADS": "4",
        "PELORANT_PARSER_MODELS": str(models_dir()),
    }
    process = await asyncio.create_subprocess_exec(
        sys.executable,
        "-m",
        module,
        *args,
        cwd=cwd,
        env=env,
        start_new_session=True,
        stdin=asyncio.subprocess.DEVNULL,
        stdout=asyncio.subprocess.DEVNULL,
        stderr=asyncio.subprocess.DEVNULL,
    )
    try:
        deadline = asyncio.get_running_loop().time() + seconds
        while process.returncode is None:
            try:
                await asyncio.wait_for(process.wait(), 0.25)
            except TimeoutError:
                if asyncio.get_running_loop().time() > deadline:
                    raise ParseFailed("parser_timed_out") from None
                if await _resident_bytes(process.pid) > memory:
                    raise ParseFailed("parser_out_of_memory") from None
    finally:
        if process.returncode is None:
            os.killpg(process.pid, signal.SIGKILL)
            await process.wait()
    if process.returncode != 0:
        raise ParseFailed("parser_crashed")


async def parse(media_type: str, data: bytes) -> dict[str, Any]:
    with tempfile.TemporaryDirectory() as made:
        folder = Path(made)
        suffix = {"application/pdf": ".pdf", "text/markdown": ".md", "text/plain": ".txt"}.get(
            media_type, ".docx"
        )
        source, target = folder / f"file{suffix}", folder / "result.json"
        source.write_bytes(data)
        seconds = float(os.environ.get("PELORANT_PARSE_SECONDS", PARSE_SECONDS))
        memory = int(os.environ.get("PELORANT_PARSE_MEMORY_BYTES", PARSE_MEMORY_BYTES))
        await run_limited(
            "pelorant_platform.parse.child",
            [media_type, str(source), str(target)],
            seconds=seconds,
            memory=memory,
            cwd=folder,
        )
        result: dict[str, Any] = json.loads(target.read_text(encoding="utf-8"))
    log.info("parsed: bytes=%d peak_rss_bytes=%d", len(data), result["peak_rss_bytes"])
    if "error" in result:
        raise ParseFailed(result["error"])
    return result


async def render_page(data: bytes, page: int) -> bytes | None:
    """A PNG of one page of a PDF, or None if there is no such page."""
    with tempfile.TemporaryDirectory() as made:
        folder = Path(made)
        source, target = folder / "file.pdf", folder / "page.png"
        source.write_bytes(data)
        await run_limited(
            "pelorant_platform.parse.render",
            [str(source), str(page), str(target)],
            seconds=RENDER_SECONDS,
            memory=RENDER_MEMORY_BYTES,
            cwd=folder,
        )
        return target.read_bytes() if target.exists() else None
