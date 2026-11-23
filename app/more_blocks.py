"""Smaller blocks the launch templates chain: comic strips and illustrations with
dialogue, titles on pictures (posters, covers), character variants (expressions,
outfits, turnaround) drawn from the reference sheet, variations of a picture,
and a script added to the project as a chapter (to storyboard it)."""
from __future__ import annotations

import json
import time
from pathlib import Path

from PIL import Image, ImageDraw

from . import characters as ch
from . import media
from .blocks import REGISTRY, SHAPES, register, run_comfy
from .engine.watchdog import PlainError
from .graphs import MOSS_EDIT_NEGATIVE, moss_edit
from .timeline import _font


def _gemma(ctx):
    from .story.writer import Gemma
    return Gemma(ctx)


def caption_panel(src: Path, text: str, out: Path, kind: str = "speech") -> Path:
    """A panel with its words in a white band underneath (simple, always readable lettering)."""
    with Image.open(src) as im:
        im = im.convert("RGB")
        w = im.width
        size = max(18, w // 28)
        font = _font(size)
        d = ImageDraw.Draw(im)
        words, lines, line = text.split(), [], ""
        for word in words:
            trial = (line + " " + word).strip()
            if d.textlength(trial, font=font) > w * 0.9 and line:
                lines.append(line)
                line = word
            else:
                line = trial
        if line:
            lines.append(line)
        band = int(size * 1.35) * max(1, len(lines)) + size
        page = Image.new("RGB", (w, im.height + band), "white")
        page.paste(im, (0, 0))
        dd = ImageDraw.Draw(page)
        y = im.height + size // 2
        for ln in lines:
            dd.text(((w - dd.textlength(ln, font=font)) / 2, y), ln, font=font,
                    fill=(30, 30, 30) if kind != "narration" else (70, 70, 120))
            y += int(size * 1.35)
        page.save(out)
    return out


STRIP_SCHEMA = {"type": "object", "properties": {"panels": {"type": "array", "items": {"type": "object", "properties": {
    "scene": {"type": "string"}, "words": {"type": "string"}}, "required": ["scene", "words"]}}}, "required": ["panels"]}


@register("comic.strip", "Comic strip", "Comics", "standard", "comfyui",
          "Gemma writes a short strip (four panels, or one illustration) from your idea: each panel's picture "
          "and its words. The panels are drawn with your characters' sheets and lettered underneath.",
          accepts=("text", "item"), produces=("image",))
def _comic_strip(ctx, params):
    idea = str(params.get("idea") or params.get("description") or "").strip()
    if not idea:
        raise PlainError("Say what happens in the strip.", "no_idea")
    n = max(1, min(int(params.get("panels") or 4), 6))
    given = str(params.get("dialogue") or "").strip()
    if n == 1 and given:
        panels = [{"scene": idea, "words": given}]
    else:
        raw = _gemma(ctx).json([
            {"role": "system", "content": (
                f"Write a comic strip of exactly {n} panel(s) from the idea. For each panel: 'scene' says what the "
                "picture shows in one sentence (who, where, what they do), 'words' is the speech or caption, at most "
                "15 words, shown under the panel (write 'Name: line'). The last panel lands the joke or the moment. "
                "Only what the idea says or clearly implies. Answer in JSON.")},
            {"role": "user", "content": json.dumps({"idea": idea, "dialogue": given})}], STRIP_SCHEMA, temperature=0.7)
        panels = [p for p in raw.get("panels", []) if isinstance(p, dict) and p.get("scene")][:n]
        if not panels:
            raise PlainError("Gemma couldn't plan the strip. Say a little more about it.", "no_panels")
    style = params.get("style") or "cartoon"
    drawn = []
    for k, p in enumerate(panels):
        ctx.safe_point()
        res = REGISTRY["image.draw"].run(ctx, {"prompt": p["scene"], "style": style, "shape": "square" if n > 1 else "landscape",
                                               "characters": params.get("characters"), "checks": params.get("checks"),
                                               "poll": params.get("poll")})
        f = Path(res["files"][0])
        drawn.append(caption_panel(f, p.get("words", ""), f.with_name(f"panel_{k + 1}_{f.stem}.png")))
        ctx.progress((k + 1) / (len(panels) + 1))
    if len(drawn) == 1:
        out = drawn[0]
    else:
        cols = 2 if len(drawn) == 4 else len(drawn)
        rows = (len(drawn) + cols - 1) // cols
        cell = 768
        sizes = []
        for p in drawn:
            with Image.open(p) as im:
                sizes.append(im.size)
        scale = cell / sizes[0][0]
        cell_h = int(max(hh for _, hh in sizes) * scale)
        page = Image.new("RGB", (cols * cell + (cols + 1) * 24, rows * cell_h + (rows + 1) * 24), "white")
        for k, p in enumerate(drawn):
            with Image.open(p) as im:
                im = im.convert("RGB").resize((cell, int(im.height * scale)))
                page.paste(im, (24 + (k % cols) * (cell + 24), 24 + (k // cols) * (cell_h + 24)))
        out = drawn[0].with_name(f"strip_{int(time.time())}.png")
        page.save(out)
    iid = ctx.app.library.add("result", ("Strip: " if len(drawn) > 1 else "Illustration: ") + idea[:60],
                              recipe={"panels": panels, "style": style, "asked": {k: v for k, v in params.items() if k != "poll"}},
                              files={"image": [str(out)]}, tags=["made", "comic"])
    return {"files": [str(out)], "items": [iid], "panels": panels}


@register("image.add_title", "Title on a picture", "Images", "light", None,
          "Puts a title (and a smaller line under it) on a picture, for posters and covers; the lettering is "
          "drawn by Vyru, so it is always spelled right.", accepts=("image",), produces=("image",))
def _add_title(ctx, params):
    src = media.resolve_image(ctx.app, params.get("image") or (ctx.earlier_files() or [""])[-1])
    title = str(params.get("title") or "").strip()
    if not title:
        raise PlainError("What should the title say?", "no_title")
    sub = str(params.get("subtitle") or "").strip()
    with Image.open(src) as im:
        im = im.convert("RGBA")
        w, h = im.size
        layer = Image.new("RGBA", im.size, (0, 0, 0, 0))
        d = ImageDraw.Draw(layer)
        top = params.get("position", "top") != "bottom"
        band = int(h * 0.24)
        y0 = 0 if top else h - band
        for k in range(band):   # a soft dark gradient behind the words
            a = int(170 * (1 - k / band)) if top else int(170 * (k / band))
            d.line([(0, y0 + k), (w, y0 + k)], fill=(0, 0, 0, a))
        big, small = _font(max(24, w // 11)), _font(max(16, w // 28))
        ty = int(h * 0.05) if top else h - band + int(band * 0.25)
        d.text(((w - d.textlength(title, font=big)) / 2, ty), title, font=big, fill=(255, 255, 255, 255),
               stroke_width=max(2, w // 300), stroke_fill=(0, 0, 0, 200))
        if sub:
            d.text(((w - d.textlength(sub, font=small)) / 2, ty + int(w / 11 * 1.2)), sub, font=small,
                   fill=(235, 235, 235, 255))
        out = Path(src).with_name(f"titled_{Path(src).stem}_{int(time.time())}.png")
        Image.alpha_composite(im, layer).convert("RGB").save(out)
    iid = ctx.app.library.add("result", f"{title[:60]}", recipe={"source": str(src), "title": title, "subtitle": sub},
                              files={"image": [str(out)]}, tags=["made", "poster"])
    return {"files": [str(out)], "items": [iid]}


VARIANTS = {
    "expressions": "a close-up expression sheet: six head-and-shoulder portraits in two rows showing {extra}",
    "outfits": "an outfit sheet: the same character standing three times, full body, front view, wearing {extra}",
    "turnaround": "a full turnaround: front, three-quarter, side and back views, full body, neutral pose{extra}",
}


@register("character.variant", "Character sheet variant", "Characters", "standard", "comfyui",
          "Draws an expression sheet, an outfit set or a turnaround FROM the character's reference sheet (MOSS "
          "image edit), so it stays the same person; the result is added to the character.", accepts=("item",),
          produces=("image",))
def _character_variant(ctx, params):
    item = ctx.app.library.get(str(params.get("character") or ""))
    if not item or item["kind"] != "character" or not item["files"].get("sheet"):
        raise PlainError("Pick a finished character (one with a reference sheet).", "no_character")
    kind = params.get("kind") if params.get("kind") in VARIANTS else "expressions"
    extra = str(params.get("extra") or {"expressions": "calm, happy, sad, angry, surprised and shy expressions",
                                        "outfits": "three different everyday outfits", "turnaround": ""}[kind])
    if kind == "turnaround" and extra:
        extra = ", " + extra
    card = item["data"].get("card", {})
    sheet = item["files"]["sheet"][0]
    prompt = (f"Make {VARIANTS[kind].format(extra=extra)} of the character in Picture 1. Keep exactly the same face, "
              "skin tone, hairstyle, hair colour, eye colour and body" + ("" if kind == "outfits" else " and outfit")
              + (f", always {', '.join(card.get('fixed_traits') or [])}" if card.get("fixed_traits") else "")
              + ". Plain white background, even light, no text, no labels.")
    w, h = SHAPES["landscape"]
    got, recipe = run_comfy(ctx, moss_edit(1, size_from_image=False), prompt=prompt,
                            negative=MOSS_EDIT_NEGATIVE + ", text, letters, labels", width=w, height=h, images=[sheet],
                            poll=params.get("poll"))
    folder = ch.character_folder(ctx.app, item["id"])
    kept = ch.copy_into(got[0], folder, f"{kind}_{int(time.time())}.png")
    if params.get("add_to_character", True):
        ctx.app.library.set_files(item["id"], "reference", [kept], replace=False)
    iid = ctx.app.library.add("result", f"{item['name']}: {kind}", recipe={**recipe, "references": [sheet]},
                              files={"image": [kept]}, tags=["made", "character", kind])
    return {"files": [kept], "items": [iid]}


@register("image.variations", "Variations", "Images", "standard", "comfyui",
          "New versions of a picture: from its recipe with new seeds, or (for a picture without one) small "
          "changes made by MOSS image edit.", accepts=("image",), produces=("image",))
def _variations(ctx, params):
    value = params.get("image") or (ctx.earlier_files() or [""])[-1]
    count = max(1, min(int(params.get("count") or 3), 6))
    item = ctx.app.library.get(str(value)) if value and not Path(str(value)).is_file() else None
    asked = (item or {}).get("recipe", {}).get("asked") if item else None
    if asked and asked.get("prompt"):
        p = {k: v for k, v in asked.items() if v not in (None, "")}
        p.pop("seed", None)
        return REGISTRY["image.draw"].run(ctx, {**p, "count": count, "poll": params.get("poll")})
    src = media.resolve_image(ctx.app, value)
    files, items = [], []
    for k in range(count):
        ctx.safe_point()
        got, recipe = run_comfy(ctx, moss_edit(1, size_from_image=True),
                                prompt="Make a variation of this picture: the same subject, style and colours, with "
                                       "small natural changes in pose, expression and details.",
                                negative=MOSS_EDIT_NEGATIVE, images=[str(src)], poll=params.get("poll"))
        files += got
        items.append(ctx.app.library.add("result", f"Variation {k + 1}: {src.stem}"[:80], recipe={**recipe, "source": str(src)},
                                         files={"image": got}, tags=["made", "variation"]))
    return {"files": files, "items": items}


@register("writing.add_script", "Add a script as a chapter", "Writing", "light", None,
          "Adds a script or text you give as the project's next chapter, so it can be storyboarded and drawn.",
          accepts=("text",), produces=("text",))
def _add_script(ctx, params):
    from .story.blocks import story_for
    text = str(params.get("script") or params.get("text") or "").strip()
    if len(text.split()) < 20:
        raise PlainError("Paste the script first (at least a few lines).", "no_script")
    store = story_for(ctx, params)
    n = (max(store.chapter_numbers()) + 1) if store.chapter_numbers() else 1
    store.save_chapter_text(n, text)
    store.save_chapter(n, {"number": n, "title": str(params.get("title") or f"Script {n}"), "source": "imported",
                           "written": True, "words": len(text.split()), "made": time.time()})
    return {"chapter": n, "files": []}


@register("backup.run", "Back up", "System", "light", None,
          "Keeps what can't be made again (projects, library, settings) on this PC, each file once, thinned to 7 "
          "daily, 4 weekly and 6 monthly backups under the size limit.", accepts=(), produces=())
def _backup_run(ctx, params):
    from . import backup
    ctx.progress(None)
    res = backup.run(ctx.app.paths, ctx.app.settings)
    if not res.get("ok"):
        raise PlainError(res.get("why") or "The backup couldn't be made.", "backup_failed")
    return {k: res[k] for k in ("id", "folder", "files", "new_or_changed", "added_bytes", "store_bytes", "backups")}


@register("comfy.update_check", "Check ComfyUI after an update", "System", "standard", "comfyui",
          "After ComfyUI updates itself: looks for every node Vyru uses, draws one small made-up picture and writes a "
          "short report in logs (nothing is sent anywhere).", accepts=(), produces=())
def _comfy_update_check(ctx, params):
    import json as _json
    from pathlib import Path as _Path
    from . import comfywatch
    from .blocks import load_workflow, run_comfy
    change_file = _Path(ctx.app.paths.data) / "comfy_change.json"
    try:
        change = _json.loads(change_file.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        change = {"before": {}, "now": comfywatch.read_now(ctx.app.comfy)}
    ctx.app._comfy_nodes = None   # ComfyUI's node list is read again
    t0 = time.time()
    try:
        files, _ = run_comfy(ctx, load_workflow(ctx, "moss_txt2img"), prompt=comfywatch.TEST_PROMPT,
                             negative="text, watermark", seed=7, width=512, height=512, poll=params.get("poll"))
        test = {"ok": bool(files), "seconds": round(time.time() - t0)}
        for f in files:
            _Path(f).unlink(missing_ok=True)   # only a test: the picture isn't kept
    except Exception as e:  # noqa: BLE001 - the failure is what the report is for
        test = {"ok": False, "error": f"{type(e).__name__}: {e}"}
    out = comfywatch.report(ctx.app, change, test)
    change_file.unlink(missing_ok=True)
    return {"report": str(out), "ok": test.get("ok")}


@register("templates.examples", "Example pictures for the templates", "System", "heavy", "comfyui",
          "Draws one made-up example picture for each template card that has none yet (kept in web\\examples on "
          "this PC; your own results replace them on the cards).", accepts=(), produces=())
def _template_examples(ctx, params):
    from PIL import Image
    from . import prompts
    from .blocks import load_workflow, run_comfy
    from .template_examples import EXAMPLES, folder, missing
    todo = [t for t in (params.get("only") or missing(ctx.app)) if t in EXAMPLES]
    out = folder(ctx.app.paths)
    out.mkdir(parents=True, exist_ok=True)
    graph = load_workflow(ctx, "moss_txt2img")
    made = []
    for k, tid in enumerate(todo):
        ctx.safe_point()
        words, style = EXAMPLES[tid]
        files, _ = run_comfy(ctx, graph, prompt=prompts.scene_prompt(words, style), negative=prompts.negative(),
                             seed=1000 + k, width=1024, height=768, poll=params.get("poll"))
        if files:
            with Image.open(files[0]) as im:
                im = im.convert("RGB")
                im.thumbnail((640, 640))
                im.save(out / f"{tid}.jpg", quality=85)
            for f in files:
                Path(f).unlink(missing_ok=True)
            made.append(tid)
        ctx.progress((k + 1) / len(todo))
    return {"made": made, "folder": str(out)}


@register("models.download", "Download an approved model", "System", "light", None,
          "Fetches a model you approved on the Models card into the right ComfyUI folder, checks it and switches "
          "it on.", accepts=(), produces=("file",))
def _models_download(ctx, params):
    from .models_admin import SUGGESTED, download_suggested
    sid = params.get("id")
    if sid not in SUGGESTED:
        raise PlainError("Vyru doesn't know that model.", "unknown_model")
    if not params.get("approved"):
        raise PlainError("A download only starts after you approve it on the Models card.", "not_approved")
    try:
        files = download_suggested(ctx.app, sid, progress=lambda done, total: ctx.progress(done / total if total else None))
    except PermissionError as e:
        raise PlainError(str(e), "internet_off") from None
    return {"files": files}


@register("models.look_test", "Realistic look test", "Image", "heavy", "comfyui",
          "Draws the same six made-up realistic scenes twice with each realistic model on this PC; you compare the "
          "sheets and pick the one Vyru uses for realistic pictures.", produces=("image",))
def _models_look_test(ctx, params):
    import time as _time
    from . import looktest
    models = params.get("models") or looktest.candidates(ctx.app, "picture", "realistic")
    out = ctx.app.paths.library / "look-tests" / _time.strftime("realistic-%Y%m%d-%H%M%S")
    results = looktest.run(ctx, out, models, looktest.realistic_scenes())
    for r in results:
        ctx.app.library.add("result", f"Realistic look test: {r['name']}", recipe={"look_test": "realistic", "model": r["id"]},
                            files={"image": [r["sheet"]] + [f for v in r["files"].values() for f in v]},
                            tags=["look-test", "realistic"])
    return {"files": [r["sheet"] for r in results], "models": [r["id"] for r in results]}


@register("media.preview", "Light copy of a big video", "Video", "light", None,
          "A 720p copy of a big uploaded video so it plays smoothly while you edit; only Cleanup's Free up clears it.",
          accepts=("video",), produces=("video",))
def _media_preview(ctx, params):
    from .uploads import make_preview
    out = make_preview(ctx.app, str(params.get("item") or ""))
    return {"files": [str(out)] if out else [], "items": []}
