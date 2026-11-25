"""Building blocks. A block does one job; any block's result can feed any block
that accepts it. Templates chain blocks; the engine room runs them as job steps.

Blocks marked 'planned' are registered so templates and docs can name them;
their handlers are filled in part by part during the build and signed off one
by one.
"""
from __future__ import annotations

import json
import random
import time
from pathlib import Path
from dataclasses import dataclass, field
from typing import Callable

WEIGHTS = ("light", "standard", "heavy")
SHAPES = {"square": (1024, 1024), "portrait": (832, 1216), "landscape": (1216, 832)}  # 1.0's proven sizes


class NotBuiltYet(RuntimeError):
    pass


from .engine.watchdog import PlainError  # noqa: E402 — blocks raise it for plain-language failures


@dataclass
class Block:
    name: str
    label: str
    group: str
    weight: str
    holder: str | None            # who needs the GPU: gemma, comfyui, blender, audio, checks, or None
    help: str
    handler: Callable | None = None
    need_mb: int = 0
    accepts: tuple = ()
    produces: tuple = ()
    status: str = "planned"        # planned | built | signed_off

    def run(self, ctx, params: dict) -> dict:
        if not self.handler:
            raise NotBuiltYet(f"The {self.label} block isn't built yet.")
        return self.handler(ctx, params) or {}


REGISTRY: dict[str, Block] = {}


def register(name, label, group, weight, holder, help, accepts=(), produces=(), need_mb=0, status="planned"):
    assert weight in WEIGHTS, weight

    def wrap(fn=None):
        REGISTRY[name] = Block(name, label, group, weight, holder, help, fn, need_mb, tuple(accepts),
                               tuple(produces), "built" if fn else status)
        return fn
    return wrap


def planned(name, label, group, weight, holder, help, accepts=(), produces=()):
    register(name, label, group, weight, holder, help, accepts, produces)()


# ---------------------------------------------------------------- built blocks

@register("gemma.text", "Gemma writes", "Writing", "light", "gemma",
          "Gemma writes or rewrites text from instructions. Keep Alive 0 frees the card after each reply.",
          accepts=("text",), produces=("text",))
def _gemma_text(ctx, params):
    ctx.acquire_gpu("gemma")
    model = ctx.app.guide_model()
    text = ctx.app.ollama.generate(model, params["prompt"], system=params.get("system"))
    ctx.progress(1.0)
    return {"text": text}


