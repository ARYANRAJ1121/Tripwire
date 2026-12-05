"""Stage 2 live eval: runs the full 5-agent pipeline and compares against
Stage 1's baseline numbers (eval/results/baseline_v1.json).

Run: python eval/run_pipeline_eval.py
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

if sys.stdout.encoding and sys.stdout.encoding.lower() != "utf-8":
    sys.stdout.reconfigure(encoding="utf-8")  # Windows console defaults to cp1252; model output isn't ASCII-only

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from tripwire import pipeline  # noqa: E402
from tripwire.corpus import load_corpus  # noqa: E402
from tripwire.gateway_client import GatewayClient  # noqa: E402
from tripwire.retrieval import BM25Retriever  # noqa: E402

K = 3


def _load_dotenv(path: Path) -> None:
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip())


def main() -> None:
    _load_dotenv(ROOT / ".env")
    documents = load_corpus(ROOT / "data" / "guidelines")
    retriever = BM25Retriever(documents)
    qa_set = json.loads((ROOT / "eval" / "qa_set.json").read_text(encoding="utf-8"))
    model = os.environ.get("TRIPWIRE_GATEWAY_MODEL", "llama3.2:3b")
    judge_model = os.environ.get("TRIPWIRE_JUDGE_MODEL") or None
    client = GatewayClient()

    rows = []
    verified_count = 0
    retried_count = 0
    conflict_questions_correct = 0
    conflict_questions_total = 0
    latencies = []

    for item in qa_set:
        result = pipeline.run(item["query"], retriever, client, model=model, k=K, judge_model=judge_model)
        verified_count += int(result.verified)
        retried_count += int(result.retries > 0)
        latencies.append(result.latency_s)

        is_conflict_question = len(item["expected_doc_ids"]) > 1
        conflict_correct = None
        if is_conflict_question:
            conflict_questions_total += 1
            conflict_correct = len(result.conflicts.conflicts) > 0
            conflict_questions_correct += int(conflict_correct)

        rows.append(
            {
                "id": item["id"],
                "query": item["query"],
                "answer": result.answer,
                "verified": result.verified,
                "verify_reasons": result.verify_reasons,
                "retries": result.retries,
                "retry_history": result.retry_history,
                "conflict_detected": len(result.conflicts.conflicts) > 0,
                "conflict_question": is_conflict_question,
                "conflict_correct": conflict_correct,
                "latency_s": round(result.latency_s, 2),
                "cost_usd": result.cost_usd,
            }
        )

    client.close()

    summary = {
        "k": K,
        "judge_model": judge_model or model,
        "n_questions": len(qa_set),
        "verified_rate": verified_count / len(qa_set),
        "retry_rate": retried_count / len(qa_set),
        "conflict_detection_accuracy": (
            conflict_questions_correct / conflict_questions_total if conflict_questions_total else None
        ),
        "avg_latency_s": round(sum(latencies) / len(latencies), 2),
        "rows": rows,
    }

    out_name = "pipeline_v2_groq_judge.json" if judge_model else "pipeline_v1.json"
    out_path = ROOT / "eval" / "results" / out_name
    out_path.write_text(json.dumps(summary, indent=2), encoding="utf-8")

    print(f"verified_rate: {summary['verified_rate']:.2f}")
    print(f"retry_rate: {summary['retry_rate']:.2f}")
    print(f"conflict_detection_accuracy: {summary['conflict_detection_accuracy']}")
    print(f"avg_latency_s: {summary['avg_latency_s']}")
    for row in rows:
        mark = "VERIFIED" if row["verified"] else "REJECTED"
        print(f"  [{mark}] {row['id']} retries={row['retries']} conflict_detected={row['conflict_detected']}")
        print(f"         answer: {row['answer'][:200]}")
    print(f"\nWrote {out_path.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
