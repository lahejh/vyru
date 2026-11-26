"""The graphics card in one line: how much is in use and which programs hold it (the bottom line of every screen,
the top of Jobs, and a failed job's reason). Read through nvidia-smi, kept a few seconds so pages never wait on it
(the UI build of 26 Nov 2026: pages stayed blank while a video job ran)."""
from __future__ import annotations

import threading
import time

# program file names (lower case, any part) and the plain name shown; the first match wins
NAMES = (
    ("comfy", "ComfyUI"), ("ollama", "Gemma"), ("blender", "Blender"), ("sketchup", "SketchUp"),
    ("ai-toolkit", "AI Toolkit"), ("aitoolkit", "AI Toolkit"), ("vyru", "Vyru"),
    ("docker", "Docker Desktop"), ("vmmem", "Docker Desktop"), ("steamwebhelper", "Steam"), ("steam", "Steam"),
    ("chrome", "Chrome"), ("msedge", "Edge"), ("firefox", "Firefox"), ("brave", "Brave"), ("opera", "Opera"),
    ("discord", "Discord"), ("obs", "OBS"), ("nvidia", "NVIDIA app"),
)
# the desktop itself: always there, never the reason
QUIET = ("dwm.exe", "explorer.exe", "searchhost.exe", "startmenuexperiencehost.exe", "shellexperiencehost.exe",
         "textinputhost.exe", "widgets.exe", "lockapp.exe", "csrss.exe", "applicationframehost.exe",
         "systemsettings.exe", "phoneexperiencehost.exe", "runtimebroker.exe", "ctfmon.exe")

_lock = threading.Lock()
_cache: dict = {"at": 0.0, "value": None}
FRESH_S = 8.0


def plain_name(path: str, games: list[str] | None = None) -> str | None:
    low = str(path or "").lower().replace("\\", "/")
    base = low.rsplit("/", 1)[-1]
    if base in QUIET:
        return None
    for g in games or []:
        if g and g.lower() in low:
            return g
    if base.startswith("python") and ("comfy" in low or "comfyui" in low):
        return "ComfyUI"
    for key, name in NAMES:
        if key in low:
            return name
    stem = base.rsplit(".", 1)[0]
    return stem[:1].upper() + stem[1:] if stem else None


def holders(app, procs=None) -> list[dict]:
    """[{name, mb}] largest first; mb is None where Windows doesn't say (most desktop programs)."""
    games = list(getattr(app.runner, "game_names", []) or [])
    if procs is None:
        procs = app.monitor.processes()
    out: dict[str, dict] = {}
    for p in procs:
        name = plain_name(p.path, games)
        if not name:
            continue
        row = out.setdefault(name, {"name": name, "mb": None, "compute": False})
        if p.memory_mb is not None:
            row["mb"] = (row["mb"] or 0) + p.memory_mb
        row["compute"] = row["compute"] or "C" in (p.kind or "")
    rows = list(out.values())
    rows.sort(key=lambda r: (-(r["mb"] or 0), not r["compute"], r["name"]))
    return [{"name": r["name"], "mb": r["mb"]} for r in rows]


def card(app, fresh: bool = False) -> dict:
    """{name, used_gb, total_gb, holders, line}: cached for a few seconds."""
    with _lock:
        if not fresh and _cache["value"] is not None and time.monotonic() - _cache["at"] < FRESH_S:
            return _cache["value"]
    reading = app.monitor.read()
    try:
        who = holders(app)
    except Exception:  # noqa: BLE001 - a missing name never breaks a page
        who = []
    value = {"name": reading.name, "used_gb": round(reading.used_mb / 1024, 1), "total_gb": round(reading.total_mb / 1024),
             "holders": who[:6], "line": line(reading.used_mb, reading.total_mb, who)}
    with _lock:
        _cache.update(at=time.monotonic(), value=value)
    return value


def who_words(who: list[dict], most: int = 3) -> str:
    names = []
    for h in who[:most]:
        names.append(f"{h['name']} {h['mb'] / 1024:.1f} GB" if h.get("mb") else h["name"])
    return ", ".join(names)


def line(used_mb: int, total_mb: int, who: list[dict]) -> str:
    if not total_mb:
        return ""
    words = who_words(who)
    return f"Graphics card {used_mb / 1024:.1f} / {round(total_mb / 1024)} GB" + (f" · {words}" if words else "")


def full_note(app) -> str:
    """For a failed job: how full the card was and what held it, with what to do. '' when it wasn't full."""
    try:
        c = card(app, fresh=True)
    except Exception:  # noqa: BLE001
        return ""
    if not c["total_gb"] or c["used_gb"] < c["total_gb"] * 0.75:
        return ""
    others = [h for h in c["holders"] if h["name"] not in ("ComfyUI", "Gemma", "Vyru")]
    words = who_words(c["holders"])
    tail = f" Close {others[0]['name']}" + (" or another program" if len(others) > 1 else "") + ", then press Retry." \
        if others else " Press Retry; Vyru frees ComfyUI first."
    return f" The graphics card had {c['used_gb']:.1f} of {c['total_gb']} GB in use" + (f" ({words})." if words else ".") + tail