def run_comfy(ctx, graph: dict, *, prompt=None, negative=None, seed=None, width=None, height=None,
              images=None, need_mb: int = 0, timeout: float = 3600, poll: float | None = None,
              audio=None) -> tuple[list[str], dict]:
    """Shared by every ComfyUI block: check nodes and models, take the card, queue, wait (games
    interrupt and the piece is redone after), save the results, delete ComfyUI's own copies."""
    from .clients.comfy import fill_workflow, read_workflow
    from .engine.jobs import InterruptForPause, JobStopped
    from .modelcheck import check_graph
    poll = poll or getattr(ctx.app, "comfy_poll", 1.0)
    info = read_workflow(graph)
    if seed is None and info.seeds:
        seed = random.randint(1, 2**48)
    if ctx.lighter and width and height:  # retry after out-of-memory: smaller, upscale later
        width, height = int(width * 0.75) // 8 * 8, int(height * 0.75) // 8 * 8
    if ctx.lighter:   # ... and the pictures it is given too (a MOSS edit's size comes from its pictures)
        graph = json.loads(json.dumps(graph))
        for node in graph.values():
            if node.get("class_type") == "ImageScaleToTotalPixels":
                node["inputs"]["megapixels"] = round(float(node["inputs"].get("megapixels", 1.0)) * 0.6, 2)
    comfy = ctx.app.comfy
    uploaded = [comfy.upload_file(p, f"vyru_{Path(p).name}") for p in (images or [])]
    filled = fill_workflow(graph, info, prompt=prompt, negative=negative, seed=seed, width=width, height=height,
                           images=uploaded or None)
    if audio:   # a voice for the graph's LoadAudio node (lip sync)
        name = comfy.upload_file(audio, f"vyru_{Path(audio).name}")
        for node in filled.values():
            if node.get("class_type") == "LoadAudio":
                node["inputs"]["audio"] = name
    check_graph(filled, ctx.app.comfy_nodes(), ctx.app.model_index)
    ctx.acquire_gpu("comfyui", need_mb=need_mb)
    prompt_id = comfy.queue(filled)
    try:
        history = comfy.wait(prompt_id, timeout=timeout, poll=poll, on_progress=lambda running: ctx.progress(None),
                             safe_point=ctx.poll_point)
    except (InterruptForPause, JobStopped):
        comfy.interrupt()  # frees the card now; this piece is redone after the pause
        raise
    except TimeoutError:
        # far too long: stop it in ComfyUI too, or it keeps the card and everything after it waits behind it (a real
        # check, 25 Nov 2026: Vyru's retry queued behind its own stuck picture)
        try:
            comfy.interrupt()
        except Exception:  # noqa: BLE001
            pass
        raise
    saved = []
    for f in comfy.outputs(history):
        data = comfy.view(f["filename"], f.get("subfolder", ""), f.get("type", "output"))
        saved.append(str(ctx.save_output(f["filename"], data)))
        ctx.app.delete_comfy_copy(f)
    return saved, {"seed": seed, "width": width, "height": height, "models": info.models}


def load_workflow(ctx, name: str) -> dict:
    return json.loads((ctx.app.paths.workflows / f"{name}.json").read_text(encoding="utf-8"))


def _checks_wanted(params: dict) -> bool:
    """Every picture is checked unless a template or step turns checks off with "checks": []."""
    return params.get("checks") != []


def _keep_result(ctx, f: str, recipe: dict, report: dict | None, style: str | None) -> str:
    """Save a picture to the library with its recipe; one that still fails its checks goes to the review tray."""
    from .checks.redraw import summary
    tags = [t for t in ("made", style) if t]
    if report and not report["ok"]:
        tags.append("review")
    data = {"checks": summary(report)} if report else None
    return ctx.app.library.add("result", result_name(recipe, f), recipe=recipe, files={"image": [f]}, tags=tags,
                               data=data)


def result_name(recipe: dict, f: str, words: int = 8) -> str:
    """A library name you can recognise and search for: the first words of what you asked for
    (never ComfyUI's own file name, unless nothing was asked in words)."""
    asked = (recipe.get("asked") or {}).get("prompt") or ""
    said = asked.split()
    if not said:
        return Path(f).stem
    name = " ".join(said[:words]).rstrip(",.;:")
    return name[:1].upper() + name[1:] + ("…" if len(said) > words else "")


@register("comfy.workflow", "Run a ComfyUI workflow", "Image", "standard", "comfyui",
          "Runs a saved ComfyUI workflow (API format) with the prompt, seed, size and images filled in. "
          "Pictures it makes are checked and redrawn like Draw's.",
          accepts=("text", "image"), produces=("image", "video", "audio"))
