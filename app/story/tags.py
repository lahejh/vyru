"""Danbooru tags for Nova Anime XL, and the character prompt rules from your earlier manhwa pipeline.

Anima reads plain sentences (who is where); Nova reads tags. The rules, applied to both:
- Gemma reads each card's words once (story/reader.py): hair, eyes, skin, outfit colours (weighted, e.g. (dark green
  coat:1.3)), face marks, a bald crown; the negative holds only colours a check measured drifting before;
- older people: the age in both prompts (and a lighter series style, 0.5); adult women "mature female";
- a character under 18 (by the age on their card) in the picture: the safe rating and no sexual content (the one
  content rule kept, the user's decision of 23 Nov 2026); everything else comes from the scene's words;
- back views: "face not visible", and no face tags.
"""
from __future__ import annotations

import re

# the card's words are read by Gemma (story/reader.py); a colour that drifted is measured by the check and kept on
# the card as 'avoid'. The two kept rules (the user's decisions): "cream" is said as beige in tags, and clothes lose
# their extra weight in close-ups.


def _age(text: str) -> int | None:
    from .panels import age_of
    return age_of(text)


def gender_of(card_or_text) -> str | None:
    """From the card's reading (Gemma's), never from word lists."""
    if isinstance(card_or_text, dict):
        return (card_or_text.get("read") or {}).get("gender")
    return None


# colour words that are also Danbooru tags for food or fluids: in a close-up, "(cream shirt:1.3)" put white drops
# on a woman's face (a real check, 23 Nov 2026), so these colours are said another way in tags
TAG_COLOUR = {"cream": "beige"}


def _safe_colour(tag: str) -> str:
    return re.sub(r"\b(" + "|".join(TAG_COLOUR) + r")\b", lambda m: TAG_COLOUR[m.group(1).lower()], tag, flags=re.I)


def character_tags(card: dict, back_view: bool = False) -> tuple[list[str], list[str]]:
    """(tags, negative tags) for one character, from their saved tags or Gemma's reading of their words
    (story/reader.py, saved on the card). The negative is only what a check measured before ('avoid')."""
    r = card.get("read") or {}
    age = card_age(card)
    gender = r.get("gender")
    tags = [t.strip() for t in (card.get("tags") or "").split(",") if t.strip()]
    if not tags:   # (how many girls and boys is said once for the panel, in count_tags)
        tags += [str(t) for t in r.get("hair") or []]
        if r.get("eyes") and not back_view:
            tags.append(str(r["eyes"]))
        if r.get("skin_tag"):
            tags.append(str(r["skin_tag"]))
        for o in r.get("outfit") or []:
            if isinstance(o, dict) and o.get("garment"):
                tags.append(_safe_colour(f"({(str(o.get('colour') or '') + ' ').lstrip()}{o['garment']}:1.3)"))
        if not back_view:
            tags += [str(t) for t in r.get("face") or []]
    if age is not None and age >= 18:
        if gender == "f":
            tags.append("mature female")
        elif gender == "m" and age >= 30:
            tags.append("mature male")
    if age is not None and age >= 40:
        tags.append(f"{age // 10 * 10}s" if age < 60 else "old")
    if back_view:
        tags = [t for t in tags if t not in (r.get("face") or []) and t != r.get("eyes")] + ["from behind", "face not visible"]
    return tags, []


GARMENT_WEIGHT = re.compile(r"^\(([^:()]+):1\.\d+\)$")


SHOT_TAGS = (("extreme close", "extreme close-up"), ("close", "close-up, portrait"), ("medium", "upper body"),
             ("full", "full body"), ("wide", "wide shot, scenery"), ("bird", "from above, wide shot"),
             ("low", "from below"), ("over-the-shoulder", "over the shoulder"))


def shot_tags(shot: str) -> str:
    s = (shot or "medium").lower()
    return next((t for k, t in SHOT_TAGS if k in s), "upper body")


def count_tags(cards: list[dict]) -> str:
    girls = sum(1 for c in cards if gender_of(c) == "f")
    boys = len(cards) - girls
    out = []
    if girls:
        out.append(f"{girls}girl" if girls == 1 else f"{girls}girls")
    if boys:
        out.append(f"{boys}boy" if boys == 1 else f"{boys}boys")
    return ", ".join(out) if out else "no humans"


