"""Retriever agent: runs BM25 retrieval per sub-question and merges unique chunks."""
from __future__ import annotations

from tripwire.retrieval import BM25Retriever, RetrievedChunk


def retrieve_for_subqueries(
    subqueries: list[str], retriever: BM25Retriever, k: int = 3
) -> list[RetrievedChunk]:
    seen: dict[str, RetrievedChunk] = {}
    for sq in subqueries:
        for chunk in retriever.retrieve(sq, k=k):
            existing = seen.get(chunk.doc.doc_id)
            if existing is None or chunk.score > existing.score:
                seen[chunk.doc.doc_id] = chunk
    return sorted(seen.values(), key=lambda c: c.score, reverse=True)
