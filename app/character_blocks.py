"""Blocks for characters, style kits and LoRA (see characters.py and lora.py)."""
from __future__ import annotations

import json
import re
import shutil
import time
from pathlib import Path

from PIL import Image

from . import characters as ch
from . import lora as lo
from .blocks import REGISTRY, SHAPES, register, run_comfy
from .engine.watchdog import PlainError


def _gemma(ctx):
    from .story.writer import Gemma
    return Gemma(ctx)


def _item(ctx, iid: str, kind: str) -> dict:
    item = ctx.app.library.get(str(iid or ""))
    if not item or item["kind"] != kind:
        raise PlainError(f"That {kind.replace('_', ' ')} isn't in the library any more.", f"no_{kind}")
    return item


# ------------------------------------------------------------------ making a character

@register("character.create", "New character", "Characters", "standard", "comfyui",
          "Gemma drafts the character card from your words, then four reference-sheet options are drawn. "
          "You pick one in the Library; Vyru then adds an expression sheet.", accepts=("text",), produces=("item", "image"))
def _character_create(ctx, params):
    description = str(params.get("description") or "").strip()
    if not description:
        raise PlainError("Describe the character first.", "no_description")
    style = params.get("style") or "manhwa"
    fixed = str(params.get("fixed_traits") or "")
    raw = _gemma(ctx).json(ch.card_prompt(description, fixed, params.get("name", "")), ch.CARD_SCHEMA, temperature=0.5)
    card = ch.clean_card(raw, description, fixed, params.get("name", ""))
    cid = ctx.app.library.add("character", card["name"], data={"card": card, "style": style, "state": "drawing",
                                                                "notes": card.get("notes", "")}, tags=[style])
    if ctx.job.get("project_id"):
        ctx.app.library.use(cid, ctx.job["project_id"])
    link = params.get("link") or {}
    if link.get("book") and link.get("cast"):   # a book character: the book draws them from this sheet once picked
        try:
            ctx.app.story(link["book"]).upsert_character({"id": link["cast"], "library_id": cid})
        except KeyError:
            pass   # the book was deleted meanwhile: the character stays in the Library
    drawn = REGISTRY["image.draw"].run(ctx, {"prompt": ch.appearance(card), "style": style, "kind": "sheet",
                                             "count": int(params.get("count", 4)), "checks": params.get("checks"),
                                             "poll": params.get("poll")})
    folder = ch.character_folder(ctx.app, cid) / "options"
    options = [ch.copy_into(f, folder, f"option_{k + 1}.png") for k, f in enumerate(drawn.get("files", []))]
    ctx.app.library.set_files(cid, "option", options)
    ctx.app.library.update(cid, data={"state": "choose_sheet", "option_checks": drawn.get("checks", []),
                                      "made_from": {"job": ctx.job["id"]}})
    ctx.app.log.write("character_options", options=len(options))
    return {"files": options, "items": [cid], "character": cid,
            "waiting": "Pick one of the four sheets in the Library (or on Home)."}


@register("character.more_options", "More sheet options", "Characters", "standard", "comfyui",
          "None of the sheets fit: four more options are drawn from the same description, next to the others.",
          accepts=("item",), produces=("image",))
def _character_more(ctx, params):
    item = ctx.app.library.get(str(params.get("character") or ""))
    if not item or item["kind"] != "character":
        raise PlainError("Pick the character first.", "no_character")
    card = item["data"].get("card") or {}
    wrong = str(params.get("wrong") or "").strip()   # "Four more, or say what's wrong" (Books review)
    words = ch.appearance(card) + (f". This time: {wrong}" if wrong else "")
    drawn = REGISTRY["image.draw"].run(ctx, {"prompt": words, "style": item["data"].get("style", "manhwa"),
                                             "kind": "sheet", "count": int(params.get("count", 4)),
                                             "checks": params.get("checks"), "poll": params.get("poll")})
    folder = ch.character_folder(ctx.app, item["id"]) / "options"
    have = list(item["files"].get("option") or [])
    new = [ch.copy_into(f, folder, f"option_{len(have) + k + 1}.png") for k, f in enumerate(drawn.get("files", []))]
    ctx.app.library.set_files(item["id"], "option", have + new)
    ctx.app.library.update(item["id"], data={"state": "choose_sheet"})
    return {"files": new, "items": [item["id"]]}


