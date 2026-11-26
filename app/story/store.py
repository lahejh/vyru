"""A story's files, inside its project folder (projects\\<random name>\\story\\):

  story.json        premise, language, writing rules, story guide, chapter and panel lengths
  cast.json         the characters: role, personality, look, face, current state, confirmed or not
  memory.json       chapter summaries, condensed arcs, open plot threads, the planned beats
  chapters\\NNNN.json / NNNN.md   each chapter's plan and progress, and its text
  storyboards\\NNNN.json          each chapter's panels: shot, action, dialogue, drawn versions
  snapshots\\after_NNNN.json      memory and cast after each chapter, to rewind to
  imports\\         novels you imported, as you gave them

Nothing here is ever written to the technical log; logs keep counts and numbers only.
"""
from __future__ import annotations

import json
import os
import re
import secrets
import shutil
import tempfile
import threading
from pathlib import Path

LENGTH_PRESETS = {
    "chapter_words": {"short": [1500, 2500], "normal": [2500, 3500], "long": [4000, 6000]},
    "panels": {"short": [25, 40], "normal": [40, 60], "long": [60, 80]},
}
DEFAULT_STORY = {
    "premise": "", "language": "English", "writing_rules": "", "target_chapters": 0, "style": "", "negative": "",
    "guide": {"world": "", "power_system": "", "tone": "", "rules": ""},
    "lengths": {"chapter_words": [2500, 3500], "panels": [40, 60]},
    "look": {}, "look_test": {}, "panel_model": "", "places": {},   # the series' locked look (model, style panels) and its test
    "plan": {}, "rules_off": [], "stop_after_chapter": False,   # The plan (point of view, tense, hooks, answers); rule switches
    "mode": "prose", "how": "",   # prose, or a "Webtoon only" script; how you chose to write (the new-book steps)
}


def empty_memory() -> dict:
    return {"summaries": {}, "arcs": [], "threads": [], "next_thread": 1,
            "outline": {"arc_title": "", "arc_goal": "", "beats": {}}, "timeline": {}, "knows": []}


def norm(s: str) -> str:
    return re.sub(r"[\s\-_'.]+", "", (s or "").lower())


def find_character(cast: list[dict], name: str) -> dict | None:
    """Match a name Gemma wrote to a character: full name, alias, or one unambiguous part of the name
    ("Tae-hyun" or "Kang" for "Kang Tae-hyun", "Captain Han" for "Han"). Ambiguous parts match nobody."""
    key = norm(name)
    if not key or key in ("unnamed", "unknown", "none", "extra"):
        return None

    def names(c):
        return [c["name"]] + [a.strip() for a in (c.get("aliases") or "").split(",") if a.strip()]
    for c in cast:
        if any(key == norm(n) for n in names(c)):
            return c

    def parts(c):
        return {norm(w) for n in names(c) for w in n.split() if len(norm(w)) >= 2}
    hits = [c for c in cast if key in parts(c)]
    if len(hits) == 1:
        return hits[0]
    words = {norm(w) for w in (name or "").split() if len(norm(w)) >= 2}
    hits = [c for c in cast if words & parts(c)]
    return hits[0] if len(hits) == 1 else None


def parse_range(value, fallback: list[int]) -> list[int]:
    """'40-60', '40 to 60', [40, 60], 50 -> [low, high]."""
    if isinstance(value, (list, tuple)) and len(value) == 2:
        lo, hi = int(value[0]), int(value[1])
    elif isinstance(value, (int, float)) and not isinstance(value, bool):
        lo = hi = int(value)
    else:
        nums = [int(n) for n in re.findall(r"\d+", str(value or ""))]
        if not nums:
            return list(fallback)
        lo, hi = (nums[0], nums[1]) if len(nums) > 1 else (nums[0], nums[0])
    lo, hi = sorted((max(1, lo), max(1, hi)))
    return [lo, hi]


