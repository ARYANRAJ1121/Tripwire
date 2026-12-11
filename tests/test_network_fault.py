import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from tripwire.chaos.network_fault import DockerCommandError, disconnect_network, is_connected, reconnect_network


def _ok_result(stdout: str = ""):
    result = MagicMock()
    result.returncode = 0
    result.stdout = stdout
    result.stderr = ""
    return result


def _fail_result(stderr: str = "boom"):
    result = MagicMock()
    result.returncode = 1
    result.stdout = ""
    result.stderr = stderr
    return result


@patch("tripwire.chaos.network_fault.subprocess.run")
def test_disconnect_network_calls_docker_with_correct_args(mock_run):
    mock_run.return_value = _ok_result()
    disconnect_network("coalai_app", "coalai_default")

    args = mock_run.call_args.args[0]
    assert args == ["docker", "network", "disconnect", "coalai_default", "coalai_app"]


@patch("tripwire.chaos.network_fault.subprocess.run")
def test_reconnect_network_calls_docker_with_correct_args(mock_run):
    mock_run.return_value = _ok_result()
    reconnect_network("coalai_app", "coalai_default")

    args = mock_run.call_args.args[0]
    assert args == ["docker", "network", "connect", "coalai_default", "coalai_app"]


@patch("tripwire.chaos.network_fault.subprocess.run")
def test_disconnect_network_raises_on_docker_failure(mock_run):
    mock_run.return_value = _fail_result("no such network")
    with pytest.raises(DockerCommandError):
        disconnect_network("coalai_app", "nonexistent")


@patch("tripwire.chaos.network_fault.subprocess.run")
def test_is_connected_true_when_network_present(mock_run):
    mock_run.return_value = _ok_result('{"coalai_default":{"IPAddress":"172.20.0.5"}}')
    status = is_connected("coalai_app", "coalai_default")
    assert status.connected is True


@patch("tripwire.chaos.network_fault.subprocess.run")
def test_is_connected_false_when_network_absent(mock_run):
    mock_run.return_value = _ok_result("{}")
    status = is_connected("coalai_app", "coalai_default")
    assert status.connected is False
