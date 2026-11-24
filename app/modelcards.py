"""Model cards, and how Vyru picks a model for a job (asked for 22 Nov 2026).

One card per model Vyru knows how to drive: what it does, what it is good and weak at, the settings its makers
ship in ComfyUI's own example workflow, whether it fits the 12 GB card, and its download (only after your OK).
Chains are cards for proven steps in a row (Anima places the people, Nova Anime XL draws them clean).

Picking, in this order: your own pick; the look locked for a series in its look test; the look you picked in a
look test for that kind of picture; then fixed rules per kind of job and style. Gemma only chooses between models
the rules leave level, from the cards, and says why. A model must be installed and have passed its quick test on
this PC before it is offered. Every result keeps which model drew it and why.
"""
from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from pathlib import Path

from .downloads import Item

def family(style: str | None) -> str:
    """realistic, anime, painted, cartoon or other: Vyru's own styles by name, any other by what its words mean."""
    from .checks.marks import style_kind
    return style_kind(style)


@dataclass
class Card:
    id: str
    name: str
    does: tuple            # picture, layout, repaint, edit, reference, video, lipsync, sound, upscale, cutout, smooth
    styles: tuple          # style families it is good at ("any" = all)
    good_at: str
    weak_at: str
    files: tuple           # model files that must be in ComfyUI's models folder
    settings: dict         # from the makers' ComfyUI example workflow (or the proven pipeline it came from)
    prompt: str            # "sentences" or "tags"
    fits: str              # "fits" (all on the card), "slow" (spills into memory), "too big"
    size_gb: float
    recipe: str            # where the settings come from
    licence: str
    used_by: str = ""
    base: bool = False     # part of the set Vyru was built and tested with
    item: Item | None = None
    extra: dict = field(default_factory=dict)