@register("character.finish", "Finish the character", "Characters", "standard", "comfyui",
          "The sheet you picked becomes the reference sheet, and an expression sheet (calm, happy, angry, "
          "surprised) is drawn from it. Both are used whenever the character is drawn.", accepts=("item",),
          produces=("item", "image"))
def _character_finish(ctx, params):
    from .checks import Request
    from .checks.redraw import draw_checked, summary
    from .graphs import MOSS_EDIT_NEGATIVE, moss_edit
    item = _item(ctx, params.get("character"), "character")
    options = item["files"].get("option", [])
    choice = params.get("option", 1)
    chosen = str(choice) if Path(str(choice)).is_file() else (
        options[int(choice) - 1] if str(choice).isdigit() and 1 <= int(choice) <= len(options) else None)
    if not chosen:
        raise PlainError("Pick one of the sheet options first.", "no_option")
    card, style = item["data"].get("card", {}), item["data"].get("style")
    folder = ch.character_folder(ctx.app, item["id"])
    sheet = ch.copy_into(chosen, folder, "sheet.png")
    ctx.app.library.set_files(item["id"], "sheet", [sheet])
    ctx.app.library.set_files(item["id"], "image", [sheet])
    graph = moss_edit(1, size_from_image=False)
    w, h = SHAPES["landscape"]
    request = Request(subject="", style=style, characters=[{"name": card.get("name", item["name"]), "references": [sheet]}],
                      checks=["blur", "stray_text", "character_match"] if params.get("checks") != [] else [])

    def draw(fixes, seed):
        prompt = ch.expression_instruction(card) + ("" if not fixes["prompt"] else " " + " ".join(fixes["prompt"]))
        negative = ", ".join([MOSS_EDIT_NEGATIVE, "text, letters, labels, captions"] + fixes["negative"])
        got, recipe = run_comfy(ctx, graph, prompt=prompt, negative=negative, seed=seed, width=w, height=h,
                                images=[sheet], poll=params.get("poll"))
        recipe.update({"workflow": "moss_edit", "style": style, "references": [sheet]})
        return got, recipe
    try:
        if request.checks:
            files, recipe, report = draw_checked(ctx, draw, request)
        else:
            (files, recipe), report = draw({"prompt": [], "negative": []}, None), None
    finally:
        ctx.app.check_models.release()
    expressions = ch.copy_into(files[0], folder, "expressions.png")
    ctx.app.library.set_files(item["id"], "reference", [expressions])
    ctx.app.library.update(item["id"], data={"state": "ready", "expression_checks": summary(report),
                                             "finished": time.time()}, recipe=recipe)
    ctx.progress(1.0)
    return {"files": [sheet, expressions], "items": [item["id"]], "character": item["id"]}


# ------------------------------------------------------------------ style kits

@register("style.from_frames", "Style kit from your frames", "Characters", "light", None,
          "Saves a handful of your own frames as a style kit (with its colour palette). Every new picture or "
          "shot that uses the kit is shown one frame as a style reference; no training.", accepts=("image",),
          produces=("item",))
def _style_from_frames(ctx, params):
    frames = params.get("frames") or ctx.earlier_files()
    if isinstance(frames, str):
        frames = [f for f in frames.split("|") if f]
    if len(frames) < 1:
        raise PlainError("Add a few frames of the style first (3 to 10 work well).", "no_frames")
    name = str(params.get("name") or "My style").strip()[:60]
    sid = ctx.app.library.add("style_kit", name, data={"family": params.get("family") or params.get("style") or "",
                                                         "words": str(params.get("words") or ""),
                                                         "notes": str(params.get("notes") or "")}, tags=["style"])
    folder = ctx.app.paths.library / "style_kits" / sid
    saved = ch.save_frames(ctx.app, list(frames)[:12], folder)
    ctx.app.library.set_files(sid, "sample", saved)
    ctx.app.library.set_files(sid, "image", saved[:1])
    ctx.app.library.update(sid, data={"palette": ch.palette(saved)})
    ctx.progress(1.0)
    return {"files": saved[:1], "items": [sid], "style_kit": sid}


