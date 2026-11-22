"""Characters and style kits: made once, then used every time something is drawn.

Making a character: you describe it, Gemma drafts the card, Vyru draws four
sheet options, you pick one, Vyru adds an expression sheet; the chosen sheet
and the expressions are the character's references. Drawing with a character
uses those pictures (MOSS image edit with the sheet as Picture 1), not only the
words of the card; the character check compares the result with the sheet.

A style kit is a handful of your own frames; drawing with it shows MOSS one of
them as a style reference.
"""
from __future__ import annotations

import json
import re
import shutil
import time
from pathlib import Path

from PIL import Image

from .engine.watchdog import PlainError

CARD_SCHEMA = {"type": "object", "properties": {
    "name": {"type": "string"}, "look": {"type": "string"}, "fixed_traits": {"type": "array", "items": {"type": "string"}},
    "outfit": {"type": "string"}, "age": {"type": "string"}, "notes": {"type": "string"}},
    "required": ["name", "look", "fixed_traits", "outfit"]}

EXPRESSIONS = ("calm", "happy", "angry", "surprised")
MAX_REFERENCES = 3   # MOSS image edit takes up to three pictures well on 12 GB


# ------------------------------------------------------------------ cards

def card_prompt(description: str, fixed: str = "", name: str = "") -> list[dict]:
    return [
        {"role": "system", "content": (
            "You write character cards for an illustrator. Answer in JSON only. Use only what the description "
            "says or clearly implies; where it says nothing, choose plain, ordinary details. 'look' is one "
            "sentence of what can be seen: build, face, hair (style and colour), eyes, skin, age range. "
            "'fixed_traits' are things that must never change (from the description and the never-changing "
            "list). 'outfit' is the usual clothes in one short phrase. No story, no personality essay.")},
        {"role": "user", "content": json.dumps({"description": description, "never_changing": fixed,
                                                "name": name or "(make up a short name if none is given)"})},
    ]


def clean_card(raw: dict, description: str, fixed: str = "", name: str = "") -> dict:
    traits = [t.strip() for t in raw.get("fixed_traits") or [] if isinstance(t, str) and t.strip()]
    for t in re.split(r"[;,\n]", fixed or ""):  # what you called never-changing is always kept
        if t.strip() and t.strip().lower() not in {x.lower() for x in traits}:
            traits.append(t.strip())
    return {"name": (name or str(raw.get("name") or "")).strip()[:60] or "New character",
            "look": str(raw.get("look") or description).strip(), "fixed_traits": traits[:8],
            "outfit": str(raw.get("outfit") or "").strip(), "age": str(raw.get("age") or "").strip(),
            "notes": str(raw.get("notes") or "").strip(), "description": description}


def appearance(card: dict) -> str:
    """The words a sheet is drawn from: look, outfit and the never-changing traits."""
    bits = [card.get("look", "")]
    if card.get("outfit"):
        bits.append("wearing " + card["outfit"])
    if card.get("fixed_traits"):
        bits.append("always " + ", ".join(card["fixed_traits"]))
    return ", ".join(b.strip().rstrip(".") for b in bits if b and b.strip())


# ------------------------------------------------------------------ using characters when drawing

def resolve_characters(app, refs) -> list[dict]:
    """Library characters by id or name -> [{id, name, card, references, loras}]. Unknown names are skipped
    (a text-only person in a scene is fine); a character without a finished sheet has no references."""
    out = []
    for r in refs or []:
        if not r or (isinstance(r, str) and not r.strip()):
            continue
        if isinstance(r, dict) and r.get("references"):
            out.append({"id": r.get("id"), "name": r.get("name", "?"), "card": r.get("card") or {},
                        "references": list(r["references"]), "loras": r.get("loras") or {}})
            continue
        key = r.get("id") or r.get("name") if isinstance(r, dict) else str(r)
        item = app.library.get(key) if key else None
        if not item or item["kind"] != "character":
            hits = [i for i in app.library.search(kind="character") if i["name"].lower() == str(key or "").lower()]
            item = app.library.get(hits[0]["id"]) if hits else None
        if not item:
            continue
        refs_files = [p for role in ("sheet", "reference") for p in item["files"].get(role, []) if Path(p).is_file()]
        out.append({"id": item["id"], "name": item["data"].get("card", {}).get("name") or item["name"],
                    "card": item["data"].get("card", {}), "references": refs_files,
                    "loras": item["data"].get("loras") or {}})
    return out


def resolve_style_kit(app, ref) -> dict | None:
    if not ref:
        return None
    item = app.library.get(ref if isinstance(ref, str) else ref.get("id", ""))
    if not item or item["kind"] != "style_kit":
        return None
    samples = [p for p in item["files"].get("sample", []) if Path(p).is_file()]
    return {"id": item["id"], "name": item["name"], "samples": samples, "words": item["data"].get("words", ""),
            "family": item["data"].get("family")}


