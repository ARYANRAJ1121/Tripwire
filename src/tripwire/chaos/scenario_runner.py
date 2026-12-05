"""Runs one chaos scenario end-to-end against the live pipeline + COALAI."""
from __future__ import annotations

import time
from dataclasses import asdict, dataclass

from tripwire import pipeline
from tripwire.chaos.docker_fault import start_container, stop_container
from tripwire.gateway_client import GatewayClient
from tripwire.retrieval import BM25Retriever


@dataclass
class ScenarioResult:
    scenario_name: str
    target_container: str
    pre_fault_ok: bool
    during_fault_failed: bool
    during_fault_error_type: str | None
    during_fault_time_to_fail_s: float
    recovery_time_s: float | None  # time from restart until a real query succeeds again
    post_recovery_ok: bool


def run_ollama_outage_scenario(
    query: str,
    retriever: BM25Retriever,
    client: GatewayClient,
    model: str,
    target_container: str = "coalai_ollama",
    recovery_timeout_s: float = 60.0,
    poll_interval_s: float = 2.0,
) -> ScenarioResult:
    pre = pipeline.run(query, retriever, client, model=model)
    pre_fault_ok = pre.verified and not pre.failed

    stop_container(target_container)

    during_start = time.perf_counter()
    during = pipeline.run(query, retriever, client, model=model)
    during_time_to_fail = time.perf_counter() - during_start

    start_container(target_container)

    recovery_start = time.perf_counter()
    recovery_time_s = None
    post_recovery_ok = False
    while time.perf_counter() - recovery_start < recovery_timeout_s:
        probe = pipeline.run(query, retriever, client, model=model)
        if probe.verified and not probe.failed:
            recovery_time_s = time.perf_counter() - recovery_start
            post_recovery_ok = True
            break
        time.sleep(poll_interval_s)

    return ScenarioResult(
        scenario_name="ollama-outage",
        target_container=target_container,
        pre_fault_ok=pre_fault_ok,
        during_fault_failed=during.failed,
        during_fault_error_type=during.error_type,
        during_fault_time_to_fail_s=round(during_time_to_fail, 2),
        recovery_time_s=round(recovery_time_s, 2) if recovery_time_s is not None else None,
        post_recovery_ok=post_recovery_ok,
    )


def result_to_dict(result: ScenarioResult) -> dict:
    return asdict(result)
