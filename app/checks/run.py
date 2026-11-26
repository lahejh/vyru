"""Running the quality checks on one picture, in a fixed order, cheapest first:
blur, stray text, people and object count, prompt match, character match.
(Gemma's story-side check comes after these and is built with Writing.)

Each check answers passed, failed (with a plain reason) or skipped (with why:
nothing to compare with, a model not installed yet, or a picture too small to
measure). A skipped check never fails a picture.
"""
from __future__ import annotations

import difflib
import re
import time
from pathlib import Path
from dataclasses import dataclass, field

import numpy as np

from . import measures as m
from .marks import Marks, family
from .models import ModelMissing

CHECK_ORDER = ("blur", "stray_text", "count", "prompt_match", "character_match", "layout_kept", "seam", "repeats",
               "object_face")
LATER = ("story",)
QUOTED = re.compile(r"[\"“”«»](.+?)[\"“”«»]")


@dataclass
class Request:
    """What was asked for, in the words that matter to the checks (never written to logs)."""
    subject: str = ""
    style: str | None = None
    people: int | None = None
    objects: dict = field(default_factory=dict)          # {"cat": 2}
    characters: list = field(default_factory=list)       # [{"name": "Mira", "references": [paths]}]
    allowed_text: list = field(default_factory=list)     # words you asked to appear in the picture
    text_areas: list = field(default_factory=list)       # boxes where letters are fine (speech bubbles)
    checks: list | None = None                           # None = every check that applies
    kind: str | None = None                              # "panel" for webtoon panels (their own marks)
    source: str | None = None                            # the picture an edit started from (layout check)
    keep_box: tuple | None = None                        # where the original sits in an extended picture (0-1)
    things: list = field(default_factory=list)           # the things the picture's own words name (repeat check)

    @classmethod
    def from_params(cls, params: dict) -> "Request":
        subject = str(params.get("prompt") or params.get("scene") or "")
        allowed = [w.strip() for w in QUOTED.findall(subject) if w.strip()] + list(params.get("allowed_text") or [])
        chars = [c for c in (params.get("characters") or []) if isinstance(c, dict) and c.get("references")]
        people = params.get("people")
        return cls(subject=subject, style=params.get("style") or None,
                   people=int(people) if isinstance(people, (int, float)) and not isinstance(people, bool) else None,
                   objects=dict(params.get("objects") or {}), characters=chars, allowed_text=allowed,
                   text_areas=list(params.get("text_areas") or []),
                   checks=list(params["checks"]) if isinstance(params.get("checks"), list) else None)


def _result(check, ok, why="", **extra) -> dict:
    return {"check": check, "ok": ok, "why": why, **extra}


def _skip(check, why) -> dict:
    return _result(check, None, why)


# ---------------------------------------------------------------- the checks

def check_blur(img, req, store, mark) -> dict:
    score = m.blur_effect(img)
    ok = score <= mark["max_blur"]
    return _result("blur", ok, "" if ok else f"Looks blurry (blur {score:.2f}, allowed up to {mark['max_blur']:.2f})",
                   score=round(score, 3), mark=mark["max_blur"])


def _inside(box, areas) -> bool:
    x0, y0, x1, y1 = box
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    return any(a[0] <= cx <= a[2] and a[1] <= cy <= a[3] for a in areas)


def _allowed(text: str, allowed: list[str]) -> bool:
    t = re.sub(r"\s+", "", text.lower())
    for w in allowed:
        w = re.sub(r"\s+", "", w.lower())
        if w and (w in t or t in w or difflib.SequenceMatcher(None, t, w).ratio() >= 0.6):
            return True
    return False


def stray_letters(found: list[dict], size: tuple[int, int], mark: dict, allowed=(), areas=()) -> list[dict]:
    """The boxes that count as letters where none should be."""
    side = min(size)
    out = []
    for f in found:
        x0, y0, x1, y1 = f["box"]
        w, h = max(x1 - x0, 1), max(y1 - y0, 1)
        short, ratio = min(w, h) / side, max(w, h) / min(w, h)
        letters = len(m.LETTER.findall(f["text"]))
        if not (mark["min_side"] <= short <= mark["max_side"]) or letters == 0:
            continue
        is_line = ratio >= mark["line_ratio"] and f["score"] >= mark["line_score"]
        is_word = letters >= mark["word_letters"] and f["score"] >= mark["word_score"]
        if not (is_line or is_word):
            continue
        if (allowed and _allowed(f["text"], list(allowed))) or (areas and _inside(f["box"], areas)):
            continue
        out.append(f)
    return out


