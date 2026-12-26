"""Fetches the reranker at its pinned commit: `python scripts/fetch_reranker.py DIR`.

The server only loads a file called `onnx/model.onnx`, which in the publisher's repository is the
full-size model. The 8-bit one ranks 61 passages more than three times faster on this kind of
machine (docs/models.md), so it is put in that place. Every file is checked against its SHA-256.
"""

import hashlib
import platform
import sys
import urllib.request
from pathlib import Path

BASE = "https://huggingface.co/cross-encoder/ms-marco-MiniLM-L6-v2/resolve/233902d25c440f23af6f7d6e94d2946bac0bee0a"
FILES = {
    "config.json": "380e02c93f431831be65d99a4e7e5f67c133985bf2e77d9d4eba46847190bacc",
    "special_tokens_map.json": "3c3507f36dff57bce437223db3b3081d1e2b52ec3e56ee55438193ecb2c94dd6",
    "tokenizer.json": "d241a60d5e8f04cc1b2b3e9ef7a4921b27bf526d9f6050ab90f9267a1f9e5c66",
    "tokenizer_config.json": "a5c2e5a7b1a29a0702cd28c08a399b5ecc110c263009d17f7e3b415f25905fd8",
}
# Each is made for one kind of processor.
WEIGHTS = {
    "arm64": (
        "onnx/model_qint8_arm64.onnx",
        "3573b6b9593cb2f75987a31815d409ca3dd8808629118fd20451bb1a5d90cec7",
    ),
    "x86_64": (
        "onnx/model_quint8_avx2.onnx",
        "c80a8b34256ea453093d612e3ac48d3d965a0c0a48c7906709af8b8e28461bf9",
    ),
}


def fetch(source: str, sha256: str, target: Path) -> None:
    if target.exists() and hashlib.sha256(target.read_bytes()).hexdigest() == sha256:
        return
    with urllib.request.urlopen(f"{BASE}/{source}", timeout=120) as reply:
        body = reply.read()
    if hashlib.sha256(body).hexdigest() != sha256:
        raise SystemExit(f"{source} isn't the file that was tested. Nothing was saved.")
    target.parent.mkdir(parents=True, exist_ok=True)
    part = target.with_suffix(".part")
    part.write_bytes(body)
    part.replace(target)


def main(folder: Path) -> None:
    machine = platform.machine().lower().replace("aarch64", "arm64").replace("amd64", "x86_64")
    if machine not in WEIGHTS:
        raise SystemExit(f"There is no 8-bit reranker for this processor ({machine}).")
    for name, sha256 in FILES.items():
        fetch(name, sha256, folder / name)
    source, sha256 = WEIGHTS[machine]
    fetch(source, sha256, folder / "onnx" / "model.onnx")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
