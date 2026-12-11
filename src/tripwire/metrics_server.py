"""Prometheus /metrics endpoint exposing eval + chaos results as scrapable
gauges, instead of only flat JSON files (README "What's not built").

Run: python -m tripwire.metrics_server            # serves :9108/metrics
docker-compose.monitoring.yml's Prometheus scrapes it on a timer; Grafana
reads from Prometheus. See monitoring/README.md for how to bring both up.

Every metric is computed fresh from eval/results/*.json and
eval/results/trace.db on each scrape, not cached -- a Prometheus poll always
reflects whatever eval/chaos run was most recently written to disk, with no
separate "refresh" step to remember to run.
"""
from __future__ import annotations

import json
from pathlib import Path
from wsgiref.simple_server import make_server

from prometheus_client import CollectorRegistry, make_wsgi_app
from prometheus_client.core import GaugeMetricFamily

from tripwire.trace_store import TraceStore

ROOT = Path(__file__).resolve().parent.parent.parent
RESULTS = ROOT / "eval" / "results"
PORT = 9108

CHAOS_FILES = {
    "chaos_ollama_outage_v1.json": "ollama-outage",
    "chaos_budget_exhaustion_v1.json": "budget-exhaustion",
    "chaos_network_partition_v1.json": "network-partition",
}


def _read_json(name: str) -> dict | None:
    path = RESULTS / name
    if not path.exists():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


class TripwireCollector:
    def collect(self):
        pipeline = _read_json("pipeline_latest.json")
        if pipeline:
            model_label = [pipeline.get("judge_model", "unknown")]

            g = GaugeMetricFamily(
                "tripwire_verified_rate",
                "Fraction of the most recent eval run that passed verification",
                labels=["model"],
            )
            g.add_metric(model_label, pipeline["verified_rate"])
            yield g

            g = GaugeMetricFamily(
                "tripwire_retry_rate",
                "Fraction of the most recent eval run that needed at least one retry",
                labels=["model"],
            )
            g.add_metric(model_label, pipeline["retry_rate"])
            yield g

            g = GaugeMetricFamily(
                "tripwire_avg_latency_seconds",
                "Average per-question latency in the most recent eval run",
                labels=["model"],
            )
            g.add_metric(model_label, pipeline["avg_latency_s"])
            yield g

        # retriever_comparison.json covers BM25 at every k baseline_v1.json would
        # (plus hybrid) -- using both would emit two series with identical labels,
        # which Prometheus rejects as a duplicate metric on scrape.
        recall_family = GaugeMetricFamily(
            "tripwire_retrieval_recall_at_k",
            "Retrieval recall@k by retriever",
            labels=["retriever", "k"],
        )
        has_recall = False
        comparison = _read_json("retriever_comparison.json")
        if comparison:
            for k, row in comparison["by_k"].items():
                recall_family.add_metric(["bm25", str(k)], row["bm25_recall_at_k"])
                recall_family.add_metric(["hybrid", str(k)], row["hybrid_recall_at_k"])
                has_recall = True
        else:
            baseline = _read_json("baseline_v1.json")
            if baseline:
                recall_family.add_metric(["bm25", str(baseline["k"])], baseline["recall_at_k"])
                has_recall = True
        if has_recall:
            yield recall_family

        recovery_family = GaugeMetricFamily(
            "tripwire_chaos_recovery_time_seconds",
            "Measured recovery time for a chaos scenario",
            labels=["scenario"],
        )
        fail_family = GaugeMetricFamily(
            "tripwire_chaos_time_to_fail_seconds",
            "Time for the pipeline to report failure once the fault was injected",
            labels=["scenario"],
        )
        has_chaos = False
        for fname, scenario in CHAOS_FILES.items():
            chaos = _read_json(fname)
            if not chaos:
                continue
            has_chaos = True
            if chaos.get("recovery_time_s") is not None:
                recovery_family.add_metric([scenario], chaos["recovery_time_s"])
            fail_family.add_metric([scenario], chaos["during_fault_time_to_fail_s"])
        if has_chaos:
            yield recovery_family
            yield fail_family

        db_path = RESULTS / "trace.db"
        if db_path.exists():
            store = TraceStore(db_path)
            trend = store.verified_rate_trend()
            store.close()
            if trend:
                latest = trend[-1]
                g = GaugeMetricFamily(
                    "tripwire_trace_latest_verified_rate",
                    "verified_rate for the most recent recorded eval run batch in the trace store",
                    labels=["run_batch"],
                )
                g.add_metric([latest["run_batch"]], latest["verified_rate"])
                yield g

                g = GaugeMetricFamily(
                    "tripwire_trace_total_runs",
                    "Total number of individual question-runs recorded in the trace store",
                )
                g.add_metric([], float(sum(t["n"] for t in trend)))
                yield g


def build_app():
    registry = CollectorRegistry()
    registry.register(TripwireCollector())
    return make_wsgi_app(registry)


def main() -> None:
    app = build_app()
    with make_server("0.0.0.0", PORT, app) as httpd:
        print(f"Tripwire metrics exporter listening on :{PORT}/metrics")
        httpd.serve_forever()


if __name__ == "__main__":
    main()
