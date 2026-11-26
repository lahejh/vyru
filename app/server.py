"""Vyru's local page and API, on 127.0.0.1 only.

Requests from other sites are refused (Host, Origin and Sec-Fetch-Site
checks, plus a custom header on every change), and the browser is told not
to cache anything.
"""
from __future__ import annotations

import json
import mimetypes
import os
import queue
import socket
import threading
import time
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
                raw = None
                if method == "POST" and url.path.startswith("/api/uploads/") and url.path.endswith("/piece"):
                    n = int(self.headers.get("Content-Length") or 0)
                    if n > 17 * 1024 * 1024:
                        raise ApiError(413, "That piece is too large.")
                    raw = self.rfile.read(n) if n else b""
                    body = {}
                else:
                    body = self._body() if method == "POST" else {}
                result = route(app, method, url.path, parse_qs(url.query), body, raw)
                if isinstance(result, FileReply):
                    return self._file(result.path)
                self._json(result)
            except ApiError as e:
                self._json({"error": e.plain}, e.status)
            except (ServiceDown, ServiceError, OSError, TimeoutError) as e:
                p = explain(e)
                self._json({"error": p.plain, "code": p.code, "fix": p.fix}, 503)
            except (SettingsError, BadParams, ValueError, KeyError) as e:
                self._json({"error": _plain_error(e)}, 400)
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
            size = path.stat().st_size
            rng = self.headers.get("Range", "")
            if rng.startswith("bytes=") and "," not in rng:   # video and sound seek with byte ranges
                a, _, b = rng[6:].partition("-")
                try:
                    start = int(a) if a else max(0, size - int(b))
                    end = min(size - 1, int(b)) if (a and b) else size - 1
                except ValueError:
                    start, end = 0, size - 1
                if start > end or start >= size:
                    self._send(416, b"", ctype, {"Content-Range": f"bytes */{size}"})
                    return
                self._send_file(206, path, start, end - start + 1, ctype,
                                {"Content-Range": f"bytes {start}-{end}/{size}", "Accept-Ranges": "bytes"})
                return
            self._send_file(200, path, 0, size, ctype, {"Accept-Ranges": "bytes"})

        def _send_file(self, status: int, path: Path, start: int, length: int, ctype: str, extra: dict):
            """A file (or part of it) sent a megabyte at a time: a 500 MB upload isn't read into memory for each
            request (code review, 24 Nov 2026)."""
            self.send_response(status)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(length))
            for k, v in {**SECURITY_HEADERS, **extra}.items():
                self.send_header(k, v)
            self.end_headers()
            if self.command == "HEAD":
                return
            with open(path, "rb") as f:
                f.seek(start)
                left = length
                while left > 0:
                    chunk = f.read(min(1 << 20, left))
                    if not chunk:
                        break
                    self.wfile.write(chunk)
                    left -= len(chunk)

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


