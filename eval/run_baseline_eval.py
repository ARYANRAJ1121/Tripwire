"""Stage 1 baseline eval: retrieval recall@k, measured against data/guidelines.

Run: python eval/run_baseline_eval.py
Writes eval/results/baseline_v1.json and prints a summary table.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from tripwire.corpus import load_corpus  # noqa: E402
from tripwire.retrieval import BM25Retriever  # noqa: E402

K = 3


def main() -> None:
    documents = load_corpus(ROOT / "data" / "guidelines")
    retriever = BM25Retriever(documents)
    qa_set = json.loads((ROOT / "eval" / "qa_set.json").read_text(encoding="utf-8"))

    rows = []
    hits = 0
    for item in qa_set:
        retrieved_ids = {c.doc.doc_id for c in retriever.retrieve(item["query"], k=K)}
        expected_ids = set(item["expected_doc_ids"])
        hit = expected_ids.issubset(retrieved_ids)
        hits += int(hit)
        rows.append(
            {
                "id": item["id"],
                "query": item["query"],
                "expected": sorted(expected_ids),
                "retrieved": sorted(retrieved_ids),
                "hit": hit,
            }
        )

    recall_at_k = hits / len(qa_set)
    summary = {"k": K, "n_questions": len(qa_set), "recall_at_k": recall_at_k, "rows": rows}

    out_path = ROOT / "eval" / "results" / "baseline_v1.json"
    out_path.write_text(json.dumps(summary, indent=2), encoding="utf-8")

    print(f"recall@{K}: {recall_at_k:.2f} ({hits}/{len(qa_set)})")
    for row in rows:
        mark = "PASS" if row["hit"] else "FAIL"
        print(f"  [{mark}] {row['id']}: expected={row['expected']} retrieved={row['retrieved']}")
    print(f"\nWrote {out_path.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
