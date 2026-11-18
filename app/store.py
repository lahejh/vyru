"""File storage for Manhwa Studio.

Everything lives under the install folder (C:\\Manhwa by default):
  settings.json, logs/technical.log, workflows/, projects/<random id>/...
Project folders get random ids so no story words appear in paths or logs.
"""
import json
import os
import re
import secrets
import shutil
import threading
import time

APP_DIR = os.path.dirname(os.path.abspath(__file__))
ROOT = os.environ.get("MANHWA_ROOT") or os.path.dirname(APP_DIR)
PROJECTS = os.path.join(ROOT, "projects")
WORKFLOWS = os.path.join(ROOT, "workflows")
LOGS = os.path.join(ROOT, "logs")
SETTINGS_FILE = os.path.join(ROOT, "settings.json")

LOCK = threading.RLock()

DEFAULT_SETTINGS = {
    "port": 8790,
    "ollama_url": "http://127.0.0.1:11434",
    "model": "",
    "num_ctx": 16384,
    "comfy_url": "http://127.0.0.1:8188",
    "workflow": "",
    "comfy_base_dir": "",
    "vision_check": True,
    "sizes": {"tall": [832, 1216], "wide": [1216, 832], "square": [1024, 1024]},
    "strip_width": 800,
    "panel_gap": 200,
    "scene_gap": 800,
    "font_size": 22,
}

DEFAULT_RULES = """- Third person, past tense. Show, don't tell.
- Fights are detailed and blow by blow: positions, techniques, mistakes, injuries. Injuries carry over to later chapters.
- Every character has a distinct voice. Dialogue is short and natural, with subtext. No long exposition speeches.
- The main character grows step by step. Every power-up has a cost or a clear reason.
- Supporting characters grow too and have their own goals.
- End every chapter with a hook."""

STYLE_PRESETS = {
    "Modern action webtoon": "Korean webtoon manhwa style, clean thin digital line art, cel shading with soft gradients, "
    "vivid but controlled colours, dramatic lighting on key moments, detailed characters, selective background detail",
    "Classic inked murim": "Korean martial arts manhwa style, confident black ink contours with varied line weight, "
    "selective hatching in shadows, muted natural colours, atmospheric environments, strong graphic composition",
    "Romance fantasy": "Korean romance fantasy webtoon style, delicate clean line art, soft cel shading, pastel and jewel tones, "
    "detailed clothing and hair, decorative backgrounds, glowing atmosphere",
    "Dark fantasy": "dark fantasy manhwa style, sharp line art, heavy shadows, desaturated palette with one accent colour, "
    "gritty textures, cinematic lighting, detailed armour and weapons",
}


# ---------------------------------------------------------------- basics
def _replace(src, dst, tries=40):
    """os.replace, retried: on Windows a file being read at that moment can't be replaced."""
    for i in range(tries):
        try:
            os.replace(src, dst)
            return
        except PermissionError:
            if i == tries - 1:
                raise
            time.sleep(0.05)


def ensure_dirs():
    for d in (PROJECTS, WORKFLOWS, LOGS):
        os.makedirs(d, exist_ok=True)


def read_json(path, default=None):
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        return default
    except json.JSONDecodeError:
        # keep the broken file for inspection, fall back to the backup if one exists
        bak = path + ".bak"
        if os.path.exists(bak):
            with open(bak, "r", encoding="utf-8") as f:
                return json.load(f)
        raise


def write_json(path, data):
    """Atomic write with a one-step backup, so a crash never leaves a half-written file."""
    with LOCK:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=1)
            f.flush()
            os.fsync(f.fileno())
        if os.path.exists(path):
            try:
                shutil.copyfile(path, path + ".bak")
            except OSError:
                pass
        _replace(tmp, path)


def update_json(path, fn, default=None):
    """Read-modify-write under the lock. fn gets the data and returns the new data (or mutates in place)."""
    with LOCK:
        data = read_json(path, default)
        new = fn(data)
        data = data if new is None else new
        write_json(path, data)
        return data


def write_text(path, text):
    with LOCK:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(text)
        _replace(tmp, path)


def read_text(path, default=""):
    try:
        with open(path, "r", encoding="utf-8") as f:
            return f.read()
    except FileNotFoundError:
        return default


def write_bytes(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "wb") as f:
        f.write(data)
    _replace(tmp, path)


# ---------------------------------------------------------------- technical log (no story content, ever)
_SAFE = re.compile(r"^[A-Za-z0-9_.:\-/ ]{0,60}$")


def log(event, **fields):
    """Only numbers, booleans and short technical tokens are written. Anything else is dropped."""
    parts = [time.strftime("%Y-%m-%d %H:%M:%S"), event]
    for k, v in fields.items():
        if isinstance(v, bool) or isinstance(v, (int, float)):
            parts.append(f"{k}={v}")
        elif isinstance(v, str) and _SAFE.match(v):
            parts.append(f"{k}={v}")
    try:
        os.makedirs(LOGS, exist_ok=True)
        path = os.path.join(LOGS, "technical.log")
        if os.path.exists(path) and os.path.getsize(path) > 2_000_000:
            os.replace(path, path + ".old")
        with open(path, "a", encoding="utf-8") as f:
            f.write(" ".join(parts) + "\n")
    except OSError:
        pass


