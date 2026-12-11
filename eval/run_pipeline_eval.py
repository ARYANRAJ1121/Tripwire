"""Stage 2 live eval: runs the full 5-agent pipeline and compares against
Stage 1's baseline numbers (eval/results/baseline_v1.json).

Run: python eval/run_pipeline_eval.py
"""
from __future__ import annotations

import json
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

if sys.stdout.encoding and sys.stdout.encoding.lower() != "utf-8":
    sys.stdout.reconfigure(encoding="utf-8")  # Windows console defaults to cp1252; model output isn't ASCII-only

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from tripwire import pipeline  # noqa: E402
from tripwire.corpus import load_corpus  # noqa: E402
from tripwire.gateway_client import GatewayClient  # noqa: E402
from tripwire.retrieval import BM25Retriever  # noqa: E402
from tripwire.trace_store import TraceStore  # noqa: E402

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
    # Groq is the default: ~10x lower latency than the local Ollama model for
    # the same role, measured directly (2.7s vs 24-42s per call -- see F8/DECISIONS #24).
    model = os.environ.get("TRIPWIRE_GATEWAY_MODEL", "openai/gpt-oss-120b")
    judge_model = os.environ.get("TRIPWIRE_JUDGE_MODEL") or None
    client = GatewayClient()

    def _run_one(item: dict) -> dict:
        result = pipeline.run(item["query"], retriever, client, model=model, k=K, judge_model=judge_model)
        is_conflict_question = len(item["expected_doc_ids"]) > 1
        conflict_correct = len(result.conflicts.conflicts) > 0 if is_conflict_question else None
        return {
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
            "semantic_checked": result.semantic_checked,
            "failed": result.failed,
            "error_type": result.error_type,
            "error_message": result.error_message,
        }

    # Questions are independent of each other -- run them concurrently instead of
    # one at a time. httpx.Client is thread-safe for making requests from multiple
    # threads, so one GatewayClient can be shared across the pool.
    with ThreadPoolExecutor(max_workers=min(len(qa_set), 6)) as pool:
        rows = list(pool.map(_run_one, qa_set))

    client.close()

    verified_count = sum(r["verified"] for r in rows)
    retried_count = sum(r["retries"] > 0 for r in rows)
    conflict_questions_total = sum(r["conflict_question"] for r in rows)
    conflict_questions_correct = sum(bool(r["conflict_correct"]) for r in rows if r["conflict_question"])
    latencies = [r["latency_s"] for r in rows]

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

    out_path = ROOT / "eval" / "results" / "pipeline_latest.json"
    out_path.write_text(json.dumps(summary, indent=2), encoding="utf-8")

    # Flat JSON files overwrite on every run, so there's no trend without this --
    # see trace_store.py docstring and README "What's not built".
    store = TraceStore(ROOT / "eval" / "results" / "trace.db")
    run_batch = time.strftime("%Y-%m-%dT%H:%M:%S")
    for row in rows:
        store.record(
            run_batch=run_batch,
            question_id=row["id"],
            query=row["query"],
            model=model,
            judge_model=judge_model,
            answer=row["answer"],
            verified=row["verified"],
            verify_reasons=row["verify_reasons"],
            retries=row["retries"],
            retry_history=row["retry_history"],
            conflict_detected=row["conflict_detected"],
            semantic_checked=row["semantic_checked"],
            latency_s=row["latency_s"],
            cost_usd=row["cost_usd"],
            failed=row["failed"],
            error_type=row["error_type"],
            error_message=row["error_message"],
        )
    store.close()

    print(f"verified_rate: {summary['verified_rate']:.2f}")
    print(f"retry_rate: {summary['retry_rate']:.2f}")
    print(f"conflict_detection_accuracy: {summary['conflict_detection_accuracy']}")
    print(f"avg_latency_s: {summary['avg_latency_s']}")
    for row in rows:
        if row["failed"]:
            mark = "FAILED"
        elif row["verified"]:
            mark = "VERIFIED"
        else:
            mark = "REJECTED"
        print(f"  [{mark}] {row['id']} retries={row['retries']} conflict_detected={row['conflict_detected']}")
        if row["answer"] is not None:
            print(f"         answer: {row['answer'][:200]}")
        else:
            print(f"         error: {row['error_type']}: {row['error_message']}")
    print(f"\nWrote {out_path.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
