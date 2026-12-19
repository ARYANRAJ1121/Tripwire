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
it is a no-op pass-through, safe to leave wired in permanently. The proxy
always forwards the upstream response as a live byte stream (not buffered
and replayed), so a real `"stream": true` SSE completion is relayed chunk
by chunk exactly as the client would see it from the real provider. Add one
request header to turn on a fault for that single call:

    X-Tripwire-Fault: delay:5          # hold the request open 5s, then forward normally
    X-Tripwire-Fault: error:503        # return a synthetic error, never forward upstream
    X-Tripwire-Fault: truncate:80      # forward live, then cut the stream after 80 bytes and close
    X-Tripwire-Fault: stall:80:5       # forward 80 bytes, then hang for 5s before closing

truncate and stall act mid-stream: for a streaming completion they cut the
SSE event stream itself, not a buffered response, so they reproduce the
failure mode an agent actually hits -- a connection that dies or freezes
partway through a response it has already started rendering to the user.

The proxy never sees or stores your provider key: it forwards whatever
Authorization header your client already sends, unmodified, straight
upstream. Every request is logged to eval/results/chaos_proxy_log.jsonl
(fault, upstream status, latency) so a run leaves the same kind of evidence
trail as the other three fault injectors.

By default the proxy is fully open: anyone who can reach the port can send
X-Tripwire-Fault headers and inject faults into your traffic, or use it as
an open relay to whatever --upstream it's pointed at. For anything beyond
local/trusted use, set a shared secret with --token SECRET (or the
TRIPWIRE_PROXY_TOKEN env var) and every request must then present it as
`X-Tripwire-Proxy-Token: SECRET` -- a separate header from the real
Authorization header, which keeps flowing to upstream untouched. A request
with a missing or wrong proxy token gets a 401 immediately: nothing is
forwarded upstream and no fault logic runs. This only protects the proxy
itself, not whatever real provider API key clients send through it, and it
is not a substitute for TLS -- without TLS the token travels in plaintext.

Run: python -m tripwire.chaos_proxy --upstream https://api.openai.com/v1 --port 9109
Run with auth: python -m tripwire.chaos_proxy --upstream https://api.openai.com/v1 --port 9109 --token SECRET
"""
from __future__ import annotations

import argparse
import hmac
import json
import os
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
    """'delay:5' -> ('delay', 5.0); 'error:503' -> ('error', 503);
    'truncate:80' -> ('truncate', 80); 'stall:80:5' -> ('stall', (80, 5.0)); None -> None."""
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
    if kind == "stall":
        bytes_part, _, secs_part = arg.partition(":")
        return ("stall", (int(bytes_part or 50), float(secs_part or 5)))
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


def make_handler(upstream: str, client: httpx.Client, token: str | None = None):
    class ProxyHandler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, *args):  # silence default stderr access log
            pass

        def _handle(self):
            start = time.monotonic()
            path = self.path

            if token:
                presented = self.headers.get("X-Tripwire-Proxy-Token", "")
                if not hmac.compare_digest(presented, token):
                    body = json.dumps({
                        "error": {
                            "message": "Missing or incorrect X-Tripwire-Proxy-Token.",
                            "type": "tripwire_unauthorized",
                        }
                    }).encode("utf-8")
                    self.send_response(401)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                    return

            fault = parse_fault(self.headers.get("X-Tripwire-Fault"))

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
            url = urljoin(upstream + "/", path.lstrip("/"))

            # Always forward live, byte-by-byte, rather than buffering the
            # whole upstream response first -- a real streaming (SSE)
            # completion gets relayed chunk by chunk, and truncate/stall can
            # cut it mid-flight the way a real dropped connection would.
            try:
                cm = client.stream(self.command, url, headers=fwd_headers, content=body, timeout=120)
                resp = cm.__enter__()
            except httpx.HTTPError as e:
                err = json.dumps({"error": {"message": f"Upstream unreachable: {e}"}}).encode()
                self.send_response(502)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(err)))
                self.end_headers()
                self.wfile.write(err)
                log_request(fault, 502, (time.monotonic() - start) * 1000, path)
                return

            status = resp.status_code
            try:
                self.send_response(status)
                for k, v in resp.headers.items():
                    if k.lower() not in HOP_BY_HOP and k.lower() != "content-length":
                        self.send_header(k, v)
                # No Content-Length (we don't know the final size up front,
                # and a fault may cut the body short): close the connection
                # at the end of the response instead of reusing it.
                self.send_header("Connection", "close")
                self.close_connection = True
                self.end_headers()

                cut_at = fault[1] if fault and fault[0] == "truncate" else None
                stall = fault[1] if fault and fault[0] == "stall" else None
                sent = 0
                for chunk in resp.iter_bytes():
                    limit = cut_at if cut_at is not None else (stall[0] if stall else None)
                    if limit is not None and sent + len(chunk) > limit:
                        chunk = chunk[: max(0, limit - sent)]
                    if chunk:
                        self.wfile.write(chunk)
                        self.wfile.flush()
                        sent += len(chunk)
                    if limit is not None and sent >= limit:
                        if stall:
                            time.sleep(stall[1])
                        break
            finally:
                cm.__exit__(None, None, None)

            log_request(fault, status, (time.monotonic() - start) * 1000, path)

        do_GET = _handle
        do_POST = _handle
        do_PUT = _handle
        do_DELETE = _handle

    return ProxyHandler


def serve(upstream: str, port: int, token: str | None = None):
    client = httpx.Client()
    handler = make_handler(upstream.rstrip("/"), client, token)
    httpd = ThreadingHTTPServer(("0.0.0.0", port), handler)
    auth_note = (
        "X-Tripwire-Proxy-Token required (protects this proxy only, not your "
        "provider key; no substitute for TLS -- set a token without TLS and it "
        "travels in plaintext)" if token else
        "no proxy token set -- open to anyone who can reach this port"
    )
    print(f"Tripwire chaos proxy: forwarding to {upstream} on :{port} "
          f"(no X-Tripwire-Fault header -> pass-through; "
          f"X-Tripwire-Fault: delay:N | error:CODE | truncate:N | stall:N:SECS; {auth_note})")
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
    parser.add_argument(
        "--token",
        default=None,
        help="Shared secret clients must present as 'X-Tripwire-Proxy-Token: SECRET'. "
             "Falls back to the TRIPWIRE_PROXY_TOKEN env var. Unset (default): proxy is open, "
             "matching today's behavior.",
    )
    args = parser.parse_args()
    token = args.token or os.environ.get("TRIPWIRE_PROXY_TOKEN")
    serve(args.upstream, args.port, token)


if __name__ == "__main__":
    main()
