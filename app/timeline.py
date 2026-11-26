"""The built-in timeline editor: tracks for video and stills, voices, music,
sound effects, subtitles and titles. Trim, split, move, fades, titles; music dips
under voices by itself; subtitles from the script or from the voice track.

A timeline is one JSON file (data\\timelines\\<id>.json, or in its project's
folder). Every change keeps the previous state for Undo. Saving writes a new file and swaps it in (a save cut off
by a crash or power cut leaves the old file whole), and each timeline has a lock and a revision number: a job and
the Videos page change it one at a time on the latest version (Timeline.change), and a save from a copy that is
out of date is refused instead of wiping out what was saved in between (a real risk found in the code review of
24 Nov 2026: a carry-on finishing while you edit). The quick preview and
the final render are both made with ffmpeg; titles and burned-in subtitles are
drawn as pictures with Pillow (no font set-up needed in ffmpeg).
"""
from __future__ import annotations

import copy
import json
import os
import re
import secrets
import threading
import time
from contextlib import contextmanager
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from . import media
from .engine.watchdog import PlainError

TRACK_KINDS = ("video", "voice", "music", "effects", "subtitles", "titles")
PRESETS = {"landscape": (1920, 1080), "vertical": (1080, 1920), "square": (1080, 1080), "preview": (1280, 720),
           "preview_vertical": (720, 1280)}   # "the exact version" (26 Nov 2026: at 480p it looked low quality)
UNDO_DEPTH = 50


def _id() -> str:
    return secrets.token_hex(4)


_LOCKS: dict[str, threading.RLock] = {}
_GUARD = threading.Lock()


def _lock_for(path: Path) -> threading.RLock:
    """One lock per timeline file (the same thread may take it again)."""
    key = os.path.normcase(os.path.abspath(str(path)))
    with _GUARD:
        return _LOCKS.setdefault(key, threading.RLock())


def _rev_on_disk(path: Path) -> int | None:
    """The revision of the saved file (it's written first in the file); None when there's no file yet."""
    try:
        with open(path, "rb") as f:
            head = f.read(64)
    except OSError:
        return None
    m = re.search(rb'"rev":\s*(\d+)', head)
    return int(m.group(1)) if m else 0


def write_safely(path: Path, text: str) -> None:
    """Write a new file beside the old one and swap it in: a save cut off halfway never leaves a broken file.
    Windows refuses the swap for a moment while something else has the file open (a reader, a virus scanner),
    so it's tried again a few times."""
    tmp = path.with_name(f"{path.stem}.{os.getpid()}.{threading.get_ident()}.tmp")
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        for attempt in range(20):
            try:
                os.replace(tmp, path)
                return
            except PermissionError:
                if attempt == 19:
                    raise
                time.sleep(0.05 * (attempt + 1))
    finally:
        if tmp.exists():
            tmp.unlink(missing_ok=True)


