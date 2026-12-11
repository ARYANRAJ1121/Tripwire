"""Not CI-gated: downloads real ONNX models on first run (DECISIONS.md #17),
same reasoning as the live-pipeline/chaos exclusion. Run locally with
`pytest tests/test_embedding_retriever.py -q`.
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from tripwire.corpus import load_corpus
from tripwire.embedding_retriever import EmbeddingRetriever, HybridRetriever
from tripwire.retrieval import BM25Retriever


def test_embedding_retriever_survives_heavy_paraphrase():
    # Shares almost no tokens with htn-2018.md's "thiazide diuretic ... type 2
    # diabetes ... stage 2 hypertension" -- this is the exact case BM25 can't
    # handle structurally, since it only matches on shared tokens.
    docs = load_corpus(ROOT / "data" / "guidelines")
    retriever = EmbeddingRetriever(docs)
    query = "which old-school water pill is the first choice blood-pressure drug for someone with high blood sugar and very high readings, per the earlier guideline"
    results = retriever.retrieve(query, k=3)
    assert "htn-2018" in {r.doc.doc_id for r in results}


def test_hybrid_retriever_still_finds_exact_term_matches():
    # Hybrid must not regress on the case BM25 already handles well.
    docs = load_corpus(ROOT / "data" / "guidelines")
    retriever = HybridRetriever(docs)
    results = retriever.retrieve("thiazide diuretic first-line stage 2 hypertension", k=3)
    assert "htn-2018" in {r.doc.doc_id for r in results}


def test_hybrid_retriever_handles_heavy_paraphrase():
    docs = load_corpus(ROOT / "data" / "guidelines")
    retriever = HybridRetriever(docs)
    query = "which old-school water pill is the first choice blood-pressure drug for someone with high blood sugar and very high readings, per the earlier guideline"
    results = retriever.retrieve(query, k=3)
    assert "htn-2018" in {r.doc.doc_id for r in results}


def test_plain_bm25_ranks_the_paraphrase_wrong_at_top_1():
    # Documents the actual, measured gap this module exists to close: at this
    # corpus's scale, BM25 ranking a wrong doc #1 is where the miss actually
    # shows up -- it still pulls htn-2018 into a top-3 pool. See docs/findings.md
    # F9 for the full recall@k comparison across the eval set.
    docs = load_corpus(ROOT / "data" / "guidelines")
    retriever = BM25Retriever(docs)
    query = "which old-school water pill is the first choice blood-pressure drug for someone with high blood sugar and very high readings, per the earlier guideline"
    top1 = retriever.retrieve(query, k=1)[0]
    assert top1.doc.doc_id != "htn-2018"
