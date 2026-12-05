"""Loads guideline documents (YAML frontmatter + markdown body) from a directory."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import yaml


@dataclass(frozen=True)
class Document:
    doc_id: str
    condition: str
    version: str
    date: str
    text: str
    supersedes: str | None = None
    superseded_by: str | None = None
    source_url: str | None = None  # set for real-world sourced docs; None means synthetic test data


def _parse_frontmatter(raw: str) -> tuple[dict, str]:
    if not raw.startswith("---"):
        raise ValueError("document missing YAML frontmatter")
    _, fm, body = raw.split("---", 2)
    return yaml.safe_load(fm), body.strip()


def load_corpus(directory: Path) -> list[Document]:
    docs = []
    for path in sorted(directory.glob("*.md")):
        meta, body = _parse_frontmatter(path.read_text(encoding="utf-8"))
        docs.append(
            Document(
                doc_id=meta["doc_id"],
                condition=meta["condition"],
                version=str(meta["version"]),
                date=str(meta["date"]),
                text=body,
                supersedes=meta.get("supersedes"),
                superseded_by=meta.get("superseded_by"),
                source_url=meta.get("source_url"),
            )
        )
    return docs
