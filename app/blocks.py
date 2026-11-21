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
              images=None, need_mb: int = 0, timeout: float = 3600, poll: float = 1.0) -> tuple[list[str], dict]:
    """Shared by every ComfyUI block: check nodes and models, take the card, queue, wait (games
    interrupt and the piece is redone after), save the results, delete ComfyUI's own copies."""
    from .clients.comfy import fill_workflow, read_workflow
    from .engine.jobs import InterruptForPause, JobStopped
    from .modelcheck import check_graph
    info = read_workflow(graph)
    if seed is None and info.seeds:
        seed = random.randint(1, 2**48)
    if ctx.lighter and width and height:  # retry after out-of-memory: smaller, upscale later
        width, height = int(width * 0.75) // 8 * 8, int(height * 0.75) // 8 * 8
    comfy = ctx.app.comfy
    uploaded = [comfy.upload_image(Path(p).read_bytes(), f"vyru_{Path(p).name}") for p in (images or [])]
    filled = fill_workflow(graph, info, prompt=prompt, negative=negative, seed=seed, width=width, height=height,
                           images=uploaded or None)
    check_graph(filled, ctx.app.comfy_nodes(), ctx.app.model_index)
    ctx.acquire_gpu("comfyui", need_mb=need_mb)
    prompt_id = comfy.queue(filled)
    try:
        history = comfy.wait(prompt_id, timeout=timeout, poll=poll, on_progress=lambda running: ctx.progress(None),
                             safe_point=ctx.poll_point)
    except (InterruptForPause, JobStopped):
        comfy.interrupt()  # frees the card now; this piece is redone after the pause
        raise
    saved = []
    for f in comfy.outputs(history):
        data = comfy.view(f["filename"], f.get("subfolder", ""), f.get("type", "output"))
        saved.append(str(ctx.save_output(f["filename"], data)))
        ctx.app.delete_comfy_copy(f)
    return saved, {"seed": seed, "width": width, "height": height, "models": info.models}


def load_workflow(ctx, name: str) -> dict:
    return json.loads((ctx.app.paths.workflows / f"{name}.json").read_text(encoding="utf-8"))


@register("comfy.workflow", "Run a ComfyUI workflow", "Image", "standard", "comfyui",
          "Runs a saved ComfyUI workflow (API format) with the prompt, seed, size and images filled in.",
          accepts=("text", "image"), produces=("image", "video", "audio"))
def _comfy_workflow(ctx, params):
    graph = params.get("graph") or load_workflow(ctx, params["workflow"])
    w, h = params.get("width"), params.get("height")
    if not (w and h) and params.get("shape") in SHAPES:
        w, h = SHAPES[params["shape"]]
    files, recipe = run_comfy(ctx, graph, prompt=params.get("prompt"), negative=params.get("negative"),
                              seed=params.get("seed"), width=w, height=h, images=params.get("images"),
                              need_mb=params.get("need_mb", 0), timeout=params.get("timeout", 3600),
                              poll=params.get("poll", 1.0))
    ctx.progress(1.0)
    return {"files": files, "recipe": {**recipe, "workflow": params.get("workflow", "inline")}}


@register("image.draw", "Draw", "Image", "standard", "comfyui",
          "Text to image in a style, with Manhwa Studio 1.0's proven prompt lines; every picture keeps its recipe.",
          accepts=("text", "item"), produces=("image",))
def _image_draw(ctx, params):
    from . import prompts
    workflow = params.get("workflow") or "moss_txt2img"
    graph = load_workflow(ctx, workflow)
    w, h = params.get("width"), params.get("height")
    if not (w and h):
        w, h = SHAPES.get(params.get("shape") or ("portrait" if params.get("kind") == "sheet" else "square"))
    subject = params.get("prompt") or params.get("scene") or ""
    style = params.get("style")
    people, adults = params.get("people"), bool(params.get("adults"))
    text = (prompts.sheet_prompt(subject, style) if params.get("kind") == "sheet"
            else prompts.scene_prompt(subject, style, people, adults))
    neg = prompts.negative(params.get("negative", ""), people, adults)
    count = max(1, min(int(params.get("count", 1)), 8))
    files, items = [], []
    for i in range(count):
        ctx.safe_point()
        got, recipe = run_comfy(ctx, graph, prompt=text, negative=neg, seed=params.get("seed") if count == 1 else None,
                                width=w, height=h, poll=params.get("poll", 1.0))
        recipe.update({"prompt": text, "negative": neg, "workflow": workflow, "style": style})
        for f in got:
            items.append(ctx.app.library.add("result", Path(f).stem, recipe=recipe, files={"image": [f]},
                                             tags=[t for t in ("made", style) if t]))
        files += got
        ctx.progress((i + 1) / count)
    return {"files": files, "items": items}


def _edit_images(ctx, params, workflow: str, model_key: str | None = None, model: str | None = None):
    graph = load_workflow(ctx, workflow)
    if model_key and model:
        for node in graph.values():
            if model_key in node.get("inputs", {}):
                node["inputs"][model_key] = model
    sources = params.get("images") or ctx.earlier_files()
    if not sources:
        raise ValueError("There's no picture to work on yet.")
    files = []
    for i, src in enumerate(sources):
        ctx.safe_point()
        got, _ = run_comfy(ctx, graph, images=[src], poll=params.get("poll", 1.0))
        files += got
        ctx.progress((i + 1) / len(sources))
    return {"files": files, "sources": sources}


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
          "Stacks finished panels into one long strip (800 px wide, 1.0's gaps) and cuts it into 800×1280 slices.",
          accepts=("image",), produces=("file",))
def _export_webtoon(ctx, params):
    from .exporting import webtoon_slices
    sources = params.get("images") or ctx.earlier_files()
    if not sources:
        raise ValueError("There are no finished panels to slice yet.")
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
planned("gemma.story_memory", "Story memory", "Writing", "light", "gemma",
        "Builds and checks the story memory after each chapter.", ("text",), ("memory",))
planned("writing.import_novel", "Import a novel", "Writing", "light", None,
        "Splits a Word, text or PDF novel into chapters.", ("file",), ("text",))
planned("writing.storyboard", "Storyboard", "Writing", "light", "gemma",
        "Breaks a script or idea into shots with size, angle and characters.", ("text",), ("shots",))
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
planned("check.image", "Quality check", "Quality", "light", "checks",
        "Character match, prompt match, stray text, people count and blur, then Gemma.", ("image",), ("report",))
planned("lora.package", "LoRA training package", "Characters", "light", None,
        "Picks images, writes captions and packs a training set for HBL.", ("item",), ("file",))