def on_asked_things(stray: list[dict], img, req, store, mark) -> list[dict]:
    """Letters on a thing your words asked for (a sign, a book, a poster, a shop front: whatever the words
    name, no list) are part of that thing, not stray: the things are found by their words (Grounding DINO)."""
    things = req.things or things_in(req.subject)
    if not stray or not things or not store.has("things"):
        return stray
    try:
        found = m.find_things(img, things, store, box_threshold=mark.get("thing_score", 0.3))
    except (ModelMissing, ImportError, OSError):
        return stray
    boxes = [f["box"] for f in found]
    return [s for s in stray if not _inside(s["box"], boxes)]


def check_stray_text(img, req, store, mark) -> dict:
    if not store.has_ocr():
        return _skip("stray_text", "The text reader (RapidOCR) isn't installed yet.")
    stray = stray_letters(m.read_text(img, store), img.size, mark, req.allowed_text, req.text_areas)
    stray = on_asked_things(stray, img, req, store, mark)
    ok = not stray
    n = len(stray)
    return _result("stray_text", ok, "" if ok else f"Letters found where none should be ({n} place{'s' * (n != 1)})",
                   score=n, mark=0, found=[{"box": s["box"], "score": s["score"]} for s in stray])


def _tall_enough(boxes, height, min_height):
    return [b for b in boxes if (b["box"][3] - b["box"][1]) / height >= min_height]


def singular(word: str) -> str:
    """'dragons' -> 'dragon', 'boxes' -> 'box', 'puppies' -> 'puppy' (English plural endings, not a list of things)."""
    w = word.strip().lower()
    if re.search(r"[^aeiou]ies$", w):
        return w[:-3] + "y"
    if re.search(r"(s|x|z|ch|sh)es$", w):
        return w[:-2]
    if w.endswith("s") and not w.endswith("ss"):
        return w[:-1]
    return w


def is_busy(words: str, store, mark) -> bool:
    """Do the words ask for a place with other people around (a platform at rush hour, a market, a cafeteria)?
    Measured from what the words mean, not from a list of words."""
    if not (words or "").strip() or not store.has("prompt_text"):
        return False
    try:
        key = ("busy", words)
        if key not in store.cache:
            store.cache[key] = m.busy_score(words, store)
        return store.cache[key] >= mark.get("min_busy", 0.04)
    except (ModelMissing, ImportError, OSError):
        return False


def check_count(img, req, store, mark) -> dict:
    if req.people is None and not req.objects:
        return _skip("count", "No number of people or things was asked for.")
    fam = family(req.style)
    have_objects, have_drawn = store.has("objects"), store.has("person")
    if not have_objects and not have_drawn:
        return _skip("count", "The people and object detectors aren't installed yet.")
    detected = m.objects(img, store, mark["object_score"]) if have_objects else []
    problems, counted = [], {}
    if req.people is not None:
        coco = _tall_enough([d for d in detected if d["label"] == "person" and d["score"] >= mark["person_score"]],
                            img.height, mark["min_height"])
        n = len(coco)
        if fam != "realistic" and have_drawn:
            drawn = _tall_enough(m.people_drawn(img, store, mark["drawn_score"]), img.height, mark["min_height"])
            n = max(n, len(drawn))
        elif not have_objects:
            return _skip("count", "The people detector for realistic pictures isn't installed yet.")
        counted["people"] = n
        crowd = is_busy(req.subject, store, mark)   # a busy place: background people are wanted, the number is the main people
        if (n > req.people and not crowd) or (n < req.people and mark["fail_too_few"]):
            problems.append(f"{n} {'person' if n == 1 else 'people'} found, {req.people} asked for")
        if crowd:
            counted["crowd"] = True
    unknown = []
    for word, want in req.objects.items():
        label = m.coco_label(word)
        if label and have_objects:
            n = len([d for d in detected if d["label"] == label])
        elif store.has("things"):
            # any other kind of thing, found by its words (Grounding DINO): dragons, lanterns, umbrellas…
            try:
                n = len(m.find_things(img, [singular(word)], store, box_threshold=mark.get("thing_score", 0.35)))
            except (ModelMissing, ImportError, OSError):
                unknown.append(word)
                continue
        else:
            unknown.append(word)
            continue
        counted[word] = n
        if n != int(want):
            problems.append(f"{n} {word} found, {want} asked for")
    ok = not problems
    note = f" (can't count {', '.join(unknown)} yet)" if unknown else ""
    return _result("count", ok, ("; ".join(problems) + note) if problems else note.strip(" ()"),
                   score=counted, mark={"people": req.people, **req.objects})


