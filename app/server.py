"""Manhwa Studio: a private local web page on http://127.0.0.1:8790 (this PC only).

Run:  python app\\server.py --open
Uses only the Python standard library.
"""
import base64
import json
import os
import re
import shutil
import sys
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, unquote, urlparse

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))  # needed for the embeddable Python

import store  # noqa: E402
from clients import Comfy, Ollama, ServiceError, analyze_workflow  # noqa: E402
from engine import Engine  # noqa: E402

WEB = os.path.join(store.APP_DIR, "web")
VERSION = "1.0"
ENGINE = None
PORT = 8790


class ApiError(Exception):
    def __init__(self, msg, code=400):
        super().__init__(msg)
        self.code = code


def project_view(pid):
    p = store.get_project(pid)
    chars = store.get_characters(pid)
    mem = store.get_memory(pid)
    return {
        "project": p,
        "characters": chars,
        "chapters": [store.chapter_status(pid, n) for n in store.chapter_numbers(pid)],
        "stats": {"open_threads": sum(1 for t in mem["threads"] if not t.get("resolved")),
                  "story_characters": sum(1 for c in chars if c.get("origin") == "story"),
                  "size_mb": round(store.dir_size(store.pdir(pid)) / 1e6, 1)},
        "busy": ENGINE.busy_with(pid),
        "presets": store.STYLE_PRESETS,
        "preset_negatives": store.STYLE_NEGATIVES,
        "workflows": store.list_workflows(),
        "vision_check": bool(store.get_settings().get("vision_check")),
    }


def connection_check():
    s = store.get_settings()
    out = {"ollama": {}, "comfy": {}, "workflows": {}}
    o = Ollama(s["ollama_url"], s["model"], s["num_ctx"])
    try:
        out["ollama"] = {"ok": True, "version": o.version(), "models": o.tags(), "loaded": o.loaded()}
        out["ollama"]["model_ok"] = s["model"] in out["ollama"]["models"]
    except ServiceError as e:
        out["ollama"] = {"ok": False, "error": str(e)}
    c = Comfy(s["comfy_url"], s.get("comfy_base_dir", ""))
    try:
        st = c.stats()
        dev = (st.get("devices") or [{}])[0]
        out["comfy"] = {"ok": True, "version": (st.get("system") or {}).get("comfyui_version", ""),
                        "gpu": dev.get("name", ""), "vram_gb": round((dev.get("vram_total") or 0) / 1e9, 1),
                        "folders": c.folders()}
        f = out["comfy"]["folders"]
        out["comfy"]["can_delete_copies"] = bool(f.get("temp") and os.path.isdir(f["temp"]))
    except ServiceError as e:
        out["comfy"] = {"ok": False, "error": str(e)}
    for name in store.list_workflows():
        try:
            info = analyze_workflow(store.load_workflow(name))
            out["workflows"][name] = {"ok": info["ok"], "problems": info["problems"], "summary": info.get("summary")}
        except Exception as e:
            out["workflows"][name] = {"ok": False, "problems": [f"Can't read the file ({type(e).__name__})."]}
    return out