def panel_tags(panel: dict, cards: list[dict], style_tags: str = "") -> tuple[str, str]:
    """(positive, negative) Danbooru prompts for Nova for one panel. cards: the cast's saved character cards."""
    from ..graphs import NOVA_NEGATIVE, NOVA_QUALITY
    placement = panel.get("placement") or {}
    from ..graphs import CHILD_NEGATIVE, CHILD_RATING
    pos = [NOVA_QUALITY, count_tags(cards), shot_tags(panel.get("shot"))]
    neg = [NOVA_NEGATIVE]
    if any_child(cards):
        pos.append(CHILD_RATING["nova"])
        neg.append(CHILD_NEGATIVE)
    close = "close" in (panel.get("shot") or "").lower()
    for c in cards:
        back = (placement.get(c.get("name"), {}) or {}).get("facing") == "away"
        tags, n = character_tags(c, back_view=back)
        tags = [_safe_colour(t) for t in tags]
        if close:   # clothes are mostly out of a close-up: said plainly, so their colours don't spill onto the face
            tags = [GARMENT_WEIGHT.sub(r"\1", t) for t in tags]
        pos += tags
        neg += n
        if (c.get("avoid") or "").strip():   # colours this character drifted to before
            neg.append(c["avoid"])
    if not cards:
        neg.append("1girl, 1boy, people")
    # the things the moment needs and what the people do, from Gemma's reading of the panel: the repaint drew a
    # brass lantern as a yellow cup when only the layout's sentences named it (card test, 26 Nov 2026)
    read = panel.get("read") or {}
    for t in [*(read.get("doing") or [])[:2], *(read.get("things") or [])[:4]]:
        t = " ".join(str(t).replace("(", "").replace(")", "").replace(":", " ").split()).lower()[:40]
        if t:
            pos.append(f"({t}:1.2)")
    # the place in words the model knows (a card test drew "the quay, evening" as a golden field)
    for t in (read.get("place") or [])[:3]:
        t = " ".join(str(t).replace("(", "").replace(")", "").replace(":", " ").split()).lower()[:30]
        if t:
            pos.append(f"({t}:1.1)")
    setting = (panel.get("setting") or "").strip().rstrip(".")
    if setting:
        pos.append(setting.lower())
    if panel.get("lighting"):
        pos.append(panel["lighting"].strip().rstrip(".").lower())
    if style_tags:
        pos.append(style_tags)
    seen, negs = set(), []
    for part in ", ".join(neg).split(","):
        if part.strip() and part.strip() not in seen:
            seen.add(part.strip())
            negs.append(part.strip())
    return ", ".join(p for p in pos if p), ", ".join(negs)


def anima_sentences(text: str, cards: list[dict], panel: dict | None = None) -> str:
    """The rules for Anima's sentence prompt: a bald crown and the age said, back views said as 'face not visible'."""
    from ..graphs import ANIMA_QUALITY
    extra = []
    placement = (panel or {}).get("placement") or {}
    for c in cards:
        age = card_age(c)
        if (c.get("read") or {}).get("bald_top"):
            extra.append(f"{c.get('name')} is bald on top of the head.")
        if age is not None and age >= 40:
            extra.append(f"{c.get('name')} is {age} years old.")
        if (placement.get(c.get("name"), {}) or {}).get("facing") == "away":
            extra.append(f"{c.get('name')} is seen from behind, face not visible.")
    from ..graphs import CHILD_RATING
    quality = ANIMA_QUALITY.replace("best quality", f"best quality, {CHILD_RATING['anima']}", 1) if any_child(cards) else ANIMA_QUALITY
    return " ".join([quality, text] + extra)


def card_age(card: dict) -> int | None:
    if isinstance(card.get("age"), (int, float)):
        return int(card["age"])
    if isinstance((card.get("read") or {}).get("age"), (int, float)):
        return int(card["read"]["age"])
    return _age(" ".join(str(card.get(k) or "") for k in ("age", "appearance", "face", "description", "look")))


def any_child(cards: list[dict]) -> bool:
    """A character under 18, by the age on their card."""
    return any((card_age(c) or 99) < 18 for c in cards)


def anima_negative(cards: list[dict]) -> str:
    from ..graphs import ANIMA_NEGATIVE, CHILD_NEGATIVE
    return f"{ANIMA_NEGATIVE}, {CHILD_NEGATIVE}" if any_child(cards) else ANIMA_NEGATIVE


def style_weight(cards: list[dict], base: float = 1.0) -> float:
    """Older people keep their age better with a lighter series style."""
    for c in cards:
        age = _age(" ".join(str(c.get(k) or "") for k in ("appearance", "face")))
        if age is not None and age >= 40:
            return min(base, 0.5)
    return base
