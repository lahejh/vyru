"""Danbooru tags for Nova Anime XL, and the character prompt rules from your earlier manhwa pipeline.

Anima reads plain sentences (who is where); Nova reads tags. The rules, applied to both:
- outfit colours weighted, e.g. (dark green coat:1.3), and the colours they drift to in the negative;
- tinted hair ends: "two-tone hair, gradient hair, <colour> hair";
- a bald crown is said in both prompts;
- older people: the age in both prompts and "young" in the negative (and a lighter series style, 0.5);
- adult women: "mature female", with "child, petite" in the negative;
- back views: "face not visible", and no face tags;
- face words never go in a negative (they pull the face toward what they name);
- words that draw the wrong thing are replaced (a crown of the head drew a crown; "weapon" drew random weapons).
"""
from __future__ import annotations

import re

COLOURS = ("black", "white", "grey", "gray", "silver", "red", "crimson", "maroon", "orange", "brown", "tan", "beige",
           "cream", "yellow", "gold", "golden", "green", "olive", "teal", "turquoise", "cyan", "blue", "navy", "purple",
           "violet", "lavender", "pink", "magenta")
DRIFT = {   # what each colour tends to come out as instead
    "green": ("teal", "blue"), "olive": ("brown", "green"), "teal": ("blue", "green"), "turquoise": ("blue", "green"),
    "blue": ("purple", "teal"), "navy": ("black", "purple"), "purple": ("blue", "pink"), "violet": ("blue", "pink"),
    "lavender": ("pink", "grey"), "pink": ("red", "purple"), "magenta": ("purple", "red"), "red": ("orange", "pink"),
    "crimson": ("pink", "orange"), "maroon": ("brown", "purple"), "orange": ("red", "yellow"), "yellow": ("orange", "green"),
    "gold": ("orange", "yellow"), "golden": ("orange", "yellow"), "brown": ("orange", "red"), "tan": ("orange", "brown"),
    "beige": ("white", "yellow"), "cream": ("white", "yellow"), "black": ("grey", "navy"), "grey": ("blue", "silver"),
    "gray": ("blue", "silver"), "silver": ("grey", "blue"), "white": ("grey", "cream"), "cyan": ("blue", "green"),
}
GARMENTS = ("coat", "jacket", "shirt", "t-shirt", "blouse", "dress", "skirt", "trousers", "pants", "jeans", "shorts",
            "hoodie", "sweater", "cardigan", "vest", "tunic", "robe", "cloak", "cape", "scarf", "tie", "uniform", "suit",
            "armour", "armor", "boots", "shoes", "sneakers", "gloves", "hat", "cap", "helmet", "belt", "apron", "kimono",
            "hanbok", "overalls", "blazer", "gown", "sash", "collar", "headband")
FACE_WORDS = re.compile(r"\b(face|faces|eyes?|eyebrows?|nose|mouth|lips|teeth|cheeks?|chin|forehead|ears?|expression|"
                        r"smile|freckles|eyelashes)\b", re.I)
AVOID = {   # literal words that draw the wrong thing -> what to say instead
    r"\bcrown of (?:his|her|their|the) head\b": "top of the head", r"\bkettle hat\b": "wide-brimmed steel helmet",
    r"\bleather cap\b": "brown cap", r"\bkeyhole\b": "small lock", r"\bantlers?\b": "branching horns",
    r"\bweapons?\b": "blade",
}
FACE_TAG = re.compile(r"\b(eyes|eyebrows|eyelashes|lips|freckles|smile|mole|scar on (?:his|her|the) (?:cheek|face))\b", re.I)


def replace_avoided(text: str) -> str:
    for pat, instead in AVOID.items():
        text = re.sub(pat, instead, text, flags=re.I)
    return text


def clean_negative(text: str) -> str:
    """No face words in a negative: each comma-separated part that names a face part is left out."""
    parts = [p.strip() for p in (text or "").split(",")]
    return ", ".join(p for p in parts if p and not FACE_WORDS.search(p))


