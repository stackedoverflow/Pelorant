"""Fetches the parser's models at pinned revisions: `python -m pelorant_platform.parse.fetch DIR`.

Run at build time. Parsing itself never uses the network.
"""

import sys
from pathlib import Path

from huggingface_hub import snapshot_download

# Docling looks for `<owner>--<name>` folders under its artifacts path.
MODELS: dict[str, tuple[str, list[str]]] = {
    "docling-project/docling-layout-heron": (
        "8f39ad3c0b4c58e9c2d2c84a38465abf757272d8",
        ["config.json", "model.safetensors", "preprocessor_config.json"],
    ),
    "docling-project/docling-models": (
        "fc0f2d45e2218ea24bce5045f58a389aed16dc23",  # the tag v2.3.0, which Docling asks for
        ["config.json", "model_artifacts/tableformer/accurate/*"],
    ),
}


def fetch(target: Path) -> None:
    for repo, (revision, files) in MODELS.items():
        folder = target / repo.replace("/", "--")
        snapshot_download(repo_id=repo, revision=revision, local_dir=folder, allow_patterns=files)


if __name__ == "__main__":
    fetch(Path(sys.argv[1]))