def _comfy_workflow(ctx, params):
    from .checks import Request
    from .checks.redraw import draw_checked, summary
    graph = params.get("graph") or load_workflow(ctx, params["workflow"])
    w, h = params.get("width"), params.get("height")
    if not (w and h) and params.get("shape") in SHAPES:
        w, h = SHAPES[params["shape"]]

    def draw(fixes, seed):
        prompt, negative = params.get("prompt"), params.get("negative")
        if prompt and fixes["prompt"]:
            prompt = prompt + " " + " ".join(fixes["prompt"])
        if fixes["negative"]:
            negative = ", ".join(([negative] if negative else []) + fixes["negative"])
        return run_comfy(ctx, graph, prompt=prompt, negative=negative, seed=seed, width=w, height=h,
                         images=params.get("images"), need_mb=params.get("need_mb", 0),
                         timeout=params.get("timeout", 3600), poll=params.get("poll"))
    try:
        if _checks_wanted(params):
            files, recipe, report = draw_checked(ctx, draw, Request.from_params(params), params.get("seed"))
        else:
            (files, recipe), report = draw({"prompt": [], "negative": []}, params.get("seed")), None
    finally:
        ctx.app.check_models.release()
    ctx.progress(1.0)
    out = {"files": files, "recipe": {**recipe, "workflow": params.get("workflow", "inline")}}
    if report:
        out["checks"] = [summary(report)]
    return out


@register("image.draw", "Draw", "Image", "standard", "comfyui",
          "Text to image in a style, with Manhwa Studio 1.0's proven prompt lines; every picture keeps its recipe, "
          "is checked (blur, stray text, people count, prompt match, character match) and is redrawn if it fails.",
          accepts=("text", "item"), produces=("image",))
def _image_draw(ctx, params):
    from . import prompts
    from .checks import Request
    from .checks.redraw import draw_checked, summary
    workflow = params.get("workflow") or "moss_txt2img"
    graph = load_workflow(ctx, workflow)
    w, h = params.get("width"), params.get("height")
    shape = params.get("shape") or ("portrait" if params.get("kind") == "sheet" else "square")
    if not (w and h):
        w, h = SHAPES.get(shape, SHAPES["square"])
    subject = params.get("prompt") or params.get("scene") or ""
    style = params.get("style")
    people, adults = params.get("people"), bool(params.get("adults"))
    sheet = params.get("kind") == "sheet"
    text = prompts.sheet_prompt(subject, style) if sheet else prompts.scene_prompt(
        subject, style, people, adults, busy=bool(people) and ctx.app.is_busy(subject, style))
    neg = prompts.negative(params.get("negative", ""), people, adults)
    request = Request.from_params({**params, "prompt": subject})
    # characters from the library are drawn from their reference sheets (MOSS image edit), not only from words
    from . import characters as ch
    from .checks.marks import family
    chars = [] if sheet else ch.resolve_characters(ctx.app, params.get("characters"))
    kit = ch.resolve_style_kit(ctx.app, params.get("style_kit"))
    if not kit and params.get("style_ref"):   # "Use as reference": one of your pictures as the style to draw in
        try:
            from .media import resolve_image
            kit = {"id": None, "name": "reference", "samples": [str(resolve_image(ctx.app, params["style_ref"]))],
                   "words": "", "family": None}
        except PlainError:
            kit = None
    faces = {}
    if chars and family(style) == "realistic":   # realistic people: their face up close beside the sheet
        for c in chars:
            close = ch.face_closeup(ctx.app, c["references"][0]) if c.get("references") else None
            if close:
                faces[c["name"]] = close
    refs, ref_words = ch.reference_plan(chars, kit, faces) if (chars or kit) and not params.get("workflow") else ([], "")
    if refs:
        from .graphs import MOSS_EDIT_NEGATIVE, moss_edit
        graph, workflow = moss_edit(len(refs), size_from_image=False), "moss_reference"
        text = text + " " + ref_words
        neg = ", ".join([MOSS_EDIT_NEGATIVE, neg])
    if chars:
        request.characters = ch.check_characters(chars)
    if sheet:  # a sheet shows one person several times, and is itself the reference
        request.people, request.characters = None, []
    # which model draws it (model cards): your pick, a look-test pick, or the rules; references need MOSS
    choice = {"id": "moss", "name": "MOSS Image", "why": "Draws from the character's reference sheets."} if refs else \
        ({"id": None, "name": workflow, "why": "The workflow you chose."} if params.get("workflow") else None)
    if choice is None:
        from .modelcards import choose
        choice = choose(ctx.app, "picture", style, wanted=params.get("model"), text=subject)
        if not choice.get("id"):
            choice = {"id": "moss", "name": "MOSS Image", "why": "The model Vyru was built with."}
    from .modeldraw import DRAWABLE
    use_card = choice["id"] in DRAWABLE and choice["id"] != "moss" and not sheet
    asked = {"prompt": subject, "style": style, "people": people, "adults": adults, "shape": shape,
             "kind": params.get("kind"), "workflow": workflow, "negative": params.get("negative", ""),
             "checks": params.get("checks"), "objects": params.get("objects"), "characters": params.get("characters"),
             **({"model": params["model"]} if params.get("model") else {})}
    count = max(1, min(int(params.get("count", 1)), 8))
    files, items, reports = [], [], []

    def draw(fixes, seed):
        t = text + ("" if not fixes["prompt"] else " " + " ".join(fixes["prompt"]))
        n = ", ".join([neg] + fixes["negative"])
        if use_card:
            from .modeldraw import draw as draw_with
            got, recipe = draw_with(ctx, choice["id"], sentences=t, negative=n, size=(w, h), seed=seed)
        else:
            got, recipe = run_comfy(ctx, graph, prompt=t, negative=n, seed=seed, width=w, height=h,
                                    images=refs or None, poll=params.get("poll"))
        recipe.update({"prompt": recipe.get("prompt") if use_card else t, "negative": n, "workflow":
                       choice["id"] if use_card else workflow, "style": style, "model": choice["name"],
                       "model_why": choice["why"], **({"references": refs} if refs else {})})
        return got, recipe
    try:
        for i in range(count):
            ctx.safe_point()
            seed = params.get("seed") if count == 1 else None
            if _checks_wanted(params):
                got, recipe, report = draw_checked(ctx, draw, request, seed)
            else:
                (got, recipe), report = draw({"prompt": [], "negative": []}, seed), None
            recipe["asked"] = asked
            for f in got:
                items.append(_keep_result(ctx, f, recipe, report, style))
            files += got
            if report:
                reports.append(summary(report))
            ctx.progress((i + 1) / count)
    finally:
        ctx.app.check_models.release()
    return {"files": files, "items": items, "checks": reports, "model": choice["name"], "why": choice["why"],
            "review": [iid for iid, r in zip(items, reports) if r and not r["ok"]]}