class Timeline:
    def __init__(self, app, data: dict, path: Path):
        self.app, self.data, self.path = app, data, path
        self._rev = int(data.get("rev") or 0)

    # ------------------------------------------------------------ storage
    @staticmethod
    def folder(app) -> Path:
        f = app.paths.data / "timelines"
        f.mkdir(parents=True, exist_ok=True)
        return f

    @classmethod
    def new(cls, app, name: str = "New timeline", shape: str = "landscape", project_id: str | None = None) -> "Timeline":
        w, h = PRESETS.get(shape, PRESETS["landscape"])
        tid = _id()
        data = {"id": tid, "name": name[:80] or "New timeline", "project_id": project_id, "shape": shape,
                "width": w, "height": h, "fps": 24, "made": time.time(), "undo": [],
                "tracks": [{"id": k, "kind": k, "clips": []} for k in TRACK_KINDS]}
        t = cls(app, data, cls.folder(app) / f"{tid}.json")
        t.save()
        return t

    @classmethod
    def path_of(cls, app, tid: str) -> Path:
        return cls.folder(app) / f"{''.join(c for c in str(tid) if c.isalnum())}.json"

    @classmethod
    def load(cls, app, tid: str) -> "Timeline":
        p = cls.path_of(app, tid)
        with _lock_for(p):   # never half-way through someone else's save
            if not p.is_file():
                raise PlainError("That timeline isn't there any more.", "no_timeline")
            return cls(app, json.loads(p.read_text(encoding="utf-8")), p)

    @classmethod
    @contextmanager
    def change(cls, app, tid: str):
        """Load the latest version, change it and save it with nobody else in between (a job putting its clip in,
        or you editing on the Videos page, waits the few milliseconds this takes). Keep slow work, like asking
        Gemma, outside."""
        with _lock_for(cls.path_of(app, tid)):
            yield cls.load(app, tid)

    @classmethod
    def all(cls, app, project: str | None = None, with_deleted_projects: bool = False) -> list[dict]:
        out = []
        gone = set() if with_deleted_projects else {r["id"] for r in app.db.query("SELECT id FROM projects WHERE deleted_at>0")}
        for p in sorted(cls.folder(app).glob("*.json"), key=lambda x: x.stat().st_mtime, reverse=True):
            try:
                d = json.loads(p.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            if project and (d.get("project_id") or "mystuff") != project:
                continue
            if (d.get("project_id") or "mystuff") in gone:
                continue
            first = next((c for t in d.get("tracks", []) if t["kind"] == "video" for c in t["clips"]), None)
            out.append({"id": d["id"], "name": d["name"], "shape": d.get("shape"), "duration": cls(app, d, p).duration(),
                        "project_id": d.get("project_id"), "shorter_of": d.get("shorter_of"), "updated": p.stat().st_mtime,
                        "cover_item": (first or {}).get("item"), "exports": d.get("exports") or {},
                        "clips": sum(len(t["clips"]) for t in d.get("tracks", [])), "has_cover": bool(first)})
        return out

    @classmethod
    def from_clips(cls, app, clips: list[str], name: str = "Video") -> "Timeline":
        t = cls.new(app, name)
        for c in clips:
            t.add_clip("video", c, record=False)
        t.save()
        return t

    def save(self) -> None:
        with _lock_for(self.path):
            on_disk = _rev_on_disk(self.path)
            if on_disk is not None and on_disk != self._rev:
                raise PlainError("This video was changed while this was being done (a job finished, or it was "
                                 "edited in another window). That change is kept; try this again.", "timeline_changed")
            rev = self._rev + 1
            body = {k: v for k, v in self.data.items() if k != "rev"}
            write_safely(self.path, json.dumps({"rev": rev, **body}, ensure_ascii=False, indent=1))
            self._rev = rev
            self.data["rev"] = rev

    def _state(self) -> dict:
        return {k: copy.deepcopy(v) for k, v in self.data.items() if k not in ("undo", "redo", "rev")}

    def _snapshot(self) -> None:
        if getattr(self, "_grouped", False):   # inside one request: one undo step for all of it
            return
        snap = self._state()
        snap["_did"] = getattr(self, "doing", "") or "the last change"   # "Undo: add picture"
        self.doing = ""
        self.data["undo"] = (self.data.get("undo") or [])[-(UNDO_DEPTH - 1):] + [snap]
        self.data["redo"] = []

    def one_step(self):
        """Everything done inside counts as one undo step (each request in the prompt bar is one)."""
        t = self

        class _Step:
            def __enter__(self_):
                self_.redo = list(t.data.get("redo") or [])
                t._snapshot()
                t._grouped = True
                return t

            def __exit__(self_, *exc):
                t._grouped = False
                undo = t.data.get("undo") or []
                if undo and {k: v for k, v in undo[-1].items() if k != "_did"} == t._state():
                    undo.pop()   # nothing changed (only a job was started): no empty "Undo" step
                    t.data["redo"] = self_.redo
                t.save()
                return False
        return _Step()

    def undo(self) -> bool:
        if not self.data.get("undo"):
            return False
        snap = dict(self.data["undo"].pop())
        did = snap.pop("_did", "")
        undo, redo = self.data["undo"], (self.data.get("redo") or []) + [{**self._state(), "_did": did}]
        self.data = {**snap, "undo": undo, "redo": redo[-UNDO_DEPTH:]}
        self.save()
        return True

    def redo(self) -> bool:
        if not self.data.get("redo"):
            return False
        snap = dict(self.data["redo"].pop())
        did = snap.pop("_did", "")
        redo, undo = self.data["redo"], (self.data.get("undo") or []) + [{**self._state(), "_did": did}]
        self.data = {**snap, "undo": undo[-UNDO_DEPTH:], "redo": redo}
        self.save()
        return True

    # ------------------------------------------------------------ reading
    def track(self, kind_or_id: str) -> dict:
        for t in self.data["tracks"]:
            if t["id"] == kind_or_id or t["kind"] == kind_or_id:
                return t
        raise PlainError("There's no such track.", "no_track")

    def find(self, cid: str) -> tuple[dict, dict]:
        for t in self.data["tracks"]:
            for c in t["clips"]:
                if c["id"] == cid:
                    return t, c
        raise PlainError("That clip isn't on the timeline any more.", "no_clip")

    def duration(self) -> float:
        ends = [c["start"] + clip_length(c) for t in self.data["tracks"] for c in t["clips"]]
        return round(max(ends, default=0.0), 3)

    def track_end(self, track: dict) -> float:
        return max((c["start"] + clip_length(c) for c in track["clips"]), default=0.0)

    # ------------------------------------------------------------ editing (each records one undo step)
    def _edit(self, fn, record=True):
        if record:
            self._snapshot()
        out = fn()
        for t in self.data["tracks"]:
            t["clips"].sort(key=lambda c: c["start"])
        self.save()
        return out

    def add_clip(self, track: str, src: str, start: float | None = None, seconds: float | None = None,
                 record: bool = True, item: str | None = None) -> dict:
        path = Path(src)
        if not path.is_file():
            raise PlainError("That file isn't there any more.", "file_missing")
        tr = self.track(track)
        if tr["kind"] in ("subtitles", "titles"):
            raise PlainError("Subtitles and titles are text; add them as text.", "text_track")
        if path.suffix.lower() in media.IMAGE_EXT:
            length, kind = float(seconds or 4.0), "image"
        else:
            info = media.probe(self.app, path)
            length, kind = float(info["duration"] or seconds or 1.0), ("video" if info.get("video") else "audio")
        if tr["kind"] == "video" and kind == "audio":
            raise PlainError("Sound goes on a voice, music or effects track.", "wrong_track")
        if tr["kind"] != "video" and kind != "audio":
            raise PlainError("Pictures and clips go on the video track.", "wrong_track")
        clip = {"id": _id(), "src": str(path), "kind": kind, "start": float(self.track_end(tr) if start is None else start),
                "in": 0.0, "out": round(length, 3), "source_length": round(length, 3), "fade_in": 0.0, "fade_out": 0.0,
                "volume_db": 0.0, "item": item}
        return self._edit(lambda: tr["clips"].append(clip) or clip, record)

    def add_text(self, track: str, text: str, start: float, end: float, position: str = "bottom") -> dict:
        tr = self.track(track)
        if tr["kind"] not in ("subtitles", "titles"):
            raise PlainError("Text goes on the subtitles or titles track.", "wrong_track")
        if end <= start:
            raise PlainError("The text must end after it starts.", "bad_times")
        clip = {"id": _id(), "kind": "text", "text": str(text)[:300], "start": float(start), "in": 0.0,
                "out": round(float(end) - float(start), 3), "position": position}
        return self._edit(lambda: tr["clips"].append(clip) or clip)

    def move(self, cid: str, start: float, track: str | None = None) -> dict:
        def fn():
            t, c = self.find(cid)
            delta = max(0.0, float(start)) - c["start"]
            if c.get("tie"):   # clips that move together (a voice tied to its picture)
                for tt in self.data["tracks"]:
                    for other in tt["clips"]:
                        if other is not c and other.get("tie") == c["tie"]:
                            other["start"] = max(0.0, other["start"] + delta)
            c["start"] = max(0.0, float(start))
            if track and track != t["id"]:
                target = self.track(track)
                if (target["kind"] == "video") != (c["kind"] in ("video", "image")) and c["kind"] != "text":
                    raise PlainError("That clip can't go on that track.", "wrong_track")
                t["clips"].remove(c)
                target["clips"].append(c)
            return c
        return self._edit(fn)

    def trim(self, cid: str, in_s: float | None = None, out_s: float | None = None) -> dict:
        def fn():
            _, c = self.find(cid)
            limit = c.get("source_length") or (c["out"] if c["kind"] == "text" else c["out"])
            new_in = c["in"] if in_s is None else max(0.0, float(in_s))
            new_out = c["out"] if out_s is None else float(out_s)
            if c["kind"] in ("image", "text"):
                limit = max(new_out, 0.2)
            new_out = min(new_out, limit)
            if new_out - new_in < 0.2:
                raise PlainError("A clip must stay at least a fifth of a second long.", "too_short")
            if in_s is not None:
                c["start"] += new_in - c["in"]   # trimming the start keeps the rest where it was
            c["in"], c["out"] = round(new_in, 3), round(new_out, 3)
            return c
        return self._edit(fn)

    def split(self, cid: str, at: float) -> tuple[dict, dict]:
        """Split at a time on the timeline: two clips, the second starting where the first ends."""
        def fn():
            t, c = self.find(cid)
            cut = float(at) - c["start"]
            if not 0.2 <= cut <= clip_length(c) - 0.2:
                raise PlainError("Split inside the clip, not at its very edge.", "bad_split")
            second = copy.deepcopy(c)
            second["id"] = _id()
            second["start"] = round(c["start"] + cut, 3)
            second["in"] = round(c["in"] + cut, 3)
            c["out"] = round(c["in"] + cut, 3)
            c["fade_out"], second["fade_in"] = 0.0, 0.0
            t["clips"].append(second)
            return c, second
        return self._edit(fn)

    def put_over(self, cid: str, src: str, start: float, item: str | None = None) -> dict:
        """Lay a made clip (the talking version of a picture) over part of a clip on the video track: the part it
        covers is cut out, the rest stays. Its own sound is turned right down, since the voice track plays. One undo step."""
        path = Path(src)
        length = float(media.probe(self.app, path)["duration"] or 0) if path.is_file() else 0.0
        if length <= 0:
            raise PlainError("The talking clip isn't there.", "file_missing")

        def fn():
            t, c = self.find(cid)
            if t["kind"] != "video":
                raise PlainError("Only clips on the video track can talk.", "wrong_track")
            a, b = float(start), float(start) + length
            c0, c1 = c["start"], c["start"] + clip_length(c)
            keep = []
            if a - c0 >= 0.2:   # the part before stays
                before = copy.deepcopy(c)
                before.update(id=_id(), out=round(c["in"] + (a - c0), 3), fade_out=0.0)
                keep.append(before)
            if c1 - b >= 0.2:   # and the part after
                after = copy.deepcopy(c)
                after.update(id=_id(), start=round(b, 3), **{"in": round(c["in"] + (b - c0), 3)}, fade_in=0.0)
                keep.append(after)
            t["clips"].remove(c)
            new = {"id": _id(), "src": str(path), "kind": "video", "start": round(a, 3), "in": 0.0, "out": round(length, 3),
                   "source_length": round(length, 3), "fade_in": 0.0, "fade_out": 0.0, "volume_db": -40.0, "item": item}
            t["clips"].extend(keep + [new])
            return new
        return self._edit(fn)

    def remove(self, cid: str) -> None:
        def fn():
            t, c = self.find(cid)
            t["clips"].remove(c)
        self._edit(fn)

    def set(self, cid: str, **fields) -> dict:
        allowed = {"fade_in", "fade_out", "volume_db", "text", "position"}

        def fn():
            _, c = self.find(cid)
            for k, v in fields.items():
                if k in allowed:
                    c[k] = max(0.0, min(float(v), 5.0)) if k in ("fade_in", "fade_out") else (
                        max(-40.0, min(float(v), 12.0)) if k == "volume_db" else str(v)[:300])
            return c
        return self._edit(fn)

    def set_fit(self, fit: str) -> None:
        """How clips of another shape go into the frame: black bars, or filled and cropped evenly."""
        if fit not in ("bars", "fill"):
            raise PlainError("Pick bars or fill.", "bad_fit")

        def fn():
            self.data["fit"] = fit
        self._edit(fn)

    def set_shape(self, shape: str) -> None:
        if shape not in ("landscape", "vertical", "square"):
            raise PlainError("Pick landscape, vertical or square.", "bad_shape")

        def fn():
            self.data["shape"] = shape
            self.data["width"], self.data["height"] = PRESETS[shape]
        self._edit(fn)

    def subtitles_from_text(self, text: str, start: float = 0.0, words_per_second: float = 2.6) -> int:
        """Subtitles from the script: one line per sentence, timed by reading speed."""
        import re
        lines = [s.strip() for s in re.split(r"(?<=[.!?])\s+|\n+", text) if s.strip()]
        tr = self.track("subtitles")

        def fn():
            t = float(start)
            for line in lines:
                d = max(1.2, len(line.split()) / words_per_second)
                tr["clips"].append({"id": _id(), "kind": "text", "text": line[:300], "start": round(t, 3), "in": 0.0,
                                    "out": round(d, 3), "position": "bottom"})
                t += d
            return len(lines)
        return self._edit(fn)

    def subtitles_from_segments(self, segments: list[dict], offset: float = 0.0) -> int:
        tr = self.track("subtitles")

        def fn():
            for s in segments:
                if s.get("text", "").strip() and s["end"] > s["start"]:
                    tr["clips"].append({"id": _id(), "kind": "text", "text": s["text"].strip()[:300],
                                        "start": round(offset + s["start"], 3), "in": 0.0,
                                        "out": round(s["end"] - s["start"], 3), "position": "bottom"})
            return len(segments)
        return self._edit(fn)

    def srt(self) -> str:
        out = []
        for k, c in enumerate(sorted(self.track("subtitles")["clips"], key=lambda c: c["start"]), 1):
            out.append(f"{k}\n{_srt_time(c['start'])} --> {_srt_time(c['start'] + clip_length(c))}\n{c['text']}\n")
        return "\n".join(out)

    def tie(self, ids: list[str]) -> str:
        """These clips move together from now on."""
        tag = _id()

        def fn():
            for cid in ids:
                self.find(cid)[1]["tie"] = tag
            return tag
        return self._edit(fn)

    def untie(self, cid: str) -> None:
        def fn():
            tag = self.find(cid)[1].get("tie")
            for tt in self.data["tracks"]:
                for c in tt["clips"]:
                    if tag and c.get("tie") == tag:
                        c.pop("tie", None)
        self._edit(fn)

    def fade(self, cid: str, kind: str = "short") -> dict:
        """Fades in words: none, short or long ('exact seconds' is under More)."""
        secs = {"none": 0.0, "short": 0.4, "long": 1.2}.get(kind, 0.4)
        return self.set(cid, fade_in=secs, fade_out=secs)

    def camera(self, cid: str, move: str) -> dict:
        """'Move the camera' over a still: in, out, left, right or none (no graphics card needed)."""
        if move not in ("in", "out", "left", "right", "none"):
            raise PlainError("Pick in, out, left or right.", "bad_move")
        t, c = self.find(cid)
        if c["kind"] != "image":
            raise PlainError("Moving the camera works on a still picture.", "not_still")
        return self.set(cid, move="" if move == "none" else move)

    def shorter(self, seconds: float) -> None:
        """Make it about `seconds` long: every clip on the video row keeps its share, sounds end with it."""
        total = self.duration()
        if seconds <= 0 or total <= 0 or seconds >= total:
            raise PlainError("Say a length shorter than the video is now.", "not_shorter")
        k = seconds / total

        def fn():
            v = self.track("video")
            at = 0.0
            for c in sorted(v["clips"], key=lambda c: c["start"]):
                length = max(0.8, clip_length(c) * k)
                c["out"] = round(c["in"] + length, 3)
                c["start"] = round(at, 3)
                at += length
            for tt in self.data["tracks"]:
                if tt["kind"] == "video":
                    continue
                for c in list(tt["clips"]):
                    c["start"] = round(c["start"] * k, 3)
                    if c["start"] >= seconds:
                        tt["clips"].remove(c)
                    elif c["start"] + clip_length(c) > seconds:
                        c["out"] = round(c["in"] + seconds - c["start"], 3)
        self._edit(fn)

    def to_dict(self) -> dict:
        d = {k: v for k, v in self.data.items() if k not in ("undo", "redo")}
        d["can_undo"] = bool(self.data.get("undo"))
        d["can_redo"] = bool(self.data.get("redo"))
        d["undo_label"] = (self.data.get("undo") or [{}])[-1].get("_did") if d["can_undo"] else None
        d["redo_label"] = (self.data.get("redo") or [{}])[-1].get("_did") if d["can_redo"] else None
        d["duration"] = self.duration()
        return d

    # ------------------------------------------------------------ rendering
    def render(self, out: Path, preset: str | None = None, preview: bool = False, burn_subtitles: bool = True,
               progress=None) -> Path:
        return render(self.app, self.data, Path(out), preset, preview, burn_subtitles)


def clip_length(c: dict) -> float:
    return round(float(c["out"]) - float(c["in"]), 3)


def _srt_time(t: float) -> str:
    ms = int(round(t * 1000))
    return f"{ms // 3600000:02d}:{ms // 60000 % 60:02d}:{ms // 1000 % 60:02d},{ms % 1000:03d}"


def _font(size: int):
    for name in ("arialbd.ttf", "arial.ttf", "DejaVuSans-Bold.ttf", "DejaVuSans.ttf", "segoeuib.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default()


def text_card(text: str, width: int, height: int, out: Path, position: str = "bottom", title: bool = False) -> Path:
    """A transparent full-frame picture with the text (white with a dark outline), for overlaying."""
    im = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    size = max(18, int(min(width, height) * (0.075 if title else 0.045)))
    font = _font(size)
    words, lines, line = text.split(), [], ""
    for w in words:
        trial = (line + " " + w).strip()
        if d.textlength(trial, font=font) > width * 0.86 and line:
            lines.append(line)
            line = w
        else:
            line = trial
    if line:
        lines.append(line)
    total = len(lines) * int(size * 1.25)
    y = {"top": int(height * 0.08), "middle": (height - total) // 2}.get(position, height - total - int(height * 0.08))
    for ln in lines:
        x = (width - d.textlength(ln, font=font)) / 2
        d.text((x, y), ln, font=font, fill=(255, 255, 255, 255), stroke_width=max(2, size // 12),
               stroke_fill=(0, 0, 0, 230))
        y += int(size * 1.25)
    im.save(out)
    return out


def render(app, data: dict, out: Path, preset: str | None = None, preview: bool = False,
           burn_subtitles: bool = True) -> Path:
    """The whole timeline as one video with ffmpeg: video track (clips and stills, fades through black, gaps
    in black), clip sound, voices, music that dips under voices, effects, titles and subtitles."""
    shape = data.get("shape", "landscape")
    if preview:
        w, h = PRESETS["preview_vertical" if shape == "vertical" else "preview"]
        if shape == "square":
            w, h = 720, 720
    else:
        w, h = PRESETS.get(preset or shape, (data["width"], data["height"]))
        if preset and preset != shape and preset in ("landscape", "vertical", "square"):
            # saved in another shape: the frame is filled and cropped where you set it (a real check: a TV video saved
            # for phone came out as a small strip between black bars)
            data = {**data, "fit": "fill", "crop_x": data.get("crop_x", 0.5)}
    w, h = w // 2 * 2, h // 2 * 2
    fps = int(data.get("fps", 24))
    # a clip whose thing you deleted is left out at once (its file waits 3 days in Recently deleted, unused)
    gone = {c["item"] for t in data["tracks"] for c in t["clips"] if c.get("item") and not app.library.get(c["item"])}
    data = {**data, "tracks": [{**t, "clips": [c for c in t["clips"] if c.get("item") not in gone]} for t in data["tracks"]]}
    tracks = {t["kind"]: t for t in data["tracks"]}
    total = max([c["start"] + clip_length(c) for t in data["tracks"] for c in t["clips"]], default=0.0)
    if total <= 0:
        raise PlainError("The timeline is empty.", "empty")
    work = out.parent / f".work_{out.stem}"
    work.mkdir(parents=True, exist_ok=True)
    args: list[str] = []
    filters: list[str] = []
    n = 0

    def add_input(*a) -> int:
        nonlocal n
        args.extend(a)
        n += 1
        return n - 1

    # base: black for the whole length, plus a silent bed so the mix always has something
    base = add_input("-f", "lavfi", "-t", f"{total:.3f}", "-i", f"color=c=black:s={w}x{h}:r={fps}")
    silence = add_input("-f", "lavfi", "-t", f"{total:.3f}", "-i", "anullsrc=channel_layout=stereo:sample_rate=48000")
    video_label = f"[{base}:v]"
    audio_labels = [f"[{silence}:a]"]
    for k, c in enumerate(sorted(tracks["video"]["clips"], key=lambda c: c["start"])):
        length = clip_length(c)
        if not Path(c.get("src") or "").is_file():
            continue   # a deleted clip leaves a gap (named on the page), never a failed render
        if c["kind"] == "image":
            idx = add_input("-loop", "1", "-t", f"{length:.3f}", "-i", c["src"])
        else:
            idx = add_input("-ss", f"{c['in']:.3f}", "-t", f"{length:.3f}", "-i", c["src"])
        fades = ""
        if c.get("fade_in"):
            fades += f",fade=t=in:st=0:d={c['fade_in']}"
        if c.get("fade_out"):
            fades += f",fade=t=out:st={max(0.0, length - c['fade_out']):.3f}:d={c['fade_out']}"
        fit = media.fit_filter(w, h, c.get("fit") or data.get("fit") or "bars")
        if (c.get("fit") or data.get("fit")) == "fill" and data.get("crop_x") is not None:   # the crop you moved
            fx = min(max(float(data.get("crop_x", 0.5)), 0.0), 1.0)
            fit = f"scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h}:(iw-{w})*{fx:.3f}:(ih-{h})/2"
        if c["kind"] == "image" and c.get("move"):   # 'Move the camera': a slow zoom or pan over the still
            frames = max(2, int(length * fps))
            z, x, y = {"in": ("1+0.15*on/{f}", "iw/2-(iw/zoom/2)", "ih/2-(ih/zoom/2)"),
                       "out": ("1.15-0.15*on/{f}", "iw/2-(iw/zoom/2)", "ih/2-(ih/zoom/2)"),
                       "left": ("1.15", "(iw-iw/zoom)*(1-on/{f})", "ih/2-(ih/zoom/2)"),
                       "right": ("1.15", "(iw-iw/zoom)*on/{f}", "ih/2-(ih/zoom/2)")}[c["move"]]
            fit = (f"{fit},scale={w * 2}:{h * 2},zoompan=z='{z.format(f=frames)}':x='{x.format(f=frames)}':"
                   f"y='{y.format(f=frames)}':d={frames}:s={w}x{h}:fps={fps}")
        filters.append(f"[{idx}:v]{fit},setsar=1,fps={fps},format=yuv420p{fades},"
                       f"setpts=PTS-STARTPTS+{c['start']:.3f}/TB[v{k}]")
        nxt = f"[vo{k}]"
        filters.append(f"{video_label}[v{k}]overlay=eof_action=pass:enable='between(t,{c['start']:.3f},"
                       f"{c['start'] + length:.3f})'{nxt}")
        video_label = nxt
        if c["kind"] == "video" and media.probe(app, Path(c["src"]))["audio"]:
            audio_labels.append(_audio_chain(filters, idx, c, f"cv{k}", ""))
    voice_spans = [(c["start"], c["start"] + clip_length(c)) for c in tracks["voice"]["clips"]]
    duck = float(app.settings.get("music_duck_db"))
    for kind in ("voice", "music", "effects"):
        for k, c in enumerate(tracks[kind]["clips"]):
            if not Path(c.get("src") or "").is_file():
                continue
            idx = add_input("-ss", f"{c['in']:.3f}", "-t", f"{clip_length(c):.3f}", "-i", c["src"])
            extra = ""
            if kind == "music" and voice_spans:
                extra = "".join(f",volume=enable='between(t,{a:.3f},{b:.3f})':volume={duck}dB" for a, b in voice_spans)
            audio_labels.append(_audio_chain(filters, idx, c, f"{kind[0]}{k}", extra))
    # titles and burned-in subtitles as picture overlays
    overlays = [("titles", c, True) for c in tracks["titles"]["clips"]]
    if burn_subtitles:
        overlays += [("subtitles", c, False) for c in tracks["subtitles"]["clips"]]
    for k, (kind, c, is_title) in enumerate(overlays):
        card = text_card(c["text"], w, h, work / f"text_{k}.png", c.get("position", "bottom"), is_title)
        idx = add_input("-loop", "1", "-t", f"{total:.3f}", "-i", str(card))
        nxt = f"[to{k}]"
        filters.append(f"{video_label}[{idx}:v]overlay=0:0:enable='between(t,{c['start']:.3f},"
                       f"{c['start'] + clip_length(c):.3f})'{nxt}")
        video_label = nxt
    even = "" if preview else ",loudnorm=I=-16:TP=-1.5:LRA=11"   # even loudness on the saved video
    filters.append(f"{''.join(audio_labels)}amix=inputs={len(audio_labels)}:normalize=0:dropout_transition=0,"
                   f"atrim=0:{total:.3f}{even}[aout]")
    filters.append(f"{video_label}trim=0:{total:.3f},setpts=PTS-STARTPTS,format=yuv420p[vout]")
    graph_file = work / "filter.txt"
    graph_file.write_text(";\n".join(filters), encoding="utf-8")
    enc = (["-c:v", "libx264", "-preset", "ultrafast", "-crf", "32"] if preview
           else ["-c:v", "libx264", "-preset", "veryfast", "-crf", "18"])
    media.run_ffmpeg(app, [*args, *media.filter_script_args(app, graph_file), "-map", "[vout]", "-map", "[aout]",
                           *enc, "-c:a", "aac", "-b:a", "192k", "-r", str(fps), "-movflags", "+faststart",
                           "-t", f"{total:.3f}", str(out)], timeout=6 * 3600)
    import shutil
    shutil.rmtree(work, ignore_errors=True)
    return out


def _audio_chain(filters: list[str], idx: int, c: dict, label: str, extra: str) -> str:
    vol = f",volume={c.get('volume_db', 0.0)}dB" if c.get("volume_db") else ""
    fades = ""
    length = clip_length(c)
    if c.get("fade_in"):
        fades += f",afade=t=in:st=0:d={c['fade_in']}"
    if c.get("fade_out"):
        fades += f",afade=t=out:st={max(0.0, length - c['fade_out']):.3f}:d={c['fade_out']}"
    delay = int(round(c["start"] * 1000))
    filters.append(f"[{idx}:a]aformat=sample_rates=48000:channel_layouts=stereo{vol}{fades},"
                   f"adelay={delay}|{delay}{extra}[{label}]")
    return f"[{label}]"
