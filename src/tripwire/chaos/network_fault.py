"""Fault injector: disconnects a container from its Docker network to simulate
a network partition, instead of killing the process (docker_fault.py).

Scoped down from the originally-planned "network-fault proxy / process-killer
on Groq/OpenRouter" (README "What's not built"): a true per-provider fault --
blocking only egress to api.groq.com while leaving Ollama reachable -- needs a
TLS-terminating proxy (Toxiproxy-style) with a DNS/hosts-file redirect so the
container's TLS handshake still targets the right hostname while traffic
actually routes through the proxy. That's a real, legitimate chaos-engineering
pattern, but it's also the kind of fragile, hard-to-verify-blind setup this
project's own values argue against building quickly without live verification.

What this delivers instead is still a genuinely new, previously-missing fault
type: a full network partition (container stays alive, process doesn't die,
but all network I/O fails) rather than a process kill (docker_fault.py). The
pipeline's error-handling path differs in a way worth measuring: a stopped
container fails fast with a clear "connection refused"; a network partition
can instead hang until a client-side timeout, which is a different, less
forgiving failure mode to recover from cleanly.
"""
from __future__ import annotations

import subprocess
from dataclasses import dataclass


class DockerCommandError(RuntimeError):
    pass


def _run(args: list[str]) -> str:
    result = subprocess.run(args, capture_output=True, text=True, timeout=30)
    if result.returncode != 0:
        raise DockerCommandError(f"{' '.join(args)} failed: {result.stderr.strip()}")
    return result.stdout.strip()


def disconnect_network(container: str, network: str) -> None:
    _run(["docker", "network", "disconnect", network, container])


def reconnect_network(container: str, network: str) -> None:
    _run(["docker", "network", "connect", network, container])


@dataclass(frozen=True)
class NetworkStatus:
    connected: bool


def is_connected(container: str, network: str) -> NetworkStatus:
    out = _run(["docker", "inspect", "--format", "{{json .NetworkSettings.Networks}}", container])
    return NetworkStatus(connected=network in out)