def route(app, method: str, path: str, query: dict, body: dict, raw: bytes | None = None):
    parts = [p for p in path.split("/") if p][1:]  # drop "api"
    q = lambda k, d="": query.get(k, [d])[0]  # noqa: E731
    from . import api2
    try:
        mine = api2.route(app, method, parts, q, body, raw)
    except api2.Refused as e:
        raise ApiError(e.status, e.plain) from None
    if mine is not None:
        return mine
    from . import books as _books
    try:
        mine = _books.route(app, method, parts, q, body, raw)
    except _books.Refused as e:
        raise ApiError(e.status, e.plain) from None
    if mine is not None:
        return mine
    from . import videos as _videos, design_api as _designs
    for mod in (_videos, _designs):
        try:
            mine = mod.route(app, method, parts, q, body, raw)
        except mod.Refused as e:
            raise ApiError(e.status, e.plain) from None
        if mine is not None:
            return mine
    from . import api3
    try:
        mine = api3.route(app, method, parts, q, body, raw)
    except api3.Refused as e:
        raise ApiError(e.status, e.plain) from None
    if mine is not None:
        return mine

    if method == "GET":
        if parts == ["status"]:
            return app.status()
        if parts == ["services"]:
            return app.services()
        if parts == ["jobs"]:
            return _jobs_view(app)
        if len(parts) == 2 and parts[0] == "jobs":
            job = app.jobs.get(parts[1])
            if not job:
                raise ApiError(404, "No such job.")
            return job
        if parts == ["templates"]:
            return [t.to_dict() for t in app.templates.values()]
        if parts == ["library"]:
            return app.library.search(q("q"), q("kind") or None, q("tag") or None)
        if len(parts) == 2 and parts[0] == "library":
            item = app.library.get(parts[1])
            if not item:
                raise ApiError(404, "That item isn't in the library any more.")
            item = dict(item)
            item["file_counts"] = {role: len(v) for role, v in item["files"].items()}
            item["origin"], item["children"] = _item_links(app, item)
            from .api2 import kind_word
            item["type"] = kind_word(item)
            item.pop("files")   # paths stay on the server; the page asks for each file by role and number
            item["versions"] = len(app.library.versions(parts[1]))
            item["versions_stack"] = item.get("stack_size", 1)
            asked = (item.get("recipe") or {}).get("asked") or {}
            words = asked.get("prompt") or asked.get("change") or asked.get("motion") or ""
            item["description"] = f"Asked for: {words}" if isinstance(words, str) and words else ""
            prow = app.db.one("SELECT name FROM projects WHERE id=?", (item.get("project_id") or "",)) if item.get("project_id") else None
            item["project_name"] = prow["name"] if prow else ("Shared" if item.get("shared") else None)
            # what's being made from it right now (shown on its page, where you are)
            item["pending"] = [{"job": r["id"], "title": r["title"], "state": r["state"], "progress": r["progress"] or 0,
                                "note": app.runner.notes.get(r["id"], "")}
                               for r in app.db.query("SELECT DISTINCT j.id, j.title, j.state, j.progress FROM jobs j JOIN steps s "
                                                     "ON s.job_id=j.id WHERE j.state IN ('queued','running','waiting','paused') "
                                                     "AND s.params LIKE ? ORDER BY j.created", (f'%"{parts[1]}"%',))]
            if item["file_counts"].get("video"):   # which model carries it on (the chip beside Carry on)
                from .modelcards import video_model, video_models
                item["video_models"] = video_models(app)
                item["video_model"] = video_model(app, (item.get("recipe") or {}).get("video_model"))
                from .video_blocks import reference_ready
                item["keep_faces_ready"] = reference_ready(app)
            from .estimates import all_times
            item["times"] = all_times(app)   # realistic times beside Carry on and Bring it to life
            return item
        if len(parts) == 5 and parts[0] == "library" and parts[2] == "cast":   # a card's picture: card id, number
            item = app.library.get(parts[1])
            cast = ((item or {}).get("data") or {}).get("cast") or {}
            card = next((c for c in cast.get("cards") or [] if c["id"] == parts[3]), None)
            pics = (card or {}).get("pictures") or []
            if parts[3] == "q":   # a picture Vyru asks about ("Mona or Person 2?"), by its question
                pics = [q["picture"] for q in cast.get("questions") or [] if q["id"] == parts[4]]
                parts = [*parts[:4], "0"]
            n = int(parts[4]) if parts[4].isdigit() else -1
            if not 0 <= n < len(pics) or not Path(pics[n]).is_file():
                raise ApiError(404, "That picture isn't there any more.")
            return FileReply(Path(pics[n]))
        if len(parts) == 5 and parts[0] == "library" and parts[2] == "file":
            item = app.library.get(parts[1])
            files = (item or {}).get("files", {}).get(parts[3]) or []
            n = int(parts[4]) if parts[4].isdigit() else -1
            if not 0 <= n < len(files) or not Path(files[n]).is_file():
                raise ApiError(404, "That file isn't there any more.")
            return FileReply(Path(files[n]))
        if parts == ["models"]:
            from .models_admin import model_status
            return model_status(app)
        if parts == ["cleanup"]:
            from .models_admin import advisor, clean_working_files
            return {"working": clean_working_files(app, dry_run=True), "advisor": advisor(app), "backups": _backups(app)}
        if parts == ["backups"]:
            return _backups(app)
        if parts == ["comfy", "update"]:
            from .comfywatch import latest_report
            return {"report": latest_report(app.paths)}
        if len(parts) == 3 and parts[0] == "projects" and parts[2] == "delete-plan":
            from .models_admin import project_plan
            return project_plan(app, parts[1])
        if parts == ["games"]:
            return _games(app)
        if parts == ["sketchup"]:
            from .design_blocks import sketchup
            from .sketchup_install import plugin_folders
            su = sketchup(app)
            return {"versions": plugin_folders(), "connected": bool(su), "hello": su.hello() if su else None}
        if parts == ["timelines"]:
            from .timeline import Timeline
            return Timeline.all(app)
        if len(parts) >= 2 and parts[0] == "timelines":
            return _timeline_get(app, parts[1], parts[2:])
        if parts == ["characters", "waiting"]:
            return [{"id": i["id"], "name": i["name"], "options": len(i["files"].get("option", []))}
                    for i in app.library.search(kind="character") if i["data"].get("state") == "choose_sheet"]
        if len(parts) == 3 and parts[0] == "templates" and parts[2] == "example":
            from .template_examples import example_file
            f = example_file(app, parts[1])
            if not f:
                raise ApiError(404, "No example picture for that template yet.")
            return FileReply(f)
        if len(parts) == 3 and parts[0] == "library" and parts[2] == "image":
            item = app.library.get(parts[1], deleted=q("deleted") == "1")
            picture = _item_picture(item) or _video_poster(app, item)
            if not picture:
                raise ApiError(404, "That picture isn't in the library.")
            return FileReply(Path(picture))
        if parts == ["review"]:
            return [{"id": i["id"], "name": i["name"], "why": (i["data"].get("checks") or {}).get("why", []),
                     "tries": (i["data"].get("checks") or {}).get("tries", 1),
                     "can_redo": bool(i["recipe"].get("asked") or i["recipe"].get("panel")), "updated": i["updated"]}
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
            return {"sections": app.docs.relevant(q("q"), k=3, user_only=app.settings.get("mode") != "advanced")}
        if parts == ["selfcheck", "latest"]:
            logs = sorted(app.paths.logs.glob("selfcheck-*.txt"))
            return {"log": logs[-1].read_text(encoding="utf-8") if logs else None}
        if parts == ["inventory"]:
            from .inventory import check, plain
            return {"text": plain(check())}
        if parts == ["summary"]:
            return app.runner.morning_summary()
        if parts == ["projects"]:
            return [{"id": r["id"], "name": r["name"], "created": r["created"]}
                    for r in app.db.query("SELECT * FROM projects WHERE archived=0 ORDER BY created DESC")]
        if len(parts) >= 3 and parts[0] == "projects":
            return _project_get(app, parts[1], parts[2:], q)
        raise ApiError(404, "Unknown address.")

    # POST
    if parts == ["pause-all"]:
        app.runner.pause_all()
        return {"ok": True}
    if parts == ["resume-all"]:
        app.runner.resume_all()
        return {"ok": True}
    if len(parts) == 3 and parts[0] == "jobs" and parts[2] in ("start", "pause", "stop", "tonight", "dismiss"):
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
        if not asked and not item["recipe"].get("panel"):
            raise ApiError(409, "This picture has no recipe to redo it from; fix it by hand instead.")
        panel = item["recipe"].get("panel")
        if panel:   # a webtoon panel: redraw it in its chapter
            used = app.db.one("SELECT project_id FROM item_usage WHERE item_id=?", (item["id"],))
            pid = used["project_id"] if used else body.get("project")
            jid = app.jobs.create("Redraw a panel", [{"name": "Draw again", "block": "comic.draw_panels", "params": {
                "chapter": panel["chapter"], "only": [panel["index"]], "style": item["recipe"].get("style")}}],
                "standard", project_id=pid, start_now=True)
            app.library.retag(item["id"], add=["redone"], remove=["review"])
            app.runner.publish_job(jid)
            return {"job": jid}
        params = {k: v for k, v in asked.items() if v not in (None, "")}
        params["stack_of"] = item["id"]
        jid = app.jobs.create("Redo a picture", [{"name": "Draw again", "block": "image.draw", "params": params}],
                              "standard", project_id=body.get("project") or item.get("project_id"), start_now=True)
        app.library.retag(item["id"], add=["redone"], remove=["review"])
        app.runner.publish_job(jid)
        return {"job": jid}
    if len(parts) == 3 and parts[0] == "library" and parts[2] in LIBRARY_ACTIONS:
        return _library_action(app, parts[1], parts[2], body)
    if parts == ["models", "look-test"]:
        jid = app.jobs.create("Realistic look test", [{"name": "Draw six made-up scenes", "block": "models.look_test",
                                                       "params": {"models": body.get("models") or []}}], "heavy",
                              start_now=bool(body.get("start_now", True)))
        app.runner.publish_job(jid)
        return {"job": jid}
    if parts == ["models", "look-pick"]:
        from .modelcards import card, chain, name_of
        model, kind = str(body.get("model") or ""), str(body.get("kind") or "picture:realistic")
        if not (card(model) or chain(model)):
            raise ApiError(400, "Vyru doesn't know that model.")
        picks = dict(app.settings.get("look_picks") or {})
        picks[kind] = model
        app.settings.set("look_picks", picks)
        return {"ok": True, "model": name_of(model)}
    if parts == ["models", "download"]:
        from .models_admin import SUGGESTED
        if body.get("id") not in SUGGESTED:
            raise ApiError(404, "Vyru doesn't know that model.")
        jid = app.jobs.create(f"Download {SUGGESTED[body['id']]['name']}", [{"name": "Download", "block": "models.download",
                              "params": {"id": body["id"], "approved": bool(body.get("approved"))}}], "light", start_now=True)
        app.runner.publish_job(jid)
        return {"job": jid}
    if parts == ["games"]:
        return _games_post(app, body)
    if parts == ["cleanup", "working"]:
        from .models_admin import clean_working_files
        return clean_working_files(app, dry_run=body.get("dry_run", True) is not False)
    if len(parts) == 3 and parts[0] == "projects" and parts[2] == "archive":
        # (deleting a project, an item or bringing it back is answered in one place only: api2, which moves it to
        # Recently deleted; the second set of routes here was never reached — code review, 24 Nov 2026)
        from .models_admin import archive_project
        if not app.project_folder(parts[1]):
            raise ApiError(404, "That project isn't there any more.")
        return {"path": str(archive_project(app, parts[1]))}
    if parts == ["backups", "run"]:
        jid = app.jobs.create("Backup", [{"name": "backup", "block": "backup.run", "params": {}}], "light")
        return {"job": jid}
    if parts == ["backups", "restore"]:
        from .backup import restore
        sid = str(body.get("id") or "")
        if not any(b["id"] == sid for b in _backups(app)["list"]):
            raise ApiError(404, "That backup isn't there any more.")
        out = restore(app.paths, app.settings, sid, str(body.get("path") or "") or None)
        app.log.write("backup_restored", id=sid)
        return {"ok": True, "folder": str(out), "note": f"Restored into {out}; nothing was overwritten."}
    if parts == ["sketchup", "install"] or parts == ["sketchup", "remove"]:
        from .sketchup_install import install, plugin_folders, remove
        year = int(body.get("year") or 0)
        found = next((v for v in plugin_folders() if v["year"] == year), None)
        if not found:
            raise ApiError(404, "That SketchUp version wasn't found on this PC.")
        if parts[1] == "install":
            install(found["plugins"])
            app.log.write("sketchup_addon", action="install", year=year)
            return {"ok": True, "note": "Restart SketchUp; the add-on then listens for Vyru (this PC only)."}
        remove(found["plugins"])
        app.log.write("sketchup_addon", action="remove", year=year)
        return {"ok": True}
    if parts == ["materials"]:
        from .media import resolve_image
        resolve_image(app, body.get("photo"))
        jid = app.jobs.create("Material from a photo", [{"name": "Make the material", "block": "material.from_photo",
                                                         "params": {k: body.get(k) for k in ("photo", "size", "finish", "name", "corners")}}],
                              "standard", start_now=True)
        app.runner.publish_job(jid)
        return {"job": jid}
    if parts == ["timelines"]:
        from .timeline import Timeline
        t = Timeline.new(app, str(body.get("name") or "New timeline"), body.get("shape") or "landscape", body.get("project"))
        return t.to_dict()
    if len(parts) == 3 and parts[0] == "timelines":
        return _timeline_post(app, parts[1], parts[2], body)
    if parts == ["library", "voice"]:
        from .media import resolve_file
        resolve_file(app, body.get("sample"), ("audio", "file"))
        jid = app.jobs.create("New voice", [{"name": "Save the voice", "block": "voice.from_sample", "params": {
            "sample": body.get("sample"), "name": body.get("name", "New voice"), "language": body.get("language", ""),
            "character": body.get("character")}}], "light", start_now=True)
        app.runner.publish_job(jid)
        return {"job": jid}
    if parts == ["library", "style_kit"]:
        frames = [str(f) for f in (body.get("frames") or []) if f][:12]
        if not frames:
            raise ApiError(400, "Add a few frames first.")
        jid = app.jobs.create("Style kit from your frames", [{"name": "Save the style kit", "block": "style.from_frames",
                                                              "params": {"frames": frames, "name": body.get("name", "My style"),
                                                                         "family": body.get("family", "")}}],
                              "light", start_now=True)
        app.runner.publish_job(jid)
        return {"job": jid}
    if parts == ["library", "import"]:
        from .media import resolve_file
        return {"ids": app.library.import_package(resolve_file(app, body.get("path"), ("file",)))}
    if len(parts) == 3 and parts[0] == "library" and parts[2] == "reject":
        if not app.library.get(parts[1]):
            raise ApiError(404, "No such item.")
        app.library.reject(parts[1])
        return {"ok": True}
    if parts == ["projects"]:
        name = str(body.get("name", "")).strip()[:80]
        if not name:
            raise ApiError(400, "Give the project a name.")
        return {"id": app.create_project(name)}
    if parts == ["uploads"]:
        return _upload(app, body)
    if len(parts) >= 3 and parts[0] == "projects":
        return _project_post(app, parts[1], parts[2:], body)
    if parts == ["guide", "plan"]:
        text = str(body.get("text", "")).strip()
        if not text:
            raise ApiError(400, "Tell Gemma what you'd like to make.")
        chosen = [str(c)[:80] for c in (body.get("chosen") or []) if c][:8]
        result = app.guide.plan(text, body.get("template"), body.get("type") or None, chosen)
        if isinstance(result, dict):
            return result
        _clicked_length(result, text, chosen)
        from .api2 import estimate
        result.estimate_s = estimate(app, result.template)
        app.plans[result.id] = result
        return result.to_dict()
    if parts == ["guide", "answer"]:
        plan = _plan(app, body.get("plan"))
        value = YOU_CHOOSE if body.get("you_choose") else body.get("value")
        if value == YOU_CHOOSE and plan.suggestions.get(body["key"]) in (None, ""):
            plan.suggestions[body["key"]] = app.guide.suggest(plan, body["key"])
        return answer(plan, body["key"], value).to_dict()
    if parts == ["guide", "reopen"]:
        from .guide.planner import reopen
        return reopen(_plan(app, body.get("plan")), body["key"]).to_dict()
    if parts == ["open-folder"]:
        return _open_folder(app, str(body.get("path") or ""))
    if parts == ["open-file"]:
        return _open_file(app, str(body.get("path") or ""))
    if parts == ["guide", "confirm"]:
        return confirm_guess(_plan(app, body.get("plan")), body["key"]).to_dict()
    if parts == ["guide", "approve"]:
        plan = _plan(app, body.get("plan"))
        try:
            plan.approve()
        except PlanNotReady as e:
            raise ApiError(409, "Some questions are still open: " + ", ".join(sorted(e.keys))) from None
        steps = plan.steps()
        # the characters picked under Who on Home are drawn from their own sheets, not only named in the words
        # (26 Nov 2026: a video with a picked character got only the words "with ...")
        who = _picked_characters(app, body.get("who"))
        if who:
            # a picked character's own look wins over a style Gemma picked (not over one you said or clicked): the
            # card test of 26 Nov 2026 drew a manhwa character realistic
            sv = plan.values.get("style")
            own = ((app.library.get(who[0]) or {}).get("data") or {}).get("style")
            restyle = own and sv is not None and sv.source in ("default", "you_choose", "guess")
            for st in steps:
                if st["block"] in CHARACTER_BLOCKS and not st["params"].get("characters"):
                    st["params"]["characters"] = who
                if restyle and "style" in st["params"]:
                    st["params"]["style"] = own
        ref = app.library.get(str(body.get("reference") or "")) if body.get("reference") else None
        if ref:   # "Use as reference": the next picture is drawn in the style of this one
            for st in steps:
                if st["block"] == "image.draw":
                    st["params"]["style_ref"] = ref["id"]
        jid = app.jobs.create(plan.template.name, steps, plan.template.weight,
                              project_id=body.get("project"), template_id=plan.template.id,
                              start_now=bool(body.get("start_now")), overnight=bool(body.get("overnight")))
        app.runner.publish_job(jid)
        return {"job": jid}
    if parts == ["help", "answer"]:
        q_text = str(body.get("q") or "").strip()[:500]
        if not q_text:
            raise ApiError(400, "Type your question.")
        try:
            return app.guide.answer_question(q_text)
        except (ServiceDown, ServiceError):   # the guide isn't running: the pages themselves
            return {"answer": "", "covered": False, "pages": app.docs.relevant(q_text, k=3, user_only=True), "offline": True}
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


# ---------------------------------------------------------------- projects and their stories

def _story(app, pid):
    try:
        return app.story(pid)
    except KeyError:
        raise ApiError(404, "That project doesn't exist any more.") from None


def _project_get(app, pid, rest, q):
    store = _story(app, pid)
    if rest == ["story"]:
        mem = store.memory()
        return {"story": store.story(), "cast": store.cast(),
                "chapters": [store.status(n) for n in store.chapter_numbers()],
                "memory": {"summaries": len(mem["summaries"]), "arcs": len(mem["arcs"]),
                           "open_threads": sum(1 for t in mem["threads"] if not t.get("resolved"))},
                "drafts": sorted((p.name for p in store.path("drafts").glob("*.md")), reverse=True)
                if store.path("drafts").is_dir() else []}
    if rest == ["search"]:   # the whole book, however long (story\\search.db, on this PC)
        from .story.search import BookIndex
        words = q("q").strip()
        if not words:
            return {"hits": []}
        hits = BookIndex(store).search(words, limit=min(int(q("limit", "30") or 30), 100))
        return {"hits": [{k: h[k] for k in ("chapter", "para", "snippet")} for h in hits]}
    if len(rest) == 2 and rest[0] == "chapters":
        n = int(rest[1])
        if n not in store.chapter_numbers():
            raise ApiError(404, "No such chapter.")
        return {**store.status(n), "text": store.chapter_text(n)}
    if len(rest) == 3 and rest[0] == "chapters" and rest[2] == "webtoon":
        n = int(rest[1])
        sb = store.storyboard(n) or {}
        panels = []
        for k, p in enumerate(sb.get("panels") or []):
            vs = p.get("versions") or []
            if vs:
                v = vs[min(p.get("chosen", 0), len(vs) - 1)]
                panels.append({"index": k, "item": v.get("item"), "flagged": (v.get("story") or {}).get("ok") is False})
        exp_dir = Path(store.root).parent / "exports"   # the project's exports folder (beside its story folder)
        exports = sorted(x for x in exp_dir.glob(f"chapter-{n:04d}-*") if x.is_dir()) if exp_dir.is_dir() else []
        latest = exports[-1] if exports else None
        parts = (latest / "parts") if latest and (latest / "parts").is_dir() else latest
        versions = [{"index": k, "chosen": p.get("chosen", 0), "picked": bool(p.get("picked")),
                     "versions": [{"item": v.get("item"), "seed": v.get("seed"),
                                   "ok": (v.get("checks") or {}).get("ok", True)} for v in p.get("versions") or []]}
                    for k, p in enumerate(sb.get("panels") or [])]
        return {"chapter": n, "panels": panels, "planned": len(sb.get("panels") or []), "review": versions,
                "slices_folder": str(parts) if parts else None,
                "slices": len(list(parts.glob("*.jpg"))) if parts else 0,
                "reader_page": str(latest / "reader.html") if latest and (latest / "reader.html").is_file() else None}
    if len(rest) == 3 and rest[0] == "chapters" and rest[2] == "sheets":
        from .story.engine import contact_sheets
        files = contact_sheets(store, Path(store.root).parent, int(rest[1]))
        return {"sheets": [str(f) for f in files]}
    if len(rest) == 2 and rest[0] == "drafts":
        name = Path(rest[1]).name
        if not store.path("drafts", name).is_file():
            raise ApiError(404, "No such draft.")
        return {"name": name, "text": store.read_text(f"drafts/{name}")}
    raise ApiError(404, "Unknown address.")


def _project_job(app, pid, title, steps, weight, body):
    tonight = bool(body.get("overnight"))
    jid = app.jobs.create(title, steps, weight, project_id=pid, start_now=bool(body.get("start_now", True)) and not tonight,
                          overnight=tonight)
    app.runner.publish_job(jid)
    return {"job": jid, "tonight": tonight}


def _timeline_get(app, tid, rest):
    from .timeline import Timeline
    t = Timeline.load(app, tid)
    if not rest:
        d = t.to_dict()
        pv = Timeline.folder(app) / f"{t.data['id']}_preview.mp4"
        d["preview_at"] = pv.stat().st_mtime if pv.is_file() else None
        for tr in d["tracks"]:
            for c in tr["clips"]:
                c["name"] = c.get("text") or _clip_name(app, c)
                c.pop("src", None)   # paths stay on the server; media is asked for by clip id
        return d
    if rest == ["preview"]:
        f = Timeline.folder(app) / f"{t.data['id']}_preview.mp4"
        if not f.is_file():
            raise ApiError(404, "No preview yet. Press Preview.")
        return FileReply(f)
    if len(rest) == 2 and rest[0] == "media":
        _, c = t.find(rest[1])
        if not c.get("src"):
            raise ApiError(404, "That clip is text.")
        if c.get("item") and not app.library.get(c["item"]) and app.library.get(c["item"], deleted=True):
            raise ApiError(404, "That clip was deleted.")
        return FileReply(Path(c["src"]))
    raise ApiError(404, "Unknown address.")


def _name_after_first(app, t, name: str) -> None:
    """A video still called "New video" takes the name of the first thing put in it (a real report, 24 Nov 2026:
    every video in the list was called New video)."""
    if t.data.get("name") in ("New video", "", None) and name:
        t.data["name"] = str(name)[:60]
        t.save()


def _timeline_post(app, tid, op, body):
    """A change to a timeline, made on its latest version with nobody else in between (see Timeline.change)."""
    from .timeline import Timeline
    with Timeline.change(app, tid) as t:
        return _timeline_change(app, t, op, body)


def _timeline_change(app, t, op, body):
    tid = t.data["id"]
    num = lambda k, d=None: float(body[k]) if body.get(k) not in (None, "") else d  # noqa: E731
    t.doing = {"add": "add", "text": "add text", "move": "move", "trim": "trim", "split": "split", "remove": "remove",
               "set": "change", "shape": "change the shape", "fit": "change the fit"}.get(op, "")
    if op in ("move", "trim", "split", "remove", "set") and body.get("clip"):
        try:
            _, c = t.find(str(body["clip"]))
            t.doing += " " + (c.get("text") or _clip_name(app, c))[:30]
        except Exception:  # noqa: BLE001 - the label is only words
            pass
    if op == "add":
        src = body.get("path")
        item = app.library.get(str(body.get("item") or "")) if body.get("item") else None
        if item:
            for role in ("video", "image", "audio"):
                if item["files"].get(role):
                    src = item["files"][role][0]
                    break
        if not src:
            raise ApiError(400, "Pick something to add.")
        track = body.get("track")
        if not track:
            suffix = Path(src).suffix.lower()
            track = "video" if suffix in (".mp4", ".mov", ".webm", ".mkv", ".png", ".jpg", ".jpeg", ".webp") else (
                "voice" if item and "voice" in item["tags"] else "effects" if item and "effects" in item["tags"] else "music")
        t.doing = "add " + (item["name"][:30] if item else Path(src).stem[:30])
        t.add_clip(track, src, num("start"), num("seconds"), item=item["id"] if item else None)
        _name_after_first(app, t, item["name"] if item else Path(src).stem)
    elif op == "text":
        t.add_text(body.get("track", "titles"), str(body.get("text", "")), num("start", 0.0), num("end", 3.0),
                   body.get("position", "bottom"))
    elif op == "move":
        t.move(body["clip"], num("start", 0.0), body.get("track"))
    elif op == "trim":
        t.trim(body["clip"], num("in"), num("out"))
    elif op == "split":
        t.split(body["clip"], num("at", 0.0))
    elif op == "remove":
        t.remove(body["clip"])
    elif op == "set":
        t.set(body["clip"], **(body.get("fields") or {}))
    elif op == "shape":
        t.set_shape(body.get("shape", "landscape"))
    elif op == "fit":
        t.set_fit(body.get("fit", "bars"))
    elif op == "rename":
        t.data["name"] = str(body.get("name", "")).strip()[:80] or t.data["name"]
        t.save()
    elif op == "undo":
        if not t.undo():
            raise ApiError(409, "Nothing to undo.")
    elif op == "lipsync":   # make the mouth follow the voice that plays over this picture
        tr, c = t.find(body["clip"])
        if tr["kind"] != "video" or c["kind"] not in ("image", "video"):
            raise ApiError(409, "Pick a picture or clip on the video track.")
        c0, c1 = c["start"], c["start"] + (c["out"] - c["in"])
        best = None
        for vt in t.data["tracks"]:
            if vt["kind"] != "voice":
                continue
            for v in vt["clips"]:
                a, b = max(c0, v["start"]), min(c1, v["start"] + (v["out"] - v["in"]))
                if b - a > 0.3 and (not best or b - a > best[2] - best[1]):
                    best = (v, a, b)
        if not best:
            raise ApiError(409, "Put a voice under this clip first (on a voice track), then try again.")
        v, a, b = best
        params = {"image": c["src"], "frame_at": c["in"], "audio": v["src"], "audio_from": round(v["in"] + (a - v["start"]), 3),
                  "audio_to": round(v["in"] + (b - v["start"]), 3), "timeline": tid, "clip": c["id"], "at": round(a, 3)}
        tonight = bool(body.get("overnight"))
        jid = app.jobs.create("Make the mouth follow the voice", [{"name": "Talking clip", "block": "video.lipsync",
                                                                   "params": params}], "heavy",
                              project_id=t.data.get("project_id"), start_now=not tonight, overnight=tonight)
        app.runner.publish_job(jid)
        return {"job": jid, "tonight": tonight}
    elif op == "subtitles":
        t.subtitles_from_text(str(body.get("text", "")), num("start", 0.0))
    elif op in ("preview", "render", "transcribe"):
        if op == "transcribe":
            _, c = t.find(body["clip"])
            steps = [{"name": "Subtitles from the voice", "block": "audio.transcribe",
                      "params": {"audio": c["src"], "timeline": tid, "offset": c["start"] - c["in"]}}]
            weight = "light"
        elif op == "preview":
            steps = [{"name": "Quick preview", "block": "timeline.preview", "params": {"timeline": tid}}]
            weight = "light"
        else:
            steps = [{"name": "Render", "block": "timeline.render", "params": {
                "timeline": tid, "preset": body.get("preset") or t.data.get("shape"),
                "burn_subtitles": body.get("burn_subtitles", True)}}]
            weight = "heavy"
        tonight = bool(body.get("overnight")) and weight == "heavy"
        name = t.data.get("name") or "the video"
        jid = app.jobs.create({"preview": f"Exact version of {name}", "render": f"Saving {name}",
                               "transcribe": f"Subtitles for {name}"}[op][:80], steps, weight,
                              project_id=t.data.get("project_id"), start_now=not tonight, overnight=tonight)
        app.runner.publish_job(jid)
        return {"job": jid, "tonight": tonight}
    else:
        raise ApiError(400, "Unknown timeline change.")
    return _timeline_get(app, tid, [])


LIBRARY_ACTIONS = ("pick", "lock", "unlock", "favourite", "export", "again", "variations", "rename", "change", "not_right",
                   "lora_package", "test_grid", "try_again", "remove", "fix", "extend", "restyle", "outfit", "voice",
                   "animate", "carry_on", "smooth", "card", "more_options", "test_line", "upscale", "cutout", "crop",
                   "cast", "make")


def _plain_error(e: Exception) -> str:
    """A message for the page: Vyru's own sentences as they are, never Python's internals."""
    text = str(e).strip().strip("'\"")
    if isinstance(e, KeyError):
        return "Something the page should have sent was missing. Reload the page and try again."
    if text[:1].isupper() and text.endswith((".", "?", "!")) and "Error" not in text and "invalid literal" not in text:
        return text
    return "That value can't be used. Check what you typed and try again."


def _open_folder(app, path: str) -> dict:
    """Show a file Vyru saved in Windows' file window (only inside Vyru's own folder)."""
    p = Path(path)
    try:
        p.resolve().relative_to(app.paths.root.resolve())
    except (ValueError, OSError):
        raise ApiError(400, "Vyru only opens its own folders.") from None
    folder = p if p.is_dir() else p.parent
    if not folder.is_dir():
        raise ApiError(404, "That folder isn't there any more.")
    if _show(folder):
        return {"ok": True}
    return {"ok": False, "folder": str(folder)}


def _open_file(app, path: str) -> dict:
    """Open a page or picture Vyru made (the chapter's reader page, a contact sheet) with this PC's own app."""
    p = Path(path)
    try:
        p.resolve().relative_to(app.paths.root.resolve())
    except (ValueError, OSError):
        raise ApiError(400, "Vyru only opens its own files.") from None
    if not p.is_file() or p.suffix.lower() not in (".html", ".png", ".jpg", ".jpeg", ".webp", ".pdf"):
        raise ApiError(404, "That file isn't there any more.")
    if _show(p):
        return {"ok": True}
    return {"ok": False, "file": str(p)}


def _show(path: Path) -> bool:
    """Open a folder in Windows' file window, or a file with this PC's own app (tests replace this, so the
    self-check never opens windows on your desktop)."""
    if os.name != "nt":
        return False
    os.startfile(str(path))   # noqa: S606 — this PC's own file window, browser or picture viewer
    return True


PICTURE_ROLES = ("image", "sheet", "view", "option", "sample", "albedo", "reference")
PICTURE_EXT = (".png", ".jpg", ".jpeg", ".webp")


def _item_picture(item) -> str | None:
    """The picture that stands for an item: its own picture, else a character's sheet, a design's view, a style
    kit's frame or a material's colour map."""
    for role in PICTURE_ROLES:
        for f in (item or {}).get("files", {}).get(role) or []:
            if Path(f).suffix.lower() in PICTURE_EXT and Path(f).is_file():
                return f
    return None


def _video_poster(app, item) -> str | None:
    """A clip's own picture: a frame from a second in (once, cached), so uploaded clips aren't a grey play sign."""
    vids = [f for f in ((item or {}).get("files") or {}).get("video") or [] if Path(f).is_file()]
    if not vids:
        return None
    from . import media
    src = Path(vids[0])
    out = app.paths.cache / "posters" / f"{item['id']}-{int(src.stat().st_mtime)}.jpg"
    if out.is_file():
        return str(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    try:
        length = media.probe(app, src).get("duration") or 0
        media.poster(app, src, out, at=min(1.0, length / 3))
    except Exception:  # noqa: BLE001 - not readable: no picture
        return None
    return str(out) if out.is_file() else None


def crop_picture(app, item: dict, box) -> str:
    """A crop as a new version of the picture (stacked under it, like other apps keep an edited copy)."""
    from PIL import Image
    if item["files"].get("video") or not item["files"].get("image"):
        raise ApiError(409, "Cropping works on pictures. For a clip, trim it in Videos.")
    try:
        x0, y0, x1, y1 = [min(max(float(v), 0.0), 1.0) for v in box]
    except (TypeError, ValueError):
        raise ApiError(400, "Drag over the part of the picture to keep.") from None
    if x1 - x0 < 0.02 or y1 - y0 < 0.02:
        raise ApiError(400, "That part is too small. Drag over the part of the picture to keep.")
    src = Path(item["files"]["image"][0])
    folder = app.project_folder(item.get("project_id") or "mystuff") or src.parent
    folder = Path(folder) / "results"
    folder.mkdir(parents=True, exist_ok=True)
    out = folder / f"{src.stem}_crop.png"
    n = 1
    while out.exists():
        out = folder / f"{src.stem}_crop{n}.png"
        n += 1
    with Image.open(src) as im:
        w, h = im.size
        im.crop((round(x0 * w), round(y0 * h), round(x1 * w), round(y1 * h))).save(out)
    iid = app.library.add("result", f"{item['name']} (cropped)"[:80], recipe={"edit": "crop", "source": str(src),
                          "asked": {"image": item["id"], "box": [x0, y0, x1, y1]}}, files={"image": [str(out)]},
                          tags=["made", "edit", "crop"], stack_of=item["id"], project_id=item.get("project_id"))
    app.log.write("cropped")
    return iid


def _item_links(app, item) -> tuple[dict | None, list[dict]]:
    """Where an item came from (the picture an edit or clip was made from) and what was made from it."""
    rec = item.get("recipe") or {}
    asked = rec.get("asked") or {}
    origin = None
    for ref in (asked.get("image"), asked.get("picture"), asked.get("video"), rec.get("carried_on_from"),
                rec.get("source"), rec.get("first_frame")):
        if not ref or not isinstance(ref, str):
            continue
        src = app.library.get(ref) if len(ref) <= 40 else None
        if not src:
            row = app.db.one("SELECT item_id FROM item_files WHERE path=? AND item_id<>?", (ref, item["id"]))
            src = app.library.get(row["item_id"]) if row else None
        if src and src["id"] != item["id"]:
            origin = {"id": src["id"], "name": src["name"]}
            break
    children = [{"id": r["id"], "name": r["name"]} for r in app.db.query(
        "SELECT id, name FROM items WHERE deleted=0 AND id<>? AND recipe LIKE ? ORDER BY created DESC LIMIT 12",
        (item["id"], f'%"{item["id"]}"%'))]
    return origin, children


def carry_on(app, item: dict, body: dict, job) -> dict:
    """The Carry on box: Gemma reads what was typed (where to start, how long, what happens next). With nothing
    said about what happens, Vyru asks, showing the frame it starts from and Gemma's ideas for it."""
    from . import media
    from . import video_people as vp
    video = Path(item["files"]["video"][0])
    duration = media.probe(app, video)["duration"] or 0.0
    chosen = body.get("seconds")
    if body.get("what") is not None:      # an answer to the question: nothing left to read
        plan = {"what": str(body["what"]).strip()[:1500], "start_at": body.get("at"), "seconds": None}
    else:
        plan = vp.read_request(app, str(body.get("motion") or ""), duration)
    seconds = max(2.0, min(float(plan.get("seconds") or chosen or vp.PIECE), vp.MAX_CARRY))
    at = plan.get("start_at")
    at = None if at in (None, "") or float(at) >= duration - 0.05 else max(0.5, float(at))
    if not plan["what"]:
        work = app.paths.cache / "video" / f"ask_{int(time.time() * 1000)}"
        typical = vp.quick_typical(app, video, duration, work)
        frame, t0 = vp.clear_frame_before(app, video, duration if at is None else at, work / "start.png", typical, duration)
        return {"question": {"text": f"What happens next, from {vp.clock(t0)}?", "choices": vp.suggestions(app, frame),
                             "picture": vp.picture_data(frame)}, "at": at, "seconds": seconds,
                # the choices beside the box go with the answer (a click-through: the follow-up dropped them)
                "keep_faces": body.get("keep_faces"), "video_model": body.get("video_model")}
    asked = item["recipe"].get("asked") or {}
    params = {"video": item["id"], "motion": plan["what"], "seconds": seconds, "start_at": at}
    if plan.get("new_people"):   # you asked for someone new: new faces don't fail the check
        params["new_people"] = True
    if plan.get("camera"):       # "zoom out", "pan left"...: a real camera move, not words in the description
        params["camera"] = plan["camera"]
    if plan.get("show_everyone"):
        params["show_everyone"] = True
    for k in ("characters", "style"):
        if asked.get(k):
            params[k] = asked[k]
    # the model: the one you picked beside the box, else the one that made this clip, else your usual one
    from .modelcards import video_model
    params["video_model"] = video_model(app, body.get("video_model") or item["recipe"].get("video_model"))
    if body.get("keep_faces") in ("on", "off", True, False):   # the faces chip; automatic when not given
        params["keep_faces"] = body["keep_faces"] in ("on", True)
    title = "Carry on the video" + (f" from {vp.clock(at)}" if at is not None else "") + f" ({int(round(seconds))} s)"
    res = job(title, "video.extend", params, "heavy")
    res["note"] = "Carrying on" + (f" from {vp.clock(at)}" if at is not None else "") + f" for {int(round(seconds))} seconds"
    return res


def _clicked_length(plan, text: str, chosen: list[str]) -> None:
    """A Length clicked under the bar ("10 seconds long") is the length, not something for Gemma to read again
    (26 Nov 2026 on the card: it became 8 s). Your own words still win when they give a length themselves."""
    import re
    if plan.template.need("seconds") is None or re.search(r"\d+\s*(s|secs?|seconds?|mins?|minutes?)\b", text, re.I):
        return
    for c in chosen:
        m = re.fullmatch(r"\s*(\d+(?:\.\d+)?)\s*seconds?\s+long\s*", c, re.I)
        if m:
            answer(plan, "seconds", m.group(1))


CHARACTER_BLOCKS = ("image.draw", "video.long")


def _picked_characters(app, names) -> list[str]:
    """Names picked under Who -> the ids of those characters in the Library (names that aren't there are skipped)."""
    out = []
    for nm in (names or [])[:6]:
        nm = str(nm or "").strip().lower()
        hit = next((i for i in app.library.search(kind="character", limit=500, include_private=True)
                    if i["name"].strip().lower() == nm), None) if nm else None
        if hit and hit["id"] not in out:
            out.append(hit["id"])
    return out


def _clip_name(app, clip: dict) -> str:
    """A clip on the timeline is called what the Library calls it; a file of your own by its file name."""
    item = app.library.get(clip["item"]) if clip.get("item") else None
    if not item and clip.get("src"):
        row = app.db.one("SELECT i.name FROM item_files f JOIN items i ON i.id=f.item_id WHERE f.path=? AND i.deleted=0",
                         (clip["src"],))
        if row:
            return row["name"]
    if item:
        return item["name"]
    return Path(clip.get("src", "")).stem.replace("_", " ").replace("-", " ")


def _jobs_view(app) -> list[dict]:
    """The Queue's rows: each job with its current step, when it started, and what it made (to open it)."""
    jobs = app.jobs.list()
    if not jobs:
        return jobs
    ids = [j["id"] for j in jobs]
    marks = ",".join("?" * len(ids))
    steps: dict[str, list] = {}
    for s in app.db.query(f"SELECT job_id, idx, name, state, result, started, finished FROM steps WHERE job_id IN ({marks}) "
                          "ORDER BY job_id, idx", ids):
        steps.setdefault(s["job_id"], []).append(s)
    videos = {r["job_id"]: r["params"] for r in app.db.query(   # a video's jobs show the video's picture
        f"SELECT job_id, params FROM steps WHERE job_id IN ({marks}) AND params LIKE '%\"timeline\"%'", ids)}
    for j in jobs:
        st = steps.get(j["id"], [])
        j["steps_total"] = len(st)
        cur = next((s for s in st if s["state"] == "running"), None) or (st[j["current_step"]] if j["current_step"] < len(st) else None)
        j["step_name"] = cur["name"] if cur else ""
        started = [s["started"] for s in st if s["started"]]
        j["started"] = min(started) if started else None
        items = []
        for s in st:
            try:
                res = json.loads(s["result"]) if s["result"] else {}
            except ValueError:
                res = {}
            if isinstance(res, dict):
                items += [i for i in (res.get("items") or []) if isinstance(i, str)]
        j["items"] = items[-6:]
    gone = set()   # results you deleted are no longer offered
    every = {i for j in jobs for i in j["items"]}
    if every:
        marks = ",".join("?" * len(every))
        gone = {r["id"] for r in app.db.query(f"SELECT id FROM items WHERE deleted=1 AND id IN ({marks})", tuple(every))}
    names = {r["id"]: (r["name"], r["private"], r["deleted_at"]) for r in app.db.query("SELECT id, name, private, deleted_at FROM projects")}
    for j in jobs:
        had = bool(j["items"])
        j["items"] = [i for i in j["items"] if i not in gone]
        j["made_gone"] = had and not j["items"]   # what it made was deleted
        j["note"] = app.runner.notes.get(j["id"], "")   # what a running job waits for
        pid = j.get("project_id") or "mystuff"
        name, private, deleted_at = names.get(pid, ("My stuff", 0, 0))
        j["project_id"], j["project_name"], j["project_gone"] = pid, name, bool(deleted_at)
        j["cover"] = f"/api/library/{j['items'][-1]}/image" if j["items"] else None
        if not j["cover"] and j["id"] in videos:
            try:
                tid = json.loads(videos[j["id"]]).get("timeline")
            except ValueError:
                tid = None
            tpath = app.paths.data / "timelines" / f"{tid}.json" if tid else None
            if tpath and tpath.is_file():
                try:   # a video whose project was deleted has no cover to show (its job row asked and got 409)
                    tp = json.loads(tpath.read_text(encoding="utf-8")).get("project_id") or "mystuff"
                except (OSError, ValueError):
                    tp = None
                if tp and not names.get(tp, ("", 0, 0))[2] and (tp == "mystuff" or tp in names):
                    j["cover"] = f"/api/videos/{tid}/cover"
                elif tp and names.get(tp, ("", 0, 0))[2]:
                    j["project_gone"] = True
    return jobs


def _backups(app) -> dict:
    """Where backups go, the last one, every backup kept and the space they use."""
    from .backup import Store, last, store_folder
    folder = store_folder(app.paths, app.settings)
    store = Store(folder)
    have = store.snapshots.is_dir()
    return {"setting": app.settings.get("backups"), "limit_gb": app.settings.get("backup_limit_gb"), "folder": str(folder),
            "last": last(app.paths, app.settings), "list": store.list()[::-1] if have else [],
            "bytes": store.size() if have else 0}


def _games(app) -> dict:
    """What is on the graphics card now and whether each counts as a game (and why), plus your own choices."""
    try:
        procs = app.monitor.processes()
    except Exception:  # noqa: BLE001 — no nvidia-smi: nothing to list
        procs = []
    seen, rows = set(), []
    for p in procs:
        if p.name in seen:
            continue
        seen.add(p.name)
        counts, why = app.games.verdict(p)
        rows.append({"name": p.name, "path": p.path, "memory_mb": p.memory_mb, "counts": counts, "why": why})
    return {"pause": app.settings.get("game_pause"), "resume": app.settings.get("game_resume"), "programs": rows,
            "my_games": app.settings.get("game_list"), "not_games": app.settings.get("not_games"),
            "seen_games": app.settings.get("seen_games"), "in_front": app.games.last_look,
            "paused_for_game": "game" in app.runner.pause_reasons}


def _games_post(app, body) -> dict:
    """Mark a program as a game, as not a game, or back to Vyru's own rules (counts: null)."""
    import re as _re
    if "pause" in body:
        app.settings.set("game_pause", "off" if body["pause"] == "off" else "auto")
    if "resume" in body:
        app.settings.set("game_resume", "ask" if body["resume"] == "ask" else "auto")
    name = str(body.get("name") or "").strip().lower()
    if name:
        name = _re.split(r"[\\/]", name)[-1]
        if not _re.fullmatch(r"[\w .()+-]{1,80}", name):
            raise ApiError(400, "That doesn't look like a program name (for example mygame.exe).")
        if not name.endswith(".exe") and "." not in name:
            name += ".exe"
        mine = [g for g in app.settings.get("game_list") if g.lower() != name]
        nots = [g for g in app.settings.get("not_games") if g.lower() != name]
        seen = [g for g in app.settings.get("seen_games") if g.lower() != name]   # your choice replaces Vyru's
        if body.get("counts") is True:
            mine.append(name)
        elif body.get("counts") is False:
            nots.append(name)
        app.settings.set("game_list", mine)
        app.settings.set("not_games", nots)
        app.settings.set("seen_games", seen)
    app.apply_settings()
    app.runner.tick(force=True)
    return _games(app)


INTENT_SYSTEM = """Someone attached a still picture and wrote what they want. Decide: do they want the still picture
changed (a new still), or a short moving clip made from it (it comes to life, moves, animates, a camera move)?
Reply with JSON only: {"kind": "change"} or {"kind": "animate"} or {"kind": "unsure"}"""


def _picture_intent(app, text: str) -> str:
    """change / animate / unsure, from Gemma reading the words (a click-through of 26 Nov 2026: "bring it to life"
    with a picture attached made a still edit). unsure when she can't answer: the page asks."""
    from .guide.gemma import parse_json
    try:
        raw = app.ollama.generate(app.guide_model(), json.dumps({"words": text}, ensure_ascii=False), system=INTENT_SYSTEM,
                                  json_format=True)
        kind = str((parse_json(raw) or {}).get("kind") or "")
    except Exception:  # noqa: BLE001 - Gemma not there: ask
        return "unsure"
    return kind if kind in ("change", "animate") else "unsure"


def _library_action(app, iid, action, body):
    item = app.library.get(iid)
    if not item:
        raise ApiError(404, "That item isn't in the library any more.")
    name = item["name"]

    def job(title, block, params, weight="standard"):
        tonight = bool(body.get("overnight")) and weight == "heavy"
        # what is made from it lands beside it (its project), unless the page says where
        jid = app.jobs.create(title, [{"name": title, "block": block, "params": params}], weight,
                              project_id=body.get("project") or item.get("project_id"), start_now=not tonight,
                              overnight=tonight)
        app.runner.publish_job(jid)
        return {"job": jid, "tonight": tonight}
    if action == "pick":
        if item["kind"] != "character" or not item["files"].get("option"):
            raise ApiError(409, "There are no sheet options to pick from.")
        return job(f"Finish {name}", "character.finish", {"character": iid, "option": int(body.get("option", 1))})
    if action in ("lock", "unlock"):
        app.library.lock(iid, action == "lock")
        return {"ok": True}
    if action == "favourite":
        app.library.favourite(iid, bool(body.get("on", True)))
        return {"ok": True}
    if action == "rename":
        new = str(body.get("name", "")).strip()[:80]
        if not new:
            raise ApiError(400, "Give it a name.")
        return {"id": app.library.update(iid, name=new)}
    if action == "remove":
        if item["locked"]:
            raise ApiError(409, "It's locked. Unlock it first.")
        app.library.remove(iid)
        return {"ok": True}
    if action == "export":
        out = app.paths.library / "packages"
        out.mkdir(parents=True, exist_ok=True)
        import re as _re
        safe = _re.sub(r"[^\w-]+", "_", name)[:40] or "item"
        path = app.library.export_package([iid], out / f"{safe}_{int(time.time())}.vyru.zip")
        return {"path": str(path)}
    if action == "make":   # Home with something attached: Gemma reads the words and Vyru does the fitting thing
        text = str(body.get("text") or "").strip()[:1500]
        if not text:
            raise ApiError(400, "Say what to make from it.")
        if item["files"].get("video"):   # a video: carry it on (Gemma reads where and how long)
            return {**carry_on(app, item, {"motion": text, "seconds": body.get("seconds")}, job), "did": "carry_on"}
        if item["files"].get("audio") and not item["files"].get("image"):
            return {"needs_video": True}   # a sound goes into a video: the page asks which
        if not item["files"].get("image"):
            raise ApiError(409, "Vyru can't make anything from this kind of file yet.")
        how = body.get("how") or _picture_intent(app, text)
        if how == "animate":
            return {**job("Bring it to life", "video.animate", {"image": iid, "motion": text, "seconds": float(body.get("seconds") or 5)},
                          "heavy"), "did": "animate"}
        if how == "change":
            return {**_library_action(app, iid, "change", {**body, "change": text}), "did": "change"}
        return {"question": {"text": "Change the picture, or make a moving clip from it?",
                             "choices": [{"label": "Change the picture", "how": "change"},
                                         {"label": "Make a moving clip", "how": "animate"}]}}
    if action == "change":   # "Say what to change" under every picture
        text = str(body.get("change") or "").strip()[:500]
        if not text:
            raise ApiError(400, "Say what to change.")
        if not item["files"].get("image") or item["files"].get("video"):
            raise ApiError(409, "Changes like this are for pictures. For a video, use Carry on or the Videos page.")
        # an edit is another version of the same picture, stacked under its tile with the original kept (like a
        # phone's photo app), not one more thumbnail (a real report, 24 Nov 2026: "it keeps creating more and more")
        return job(("Change: " + text)[:80], "edit.change", {"image": iid, "change": text, "stack_of": iid,
                                                           "style": (item["recipe"].get("asked") or {}).get("style")})
    if action == "not_right":   # a plain redraw with your reason (Home review decision, 23 Nov 2026)
        asked = dict(item["recipe"].get("asked") or {})
        reason = str(body.get("reason") or "").strip()[:300]
        if not asked:
            raise ApiError(409, "This one has no recipe to draw again from. Say what to change instead.")
        params = {k: v for k, v in asked.items() if v not in (None, "") and k not in ("seed", "count")}
        if reason:
            params["prompt"] = (str(params.get("prompt") or "").rstrip(". ") + f". This time: {reason}").strip(". ")
        params["stack_of"] = iid
        app.library.retag(iid, add=["not_right"], remove=["review"])
        edit = item["recipe"].get("edit")
        block = "video.extend" if item["recipe"].get("carried_on_from") else (
            "video.animate" if item["recipe"].get("workflow") == "minimax_i2v" else
            {"change": "edit.change", "fix_spot": "edit.fix_spot", "extend": "edit.extend", "restyle": "edit.restyle",
             "outfit_swap": "edit.outfit_swap"}.get(edit, "image.draw"))
        if reason:   # your reason goes where that kind of thing takes its words (a clip's motion, an edit's change)
            key = "motion" if block.startswith("video.") else "change" if block.startswith("edit.") and asked.get("change") else None
            if key:
                if not asked.get("prompt"):
                    params.pop("prompt", None)
                params[key] = (str(asked.get(key) or "").rstrip(". ") + f". This time: {reason}").strip(". ")
        return job("Draw it again" if block == "image.draw" else "Make it again", block, params,
                   "heavy" if block.startswith("video.") else "standard")
    if action in ("again", "variations"):
        asked = dict(item["recipe"].get("asked") or {})
        if not asked:
            raise ApiError(409, "This item has no recipe to make it again from.")
        if action == "again" and item["recipe"].get("seed") is not None:
            asked["seed"] = item["recipe"]["seed"]
        if action == "variations":
            asked["count"] = int(body.get("count", 3))
            asked.pop("seed", None)
        params = {k: v for k, v in asked.items() if v not in (None, "")}
        params["stack_of"] = iid   # another version of the same picture: they stack under one tile
        if item["recipe"].get("workflow") == "minimax_i2v":
            if action == "variations":
                raise ApiError(409, "Variations are for pictures. Use Make again for another take of the clip.")
            params.pop("count", None)
            block = "video.extend" if item["recipe"].get("carried_on_from") else "video.animate"
            return job("Make again", block, params, "heavy")
        block = {"fix_spot": "edit.fix_spot", "extend": "edit.extend", "restyle": "edit.restyle",
                 "outfit_swap": "edit.outfit_swap"}.get(item["recipe"].get("edit"), "image.draw")
        if block != "image.draw":
            params.pop("count", None)
        return job("Make again" if action == "again" else "Variations", block, params)
    if action == "crop":   # keep part of a picture: made as a new version, the original stays
        return {"id": crop_picture(app, item, body.get("box"))}
    if action in ("upscale", "cutout"):
        block, title = ("edit.upscale", "Upscale") if action == "upscale" else ("edit.remove_background", "Remove the background")
        return job(f"{title}: {name}"[:80], block, {"images": [iid], "stack_of": iid,
                                                     "style": (item["recipe"].get("asked") or {}).get("style")})
    if action in ("fix", "extend", "restyle", "outfit"):
        block = {"fix": "edit.fix_spot", "extend": "edit.extend", "restyle": "edit.restyle", "outfit": "edit.outfit_swap"}[action]
        params = {"image": iid, "stack_of": iid, **{k: body[k] for k in ("box", "change", "direction", "amount", "style", "outfit", "who")
                                                    if body.get(k) not in (None, "")}}
        return job({"fix": "Fix a spot", "extend": "Extend", "restyle": "Restyle", "outfit": "Swap outfit"}[action],
                   block, params)
    if action == "card":
        if item["kind"] != "character":
            raise ApiError(409, "Only characters have a description.")
        card = dict(item["data"].get("card") or {})
        for k in ("look", "outfit"):
            if k in body:
                card[k] = str(body[k]).strip()[:600]
        for key in ("fixed_traits", "changes"):   # "Always the same" and "Changes with the scene"
            if key in body:
                raw = body[key]
                card[key] = [x.strip() for x in (raw if isinstance(raw, list) else str(raw).split(",")) if x.strip()][:8]
        return {"id": app.library.update(iid, data={"card": card})}
    if action == "more_options":
        if item["kind"] != "character":
            raise ApiError(409, "Only characters have sheet options.")
        return job(f"New sheet options for {name}", "character.more_options",
                   {"character": iid, "wrong": str(body.get("wrong") or "").strip()[:300]})
    if action == "test_line":
        if item["kind"] != "voice":
            raise ApiError(409, "Only voices can speak a test line.")
        text = str(body.get("text") or "").strip()[:300] or "Hello. This is how I sound in Vyru."
        return job(f"Test line: {name}", "audio.voice", {"voice": iid, "text": text})
    if action == "animate":
        if not item["files"].get("image"):
            raise ApiError(409, "There's no picture to animate.")
        return job("Animate", "video.animate", {"image": iid, "motion": str(body.get("motion", "")).strip()[:1500],
                                                "seconds": float(body.get("seconds") or 5)}, "heavy")
    if action == "cast":   # Who's in this video?: the cards, or a change to them
        from . import video_cast
        if not item["files"].get("video"):
            raise ApiError(409, "There's no video here.")
        if body.get("op"):
            return video_cast.change(app, item, body)
        if body.get("peek"):   # the faces strip: the cards if made, else found in the background
            return video_cast.peek(app, item)
        return video_cast.get(app, item, rebuild=bool(body.get("again")))
    if action in ("carry_on", "smooth"):
        if not item["files"].get("video"):
            raise ApiError(409, "There's no video here.")
        if action == "smooth":
            return job("Smooth the video", "video.smooth", {"video": iid}, "heavy")
        return carry_on(app, item, body, job)
    if action == "voice":
        voice = app.library.get(str(body.get("voice") or ""))
        if not voice or voice["kind"] != "voice":
            raise ApiError(404, "That voice isn't in the library any more.")
        return {"id": app.library.update(iid, data={"voice": voice["id"]})}
    if action == "lora_package":
        return job(f"LoRA package for {name}", "lora.package", {"subject": iid}, "light")
    if action == "test_grid":
        return job(f"LoRA test grid for {name}", "lora.test_grid", {"subject": iid,
                                                                     "trigger": item["data"].get("trigger", "")})
    if action == "try_again":
        return job(f"LoRA: try again for {name}", "lora.try_again", {"subject": iid,
                                                                      "assessment": body.get("assessment") or {}}, "light")
    raise ApiError(400, "Unknown library action.")


def _project_post(app, pid, rest, body):
    store = _story(app, pid)
    if rest == ["story"]:
        allowed = {"premise", "language", "writing_rules", "target_chapters", "guide", "lengths", "style", "negative"}
        return store.update_story({k: v for k, v in (body.get("changes") or {}).items() if k in allowed})
    if rest == ["cast"]:
        op = body.get("op")
        if op == "add":
            name = str(body.get("name", "")).strip()
            if not name:
                raise ApiError(400, "Give the character a name.")
            return store.upsert_character({"name": name, "description": str(body.get("description", "")),
                                           "origin": "you", "confirmed": True, "match_name": False})
        if op == "update":
            fields = {k: v for k, v in (body.get("fields") or {}).items()
                      if k in ("name", "aliases", "role", "description", "personality", "appearance", "face")}
            return store.upsert_character({"id": body.get("id"), **fields, "confirmed": True})
        if op == "remove":
            store.remove_character(str(body.get("id")))
            return {"ok": True}
        if op == "merge":
            store.merge_characters(str(body.get("keep")), str(body.get("other")))
            return {"ok": True}
        if op == "link":   # a story character drawn from a library character's reference sheet
            lib = str(body.get("library_id") or "")
            if lib and not (app.library.get(lib) or {}).get("kind") == "character":
                raise ApiError(404, "That library character isn't there any more.")
            return store.upsert_character({"id": body.get("id"), "library_id": lib})
        if op == "confirm_all":
            with store.lock:
                cast = store.cast()
                for c in cast:
                    c["confirmed"] = True
                store.save_cast(cast)
            return {"ok": True}
        raise ApiError(400, "Unknown change to the characters.")
    if rest == ["write"]:
        count = max(1, min(int(body.get("count") or 1), 100))
        return _project_job(app, pid, f"Write {count} chapter{'s' * (count > 1)}", [
            {"name": "Write", "block": "writing.write", "params": {"count": count, "note": str(body.get("note", ""))}}],
            "heavy", body)
    if rest == ["scene"]:
        return _project_job(app, pid, "Help with a scene", [{"name": "Draft the scene", "block": "writing.scene",
                                                               "params": {"scene": str(body.get("scene", ""))}}],
                            "light", body)
    if rest == ["import"]:
        path = Path(str(body.get("path", "")))
        if not path.is_file() or not app.paths.inside(path):
            raise ApiError(400, "Upload the novel file first.")
        return _project_job(app, pid, "Import a novel", [
            {"name": "Split into chapters", "block": "writing.import_novel", "params": {"file": str(path)}},
            {"name": "Build story memory", "block": "gemma.story_memory", "params": {}}], "heavy", body)
    if len(rest) == 3 and rest[0] == "chapters" and rest[2] == "webtoon":
        n = int(rest[1])
        style = str(body.get("style") or store.story().get("style") or "manhwa")
        steps = [{"name": "Plan the shots", "block": "writing.storyboard", "params": {"chapter": n, "style": style,
                                                                                    "panels": body.get("panels") or ""}},
                 {"name": "Draw the panels", "block": "comic.draw_panels", "params": {"chapter": n, "style": style}},
                 {"name": "Gemma's story check", "block": "check.story", "params": {"chapter": n}},
                 {"name": "Letter and slice", "block": "export.webtoon", "params": {"chapter": n}}]
        return _project_job(app, pid, f"Webtoon chapter {n}", steps, "heavy", body)
    if len(rest) == 3 and rest[0] == "chapters" and rest[2] in ("redraw", "letter"):
        n = int(rest[1])
        sb = store.storyboard(n) or {}
        if rest[2] == "letter":   # letter and slice the chapter with the versions you picked
            if not any(p.get("versions") for p in sb.get("panels") or []):
                raise ApiError(409, "Draw the panels first.")
            return _project_job(app, pid, f"Letter chapter {n}", [
                {"name": "Letter and slice", "block": "export.webtoon", "params": {"chapter": n}}], "standard", body)
        k = int(body.get("panel", -1))
        if not 0 <= k < len(sb.get("panels") or []):
            raise ApiError(400, "No such panel.")
        return _project_job(app, pid, f"Chapter {n}: another panel {k + 1}", [
            {"name": "Draw another version", "block": "comic.draw_panels", "params": {
                "chapter": n, "only": [k], "change": str(body.get("change") or "").strip()[:1500]}}], "standard", body)
    if len(rest) == 3 and rest[0] == "chapters" and rest[2] == "pick":
        from .story.engine import pick
        try:
            pick(store, Path(store.root).parent, int(rest[1]), int(body.get("panel", -1)), int(body.get("version", -1)))
        except (IndexError, KeyError, TypeError) as e:
            raise ApiError(400, str(e) or "No such panel or version.")
        return {"ok": True}
    if rest == ["look-test"]:
        return _project_job(app, pid, "Look test", [{"name": "Draw the six moments", "block": "comic.look_test",
                                                     "params": {"style": body.get("style") or "",
                                                                "models": body.get("models") or []}}], "heavy", body)
    if rest == ["places"]:   # a place's real size (you confirm it; Gemma's guess stays a guess until then)
        name = str(body.get("name") or "").strip()[:80]
        if not name:
            raise ApiError(400, "Give the place a name.")
        try:
            place = {"width_m": float(body["width_m"]), "depth_m": float(body["depth_m"]), "height_m": float(body["height_m"])}
        except (KeyError, TypeError, ValueError):
            raise ApiError(400, "Width, depth and height in metres are needed.")
        if not all(0.5 <= v <= 500 for v in place.values()):
            raise ApiError(400, "Sizes must be between 0.5 and 500 metres.")
        things = []
        for t in body.get("things") or []:
            try:
                things.append({"name": str(t.get("name", "thing"))[:40], **{k: float(t.get(k, d)) for k, d in
                               (("x", 0), ("y", 0), ("z", 0), ("w", 1), ("d", 1), ("h", 1))}, "color": str(t.get("color", ""))[:9]})
            except (TypeError, ValueError, AttributeError):
                continue
        place.update({"things": things, "floor": str(body.get("floor", ""))[:9], "walls": str(body.get("walls", ""))[:9],
                      "confirmed": body.get("confirmed", True) is not False})
        places = dict(store.story().get("places") or {})
        places[name] = place
        store.update_story({"places": places})
        return {"place": place}
    if rest == ["places", "suggest"]:
        from .guide.gemma import parse_json
        from .story.scale import SIZES_SYSTEM
        raw = app.ollama.generate(app.guide_model(), json.dumps({"place": str(body.get("name", ""))[:80],
                                                                  "words": str(body.get("description", ""))[:1500]}),
                                  system=SIZES_SYSTEM, json_format=True)
        guess = parse_json(raw) or {}
        return {"guess": {k: guess.get(k) for k in ("width_m", "depth_m", "height_m", "things", "question")},
                "confirmed": False}
    if rest == ["look"]:
        from .looktest import lock_series_look
        from .modelcards import chain, card
        model = str(body.get("model") or "")
        if not (card(model) or chain(model)):
            raise ApiError(400, "Vyru doesn't know that model.")
        folder = Path(store.root).parent
        refs = [str(folder / r) for r in body.get("style_refs") or [] if (folder / r).is_file()
                and app.paths.inside(folder / r)]
        return {"look": lock_series_look(store, model, refs, float(body.get("style", 1.0)))}
    if rest == ["rewind"]:
        store.rewind(int(body.get("after", 0)))
        return {"ok": True}
    raise ApiError(404, "Unknown address.")


def _upload(app, body):
    """A file from your PC (a novel to import), saved inside Vyru: the project's story/imports folder."""
    import base64
    import re as _re
    name = _re.sub(r"[^\w.\- ]+", "_", Path(str(body.get("name", "upload"))).name)[:120] or "upload"
    if Path(name).suffix.lower() not in (".docx", ".txt", ".md", ".pdf"):
        raise ApiError(400, "Vyru can import Word (.docx), text (.txt) or PDF files.")
    try:
        data = base64.b64decode(str(body.get("data", "")), validate=True)
    except ValueError:
        raise ApiError(400, "The file didn't arrive in one piece. Try again.") from None
    folder = app.project_folder(str(body.get("project", "")))
    target_dir = (folder / "story" / "imports") if folder else (app.paths.data / "uploads")
    target_dir.mkdir(parents=True, exist_ok=True)
    target = target_dir / name
    n = 1
    while target.exists():
        target = target_dir / f"{Path(name).stem}-{n}{Path(name).suffix}"
        n += 1
    target.write_bytes(data)
    return {"path": str(target), "name": target.name, "bytes": len(data)}


class VyruServer(ThreadingHTTPServer):
    """On Windows a reusable address lets a second program share the port silently; Vyru's port is its own."""
    allow_reuse_address = os.name != "nt"

    def server_bind(self):
        if os.name == "nt" and hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()

    def handle_error(self, request, client_address):
        """A page that closes a connection mid-way (a tab closed, a reload) is normal: no traceback in Vyru's window
        (seen on PC one, 23 Nov 2026). Anything else is still printed."""
        import sys
        if isinstance(sys.exc_info()[1], (ConnectionAbortedError, ConnectionResetError, BrokenPipeError)):
            return
        super().handle_error(request, client_address)


def serve(app, port: int | None = None) -> ThreadingHTTPServer:
    httpd = VyruServer(("127.0.0.1", app.settings.get("port") if port is None else port), make_handler(app))
    httpd.daemon_threads = True
    threading.Thread(target=httpd.serve_forever, name="vyru-http", daemon=True).start()
    return httpd
