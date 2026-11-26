"""More of the 23 Nov 2026 build's API: starting points, "Do this next", starting the programs Vyru works with,
the problem report, Teach-a-face status, SketchUp "Try it", the microphone, and the picture page's extras.
server.route() asks here after api2; None means "not mine"."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import threading
import time
import zipfile
from pathlib import Path

NOT_MINE = None
NO_WINDOW = 0x08000000 if sys.platform == "win32" else 0


class Refused(Exception):
    def __init__(self, status: int, plain: str):
        super().__init__(plain)
        self.status, self.plain = status, plain


def route(app, method, parts, q, body, raw=None):
    if method == "GET":
        return _get(app, parts, q)
    return _post(app, parts, q, body, raw)


def _get(app, parts, q):
    if parts == ["starts"]:
        return starts(app)
    if parts == ["estimates"]:   # how long things take on this PC (from its own finished jobs)
        from .estimates import all_times
        return all_times(app)
    if parts == ["card"]:        # the graphics card in one line
        from .cardinfo import card
        return card(app)
    if parts == ["training"]:
        return training_status(app)
    if parts == ["speech", "status"]:
        from .speech import status
        return status(app)
    if len(parts) == 3 and parts[0] == "lora" and parts[2] == "status":
        from .aitoolkit import face_status
        return face_status(app, parts[1])
    if len(parts) == 3 and parts[0] == "library" and parts[2] == "motions":
        return motions(app, parts[1])
    return NOT_MINE


def _post(app, parts, q, body, raw):
    if parts == ["starts"]:
        return save_start(app, body)
    if parts == ["starts", "remove"]:
        mine = [s for s in _mine(app) if s.get("id") != body.get("id")]
        _save_mine(app, mine)
        return {"ok": True}
    if len(parts) == 3 and parts[0] == "jobs" and parts[2] == "next":
        return do_next(app, parts[1])
    if parts == ["services", "start"]:
        return start_service(app, str(body.get("name") or ""))
    if parts == ["problem-report"]:
        return {"path": str(problem_report(app))}
    if parts == ["sketchup", "try"]:
        return sketchup_try(app, int(body.get("year") or 0))
    if parts == ["speech", "hear"]:
        from .speech import hear
        return hear(app, raw or b"")
    if parts == ["speech", "download"]:
        from .speech import download_job
        return download_job(app, bool(body.get("approved")))
    if len(parts) == 3 and parts[0] == "library" and parts[2] == "pose_words":
        return pose_words(app, parts[1])
    if len(parts) == 3 and parts[0] == "library" and parts[2] == "save_copy":
        return save_copy(app, parts[1])
    if len(parts) == 3 and parts[0] == "library" and parts[2] == "teach_face":
        from .aitoolkit import teach_job
        return teach_job(app, parts[1], bool(body.get("overnight")), bool(body.get("again")))
    return NOT_MINE


# ------------------------------------------------------------------ starting points (the + on Home)

TYPE_OF_GROUP = {"Images": "Picture", "Edits": "Picture", "Export": "Picture", "Comics": "Picture", "Characters": "Character",
                 "Video": "Video", "Audio": "Sound", "3D design": "3D", "Writing": "Book"}
GROUP_WORDS = {"Images": "Pictures", "Edits": "Changing a picture", "Comics": "Comics and webtoons", "Characters": "Characters",
               "Video": "Videos", "Audio": "Voices and sounds", "3D design": "3D", "Writing": "Writing", "Export": "Files to share"}


def _mine(app) -> list[dict]:
    f = app.paths.data / "starts.json"
    try:
        return json.loads(f.read_text(encoding="utf-8")) if f.is_file() else []
    except (OSError, ValueError):
        return []


def _save_mine(app, mine: list[dict]) -> None:
    (app.paths.data / "starts.json").write_text(json.dumps(mine, ensure_ascii=False, indent=1), encoding="utf-8")


def starts(app) -> dict:
    from .api2 import estimate
    from .models_admin import model_status
    try:
        missing = {x["name"].lower(): x for x in model_status(app)["installed"] if x["missing"]}
    except Exception:  # noqa: BLE001
        missing = {}
    used: dict[str, int] = {}
    for r in app.db.query("SELECT template_id, COUNT(*) n FROM jobs WHERE template_id IS NOT NULL GROUP BY template_id"):
        used[r["template_id"]] = r["n"]
    rows = []
    for t in app.templates.values():
        need = None
        for m in t.models or []:
            fam = str((m or {}).get("family", "")).lower()
            hit = next((x for k, x in missing.items() if fam and (fam in k or k in fam)), None)
            if hit:
                need = hit.get("id") or hit["name"]
        rows.append({"id": t.id, "template": t.id, "name": t.name, "line": t.description, "group": GROUP_WORDS.get(t.group, t.group),
                     "type": TYPE_OF_GROUP.get(t.group, "Picture"), "example": f"/api/templates/{t.id}/example",
                     "estimate_s": estimate(app, t), "needs_download": need, "used": used.get(t.id, 0)})
    rows.sort(key=lambda r: (-r["used"], r["name"]))
    return {"mine": [{**s, "mine": True, "group": "Mine", "example": f"/api/library/{s['example_item']}/image" if s.get("example_item") else ""}
                     for s in _mine(app)], "all": rows}


def save_start(app, body: dict) -> dict:
    name = str(body.get("name") or "").strip()[:60]
    if not name:
        raise Refused(400, "Give it a name.")
    entry = {"id": f"s{int(time.time() * 1000)}", "name": name, "text": str(body.get("text") or "")[:500],
             "type": str(body.get("type") or "Picture"), "template": body.get("template"),
             "line": str(body.get("line") or body.get("text") or "")[:120], "example_item": body.get("item")}
    mine = [entry] + _mine(app)
    _save_mine(app, mine[:60])
    return entry


# ------------------------------------------------------------------ jobs

def do_next(app, jid: str) -> dict:
    job = app.jobs.get(jid)
    if not job:
        raise Refused(404, "That job isn't there any more.")
    first = app.db.one("SELECT MIN(created) t FROM jobs WHERE state IN ('queued','waiting')")["t"] or time.time()
    app.db.execute("UPDATE jobs SET created=? WHERE id=?", (first - 1, jid))
    if job["state"] == "waiting":
        app.runner.start_job(jid)
    app.runner.publish_job(jid)
    return {"ok": True}


# ------------------------------------------------------------------ starting Comfy Desktop or Ollama ("Start it")

def _candidates(name: str, app=None) -> list[Path]:
    """Where the program may be: your own setting first, the usual install folders, any program folder whose name has
    it in it, then its Start-menu shortcut (a real case, 24 Nov 2026: Comfy Desktop wasn't in the folders listed
    before, so "Start it" found nothing)."""
    local = Path(os.environ.get("LOCALAPPDATA", ""))
    roaming = Path(os.environ.get("APPDATA", ""))
    prog = Path(os.environ.get("ProgramFiles", r"C:\Program Files"))
    common = Path(os.environ.get("ProgramData", r"C:\ProgramData"))
    out: list[Path] = []
    own = str((app.settings.get("comfy_exe") if app is not None and name == "comfyui" else "") or "")
    if own:
        out.append(Path(own))
    if name == "comfyui":
        out += [local / "Programs" / "@comfyorgcomfyui-electron" / "ComfyUI.exe", local / "Programs" / "comfyui-electron" / "ComfyUI.exe",
                local / "Programs" / "ComfyUI" / "ComfyUI.exe", local / "Programs" / "Comfy Desktop" / "Comfy Desktop.exe",
                local / "Programs" / "comfy-desktop" / "Comfy Desktop.exe", prog / "ComfyUI" / "ComfyUI.exe"]
        for base in (local / "Programs", prog):
            try:
                for d in base.glob("*omfy*"):
                    out += [x for x in d.glob("*.exe") if "omfy" in x.name and "nins" not in x.name.lower()]
            except OSError:
                pass
        for menu in (roaming / "Microsoft" / "Windows" / "Start Menu" / "Programs", common / "Microsoft" / "Windows" / "Start Menu" / "Programs"):
            try:
                out += sorted(menu.rglob("*omfy*.lnk"))
            except OSError:
                pass
    if name == "ollama":
        out += [local / "Programs" / "Ollama" / "ollama app.exe", prog / "Ollama" / "ollama app.exe"]
    return out


def start_service(app, name: str) -> dict:
    words = {"comfyui": "ComfyUI (the picture and video maker)", "ollama": "Ollama (where Gemma runs)"}
    if name not in words:
        raise Refused(400, "Vyru doesn't know that program.")
    exe = next((p for p in _candidates(name, app) if p.is_file()), None)
    if os.name != "nt" or not exe:
        return {"started": False, "note": f"Vyru couldn't find {words[name]} to start it. Open it from the Start menu."}
    if exe.suffix.lower() == ".lnk":
        os.startfile(str(exe))   # noqa: S606 - the program's own Start-menu shortcut
    else:
        subprocess.Popen([str(exe)], cwd=str(exe.parent), creationflags=0x00000008 | 0x00000200)   # detached, own group
    app.log.write("service_started", name=name, how=exe.suffix.lower())
    return {"started": True}


# ------------------------------------------------------------------ the problem report (a file; no story text)

def problem_report(app) -> Path:
    """Technical log lines (counts and codes only), versions, settings and the last self-check: never stories,
    pictures, prompts or names. Saved on this PC; you decide who gets it."""
    from . import VERSION
    out_dir = app.paths.logs / "problem-reports"
    out_dir.mkdir(parents=True, exist_ok=True)
    out = out_dir / f"vyru-problem-report-{time.strftime('%Y%m%d-%H%M')}.zip"
    settings = {k: v for k, v in app.settings.all().items() if k not in ("game_list", "not_games", "seen_games", "look_picks")}
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("about.json", json.dumps({"vyru": VERSION, "python": sys.version, "platform": sys.platform,
                                             "made": time.strftime("%Y-%m-%d %H:%M"), "settings": settings,
                                             "status": {k: v for k, v in app.status().items() if k != "games"}}, indent=1, default=str))
        for log in sorted(app.paths.logs.glob("vyru-*.log"))[-3:]:   # these logs hold counts and codes only
            z.write(log, log.name)
        last = sorted(app.paths.logs.glob("selfcheck-*.txt"))[-1:]
        for f in last:
            z.write(f, f.name)
    return out


# ------------------------------------------------------------------ teaching faces: is AI Toolkit there?

def training_status(app) -> dict:
    from .aitoolkit import find
    t = find(app)
    tested = app.settings.get("look_picks").get("aitoolkit_test") if isinstance(app.settings.get("look_picks"), dict) else None
    note = (app.paths.data / "aitoolkit_test.json")
    if note.is_file():
        try:
            tested = json.loads(note.read_text(encoding="utf-8")).get("summary")
        except (OSError, ValueError):
            pass
    return {"found": bool(t), "folder": str(t["folder"]) if t else "", "tested": tested,
            "how": "Install AI Toolkit on this PC (for example AI-Toolkit-Easy-Install), or set its folder under Technical settings."}


# ------------------------------------------------------------------ SketchUp "Try it": a new empty file only

def sketchup_try(app, year: int) -> dict:
    from .sketchup_check import running_pids
    if running_pids():
        return {"ok": False, "note": "SketchUp is open, so nothing was built: Try it only ever uses a new, empty file. "
                                     "Save and close your model, then press Try it again."}

    def run():
        from .sketchup_check import check
        lines = []
        code = check(say=lines.append)
        app.log.write("sketchup_try", ok=code == 0)
        app.events.publish("note", {"text": "SketchUp's try passed: Vyru built, changed and undid a made-up design." if code == 0
                                    else "SketchUp's try didn't pass. " + (lines[-1] if lines else "")})
    threading.Thread(target=run, daemon=True).start()
    return {"ok": True, "note": "Opening SketchUp on a new, empty file to try it (it closes again by itself)."}


# ------------------------------------------------------------------ the picture page's extras

def save_copy(app, iid: str) -> dict:
    """A normal copy for people (to send or print) in your Downloads folder, named after the thing."""
    import re
    item = app.library.get(iid)
    if not item:
        raise Refused(404, "That isn't there any more.")
    src = None
    for role in ("video", "image", "audio", "file"):
        for f in item["files"].get(role, []):
            if Path(f).is_file():
                src = Path(f)
                break
        if src:
            break
    if not src:
        raise Refused(409, "There's no file to copy.")
    downloads = Path(os.environ.get("USERPROFILE", str(Path.home()))) / "Downloads"
    folder = downloads if downloads.is_dir() else app.paths.root / "exports"
    folder.mkdir(parents=True, exist_ok=True)
    safe = re.sub(r'[\\/:*?"<>|]+', " ", item["name"]).strip()[:80] or "Vyru"
    target = folder / f"{safe}{src.suffix.lower()}"
    n = 2
    while target.exists():
        target = folder / f"{safe} ({n}){src.suffix.lower()}"
        n += 1
    shutil.copyfile(src, target)
    return {"path": str(target)}


MOTION_SYSTEM = """Look at the picture and suggest three short, gentle motions that would bring it to life as a short
clip (for example "her hair in the wind", "the lanterns sway", "the water ripples"). Use what is really in the picture.
Reply with JSON only: {"motions": ["...", "...", "..."]}"""


def motions(app, iid: str) -> dict:
    """Gemma's three ideas for Bring it to life. When she can't look, the answer says why (the click-through of
    26 Nov 2026: the ideas never came and nothing said so)."""
    from .estimates import all_times
    from .guide.gemma import parse_json
    item = app.library.get(iid)
    if not item or not item["files"].get("image"):
        raise Refused(404, "There's no picture here.")
    out = {"motions": [], "estimate_s": all_times(app)["animate"], "why": ""}
    try:
        model = app.guide_model()
    except Exception:  # noqa: BLE001
        out["why"] = "Gemma isn't running, so she can't suggest anything. Type what moves."
        return out
    if not app.ollama.can_see(model):
        out["why"] = "Your Gemma can't look at pictures. Type what moves."
        return out
    import base64
    pic = base64.b64encode(Path(item["files"]["image"][0]).read_bytes()).decode()
    for attempt in (0, 1):
        try:
            raw = app.ollama.generate(model, "Three motions for this picture.", system=MOTION_SYSTEM, json_format=True, images=[pic])
            out["motions"] = [str(m)[:80] for m in ((parse_json(raw) or {}).get("motions") or [])][:3]
            break
        except Exception:  # noqa: BLE001 — usually no room on the card for Gemma
            if attempt == 0 and app._room_for_gemma():
                continue
            from .cardinfo import card
            c = card(app)
            busy = app.db.one("SELECT title FROM jobs WHERE state='running'")
            out["why"] = (f"Gemma couldn't look: the graphics card is busy with {busy['title'].lower()}. Type what moves."
                          if busy else f"Gemma couldn't look ({c['used_gb']:.1f} of {c['total_gb']} GB of the graphics "
                          f"card in use). Type what moves.")
            break
    if not out["motions"] and not out["why"]:
        out["why"] = "Gemma had no ideas for this one. Type what moves."
    return out


POSE_SYSTEM = """Look at the person in the picture and describe only their pose in one short sentence a comic artist can
draw from: body position, arms, legs, head turn, where they look. No clothes, no looks, no place.
Reply with JSON only: {"pose": "..."}"""


def pose_words(app, iid: str) -> dict:
    """Pose from a picture (the webtoon editor): the pose in words, for the panel's next version."""
    import base64
    from .guide.gemma import parse_json
    item = app.library.get(iid)
    if not item or not item["files"].get("image"):
        raise Refused(404, "There's no picture here.")
    pic = base64.b64encode(Path(item["files"]["image"][0]).read_bytes()).decode()
    for attempt in (0, 1):
        try:
            model = app.guide_model()
            if not app.ollama.can_see(model):
                raise Refused(409, "Your Gemma can't look at pictures, so type the pose instead.")
            raw = app.ollama.generate(model, "The pose.", system=POSE_SYSTEM, json_format=True, images=[pic])
            pose = str((parse_json(raw) or {}).get("pose") or "").strip()[:300]
            if pose:
                return {"pose": pose}
            break
        except Refused:
            raise
        except Exception:  # noqa: BLE001
            if attempt == 0 and app._room_for_gemma():
                continue
            break
    raise Refused(409, "Gemma couldn't read the pose just now. Type it instead, for example arms crossed, looking back.")
