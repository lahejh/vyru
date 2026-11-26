"""Gemma reads the actual words (the user's decision, 23 Nov 2026: no fixed word lists). A character card is read
once and the reading is saved on the card (read again when its words change); a panel is read once when it's
drawn. What a check measured (a colour that drifted) is kept on the card as 'avoid'.
"""
from __future__ import annotations

import hashlib
import json

from ..engine.watchdog import PlainError

LOOK_SYSTEM = (
    "Read a character's description and give picture tags for what it says, in Danbooru style, using only what the "
    "words say (add nothing). JSON only: {\"gender\": \"f\" or \"m\" or null, \"age\": number or null, \"height_m\": "
    "number or null (only if the words give or imply it: tall, short, a number), \"hair\": [tags, e.g. \"silver hair\", "
    "\"short hair\", \"two-tone hair\", \"gradient hair\", \"teal hair\", \"ponytail\", \"bald\"], \"bald_top\": true/false, "
    "\"eyes\": tag or null, \"skin\": the skin words as written or null, \"skin_tag\": tag or null (e.g. \"dark skin\", "
    "\"pale skin\", \"tan\"), \"skin_tone\": \"dark\", \"light\" or null, \"outfit\": [{\"garment\": \"coat\", \"colour\": "
    "\"dark green\"}], \"face\": [face tags such as \"freckles\", \"scar on cheek\"], \"creature\": true if it is not a "
    "person}")
PANEL_SYSTEM = (
    "Read one comic panel's description. JSON only: {\"kind\": \"fight\" (two people trading blows), \"creature\" (a "
    "creature that isn't a person is the subject) or \"plain\", \"poses\": [one pose per person in order, each one of: "
    "stand, walk, run, punch, kick, block, dodge, fall, swing, grab, crouch, jump], \"text_wanted\": true only if the "
    "words ask for readable writing in the picture (a sign, a letter, a screen), \"crowd\": true if unnamed extra people "
    "fill the scene, \"things\": [up to four objects the moment needs, each a short plain tag with its look so it "
    "can't be read two ways, e.g. \"brass lantern\", \"red toy kite\"], \"doing\": [up to two short tags of what the "
    "people visibly do, e.g. \"holding lantern\", \"reaching out\"], \"place\": [up to three common short tags "
    "for where it happens and when, the words a picture model knows, e.g. \"harbor\", \"stone pier\", \"dusk\" for a "
    "quay at evening]}")
PANEL_READ_VERSION = "3"   # readings made before "things", "doing" and "place" are read again


def _key(text: str) -> str:
    return hashlib.sha1(text.encode("utf-8")).hexdigest()[:12]


def look_text(card: dict) -> str:
    return " ".join(str(card.get(k) or "") for k in ("appearance", "face", "description", "look", "age")).strip()


def read_look(ctx, card: dict) -> dict:
    """The card's reading, from the card when its words haven't changed."""
    text = look_text(card)
    have = card.get("read") or {}
    if have.get("key") == _key(text):
        return have
    if not text:
        return {}
    from .writer import Gemma
    try:
        data = Gemma(ctx).json([{"role": "system", "content": LOOK_SYSTEM}, {"role": "user", "content": text[:3000]}],
                               {"type": "object"}, temperature=0.0)
    except PlainError:
        return {}
    data["key"] = _key(text)
    card["read"] = data
    return data


def read_panel(ctx, panel: dict) -> dict:
    text = json.dumps({k: panel.get(k) for k in ("action", "setting", "shot", "who", "dialogue", "caption", "mood") if panel.get(k)},
                      ensure_ascii=False)
    have = panel.get("read") or {}
    if have.get("key") == _key(PANEL_READ_VERSION + text):
        return have
    from .writer import Gemma
    try:
        data = Gemma(ctx).json([{"role": "system", "content": PANEL_SYSTEM}, {"role": "user", "content": text[:3000]}],
                               {"type": "object"}, temperature=0.0)
    except PlainError:
        data = {}
    data["key"] = _key(PANEL_READ_VERSION + text)
    panel["read"] = data
    return data


def asks_for_face(ctx, words: str) -> bool:
    """Do the words ask for a face on an object (a smiling sun, a teapot with eyes)?"""
    from .writer import Gemma
    try:
        data = Gemma(ctx).json([{"role": "system", "content": "JSON only: {\"face\": true or false}. Do these words ask for "
                                 "a face (eyes, a mouth) drawn on an object or thing that isn't a person or animal?"},
                                {"role": "user", "content": words[:2000]}], {"type": "object"}, temperature=0.0)
    except PlainError:
        return False
    return bool(data.get("face"))


def named_people(ctx, names: list[str]) -> set[str]:
    """Which of these names are one particular person (Captain Han, Mira), not a group or an extra (guards, the
    crowd, a soldier)? Gemma reads them; no word list."""
    names = [n for n in dict.fromkeys(n.strip() for n in names) if n]
    if not names:
        return set()
    from .writer import Gemma
    try:
        data = Gemma(ctx).json([{"role": "system", "content": "JSON only: {\"people\": [names]}. From the list, keep only "
                                 "the names of one particular person (a name or a title for one person). Leave out "
                                 "groups, crowds and unnamed extras."}, {"role": "user", "content": json.dumps(names)}],
                               {"type": "object"}, temperature=0.0)
    except PlainError:
        return set()
    return {str(x).strip() for x in data.get("people") or []} & set(names)