def face_closeup(app, sheet: str | Path) -> Path | None:
    """The head and shoulders of the biggest face on a reference sheet, saved beside Vyru's cache (made once per
    sheet). Shown to MOSS next to the sheet for realistic pictures: on the whole sheet the face is small, and an
    older face with glasses drifted (real checks: likeness 0.37-0.40 against a mark of 0.35)."""
    try:
        from .checks import measures as m
        store = app.check_models
        if not store.has("face_detect"):
            return None
        sheet = Path(sheet)
        out = app.paths.cache / "faces" / f"{sheet.stem}-{int(sheet.stat().st_mtime)}.png"
        if out.is_file():
            return out
        img = m.load_rgb(sheet)
        found = m.faces(img, store)
        if not found:
            return None
        f = max(found, key=lambda f: (f["box"][2] - f["box"][0]) * (f["box"][3] - f["box"][1]))
        x0, y0, x1, y1 = f["box"]
        w, h = x1 - x0, y1 - y0
        if w < 64:
            return None   # too small to help
        box = (max(0, int(x0 - 0.6 * w)), max(0, int(y0 - 0.6 * h)), min(img.width, int(x1 + 0.6 * w)),
               min(img.height, int(y1 + 0.9 * h)))
        out.parent.mkdir(parents=True, exist_ok=True)
        img.crop(box).save(out)
        return out
    except Exception:  # noqa: BLE001 - without a close-up the sheet alone is used, as before
        return None


def reference_plan(chars: list[dict], style_kit: dict | None = None, faces: dict | None = None) -> tuple[list[str], str]:
    """Pictures to show MOSS and the sentence that tells it what each one is. One sheet per character
    (the first reference), then one style frame, at most three pictures. faces: {name: close-up} for realistic
    pictures, shown after the sheets when there is room."""
    images, lines = [], []
    for c in chars:
        if c.get("references") and len(images) < MAX_REFERENCES:
            images.append(c["references"][0])
            fixed = c.get("card", {}).get("fixed_traits") or []
            look = appearance(c.get("card") or {})
            lines.append(f"{c['name']} ({look}) must look exactly like the character in Picture {len(images)}: the "
                         f"same face, skin tone, hairstyle, hair colour, eye colour, body shape and outfit"
                         + (f", always {', '.join(fixed)}" if fixed else "") + ". Show them only once." if look else
                         f"{c['name']} must look exactly like the character in Picture {len(images)}: the same face, "
                         f"skin tone, hairstyle, hair colour, eye colour, body shape and outfit"
                         + (f", always {', '.join(fixed)}" if fixed else "") + ". Show them only once.")
    for c in chars:
        close = (faces or {}).get(c["name"])
        if close and len(images) < MAX_REFERENCES - (1 if style_kit and style_kit.get("samples") else 0):
            images.append(str(close))
            lines.append(f"Picture {len(images)} shows {c['name']}'s face up close: keep exactly this face, its age, "
                         "its wrinkles and any glasses or facial hair.")
    if style_kit and style_kit.get("samples") and len(images) < MAX_REFERENCES:
        images.append(style_kit["samples"][0])
        lines.append(f"Draw everything in the same art style, line work and colours as Picture {len(images)}, "
                     "but do not copy its content.")
    if images:
        lines.append("The reference pictures are only references: draw one new single picture of the scene described.")
    return images, " ".join(lines)


def check_characters(chars: list[dict]) -> list[dict]:
    """For the character check: every reference picture of each character."""
    return [{"name": c["name"], "references": c["references"]} for c in chars if c.get("references")]


# ------------------------------------------------------------------ sheet options and the finished sheet

def expression_instruction(card: dict) -> str:
    return ("Make a close-up expression sheet of the character in Picture 1: four head-and-shoulder portraits in a "
            f"row showing {', '.join(EXPRESSIONS[:-1])} and {EXPRESSIONS[-1]} expressions. Keep exactly the same face, "
            "hairstyle, hair colour, eye colour and outfit as Picture 1"
            + (f", always {', '.join(card.get('fixed_traits') or [])}" if card.get("fixed_traits") else "")
            + ". Plain white background, even light, no text, no labels.")


def save_frames(app, frames: list, folder: Path) -> list[str]:
    """Copy your frames into the library (as PNG), each at most 1536 px on its long side."""
    folder.mkdir(parents=True, exist_ok=True)
    from .media import resolve_image
    out = []
    for k, f in enumerate(frames):
        src = resolve_image(app, f)
        with Image.open(src) as im:
            im = im.convert("RGB")
            im.thumbnail((1536, 1536))
            target = folder / f"frame_{k + 1:02d}.png"
            im.save(target)
        out.append(str(target))
    return out


def palette(paths: list[str], n: int = 6) -> list[str]:
    """The main colours of a set of frames, as #rrggbb (for the style kit's card)."""
    strip = Image.new("RGB", (64 * max(1, len(paths)), 64))
    for k, p in enumerate(paths):
        with Image.open(p) as im:
            strip.paste(im.convert("RGB").resize((64, 64)), (64 * k, 0))
    q = strip.quantize(colors=n, method=Image.Quantize.MEDIANCUT)
    pal = q.getpalette()[: n * 3]
    counts = sorted(q.getcolors() or [], reverse=True)
    return ["#%02x%02x%02x" % tuple(pal[i * 3:i * 3 + 3]) for _, i in counts[:n]]


def character_folder(app, cid: str) -> Path:
    return app.paths.library / "characters" / cid


def set_waiting(app, cid: str, state: str) -> None:
    item = app.library.get(cid)
    data = dict(item["data"])
    data["state"] = state
    app.library.update(cid, data=data)


def now() -> float:
    return time.time()


def copy_into(src: str, folder: Path, name: str) -> str:
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / name
    shutil.copyfile(src, target)
    return str(target)
