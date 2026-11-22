"""Pass marks for the quality checks, per style family.

Realistic and drawn pictures measure differently, so each mark has a value for
"realistic" and one for "drawn" (manhwa, anime, cartoon, painted and any other
drawn style). The starting values come from the first made-up test pictures
(21 Nov 2026); the real check prints every score so they can be tuned, and a
tuned set saved in data\\check_marks.json replaces these without a code change.
"""
from __future__ import annotations

import copy
import json
from pathlib import Path

# Vyru's own five styles; any other style (your own style kits, "cinematic film still", "gouache") is placed by
# what its words mean (SigLIP 2 text, measures.STYLE_KINDS), not by a list of words
OWN_STYLES = {"realistic": "realistic", "manhwa": "anime", "anime": "anime", "painted": "painted", "cartoon": "cartoon"}
_meaning = None            # set by the app: words -> "realistic" | "anime" | "painted" | "cartoon"
_seen: dict[str, str] = {}


def style_meaning(measure) -> None:
    """The app hands over its way of reading a style's words (it needs the check models)."""
    global _meaning
    _meaning = measure
    _seen.clear()


def style_kind(style: str | None) -> str:
    """realistic, anime, painted, cartoon or other (no words given, or nothing to measure them with)."""
    s = (style or "").strip().lower()
    if s in OWN_STYLES:
        return OWN_STYLES[s]
    if not s or _meaning is None:
        return "other"
    if s not in _seen:
        try:
            kind = _meaning(s)
        except Exception:  # noqa: BLE001 - no measuring model: an unknown drawn style, as before
            return "other"
        if kind == "other":
            return kind   # (not kept: the model may be installed later)
        _seen[s] = kind
    return _seen[s]

