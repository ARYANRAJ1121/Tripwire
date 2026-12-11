"""Dense (embedding) retrieval and cross-encoder reranking.

Scoped out at Stage 1 as "BM25 only; corpus is small enough that this hasn't
been a bottleneck yet" (DECISIONS.md #10). Added here because that claim was
never actually measured against this corpus -- see docs/findings.md F9 for
the recall@k comparison against plain BM25 before deciding whether this is
worth keeping on by default.

Uses fastembed (ONNX runtime) instead of sentence-transformers: no torch
dependency, consistent with the project's "no heavy framework" stance
(DECISIONS.md #6) while still being a real local embedding model, not a
cosine-similarity-over-TF-IDF stand-in.
"""
from __future__ import annotations

import numpy as np
from fastembed import TextEmbedding
from fastembed.rerank.cross_encoder import TextCrossEncoder

from tripwire.corpus import Document
from tripwire.retrieval import BM25Retriever, RetrievedChunk

EMBED_MODEL = "BAAI/bge-small-en-v1.5"
RERANK_MODEL = "Xenova/ms-marco-MiniLM-L-6-v2"


class EmbeddingRetriever:
    """Dense retrieval over the corpus. Catches paraphrases that share no tokens
    with the source text, which BM25 structurally cannot."""

    def __init__(self, documents: list[Document], model_name: str = EMBED_MODEL):
        self.documents = documents
        self._model = TextEmbedding(model_name)
        self._doc_embeddings = np.array(list(self._model.embed([d.text for d in documents])))

    def retrieve(self, query: str, k: int = 3) -> list[RetrievedChunk]:
        query_vec = next(self._model.embed([query]))
        # bge embeddings are L2-normalized, so dot product is cosine similarity.
        scores = self._doc_embeddings @ query_vec
        ranked = sorted(zip(self.documents, scores), key=lambda p: p[1], reverse=True)
        return [RetrievedChunk(doc=d, score=float(s)) for d, s in ranked[:k]]


class HybridRetriever:
    """BM25 candidates union embedding candidates, reranked by a cross-encoder.

    BM25 catches exact terminology (drug names, dosages); embeddings catch
    paraphrases BM25 misses entirely. Taking the union of both retrievers'
    un-truncated candidate pools -- not just BM25's top-k -- means a paraphrased
    query can still surface a doc that shares no exact tokens with it, as long
    as the embedding retriever's pool finds it. The cross-encoder then re-scores
    the combined pool directly against the full query (not a bag-of-words or a
    single embedding), which is strictly more precise than either retriever alone.
    """

    def __init__(
        self,
        documents: list[Document],
        candidate_pool: int = 6,
        embed_model: str = EMBED_MODEL,
        rerank_model: str = RERANK_MODEL,
    ):
        self.documents = documents
        self.candidate_pool = candidate_pool
        self._bm25 = BM25Retriever(documents)
        self._embed = EmbeddingRetriever(documents, model_name=embed_model)
        self._reranker = TextCrossEncoder(rerank_model)

    def retrieve(self, query: str, k: int = 3) -> list[RetrievedChunk]:
        pool_size = min(self.candidate_pool, len(self.documents))
        candidates: dict[str, Document] = {}
        for chunk in self._bm25.retrieve(query, k=pool_size):
            candidates[chunk.doc.doc_id] = chunk.doc
        for chunk in self._embed.retrieve(query, k=pool_size):
            candidates[chunk.doc.doc_id] = chunk.doc
        docs = list(candidates.values())
        scores = list(self._reranker.rerank(query, [d.text for d in docs]))
        ranked = sorted(zip(docs, scores), key=lambda p: p[1], reverse=True)
        return [RetrievedChunk(doc=d, score=float(s)) for d, s in ranked[:k]]