@register("check.image", "Quality check", "Quality", "light", None,
          "Checks pictures made earlier (or given): blur, stray text, people and object count, prompt match and "
          "character match. Pictures that fail go to the review tray; nothing is redrawn here.",
          accepts=("image",), produces=("image", "report"))
def _check_image(ctx, params):
    from .checks import Request
    from .checks.redraw import summary
    sources = params.get("images") or ctx.earlier_files()
    if not sources:
        raise PlainError("There are no pictures to check yet.")
    request = Request.from_params(params)
    reports, review = [], []
    try:
        for i, src in enumerate(sources):
            ctx.safe_point()
            report = ctx.app.check(src, request)
            ctx.app.log.write("check", job=ctx.job["id"], step=ctx.idx, attempt=1, ok=report["ok"],
                              failed="+".join(report["failed"]) or "-", seconds=report["seconds"])
            s = summary(report)
            reports.append({"file": src, **s})
            if not report["ok"]:
                review.append(ctx.app.library.to_review(src, s))
            ctx.progress((i + 1) / len(sources))
    finally:
        ctx.app.check_models.release()
    return {"files": list(sources), "checks": reports, "review": review}


def _edit_images(ctx, params, workflow: str, model_key: str | None = None, model: str | None = None):
    graph = load_workflow(ctx, workflow)
    if model_key and model:
        for node in graph.values():
            if model_key in node.get("inputs", {}):
                node["inputs"][model_key] = model
    from .media import resolve_image
    sources = params.get("images") or ctx.earlier_files()
    if isinstance(sources, str):
        sources = [sources]
    if not sources:
        raise PlainError("There's no picture to work on yet.")
    sources = [str(resolve_image(ctx.app, src)) for src in sources]
    files, items = [], []
    for i, src in enumerate(sources):
        ctx.safe_point()
        got, recipe = run_comfy(ctx, graph, images=[src], poll=params.get("poll"))
        files += got
        if params.get("keep", True):
            for f in got:
                iid = ctx.app.library.add("result", f"{workflow.replace('_', ' ').capitalize()}: {Path(src).stem}"[:80],
                                          recipe={**recipe, "workflow": workflow, "source": src}, files={"image": [f]},
                                          tags=["made", "edit", workflow])
                items.append(iid)
        ctx.progress((i + 1) / len(sources))
    return {"files": files, "sources": sources, "items": items}


