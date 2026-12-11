"""CLI entrypoint for the Prometheus metrics exporter.

Run: python run_metrics_server.py                 # serves :9108/metrics
Then `docker compose up -d` brings up Prometheus (scrapes this) and Grafana
(reads from Prometheus, dashboard auto-provisioned) -- see monitoring/.
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "src"))

from tripwire.metrics_server import main  # noqa: E402

if __name__ == "__main__":
    main()