class Handler(BaseHTTPRequestHandler):
    server_version = "ManhwaStudio"
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):  # no request log: URLs are nobody's business
        pass

    # ------------------------------------------------------------ plumbing
    def _host_ok(self):
        host = (self.headers.get("Host") or "").lower()
        return host in (f"127.0.0.1:{PORT}", f"localhost:{PORT}")

    def _send(self, code, body, ctype="application/json; charset=utf-8"):
        if isinstance(body, (dict, list)):
            body = json.dumps(body, ensure_ascii=False).encode("utf-8")
        elif isinstance(body, str):
            body = body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")  # nothing kept in the browser cache
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy",
                         "default-src 'self'; img-src 'self' data: blob:; style-src 'self' 'unsafe-inline'; "
                         "connect-src 'self'; frame-ancestors 'none'")
        self.end_headers()
        self.wfile.write(body)

    def _file(self, path):
        if not os.path.isfile(path):
            return self._send(404, {"error": "not found"})
        ext = os.path.splitext(path)[1].lower()
        ctype = {".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8",
                 ".css": "text/css; charset=utf-8", ".png": "image/png", ".jpg": "image/jpeg",
                 ".jpeg": "image/jpeg", ".webp": "image/webp", ".svg": "image/svg+xml"}.get(ext)
        if not ctype:
            return self._send(403, {"error": "forbidden"})
        with open(path, "rb") as f:
            self._send(200, f.read(), ctype)

    def _body(self):
        n = int(self.headers.get("Content-Length") or 0)
        if n > 80_000_000:
            raise ApiError("Too big.", 413)
        raw = self.rfile.read(n) if n else b"{}"
        try:
            return json.loads(raw or b"{}")
        except json.JSONDecodeError:
            raise ApiError("Bad JSON.")

    def do_GET(self):
        self._dispatch("GET")

    def do_POST(self):
        self._dispatch("POST")

    def _dispatch(self, method):
        if not self._host_ok():
            return self._send(403, {"error": "Only this PC can use Manhwa Studio."})
        if method == "POST" and self.headers.get("X-Manhwa") != "1":
            return self._send(403, {"error": "forbidden"})
        url = urlparse(self.path)
        path, query = unquote(url.path), parse_qs(url.query)
        try:
            for m, pattern, fn in ROUTES:
                if m != method:
                    continue
                match = re.fullmatch(pattern, path)
                if match:
                    args = match.groups()
                    result = fn(self, query, *args) if method == "GET" else fn(self, self._body(), *args)
                    if result is not None:
                        self._send(200, result)
                    return
            self._send(404, {"error": "not found"})
        except ApiError as e:
            self._send(e.code, {"error": str(e)})
        except PermissionError as e:
            self._send(409, {"error": str(e) or "Not allowed."})
        except KeyError as e:
            self._send(404, {"error": str(e).strip("'") or "not found"})
        except ValueError as e:
            self._send(400, {"error": str(e)})
        except Exception as e:
            store.log("http_error", code=type(e).__name__)
            self._send(500, {"error": f"{type(e).__name__}: {e}"})


# ------------------------------------------------------------ route handlers
def r_index(h, q):
    h._file(os.path.join(WEB, "index.html"))


def r_static(h, q, name):
    h._file(os.path.join(WEB, name))


def r_status(h, q):
    return ENGINE.status()


def r_settings(h, q):
    s = store.get_settings()
    return {"settings": s, "workflows": store.list_workflows(), "root": store.ROOT, "version": VERSION}