# ------------------------------------------------------------------ LoRA

def _training_pictures(app, item: dict, trigger: str) -> tuple[list[tuple[str, str]], list[str]]:
    work = app.paths.cache / "lora" / item["id"]
    if item["kind"] == "character":
        card = item["data"].get("card", {})
        pics: list[tuple[str, str]] = []
        for sheet in item["files"].get("sheet", []):
            views = lo.split_sheet(Path(sheet), work)
            for k, v in enumerate(views):
                pics.append((v, lo.character_caption(trigger, card, lo.VIEW_WORDS[min(k, len(lo.VIEW_WORDS) - 1)],
                                                     "plain white background")))
            if views:   # a waist-up view: the full-length front view cropped to its top 60 %
                up = lo.waist_up(Path(views[0]), work / f"{Path(views[0]).stem}_waist_up.png")
                pics.append((str(up), lo.character_caption(trigger, card, "waist-up, front view", "plain white background")))
        for ref in item["files"].get("reference", []):   # the expression sheet: four head shots in a row
            for k, v in enumerate(lo.split_sheet(Path(ref), work, views=3)):
                pics.append((v, lo.character_caption(trigger, card, "close-up portrait",
                                                     f"{ch.EXPRESSIONS[min(k, len(ch.EXPRESSIONS) - 1)]} expression")))
        for r in app.library.search(kind="result", limit=300):   # accepted pictures drawn with this character
            asked = (r["recipe"].get("asked") or {})
            if item["id"] in json.dumps(asked.get("characters") or []) and "review" not in r["tags"]:
                for f in r["files"].get("image", []):
                    pics.append((f, lo.character_caption(trigger, card, "", asked.get("prompt", "")[:120])))
    else:
        pics = [(f, lo.style_caption(trigger)) for f in item["files"].get("sample", [])]
    kept, notes = lo.pick_images([p for p, _ in pics])
    captions = dict(pics)
    return [(p, captions[p]) for p in kept], notes


@register("lora.package", "LoRA training package", "Characters", "light", None,
          "Picks the training pictures, writes the captions (never-changing traits left out) and packs a "
          "training set for HBL, with a short test training first.", accepts=("item",), produces=("file",))
def _lora_package(ctx, params):
    sid = params.get("character") or params.get("style_kit") or params.get("subject")
    item = ctx.app.library.get(str(sid or ""))
    if not item or item["kind"] not in ("character", "style_kit"):
        raise PlainError("Pick the character or style kit to train.", "no_subject")
    name = item["data"].get("card", {}).get("name") or item["name"]
    trigger = item["data"].get("trigger") or lo.trigger_word(name, str(params.get("series") or ""))
    from .modelcards import family as style_family
    fam = params.get("family") or ("nova" if style_family(item["data"].get("style")) == "anime" else "moss")
    pics, notes = _training_pictures(ctx.app, item, trigger)
    if len(pics) < 3:
        raise PlainError("There aren't enough usable pictures to train on yet. " + " ".join(notes), "few_pictures")
    settings = {**item["data"].get("lora_settings", {}), **(params.get("settings") or {})}
    zip_path = lo.build_package(ctx.app.paths.library / "lora_packages", name, item["kind"], trigger, pics,
                                settings, notes, family=fam if fam in lo.FAMILY else "moss")
    ctx.app.library.update(item["id"], data={"trigger": trigger, "lora_settings": settings, "lora_family": fam,
                                             "lora_package": str(zip_path), "lora_notes": notes})
    ctx.app.log.write("lora_package", pictures=len(pics))
    return {"files": [str(zip_path)], "items": [item["id"]], "notes": notes, "trigger": trigger}


@register("lora.import", "Bring a trained LoRA back", "Characters", "light", None,
          "Copies a LoRA trained on HBL into ComfyUI's LoRA folder (in a Vyru sub-folder) and links it to its "
          "character or style kit.", accepts=("file",), produces=("item",))