def _age(text: str) -> int | None:
    from .panels import age_of
    return age_of(text)


def gender_of(text: str) -> str | None:
    t = (text or "").lower()
    if re.search(r"\b(woman|girl|female|lady|she|her|mother|queen|princess)\b", t):
        return "f"
    if re.search(r"\b(man|boy|male|gentleman|he|his|father|king|prince)\b", t):
        return "m"
    return None


# colour words that are also Danbooru tags for food or fluids: in a close-up, "(cream shirt:1.3)" put white drops
# on a woman's face (a real check, 23 Nov 2026), so these colours are said another way in tags
TAG_COLOUR = {"cream": "beige"}


def _safe_colour(tag: str) -> str:
    return re.sub(r"\b(" + "|".join(TAG_COLOUR) + r")\b", lambda m: TAG_COLOUR[m.group(1).lower()], tag, flags=re.I)


def outfit_tags(text: str) -> tuple[list[str], list[str]]:
    """Weighted '(colour garment:1.3)' tags and the drift colours of the same garments for the negative."""
    tags, drift = [], []
    pat = re.compile(r"\b((?:(?:dark|light|pale|deep|bright)[\s-])?(" + "|".join(COLOURS) + r"))[\s-]+(?:[a-z-]+\s+){0,2}?("
                     + "|".join(GARMENTS) + r")s?\b", re.I)
    for m in pat.finditer(text or ""):
        colour, base, garment = m.group(1).lower(), m.group(2).lower(), m.group(3).lower()
        tag = _safe_colour(f"({colour} {garment}:1.3)")
        if tag not in tags:
            tags.append(tag)
            drift += [f"{d} {garment}" for d in DRIFT.get(base, ()) if f"{d} {garment}" not in drift]
    return tags, drift


def hair_tags(text: str) -> list[str]:
    t = (text or "").lower()
    out = []
    if re.search(r"\bbald\b", t):
        out += ["bald"] + (["bald crown"] if re.search(r"crown|top of (?:the|his|her) head|thinning", t) else [])
    m = re.search(r"\b((?:(?:dark|light|pale|jet|ash|platinum|silver|strawberry)[\s-])?(?:" + "|".join(COLOURS)
                  + r"|blond|blonde|auburn|chestnut))[\s-]+(?:[a-z-]+\s+){0,2}?hair\b", t)
    if m:
        out.append(f"{m.group(1).replace('jet ', '').replace('jet-', '')} hair".replace("blonde", "blond"))
    for length in ("very short", "short", "medium", "long", "very long"):
        if re.search(rf"\b{length}\b[^.]*?\bhair\b", t):
            out.append(f"{length} hair")
            break
    for style_word in ("ponytail", "braid", "twintails", "bun", "bob cut", "messy hair", "spiked hair", "undercut"):
        if style_word in t and style_word not in " ".join(out):
            out.append(style_word)
    ends = re.search(r"\b(?:tips|ends|streaks?|highlights?) (?:of |in )?(" + "|".join(COLOURS) + r")\b|\b("
                     + "|".join(COLOURS) + r")[\s-](?:tips|ends|streaks?|highlights?)\b|two-tone", t)
    if ends:
        tint = ends.group(1) or ends.group(2)
        out += ["two-tone hair", "gradient hair"] + ([f"{tint} hair"] if tint and f"{tint} hair" not in out else [])
    return out


