import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "eval"))

from check_regression import evaluate


def test_passes_when_recall_meets_threshold():
    passed, _ = evaluate(recall_at_k=0.90, min_recall=0.85)
    assert passed


def test_fails_when_recall_below_threshold():
    passed, message = evaluate(recall_at_k=0.70, min_recall=0.85)
    assert not passed
    assert "REGRESSION" in message


def test_passes_at_exact_threshold():
    passed, _ = evaluate(recall_at_k=0.85, min_recall=0.85)
    assert passed