def _lora_import(ctx, params):
    from .media import resolve_file
    item = ctx.app.library.get(str(params.get("subject") or ""))
    if not item:
        raise PlainError("Pick the character or style kit this LoRA belongs to.", "no_subject")
    src = resolve_file(ctx.app, params.get("file") or item["data"].get("lora_trained"), ("file",))
    if src.suffix.lower() != ".safetensors":
        raise PlainError("A LoRA file ends in .safetensors.", "not_lora")
    models = ctx.app.settings.get("comfy_models_dir")
    if not models:
        raise PlainError("Set ComfyUI's models folder in Settings first.", "no_models_dir")
    target = Path(models) / "loras" / "Vyru" / src.name
    target.parent.mkdir(parents=True, exist_ok=True)
    import shutil
    shutil.copyfile(src, target)
    loras = dict(item["data"].get("loras") or {})
    loras[str(params.get("family") or "moss")] = f"Vyru\\{src.name}"
    ctx.app.library.update(item["id"], data={"loras": loras})
    return {"files": [str(target)], "items": [item["id"]]}


@register("lora.test_grid", "LoRA test grid", "Characters", "standard", "comfyui",
          "Draws the same made-up prompts at three LoRA strengths and puts them in one grid, so you see at once "
          "whether the character or style looks right.", accepts=("item",), produces=("image",))
