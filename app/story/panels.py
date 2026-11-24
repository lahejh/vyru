"""Panels: tidying the storyboard Gemma writes, and turning each panel into a drawing prompt.

Ported from Manhwa Studio 1.0 (panel_prompt, the cast lines, ages, placement, at most three bubbles a
panel, long lines split). The style words now come from Vyru's style kits (prompts.style_words).
"""
import re

from ..prompts import EXTRA_NEGATIVE, FRAME, NO_TEXT, PEOPLE_NEGATIVE
from .store import find_character, norm

_PEOPLE_WORDS = re.compile(r"\b(face|faces|hair|expressions?|adults?|armou?r|metal|costumes?|clothing|skin|eyes)\b", re.I)


def place_words(position, facing):
    pos = {"left": "on the left", "center": "in the centre", "right": "on the right",
           "background": "in the background"}.get(position or "", "")
    face = {"left": "facing left", "right": "facing right", "viewer": "facing the viewer",
            "away": "seen from behind"}.get(facing or "", "")
    return ", ".join(x for x in (pos, face) if x)


def age_of(text):
    """Age from a character card ("24-year-old", "about 19", "in his 30s", "aged 40"), or None."""
    t = (text or "").lower()
    for pat in (r"(\d{1,2})[\s-]*(?:year|yr)s?[\s-]*old", r"\baged?\s+(\d{1,2})\b", r"\babout\s+(\d{1,2})\b"):
        m = re.search(pat, t)
        if m:
            return int(m.group(1))   # (an 8-year-old is 8: only the decade words below are tens)
    for pat in (r"\bin (?:his|her|their) (\d)0s\b", r"\bearly (\d)0s\b", r"\bmid[\s-]?(\d)0s\b", r"\blate (\d)0s\b"):
        m = re.search(pat, t)
        if m:
            return int(m.group(1)) * 10
    return None


def style_without_people(style):
    """For empty establishing shots: drop face, hair and costume words from the style block."""
    style = re.sub(r"\s+on the characters\b", "", style.strip().rstrip("."))
    parts = [x.strip() for x in re.split(r",\s*", style)]
    return ", ".join(x for x in parts if not _PEOPLE_WORDS.search(x))


def technique_line(style):
    if re.search(r"ink[- ]wash|murim|martial", style or "", re.I):
        return "Brush-stroke energy trails for the martial technique."
    return "The power is drawn as a few simple flat-colour effect shapes."


