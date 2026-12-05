"""Fault injector: stops/starts a Docker container to simulate a provider outage.

This is the "process killer" injector from the HLD. COALAI's services run as
named Docker containers (coalai_ollama, coalai_app, ...), so controlling the
container is more precise and reproducible than killing a PID on the host.
"""
from __future__ import annotations

import subprocess
import time
from dataclasses import dataclass


class DockerCommandError(RuntimeError):
    pass


def _run(args: list[str]) -> str:
    result = subprocess.run(args, capture_output=True, text=True, timeout=30)
    if result.returncode != 0:
        raise DockerCommandError(f"{' '.join(args)} failed: {result.stderr.strip()}")
    return result.stdout.strip()


def stop_container(name: str) -> None:
    _run(["docker", "stop", name])


def start_container(name: str) -> None:
    _run(["docker", "start", name])


def health_status(name: str) -> str:
    """Returns 'healthy' | 'unhealthy' | 'starting' | 'none' (no healthcheck defined)."""
    out = _run(["docker", "inspect", "--format", "{{.State.Health.Status}}", name])
    return out or "none"


@dataclass(frozen=True)
class RecoveryResult:
    recovered: bool
    recovery_time_s: float


def wait_until_healthy(name: str, timeout_s: float = 60.0, poll_interval_s: float = 1.0) -> RecoveryResult:
    start = time.perf_counter()
    while time.perf_counter() - start < timeout_s:
        try:
            if health_status(name) == "healthy":
                return RecoveryResult(recovered=True, recovery_time_s=time.perf_counter() - start)
        except DockerCommandError:
            pass
        time.sleep(poll_interval_s)
    return RecoveryResult(recovered=False, recovery_time_s=time.perf_counter() - start)