class StoryStore:
    _locks: dict[str, threading.RLock] = {}

    def __init__(self, folder: Path):
        self.root = Path(folder)
        self.lock = StoryStore._locks.setdefault(str(self.root), threading.RLock())

    # ------------------------------------------------------------ plain files
    def path(self, *parts) -> Path:
        return self.root.joinpath(*parts)

    def read_json(self, rel, default=None):
        p = self.path(rel) if isinstance(rel, str) else rel
        try:
            return json.loads(p.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return default

    def write_json(self, rel, data) -> None:
        p = self.path(rel) if isinstance(rel, str) else rel
        p.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=p.parent, prefix=".tmp-")
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=1)
        os.replace(tmp, p)

    def read_text(self, rel) -> str:
        try:
            return self.path(rel).read_text(encoding="utf-8")
        except OSError:
            return ""

    def write_text(self, rel, text: str) -> None:
        p = self.path(rel)
        p.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=p.parent, prefix=".tmp-")
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(text)
        os.replace(tmp, p)

    # ------------------------------------------------------------ story settings
    def story(self) -> dict:
        s = self.read_json("story.json", {}) or {}
        out = json.loads(json.dumps(DEFAULT_STORY))
        for k, v in s.items():
            if k in ("guide", "lengths") and isinstance(v, dict):
                out[k].update(v)
            else:
                out[k] = v
        return out

    def update_story(self, changes: dict) -> dict:
        with self.lock:
            s = self.story()
            for k, v in changes.items():
                if k == "lengths":
                    for lk, lv in (v or {}).items():
                        if lk in LENGTH_PRESETS:
                            preset = LENGTH_PRESETS[lk].get(lv) if isinstance(lv, str) else None
                            s["lengths"][lk] = preset or parse_range(lv, s["lengths"][lk])
                elif k == "guide":
                    s["guide"].update({gk: str(gv) for gk, gv in (v or {}).items() if gk in s["guide"]})
                elif k in DEFAULT_STORY:
                    s[k] = v
            self.write_json("story.json", s)
            return s

    def lengths(self) -> dict:
        return self.story()["lengths"]

    # ------------------------------------------------------------ cast
    def cast(self) -> list[dict]:
        return self.read_json("cast.json", []) or []

    def save_cast(self, cast: list[dict]) -> None:
        self.write_json("cast.json", cast)

    def upsert_character(self, fields: dict) -> dict:
        with self.lock:
            cast = self.cast()
            c = next((x for x in cast if x["id"] == fields.get("id")), None) if fields.get("id") else None
            if c is None and fields.get("name"):
                c = find_character(cast, fields["name"]) if fields.get("match_name", True) else None
            if c is None:
                c = {"id": "c" + secrets.token_hex(4), "name": fields.get("name", "").strip(), "aliases": "", "role": "",
                     "description": "", "personality": "", "appearance": "", "face": "", "state": "",
                     "origin": "you", "confirmed": True, "first_chapter": 0, "last_seen": 0, "library_id": ""}
                cast.append(c)
            for k, v in fields.items():
                if k not in ("id", "match_name"):
                    c[k] = v
            self.save_cast(cast)
            return c

    def remove_character(self, cid: str) -> None:
        with self.lock:
            self.save_cast([c for c in self.cast() if c["id"] != cid])

    def merge_characters(self, keep_id: str, other_id: str) -> None:
        """The same person under two names (found during import): keep one, the other name becomes an alias."""
        with self.lock:
            cast = self.cast()
            keep = next(c for c in cast if c["id"] == keep_id)
            other = next(c for c in cast if c["id"] == other_id)
            aliases = [a.strip() for a in (keep.get("aliases") or "").split(",") if a.strip()]
            aliases += [other["name"]] + [a.strip() for a in (other.get("aliases") or "").split(",") if a.strip()]
            keep["aliases"] = ", ".join(dict.fromkeys(a for a in aliases if a and a != keep["name"]))
            for k in ("personality", "appearance", "face", "state", "role"):
                if not keep.get(k) and other.get(k):
                    keep[k] = other[k]
            keep["first_chapter"] = min(x for x in (keep.get("first_chapter"), other.get("first_chapter")) if x) \
                if (keep.get("first_chapter") or other.get("first_chapter")) else 0
            keep["last_seen"] = max(keep.get("last_seen") or 0, other.get("last_seen") or 0)
            self.save_cast([c for c in cast if c["id"] != other_id])

    # ------------------------------------------------------------ memory
    def memory(self) -> dict:
        m = self.read_json("memory.json", None) or empty_memory()
        for k, v in empty_memory().items():
            m.setdefault(k, v)
        return m

    def save_memory(self, mem: dict) -> None:
        self.write_json("memory.json", mem)

    def update_memory(self, fn) -> dict:
        with self.lock:
            mem = fn(self.memory())
            self.save_memory(mem)
            return mem

    def snapshot(self, after: int) -> None:
        self.write_json(f"snapshots/after_{int(after):04d}.json", {"memory": self.memory(), "cast": self.cast()})

    def rewind(self, after: int) -> None:
        """Back to how the story stood after chapter `after`. The later chapters, their storyboards and panels go to
        Recently deleted for 3 days (with the story notes as they were), so a rewind can be undone."""
        snap = self.read_json(f"snapshots/after_{int(after):04d}.json")
        if snap is None:
            raise KeyError("There's no saved story memory for that point.")
        import time as _time
        with self.lock:
            later = [n for n in self.chapter_numbers() if n > after]
            batch = None
            if later:
                batch = self.path("deleted", f"{int(_time.time() * 1000)}")
                batch.mkdir(parents=True, exist_ok=True)
                (batch / "removed.json").write_text(json.dumps({"at": _time.time(), "after": int(after), "chapters": later,
                                                                "memory": self.memory(), "cast": self.cast()}),
                                                    encoding="utf-8")
            for n in later:
                for rel in (f"chapters/{n:04d}.json", f"chapters/{n:04d}.md", f"storyboards/{n:04d}.json",
                            f"snapshots/after_{n:04d}.json"):
                    src = self.path(rel)
                    if src.exists():
                        dest = batch / rel
                        dest.parent.mkdir(parents=True, exist_ok=True)
                        shutil.move(str(src), str(dest))
                panels = self.path("panels", f"{n:04d}")
                if panels.is_dir():
                    dest = batch / "panels" / f"{n:04d}"
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    shutil.move(str(panels), str(dest))
            self.save_memory(snap["memory"])
            self.save_cast(snap["cast"])

    def restore_removed(self, batch: str) -> bool:
        """Undo a rewind from Recently deleted: the chapters and the story notes come back as they were."""
        src = self.path("deleted", "".join(c for c in str(batch) if c.isalnum()))
        meta = src / "removed.json"
        if not meta.is_file():
            return False
        m = json.loads(meta.read_text(encoding="utf-8"))
        with self.lock:
            if any(n in self.chapter_numbers() for n in m.get("chapters") or []):
                raise ValueError("Newer chapters with those numbers were written since; they would be replaced.")
            for f in src.rglob("*"):
                if f.is_file() and f.name != "removed.json":
                    dest = self.path(*f.relative_to(src).parts)
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    shutil.move(str(f), str(dest))
            self.save_memory(m["memory"])
            self.save_cast(m["cast"])
            shutil.rmtree(src, ignore_errors=True)
        return True

    def forget_removed(self, batch: str) -> bool:
        src = self.path("deleted", "".join(c for c in str(batch) if c.isalnum()))
        if not src.is_dir():
            return False
        shutil.rmtree(src, ignore_errors=True)
        return True

    # ------------------------------------------------------------ chapters
    def chapter_numbers(self) -> list[int]:
        d = self.path("chapters")
        if not d.is_dir():
            return []
        return sorted(int(p.stem) for p in d.glob("*.json") if p.stem.isdigit())

    def chapter(self, n: int) -> dict | None:
        return self.read_json(f"chapters/{int(n):04d}.json")

    def save_chapter(self, n: int, ch: dict) -> None:
        self.write_json(f"chapters/{int(n):04d}.json", ch)

    def chapter_text(self, n: int) -> str:
        return self.read_text(f"chapters/{int(n):04d}.md")

    def save_chapter_text(self, n: int, text: str) -> None:
        self.write_text(f"chapters/{int(n):04d}.md", text)

    # ------------------------------------------------------------ storyboards
    def storyboard(self, n: int) -> dict | None:
        return self.read_json(f"storyboards/{int(n):04d}.json")

    def save_storyboard(self, n: int, sb: dict) -> None:
        self.write_json(f"storyboards/{int(n):04d}.json", sb)

    def update_storyboard(self, n: int, fn) -> dict:
        with self.lock:
            sb = fn(self.storyboard(n))
            self.save_storyboard(n, sb)
            return sb

    # ------------------------------------------------------------ overview (no story text)
    def status(self, n: int) -> dict:
        ch = self.chapter(n) or {}
        sb = self.storyboard(n) or {}
        panels = sb.get("panels", [])
        drawn = [p for p in panels if p.get("versions")]
        return {"number": n, "title": ch.get("title", ""), "source": ch.get("source", "written"),
                "words": ch.get("words", 0), "written": bool(ch.get("written")),
                "scenes_done": len([s for s in ch.get("scenes_text", []) if s]),
                "scenes_total": len((ch.get("plan") or {}).get("scenes", [])),
                "memory": bool(ch.get("memory_done")), "panels": len(panels), "drawn": len(drawn),
                "flagged": sum(1 for p in drawn if (p["versions"][p.get("chosen", 0)].get("story") or {}).get("ok") is False),
                "exported": bool(sb.get("exported"))}
