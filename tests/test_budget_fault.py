import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from tripwire.chaos.budget_fault import drain_budget, restore_budget

VALID_TENANT = "2c1ac860-6df8-4c43-97a8-f5181217d497"


def _ok_result():
    result = MagicMock()
    result.returncode = 0
    result.stdout = ""
    result.stderr = ""
    return result


@patch("tripwire.chaos.budget_fault.subprocess.run")
def test_drain_budget_rejects_malformed_tenant_id(mock_run):
    with pytest.raises(ValueError):
        drain_budget("not-a-uuid; DROP TABLE budgets;")
    mock_run.assert_not_called()


@patch("tripwire.chaos.budget_fault.subprocess.run")
def test_drain_budget_inserts_positive_limit_and_charge_exceeding_it(mock_run):
    mock_run.return_value = _ok_result()
    request_id = drain_budget(VALID_TENANT, limit_usd=0.01, synthetic_charge_usd=1.0)

    assert mock_run.call_count == 1
    sql = mock_run.call_args_list[0].args[0][-1]

    assert "0.01" in sql
    assert "INSERT INTO budgets" in sql
    assert request_id in sql
    assert "1.0" in sql


@patch("tripwire.chaos.budget_fault.subprocess.run")
def test_restore_budget_deletes_exactly_the_synthetic_row(mock_run):
    mock_run.return_value = _ok_result()
    request_id = "a0a0a0a0-0000-0000-0000-000000000000"
    restore_budget(VALID_TENANT, request_id)

    assert mock_run.call_count == 2
    ledger_delete_sql = mock_run.call_args_list[0].args[0][-1]
    budget_delete_sql = mock_run.call_args_list[1].args[0][-1]
    assert request_id in ledger_delete_sql
    assert VALID_TENANT in budget_delete_sql
