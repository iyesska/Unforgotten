from __future__ import annotations

import hashlib
import hmac
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from unforgotten import __version__
from unforgotten.core.errors import ValidationError
from unforgotten.core.webhooks import (
    SIGNATURE_HEADER,
    build_webhook_payload,
    clamp_webhook_retries,
    clamp_webhook_timeout,
    deliver_webhook,
    deliver_webhooks,
    normalize_webhook_secret,
    normalize_webhook_urls,
    should_notify,
    sign_webhook_payload,
    verify_webhook_signature,
)


class _Receiver:
    def __init__(self):
        self.requests: list[dict] = []
        self.flaky_failures = 2
        receiver = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):  # noqa: N802 - http.server hook name
                length = int(self.headers.get("Content-Length", "0"))
                body = self.rfile.read(length)
                receiver.requests.append(
                    {
                        "path": self.path,
                        "headers": {key.lower(): value for key, value in self.headers.items()},
                        "body": body,
                    }
                )
                status = 204 if self.path == "/ok" else 500
                if self.path == "/bad":
                    status = 400
                if self.path == "/flaky":
                    if receiver.flaky_failures > 0:
                        receiver.flaky_failures -= 1
                        status = 503
                    else:
                        status = 204
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                if status != 204:
                    self.wfile.write(b'{"error":"nope"}')
                else:
                    self.wfile.write(b"x" * 10000)

            def log_message(self, format, *args):  # noqa: A002 - silence test server logs
                return

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)

    @property
    def base_url(self) -> str:
        host, port = self.server.server_address
        return f"http://{host}:{port}"

    def __enter__(self):
        self.thread.start()
        return self

    def __exit__(self, *exc_info):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=5)


def test_normalize_webhook_urls_filters_and_validates():
    assert normalize_webhook_urls(None) == []
    assert normalize_webhook_urls(["", "   "]) == []
    assert normalize_webhook_urls(
        [
            " https://hooks.example.test/a ",
            "http://127.0.0.1:9999/b",
            "https://hooks.example.test/a",
            "",
        ]
    ) == ["https://hooks.example.test/a", "http://127.0.0.1:9999/b"]

    for bad in (
        "ftp://hooks.example.test/a",
        "hooks.example.test/a",
        "https://",
        "http:///nohost",
        "https://user:pass@hooks.example.test/a",
        "https://hooks.example.test/a b",
        "https://hooks.example.test/a\nb",
    ):
        with pytest.raises(ValidationError):
            normalize_webhook_urls([bad])


def test_webhook_secret_and_timeout_normalization():
    assert normalize_webhook_secret(None) is None
    assert normalize_webhook_secret("") is None
    assert normalize_webhook_secret("s3cret") == "s3cret"
    with pytest.raises(ValidationError):
        normalize_webhook_secret("bad\nsecret")

    assert clamp_webhook_timeout(None) == 5.0
    assert clamp_webhook_timeout(0) == 0.5
    assert clamp_webhook_timeout(0.5) == 0.5
    assert clamp_webhook_timeout(12) == 12.0
    assert clamp_webhook_timeout(999) == 60.0
    for bad in ("nan", "inf", "-inf", "abc", float("nan")):
        with pytest.raises(ValidationError):
            clamp_webhook_timeout(bad)

    assert clamp_webhook_retries(None) == 0
    assert clamp_webhook_retries("3") == 3
    assert clamp_webhook_retries(99) == 5
    for bad_retries in (-1, "abc", True):
        with pytest.raises(ValidationError):
            clamp_webhook_retries(bad_retries)


def test_should_notify_events():
    clean = [{"has_changes": False, "error": None}]
    changed = [{"has_changes": True, "error": None}]
    failed = [{"has_changes": False, "error": "boom"}]

    assert should_notify(clean) is False
    assert should_notify(changed) is True
    assert should_notify(failed) is True
    assert should_notify(clean, "always") is True
    assert should_notify([], "always") is True
    assert should_notify([], "change") is False
    with pytest.raises(ValidationError):
        should_notify(clean, "sometimes")


def test_build_webhook_payload_shape():
    results = [
        {"username": "alice", "has_changes": True, "error": None},
        {"username": "bad", "has_changes": False, "error": "boom"},
    ]
    payload = build_webhook_payload(results)
    assert payload["event"] == "watch.run"
    assert payload["version"] == __version__
    assert payload["changed"] is True
    assert payload["failed"] is True
    assert payload["total"] == 2
    assert payload["results"] == results
    assert payload["generated_at"].endswith("+00:00")

    extra = {"case": {"case_id": "case-1"}, "case_pack": None, "event": "hijack"}
    extended = build_webhook_payload(results, extra=extra)
    assert extended["case"] == {"case_id": "case-1"}
    assert extended["case_pack"] is None
    assert extended["event"] == "watch.run"


