"""Measures recall@k for BM25 vs. the embedding+reranker HybridRetriever on the
real 11-question eval set, instead of assuming embeddings help (see
docs/findings.md F9). Retrieval-only, no live gateway calls needed.

Run: python eval/run_retriever_comparison.py
Writes eval/results/retriever_comparison.json.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

if sys.stdout.encoding and sys.stdout.encoding.lower() != "utf-8":
    sys.stdout.reconfigure(encoding="utf-8")

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from tripwire.corpus import load_corpus  # noqa: E402
from tripwire.embedding_retriever import HybridRetriever  # noqa: E402
from tripwire.retrieval import BM25Retriever  # noqa: E402

def _recall(retriever, qa_set, k: int) -> tuple[float, list[dict]]:
    hits = 0
    rows = []
    for item in qa_set:
        chunks = retriever.retrieve(item["query"], k=k)
        retrieved_ids = {c.doc.doc_id for c in chunks}
        expected_ids = set(item["expected_doc_ids"])
        hit = expected_ids.issubset(retrieved_ids)
        hits += int(hit)
        rows.append({"id": item["id"], "expected": sorted(expected_ids), "retrieved": sorted(retrieved_ids), "hit": hit})
    return hits / len(qa_set), rows


def main() -> None:
    documents = load_corpus(ROOT / "data" / "guidelines")
    qa_set = json.loads((ROOT / "eval" / "qa_set.json").read_text(encoding="utf-8"))
    bm25 = BM25Retriever(documents)
    hybrid = HybridRetriever(documents)

    summary = {"n_questions": len(qa_set), "by_k": {}}
    for k in (1, 3):
        bm25_recall, bm25_rows = _recall(bm25, qa_set, k)
        hybrid_recall, hybrid_rows = _recall(hybrid, qa_set, k)
        summary["by_k"][k] = {
            "bm25_recall_at_k": bm25_recall,
            "hybrid_recall_at_k": hybrid_recall,
            "bm25_rows": bm25_rows,
            "hybrid_rows": hybrid_rows,
        }
        print(f"k={k}  BM25 recall: {bm25_recall:.2f}   Hybrid recall: {hybrid_recall:.2f}")
        for b, h in zip(bm25_rows, hybrid_rows):
            if b["hit"] != h["hit"]:
                print(f"       DIFF {b['id']}: bm25_hit={b['hit']} hybrid_hit={h['hit']} expected={b['expected']}")

    out_path = ROOT / "eval" / "results" / "retriever_comparison.json"
    out_path.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(f"\nWrote {out_path.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
