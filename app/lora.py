"""LoRA for a character or a style: training set, captions, package for HBL,
test grid and "Try again".

Training itself runs on HBL in AI Toolkit (the PCs share nothing; you carry the
package over). The package holds the pictures, one caption file per picture,
Vyru's training settings and an AI Toolkit config whose model section is taken
from your own last MOSS training config on HBL (Vyru on HBL fills it in).

Captions: for a character, traits that must never change (a bald head, a scar)
are left OUT of the captions, so the LoRA learns them as part of the trigger
word. For a style, many frames and short captions of the content only.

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
BASE_SETTINGS = {"rank": 16, "steps": 1600, "test_steps": 200, "learning_rate": 1e-4, "resolution": 1024,
                 "batch_size": 1, "caption_dropout": 0.05, "strength": 1.0}
VIEW_WORDS = ("front view", "side view", "three-quarter view", "back view", "close-up portrait")


def trigger_word(name: str) -> str:
    """A rare token made from the name, so it doesn't clash with ordinary words ('Mira Vale' -> 'mrvl_vyru')."""
    letters = re.sub(r"[^a-z]", "", name.lower())
    core = (letters[:1] + re.sub(r"[aeiou]", "", letters[1:]))[:5] or "chr"
    return f"{core}_vyru"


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
    return ", ".join(p for p in parts if p)


def style_caption(trigger: str, content: str = "") -> str:
    return f"{trigger} style" + (f", {content}" if content else "")


def pick_images(paths: list[str], minimum: int = 8, maximum: int = 40) -> tuple[list[str], list[str]]:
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
        notes.append(f"Only {len(kept)} usable pictures; at least {minimum} make a steady LoRA. "
                     "Accept a few more pictures of it first.")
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


def ai_toolkit_config(name: str, trigger: str, settings: dict, test: bool = False) -> dict:
    """AI Toolkit job config. The model block is filled on HBL from your own last MOSS config."""
    s = {**BASE_SETTINGS, **settings}
    return {"job": "extension", "config": {"name": name + ("_test" if test else ""), "process": [{
        "type": "sd_trainer", "training_folder": "output", "device": "cuda:0", "trigger_word": trigger,
        "network": {"type": "lora", "linear": s["rank"], "linear_alpha": s["rank"]},
        "save": {"dtype": "float16", "save_every": s["test_steps"] if test else 400, "max_step_saves_to_keep": 4},
        "datasets": [{"folder_path": "dataset", "caption_ext": "txt", "caption_dropout_rate": s["caption_dropout"],
                      "resolution": [s["resolution"]]}],
        "train": {"batch_size": s["batch_size"], "steps": s["test_steps"] if test else s["steps"],
                  "lr": s["learning_rate"], "optimizer": "adamw8bit", "gradient_checkpointing": True,
                  "noise_scheduler": "flowmatch", "dtype": "bf16"},
        "model": {"from_hbl_config": "moss_image"},
        "sample": {"sample_every": s["test_steps"] if test else 400, "prompts": []},
    }]}}


def build_package(out_dir: Path, name: str, kind: str, trigger: str, pictures: list[tuple[str, str]],
                  settings: dict, notes: list[str] | None = None) -> Path:
    """pictures: [(path, caption)]. Writes the dataset, both configs and a manifest, and zips it."""
    work = out_dir / f"{re.sub(r'[^A-Za-z0-9_-]+', '_', name)}_{time.strftime('%Y%m%d-%H%M')}"
    data = work / "dataset"
    data.mkdir(parents=True, exist_ok=True)
    for k, (p, caption) in enumerate(pictures):
        target = data / f"{k + 1:03d}{Path(p).suffix.lower() or '.png'}"
        shutil.copyfile(p, target)
        target.with_suffix(".txt").write_text(caption, encoding="utf-8")
    (work / "config_test.json").write_text(json.dumps(ai_toolkit_config(name, trigger, settings, True), indent=1))
    (work / "config.json").write_text(json.dumps(ai_toolkit_config(name, trigger, settings), indent=1))
    manifest = {"vyru_lora_package": 1, "name": name, "kind": kind, "trigger": trigger, "base": "moss_image",
                "pictures": len(pictures), "settings": {**BASE_SETTINGS, **settings}, "notes": notes or [],
                "made": time.time()}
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
        res = pick([("base model", "The LoRA was trained for another model family; it has to be trained on MOSS.", {})])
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
                    ("steps", "Still over-done at lower strength: training stops earlier (two thirds of the steps).",
                     {"steps": int(s["steps"] * 2 / 3)})])
        if res:
            return res
    if likeness < 0.6:
        res = pick([("steps", "The character doesn't look like itself yet: under-trained. Steps go up by half.",
                     {"steps": int(s["steps"] * 1.5)}),
                    ("pictures", "More steps didn't help: the training set needs more varied pictures (other "
                                 "angles and lights). Add or accept a few, then press Try again.", {"need_more": True}),
                    ("rank", "The look still slips: a larger LoRA (rank 32) can hold more detail.", {"rank": 32})])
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
    return (f"Tried: {changed}. The usual remaining cause is the pictures themselves: use 15–30 clear pictures "
            "from different angles, with the character alone, and accept only ones that really look right.")