def test_sign_and_verify_webhook_payload():
    body = b'{"event":"watch.run"}'
    expected = hmac.new(b"topsecret", body, hashlib.sha256).hexdigest()
    signature = sign_webhook_payload(body, "topsecret")
    assert signature == f"sha256={expected}"
    assert verify_webhook_signature(body, signature, "topsecret") is True
    assert verify_webhook_signature(body, f"  {signature} ", "topsecret") is True
    assert verify_webhook_signature(body, signature, "wrong") is False
    assert verify_webhook_signature(body, None, "topsecret") is False
    assert verify_webhook_signature(body, "", "topsecret") is False


def test_deliver_webhook_posts_signed_json_and_handles_failures():
    payload = {"event": "watch.run", "changed": True, "results": [{"username": "alice"}]}
    with _Receiver() as receiver:
        ok = deliver_webhook(f"{receiver.base_url}/ok", payload, timeout=3, secret="topsecret")
        assert ok == {"url": f"{receiver.base_url}/ok", "ok": True, "status": 204, "error": None}

        failed = deliver_webhook(f"{receiver.base_url}/fail", payload, timeout=3)
        assert failed == {
            "url": f"{receiver.base_url}/fail",
            "ok": False,
            "status": 500,
            "error": "HTTP 500",
        }

        records = deliver_webhooks(
            [f"{receiver.base_url}/ok", f"{receiver.base_url}/fail"],
            payload,
            timeout=3,
            secret="topsecret",
        )
        assert [record["ok"] for record in records] == [True, False]

        assert len(receiver.requests) == 4
        first, second = receiver.requests[0], receiver.requests[1]
        assert first["path"] == "/ok"
        assert first["headers"]["content-type"].startswith("application/json")
        assert first["headers"]["user-agent"].startswith("Unforgotten/")
        assert json.loads(first["body"]) == payload
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        assert first["headers"][SIGNATURE_HEADER.lower()] == sign_webhook_payload(body, "topsecret")
        assert verify_webhook_signature(
            first["body"], first["headers"][SIGNATURE_HEADER.lower()], "topsecret"
        )
        assert SIGNATURE_HEADER.lower() not in second["headers"]
        assert receiver.requests[2]["headers"][SIGNATURE_HEADER.lower()].startswith("sha256=")

        base_url = receiver.base_url
    unreachable = deliver_webhook(f"{base_url}/ok", payload, timeout=1)
    assert unreachable["ok"] is False
    assert unreachable["status"] is None
    assert unreachable["error"]


def test_deliver_webhook_retries_transient_failures(monkeypatch):
    sleeps: list[float] = []
    monkeypatch.setattr("unforgotten.core.webhooks.time.sleep", sleeps.append)
    payload = {"event": "watch.run"}

    with _Receiver() as receiver:
        flaky = deliver_webhook(
            f"{receiver.base_url}/flaky",
            payload,
            timeout=3,
            retries=2,
            backoff=0.25,
        )
        assert flaky == {
            "url": f"{receiver.base_url}/flaky",
            "ok": True,
            "status": 204,
            "error": None,
        }
        assert [r["path"] for r in receiver.requests] == ["/flaky", "/flaky", "/flaky"]
        assert sleeps == [0.25, 0.5]

        sleeps.clear()
        receiver.requests.clear()
        exhausted = deliver_webhook(
            f"{receiver.base_url}/fail",
            payload,
            timeout=3,
            retries=2,
            backoff=1.0,
        )
        assert exhausted["ok"] is False
        assert exhausted["status"] == 500
        assert [r["path"] for r in receiver.requests] == ["/fail", "/fail", "/fail"]
        assert sleeps == [1.0, 2.0]

        sleeps.clear()
        receiver.requests.clear()
        bad_request = deliver_webhook(
            f"{receiver.base_url}/bad",
            payload,
            timeout=3,
            retries=3,
            backoff=0.25,
        )
        assert bad_request == {
            "url": f"{receiver.base_url}/bad",
            "ok": False,
            "status": 400,
            "error": "HTTP 400",
        }
        assert [r["path"] for r in receiver.requests] == ["/bad"]
        assert sleeps == []

        receiver.requests.clear()
        records = deliver_webhooks(
            [f"{receiver.base_url}/bad", f"{receiver.base_url}/ok"],
            payload,
            timeout=3,
            retries=1,
        )
        assert [record["ok"] for record in records] == [False, True]
        assert [r["path"] for r in receiver.requests] == ["/bad", "/ok"]
