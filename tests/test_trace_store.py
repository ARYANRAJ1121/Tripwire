import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from tripwire.trace_store import TraceStore


def _record(store, run_batch, verified, latency_s):
    store.record(
        run_batch=run_batch,
        question_id="q1",
        query="does X help Y",
        model="test-model",
        judge_model=None,
        answer="yes, per source",
        verified=verified,
        verify_reasons=[] if verified else ["bad citation"],
        retries=0,
        retry_history=[],
        conflict_detected=False,
        semantic_checked=True,
        latency_s=latency_s,
        cost_usd=0.0001,
    )


def test_record_and_read_back(tmp_path):
    store = TraceStore(tmp_path / "trace.db")
    _record(store, "batch1", True, 1.5)
    cur = store._conn.execute("SELECT question_id, verified, latency_s FROM runs")
    row = cur.fetchone()
    assert row == ("q1", 1, 1.5)
    store.close()


def test_verified_rate_trend_groups_by_batch(tmp_path):
    store = TraceStore(tmp_path / "trace.db")
    _record(store, "batch1", True, 1.0)
    _record(store, "batch1", False, 2.0)
    _record(store, "batch2", True, 3.0)
    trend = store.verified_rate_trend()
    store.close()
    assert [t["run_batch"] for t in trend] == ["batch1", "batch2"]
    assert trend[0]["verified_rate"] == 0.5
    assert trend[1]["verified_rate"] == 1.0


def test_persists_across_reopen(tmp_path):
    db_path = tmp_path / "trace.db"
    store = TraceStore(db_path)
    _record(store, "batch1", True, 1.0)
    store.close()

    reopened = TraceStore(db_path)
    trend = reopened.verified_rate_trend()
    reopened.close()
    assert len(trend) == 1