def panel_prompt(style, panel, cast, change=""):
    """Order: scene and shot, characters, style, the scene's light, ending.
    cast: list of (name, look, place, age, face)."""
    shot = (panel.get("shot") or "medium").lower()
    close = "close" in shot
    wide = "wide" in shot or "bird" in shot
    action = (panel.get("action") or "").strip()
    setting = (panel.get("setting") or "").strip().rstrip(".")
    wash = (panel.get("wash") or "").strip().rstrip(".") or "soft muted colours taken from the scene's light"
    parts = []
    if not cast:  # nobody in the picture
        if close:
            parts += [f"{shot.capitalize()} shot, no people.", action,
                      f"Background: a plain flat wash of {wash}, with no objects."]
        else:
            parts += ["Empty scene with no people.", f"{shot.capitalize()} shot of {setting}." if setting else
                      f"{shot.capitalize()} shot.", action, "Drawn with simple flat shapes and very little texture."]
        style_text = style_without_people(style)
    else:
        parts += [f"{shot.capitalize()} shot.", action]
        if close:
            parts.append(f"Background: a plain flat wash of {wash}, with no objects.")
        elif wide:
            parts.append(f"Background: {setting or 'the place'}, drawn with simple flat shapes and very little texture.")
        else:
            parts.append(f"Against a plain flat background of {wash}, with only a faint flat silhouette of "
                         f"{setting or 'the place'}.")
        parts.append(" ".join(f"{name}" + (f" ({place})" if place else "") + ": "
                              + ((face if (close and face) else look).strip().rstrip(".")) + "."
                              for name, look, place, age, face in cast))
        crowd = bool((panel.get("read") or {}).get("crowd")) or any(name == "Unnamed person" for name, *_ in cast)
        if not crowd:
            n = len(cast)
            humans = all(age is not None for _, _, _, age, _ in cast)
            if n == 1:
                line = "Only one person in the picture, shown once"   # positive words only (see prompts.scene_prompt)
            else:
                word = "people" if humans else "figures"
                line = f"Exactly {'two' if n == 2 else n} {word} in the picture, each appearing only once"
            parts.append(line + ".")
        parts.append("Characters look at each other or at what they react to, not at the camera"
                     + (" unless they face the viewer." if any("viewer" in pl for _, _, pl, _, _ in cast) else "."))
        style_text = style.strip().rstrip(".")
    if panel.get("technique"):
        parts.append(technique_line(style))
    parts.append(style_text + ".")
    if panel.get("lighting"):
        parts.append(f"Lighting: {panel['lighting'].strip().rstrip('.')}"
                     + ("; the same light tints skin and hair." if cast else "."))
    if panel.get("mood"):
        parts.append(f"Mood: {panel['mood'].strip().rstrip('.')}.")
    if change:
        parts.append("Important: " + change.strip())
    parts += [FRAME, "" if (panel.get("read") or {}).get("text_wanted") else NO_TEXT]   # text only when the words ask
    return " ".join(x for x in parts if x)


def panel_negative(base, cast):
    neg = [base.strip().rstrip(",")] if base.strip() else []
    neg.append(EXTRA_NEGATIVE)  # Vyru's proven lines: no comic page, no duplicates, no text
    if not cast:
        neg.append(PEOPLE_NEGATIVE)
    return ", ".join(neg)


def close_up_face(face: str, skin: str) -> str:
    """The close-up words keep the skin tone of the full look (a real check: a woman with warm, toasted-almond
    skin came out pale in every close-up, because her face line didn't say it). skin: the card's skin words as
    Gemma read them."""
    face = face.strip()
    if not face or "skin" in face.lower() or not (skin or "").strip():
        return face
    skin = skin.strip().rstrip(".")
    return face.rstrip(".") + f"; {skin}{'' if 'skin' in skin.lower() else ' skin'}."


def cast_for(chars, panel):
    """Who is in a panel, as (name, look, place, age, face) for the prompt. What the scene says about them right now
    (wet hair, a bleeding cut) comes first and replaces their usual look where the two differ; a state the story
    started earlier carries on until the story ends it (or you press End this now); scars stay."""
    cast = []
    placement = panel.get("placement") or {}
    looks = {norm(x.get("name", "")): (x.get("now") or "").strip() for x in panel.get("looks") or [] if isinstance(x, dict)}
    for name in panel.get("characters", []):
        c = find_character(chars, name)
        pl = placement.get(name) or {}
        place = place_words(pl.get("position"), pl.get("facing"))
        if c and c.get("appearance"):
            look = re.sub(r"^\s*" + re.escape(c["name"]) + r"\s*[:\-–]\s*", "", c["appearance"])
            now = looks.get(norm(name)) or looks.get(norm(c["name"])) or (c.get("look_now") or "").strip()
            marks = [m for m in c.get("marks") or [] if m]
            if marks:
                look = look.rstrip(". ") + ". Always: " + "; ".join(marks)
            if now:
                look = f"Right now: {now.rstrip('.')} (this replaces their usual look where the two differ). Usually: " + look
            age = age_of(c["appearance"]) or age_of(c.get("face")) or age_of(c.get("description"))
            face = close_up_face(c.get("face") or "", (c.get("read") or {}).get("skin") or "")
            if now and face:
                face = f"Right now: {now.rstrip('.')}. " + face
            cast.append((c["name"], look, place, age, face))
        elif name:
            now = looks.get(norm(name))
            cast.append(("Unnamed person" if norm(name) in ("unnamed", "unknown", "extra") else name,
                         (f"{now}; " if now else "") + "a background character in plain clothes drawn as simple flat shapes",
                         place, None, ""))
    return cast


