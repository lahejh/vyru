"""Vyru's local page and API, on 127.0.0.1 only.

Requests from other sites are refused (Host, Origin and Sec-Fetch-Site
checks, plus a custom header on every change), and the browser is told not
to cache anything.
"""
from __future__ import annotations

import json
import mimetypes
import queue
import threading
import traceback
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from .clients.http import ServiceDown, ServiceError
from .config import SettingsError
from .engine.watchdog import explain
from .guide.actions import BadParams, InventedAction
from .guide.planner import YOU_CHOOSE, Plan, PlanNotReady, answer, confirm_guess

SECURITY_HEADERS = {
    "Cache-Control": "no-store",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "X-Frame-Options": "DENY",
    "Content-Security-Policy": "default-src 'self'; img-src 'self' data: blob:; media-src 'self' blob:; "
                               "style-src 'self'; script-src 'self'; connect-src 'self'; frame-ancestors 'none'",
}


class FileReply:
    """A file to send as it is (a picture from the library), not JSON."""

    def __init__(self, path: Path):
        self.path = Path(path)


class ApiError(Exception):
    def __init__(self, status: int, plain: str):
        super().__init__(plain)
        self.status, self.plain = status, plain


def make_handler(app):
    port = app.settings.get("port")

    class Handler(BaseHTTPRequestHandler):
        server_version = "Vyru"
        protocol_version = "HTTP/1.1"

        def log_message(self, fmt, *args):  # no request lines in logs (URLs could hold names)
            pass

        # ------------------------------------------------------------ guards
        def _allowed(self) -> bool:
            actual_port = self.server.server_address[1]
            hosts = {f"127.0.0.1:{actual_port}", f"localhost:{actual_port}", f"127.0.0.1:{port}", f"localhost:{port}"}
            if self.headers.get("Host") not in hosts:
                return False
            if self.headers.get("Sec-Fetch-Site") == "cross-site":
                return False
            origin = self.headers.get("Origin")
            if origin and origin.replace("http://", "") not in hosts:
                return False
            if self.command != "GET" and self.headers.get("X-Vyru") != "1":
                return False
            return True

        # ------------------------------------------------------------ responses
        def _send(self, status: int, body: bytes, ctype: str, extra: dict | None = None):
            self.send_response(status)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            for k, v in {**SECURITY_HEADERS, **(extra or {})}.items():
                self.send_header(k, v)
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(body)

        def _json(self, data, status: int = 200):
            self._send(status, json.dumps(data, ensure_ascii=False, default=str).encode(), "application/json")

        def _body(self) -> dict:
            n = int(self.headers.get("Content-Length") or 0)
            if n > 20_000_000:
                raise ApiError(413, "That's too large.")
            if not n:
                return {}
            try:
                data = json.loads(self.rfile.read(n))
            except json.JSONDecodeError:
                raise ApiError(400, "That request wasn't readable.") from None
            if not isinstance(data, dict):
                raise ApiError(400, "That request wasn't readable.")
            return data

        def do_GET(self):
            self._dispatch("GET")

        def do_POST(self):
            self._dispatch("POST")

        def _dispatch(self, method: str):
            if not self._allowed():
                self._send(403, b"Refused: Vyru only answers its own page on this PC.", "text/plain")
                return
            url = urlparse(self.path)
            try:
                if method == "GET" and not url.path.startswith("/api/"):
                    return self._static(url.path)
                if url.path == "/api/events":
                    return self._events()
                result = route(app, method, url.path, parse_qs(url.query),
                               self._body() if method == "POST" else {})
                if isinstance(result, FileReply):
                    return self._file(result.path)
                self._json(result)
            except ApiError as e:
                self._json({"error": e.plain}, e.status)
            except (ServiceDown, ServiceError, OSError, TimeoutError) as e:
                p = explain(e)
                self._json({"error": p.plain, "code": p.code, "fix": p.fix}, 503)
            except (SettingsError, BadParams, ValueError, KeyError) as e:
                self._json({"error": str(e)}, 400)
            except Exception as e:  # noqa: BLE001
                app.log.write("api_error", path=url.path, error=type(e).__name__)
                if app.settings.get("mode") == "advanced":
                    traceback.print_exc()
                self._json({"error": "Something went wrong. The technical log has the details."}, 500)

        def _static(self, path: str):
            if path in ("", "/"):
                path = "/index.html"
            target = (app.paths.web / path.lstrip("/")).resolve()
            if not target.is_relative_to(app.paths.web.resolve()) or not target.is_file():
                self._send(404, b"Not found", "text/plain")
                return
            ctype = mimetypes.guess_type(target.name)[0] or "application/octet-stream"
            if ctype.startswith("text/") or ctype in ("application/javascript",):
                ctype += "; charset=utf-8"
            self._send(200, target.read_bytes(), ctype)

        def _file(self, path: Path):
            if not app.paths.inside(path) or not path.is_file():
                self._send(404, b"Not found", "text/plain")
                return
            ctype = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
            self._send(200, path.read_bytes(), ctype)

        def _events(self):
            q = app.events.subscribe()
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            for k, v in SECURITY_HEADERS.items():
                self.send_header(k, v)
            self.send_header("Connection", "keep-alive")
            self.end_headers()
            try:
                while True:
                    try:
                        ev = q.get(timeout=15)
                        self.wfile.write(f"data: {json.dumps(ev, default=str)}\n\n".encode())
                    except queue.Empty:
                        self.wfile.write(b": keep-alive\n\n")
                    self.wfile.flush()
            except (BrokenPipeError, ConnectionResetError, OSError):
                pass
            finally:
                app.events.unsubscribe(q)

    return Handler