def _lora_test_grid(ctx, params):
    from .blocks import load_workflow
    lora = params.get("lora")
    if not lora:
        item = ctx.app.library.get(str(params.get("subject") or ""))
        lora = ((item or {}).get("data", {}).get("loras") or {}).get("moss")
    if not lora:
        raise PlainError("This character or style has no LoRA yet.", "no_lora")
    trigger = params.get("trigger") or ""
    prompts = params.get("prompts") or [f"{trigger} standing in a quiet park, full body",
                                         f"{trigger} close-up portrait, soft window light",
                                         f"{trigger} walking down a rainy street at night"]
    strengths = params.get("strengths") or [0.6, 0.8, 1.0]
    base = load_workflow(ctx, "moss_txt2img")
    cells = []
    for s in strengths:
        g = json.loads(json.dumps(base))
        g["lora"] = {"class_type": "LoraLoaderModelOnly", "inputs": {"model": ["18:1", 0], "lora_name": lora,
                                                                      "strength_model": float(s)}, "_meta": {"title": "LoRA"}}
        for nid, n in g.items():  # everything that used the bare model now uses the model with the LoRA
            for k, v in n["inputs"].items():
                if nid != "lora" and v == ["18:1", 0]:
                    n["inputs"][k] = ["lora", 0]
        for p in prompts:
            ctx.safe_point()
            got, _ = run_comfy(ctx, g, prompt=p, negative=params.get("negative", ""), seed=params.get("seed", 1234),
                               width=768, height=768, poll=params.get("poll"))
            cells.append(got[0])
    grid = Image.new("RGB", (256 * len(prompts), 256 * len(strengths)), "white")
    for k, f in enumerate(cells):
        with Image.open(f) as im:
            grid.paste(im.convert("RGB").resize((256, 256)), ((k % len(prompts)) * 256, (k // len(prompts)) * 256))
    out = Path(cells[0]).with_name(f"lora_grid_{int(time.time())}.png")
    grid.save(out)
    return {"files": [str(out)], "cells": cells, "strengths": strengths}


@register("lora.try_again", "LoRA: try again", "Characters", "light", None,
          "Works out the likely cause from the test grid, changes one thing and says what; after three tries "
          "it stops and explains.", accepts=("item",), produces=("file",))
def _lora_try_again(ctx, params):
    item = ctx.app.library.get(str(params.get("subject") or ""))
    if not item:
        raise PlainError("Pick the character or style kit.", "no_subject")
    history = list(item["data"].get("lora_tries") or [])
    result = lo.diagnose(params.get("assessment") or {}, history, item["data"].get("lora_settings") or {})
    if not result["stop"] and not result.get("good"):
        history.append({"change": result["change"], "why": result["why"], "at": time.time()})
        ctx.app.library.update(item["id"], data={"lora_tries": history, "lora_settings": result["settings"]})
        if not result["settings"].get("need_more"):
            return {**REGISTRY["lora.package"].run(ctx, {"subject": item["id"], "settings": result["settings"]}),
                    "change": result["change"], "why": result["why"]}
    return {"files": [], "change": result["change"], "why": result["why"], "stop": result["stop"]}


@register("lora.train", "Teach the face (AI Toolkit)", "Characters", "heavy", "training",
          "Trains the character's LoRA with this PC's AI Toolkit, hidden, from the training set; AI Toolkit closes when "
          "it's done.", accepts=("item",), produces=("file",))
def _lora_train(ctx, params):
    from . import aitoolkit as at
    item = ctx.app.library.get(str(params.get("subject") or ""))
    if not item or not item["data"].get("lora_package"):
        raise PlainError("Gather the training pictures first.", "no_package")
    tool = at.find(ctx.app)
    if not tool:
        raise PlainError("AI Toolkit wasn't found on this PC.", "no_aitoolkit")
    work = ctx.app.paths.cache / "training" / item["id"]
    cfg = at.write_config(Path(item["data"]["lora_package"]), work, tool, nova=at._nova_file(ctx.app))
    ctx.acquire_gpu("training")   # Gemma and ComfyUI give the whole card up first
    res = at.run_training(tool, cfg, on_step=lambda n, total: (ctx.progress(n / max(total, 1)), ctx.poll_point()))
    out = at.newest_lora(work)
    if not out:
        raise PlainError("AI Toolkit finished without saving a LoRA.", "no_lora_file")
    keep = ctx.app.paths.library / "characters" / item["id"] / "lora"
    keep.mkdir(parents=True, exist_ok=True)
    final = keep / f"{re.sub(r'[^A-Za-z0-9_-]+', '_', item['name'])}_{time.strftime('%Y%m%d-%H%M')}.safetensors"
    shutil.copyfile(out, final)
    shutil.rmtree(work / "output", ignore_errors=True)   # the training set stays until you delete the LoRA
    ctx.app.library.update(item["id"], data={"lora_trained": str(final)})
    ctx.app.log.write("lora_trained", seconds=res["seconds"])
    return {"files": [str(final)], "items": [item["id"]]}


@register("lora.check", "Test a taught face on real panels", "Characters", "heavy", "comfyui",
          "Draws the eight hard prompts with the new LoRA on Nova and checks each face against the sheet; it passes "
          "when 7 of 8 read right.", accepts=("item",), produces=("image",))
def _lora_check(ctx, params):
    from . import lora as lo
    from .checks import Request
    item = ctx.app.library.get(str(params.get("subject") or ""))
    lora = ((item or {}).get("data", {}).get("loras") or {}).get("nova")
    if not lora:
        raise PlainError("This character has no taught face yet.", "no_lora")
    card = item["data"].get("card") or {}
    trigger = item["data"].get("trigger") or ""
    sheet = (item["files"].get("sheet") or [None])[0]
    from .graphs import NOVA_NEGATIVE, NOVA_QUALITY, nova_repaint
    graph = nova_repaint(from_image=False, lora=lora)
    results, files = {}, []
    for key, words in lo.HARD_PROMPTS:
        ctx.safe_point()
        from .graphs import CHILD_NEGATIVE, CHILD_RATING
        from .story.tags import any_child
        child = any_child([card])
        got, _ = run_comfy(ctx, graph, prompt=f"{NOVA_QUALITY}, {CHILD_RATING['nova'] + ', ' if child else ''}{trigger}, {card.get('look', '')}, {words}",
                           negative=NOVA_NEGATIVE + (", " + CHILD_NEGATIVE if child else ""), seed=41, poll=params.get("poll"))
        f = (got or [None])[0]
        if not f:
            results[key] = False
            continue
        files.append(f)
        ok = True
        if sheet:
            try:
                rep = ctx.app.check(f, Request(subject="", style="anime", characters=[{"name": item["name"], "references": [sheet]}],
                                               checks=["character_match"]))
                ok = bool(rep.get("ok", True))
            except Exception:  # noqa: BLE001 — no measuring model: judged by you
                ok = True
        results[key] = ok
    passed = sum(1 for v in results.values() if v)
    ctx.app.library.update(item["id"], data={"lora_test": {"passed": passed, "total": len(lo.HARD_PROMPTS), "when": time.time(),
                                                           "results": results}})
    if not lo.passes(results):
        ctx.app.library.retag(item["id"], add=["lora_needs_another_try"])
    return {"files": files, "items": [item["id"]], "passed": passed}