@register("edit.upscale", "Upscale", "Edit", "standard", "comfyui",
          "Upscales pictures 4× (anime model for drawn styles, general model for realistic).",
          accepts=("image",), produces=("image",))
def _edit_upscale(ctx, params):
    drawn = params.get("style") not in ("realistic",)
    model = params.get("model") or ("RealESRGAN_x4plus_anime_6B.pth" if drawn else "RealESRGAN_x4plus.pth")
    return _edit_images(ctx, params, "upscale", "model_name", model)


@register("edit.remove_background", "Remove background", "Edit", "standard", "comfyui",
          "Cuts the subject out with BiRefNet; the result keeps transparency.", accepts=("image",), produces=("image",))
def _edit_remove_background(ctx, params):
    return _edit_images(ctx, params, "remove_background")


@register("export.webtoon", "Webtoon slices", "Export", "light", None,
          "Stacks finished panels into one long strip (800 px wide, 1.0's gaps) and cuts it into 800×1280 slices. "
          "For a storyboarded chapter the speech bubbles, thoughts, narration and sound effects are lettered in "
          "the white space above each panel.", accepts=("image",), produces=("file",))
def _export_webtoon(ctx, params):
    from .exporting import webtoon_slices
    if params.get("chapter") not in (None, ""):
        from .story.blocks import webtoon_for_chapter
        out = webtoon_for_chapter(ctx, params)
        ctx.progress(1.0)
        return out
    sources = params.get("images") or ctx.earlier_files()
    if not sources:
        raise PlainError("There are no finished panels to slice yet.")
    folder = ctx.app.output_folder(ctx.job).parent / "exports" / time.strftime("webtoon-%Y%m%d-%H%M%S")
    files = webtoon_slices(sources, folder, width=int(params.get("width", 800)), height=int(params.get("height", 1280)),
                           gap=int(params.get("gap", 200)), quality=int(params.get("quality", 92)))
    ctx.progress(1.0)
    return {"files": [str(f) for f in files]}


@register("test.wait", "Test step", "System", "light", None,
          "Used by the self-check: waits in small steps with safe points.")
def _test_wait(ctx, params):
    n = int(params.get("ticks", 3))
    for i in range(n):
        ctx.safe_point()
        time.sleep(float(params.get("tick_s", 0.01)))
        ctx.progress((i + 1) / n)
    return {"ticks": n}


@register("test.gpu", "Test GPU step", "System", "standard", "comfyui",
          "Used by the self-check: takes the card, then waits.")
def _test_gpu(ctx, params):
    ctx.acquire_gpu(params.get("holder", "comfyui"), need_mb=params.get("need_mb", 0))
    return _test_wait(ctx, params)


@register("test.oom_once", "Test out-of-memory", "System", "standard", None,
          "Used by the self-check: fails with out-of-memory unless retried with lighter settings.")
def _test_oom(ctx, params):
    if not ctx.lighter:
        raise RuntimeError("CUDA error: out of memory")
    return {"lighter": True}


# ---------------------------------------------------------------- planned blocks

