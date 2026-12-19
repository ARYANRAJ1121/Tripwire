"""A drop-in chaos proxy for someone else's AI pipeline (README "quickest
setup for a third party").

Tripwire's three existing fault injectors (docker_fault.py, budget_fault.py,
network_fault.py) work by reaching directly into COALAI's own Docker
container and Postgres ledger. That only works because COALAI is this
project's own system under test -- it is not something you can do to a
stranger's infrastructure.

This module is the honest alternative for a third party: point your
OpenAI-compatible client's base_url at this proxy instead of your real
provider. With no special header, every request is forwarded untouched --
it is a no-op pass-through, safe to leave wired in permanently. Add one
request header to turn on a fault for that single call:

    X-Tripwire-Fault: delay:5        # hold the request open 5s, then forward
    X-Tripwire-Fault: error:503      # return a synthetic error, never forward
    X-Tripwire-Fault: truncate:80    # forward, then cut the response to 80 bytes

The proxy never sees or stores your provider key: it forwards whatever
Authorization header your client already sends, unmodified, straight
upstream. Every request is logged to eval/results/chaos_proxy_log.jsonl
(fault, upstream status, latency) so a run leaves the same kind of evidence
trail as the other three fault injectors.

Run: python -m tripwire.chaos_proxy --upstream https://api.openai.com/v1 --port 9109
"""
from __future__ import annotations

import argparse
import json
import time
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urljoin

import httpx

ROOT = Path(__file__).resolve().parent.parent.parent
LOG_PATH = ROOT / "eval" / "results" / "chaos_proxy_log.jsonl"

HOP_BY_HOP = {
    "connection", "keep-alive", "proxy-authenticate", "proxy-authorization",
    "te", "trailers", "transfer-encoding", "upgrade", "host", "content-length",
}


def parse_fault(header_value: str | None):
    """'delay:5' -> ('delay', 5.0); 'error:503' -> ('error', 503); None -> None."""
    if not header_value:
        return None
    kind, _, arg = header_value.partition(":")
    kind = kind.strip().lower()
    if kind == "delay":
        return ("delay", float(arg or 1))
    if kind == "error":
        return ("error", int(arg or 503))
    if kind == "truncate":
        return ("truncate", int(arg or 50))
    return None


def log_request(fault, upstream_status, latency_ms, path):
    entry = {
        "ts": datetime.now(timezone.utc).isoformat(),
        "path": path,
        "fault": f"{fault[0]}:{fault[1]}" if fault else None,
        "upstream_status": upstream_status,
        "latency_ms": round(latency_ms, 2),
    }
    LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
    with LOG_PATH.open("a", encoding="utf-8") as f:
        f.write(json.dumps(entry) + "\n")


def make_handler(upstream: str, client: httpx.Client):
    class ProxyHandler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, *args):  # silence default stderr access log
            pass

        def _handle(self):
            start = time.monotonic()
            fault = parse_fault(self.headers.get("X-Tripwire-Fault"))
            path = self.path

            if fault and fault[0] == "error":
                body = json.dumps({
                    "error": {
                        "message": "Injected by Tripwire's chaos proxy, not the real upstream.",
                        "type": "tripwire_injected_fault",
                        "code": fault[1],
                    }
                }).encode("utf-8")
                self.send_response(fault[1])
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                log_request(fault, fault[1], (time.monotonic() - start) * 1000, path)
                return

            if fault and fault[0] == "delay":
                time.sleep(fault[1])

            length = int(self.headers.get("Content-Length", 0) or 0)
            body = self.rfile.read(length) if length else b""
            fwd_headers = {
                k: v for k, v in self.headers.items() if k.lower() not in HOP_BY_HOP
            }

            try:
                resp = client.request(
                    self.command, urljoin(upstream + "/", path.lstrip("/")),
                    headers=fwd_headers, content=body, timeout=120,
                )
            except httpx.HTTPError as e:
                err = json.dumps({"error": {"message": f"Upstream unreachable: {e}"}}).encode()
                self.send_response(502)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(err)))
                self.end_headers()
                self.wfile.write(err)
                log_request(fault, 502, (time.monotonic() - start) * 1000, path)
                return

            resp_body = resp.content
            if fault and fault[0] == "truncate":
                resp_body = resp_body[: fault[1]]

            self.send_response(resp.status_code)
            for k, v in resp.headers.items():
                if k.lower() not in HOP_BY_HOP:
                    self.send_header(k, v)
            self.send_header("Content-Length", str(len(resp_body)))
            self.end_headers()
            self.wfile.write(resp_body)
            log_request(fault, resp.status_code, (time.monotonic() - start) * 1000, path)

        do_GET = _handle
        do_POST = _handle
        do_PUT = _handle
        do_DELETE = _handle

    return ProxyHandler


def serve(upstream: str, port: int):
    client = httpx.Client()
    handler = make_handler(upstream.rstrip("/"), client)
    httpd = ThreadingHTTPServer(("0.0.0.0", port), handler)
    print(f"Tripwire chaos proxy: forwarding to {upstream} on :{port} "
          f"(no header -> pass-through; X-Tripwire-Fault: delay:N | error:CODE | truncate:N)")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        httpd.server_close()
        client.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--upstream", required=True, help="Real provider base URL, e.g. https://api.openai.com/v1")
    parser.add_argument("--port", type=int, default=9109)
    args = parser.parse_args()
    serve(args.upstream, args.port)


if __name__ == "__main__":
    main()