def check_prompt_match(img, req, store, mark) -> dict:
    if not req.subject.strip():
        return _skip("prompt_match", "There were no words to compare with.")
    key = ("text", req.subject)
    if key not in store.cache:
        store.cache[key] = m.text_vectors([req.subject], store)[0]
    sim = float(store.cache[key] @ m.image_vector(img, store))
    ok = sim >= mark["min_similarity"]
    return _result("prompt_match", ok, "" if ok else
                   f"Doesn't look enough like what was asked (match {sim:.3f}, needs {mark['min_similarity']:.2f})",
                   score=round(sim, 3), mark=mark["min_similarity"])


def _big_faces(found: list[dict], min_px: int) -> list[dict]:
    return [f for f in found if min(f["box"][2] - f["box"][0], f["box"][3] - f["box"][1]) >= min_px]


def _reference_faces(path, store, min_px: int) -> list:
    key = ("face", str(path), min_px)
    if key not in store.cache:
        ref = m.load_rgb(path)
        found = m.faces(ref, store)
        big = _big_faces(found, min_px) or sorted(found, key=lambda f: f["box"][2] - f["box"][0])[-1:]
        store.cache[key] = [m.face_vector(ref, f["kps"], store) for f in big]
    return store.cache[key]


def _people_crops(img, store) -> list:
    boxes = m.people_drawn(img, store, 0.327) if store.has("person") else []
    if not boxes and store.has("objects"):
        boxes = [d for d in m.objects(img, store, 0.5) if d["label"] == "person"]
    return [m.crop(img, b["box"]) for b in boxes]


def _reference_characters(path, store) -> np.ndarray:
    key = ("ccip", str(path))
    if key not in store.cache:
        ref = m.load_rgb(path)
        crops = _people_crops(ref, store) or [ref]  # a sheet with nobody found: the whole sheet
        store.cache[key] = m.character_vectors(crops, store)
    return store.cache[key]


def check_character_match(img, req, store, mark) -> dict:
    if not req.characters:
        return _skip("character_match", "No reference sheet to compare with yet.")
    realistic = family(req.style) == "realistic"
    need = ("face_detect", "face_embed") if realistic else ("ccip_feat", "ccip_metrics")
    if not store.has(*need):
        return _skip("character_match", "The character-matching model isn't installed yet.")
    scores, problems = {}, []
    if realistic:
        found = m.faces(img, store)
        if not found:
            return _skip("character_match", "No face is visible to compare.")
        found = _big_faces(found, mark.get("min_face_px", 80))
        if not found:
            return _skip("character_match", "The faces are too small to compare.")
        vecs = [m.face_vector(img, f["kps"], store) for f in found]
        for c in req.characters:
            refs = [v for p in c["references"] for v in _reference_faces(p, store, mark.get("min_face_px", 80))]
            per_face = [max((float(a @ b) for b in refs), default=0.0) for a in vecs]
            best = max(per_face, default=0.0)
            scores[c["name"]] = round(best, 3)
            if best < mark["min_face"]:
                problems.append(f"{c['name']} doesn't look like the reference sheet (likeness {best:.2f}, "
                                f"needs {mark['min_face']:.2f})")
            elif len(req.characters) < len(per_face) and sum(x >= mark["min_face"] for x in per_face) > 1:
                # the same person twice (a card test of 26 Nov 2026: Mira drawn twice side by side passed)
                problems.append(f"{c['name']} is in the picture twice")
    else:
        crops = _people_crops(img, store)
        if not crops:
            return _skip("character_match", "No character was found to compare.")
        here = m.character_vectors(crops, store)
        for c in req.characters:
            refs = np.concatenate([_reference_characters(p, store) for p in c["references"]])
            diff = m.character_differences(np.concatenate([here, refs]), store)[:len(here), len(here):]
            best = float(diff.min())
            scores[c["name"]] = round(best, 3)
            if best > mark["max_difference"]:
                problems.append(f"{c['name']} doesn't look like the reference sheet (difference {best:.2f}, "
                                f"needs under {mark['max_difference']:.2f})")
            elif len(req.characters) < len(here) and int((diff.min(axis=1) <= mark["max_difference"]).sum()) > 1:
                problems.append(f"{c['name']} is in the picture twice")
    ok = not problems
    return _result("character_match", ok, "; ".join(problems), score=scores, mark=mark)