# ---------------------------------------------------------------- settings
def get_settings():
    s = dict(DEFAULT_SETTINGS)
    s.update(read_json(SETTINGS_FILE, {}) or {})
    return s


def save_settings(changes):
    allowed = set(DEFAULT_SETTINGS)
    def fn(d):
        d = d or {}
        for k, v in changes.items():
            if k in allowed:
                d[k] = v
        return d
    update_json(SETTINGS_FILE, fn, {})
    return get_settings()


def list_workflows():
    if not os.path.isdir(WORKFLOWS):
        return []
    return sorted(f for f in os.listdir(WORKFLOWS) if f.lower().endswith(".json"))


def load_workflow(name):
    if not name or os.path.basename(name) != name:
        return None
    return read_json(os.path.join(WORKFLOWS, name))


# ---------------------------------------------------------------- projects
def pdir(pid, *parts):
    if not re.fullmatch(r"p[0-9a-f]{10}", pid or ""):
        raise ValueError("bad project id")
    return os.path.join(PROJECTS, pid, *parts)


def chdir_(pid, n, *parts):
    return pdir(pid, "chapters", f"{int(n):04d}", *parts)


def list_projects():
    out = []
    if not os.path.isdir(PROJECTS):
        return out
    for pid in sorted(os.listdir(PROJECTS)):
        p = read_json(os.path.join(PROJECTS, pid, "project.json"))
        if not p:
            continue
        chs = chapter_numbers(pid)
        out.append({
            "id": pid, "title": p.get("title", ""), "created": p.get("created", 0),
            "chapters": len(chs), "size_mb": round(dir_size(pdir(pid)) / 1e6, 1),
        })
    out.sort(key=lambda x: -x["created"])
    return out


def dir_size(path):
    total = 0
    for base, _, files in os.walk(path):
        for f in files:
            try:
                total += os.path.getsize(os.path.join(base, f))
            except OSError:
                pass
    return total


def create_project(fields):
    pid = "p" + secrets.token_hex(5)
    s = get_settings()
    project = {
        "id": pid,
        "title": (fields.get("title") or "Untitled").strip()[:120],
        "created": time.time(),
        "language": "English",
        "premise": "",
        "writing_rules": DEFAULT_RULES,
        "target_chapters": 300,
        "chapter_words": 2500,
        "panels_per_chapter": 12,
        "batch_size": 10,
        "art_style": STYLE_PRESETS["Modern action webtoon"],
        "negative": "text, letters, words, captions, speech bubble, watermark, signature, logo, blurry, extra fingers, deformed hands",
        "style_locked": False,
        "workflow": s.get("workflow", ""),
        "guide": {"world": "", "power_system": "", "tone": "", "rules": ""},
    }
    for k in ("premise", "language"):
        if k in fields:
            project[k] = fields[k]
    os.makedirs(pdir(pid, "chapters"), exist_ok=True)
    write_json(pdir(pid, "project.json"), project)
    write_json(pdir(pid, "characters.json"), [])
    write_json(pdir(pid, "memory.json"), empty_memory())
    log("project_created")
    return project


def empty_memory():
    return {"summaries": {}, "arcs": [], "threads": [], "next_thread": 1,
            "outline": {"arc_title": "", "arc_goal": "", "beats": {}}}


PROJECT_FIELDS = {"title", "language", "premise", "writing_rules", "target_chapters", "chapter_words",
                  "panels_per_chapter", "batch_size", "art_style", "negative", "style_locked", "workflow", "guide"}


def get_project(pid):
    p = read_json(pdir(pid, "project.json"))
    if p is None:
        raise KeyError("project not found")
    return p


def update_project(pid, changes):
    def fn(p):
        if p.get("style_locked") and changes.get("style_locked") is not False:
            for k in ("art_style", "workflow"):
                if k in changes and changes[k] != p.get(k):
                    raise PermissionError("The art style is locked. Unlock it first.")
        for k, v in changes.items():
            if k in PROJECT_FIELDS:
                p[k] = v
        return p
    return update_json(pdir(pid, "project.json"), fn)


def delete_project(pid, comfy_dirs=None):
    path = pdir(pid)
    if not os.path.isdir(path):
        raise KeyError("project not found")
    with LOCK:
        shutil.rmtree(path)
    log("project_deleted")


# ---------------------------------------------------------------- characters
def get_characters(pid):
    return read_json(pdir(pid, "characters.json"), []) or []


def save_characters(pid, chars):
    write_json(pdir(pid, "characters.json"), chars)


