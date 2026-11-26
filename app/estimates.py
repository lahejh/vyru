"""How long things take on this PC: from Vyru's own finished jobs where there are enough, else first values
measured on PC one (RTX 4070 Ti, 12 GB). Shown beside every Make it / Carry on button (the UI build of 26 Nov 2026:
"realistic times"; Videos planned 5 min per 5 s for everything while keep faces took longer)."""
from __future__ import annotations

import json
import statistics
import time

# seconds; video ones are per 5 seconds of new video
DEFAULTS = {
    "picture": 45, "character": 600, "design": 240, "sound": 60, "voice": 60, "chapter": 300, "plan": 90,
    "animate": 120, "keep": 300, "fast": 120, "wan": 360, "lipsync": 360, "panels": 50,
}
BLOCKS = {
    "image.draw": "picture", "edit.change": "picture", "character.create": "character", "design3d.build": "design",
    "audio.effects": "sound",
    "audio.voice": "voice", "writing.write": "chapter", "writing.plan": "plan", "video.animate": "animate",
    "video.lipsync": "lipsync",
}
LEAST = 3        # finished jobs needed before Vyru trusts its own times
RECENT = 20      # the latest this many of each kind
_cache: dict = {"at": 0.0, "value": None}


def _durations(app) -> dict[str, list[float]]:
    out: dict[str, list[float]] = {}
    since = time.time() - 30 * 86400
    rows = app.db.query("SELECT j.id, s.idx, s.block, s.params, s.started, s.finished FROM jobs j JOIN steps s ON "
                        "s.job_id=j.id WHERE j.state='done' AND j.updated > ? ORDER BY j.updated DESC, s.idx", (since,))
    jobs: dict[str, list] = {}
    for r in rows:
        jobs.setdefault(r["id"], []).append(r)
    for steps in jobs.values():
        first = steps[0]
        starts = [s["started"] for s in steps if s["started"]]
        ends = [s["finished"] for s in steps if s["finished"]]
        if not starts or not ends:
            continue
        took = max(ends) - min(starts)
        if took <= 0:
            continue
        block = first["block"]
        if block in ("video.extend", "video.long"):
            try:
                params = json.loads(first["params"] or "{}")
            except ValueError:
                params = {}
            pieces = max(1.0, float(params.get("seconds") or 5) / 5)
            kind = "wan" if params.get("video_model") == "wan22" else "keep" if params.get("keep_faces") else "fast"
            out.setdefault(kind, []).append(took / pieces)
        elif block in BLOCKS:
            out.setdefault(BLOCKS[block], []).append(took)
    return out


def all_times(app) -> dict:
    """{kind: seconds} for every kind: this PC's median where it has enough finished jobs, else the first values."""
    if _cache["value"] is not None and time.monotonic() - _cache["at"] < 60:
        return _cache["value"]
    try:
        measured = _durations(app)
    except Exception:  # noqa: BLE001 - an estimate never breaks a page
        measured = {}
    value = dict(DEFAULTS)
    for kind, times in measured.items():
        if len(times) >= LEAST:
            value[kind] = round(statistics.median(times[:RECENT]))
    _cache.update(at=time.monotonic(), value=value)
    return value


def carry_on(app, seconds: float, keep_faces: bool, model: str = "h3") -> int:
    t = all_times(app)
    per = t["wan"] if model == "wan22" else t["keep"] if keep_faces else t["fast"]
    return int(round(max(1.0, seconds / 5) * per))