def layout_similarity(a, b) -> float:
    """How much of a picture's layout survives an edit (1 = the same). Brightness and outlines, compared on a
    small grid, so a new drawing style or new clothes keep a high score and a new place does not. Real edits
    (22 Nov 2026): restyles that kept the scene 0.57–0.88, outfit swaps 0.71–0.95; a restyle that replaced a
    train carriage with a street 0.40; unrelated pictures under 0.2."""
    from PIL import Image, ImageFilter

    def grid(im, edges):
        g = im.convert("L")
        if edges:   # outlines, without the frame the edge filter draws around every picture
            g = g.resize((196, 132), Image.BILINEAR).filter(ImageFilter.FIND_EDGES).crop((2, 2, 194, 130))
        return np.asarray(g.resize((48, 32), Image.BILINEAR), float).ravel()

    a = a if isinstance(a, Image.Image) else Image.open(a)
    b = b if isinstance(b, Image.Image) else Image.open(b)
    best = -1.0
    for edges in (False, True):
        x, y = grid(a, edges), grid(b, edges)
        if x.std() > 1e-6 and y.std() > 1e-6:
            best = max(best, float(np.corrcoef(x, y)[0, 1]))
    return round(best, 3)


def place_similarity(a, b, store) -> float:
    """How alike the place around the people stays (SigLIP 2 likeness of the two pictures with their middle
    greyed out). Real restyles of 22 Nov 2026: kept scenes 0.832–0.970; a train carriage turned into a street,
    or a rainy sky into a field, 0.719–0.805."""
    from PIL import Image

    def edges(img):
        w, h = img.size
        out = img.convert("RGB").copy()
        out.paste((127, 127, 127), (int(w * 0.25), int(h * 0.15), int(w * 0.75), h))
        return out
    return round(float(m.image_vector(edges(a), store) @ m.image_vector(edges(b), store)), 3)


def check_layout_kept(img, req, store, mark) -> dict:
    if not req.source:
        return _skip("layout_kept", "No starting picture to compare with.")
    from PIL import Image
    try:
        src = Image.open(req.source)
        src.load()
    except OSError:
        return _skip("layout_kept", "The starting picture can't be read.")
    here = img if isinstance(img, Image.Image) else Image.fromarray(img)
    layout = layout_similarity(src, here)
    try:
        place = place_similarity(src, here, store)
    except (ModelMissing, ImportError):
        place = None   # without the picture model, the layout alone decides
    problems = []
    if layout < mark["min_kept"]:
        problems.append(f"the layout changed (kept {layout:.2f}, needs {mark['min_kept']:.2f})")
    if place is not None and place < mark["min_place"]:
        problems.append(f"the place changed (kept {place:.2f}, needs {mark['min_place']:.2f})")
    ok = not problems
    return _result("layout_kept", ok, "" if ok else "The " + " and ".join(problems)[4:] + ".",
                   score=place if place is not None else layout, layout=layout, mark=mark)


