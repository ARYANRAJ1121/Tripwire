"""Stage 1 baseline eval: retrieval recall@k, and optionally live answer/latency/cost.

Run: python eval/run_baseline_eval.py            (retrieval only, no network calls)
     python eval/run_baseline_eval.py --live      (also calls the COALAI gateway)
Writes eval/results/baseline_v1.json and prints a summary table.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

if sys.stdout.encoding and sys.stdout.encoding.lower() != "utf-8":
    sys.stdout.reconfigure(encoding="utf-8")  # Windows console defaults to cp1252; model output isn't ASCII-only

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from tripwire.corpus import load_corpus  # noqa: E402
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
    parser = argparse.ArgumentParser()
    parser.add_argument("--live", action="store_true", help="also call the gateway for answer/latency/cost")
    args = parser.parse_args()

    _load_dotenv(ROOT / ".env")

    documents = load_corpus(ROOT / "data" / "guidelines")
    retriever = BM25Retriever(documents)
    qa_set = json.loads((ROOT / "eval" / "qa_set.json").read_text(encoding="utf-8"))

    client = None
    model = os.environ.get("TRIPWIRE_GATEWAY_MODEL", "openai/gpt-oss-120b")
    if args.live:
        from tripwire.baseline import answer_query
        from tripwire.gateway_client import GatewayClient

        client = GatewayClient()

    rows = []
    hits = 0
    latencies = []
    costs = []
    for item in qa_set:
        chunks = retriever.retrieve(item["query"], k=K)
        retrieved_ids = {c.doc.doc_id for c in chunks}
        expected_ids = set(item["expected_doc_ids"])
        hit = expected_ids.issubset(retrieved_ids)
        hits += int(hit)
        row = {
            "id": item["id"],
            "query": item["query"],
            "expected": sorted(expected_ids),
            "retrieved": sorted(retrieved_ids),
            "hit": hit,
        }
        if args.live:
            result = answer_query(item["query"], retriever, client, model=model, k=K)
            row["answer"] = result.answer
            row["latency_s"] = round(result.latency_s, 2)
            row["cost_usd"] = result.cost_usd
            latencies.append(result.latency_s)
            if result.cost_usd is not None:
                costs.append(result.cost_usd)
        rows.append(row)

    if client is not None:
        client.close()

    recall_at_k = hits / len(qa_set)
    summary = {
        "k": K,
        "n_questions": len(qa_set),
        "recall_at_k": recall_at_k,
        "live": args.live,
        "rows": rows,
    }
    if args.live:
        summary["avg_latency_s"] = round(sum(latencies) / len(latencies), 2)
        summary["avg_cost_usd"] = round(sum(costs) / len(costs), 6) if costs else None

    out_path = ROOT / "eval" / "results" / "baseline_v1.json"
    out_path.write_text(json.dumps(summary, indent=2), encoding="utf-8")

    print(f"recall@{K}: {recall_at_k:.2f} ({hits}/{len(qa_set)})")
    for row in rows:
        mark = "PASS" if row["hit"] else "FAIL"
        print(f"  [{mark}] {row['id']}: expected={row['expected']} retrieved={row['retrieved']}")
        if args.live:
            print(f"         latency={row['latency_s']}s cost={row['cost_usd']}")
            print(f"         answer: {row['answer'][:200]}")
    if args.live:
        print(f"\navg latency: {summary['avg_latency_s']}s  avg cost: {summary['avg_cost_usd']}")
    print(f"\nWrote {out_path.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