CARDS: list[Card] = [
    Card("moss", "MOSS Image", ("picture", "edit", "reference", "restyle"), ("realistic", "painted", "cartoon", "other"),
         "long plain-English descriptions, realistic pictures, every kind of edit (fix a spot, extend, restyle, outfits)",
         "anime and webtoon line art comes out generic", (
             "moss_image_sft_int8_convrot.safetensors", "qwen3.5_9b_w4a8_gptq.safetensors", "flux2-vae_small.safetensors",
             "moss_image_edit_lora_rank_64_bf16.safetensors"),
         {"steps": 25, "cfg": 2.5, "sampler": "er_sde", "scheduler": "simple"}, "sentences", "fits", 17.0,
         "ComfyUI's MOSS example workflow", "MOSS-Image licence", "Draw, character sheets, every edit", base=True),
    Card("anima", "Anima Turbo", ("layout", "picture"), ("anime",),
         "placing people where the words say (who stands where, who faces whom)", "fine detail; used as a first pass",
         ("anima-turbo-v1.1.safetensors", "qwen_3_06b_base.safetensors", "qwen_image_vae.safetensors"),
         {"steps": 10, "cfg": 1.0, "sampler": "euler", "scheduler": "simple", "shift": 3.0, "clip_type": "stable_diffusion"},
         "sentences", "fits", 5.5, "your earlier manhwa pipeline (ComfyUI's Anima example, turbo settings)",
         "Anima licence", "Webtoon panels (layout)", base=True),
    Card("nova", "Nova Anime XL", ("picture", "repaint", "reference", "pose"), ("anime",),
         "clean anime and webtoon line art, monsters, a style copied from reference panels, poses from stick figures",
         "staging many people (it mixes them up)", (
             "NovaAnimeXL_IL_v19.safetensors", "noobIPAMARK1_mark1.safetensors",
             "CLIP-ViT-bigG-14-laion2B-39B-b160k.safetensors", "noob_openpose_pre.safetensors"),
         {"steps": 28, "cfg": 5.5, "sampler": "euler_ancestral", "scheduler": "normal", "clip_skip": 2, "denoise": 0.6},
         "tags", "fits", 11.0, "your earlier manhwa pipeline (Illustrious settings)", "Illustrious licence",
         "Webtoon panels (repaint), anime pictures", base=True),
    Card("zimage", "Z-Image Turbo", ("picture",), ("realistic",),
         "realistic photos: skin, light, everyday scenes; fast (8 steps)", "anime line art",
         ("z_image_turbo_int8_convrot.safetensors", "qwen_3_4b.safetensors", "ae.safetensors"),
         {"steps": 8, "cfg": 1.0, "sampler": "res_multistep", "scheduler": "simple", "shift": 3.0, "clip_type": "lumina2"},
         "sentences", "fits", 14.6, "ComfyUI's Z-Image Turbo int8 example workflow", "Apache 2.0",
         "Realistic look test", item=Item(110, "Z-Image Turbo", "comfy", "", "Apache 2.0", repo="Comfy-Org/z_image_turbo",
                                          files=("split_files/diffusion_models/z_image_turbo_int8_convrot.safetensors",
                                                 "split_files/text_encoders/qwen_3_4b.safetensors",
                                                 "split_files/vae/ae.safetensors"))),
    Card("klein4b", "FLUX.2 klein 4B", ("picture", "edit", "reference"), ("realistic", "other"),
         "realistic pictures and edits from up to several reference pictures; fast (4 steps)", "small text, crowds",
         ("flux-2-klein-4b-fp8.safetensors", "qwen_3_4b.safetensors", "flux2-vae.safetensors"),
         {"steps": 4, "cfg": 1.0, "sampler": "euler", "scheduler": "flux2", "clip_type": "flux2"},
         "sentences", "fits", 12.5, "ComfyUI's FLUX.2 klein text-to-image example workflow", "Apache 2.0",
         "Realistic look test", item=Item(111, "FLUX.2 klein 4B", "comfy", "", "Apache 2.0",
                                          repo="black-forest-labs/FLUX.2-klein-4b-fp8",
                                          files=("flux-2-klein-4b-fp8.safetensors",))),
    Card("h3", "MiniMax H3", ("video",), ("any",),
         "image to video with sound, keyframes, carrying a clip on", "slow on 12 GB; mouths follow its own voice",
         ("minimax_h3_fl2va_pruned_int8_convrot.safetensors", "qwen3vl_32b_minimax_h3_nvfp4_awq.safetensors",
          "minimax_h3_video_vae_int8_convrot.safetensors", "minimax_h3_audio_vae_fp32.safetensors",
          "minimax_h3_fl2v_turbo_8step_v1.0_comfyui_bf16.safetensors"),
         {"steps": 8, "cfg": 1.0}, "sentences", "slow", 37.0, "ComfyUI's MiniMax H3 example workflow",
         "MiniMax H3 licence", "Animate, carry on a video, long videos", base=True),
    Card("wan22", "Wan 2.2 (5B)", ("video",), ("any",),
         "sharper clips (up to 1280×704) that start exactly on your picture", "no sound of its own; 2–7 s a clip",
         ("wan2.2_ti2v_5B_fp16.safetensors", "umt5_xxl_fp8_e4m3fn_scaled.safetensors", "wan2.2_vae.safetensors"),
         {"steps": 20, "cfg": 5.0, "shift": 8.0, "sampler": "uni_pc", "scheduler": "simple"}, "sentences", "fits", 16.9,
         "ComfyUI's Wan 2.2 5B video example workflow", "Apache 2.0", "Animate, carry on a video, long videos",
         item=Item(113, "Wan 2.2 TI2V 5B", "comfy", "", "Apache 2.0", repo="Comfy-Org/Wan_2.2_ComfyUI_Repackaged",
                   files=("split_files/diffusion_models/wan2.2_ti2v_5B_fp16.safetensors",
                          "split_files/vae/wan2.2_vae.safetensors"))),
    Card("ltx23", "LTX-2.3 (talking)", ("lipsync",), ("any",),
         "a still plus a voice recording: the mouth follows that recording, cartoons too", "part runs from memory: slow",
         ("ltx-2.3-22b-distilled-Q4_K_S.gguf", "ltx-2.3-22b-distilled_embeddings_connectors.safetensors",
          "ltx-2.3-22b-distilled_video_vae.safetensors", "ltx-2.3-22b-distilled_audio_vae.safetensors",
          "gemma-3-12b-it-qat-Q4_K_M.gguf"),
         {"steps": 8, "cfg": 1.0, "sampler": "euler"}, "sentences", "slow", 24.5,
         "ComfyUI's LTX-2.3 image + audio example workflow (smaller files)", "LTX-2 Community licence",
         "Lip sync", item=Item(112, "LTX-2.3 talking", "comfy", "", "LTX-2 Community licence",
                               repo="unsloth/LTX-2.3-GGUF", files=(
                                   "distilled/ltx-2.3-22b-distilled-Q4_K_S.gguf",
                                   "text_encoders/ltx-2.3-22b-distilled_embeddings_connectors.safetensors",
                                   "vae/ltx-2.3-22b-distilled_video_vae.safetensors",
                                   "vae/ltx-2.3-22b-distilled_audio_vae.safetensors"))),
    Card("sfx", "Stable Audio 3 small", ("sound",), ("any",), "short sound effects from words", "music, speech",
         ("stable_audio_3_small_sfx.safetensors", "t5gemma_b_b_ul2.safetensors"), {"steps": 8}, "sentences", "fits",
         1.5, "ComfyUI's Stable Audio example workflow", "Stability AI community licence", "Sound effects", base=True),
]

