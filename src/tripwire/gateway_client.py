"""Thin client for COALAI's OpenAI-compatible /v1/chat/completions endpoint.

COALAI is treated as an external dependency here: this module only calls
its public API and never imports COALAI's own code.
"""
from __future__ import annotations

import os
import time
from dataclasses import dataclass

import httpx


@dataclass(frozen=True)
class ChatResult:
    text: str
    latency_s: float
    prompt_tokens: int | None
    completion_tokens: int | None
    cost_usd: float | None


class GatewayClient:
    def __init__(self, base_url: str | None = None, api_key: str | None = None, timeout_s: float = 30.0):
        self.base_url = (base_url or os.environ.get("TRIPWIRE_GATEWAY_URL", "http://localhost:8000/v1")).rstrip("/")
        self.api_key = api_key or os.environ.get("TRIPWIRE_GATEWAY_API_KEY", "")
        self._client = httpx.Client(timeout=timeout_s)

    def chat(self, messages: list[dict], model: str) -> ChatResult:
        headers = {"Authorization": f"Bearer {self.api_key}"} if self.api_key else {}
        start = time.perf_counter()
        resp = self._client.post(
            f"{self.base_url}/chat/completions",
            headers=headers,
            json={"model": model, "messages": messages},
        )
        resp.raise_for_status()
        latency_s = time.perf_counter() - start
        body = resp.json()
        usage = body.get("usage") or {}
        coalai_meta = body.get("coalai") or {}
        return ChatResult(
            text=body["choices"][0]["message"]["content"],
            latency_s=latency_s,
            prompt_tokens=usage.get("prompt_tokens"),
            completion_tokens=usage.get("completion_tokens"),
            cost_usd=coalai_meta.get("estimated_cost_usd"),
        )

    def close(self) -> None:
        self._client.close()
