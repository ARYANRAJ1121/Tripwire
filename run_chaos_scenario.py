"""CLI entrypoint for a chaos scenario.

Run: python run_chaos_scenario.py scenarios/ollama_outage.yaml

Requires COALAI's docker stack to be running (this script stops/starts one
of its containers on purpose).
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

if sys.stdout.encoding and sys.stdout.encoding.lower() != "utf-8":
    sys.stdout.reconfigure(encoding="utf-8")  # Windows console defaults to cp1252; model output isn't ASCII-only

import yaml

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "src"))

from tripwire.chaos.scenario_runner import (  # noqa: E402
    result_to_dict,
    run_budget_exhaustion_scenario,
    run_network_partition_scenario,
    run_ollama_outage_scenario,
)
from tripwire.corpus import load_corpus  # noqa: E402
from tripwire.gateway_client import GatewayClient  # noqa: E402
from tripwire.retrieval import BM25Retriever  # noqa: E402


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
    if len(sys.argv) != 2:
        print("usage: python run_chaos_scenario.py <scenario.yaml>")
        sys.exit(1)

    _load_dotenv(ROOT / ".env")
    scenario = yaml.safe_load(Path(sys.argv[1]).read_text(encoding="utf-8"))

    documents = load_corpus(ROOT / "data" / "guidelines")
    retriever = BM25Retriever(documents)
    model = os.environ.get("TRIPWIRE_GATEWAY_MODEL", "llama3.2:3b")
    client = GatewayClient()

    print(f"Running scenario: {scenario['name']} (fault_type={scenario['fault_type']})")
    fault_type = scenario["fault_type"]
    if fault_type == "container_stop":
        result = run_ollama_outage_scenario(
            query=scenario["query"],
            retriever=retriever,
            client=client,
            model=model,
            target_container=scenario["target_container"],
            recovery_timeout_s=scenario.get("recovery_timeout_s", 60),
        )
    elif fault_type == "budget_drain":
        result = run_budget_exhaustion_scenario(
            query=scenario["query"],
            retriever=retriever,
            client=client,
            model=model,
            tenant_id=scenario["tenant_id"],
            limit_usd=scenario.get("limit_usd", 0.01),
            synthetic_charge_usd=scenario.get("synthetic_charge_usd", 1.00),
            recovery_timeout_s=scenario.get("recovery_timeout_s", 30),
        )
    elif fault_type == "network_partition":
        result = run_network_partition_scenario(
            query=scenario["query"],
            retriever=retriever,
            client=client,
            model=model,
            target_container=scenario["target_container"],
            network=scenario["network"],
            recovery_timeout_s=scenario.get("recovery_timeout_s", 60),
        )
    else:
        print(f"unknown fault_type: {fault_type}")
        sys.exit(1)
    client.close()

    out_path = ROOT / "eval" / "results" / f"chaos_{scenario['name'].replace('-', '_')}_v1.json"
    out_path.write_text(json.dumps(result_to_dict(result), indent=2), encoding="utf-8")

    print(json.dumps(result_to_dict(result), indent=2))
    print(f"\nWrote {out_path.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