CHAINS = [
    {"id": "anima_nova", "name": "Anima layout + Nova repaint", "steps": [("anima", "layout"), ("nova", "repaint")],
     "does": ("picture", "panel"), "styles": ("anime",),
     "good_at": "webtoon and anime panels: Anima puts people where the words say, Nova draws them in clean line art "
                "with the series' style copied from its reference panels",
     "recipe": "your earlier manhwa pipeline: Anima 10 steps → Nova img2img 0.6, style reference, hires, brightness 1.08"},
]

# The rules: per kind of job and style family, the order to try (first installed and tested wins).
RULES = {
    ("panel", "anime"): ["anima_nova", "nova", "moss"],
    ("panel", "*"): ["moss", "anima_nova"],
    ("picture", "anime"): ["anima_nova", "nova", "moss"],
    ("picture", "realistic"): ["moss", "zimage", "klein4b"],
    ("picture", "*"): ["moss", "klein4b"],
    ("edit", "*"): ["moss", "klein4b"],
    ("video", "*"): ["h3", "wan22"],   # your usual video model (setting) comes first; see video_model()
    ("lipsync", "*"): ["ltx23"],
    ("sound", "*"): ["sfx"],
}
WHY_RULE = {
    "anima_nova": "Webtoon and anime pictures: Anima places the people, Nova draws clean line art.",
    "nova": "Anime line art (Anima isn't ready, so Nova draws it alone).",
    "moss": "Follows long descriptions well and does every edit.",
    "zimage": "Realistic photos.",
    "klein4b": "Realistic pictures and edits from reference pictures.",
    "h3": "The video model on this PC, with its own sound.",
    "wan22": "Sharper clips that start exactly on your picture.",
    "ltx23": "Makes the mouth follow a voice recording.",
    "sfx": "The sound-effect model on this PC.",
}


def card(cid: str) -> Card | None:
    return next((c for c in CARDS if c.id == cid), None)


def chain(cid: str) -> dict | None:
    return next((c for c in CHAINS if c["id"] == cid), None)


def name_of(cid: str) -> str:
    c = card(cid) or chain(cid)
    return (c.name if isinstance(c, Card) else c["name"]) if c else cid


# ------------------------------------------------------------------ state on this PC

def _tests_file(app) -> Path:
    return Path(app.paths.data) / "model_tests.json"


