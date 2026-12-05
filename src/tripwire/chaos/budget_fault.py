"""Fault injector: simulates a tenant's budget already being exhausted.

Reads COALAI's own accounting/service.py check_budget_limit logic rather
than guessing: a budget row with limit_usd <= 0 DISABLES enforcement (not
"always exceeded"), so draining means inserting a small positive limit plus
a synthetic ledger charge that exceeds it -- not zeroing anything out. Local
Ollama calls cost $0, so without a synthetic charge, budget exhaustion can
never actually be reached through this tenant's real traffic.

Writes directly to COALAI's Postgres via `docker exec`, since no admin API
for this exists yet (see docs/findings.md). Every write here is reversed by
restore_budget using the exact row id returned by drain_budget -- this
injector must leave the tenant's billing state exactly as it found it.
"""
from __future__ import annotations

import subprocess
import uuid

POSTGRES_CONTAINER = "coalai_postgres"


class PsqlError(RuntimeError):
    pass


def _psql(sql: str) -> str:
    result = subprocess.run(
        ["docker", "exec", POSTGRES_CONTAINER, "psql", "-U", "coalai", "-d", "coalai", "-t", "-c", sql],
        capture_output=True,
        text=True,
        timeout=15,
    )
    if result.returncode != 0:
        raise PsqlError(f"psql failed: {result.stderr.strip()}")
    return result.stdout.strip()


def drain_budget(tenant_id: str, limit_usd: float = 0.01, synthetic_charge_usd: float = 1.00) -> str:
    """Makes the tenant's current-month spend exceed its budget. Returns the
    synthetic ledger row's request_id, which restore_budget needs to undo
    exactly this change and nothing else."""
    uuid.UUID(tenant_id)  # fail loudly on a malformed id rather than build bad SQL
    request_id = str(uuid.uuid4())

    # Both inserts in one psql call: Postgres's simple query protocol wraps multiple
    # semicolon-separated statements in one implicit transaction, so if the ledger
    # insert fails, the budget insert is rolled back too -- no orphaned budget row.
    _psql(
        f"INSERT INTO budgets (tenant_id, period, limit_usd) VALUES "
        f"('{tenant_id}', 'MONTHLY', {float(limit_usd)}) "
        f"ON CONFLICT (tenant_id) DO UPDATE SET limit_usd = {float(limit_usd)};"
        "INSERT INTO accounting_ledger "
        "(request_id, tenant_id, model_id, provider, input_tokens, output_tokens, "
        "estimated_cost_usd, cache_hit, status) VALUES "
        f"('{request_id}', '{tenant_id}', 'tripwire-synthetic', 'tripwire-chaos', 0, 0, "
        f"{float(synthetic_charge_usd)}, false, 'CONFIRMED');"
    )
    return request_id


def restore_budget(tenant_id: str, synthetic_request_id: str) -> None:
    uuid.UUID(tenant_id)
    uuid.UUID(synthetic_request_id)
    _psql(f"DELETE FROM accounting_ledger WHERE request_id = '{synthetic_request_id}';")
    _psql(f"DELETE FROM budgets WHERE tenant_id = '{tenant_id}';")