def join_scores(img, box) -> dict:
    """How an extended picture meets the original along each new edge: {side: [carry_on, line]}.
    carry_on: the brightness along a band just inside the original against a band just outside (1 = the scene
    carries on); line: how much sharper the change is right at the edge than in the lines around it (1 = no
    visible line). Real extends (22 Nov 2026): new places drawn beside the original (a cafe beside a train
    carriage, a street beside a reading room, a blurred table front below a table) 0.65-0.67 with lines of
    5.4-7.5; good ones carried on at 0.86-0.98, or showed new things at 0.24 with no line (2.9)."""
    from PIL import Image, ImageFilter
    im = img if isinstance(img, Image.Image) else Image.fromarray(img)
    g = np.asarray(im.convert("L"), float)
    soft = np.asarray(im.convert("L").filter(ImageFilter.GaussianBlur(1)), float)
    H, W = g.shape
    x0, y0, x1, y1 = (int(round(box[0] * W)), int(round(box[1] * H)), int(round(box[2] * W)), int(round(box[3] * H)))
    b = max(4, int(0.12 * min(x1 - x0, y1 - y0)))
    out = {}

    def carry(inner, outer, axis):
        pa, pb = inner.mean(axis), outer.mean(axis)
        n = np.linspace(0, len(pa) - 1, 64)
        pa, pb = np.interp(n, np.arange(len(pa)), pa), np.interp(n, np.arange(len(pb)), pb)
        if pa.std() < 2 and pb.std() < 2:
            return None   # a plain band (sky, a wall): nothing to line up
        if pa.std() < 1e-6 or pb.std() < 1e-6:
            return 0.0
        return round(float(np.corrcoef(pa, pb)[0, 1]), 3)

    def line(changes, at):
        near = [changes[at + d] for d in list(range(-14, -3)) + list(range(4, 15)) if 0 <= at + d < len(changes)]
        return round(float(changes[at] / (np.median(near) + 1e-6)), 2) if near and 0 <= at < len(changes) else 0.0
    cols = np.r_[0, np.abs(soft[y0:y1, 2:] - soft[y0:y1, :-2]).mean(0), 0]
    rows = np.r_[0, np.abs(soft[2:, x0:x1] - soft[:-2, x0:x1]).mean(1), 0]
    sides = []
    if x0 >= 4:
        sides.append(("left", carry(g[y0:y1, x0:x0 + b], g[y0:y1, max(0, x0 - b):x0], 1), line(cols, x0)))
    if W - x1 >= 4:
        sides.append(("right", carry(g[y0:y1, x1 - b:x1], g[y0:y1, x1:min(W, x1 + b)], 1), line(cols, x1)))
    if y0 >= 4:
        sides.append(("top", carry(g[y0:y0 + b, x0:x1], g[max(0, y0 - b):y0, x0:x1], 0), line(rows, y0)))
    if H - y1 >= 4:
        sides.append(("bottom", carry(g[y1 - b:y1, x0:x1], g[y1:min(H, y1 + b), x0:x1], 0), line(rows, y1)))
    for side, c, ln in sides:
        if c is not None:
            out[side] = [c, ln]
    return out


def check_seam(img, req, store, mark) -> dict:
    if not req.keep_box:
        return _skip("seam", "Not an extended picture.")
    scores = join_scores(img, req.keep_box)
    if not scores:
        return _skip("seam", "The edges are plain, so there is nothing to line up.")
    # a seam is a new place AND a visible line: either alone is normal (new things appear; a faint line where
    # the original's exact pixels go back)
    bad = [s for s, (c, ln) in scores.items() if c < mark["min_join"] and ln > mark["max_line"]]
    ok = not bad
    return _result("seam", ok, "" if ok else f"The new part on the {bad[0]} doesn't carry on the scene (a visible "
                                              f"join, {scores[bad[0]][0]:.2f} / {scores[bad[0]][1]:.1f}).", score=scores, mark=mark)


_SPLIT = re.compile(r",|;|\.|\band\b|\bwith\b|\bbeside\b|\bnext to\b|\bnear\b|\bunder\b|\bon\b|\bin\b|"
                    r"\bat\b|\bby\b|\bof\b|\bwhile\b|\bwhere\b", re.I)
_LEAD = re.compile(r"^(?:a|an|the|some|two|three|four|several|many|its|their|his|her|made-up|cosy|cozy)\s+", re.I)


def things_in(words: str, limit: int = 12) -> list[str]:
    """Short phrases for the things a picture's own words name ('a green armchair, a standing lamp and a
    bookshelf' -> ['green armchair', 'standing lamp', 'bookshelf']), with no list of kinds of things."""
    out = []
    for chunk in _SPLIT.split(words or ""):
        chunk = chunk.strip()
        while _LEAD.match(chunk):
            chunk = _LEAD.sub("", chunk, count=1)
        n = len(chunk.split())
        if 1 <= n <= 4 and not re.search(r"\d|light|style|shot|view|picture|scene|no people|nobody", chunk, re.I):
            low = chunk.lower()
            if low not in out:
                out.append(low)
    return out[:limit]


