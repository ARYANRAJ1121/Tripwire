"""BM25 lexical retrieval over the guideline corpus.

Stage 1 scope: BM25 only. A semantic embedding layer is added in Stage 2
once the corpus is large enough for lexical search alone to miss relevant
chunks on paraphrased queries.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from rank_bm25 import BM25Okapi

from tripwire.corpus import Document

_TOKEN_RE = re.compile(r"[a-z0-9]+")


def _tokenize(text: str) -> list[str]:
    return _TOKEN_RE.findall(text.lower())


@dataclass(frozen=True)
class RetrievedChunk:
    doc: Document
    score: float


class BM25Retriever:
    def __init__(self, documents: list[Document]):
        self.documents = documents
        self._corpus_tokens = [_tokenize(d.text) for d in documents]
        self._bm25 = BM25Okapi(self._corpus_tokens)

    def retrieve(self, query: str, k: int = 3) -> list[RetrievedChunk]:
        scores = self._bm25.get_scores(_tokenize(query))
        ranked = sorted(zip(self.documents, scores), key=lambda p: p[1], reverse=True)
        return [RetrievedChunk(doc=d, score=s) for d, s in ranked[:k]]
