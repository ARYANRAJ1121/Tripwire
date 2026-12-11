import json
import sys
from pathlib import Path
from wsgiref.util import setup_testing_defaults

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from tripwire import metrics_server


def _get(app) -> str:
    environ = {}
    setup_testing_defaults(environ)
    environ["PATH_INFO"] = "/metrics"
    environ["REQUEST_METHOD"] = "GET"
    body = app(environ, lambda status, headers: None)
    return b"".join(body).decode()


def test_empty_results_dir_serves_without_error(tmp_path, monkeypatch):
    monkeypatch.setattr(metrics_server, "RESULTS", tmp_path)
    text = _get(metrics_server.build_app())
    assert "tripwire_verified_rate" not in text


def test_pipeline_result_exposed_as_gauges(tmp_path, monkeypatch):
    monkeypatch.setattr(metrics_server, "RESULTS", tmp_path)
    (tmp_path / "pipeline_latest.json").write_text(
        json.dumps({"verified_rate": 0.64, "retry_rate": 0.55, "avg_latency_s": 36.37, "judge_model": "openai/gpt-oss-120b"}),
        encoding="utf-8",
    )
    text = _get(metrics_server.build_app())
    assert 'tripwire_verified_rate{model="openai/gpt-oss-120b"} 0.64' in text
    assert 'tripwire_retry_rate{model="openai/gpt-oss-120b"} 0.55' in text


def test_retriever_comparison_exposed_without_duplicate_series(tmp_path, monkeypatch):
    monkeypatch.setattr(metrics_server, "RESULTS", tmp_path)
    (tmp_path / "retriever_comparison.json").write_text(
        json.dumps({"by_k": {"1": {"bm25_recall_at_k": 0.45, "hybrid_recall_at_k": 0.55}, "3": {"bm25_recall_at_k": 1.0, "hybrid_recall_at_k": 1.0}}}),
        encoding="utf-8",
    )
    (tmp_path / "baseline_v1.json").write_text(json.dumps({"k": 3, "recall_at_k": 1.0}), encoding="utf-8")
    text = _get(metrics_server.build_app())
    # Only one series per unique (retriever, k) label pair, even though both
    # files describe k=3/bm25 -- a duplicate would make Prometheus reject the scrape.
    assert text.count('retriever="bm25",k="3"') + text.count('k="3",retriever="bm25"') == 1


def test_chaos_result_exposed_as_gauges(tmp_path, monkeypatch):
    monkeypatch.setattr(metrics_server, "RESULTS", tmp_path)
    (tmp_path / "chaos_ollama_outage_v1.json").write_text(
        json.dumps({"recovery_time_s": 23.54, "during_fault_time_to_fail_s": 13.97}), encoding="utf-8"
    )
    text = _get(metrics_server.build_app())
    assert 'tripwire_chaos_recovery_time_seconds{scenario="ollama-outage"} 23.54' in text
    assert 'tripwire_chaos_time_to_fail_seconds{scenario="ollama-outage"} 13.97' in text


def test_trace_store_exposed_when_present(tmp_path, monkeypatch):
    monkeypatch.setattr(metrics_server, "RESULTS", tmp_path)
    from tripwire.trace_store import TraceStore

    store = TraceStore(tmp_path / "trace.db")
    store.record(
        run_batch="2026-01-01T00:00:00",
        question_id="q1",
        query="x",
        model="m",
        judge_model=None,
        answer="a",
        verified=True,
        verify_reasons=[],
        retries=0,
        retry_history=[],
        conflict_detected=False,
        semantic_checked=True,
        latency_s=1.0,
        cost_usd=0.0,
    )
    store.close()

    text = _get(metrics_server.build_app())
    assert "tripwire_trace_latest_verified_rate" in text
    assert "tripwire_trace_total_runs" in text