def _across(a, b, keep, W, H) -> bool:
    """A thing of the original cut by the join and its other half in the new part: both reach (or cross) the
    same join, side by side."""
    tol_x, tol_y = 0.02 * W, 0.02 * H
    for edge, horizontal in ((keep[0], True), (keep[2], True), (keep[1], False), (keep[3], False)):
        if (horizontal and (edge <= 1 or edge >= W - 1)) or (not horizontal and (edge <= 1 or edge >= H - 1)):
            continue   # not a join: the picture's own edge
        tol = tol_x if horizontal else tol_y
        i0, i1 = (0, 2) if horizontal else (1, 3)

        def reaches(box):
            return abs(box[i0] - edge) < tol or abs(box[i1] - edge) < tol or box[i0] < edge < box[i1]
        if reaches(b) and reaches(a):
            j0, j1 = (1, 3) if horizontal else (0, 2)
            shared = min(a[j1], b[j1]) - max(a[j0], b[j0])
            if shared > 0.5 * min(a[j1] - a[j0], b[j1] - b[j0]):
                return True
    return False


def colour_likeness(img, a, b) -> float:
    """How alike two things' colours are (0-1): their crops' colour histograms overlapping. A near-copy has the
    same colours; another lamp of the same kind usually doesn't."""
    xa = np.asarray(m.crop(img, a, pad=0).convert("RGB").resize((48, 64)), float).reshape(-1, 3)
    xb = np.asarray(m.crop(img, b, pad=0).convert("RGB").resize((48, 64)), float).reshape(-1, 3)
    ha = np.histogramdd(xa, bins=(6, 6, 6), range=((0, 256),) * 3)[0].ravel()
    hb = np.histogramdd(xb, bins=(6, 6, 6), range=((0, 256),) * 3)[0].ravel()
    return float(np.minimum(ha / ha.sum(), hb / hb.sum()).sum())


def repeated_things(img, box, things: list[str], store, original=None, threshold: float = 0.3) -> list[dict]:
    """Near-copies beside an extension's join, for any kind of thing the picture's words name. The things are
    found by their words (Grounding DINO) in the original and, separately, in each new strip (so they are not
    too small to find). A thing in a new strip that has exactly one thing of the same words in the original, and
    is not that thing seen again or carried on across the join, is compared with it: how alike the two look
    (SigLIP 2), plus a fifth of how alike their colours are, less a fifth of how far apart they are."""
    if not things:
        return []
    W, H = img.size
    kx0, ky0, kx1, ky1 = box[0] * W, box[1] * H, box[2] * W, box[3] * H
    keep = (kx0, ky0, kx1, ky1)
    if original is None:
        original = img.crop(tuple(int(v) for v in keep))
    sx, sy = (kx1 - kx0) / original.width, (ky1 - ky0) / original.height
    old = []
    for f in m.find_things(original, things, store, box_threshold=threshold):
        # a place's own parts (mountains, sky, a rug, the floor) carry on and may come back; only things of
        # a size that is one of a kind count (measured: a mountain range 0.90 alike in a wider landscape)
        bw, bh = (f["box"][2] - f["box"][0]) / original.width, (f["box"][3] - f["box"][1]) / original.height
        if bw * bh > 0.25 or bw > 0.6:
            continue
        b = f["box"]
        old.append({**f, "box": [kx0 + b[0] * sx, ky0 + b[1] * sy, kx0 + b[2] * sx, ky0 + b[3] * sy]})
    margin_x, margin_y = 0.12 * (kx1 - kx0), 0.12 * (ky1 - ky0)
    strips = [s for s in ((0, 0, kx0 + margin_x, H), (kx1 - margin_x, 0, W, H),
                          (0, 0, W, ky0 + margin_y), (0, ky1 - margin_y, W, H))
              if (s[2] - s[0]) * (s[3] - s[1]) > 0 and ((s[0] < kx0 - 2 and s[2] < kx1) or (s[2] > kx1 + 2 and s[0] > kx0)
                                                         or (s[1] < ky0 - 2 and s[3] < ky1) or (s[3] > ky1 + 2 and s[1] > ky0))]
    counts = {}
    for o in old:
        counts[o["label"]] = counts.get(o["label"], 0) + 1
    single = [t for t in dict.fromkeys(o["label"] for o in old) if counts[t] == 1]
    old = [o for o in old if o["label"] in single]
    new = []
    for s in strips if single else []:
        part = img.crop(tuple(int(v) for v in s))
        for f in m.find_things(part, single, store, box_threshold=threshold):
            b = [f["box"][0] + s[0], f["box"][1] + s[1], f["box"][2] + s[0], f["box"][3] + s[1]]
            if m._inside(b, keep) <= 0.9:                    # (one wholly inside the original is the original's)
                new.append({**f, "box": b})
    pairs, vectors = [], {}

    def vec(bx):
        key = tuple(int(v) for v in bx)
        if key not in vectors:
            vectors[key] = m.image_vector(m.crop(img, bx), store)
        return vectors[key]
    for a in sorted(new, key=lambda f: -f["score"]):
        if any(m._inside(a["box"], p["where"][0]) > 0.7 for p in pairs):
            continue   # the same thing found again under other words (a lamp as a 'standing' and a 'table' lamp)
        b = next(o for o in old if o["label"] == a["label"])   # (kinds the original has several of may come back)
        if m._inside(b["box"], a["box"]) > 0.5 or m._inside(a["box"], b["box"]) > 0.5 or _across(a["box"], b["box"], keep, W, H):
            continue   # the same thing, seen again or carried on across the join
        looks = float(vec(a["box"]) @ vec(b["box"]))
        colours = colour_likeness(img, a["box"], b["box"])
        # how far apart (share of the picture): a copy is usually drawn right beside its original, while a room
        # can have a second, different window far across it
        apart = max(abs((a["box"][0] + a["box"][2]) - (b["box"][0] + b["box"][2])) / (2 * W),
                    abs((a["box"][1] + a["box"][3]) - (b["box"][1] + b["box"][3])) / (2 * H))
        pairs.append({"kind": a["label"], "likeness": round(looks + 0.2 * colours - 0.2 * apart, 3),
                      "looks": round(looks, 3), "colours": round(colours, 3), "apart": round(apart, 3),
                      "where": [[int(v) for v in a["box"]], [int(v) for v in b["box"]]]})
    return sorted(pairs, key=lambda p: -p["likeness"])