def character_tags(card: dict, back_view: bool = False) -> tuple[list[str], list[str]]:
    """(tags, negative tags) for one character, from their saved tags or their appearance words."""
    look = replace_avoided(" ".join(x for x in (card.get("appearance"), card.get("face")) if x))
    age = _age(look)
    gender = gender_of(look)
    tags = [t.strip() for t in (card.get("tags") or "").split(",") if t.strip()]
    neg = []
    if not tags:   # (how many girls and boys is said once for the panel, in count_tags)
        tags += hair_tags(look)
        eyes = re.search(r"\b(" + "|".join(COLOURS) + r"|hazel|amber)\s+(?:[a-z-]+\s+)?eyes\b", look, re.I)
        if eyes and not back_view:
            tags.append(f"{eyes.group(1).lower()} eyes")
        skin = re.search(r"\b(dark|tan|tanned|brown|olive|pale|fair)\b[^.,;]{0,20}\bskin\b", look, re.I)
        if skin:
            tags.append({"tanned": "tan", "fair": "pale skin", "pale": "pale skin"}.get(skin.group(1).lower(),
                        f"{skin.group(1).lower()} skin"))
        outfit, drift = outfit_tags(look)
        tags += outfit
        neg += drift
    if age is not None and age >= 18:
        if gender == "f":
            tags.append("mature female")
            neg += ["child", "petite"]
        elif gender == "m" and age >= 30:
            tags.append("mature male")
    if age is not None and age >= 40:
        tags.append(f"{age // 10 * 10}s" if age < 60 else "old")
        neg.append("young")
    if back_view:
        tags = [t for t in tags if not FACE_TAG.search(t)] + ["from behind", "face not visible"]
    return tags, neg


GARMENT_WEIGHT = re.compile(r"^\(([^:()]+):1\.\d+\)$")


SHOT_TAGS = (("extreme close", "extreme close-up"), ("close", "close-up, portrait"), ("medium", "upper body"),
             ("full", "full body"), ("wide", "wide shot, scenery"), ("bird", "from above, wide shot"),
             ("low", "from below"), ("over-the-shoulder", "over the shoulder"))


def shot_tags(shot: str) -> str:
    s = (shot or "medium").lower()
    return next((t for k, t in SHOT_TAGS if k in s), "upper body")


def count_tags(cards: list[dict]) -> str:
    girls = sum(1 for c in cards if gender_of(" ".join(str(c.get(k) or "") for k in ("appearance", "face"))) == "f")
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
    pos = [NOVA_QUALITY, count_tags(cards), shot_tags(panel.get("shot"))]
    neg = [NOVA_NEGATIVE]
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
    setting = replace_avoided((panel.get("setting") or "").strip().rstrip("."))
    if setting:
        pos.append(setting.lower())
    if panel.get("lighting"):
        pos.append(replace_avoided(panel["lighting"].strip().rstrip(".").lower()))
    if style_tags:
        pos.append(style_tags)
    seen, negs = set(), []
    for part in ", ".join(neg).split(","):
        if part.strip() and part.strip() not in seen:
            seen.add(part.strip())
            negs.append(part.strip())
    return ", ".join(p for p in pos if p), clean_negative(", ".join(negs))


def anima_sentences(text: str, cards: list[dict], panel: dict | None = None) -> str:
    """The rules for Anima's sentence prompt: avoided words replaced, a bald crown and the age said, back views
    said as 'face not visible'."""
    from ..graphs import ANIMA_QUALITY
    extra = []
    placement = (panel or {}).get("placement") or {}
    for c in cards:
        look = " ".join(str(c.get(k) or "") for k in ("appearance", "face"))
        age = _age(look)
        if re.search(r"\bbald\b", look, re.I):
            extra.append(f"{c.get('name')} is bald on top of the head.")
        if age is not None and age >= 40:
            extra.append(f"{c.get('name')} is {age} years old.")
        if (placement.get(c.get("name"), {}) or {}).get("facing") == "away":
            extra.append(f"{c.get('name')} is seen from behind, face not visible.")
    return replace_avoided(" ".join([ANIMA_QUALITY, text] + extra))


def style_weight(cards: list[dict], base: float = 1.0) -> float:
    """Older people keep their age better with a lighter series style."""
    for c in cards:
        age = _age(" ".join(str(c.get(k) or "") for k in ("appearance", "face")))
        if age is not None and age >= 40:
            return min(base, 0.5)
    return base
