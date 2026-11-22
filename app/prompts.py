"""Prompt words. The fixed lines are the ones that worked in Manhwa Studio 1.0
(no stray text, one full-bleed picture, no duplicated people); style words are
starting points that a style kit replaces."""
from __future__ import annotations

import re

NO_TEXT = ("No text, no letters, no speech bubbles, no captions, no sound effects, no lettering strokes, "
           "no signature, no watermark.")
FRAME = "Full-bleed illustration filling the whole frame, no blank areas, no borders, no panels, no split screen."
EXTRA_NEGATIVE = ("comic page layout, multiple panels, panel grid, split screen, collage, inset panels, "
                  "duplicated person, clone, text, letters, words, writing on signs, watermark, signature, logo")
# Added after the first real check (21 Nov 2026): MOSS wrote lettering on neon signs and lanterns despite NO_TEXT.
YOUNG_NEGATIVE = "teenager, child, baby face"
PEOPLE_NEGATIVE = "people, person, man, woman, human figure, character, crowd"

STYLE_WORDS = {
    "manhwa": "Korean webtoon (manhwa) style, clean confident line art, soft cel shading, rich saturated colour",
    "anime": "Anime style, crisp line art, cel shading, expressive eyes, clean colour blocks",
    "realistic": "Photorealistic, natural light, true-to-life skin and materials, shallow depth of field",
    "cartoon": "Cartoon style, bold simple shapes, thick outlines, flat bright colours",
    "painted": "Painterly illustration, visible brush strokes, soft edges, warm layered colour",
}


def style_words(style: str | None) -> str:
    if not style:
        return ""
    return STYLE_WORDS.get(style, style)


PEOPLE_STYLE_WORDS = ((r"true-to-life skin and materials", "true-to-life materials"), (r",?\s*expressive eyes", ""),
                      (r",?\s*true-to-life skin", ""),
                      # "cartoon" itself brings faces: a mug drawn as a cartoon smiled through four redraws
                      (r"^Cartoon style", "Flat illustration"))


def object_style_words(style: str | None) -> str:
    """The style's words for drawing a thing: words about eyes and skin are left out (drawn as anime, a lamp
    came back with eyes)."""
    words = style_words(style)
    for pattern, put in PEOPLE_STYLE_WORDS:
        words = re.sub(pattern, put, words, flags=re.I)
    return words.strip(" ,")


LIGHT_AND_CAMERA_WORDS = re.compile(r",?\s*\b(natural light|shallow depth of field)\b", re.I)


def restyle_words(style: str | None) -> str:
    """The style's words for redrawing a picture in it: words about light and camera are left out, because a
    restyle keeps the picture's own light and framing (with 'shallow depth of field', a running figure in the
    rain came back as a sunny close-up portrait)."""
    return LIGHT_AND_CAMERA_WORDS.sub("", style_words(style)).strip(" ,")


CROWD_WORDS = re.compile(r"\b(busy|crowded|crowds?|bustling|packed|thronged|full of people|rush hour|commuters?|"
                         r"passengers|shoppers|audience|spectators|onlookers|tourists|festival|market|parade|"
                         r"concert|stadium|carnival|fair)\b", re.I)


def is_crowd(subject: str) -> bool:
    """Words that ask for other people around: a number of people then counts the main people only (a real
    check: 'on a busy train platform' with one person was redrawn four times for its passengers)."""
    return bool(CROWD_WORDS.search(subject or ""))


def scene_prompt(subject: str, style: str | None = None, people: int | None = None, adults: bool = False) -> str:
    parts = [subject.strip().rstrip(".") + "."]
    if people and is_crowd(subject):
        main = "one main person" if people == 1 else f"{'two' if people == 2 else people} main people"
        parts.append(f"{main[0].upper() + main[1:]} in front, each appearing only once"
                     + (", clearly grown adults" if adults else "")
                     + "; other people only as smaller background figures, never a copy of the main "
                     + ("person." if people == 1 else "people."))
    elif people == 1:
        parts.append("Only one person in the picture, no duplicates" + (", clearly a grown adult." if adults else "."))
    elif people and people > 1:
        parts.append(f"Exactly {'two' if people == 2 else people} people in the picture, each appearing only once"
                     + (", clearly grown adults, not teenagers." if adults else "."))
    sw = style_words(style)
    if sw:
        parts.append(sw.rstrip(".") + ".")
    parts += [FRAME, NO_TEXT]
    return " ".join(parts)


def sheet_prompt(appearance: str, style: str | None = None) -> str:
    return (f"Character model sheet of one person: {appearance.strip().rstrip('.')}. Full body front view, side view and "
            "three-quarter view in a row, neutral standing pose, plus one face close-up, identical design in every view, "
            f"plain white background. {style_words(style).rstrip('.')}. Even flat light. No labels. {NO_TEXT}")


def negative(base: str = "", people: int | None = None, adults: bool = False) -> str:
    neg = [base.strip().rstrip(",")] if base.strip() else []
    neg.append(EXTRA_NEGATIVE)
    if people == 0:
        neg.append(PEOPLE_NEGATIVE)
    elif adults:
        neg.append(YOUNG_NEGATIVE)
    return ", ".join(neg)