def tests(app) -> dict:
    try:
        return json.loads(_tests_file(app).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def record_test(app, cid: str, ok: bool, seconds: float | None = None, note: str = "") -> None:
    """A model's quick test on this PC (one made-up picture or clip, looked at)."""
    data = tests(app)
    data[cid] = {"ok": bool(ok), "seconds": seconds, "note": note, "when": time.strftime("%Y-%m-%d %H:%M")}
    _tests_file(app).parent.mkdir(parents=True, exist_ok=True)
    _tests_file(app).write_text(json.dumps(data, indent=1), encoding="utf-8")


def installed(app, cid: str) -> bool:
    c = card(cid)
    if c:
        return all(app.model_index.has(f) for f in c.files)
    ch = chain(cid)
    return bool(ch) and all(installed(app, s) for s, _ in ch["steps"])


def ready(app, cid: str) -> bool:
    """Installed, and either part of the base set or passed its quick test on this PC."""
    if not installed(app, cid):
        return False
    c = card(cid)
    if c and c.base:
        return True
    if chain(cid):
        return all(ready(app, s) for s, _ in chain(cid)["steps"]) and tests(app).get(cid, {}).get("ok", True)
    return bool(tests(app).get(cid, {}).get("ok"))


def _does(cid: str, job: str) -> bool:
    c = card(cid)
    if c:
        return job in c.does or (job == "panel" and "picture" in c.does)
    ch = chain(cid)
    return bool(ch) and job in ch["does"]


def candidates(app, job: str, style: str | None) -> list[str]:
    fam = family(style)
    order = RULES.get((job, fam)) or RULES.get((job, "*")) or []
    return [cid for cid in order if _does(cid, job) and ready(app, cid)]


def choose(app, job: str, style: str | None = None, wanted: str | None = None, locked: str | None = None,
           text: str = "", gemma=None) -> dict:
    """{"id", "name", "why", "options", "suggest"}: the model (or chain) for this job, and why."""
    fam = family(style)
    options = candidates(app, job, style)
    out = {"options": [{"id": o, "name": name_of(o)} for o in options], "suggest": None}
    if wanted and (wanted in options or (_does(wanted, job) and ready(app, wanted))):
        return {**out, "id": wanted, "name": name_of(wanted), "why": "You picked it."}
    if wanted and _does(wanted, job) and installed(app, wanted):   # its quick test is how it gets tested
        return {**out, "id": wanted, "name": name_of(wanted), "why": "You picked it (not tested on this PC yet)."}
    if locked and ready(app, locked) and _does(locked, job):
        return {**out, "id": locked, "name": name_of(locked), "why": "Locked for this series in its look test."}
    looked = (app.settings.get("look_picks") or {}).get(f"{job}:{fam}") if job in ("picture", "panel") else None
    if looked and looked in options:
        return {**out, "id": looked, "name": name_of(looked), "why": f"You picked it in the {fam} look test."}
    if not options:
        return {**out, "id": None, "name": None, "why": "No model on this PC does this yet.",
                "suggest": suggestion(app, job, style)}
    pick = options[0]
    why = WHY_RULE.get(pick, "")
    level = [o for o in options if o in TIES.get((job, fam), ())]
    if gemma and len(level) > 1 and pick in level:
        got = gemma_pick(gemma, level, job, style, text)
        if got:
            pick, why = got
    return {**out, "id": pick, "name": name_of(pick), "why": why}


# kinds of job where the rules leave several models level (before a look test has picked one)
TIES = {("picture", "realistic"): ("moss", "zimage", "klein4b")}


def card_line(cid: str) -> str:
    c = card(cid)
    if c:
        return f"{c.id}: {c.name}. Good at {c.good_at}. Weak at {c.weak_at}."
    ch = chain(cid)
    return f"{ch['id']}: {ch['name']}. Good at {ch['good_at']}." if ch else cid


def gemma_pick(gemma, level: list[str], job: str, style: str | None, text: str):
    """Gemma chooses between level models from their cards only, and says why in one sentence."""
    system = ("You pick one image model for a request. Choose only from the cards given, by what each is good and "
              "weak at. Answer JSON: {\"pick\": \"<card id>\", \"why\": \"<one short sentence>\"}.")
    prompt = json.dumps({"request": text, "kind": job, "style": style, "cards": [card_line(c) for c in level]})
    try:
        data = gemma(system, prompt)
    except Exception:   # Gemma is a helper here; the rule's pick stands without it
        return None
    if isinstance(data, dict) and data.get("pick") in level:
        return data["pick"], str(data.get("why") or WHY_RULE.get(data["pick"], ""))[:200]
    return None


def suggestion(app, job: str, style: str | None) -> dict | None:
    """When nothing on this PC fits: a model from the cards that would, with its size (download only with OK)."""
    fam = family(style)
    for c in CARDS:
        if c.item and job in c.does and (fam in c.styles or "any" in c.styles) and not installed(app, c.id):
            return {"id": c.id, "name": c.name, "size_gb": c.size_gb, "good_at": c.good_at, "licence": c.licence,
                    "fits": c.fits}
    return None


# ------------------------------------------------------------------ new models found in ComfyUI's folders

KNOWN_FOLDERS = ("checkpoints", "diffusion_models", "unet")


def known_files() -> set[str]:
    return {f.lower() for c in CARDS for f in c.files}


def new_models(app) -> list[dict]:
    """Main model files in ComfyUI's folders that no card covers: each can get a card from ComfyUI's own example
    workflow that uses it (never invented), then a quick test before Vyru offers it."""
    base = app.model_index.dir
    if not base or not Path(base).is_dir():
        return []
    known = known_files()
    out = []
    for folder in KNOWN_FOLDERS:
        d = Path(base) / folder
        if not d.is_dir():
            continue
        for f in sorted(d.rglob("*")):
            if f.suffix.lower() in (".safetensors", ".gguf", ".ckpt") and f.name.lower() not in known:
                out.append({"file": f.name, "folder": folder, "size_gb": round(f.stat().st_size / 1e9, 2),
                            "template": template_for(app, f.name)})
    return out


def template_for(app, filename: str) -> str | None:
    """The name of a saved ComfyUI example workflow that uses this model file, if there is one."""
    folder = Path(app.paths.logs) / "comfy-templates"
    if not folder.is_dir():
        return None
    low = filename.lower()
    for t in sorted(folder.glob("*.json")):
        try:
            if low in t.read_text(encoding="utf-8", errors="ignore").lower():
                return t.stem
        except OSError:
            continue
    return None


def overview(app) -> list[dict]:
    """Every card for the Models screen: installed, tested, fits, and what it is good at."""
    t = tests(app)
    rows = []
    for c in CARDS:
        rows.append({"id": c.id, "name": c.name, "does": list(c.does), "good_at": c.good_at, "weak_at": c.weak_at,
                     "settings": c.settings, "fits": c.fits, "size_gb": c.size_gb, "recipe": c.recipe,
                     "licence": c.licence, "installed": installed(app, c.id), "ready": ready(app, c.id),
                     "test": t.get(c.id), "can_download": bool(c.item)})
    for ch in CHAINS:
        rows.append({"id": ch["id"], "name": ch["name"], "does": list(ch["does"]), "good_at": ch["good_at"],
                     "weak_at": "", "settings": {}, "fits": "fits", "size_gb": None, "recipe": ch["recipe"],
                     "licence": "", "installed": installed(app, ch["id"]), "ready": ready(app, ch["id"]),
                     "test": t.get(ch["id"]), "can_download": False, "chain": [s for s, _ in ch["steps"]]})
    return rows


# ------------------------------------------------------------------ which video model (24 Nov 2026)

VIDEO_MODELS = ("h3", "wan22")


def video_models(app) -> list[dict]:
    """The video models you can pick on this PC (installed; Wan 2.2 once it passed its quick test here)."""
    out = []
    for cid in VIDEO_MODELS:
        if installed(app, cid):
            c = card(cid)
            out.append({"id": cid, "name": c.name, "ready": ready(app, cid), "good_at": c.good_at, "weak_at": c.weak_at})
    return out


def video_model(app, wanted: str | None = None) -> str:
    """The model a video job uses: the one asked for (a video keeps its own), else your usual one (Settings),
    else MiniMax H3. Only a model that is installed counts."""
    for cid in (wanted, app.settings.get("video_model"), "h3"):
        if cid in VIDEO_MODELS and installed(app, cid):
            return cid
    return "h3"
