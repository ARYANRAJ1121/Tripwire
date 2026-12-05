"""Runs one chaos scenario end-to-end against the live pipeline + COALAI."""
from __future__ import annotations

import time
from dataclasses import asdict, dataclass

from tripwire import pipeline
from tripwire.chaos.budget_fault import drain_budget, restore_budget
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


def _poll_for_recovery(
    query: str, retriever: BM25Retriever, client: GatewayClient, model: str, timeout_s: float, poll_interval_s: float
) -> tuple[float | None, bool]:
    recovery_start = time.perf_counter()
    while time.perf_counter() - recovery_start < timeout_s:
        probe = pipeline.run(query, retriever, client, model=model)
        if probe.verified and not probe.failed:
            return time.perf_counter() - recovery_start, True
        time.sleep(poll_interval_s)
    return None, False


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
    try:
        during_start = time.perf_counter()
        during = pipeline.run(query, retriever, client, model=model)
        during_time_to_fail = time.perf_counter() - during_start
    finally:
        # Restore the fault even if the "during" call raised something unexpected --
        # a broken scenario script must never leave the service down.
        start_container(target_container)

    recovery_time_s, post_recovery_ok = _poll_for_recovery(
        query, retriever, client, model, recovery_timeout_s, poll_interval_s
    )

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


@dataclass
class BudgetScenarioResult:
    scenario_name: str
    tenant_id: str
    pre_fault_ok: bool
    during_fault_failed: bool
    during_fault_error_type: str | None
    during_fault_time_to_fail_s: float
    recovery_time_s: float | None
    post_recovery_ok: bool


def run_budget_exhaustion_scenario(
    query: str,
    retriever: BM25Retriever,
    client: GatewayClient,
    model: str,
    tenant_id: str,
    limit_usd: float = 0.01,
    synthetic_charge_usd: float = 1.00,
    recovery_timeout_s: float = 30.0,
    poll_interval_s: float = 1.0,
) -> BudgetScenarioResult:
    pre = pipeline.run(query, retriever, client, model=model)
    pre_fault_ok = pre.verified and not pre.failed

    synthetic_request_id = drain_budget(tenant_id, limit_usd=limit_usd, synthetic_charge_usd=synthetic_charge_usd)
    try:
        during_start = time.perf_counter()
        during = pipeline.run(query, retriever, client, model=model)
        during_time_to_fail = time.perf_counter() - during_start
    finally:
        restore_budget(tenant_id, synthetic_request_id)

    recovery_time_s, post_recovery_ok = _poll_for_recovery(
        query, retriever, client, model, recovery_timeout_s, poll_interval_s
    )

    return BudgetScenarioResult(
        scenario_name="budget-exhaustion",
        tenant_id=tenant_id,
        pre_fault_ok=pre_fault_ok,
        during_fault_failed=during.failed,
        during_fault_error_type=during.error_type,
        during_fault_time_to_fail_s=round(during_time_to_fail, 2),
        recovery_time_s=round(recovery_time_s, 2) if recovery_time_s is not None else None,
        post_recovery_ok=post_recovery_ok,
    )


def result_to_dict(result: ScenarioResult | BudgetScenarioResult) -> dict:
    return asdict(result)
