"""CI regression gate: runs the retrieval-only baseline eval and fails the
build if recall@k drops below the threshold in eval/thresholds.yaml.

This intentionally does NOT run the live pipeline/chaos scenarios -- those
need a running COALAI stack (Postgres/Redis/Ollama), which isn't available
in a standard GitHub Actions runner without a slow, heavy setup job. See
docs/findings.md for the honest scope of what's actually CI-gated today.

Run: python eval/check_regression.py
Exit code 0 = pass, 1 = regression, 2 = couldn't run the eval at all.
"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent


def evaluate(recall_at_k: float, min_recall: float) -> tuple[bool, str]:
    """Pure pass/fail decision, testable without touching the filesystem or network."""
    if recall_at_k < min_recall:
        return False, f"REGRESSION: recall@k = {recall_at_k:.2f}, below threshold {min_recall:.2f}"
    return True, f"OK: recall@k = {recall_at_k:.2f}, meets threshold {min_recall:.2f}"


def main() -> int:
    thresholds = yaml.safe_load((ROOT / "eval" / "thresholds.yaml").read_text(encoding="utf-8"))
    min_recall = thresholds["ci_checked"]["recall_at_k_min"]

    result = subprocess.run(
        [sys.executable, str(ROOT / "eval" / "run_baseline_eval.py")],
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        print("baseline eval failed to run:")
        print(result.stderr)
        return 2

    summary = json.loads((ROOT / "eval" / "results" / "baseline_v1.json").read_text(encoding="utf-8"))
    passed, message = evaluate(summary["recall_at_k"], min_recall)
    print(message)
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())
