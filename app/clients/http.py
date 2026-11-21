"""Tiny JSON-over-HTTP helper (standard library only). Refuses anything
that isn't on this PC, so no request can leave by mistake."""
from __future__ import annotations

import json
import socket
import urllib.error
import urllib.parse
import urllib.request

LOCAL_HOSTS = {"127.0.0.1", "localhost", "::1", "host.docker.internal"}


class ServiceDown(ConnectionError):
    """The program isn't answering (closed, starting, or crashed)."""

    def __init__(self, service: str, url: str, reason: str = ""):
        super().__init__(f"{service} is not answering")
        self.service, self.url, self.reason = service, url, reason


class ServiceError(RuntimeError):
    """The program answered with an error."""

    def __init__(self, service: str, status: int, body: str):
        super().__init__(f"{service} returned {status}")
        self.service, self.status, self.body = service, status, body


def check_local(url: str) -> None:
    host = urllib.parse.urlparse(url).hostname or ""
    if host not in LOCAL_HOSTS:
        raise ValueError(f"Vyru only talks to programs on this PC, not {host!r}")


class JsonClient:
    service = "service"

    def __init__(self, base_url: str, timeout: float = 30):
        check_local(base_url)
        self.base = base_url.rstrip("/")
        self.timeout = timeout

    def _request(self, method: str, path: str, body=None, raw: bool = False, timeout: float | None = None,
                 headers: dict | None = None, data: bytes | None = None):
        url = self.base + path
        hdrs = dict(headers or {})
        if body is not None:
            data = json.dumps(body).encode()
            hdrs.setdefault("Content-Type", "application/json")
        req = urllib.request.Request(url, data=data, method=method, headers=hdrs)
        try:
            with urllib.request.urlopen(req, timeout=timeout or self.timeout) as resp:
                payload = resp.read()
        except urllib.error.HTTPError as e:
            raise ServiceError(self.service, e.code, e.read().decode("utf-8", "replace")[:2000]) from None
        except (urllib.error.URLError, ConnectionError, socket.timeout, TimeoutError) as e:
            raise ServiceDown(self.service, url, type(e).__name__) from None
        if raw:
            return payload
        if not payload:
            return None
        return json.loads(payload.decode("utf-8"))

    def get(self, path: str, **kw):
        return self._request("GET", path, **kw)

    def post(self, path: str, body=None, **kw):
        return self._request("POST", path, body=body, **kw)

    def alive(self) -> bool:
        try:
            self.ping()
            return True
        except (ServiceDown, ServiceError):
            return False

    def ping(self):  # pragma: no cover - overridden
        return self.get("/")