DEFAULTS: dict[str, dict] = {
    # blur: the "blur effect" score (0 = crisp, 1 = completely soft). Made-up test pictures scored 0.25–0.42;
    # the same pictures softened (Gaussian 2 px) scored 0.54–0.67.
    "blur": {"realistic": {"max_blur": 0.55}, "drawn": {"max_blur": 0.55}},
    # stray text: a box counts as letters when it reads as a line of text (long and thin, the reader fairly
    # sure) or as a word of three or more letters the reader is sure about. Single shapes that happen to look
    # like one letter (a shield emblem, a robot's screen) never count.
    # thing_score: how sure the thing finder must be that letters sit on a thing your words asked for
    "stray_text": {"realistic": {"line_ratio": 1.8, "line_score": 0.3, "word_letters": 3, "word_score": 0.5,
                                 "min_side": 0.008, "max_side": 0.25, "thing_score": 0.3},
                   "drawn": {"line_ratio": 1.8, "line_score": 0.3, "word_letters": 3, "word_score": 0.5,
                             "min_side": 0.008, "max_side": 0.25, "thing_score": 0.3}},
    # count: how sure the detectors must be, and the smallest person that counts (share of the picture's height).
    # Too few people only fails where the detectors are reliable (simplified cartoon figures are often missed).
    # thing_score: how sure the thing finder (Grounding DINO) must be to count a kind of thing outside COCO's 80.
    # min_busy: how much more the words read like a busy place than a quiet one (SigLIP 2 text, measures.BUSY):
    # made-up busy scenes +0.035..+0.152, quiet ones up to +0.036 (one busy hospital corridor sits at +0.035)
    "count": {"realistic": {"person_score": 0.5, "drawn_score": 0.327, "object_score": 0.5, "min_height": 0.06,
                            "fail_too_few": True, "min_busy": 0.04, "thing_score": 0.35},
              "drawn": {"person_score": 0.5, "drawn_score": 0.327, "object_score": 0.5, "min_height": 0.06,
                        "fail_too_few": True, "min_busy": 0.04, "thing_score": 0.35},
              "cartoon": {"person_score": 0.5, "drawn_score": 0.327, "object_score": 0.5, "min_height": 0.06,
                          "fail_too_few": False, "min_busy": 0.04, "thing_score": 0.35}},
    # prompt match: SigLIP 2 similarity between the picture and your words. Made-up pictures scored 0.16–0.27
    # with their own words and at most 0.03 with someone else's.
    "prompt_match": {"realistic": {"min_similarity": 0.09}, "drawn": {"min_similarity": 0.09},
                     # a webtoon panel is compared with its storyboard line (place names, camera words), which
                     # scores lower than a short request; Gemma's story check judges the moment itself
                     "panel": {"min_similarity": 0.05}},
    # character match: realistic faces by face likeness (0–1, higher is closer); drawn characters by CCIP
    # difference (0 = identical; under 0.178 is the same character, the model's own published threshold).
    # Faces smaller than min_face_px (short side) are too small to compare: a made-up sheet's three close-ups
    # agreed at 0.74–0.79, but the same person's 60-pixel faces in its full-body views only at 0.20–0.31.
    "character_match": {"realistic": {"min_face": 0.35, "min_face_px": 80}, "drawn": {"max_difference": 0.178}},
    # layout kept (edits that must keep the place): 0–1 likeness of brightness and outlines on a small grid.
    # Good restyles and outfit swaps scored 0.57–0.95; a restyle that moved the scene to a new place 0.40.
    # min_place: SigLIP 2 likeness of the place around the people (kept scenes 0.832–0.970, moved 0.719–0.805).
    "layout_kept": {"realistic": {"min_kept": 0.48, "min_place": 0.82}, "drawn": {"min_kept": 0.48, "min_place": 0.82}},
    # seam (extended pictures): fails where the new part neither carries the scene on (brightness along the edge,
    # -1–1) nor joins without a visible line (how much sharper the change is at the edge than around it). New
    # places drawn beside the original: 0.65–0.67 with lines of 5.4–7.5; good extensions 0.86–0.98, or 0.24
    # with no line (2.9).
    "seam": {"realistic": {"min_join": 0.8, "max_line": 3.5}, "drawn": {"min_join": 0.8, "max_line": 3.5}},
    # repeats (extended pictures): how alike a thing in the new part is to the one thing of the same words in the
    # original (things found by the picture's own words, Grounding DINO): SigLIP 2 likeness + 0.2 × colour likeness
    # − 0.2 × how far apart. Calibration set of 23 Nov 2026 (12 labelled extensions): copies 0.893–1.020, good
    # extensions up to 0.823 (all 12 agree; the two weights were fitted on these 12, both hold from 0.15 to 0.3).
    "repeats": {"realistic": {"max_likeness": 0.86}, "drawn": {"max_likeness": 0.86}},
    # object face (drawings of designs): how much more the picture looks like a thing with a face than a plain
    # thing (SigLIP 2). Real drawings of 22 Nov 2026: a lamp and mugs with faces +0.009..+0.028, plain lamp,
    # bookshelves -0.078..-0.045.
    "object_face": {"realistic": {"max_face": -0.02}, "drawn": {"max_face": -0.02}},
}


def family(style: str | None) -> str:
    kind = style_kind(style)
    return kind if kind in ("realistic", "cartoon") else "drawn"


class Marks:
    def __init__(self, override_file: Path | None = None):
        self.values = copy.deepcopy(DEFAULTS)
        self.source = "built-in"
        if override_file and Path(override_file).is_file():
            try:
                tuned = json.loads(Path(override_file).read_text(encoding="utf-8"))
                for check, per_family in tuned.items():
                    for fam, vals in (per_family or {}).items():
                        self.values.setdefault(check, {}).setdefault(fam, {}).update(vals)
                self.source = str(override_file)
            except (OSError, ValueError, AttributeError):
                pass  # a damaged file falls back to the built-in marks

    def get(self, check: str, style: str | None, kind: str | None = None) -> dict:
        per = self.values[check]
        if kind and kind in per:
            return per[kind]
        fam = family(style)
        if fam in per:
            return per[fam]
        return per["realistic" if fam == "realistic" else "drawn"]
