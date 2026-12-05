"""Conflict & staleness check: metadata-based signal, no LLM call.

Uses each document's supersedes/superseded_by field directly. This is the
precise, deterministic half of conflict detection. A semantic layer (catching
contradictions between documents that don't declare a supersedes relationship)
is a logged open item, not built yet — see OPEN_QUESTIONS.md.
"""
from __future__ import annotations

from dataclasses import dataclass

from tripwire.retrieval import RetrievedChunk


@dataclass(frozen=True)
class Conflict:
    old_doc_id: str
    new_doc_id: str
    reason: str


@dataclass(frozen=True)
class ConflictResult:
    conflicts: list[Conflict]
    stale_refs: list[str]  # doc_ids whose newer version was NOT retrieved


def check_conflicts(chunks: list[RetrievedChunk]) -> ConflictResult:
    by_id = {c.doc.doc_id: c.doc for c in chunks}
    conflicts: list[Conflict] = []
    stale_refs: list[str] = []
    seen_pairs = set()

    for doc in by_id.values():
        if doc.superseded_by:
            if doc.superseded_by in by_id:
                pair = tuple(sorted((doc.doc_id, doc.superseded_by)))
                if pair not in seen_pairs:
                    seen_pairs.add(pair)
                    conflicts.append(
                        Conflict(
                            old_doc_id=doc.doc_id,
                            new_doc_id=doc.superseded_by,
                            reason=f"{doc.doc_id} (v{doc.version}) was superseded by {doc.superseded_by}",
                        )
                    )
            else:
                stale_refs.append(doc.doc_id)

    return ConflictResult(conflicts=conflicts, stale_refs=stale_refs)