def r_settings_save(h, b):
    clean = {}
    for k, v in b.items():
        if k in ("num_ctx", "strip_width", "panel_gap", "scene_gap", "font_size"):
            v = int(v)
        if k == "vision_check":
            v = bool(v)
        if k == "workflow" and v and v not in store.list_workflows():
            raise ApiError("That workflow file isn't in the workflows folder.")
        if k in ("ollama_url", "comfy_url") and not re.match(r"^http://(127\.0\.0\.1|localhost)(:\d+)?/?$", v or ""):
            raise ApiError("Ollama and ComfyUI must be on this PC (127.0.0.1).")
        if k == "sizes":
            v = {s: [int(x) // 16 * 16 for x in v[s]] for s in ("tall", "wide", "square")}
        clean[k] = v
    return {"settings": store.save_settings(clean)}


def r_check(h, q):
    return connection_check()


def r_test_image(h, q):
    h._file(os.path.join(store.ROOT, "cache", "test_image.png"))


def r_projects(h, q):
    return {"projects": store.list_projects()}


def r_project_create(h, b):
    return {"project": store.create_project(b)}


def r_project(h, q, pid):
    return project_view(pid)


def r_project_save(h, b, pid):
    if "target_chapters" in b:
        b["target_chapters"] = int(b["target_chapters"]) if str(b["target_chapters"]).strip() not in ("", "0", "None") else None
    for k in ("chapter_words", "panels_per_chapter", "batch_size"):
        if k in b:
            b[k] = max(1, int(b[k]))
    store.update_project(pid, b)
    return project_view(pid)


def r_project_delete(h, b, pid):
    p = store.get_project(pid)
    if (b.get("confirm") or "").strip() != p["title"].strip():
        raise ApiError("Type the project's exact title to delete it.")
    if ENGINE.busy_with(pid):
        raise ApiError("A job for this project is queued or running. Stop it first.", 409)
    store.delete_project(pid)
    return {"deleted": True}


def r_character_save(h, b, pid):
    if not (b.get("name") or "").strip() and not b.get("id"):
        raise ApiError("A character needs a name.")
    store.upsert_character(pid, b)
    return project_view(pid)


def r_character_delete(h, b, pid, cid):
    store.delete_character(pid, cid)
    return project_view(pid)


def r_character_pick(h, b, pid, cid):
    f = b.get("file") or ""
    c = next((x for x in store.get_characters(pid) if x["id"] == cid), None)
    if not c or (f and f not in c.get("candidates", [])):
        raise ApiError("Pick one of the drawn options.")
    store.upsert_character(pid, {"id": cid, "ref": f})
    return project_view(pid)


def r_job(h, b, pid):
    store.get_project(pid)
    kind = b.get("kind")
    if kind not in ("guide", "character", "sheet", "style_test", "write", "manhwa", "redo"):
        raise ApiError("Unknown job.")
    return {"job": ENGINE.submit(kind, pid, b.get("params") or {})}


def r_job_test_image(h, b):
    return {"job": ENGINE.submit("test_image", None, b.get("params") or {})}


def r_stop(h, b):
    ENGINE.stop()
    return ENGINE.status()


def r_chapter(h, q, pid, n):
    n = int(n)
    sc = store.get_script(pid, n)
    ch = store.get_chapter(pid, n) or {}
    if sc is None:
        raise KeyError("This chapter has no panels yet.")
    layout = store.read_json(store.chdir_(pid, n, "layout.json"), {}) or {}
    return {"number": n, "title": ch.get("title", ""), "panels": sc["panels"], "layout": layout,
            "chapters": [c["number"] for c in (store.chapter_status(pid, k) for k in store.chapter_numbers(pid))
                         if c["drawn"] and c["drawn"] >= c["panels"]],
            "settings": {k: store.get_settings()[k] for k in ("strip_width", "panel_gap", "scene_gap", "font_size", "sizes")}}


def r_layout(h, b, pid, n):
    bubbles = b.get("bubbles") or {}
    clean = {k: {"x": round(float(v["x"]), 1), "y": round(float(v["y"]), 1)} for k, v in bubbles.items()
             if re.fullmatch(r"p\d+_b\d+", k)}
    store.update_json(store.chdir_(pid, int(n), "layout.json"),
                      lambda d: dict(d or {}, bubbles=clean, saved=time.time()), {})
    return {"ok": True}


def r_choose(h, b, pid, n):
    i, v = int(b["panel"]), int(b["version"])
    def fn(sc):
        if not (0 <= i < len(sc["panels"]) and 0 <= v < len(sc["panels"][i].get("versions", []))):
            raise ApiError("No such version.")
        sc["panels"][i]["chosen"] = v
        return sc
    store.update_script(pid, int(n), fn)
    return {"ok": True}


def r_flip(h, b, pid, n):
    """Mirror the chosen picture of a panel (left-right). Shown and saved mirrored; the file itself is untouched."""
    i = int(b["panel"])
    def fn(sc):
        pn = sc["panels"][i]
        v = pn["versions"][pn.get("chosen", 0)]
        v["flip"] = not v.get("flip")
        return sc
    store.update_script(pid, int(n), fn)
    return {"ok": True}


def r_edit_panel(h, b, pid, n):
    """Let the user fix a bubble's words in the reader."""
    i = int(b["panel"])
    def fn(sc):
        pn = sc["panels"][i]
        if "dialogue" in b:
            pn["dialogue"] = [{"speaker": (d.get("speaker") or "")[:60], "type": d.get("type", "speech"),
                               "text": (d.get("text") or "")[:300]} for d in b["dialogue"]][:3]
        return sc
    store.update_script(pid, int(n), fn)
    return {"ok": True}


def r_reset_panels(h, b, pid, n):
    if ENGINE.busy_with(pid):
        raise ApiError("Wait until the running job for this project finishes, or stop it.", 409)
    store.reset_panels(pid, int(n))
    return project_view(pid)


def r_export(h, b, pid, n):
    n, idx, total = int(n), int(b["index"]), int(b["total"])
    out = store.chdir_(pid, n, "export")
    if idx == 0 and os.path.isdir(out):
        shutil.rmtree(out)
    data = base64.b64decode(b["data"].split(",", 1)[-1])
    if not data.startswith(b"\x89PNG"):
        raise ApiError("Not a PNG.")
    store.write_bytes(os.path.join(out, f"chapter_{n:04d}_{idx + 1:03d}.png"), data)
    if idx == total - 1:
        store.log("strip_exported", n=n, parts=total)
    return {"ok": True, "folder": out}


def r_spoilers(h, q, pid):
    mem = store.get_memory(pid)
    chapters = []
    for n in store.chapter_numbers(pid):
        ch = store.get_chapter(pid, n) or {}
        chapters.append({"number": n, "title": ch.get("title", ""), "words": ch.get("words", 0),
                         "written": bool(ch.get("written"))})
    snaps = sorted(int(m.group(1)) for f in (os.listdir(store.pdir(pid, "snapshots"))
                                             if os.path.isdir(store.pdir(pid, "snapshots")) else [])
                   for m in [re.match(r"after_(\d+)\.json$", f)] if m)
    return {"memory": mem, "characters": store.get_characters(pid), "chapters": chapters, "snapshots": snaps}


def r_text(h, q, pid, n):
    return {"text": store.read_text(store.chdir_(pid, int(n), "text.md"))}


def r_rewind(h, b, pid):
    if ENGINE.busy_with(pid):
        raise ApiError("Stop the running job first.", 409)
    store.rewind(pid, int(b["after"]))
    return project_view(pid)


def r_file(h, q, pid, rel):
    h._file(store.safe_project_file(pid, rel))


P = r"(p[0-9a-f]{10})"
ROUTES = [
    ("GET", r"/", r_index),
    ("GET", r"/(app\.js|style\.css|favicon\.svg)", r_static),
    ("GET", r"/api/status", r_status),
    ("GET", r"/api/settings", r_settings),
    ("POST", r"/api/settings", r_settings_save),
    ("GET", r"/api/check", r_check),
    ("POST", r"/api/test-image", r_job_test_image),
    ("GET", r"/cache/test_image\.png", r_test_image),
    ("POST", r"/api/stop", r_stop),
    ("GET", r"/api/projects", r_projects),
    ("POST", r"/api/projects", r_project_create),
    ("GET", rf"/api/projects/{P}", r_project),
    ("POST", rf"/api/projects/{P}", r_project_save),
    ("POST", rf"/api/projects/{P}/delete", r_project_delete),
    ("POST", rf"/api/projects/{P}/character", r_character_save),
    ("POST", rf"/api/projects/{P}/character/(c[0-9a-f]+)/delete", r_character_delete),
    ("POST", rf"/api/projects/{P}/character/(c[0-9a-f]+)/pick", r_character_pick),
    ("POST", rf"/api/projects/{P}/job", r_job),
    ("GET", rf"/api/projects/{P}/chapter/(\d+)", r_chapter),
    ("POST", rf"/api/projects/{P}/chapter/(\d+)/layout", r_layout),
    ("POST", rf"/api/projects/{P}/chapter/(\d+)/choose", r_choose),
    ("POST", rf"/api/projects/{P}/chapter/(\d+)/edit", r_edit_panel),
    ("POST", rf"/api/projects/{P}/chapter/(\d+)/flip", r_flip),
    ("POST", rf"/api/projects/{P}/chapter/(\d+)/export", r_export),
    ("POST", rf"/api/projects/{P}/chapter/(\d+)/reset", r_reset_panels),
    ("GET", rf"/api/projects/{P}/spoilers", r_spoilers),
    ("GET", rf"/api/projects/{P}/text/(\d+)", r_text),
    ("POST", rf"/api/projects/{P}/rewind", r_rewind),
    ("GET", rf"/files/{P}/(.+)", r_file),
]


def open_window(url):
    """Open the page in its own app-style window (Chrome or Edge), or the default browser."""
    import subprocess
    candidates = [
        os.path.expandvars(r"%ProgramFiles%\Google\Chrome\Application\chrome.exe"),
        os.path.expandvars(r"%ProgramFiles(x86)%\Google\Chrome\Application\chrome.exe"),
        os.path.expandvars(r"%LocalAppData%\Google\Chrome\Application\chrome.exe"),
        os.path.expandvars(r"%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe"),
        os.path.expandvars(r"%ProgramFiles%\Microsoft\Edge\Application\msedge.exe"),
    ] if os.name == "nt" else []
    for exe in candidates:
        if os.path.isfile(exe):
            try:
                subprocess.Popen([exe, f"--app={url}", "--window-size=1400,950"])
                return
            except OSError:
                pass
    webbrowser.open(url)


def main():
    global ENGINE, PORT
    store.ensure_dirs()
    s = store.get_settings()
    PORT = int(os.environ.get("MANHWA_PORT") or s.get("port") or 8790)
    if "--port" in sys.argv:
        PORT = int(sys.argv[sys.argv.index("--port") + 1])
    ENGINE = Engine()
    httpd = ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
    httpd.daemon_threads = True
    url = f"http://127.0.0.1:{PORT}"
    store.log("server_start", port=PORT, version=VERSION)
    print(f"Manhwa Studio is running at {url}  (only this PC can open it)")
    print("Keep this window open while you use it. Close it to stop the program.")
    if "--open" in sys.argv:
        threading.Timer(0.8, lambda: open_window(url)).start()
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        ENGINE.release()
        store.log("server_stop")


if __name__ == "__main__":
    main()
