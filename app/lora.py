"""LoRA for a character or a style: training set, captions, package for HBL,
test grid and "Try again".

Training itself runs on HBL in AI Toolkit (the PCs share nothing; you carry the
package over). The package holds the pictures, one caption file per picture,
Vyru's training settings and an AI Toolkit config for the model family the LoRA
will run on (Nova Anime XL for an anime series, MOSS for realistic work).

The recipe from your earlier manhwa pipeline (22 Nov 2026): 18–30 approved
pictures with varied angles, expressions, distances and outfits (waist-up views
drawn full length and cropped to the top 60 %); rank 32, alpha 32, learning rate
0.0001, 1,250 steps saved every 250 (past 1,250: pale hair streaks and stray
earrings; half the learning rate learned too slowly). Captions name what may
change (pose, outfit, background, light, style) and never the face; traits that
must never change (a bald head, a scar) are left OUT so the trigger word learns
them. Tests use real panels, not the trainer's samples: each saved version
against no LoRA and the sheet, then eight hard prompts; it passes when the face
reads right in 7 of 8.

Try again never repeats: it works out the likely cause from the test grid,
changes one thing and says what. After three failed tries it stops and explains.
"""
from __future__ import annotations

import json
import re
import shutil
import time
import zipfile
from pathlib import Path

from PIL import Image

MAX_TRIES = 3
BASE_SETTINGS = {"rank": 32, "alpha": 32, "steps": 1250, "save_every": 250, "test_steps": 250, "learning_rate": 1e-4,
                 "resolution": 1024, "batch_size": 1, "caption_dropout": 0.05, "strength": 1.0}
MIN_PICTURES, MAX_PICTURES = 18, 30
HARD_PROMPTS = [   # the face must read right in 7 of these 8
    ("action", "in the middle of a fast action move, full body, dynamic pose"),
    ("two people", "talking with another made-up person, medium shot, both faces visible"),
    ("small in frame", "small in the frame, standing in a wide made-up street"),
    ("coloured light", "lit by strong red and blue neon light at night"),
    ("new outfit", "wearing a plain grey winter coat and a scarf"),
    ("profile", "seen in profile, looking to the side"),
    ("back view", "seen from behind, looking over the shoulder"),
    ("comic beat", "with a big comic expression of surprise"),
]
FACE_CAPTION = re.compile(r"\b(face|eyes?|eyebrows?|nose|mouth|lips|cheeks?|jaw|chin|freckles|eyelashes|"
                          r"(?:\w+ )?skin)\b", re.I)
VIEW_WORDS = ("front view", "side view", "three-quarter view", "back view", "close-up portrait")


def trigger_word(name: str, series: str = "") -> str:
    """A rare token made from the name and the series ('Mira Vale', 'Harbour' -> 'mrvl_hrbr'), so it doesn't clash
    with ordinary words and two series' characters of the same name stay apart."""
    def squeeze(text, n):
        letters = re.sub(r"[^a-z]", "", text.lower())
        return (letters[:1] + re.sub(r"[aeiou]", "", letters[1:]))[:n]
    core = squeeze(name, 5) or "chr"
    tag = squeeze(series, 4) or "vyru"
    return f"{core}_{tag}"


def no_face_words(text: str) -> str:
    """Captions never describe the face (the LoRA must learn it, not read it)."""
    parts = [p.strip() for p in re.split(r",\s*", text or "")]
    return ", ".join(p for p in parts if p and not FACE_CAPTION.search(p))


def waist_up(path: Path, out: Path) -> Path:
    """A waist-up training picture: the full-length drawing cropped to its top 60 %."""
    with Image.open(path) as im:
        im = im.convert("RGB")
        im.crop((0, 0, im.width, int(im.height * 0.6))).save(out)
    return out


def strip_fixed(text: str, fixed: list[str]) -> str:
    """Take never-changing traits out of a caption ("bald", "scar over the left eye")."""
    out = text
    for t in fixed or []:
        t = t.strip()
        if t:
            out = re.sub(re.escape(t), "", out, flags=re.I)
    out = re.sub(r"\s*,\s*(,\s*)+", ", ", out)
    return re.sub(r"\s{2,}", " ", out).strip(" ,.")


def character_caption(trigger: str, card: dict, view: str = "", extra: str = "") -> str:
    """Trigger word + what may change (outfit, view, setting); fixed traits are learned, not written."""
    parts = [trigger]
    if view:
        parts.append(view)
    outfit = strip_fixed(card.get("outfit", ""), card.get("fixed_traits") or [])
    if outfit:
        parts.append("wearing " + outfit)
    if extra:
        parts.append(strip_fixed(extra, card.get("fixed_traits") or []))
    return no_face_words(", ".join(p for p in parts if p)) or trigger