def upsert_character(pid, fields):
    def fn(chars):
        chars = chars or []
        cid = fields.get("id")
        c = next((x for x in chars if x["id"] == cid), None) if cid else None
        if c is None:
            c = {"id": "c" + secrets.token_hex(4), "name": "", "aliases": "", "role": "", "description": "",
                 "personality": "", "appearance": "", "state": "", "ref": "", "candidates": [],
                 "locked": False, "origin": "user", "first_chapter": 0, "last_seen": 0}
            chars.append(c)
        if c.get("locked") and "appearance" in fields and fields["appearance"] != c.get("appearance") \
                and fields.get("locked") is not False:
            raise PermissionError("This character's look is locked. Unlock it first.")
        for k in ("name", "aliases", "role", "description", "personality", "appearance", "state", "ref", "locked"):
            if k in fields:
                c[k] = fields[k]
        fields["id"] = c["id"]
        return chars
    update_json(pdir(pid, "characters.json"), fn, [])
    return next(c for c in get_characters(pid) if c["id"] == fields["id"])


def delete_character(pid, cid):
    def fn(chars):
        return [c for c in (chars or []) if c["id"] != cid]
    update_json(pdir(pid, "characters.json"), fn, [])
    shutil.rmtree(pdir(pid, "characters", cid), ignore_errors=True)


def find_character(chars, name):
    if not name:
        return None
    key = name.strip().lower()
    for c in chars:
        names = [c["name"]] + [a.strip() for a in (c.get("aliases") or "").split(",") if a.strip()]
        if any(key == n.lower() for n in names):
            return c
    for c in chars:  # "Kael" vs "Kael Draven"
        first = c["name"].lower().split()
        if first and (key == first[0] or key.split()[0] == first[0]):
            return c
    return None


# ---------------------------------------------------------------- memory + snapshots
def get_memory(pid):
    m = read_json(pdir(pid, "memory.json"), None) or empty_memory()
    for k, v in empty_memory().items():
        m.setdefault(k, v)
    return m


def save_memory(pid, mem):
    write_json(pdir(pid, "memory.json"), mem)


def snapshot(pid, after):
    write_json(pdir(pid, "snapshots", f"after_{int(after):04d}.json"),
               {"memory": get_memory(pid), "characters": get_characters(pid)})


def rewind(pid, after):
    snap = read_json(pdir(pid, "snapshots", f"after_{int(after):04d}.json"))
    if snap is None:
        raise KeyError("No saved memory for that point.")
    with LOCK:
        for n in chapter_numbers(pid):
            if n > after:
                shutil.rmtree(chdir_(pid, n), ignore_errors=True)
        sdir = pdir(pid, "snapshots")
        for f in os.listdir(sdir):
            m = re.match(r"after_(\d+)\.json$", f)
            if m and int(m.group(1)) > after:
                os.remove(os.path.join(sdir, f))
        save_memory(pid, snap["memory"])
        save_characters(pid, snap["characters"])
    log("rewind", after=int(after))


# ---------------------------------------------------------------- chapters
def chapter_numbers(pid):
    d = pdir(pid, "chapters")
    if not os.path.isdir(d):
        return []
    return sorted(int(x) for x in os.listdir(d) if x.isdigit())


def get_chapter(pid, n):
    return read_json(chdir_(pid, n, "chapter.json"))


def save_chapter(pid, n, ch):
    write_json(chdir_(pid, n, "chapter.json"), ch)


def get_script(pid, n):
    return read_json(chdir_(pid, n, "script.json"))


def save_script(pid, n, sc):
    write_json(chdir_(pid, n, "script.json"), sc)


def update_script(pid, n, fn):
    return update_json(chdir_(pid, n, "script.json"), fn)


def chapter_status(pid, n):
    ch = get_chapter(pid, n) or {}
    sc = get_script(pid, n)
    panels = (sc or {}).get("panels", [])
    drawn = sum(1 for p in panels if p.get("versions"))
    checked = sum(1 for p in panels if p.get("versions") and p["versions"][p.get("chosen", 0)].get("check"))
    flagged = sum(1 for p in panels if p.get("versions") and
                  (p["versions"][p.get("chosen", 0)].get("check") or {}).get("ok") is False)
    return {
        "number": n,
        "scenes_done": len([s for s in ch.get("scenes_text", []) if s]),
        "scenes_total": len((ch.get("plan") or {}).get("scenes", [])),
        "written": bool(ch.get("written")),
        "words": ch.get("words", 0),
        "memory": bool(ch.get("memory_done")),
        "scripted": sc is not None,
        "panels": len(panels),
        "drawn": drawn,
        "checked": checked,
        "flagged": flagged,
        "exported": os.path.isdir(chdir_(pid, n, "export")) and bool(os.listdir(chdir_(pid, n, "export"))),
    }


def safe_project_file(pid, rel):
    base = os.path.realpath(pdir(pid))
    full = os.path.realpath(os.path.join(base, rel))
    if not full.startswith(base + os.sep):
        raise PermissionError("bad path")
    return full