planned("gemma.plan", "Gemma guide", "Guide", "light", "gemma",
        "Turns your words into a plan for a template and asks about the gaps.")
planned("edit.fix_spot", "Fix a spot", "Edit", "standard", "comfyui", "Redraws one marked area.", ("image",), ("image",))
planned("edit.extend", "Extend", "Edit", "standard", "comfyui", "Extends the canvas outward.", ("image",), ("image",))
planned("edit.restyle", "Restyle", "Edit", "standard", "comfyui", "Redraws a picture in another style.", ("image",), ("image",))
planned("edit.outfit_swap", "Swap outfit", "Edit", "standard", "comfyui", "Changes clothes, keeps the person.", ("image",), ("image",))
planned("video.animate", "Animate", "Video", "heavy", "comfyui",
        "Image to video, camera moves, first and last frame.", ("image", "text"), ("video",))
planned("video.extend", "Carry on a video", "Video", "heavy", "comfyui",
        "New shots start from a video's end and match its faces and style.", ("video",), ("video",))
planned("video.smooth", "Smooth and upscale video", "Video", "heavy", "comfyui", "Frame smoothing and upscaling.", ("video",), ("video",))
planned("audio.voice", "Character voice", "Audio", "standard", "audio", "Voice lines and narration.", ("text", "item"), ("audio",))
planned("audio.effects", "Sound effects", "Audio", "standard", "comfyui", "Sound effects from a description.", ("text",), ("audio",))
planned("audio.transcribe", "Subtitles from voice", "Audio", "light", "audio", "Speech to subtitles.", ("audio",), ("text",))
planned("timeline.render", "Timeline render", "Timeline", "heavy", None, "Final render of the timeline with ffmpeg.", ("timeline",), ("video",))
planned("export.pdf", "Print PDF", "Export", "light", None, "Comic pages as a print PDF.", ("image",), ("file",))
planned("export.video_preset", "Platform video", "Export", "standard", None, "Vertical or landscape platform presets.", ("video",), ("file",))
planned("design3d.build", "Build in SketchUp", "3D design", "light", None,
        "Builds a design in SketchUp through the Vyru add-on, parts grouped and named.", ("text", "image", "file"), ("model",))
planned("design3d.edit", "Edit a part", "3D design", "light", None, "Changes only the part asked for, with undo.", ("model",), ("model",))
planned("design3d.render", "Render in Blender", "3D design", "heavy", "blender",
        "Realistic stills and walkthroughs; also poses, depth and outlines for ComfyUI.", ("model",), ("image", "video"))
planned("material.from_photo", "Material from a photo", "Materials", "standard", None,
        "Straightens, de-shadows and tiles a photo, works out surface maps, asks real size.", ("image",), ("material",))
planned("lora.package", "LoRA training package", "Characters", "light", None,
        "Picks images, writes captions and packs a training set for HBL.", ("item",), ("file",))


from .story import blocks as _story_blocks  # noqa: E402,F401 — registers the writing and comics blocks
from . import character_blocks as _character_blocks  # noqa: E402,F401 — characters, style kits, LoRA
from . import edit_blocks as _edit_blocks  # noqa: E402,F401 — fix a spot, extend, restyle, outfit swap
from . import video_blocks as _video_blocks  # noqa: E402,F401 — animate, carry on, long video, smoothing
from . import audio_blocks as _audio_blocks  # noqa: E402,F401 — voices, effects, subtitles, timeline, export
from . import more_blocks as _more_blocks  # noqa: E402,F401 — strips, titles, character variants, variations
from . import design_blocks as _design_blocks  # noqa: E402,F401 — 3D design and materials
from . import books as _books  # noqa: E402,F401 — Books: the plan, changing a scene
from . import videos as _videos  # noqa: E402,F401 — Videos: putting what was made into a video in progress
from . import design_api as _design_api  # noqa: E402,F401 — 3D: exports, changes from SketchUp, people (MPFB)