def style_caption(trigger: str, content: str = "") -> str:
    return f"{trigger} style" + (f", {content}" if content else "")


def pick_images(paths: list[str], minimum: int = MIN_PICTURES, maximum: int = MAX_PICTURES) -> tuple[list[str], list[str]]:
    """The usable training pictures: existing, at least 512 px, no exact duplicates. Returns (kept, notes)."""
    kept, seen, notes = [], set(), []
    for p in paths:
        f = Path(p)
        if not f.is_file():
            continue
        try:
            with Image.open(f) as im:
                w, h = im.size
                small = im.convert("L").resize((16, 16))
                key = bytes(small.tobytes())
        except OSError:
            notes.append(f"{f.name}: not a picture")
            continue
        if min(w, h) < 512:
            notes.append(f"{f.name}: too small ({w}×{h})")
            continue
        if key in seen:
            continue
        seen.add(key)
        kept.append(str(f))
        if len(kept) >= maximum:
            break
    if len(kept) < minimum:
        notes.append(f"Only {len(kept)} usable pictures; at least {minimum} make a steady LoRA (18–30 with varied "
                     "angles, expressions, distances and outfits). Accept a few more pictures of it first.")
    return kept, notes


def split_sheet(sheet: Path, folder: Path, views: int = 3) -> list[str]:
    """Cut a turnaround sheet (views in a row) into separate pictures, each padded to a square."""
    folder.mkdir(parents=True, exist_ok=True)
    out = []
    with Image.open(sheet) as im:
        im = im.convert("RGB")
        w, h = im.size
        step = w // max(views + 1, 1)  # sheets show the views plus a face close-up
        for k in range(views + 1):
            part = im.crop((k * step, 0, min(w, (k + 1) * step), h))
            side = max(part.size)
            square = Image.new("RGB", (side, side), (255, 255, 255))
            square.paste(part, ((side - part.width) // 2, (side - part.height) // 2))
            square = square.resize((1024, 1024), Image.LANCZOS)
            target = folder / f"{sheet.stem}_view{k + 1}.png"
            square.save(target)
            out.append(str(target))
    return out


FAMILY = {   # model family -> AI Toolkit model block and noise schedule
    "nova": ({"name_or_path": "NovaAnimeXL_IL_v19.safetensors", "is_xl": True, "from_hbl_folder": "checkpoints"}, "ddpm"),
    "moss": ({"from_hbl_config": "moss_image"}, "flowmatch"),
}


def ai_toolkit_config(name: str, trigger: str, settings: dict, test: bool = False, family: str = "moss") -> dict:
    """AI Toolkit job config for the family the LoRA will run on (a LoRA only works on its own family)."""
    s = {**BASE_SETTINGS, **settings}
    model, scheduler = FAMILY.get(family, FAMILY["moss"])
    return {"job": "extension", "config": {"name": name + ("_test" if test else ""), "process": [{
        "type": "sd_trainer", "training_folder": "output", "device": "cuda:0", "trigger_word": trigger,
        "network": {"type": "lora", "linear": s["rank"], "linear_alpha": s.get("alpha", s["rank"])},
        "save": {"dtype": "float16", "save_every": s["test_steps"] if test else s["save_every"], "max_step_saves_to_keep": 6},
        "datasets": [{"folder_path": "dataset", "caption_ext": "txt", "caption_dropout_rate": s["caption_dropout"],
                      "resolution": [s["resolution"]]}],
        "train": {"batch_size": s["batch_size"], "steps": s["test_steps"] if test else s["steps"],
                  "lr": s["learning_rate"], "optimizer": "adamw8bit", "gradient_checkpointing": True,
                  "noise_scheduler": scheduler, "dtype": "bf16"},
        "model": model,
        "sample": {"sample_every": s["test_steps"] if test else s["save_every"], "prompts": []},
    }]}}


def test_plan(trigger: str, card_text: str, steps: int, save_every: int) -> list[dict]:
    """The real-panel test: each saved version (and no LoRA) redraws the sheet (seed 21, denoise 0.8, the full
    character text), then the eight hard prompts."""
    versions = [None] + list(range(save_every, steps + 1, save_every))
    plan = []
    for v in versions:
        plan.append({"version": v, "kind": "sheet", "seed": 21, "denoise": 0.8, "prompt": f"{trigger}, {card_text}"})
        for key, words in HARD_PROMPTS:
            plan.append({"version": v, "kind": key, "seed": 41, "prompt": f"{trigger}, {card_text}, {words}"})
    return plan


def passes(results: dict[str, bool]) -> bool:
    """7 of the 8 hard prompts with the face reading right."""
    return sum(1 for k, _ in HARD_PROMPTS if results.get(k)) >= 7


def build_package(out_dir: Path, name: str, kind: str, trigger: str, pictures: list[tuple[str, str]],
                  settings: dict, notes: list[str] | None = None, family: str = "moss",
                  rejects: list[str] | None = None) -> Path:
    """pictures: [(path, caption)]. Writes the dataset, both configs and a manifest, and zips it."""
    work = out_dir / f"{re.sub(r'[^A-Za-z0-9_-]+', '_', name)}_{time.strftime('%Y%m%d-%H%M')}"
    data = work / "dataset"
    data.mkdir(parents=True, exist_ok=True)
    for k, (p, caption) in enumerate(pictures):
        target = data / f"{k + 1:03d}{Path(p).suffix.lower() or '.png'}"
        shutil.copyfile(p, target)
        target.with_suffix(".txt").write_text(caption, encoding="utf-8")
    (work / "config_test.json").write_text(json.dumps(ai_toolkit_config(name, trigger, settings, True, family), indent=1))
    (work / "config.json").write_text(json.dumps(ai_toolkit_config(name, trigger, settings, False, family), indent=1))
    manifest = {"vyru_lora_package": 2, "name": name, "kind": kind, "trigger": trigger, "family": family,
                "pictures": len(pictures), "settings": {**BASE_SETTINGS, **settings}, "notes": notes or [],
                "rejects": rejects or [], "hard_prompts": [k for k, _ in HARD_PROMPTS], "made": time.time()}
    (work / "manifest.json").write_text(json.dumps(manifest, indent=1))
    zip_path = work.with_suffix(".zip")
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as z:
        for f in sorted(work.rglob("*")):
            if f.is_file():
                z.write(f, f.relative_to(work))
    shutil.rmtree(work)
    return zip_path


# ------------------------------------------------------------------ Try again

def diagnose(assessment: dict, history: list[dict], settings: dict) -> dict:
    """One diagnosed change for the next try, from the test grid's assessment:
       likeness (0..1, character check vs references), follows_prompt (0..1, prompt match across the grid),
       fixed_traits_ok (bool), looks_burnt (bool: over-trained look), wrong_base (bool), your note.
    Returns {"stop": bool, "change": str, "why": str, "settings": new settings}."""
    tries = len(history)
    if tries >= MAX_TRIES:
        return {"stop": True, "change": "", "settings": settings,
                "why": ("Three tries didn't give a steady LoRA, so Vyru stops here instead of looping. "
                        + _advice(history))}
    s = {**BASE_SETTINGS, **settings}
    done = {h.get("change") for h in history}
    likeness = float(assessment.get("likeness", 0))
    follows = float(assessment.get("follows_prompt", 0))

    def pick(options):
        for change, why, new in options:
            if change not in done:
                return {"stop": False, "change": change, "why": why, "settings": {**s, **new}}
        return None
    if assessment.get("wrong_base"):
        res = pick([("base model", "The LoRA was trained for another model family; it has to be trained on the family "
                                   "it runs on (Nova Anime XL for the series, MOSS for realistic work).", {})])
        if res:
            return res
    if not assessment.get("fixed_traits_ok", True):
        res = pick([("captions", "A never-changing trait comes and goes: it was still written in some captions, "
                                 "so it was learned as optional. Those words are taken out of every caption.",
                     {"strip_fixed_again": True})])
        if res:
            return res
    if assessment.get("looks_burnt") or (likeness >= 0.6 and follows < 0.5):
        res = pick([("strength", "The pictures look over-done and ignore the prompt: the LoRA is too strong. "
                                 "Strength goes down to 0.75.", {"strength": 0.75}),
                    ("version", "Still over-done at lower strength: an earlier saved version is used (1,000 steps).",
                     {"use_version": 1000})])
        if res:
            return res
    if likeness < 0.6:
        res = pick([("pictures", "The character doesn't look like itself yet: the training set needs more varied "
                                 "pictures (other angles, distances, expressions and outfits). Add or accept a few, then "
                                 "press Try again.", {"need_more": True}),
                    ("steps", "Still not like itself with more pictures: the last saved version (1,250 steps) is used; "
                              "past that, hair goes pale and earrings appear.", {"use_version": 1250}),
                    ("strength", "Still slipping: the LoRA is used a little stronger (1.15).", {"strength": 1.15})])
        if res:
            return res
    if follows < 0.5:
        res = pick([("negative prompt", "The grid ignores parts of the prompt; the test grid now adds a negative "
                                        "prompt against the training backgrounds.", {"negative": "plain white background"})])
        if res:
            return res
    return {"stop": False, "change": "none", "why": "The test grid looks right; nothing needs changing.",
            "settings": s, "good": True}


def _advice(history: list[dict]) -> str:
    changed = ", ".join(h["change"] for h in history if h.get("change")) or "nothing"
    return (f"Tried: {changed}. The usual remaining cause is the pictures themselves: use 18–30 clear pictures "
            "from different angles, with the character alone, and accept only ones that really look right.")
