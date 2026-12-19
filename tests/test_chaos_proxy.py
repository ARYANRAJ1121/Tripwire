import json
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import httpx
import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from tripwire.chaos_proxy import make_handler, parse_fault


def _free_port():
    s = ThreadingHTTPServer(("127.0.0.1", 0), BaseHTTPRequestHandler)
    port = s.server_address[1]
    s.server_close()
    return port


class _FakeUpstreamHandler(BaseHTTPRequestHandler):
    """A tiny stand-in for a real provider: echoes back a fixed JSON body
    (or a real SSE stream of chunks, for /stream paths) and records whether
    the Authorization header reached it unmodified."""

    seen_auth = []

    def log_message(self, *a):
        pass

    def do_POST(self):
        _FakeUpstreamHandler.seen_auth.append(self.headers.get("Authorization"))
        length = int(self.headers.get("Content-Length", 0) or 0)
        self.rfile.read(length)

        if self.path == "/stream":
            # A real SSE completion: several "data: ..." events, sent one
            # at a time with small pauses, like a live token stream.
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.end_headers()
            for i in range(5):
                event = f"data: {json.dumps({'choices': [{'delta': {'content': f'tok{i} '}}]})}\n\n".encode()
                self.wfile.write(event)
                self.wfile.flush()
                time.sleep(0.05)
            self.wfile.write(b"data: [DONE]\n\n")
            return

        body = json.dumps({"id": "chatcmpl-fake", "choices": [{"message": {"content": "real answer"}}]}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


@pytest.fixture
def servers():
    upstream_port = _free_port()
    proxy_port = _free_port()

    upstream = ThreadingHTTPServer(("127.0.0.1", upstream_port), _FakeUpstreamHandler)
    t1 = threading.Thread(target=upstream.serve_forever, daemon=True)
    t1.start()

    client = httpx.Client()
    handler = make_handler(f"http://127.0.0.1:{upstream_port}", client)
    proxy = ThreadingHTTPServer(("127.0.0.1", proxy_port), handler)
    t2 = threading.Thread(target=proxy.serve_forever, daemon=True)
    t2.start()

    time.sleep(0.1)
    yield f"http://127.0.0.1:{proxy_port}"

    proxy.shutdown()
    upstream.shutdown()
    client.close()


@pytest.fixture
def token_servers():
    upstream_port = _free_port()
    proxy_port = _free_port()

    upstream = ThreadingHTTPServer(("127.0.0.1", upstream_port), _FakeUpstreamHandler)
    t1 = threading.Thread(target=upstream.serve_forever, daemon=True)
    t1.start()

    client = httpx.Client()
    handler = make_handler(f"http://127.0.0.1:{upstream_port}", client, token="s3cret")
    proxy = ThreadingHTTPServer(("127.0.0.1", proxy_port), handler)
    t2 = threading.Thread(target=proxy.serve_forever, daemon=True)
    t2.start()

    time.sleep(0.1)
    yield f"http://127.0.0.1:{proxy_port}"

    proxy.shutdown()
    upstream.shutdown()
    client.close()


def test_parse_fault_variants():
    assert parse_fault(None) is None
    assert parse_fault("delay:5") == ("delay", 5.0)
    assert parse_fault("error:503") == ("error", 503)
    assert parse_fault("truncate:80") == ("truncate", 80)
    assert parse_fault("delay") == ("delay", 1.0)
    assert parse_fault("stall:80:5") == ("stall", (80, 5.0))
    assert parse_fault("stall") == ("stall", (50, 5.0))


def test_passthrough_forwards_untouched(servers):
    _FakeUpstreamHandler.seen_auth.clear()
    r = httpx.post(servers + "/chat/completions", json={"q": "hi"},
                    headers={"Authorization": "Bearer sk-real-customer-key"})
    assert r.status_code == 200
    assert r.json()["choices"][0]["message"]["content"] == "real answer"
    # the proxy never inspects or stores the key -- it just relays it
    assert _FakeUpstreamHandler.seen_auth == ["Bearer sk-real-customer-key"]


def test_error_fault_never_reaches_upstream(servers):
    _FakeUpstreamHandler.seen_auth.clear()
    r = httpx.post(servers + "/chat/completions", json={"q": "hi"},
                    headers={"X-Tripwire-Fault": "error:503"})
    assert r.status_code == 503
    assert r.json()["error"]["code"] == 503
    assert _FakeUpstreamHandler.seen_auth == []  # proved it never forwarded


def test_truncate_fault_cuts_the_response(servers):
    r = httpx.post(servers + "/chat/completions", json={"q": "hi"},
                    headers={"X-Tripwire-Fault": "truncate:10"})
    assert r.status_code == 200
    assert len(r.content) == 10


def test_delay_fault_holds_the_request(servers):
    start = time.monotonic()
    r = httpx.post(servers + "/chat/completions", json={"q": "hi"},
                    headers={"X-Tripwire-Fault": "delay:0.3"})
    elapsed = time.monotonic() - start
    assert r.status_code == 200
    assert elapsed >= 0.3


def test_streaming_response_is_relayed_chunk_by_chunk(servers):
    with httpx.stream("POST", servers + "/stream", json={"stream": True}) as r:
        assert r.status_code == 200
        events = [line for line in r.iter_lines() if line.startswith("data:")]
    assert len(events) == 6  # 5 token events + the [DONE] sentinel
    assert "tok0" in events[0]
    assert events[-1] == "data: [DONE]"


def test_truncate_cuts_a_live_stream_mid_flight(servers):
    # Each "data: ..." event is ~45 bytes; cutting at 60 bytes should land
    # inside event #2, well before the real stream would have finished.
    with httpx.stream("POST", servers + "/stream", json={"stream": True},
                       headers={"X-Tripwire-Fault": "truncate:60"}) as r:
        received = b"".join(r.iter_raw())
    assert len(received) == 60
    assert b"[DONE]" not in received


def test_stall_fault_hangs_then_closes(servers):
    start = time.monotonic()
    with httpx.stream("POST", servers + "/stream", json={"stream": True},
                       headers={"X-Tripwire-Fault": "stall:20:0.3"}) as r:
        received = b"".join(r.iter_raw())
    elapsed = time.monotonic() - start
    assert len(received) == 20
    assert elapsed >= 0.3


def test_token_rejects_missing_or_wrong_token(token_servers):
    _FakeUpstreamHandler.seen_auth.clear()
    r = httpx.post(token_servers + "/chat/completions", json={"q": "hi"})
    assert r.status_code == 401
    assert _FakeUpstreamHandler.seen_auth == []

    r = httpx.post(token_servers + "/chat/completions", json={"q": "hi"},
                    headers={"X-Tripwire-Proxy-Token": "wrong"})
    assert r.status_code == 401
    assert _FakeUpstreamHandler.seen_auth == []  # never reached the fake upstream


def test_token_accepts_correct_token(token_servers):
    r = httpx.post(token_servers + "/chat/completions", json={"q": "hi"},
                    headers={"X-Tripwire-Proxy-Token": "s3cret"})
    assert r.status_code == 200
    assert r.json()["choices"][0]["message"]["content"] == "real answer"


def test_no_token_configured_stays_open(servers):
    # today's default behavior: no --token set, so no proxy-token header required
    r = httpx.post(servers + "/chat/completions", json={"q": "hi"})
    assert r.status_code == 200


def test_proxy_logs_every_request(servers, tmp_path, monkeypatch):
    import tripwire.chaos_proxy as cp
    log_path = tmp_path / "chaos_proxy_log.jsonl"
    monkeypatch.setattr(cp, "LOG_PATH", log_path)
    httpx.post(servers + "/chat/completions", json={"q": "hi"},
               headers={"X-Tripwire-Fault": "error:500"})
    # log_request() runs in the handler thread just after the response is
    # written, so give it a moment to land before reading the file back.
    deadline = time.monotonic() + 2
    while not log_path.exists() and time.monotonic() < deadline:
        time.sleep(0.02)
    lines = log_path.read_text(encoding="utf-8").strip().splitlines()
    assert len(lines) == 1
    entry = json.loads(lines[0])
    assert entry["fault"] == "error:500"
    assert entry["upstream_status"] == 500
    assert entry["latency_ms"] >= 0
