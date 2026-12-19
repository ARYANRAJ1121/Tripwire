"""CI gate: exercises the chaos proxy's live fault injection end-to-end.

Starts a fake local OpenAI-compatible upstream (same pattern as
tests/test_chaos_proxy.py) and the real chaos proxy in front of it, then
sends live HTTP requests through the proxy with different
X-Tripwire-Fault headers and asserts the faults actually produce the
broken behavior they claim to: error returns the injected status code,
truncate actually cuts the body short, delay actually adds latency, and
a plain request is forwarded byte-identical to the fake upstream's real
response. No real network or real provider is touched.

Run: python eval/check_chaos_proxy.py
Exit code 0 = all faults behave as advertised, 1 = one did not.
"""
from __future__ import annotations

import json
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from tripwire.chaos_proxy import make_handler

REAL_BODY = json.dumps(
    {"id": "chatcmpl-fake", "choices": [{"message": {"content": "real answer"}}]}
).encode()


class _FakeUpstreamHandler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_POST(self):
        length = int(self.headers.get("Content-Length", 0) or 0)
        self.rfile.read(length)
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(REAL_BODY)))
        self.end_headers()
        self.wfile.write(REAL_BODY)


def _free_port() -> int:
    s = ThreadingHTTPServer(("127.0.0.1", 0), BaseHTTPRequestHandler)
    port = s.server_address[1]
    s.server_close()
    return port


def main() -> int:
    upstream_port = _free_port()
    proxy_port = _free_port()

    upstream = ThreadingHTTPServer(("127.0.0.1", upstream_port), _FakeUpstreamHandler)
    threading.Thread(target=upstream.serve_forever, daemon=True).start()

    client = httpx.Client()
    handler = make_handler(f"http://127.0.0.1:{upstream_port}", client)
    proxy = ThreadingHTTPServer(("127.0.0.1", proxy_port), handler)
    threading.Thread(target=proxy.serve_forever, daemon=True).start()

    time.sleep(0.2)
    base = f"http://127.0.0.1:{proxy_port}"
    failures = []

    try:
        r = httpx.post(base + "/chat/completions", json={"q": "hi"}, timeout=10)
        if r.status_code != 200 or r.content != REAL_BODY:
            failures.append(
                f"pass-through: expected 200 + {REAL_BODY!r}, got {r.status_code} + {r.content!r}"
            )

        r = httpx.post(
            base + "/chat/completions",
            json={"q": "hi"},
            headers={"X-Tripwire-Fault": "error:503"},
            timeout=10,
        )
        if r.status_code != 503:
            failures.append(f"error fault: expected status 503, got {r.status_code}")
        elif r.json().get("error", {}).get("code") != 503:
            failures.append(f"error fault: injected body missing code 503: {r.text}")

        r = httpx.post(
            base + "/chat/completions",
            json={"q": "hi"},
            headers={"X-Tripwire-Fault": "truncate:20"},
            timeout=10,
        )
        if len(r.content) != 20:
            failures.append(f"truncate fault: expected 20 bytes, got {len(r.content)}")
        if r.content != REAL_BODY[:20]:
            failures.append("truncate fault: truncated bytes don't match upstream's real response prefix")

        start = time.monotonic()
        r = httpx.post(
            base + "/chat/completions",
            json={"q": "hi"},
            headers={"X-Tripwire-Fault": "delay:1"},
            timeout=10,
        )
        elapsed = time.monotonic() - start
        if elapsed < 1.0:
            failures.append(f"delay fault: expected >= 1s latency, measured {elapsed:.2f}s")
        if r.status_code != 200 or r.content != REAL_BODY:
            failures.append("delay fault: should forward normally after the delay")

        start = time.monotonic()
        r = httpx.post(
            base + "/chat/completions",
            json={"q": "hi"},
            headers={"X-Tripwire-Fault": "stall:10:1"},
            timeout=10,
        )
        elapsed = time.monotonic() - start
        if len(r.content) != 10:
            failures.append(f"stall fault: expected 10 bytes, got {len(r.content)}")
        if elapsed < 1.0:
            failures.append(f"stall fault: expected >= 1s hang before close, measured {elapsed:.2f}s")
    finally:
        proxy.shutdown()
        upstream.shutdown()
        client.close()

    if failures:
        print("CHAOS PROXY CHECK FAILED:")
        for f in failures:
            print(f" - {f}")
        return 1

    print("OK: chaos proxy fault injection (pass-through, error, truncate, delay, stall) all behave as advertised")
    return 0


if __name__ == "__main__":
    sys.exit(main())