def check_repeats(img, req, store, mark) -> dict:
    if not req.keep_box:
        return _skip("repeats", "Not an extended picture.")
    things = req.things or things_in(req.subject)
    if not things:
        return _skip("repeats", "The picture's words name no things to compare.")
    try:
        original = m.load_rgb(req.source) if req.source and Path(req.source).exists() else None
        pairs = repeated_things(img, req.keep_box, things, store, original=original)
    except ModelMissing:
        return _skip("repeats", "The thing finder (Grounding DINO) isn't installed yet.")
    worst = pairs[0] if pairs else None
    ok = not worst or worst["likeness"] < mark["max_likeness"]
    return _result("repeats", ok, "" if ok else f"The new part repeats the {worst['kind']} from the picture (likeness "
                                                 f"{worst['likeness']:.2f}).", score=worst["likeness"] if worst else 0.0,
                   found=pairs[:3], mark=mark)


def face_on_object(img, what: str, store) -> float:
    """How much more a drawing of a thing looks like a thing with a face than a plain thing (SigLIP 2; above 0
    leans to a face). Drawn as cartoons, a mug and a lamp came back with eyes and a smile."""
    texts = [f"{what}, drawn with a cute cartoon face: two big eyes and a smiling mouth",
             f"{what}, drawn as a plain object with no face, no eyes and no mouth"]
    key = ("object_face", what)
    if key not in store.cache:
        store.cache[key] = m.text_vectors(texts, store)
    face, plain_ = store.cache[key] @ m.image_vector(img, store)
    return round(float(face - plain_), 4)


def check_object_face(img, req, store, mark) -> dict:
    if req.kind != "object" or not req.subject.strip():
        return _skip("object_face", "Not a drawing of a thing.")
    score = face_on_object(img, req.subject, store)
    ok = score <= mark["max_face"]
    return _result("object_face", ok, "" if ok else f"The thing was drawn with a face (lean {score:.3f}, allowed up to "
                                                    f"{mark['max_face']:.3f}).", score=score, mark=mark)


CHECKS = {"blur": check_blur, "stray_text": check_stray_text, "count": check_count,
          "prompt_match": check_prompt_match, "character_match": check_character_match, "layout_kept": check_layout_kept,
          "seam": check_seam, "repeats": check_repeats, "object_face": check_object_face}