# ------------------------------------------------------------ panel script clean-up (no Gemma needed)
TYPES = {"speech", "thought", "shout", "monologue", "threat", "narration", "caption", "system", "sfx"}


def _split_long(text, limit=18):
    """Bubbles stay short: split a long line at sentence ends into pieces of about `limit` words."""
    if len(text.split()) <= limit + 4:
        return [text]
    sentences = re.split(r"(?<=[.!?…])\s+", text)
    out, cur = [], ""
    for snt in sentences:
        if cur and len((cur + " " + snt).split()) > limit:
            out.append(cur)
            cur = snt
        else:
            cur = (cur + " " + snt).strip()
    if cur:
        out.append(cur)
    return out


def normalise_panels(raw, chars):
    out, setting, lighting, wash = [], "", "", ""
    for pn in raw:
        action = (pn.get("action") or "").strip()
        dialogue = []
        for d in pn.get("dialogue", []) or []:
            text = re.sub(r"\s+", " ", (d.get("text") or "")).strip().strip('"')
            if not text:
                continue
            kind = d.get("type") if d.get("type") in TYPES else "speech"
            spk = (d.get("speaker") or "").strip()
            c = find_character(chars, spk)
            for piece in _split_long(text):
                dialogue.append({"speaker": c["name"] if c else ("" if kind in ("narration", "caption", "system", "sfx") else spk),
                                 "type": kind, "text": piece[:240]})
        if not action and not dialogue:
            continue
        names, placement = [], {}
        for entry in pn.get("characters", []) or []:
            if isinstance(entry, dict):
                name, pos, face = entry.get("name") or "", entry.get("position") or "", entry.get("facing") or ""
            else:
                name, pos, face = entry or "", "", ""
            c = find_character(chars, name)
            nm = c["name"] if c else (name or "").strip()  # keep unknown names, so a later fix can still match them
            if nm and nm not in names:
                names.append(nm)
                placement[nm] = {"position": pos, "facing": face}
        scene_change = bool(pn.get("scene_change")) or not out
        if (pn.get("setting") or "").strip():
            setting = pn["setting"].strip()
        if (pn.get("lighting") or "").strip() and (scene_change or not lighting):
            lighting = pn["lighting"].strip()  # one colour plan per scene
        if (pn.get("wash") or "").strip() and (scene_change or not wash):
            wash = pn["wash"].strip()
        shot = (pn.get("shot") or "medium").strip().lower()
        shape = pn.get("shape") if pn.get("shape") in ("tall", "wide", "square") else \
            ("wide" if "wide" in shot or "bird" in shot else "tall" if "full" in shot or "low" in shot else "square")
        base = {"scene_change": scene_change, "flashback": bool(pn.get("flashback")), "shape": shape, "shot": shot, "setting": setting, "lighting": lighting, "wash": wash,
                "characters": names, "placement": placement, "technique": bool(pn.get("technique")),
                "action": action or "A reaction moment.",
                "mood": (pn.get("mood") or "").strip(), "versions": [], "chosen": 0}
        chunks = [dialogue[k:k + 3] for k in range(0, len(dialogue), 3)] or [[]]
        for j, chunk in enumerate(chunks):  # at most 3 bubbles per panel: overflow becomes a follow-up close-up
            panel = dict(base, dialogue=chunk, versions=[])
            if j > 0:
                panel.update({"scene_change": False, "shot": "close-up", "shape": "square",
                              "action": action + " A moment later, closer on the speaker."})
            out.append(panel)
    for k, panel in enumerate(out):
        panel["id"] = f"p{k + 1:02d}"
    return out
