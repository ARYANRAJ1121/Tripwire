import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from tripwire.corpus import load_corpus
from tripwire.retrieval import BM25Retriever


def test_retrieves_relevant_doc_for_exact_terms():
    docs = load_corpus(ROOT / "data" / "guidelines")
    retriever = BM25Retriever(docs)
    results = retriever.retrieve("thiazide diuretic first-line stage 2 hypertension", k=3)
    assert "htn-2018" in {r.doc.doc_id for r in results}


def test_conflicting_versions_both_retrievable():
    docs = load_corpus(ROOT / "data" / "guidelines")
    retriever = BM25Retriever(docs)
    results = retriever.retrieve("anticoagulation duration after unprovoked VTE", k=3)
    ids = {r.doc.doc_id for r in results}
    assert {"anticoag-2019", "anticoag-2022"}.issubset(ids)