def check_image(path, req: Request, store, marks: Marks | None = None) -> dict:
    marks = marks or Marks()
    edit_only = {"layout_kept": req.source, "seam": req.keep_box, "repeats": req.keep_box, "object_face": req.kind == "object"}
    wanted = [c for c in CHECK_ORDER if (req.checks is None and edit_only.get(c, True)) or c in (req.checks or ())]
    t_all = time.perf_counter()
    img = m.load_rgb(path)
    results = []
    for name in wanted:
        if not m.measurable(img):
            results.append(_skip(name, "The picture is too small to measure."))
            continue
        t0 = time.perf_counter()
        try:
            r = CHECKS[name](img, req, store, marks.get(name, req.style, req.kind))
        except ModelMissing as e:
            r = _skip(name, f"Not installed yet: {e}.")
        except ImportError as e:
            r = _skip(name, f"A package it needs isn't installed ({e.name}).")
        r["seconds"] = round(time.perf_counter() - t0, 2)
        results.append(r)
    failed = [r["check"] for r in results if r["ok"] is False]
    return {"ok": not failed, "failed": failed, "results": results, "style_family": family(req.style),
            "seconds": round(time.perf_counter() - t_all, 2), "marks": marks.source}


def plain(report: dict) -> list[str]:
    """The reasons a picture failed, in plain words."""
    return [r["why"] for r in report["results"] if r["ok"] is False]


# ---------------------------------------------------------------- what a redraw changes

FIXES = {
    "stray_text": {"prompt": "Every sign, screen, label and surface is blank, without any writing or symbols.",
                   "negative": "text, letters, words, writing, lettering, signage text, glyphs, symbols, numbers, "
                               "neon letters, logo, captions, hangul, kanji"},
    "blur": {"prompt": "Sharp focus, crisp clean detail.", "negative": "blurry, out of focus, soft focus, motion blur"},
    "count": {"prompt": "", "negative": "extra people, background people, bystanders, crowd, duplicate person, twins"},
    "prompt_match": {"prompt": "", "negative": ""},
    "character_match": {"prompt": "Every person keeps exactly their face, skin tone, hair colour and hairstyle from the "
                                  "reference.", "negative": "different person, changed skin tone, lighter skin, "
                                                            "different hair colour"},
    "seam": {"prompt": "The new part continues the very same place seamlessly across the edge: the same walls, floor, "
                       "ground, objects, light and colours carry straight on. No new room, no new place.",
             "negative": "seam, visible join, split picture, collage, panel border, different room, different place"},
    "repeats": {"prompt": "The new part shows other things than Picture 1: nothing in it is a second copy of something "
                          "already there.", "negative": "duplicate furniture, repeated objects, second copy, mirrored copy, twin"},
    "object_face": {"prompt": "It is an ordinary thing, not a character: no face, no eyes, no mouth.",
                    "negative": "face, eyes, mouth, smile, cute face, kawaii, mascot, cartoon character, anthropomorphic"},
    "layout_kept": {"prompt": "Keep exactly the same place, background, objects and composition as Picture 1.",
                    "negative": "different place, different background, new location, changed composition"},
}


def fixes_for(report: dict, req: Request, earlier: dict | None = None) -> dict:
    """What the next try changes, on top of a new seed: words for each check that failed in this try. They replace
    the words of the try before instead of piling up (code review, 24 Nov 2026: three redraws carried every fix
    sentence so far, and the picture's own words got drowned out); `reasons` keeps every check that ever failed.
    (References get stronger here too once reference workflows are built.)"""
    out = {"prompt": [], "negative": [], "reasons": list((earlier or {}).get("reasons", []))}
    for r in report["results"]:
        if r["ok"] is not False:
            continue
        fix = FIXES.get(r["check"], {})
        if r["check"] == "count" and isinstance(r.get("score"), dict):
            found, asked = r["score"].get("people"), req.people
            if found is not None and asked is not None and found < asked:
                fix = {"prompt": f"All {asked} people are clearly visible and whole.", "negative": "cropped person"}
        for key in ("prompt", "negative"):
            if fix.get(key) and fix[key] not in out[key]:
                out[key].append(fix[key])
        if r["check"] not in out["reasons"]:
            out["reasons"].append(r["check"])
    return out


def badness(report: dict) -> tuple:
    """For picking the best of several failed tries: fewer failed checks first, then the better prompt match."""
    sim = next((r.get("score") for r in report["results"] if r["check"] == "prompt_match"
                and isinstance(r.get("score"), float)), 0.0)
    kept = next((r.get("score") for r in report["results"] if r["check"] == "layout_kept"
                 and isinstance(r.get("score"), float)), 0.0)   # of restyles that all moved the scene, the closest
    return (len(report["failed"]), -sim, -kept)
