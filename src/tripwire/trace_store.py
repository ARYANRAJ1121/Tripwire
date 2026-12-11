"""SQLite persistence for every pipeline run, across eval runs over time.

Scoped out at Stage 1 ("results are JSON files, not a metrics store" -- see
README "What's not built"). Added because flat per-run JSON files silently
overwrite each other (eval/results/pipeline_latest.json), so there was no way
to see verified_rate trend across runs without manually renaming files by hand.
A real metrics store (Prometheus/Grafana) is still out of scope -- this is the
minimum durable record that makes that later step possible, not a replacement
for it.
"""
from __future__ import annotations

import json
import sqlite3
import time
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_batch TEXT NOT NULL,
    recorded_at REAL NOT NULL,
    question_id TEXT NOT NULL,
    query TEXT NOT NULL,
    model TEXT NOT NULL,
    judge_model TEXT,
    answer TEXT,
    verified INTEGER NOT NULL,
    verify_reasons TEXT NOT NULL,
    retries INTEGER NOT NULL,
    retry_history TEXT NOT NULL,
    conflict_detected INTEGER NOT NULL,
    semantic_checked INTEGER NOT NULL,
    latency_s REAL NOT NULL,
    cost_usd REAL,
    failed INTEGER NOT NULL,
    error_type TEXT,
    error_message TEXT
);
"""


class TraceStore:
    def __init__(self, db_path: Path | str):
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(self.db_path)
        self._conn.execute(SCHEMA)
        self._conn.commit()

    def record(
        self,
        *,
        run_batch: str,
        question_id: str,
        query: str,
        model: str,
        judge_model: str | None,
        answer: str | None,
        verified: bool,
        verify_reasons: list[str],
        retries: int,
        retry_history: list[list[str]],
        conflict_detected: bool,
        semantic_checked: bool,
        latency_s: float,
        cost_usd: float | None,
        failed: bool = False,
        error_type: str | None = None,
        error_message: str | None = None,
    ) -> None:
        self._conn.execute(
            """INSERT INTO runs (run_batch, recorded_at, question_id, query, model, judge_model, answer,
               verified, verify_reasons, retries, retry_history, conflict_detected, semantic_checked,
               latency_s, cost_usd, failed, error_type, error_message)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (
                run_batch,
                time.time(),
                question_id,
                query,
                model,
                judge_model,
                answer,
                int(verified),
                json.dumps(verify_reasons),
                retries,
                json.dumps(retry_history),
                int(conflict_detected),
                int(semantic_checked),
                latency_s,
                cost_usd,
                int(failed),
                error_type,
                error_message,
            ),
        )
        self._conn.commit()

    def verified_rate_trend(self) -> list[dict]:
        """One row per run_batch -- verified_rate and avg latency, oldest first."""
        cur = self._conn.execute(
            """SELECT run_batch, MIN(recorded_at) as recorded_at, AVG(verified) as verified_rate,
               AVG(latency_s) as avg_latency_s, COUNT(*) as n
               FROM runs GROUP BY run_batch ORDER BY recorded_at"""
        )
        cols = [c[0] for c in cur.description]
        return [dict(zip(cols, row)) for row in cur.fetchall()]

    def close(self) -> None:
        self._conn.close()
