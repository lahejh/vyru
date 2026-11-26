"""Look tests (asked for 22 Nov 2026, from your earlier manhwa pipeline).

The same six moments are drawn twice (seeds 41 and 42) by each model that could draw them; you compare the sheets
by eye and pick one. For a series the pick is locked to the series (its panels then always use it, with up to four
of the test pictures you like as its style references); the realistic look test sets the model Vyru uses for
realistic pictures until you change it.
"""
from __future__ import annotations

import time
from pathlib import Path

from PIL import Image, ImageDraw

SEEDS = (41, 42)
SERIES_SCENES = [   # (name, shot, action, people)
    ("Close-up", "close-up", "{a} looks just past the viewer, jaw set, calm and determined.", 1),
    ("Two people talking", "medium", "{a} and {b} talk face to face.", 2),
    ("Action", "full body", "{a} leaps forward in the middle of a fast move, clothes flying.", 1),
    ("Empty place", "wide", "The place on its own, nobody there.", 0),
    ("Strong coloured light", "medium", "{a} stands in strong magenta and blue neon light, deep shadows.", 1),
    ("Comic beat", "medium", "{a} jumps back in comic surprise, eyes wide, a sweat drop on the forehead.", 1),
]
REALISTIC_SCENES = [   # made-up people and places only
    ("Portrait", "a made-up woman in her thirties, head and shoulders, soft window light, plain grey wall"),
    ("Two people talking", "two made-up friends talking at a small cafe table, medium shot, afternoon light"),
    ("Action", "a made-up cyclist racing down a wet city street, motion, low angle"),
    ("Empty place", "an empty made-up kitchen in the morning, wooden counters, plants on the sill, nobody there"),
    ("Strong coloured light", "a made-up man under red and teal neon signs at night, rain, reflections"),
    ("Object", "a made-up ceramic coffee mug on a walnut desk, product photo, soft shadow"),
]


def candidates(app, job: str, style: str) -> list[str]:
    from .modelcards import candidates as cands
    from .modeldraw import DRAWABLE
    return [c for c in cands(app, job, style) if c in DRAWABLE]


def _sheet(rows: list[tuple[str, list[str]]], out: Path, title: str, thumb: int = 320) -> Path:
    from .story.engine import _font
    f = _font(20)
    sheet = Image.new("RGB", (220 + 2 * (thumb + 12), 50 + len(rows) * (thumb + 14)), (245, 245, 245))
    d = ImageDraw.Draw(sheet)
    d.text((10, 12), title, fill=(10, 10, 10), font=f)
    for r, (label, files) in enumerate(rows):
        y = 50 + r * (thumb + 14)
        d.text((10, y + thumb // 2 - 10), label, fill=(20, 20, 20), font=f)
        for c, file in enumerate(files):
            try:
                with Image.open(file) as im:
                    im.thumbnail((thumb, thumb))
                    sheet.paste(im, (220 + c * (thumb + 12) + (thumb - im.width) // 2, y + (thumb - im.height) // 2))
            except OSError:
                pass
    out.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out, quality=85)
    return out


def run(ctx, out_dir: Path, models: list[str], scenes: list[dict], seeds=SEEDS) -> list[dict]:
    """scenes: [{"name", "sentences", "tags", "negative", "size"}]. Every model draws every scene with each seed;
    a model that is a chain runs as one (layout, then repaint)."""
    import shutil
    from . import modeldraw
    from .modelcards import name_of
    results = []
    for model in models:
        rows, files = [], {}
        for sc in scenes:
            got_files = []
            for seed in seeds:
                ctx.safe_point()
                got, recipe = modeldraw.draw(ctx, model, sentences=sc["sentences"], tags=sc.get("tags"),
                                             negative=sc.get("negative", ""), size=sc.get("size", (1024, 1024)), seed=seed,
                                             refs=sc.get("refs", ()))
                target = out_dir / model / f"{sc['name'].lower().replace(' ', '-')}-s{seed}.png"
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.move(got[0], target)
                got_files.append(str(target))
                ctx.progress(None)
            rows.append((sc["name"], got_files))
            files[sc["name"]] = got_files
        sheet = _sheet(rows, out_dir / f"{model}-sheet.jpg", name_of(model))
        results.append({"id": model, "name": name_of(model), "sheet": str(sheet), "files": files})
        ctx.app.comfy.free()   # the next model loads on a free card
    return results


def series_scenes(store, style: str) -> list[dict]:
    """The six moments with the series' own first two characters and first place."""
    from . import prompts
    from .story.panels import cast_for, panel_prompt
    from .story.tags import anima_sentences, panel_tags
    cast = store.cast()
    names = [c["name"] for c in cast[:2]] or ["Unnamed person"]
    a, b = names[0], names[1] if len(names) > 1 else names[0]
    sb_place = ""
    for n in range(1, 4):
        sb = store.storyboard(n)
        if sb and sb.get("panels"):
            sb_place = next((p.get("setting") for p in sb["panels"] if p.get("setting")), "")
            break
    # a place from the chapters, never the book's description: the premise put story events into the test
    # pictures (26 Nov 2026)
    if not sb_place:
        for n in store.chapter_numbers()[:3]:
            scenes = ((store.chapter(n) or {}).get("plan") or {}).get("scenes") or []
            sb_place = next((str(sc.get("location")) for sc in scenes if isinstance(sc, dict) and sc.get("location")), "")
            if sb_place:
                break
    place = (sb_place or "a quiet town street")[:120]
    out = []
    for name, shot, action, people in SERIES_SCENES:
        chars = [a] if people == 1 else ([a, b] if people == 2 else [])
        placement = {a: {"position": "left", "facing": "right"}, b: {"position": "right", "facing": "left"}} if people == 2 \
            else {a: {"position": "center", "facing": "viewer" if shot == "close-up" else "right"}}
        panel = {"shot": shot, "action": action.format(a=a, b=b), "setting": place, "characters": chars,
                 "placement": {k: v for k, v in placement.items() if k in chars},
                 "lighting": "strong magenta and blue neon" if "neon" in action else ""}
        cards = [c for c in cast if c["name"] in chars]
        sentences = anima_sentences(panel_prompt(prompts.style_words(style), panel, cast_for(cast, panel)), cards, panel)
        tags, negative = panel_tags(panel, cards, (store.story().get("look") or {}).get("style_tags", ""))
        out.append({"name": name, "sentences": sentences, "tags": tags, "negative": negative,
                    "size": (832, 1216) if shot in ("full body",) else (1216, 832) if shot == "wide" else (1024, 1024)})
    return out


def realistic_scenes() -> list[dict]:
    from . import prompts
    return [{"name": name, "sentences": prompts.scene_prompt(words, "realistic", None, False), "negative":
             prompts.negative("", None, False), "size": (1024, 1024)} for name, words in REALISTIC_SCENES]


def lock_series_look(store, model: str, style_refs: list[str] | None = None, style: float = 1.0) -> dict:
    look = {"engine": model, "locked": True, "style_refs": [str(p) for p in (style_refs or [])][:4], "style": style,
            "locked_at": time.strftime("%Y-%m-%d %H:%M")}
    store.update_story({"look": look})
    return look