def _plan(app, pid) -> Plan:
    plan = app.plans.get(pid)
    if not plan:
        raise ApiError(404, "That plan has expired — tell Gemma again what you want.")
    return plan


def route(app, method: str, path: str, query: dict, body: dict):
    parts = [p for p in path.split("/") if p][1:]  # drop "api"
    q = lambda k, d="": query.get(k, [d])[0]  # noqa: E731

    if method == "GET":
        if parts == ["status"]:
            return app.status()
        if parts == ["services"]:
            return app.services()
        if parts == ["jobs"]:
            return app.jobs.list()
        if len(parts) == 2 and parts[0] == "jobs":
            job = app.jobs.get(parts[1])
            if not job:
                raise ApiError(404, "No such job.")
            return job
        if parts == ["templates"]:
            return [t.to_dict() for t in app.templates.values()]
        if parts == ["library"]:
            return app.library.search(q("q"), q("kind") or None, q("tag") or None)
        if len(parts) == 3 and parts[0] == "library" and parts[2] == "image":
            item = app.library.get(parts[1])
            files = (item or {}).get("files", {}).get("image") or []
            if not files:
                raise ApiError(404, "That picture isn't in the library.")
            return FileReply(Path(files[0]))
        if parts == ["review"]:
            return [{"id": i["id"], "name": i["name"], "why": (i["data"].get("checks") or {}).get("why", []),
                     "tries": (i["data"].get("checks") or {}).get("tries", 1),
                     "can_redo": bool(i["recipe"].get("asked")), "updated": i["updated"]}
                    for i in app.library.review_tray()]
        if parts == ["settings"]:
            from .config import SETTINGS
            return {"values": app.settings.all(),
                    "meta": [{"key": s.key, "label": s.label, "help": s.help, "choices": list(s.choices)} for s in SETTINGS]}
        if parts == ["actions"]:
            return app.actions.describe()
        if parts == ["history"]:
            return app.history.list(q("scope", "global"))
        if parts == ["help"]:
            return {"sections": app.docs.relevant(q("q"), k=5)}
        if parts == ["selfcheck", "latest"]:
            logs = sorted(app.paths.logs.glob("selfcheck-*.txt"))
            return {"log": logs[-1].read_text(encoding="utf-8") if logs else None}
        if parts == ["inventory"]:
            from .inventory import check, plain
            return {"text": plain(check())}
        if parts == ["summary"]:
            return app.runner.morning_summary()
        raise ApiError(404, "Unknown address.")

    # POST
    if parts == ["pause-all"]:
        app.runner.pause_all()
        return {"ok": True}
    if parts == ["resume-all"]:
        app.runner.resume_all()
        return {"ok": True}
    if len(parts) == 3 and parts[0] == "jobs" and parts[2] in ("start", "pause", "stop"):
        getattr(app.runner, f"{parts[2]}_job")(parts[1])
        return {"ok": True}
    if len(parts) == 3 and parts[0] == "review" and parts[2] in ("accept", "redo"):
        item = app.library.get(parts[1])
        if not item:
            raise ApiError(404, "That picture isn't in the review tray any more.")
        if parts[2] == "accept":
            app.library.accept(item["id"])
            return {"ok": True}
        asked = item["recipe"].get("asked")
        if not asked:
            raise ApiError(409, "This picture has no recipe to redo it from; fix it by hand instead.")
        params = {k: v for k, v in asked.items() if v not in (None, "")}
        jid = app.jobs.create("Redo a picture", [{"name": "Draw again", "block": "image.draw", "params": params}],
                              "standard", project_id=body.get("project"), start_now=True)
        app.library.retag(item["id"], add=["redone"], remove=["review"])
        app.runner.publish_job(jid)
        return {"job": jid}
    if len(parts) == 3 and parts[0] == "library" and parts[2] == "reject":
        if not app.library.get(parts[1]):
            raise ApiError(404, "No such item.")
        app.library.reject(parts[1])
        return {"ok": True}
    if parts == ["guide", "plan"]:
        text = str(body.get("text", "")).strip()
        if not text:
            raise ApiError(400, "Tell Gemma what you'd like to make.")
        result = app.guide.plan(text, body.get("template"))
        if isinstance(result, dict):
            return result
        app.plans[result.id] = result
        return result.to_dict()
    if parts == ["guide", "answer"]:
        plan = _plan(app, body.get("plan"))
        value = YOU_CHOOSE if body.get("you_choose") else body.get("value")
        if value == YOU_CHOOSE and plan.suggestions.get(body["key"]) in (None, ""):
            plan.suggestions[body["key"]] = app.guide.suggest(plan, body["key"])
        return answer(plan, body["key"], value).to_dict()
    if parts == ["guide", "confirm"]:
        return confirm_guess(_plan(app, body.get("plan")), body["key"]).to_dict()
    if parts == ["guide", "approve"]:
        plan = _plan(app, body.get("plan"))
        try:
            plan.approve()
        except PlanNotReady as e:
            raise ApiError(409, "Some questions are still open: " + ", ".join(sorted(e.keys))) from None
        jid = app.jobs.create(plan.template.name, plan.steps(), plan.template.weight,
                              project_id=body.get("project"), template_id=plan.template.id,
                              start_now=bool(body.get("start_now")), overnight=bool(body.get("overnight")))
        app.runner.publish_job(jid)
        return {"job": jid}
    if parts == ["guide", "action"]:
        return app.guide.action(str(body.get("instruction", "")), body.get("context"))
    if parts == ["action"]:
        try:
            result = app.actions.run({"action": body.get("action"), "params": body.get("params")}, app.history,
                                     body.get("scope", "global"), confirmed=bool(body.get("confirmed")))
        except InventedAction as e:
            raise ApiError(400, f"There's no action called {e.name}.") from None
        return {"ok": True, "result": result}
    if parts == ["undo"]:
        inverse = app.history.undo(body.get("scope", "global"))
        if not inverse:
            return {"ok": False, "plain": "Nothing to undo."}
        app.actions.run(inverse, None)
        return {"ok": True}
    if parts == ["settings"]:
        app.settings.update(body.get("changes", {}))
        app.apply_settings()
        return app.settings.all()
    if parts == ["selfcheck"]:
        from .selfcheck import run_selfcheck
        threading.Thread(target=run_selfcheck, args=(app.paths,), daemon=True).start()
        return {"started": True}
    raise ApiError(404, "Unknown address.")


def serve(app, port: int | None = None) -> ThreadingHTTPServer:
    httpd = ThreadingHTTPServer(("127.0.0.1", app.settings.get("port") if port is None else port), make_handler(app))
    httpd.daemon_threads = True
    threading.Thread(target=httpd.serve_forever, name="vyru-http", daemon=True).start()
    return httpd
