"""Storyboards: a chapter becomes panels (shot, place, light, who stands where, action, dialogue).

The number of panels follows the range you set for panels per chapter. A long chapter is storyboarded
part by part (at its scene breaks, or every ~1,800 words), each part getting its share of the panels, so
Gemma never has to write sixty panels in one answer. Named people who turn up in two or more panels
without a character card get one, so they look the same every time (as in Manhwa Studio 1.0).
"""
from __future__ import annotations

import re
import time

from ..engine.watchdog import PlainError
from . import prompts as P
from .panels import normalise_panels
from .store import StoryStore, find_character

PART_WORDS = 1800


def chapter_body(text: str) -> str:
    return re.sub(r"^#[^\n]*\n+", "", text or "", count=1).strip()


def split_parts(body: str, part_words: int = PART_WORDS) -> list[str]:
    """Parts at scene breaks ("* * *"), with very long scenes cut further at paragraph ends."""
    scenes = [s.strip() for s in re.split(r"\n\s*(?:\*\s*\*\s*\*|#{3,}|~{3,})\s*\n", body) if s.strip()]
    parts: list[str] = []
    cur, n = [], 0
    for scene in scenes:
        for para in re.split(r"\n\s*\n", scene):
            w = len(para.split())
            if cur and n + w > part_words:
                parts.append("\n\n".join(cur))
                cur, n = [], 0
            cur.append(para)
            n += w
        if n >= part_words * 0.6:  # a scene break is a good place to end a part
            parts.append("\n\n".join(cur))
            cur, n = [], 0
    if cur:
        if parts and n < part_words * 0.25:
            parts[-1] += "\n\n" + "\n\n".join(cur)
        else:
            parts.append("\n\n".join(cur))
    return parts or [body]


def share(lo: int, hi: int, part_words: list[int]) -> list[tuple[int, int]]:
    total = max(sum(part_words), 1)
    out = []
    for w in part_words:
        f = w / total
        a, b = max(2, round(lo * f)), max(3, round(hi * f))
        out.append((a, max(a, b)))
    return out


def make_storyboard(store: StoryStore, gemma, n: int, panels_range: list[int], progress=None, log=None) -> dict:
    progress = progress or (lambda *a, **k: None)
    ch = store.chapter(n)
    text = chapter_body(store.chapter_text(n))
    if not ch or not text:
        raise PlainError(f"Chapter {n} hasn't been written or imported yet.", "no_chapter")
    s = store.story()
    lo, hi = panels_range
    parts = split_parts(text)
    ranges = share(lo, hi, [len(p.split()) for p in parts])
    cast = sorted(store.cast(), key=lambda c: (c.get("origin") not in ("you", "user"), -(c.get("last_seen") or 0)))[:30]
    panels: list[dict] = []
    for i, (part, (a, b)) in enumerate(zip(parts, ranges)):
        progress(f"Chapter {n}", f"storyboard part {i + 1} of {len(parts)}", i / len(parts))
        data = gemma.json(P.script_messages(s, cast, n, ch.get("title", ""), part, a, b, i + 1, len(parts)),
                          P.SCRIPT_SCHEMA, 0.5, 9000)
        panels += normalise_panels(data.get("panels", []) or [], store.cast())
    if not panels:
        raise PlainError(f"Gemma returned an empty storyboard for chapter {n}. Press Retry.", "empty_storyboard")
    for k, panel in enumerate(panels):
        panel["id"] = f"p{k + 1:02d}"
    sb = {"chapter": n, "title": ch.get("title", ""), "panels": panels, "made": time.time(), "range": [lo, hi],
          "parts": len(parts)}
    store.save_storyboard(n, sb)
    if log:
        log.write("storyboard_made", n=n, panels=len(panels), parts=len(parts))
    return sb


def add_missing_characters(store: StoryStore, n: int, people=None) -> list[str]:
    """Named people in 2+ panels with no card ("Captain Han") get one; groups and extras don't. people(names): the
    names that are one particular person (Gemma reads them, story/reader.py)."""
    cast = store.cast()
    seen: dict[str, int] = {}
    for pn in (store.storyboard(n) or {}).get("panels", []):
        for name in pn.get("characters", []):
            name = (name or "").strip()
            if not name or find_character(cast, name):
                continue
            if "(" in name or not name[0].isupper():
                continue
            seen[name] = seen.get(name, 0) + 1
    if people is not None:
        keep = people([x for x, c in seen.items() if c >= 2])
        seen = {x: c for x, c in seen.items() if x in keep}
    added = []
    for name, count in seen.items():
        if count >= 2:
            store.upsert_character({"name": name, "description": "Appears in the story; give them a distinct look.",
                                    "origin": "story", "first_chapter": n, "last_seen": n, "match_name": False})
            added.append(name)
    return added
