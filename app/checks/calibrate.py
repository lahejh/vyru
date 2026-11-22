"""Rechecking the pass marks on a fixed set of made-up pictures Claude labelled by eye (asked for 22 Nov 2026).

After a picture model or the check models change, the same scores can move. The calibration set
(C:\\Vyru\\calibration: pictures from Vyru's own real checks, never your work) is measured again, and each check
says whether its pass mark still tells the good pictures from the bad ones, and which marks would.
"""
from __future__ import annotations

import json
from pathlib import Path

from . import measures as m
from .marks import Marks


def _box(orig_size, ext_size, way):
    w, h = orig_size
    W, H = ext_size
    left = {"left": W - w, "right": 0, "wider": (W - w) // 2}.get(way, 0)
    top = {"up": H - h, "down": 0, "taller": (H - h) // 2}.get(way, 0)
    return (left / W, top / H, (left + w) / W, (top + h) / H)


def _measure(item: dict, folder: Path, store):
    """(score, passes with the mark?) for one labelled item."""
    from PIL import Image
    from .run import face_on_object, join_scores, place_similarity
    marks = Marks()
    files = [folder / "images" / f for f in item["files"]]
    if item["kind"] == "object_face":
        score = face_on_object(m.load_rgb(files[0]), item["what"], store)
        return score, score <= marks.get("object_face", "drawn")["max_face"]
    a, b = m.load_rgb(files[0]), m.load_rgb(files[1])
    if item["kind"] == "place_kept":
        score = place_similarity(a, b, store)
        return score, score >= marks.get("layout_kept", "drawn")["min_place"]
    box = _box(a.size, b.size, item.get("way"))
    if item["kind"] == "repeats":
        from .run import repeated_things
        pairs = repeated_things(b, box, item.get("things") or [], store, original=a.convert("RGB"))
        score = pairs[0]["likeness"] if pairs else 0.0
        return score, score < marks.get("repeats", "drawn")["max_likeness"]
    if item["kind"] == "seam":
        mark = marks.get("seam", "drawn")
        sides = join_scores(b, box)
        bad = [s for s, (c, ln) in sides.items() if c < mark["min_join"] and ln > mark["max_line"]]
        return sides, not bad
    raise ValueError(item["kind"])


# which way a label points: for these kinds the label says the picture is bad (should fail the check)
LABEL_MEANS_BAD = {"object_face": True, "repeats": True, "place_kept": False, "seam": False}


def recheck(root: Path, store, say=print) -> dict:
    """Measures every labelled item; per kind: how many agree with Claude's eye, and the marks that would
    separate them all (None when no single mark does)."""
    folder = Path(root) / "calibration"
    man = folder / "manifest.json"
    if not man.is_file():
        say("No calibration set (C:\\Vyru\\calibration) on this PC.")
        return {}
    items = json.loads(man.read_text(encoding="utf-8"))["items"]
    out: dict[str, dict] = {}
    for item in items:
        kind = item["kind"]
        try:
            score, passes = _measure(item, folder, store)
        except FileNotFoundError:
            continue
        bad = bool(item["label"]) == LABEL_MEANS_BAD[kind]
        agree = passes != bad
        row = out.setdefault(kind, {"agree": 0, "total": 0, "good": [], "bad": [], "wrong": []})
        row["total"] += 1
        row["agree"] += agree
        if not isinstance(score, dict):
            row["bad" if bad else "good"].append(score)
        if not agree:
            row["wrong"].append(item["files"][-1])
        say(f"  {kind:12} {item['files'][-1]:10} {'bad ' if bad else 'good'} score {score} -> "
            f"{'passes' if passes else 'fails'}{'' if agree else '   <- disagrees with Claude'}")
    for kind, row in out.items():
        good, bad = row.pop("good"), row.pop("bad")
        row["range"] = None
        if good and bad:
            higher_is_bad = kind in ("object_face", "repeats")
            lo, hi = (max(good), min(bad)) if higher_is_bad else (max(bad), min(good))
            row["range"] = [round(lo, 3), round(hi, 3)] if lo < hi else None
            row["good"] = [round(min(good), 3), round(max(good), 3)]
            row["bad"] = [round(min(bad), 3), round(max(bad), 3)]
    store.release()
    return out
