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


@register("comfy.workflow", "Run a ComfyUI workflow", "Image", "standard", "comfyui",
          "Runs a saved ComfyUI workflow (API format) with the prompt, seed, size and images filled in.",
          accepts=("text", "image"), produces=("image", "video", "audio"))
def _comfy_workflow(ctx, params):
    from .clients.comfy import fill_workflow, read_workflow
    graph = params.get("graph")
    if graph is None:
        path = ctx.app.paths.workflows / f"{params['workflow']}.json"
        graph = json.loads(path.read_text(encoding="utf-8"))
    info = read_workflow(graph)
    seed = params.get("seed")
    if seed is None:
        seed = random.randint(1, 2**48)
    w, h = params.get("width"), params.get("height")
    if not (w and h) and params.get("shape") in SHAPES:
        w, h = SHAPES[params["shape"]]
    if ctx.lighter and w and h:  # retry after out-of-memory: smaller, then upscale later
        w, h = int(w * 0.75) // 8 * 8, int(h * 0.75) // 8 * 8
    filled = fill_workflow(graph, info, prompt=params.get("prompt"), negative=params.get("negative"),
                           seed=seed, width=w, height=h, images=params.get("images"))
    ctx.acquire_gpu("comfyui", need_mb=params.get("need_mb", 0))
    comfy = ctx.app.comfy
    prompt_id = comfy.queue(filled)
    from .engine.jobs import InterruptForPause, JobStopped
    try:
        history = comfy.wait(prompt_id, timeout=params.get("timeout", 3600), poll=params.get("poll", 1.0),
                             on_progress=lambda running: ctx.progress(None), safe_point=ctx.poll_point)
    except (InterruptForPause, JobStopped):
        comfy.interrupt()  # frees the card now; this piece is redone after the pause
        raise
    saved = []
    for f in comfy.outputs(history):
        data = comfy.view(f["filename"], f.get("subfolder", ""), f.get("type", "output"))
        saved.append(str(ctx.save_output(f["filename"], data)))
        ctx.app.delete_comfy_copy(f)
    ctx.progress(1.0)
    return {"files": saved, "recipe": {"seed": seed, "width": w, "height": h,
                                       "workflow": params.get("workflow", "inline"), "models": info.models}}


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
planned("image.draw", "Draw", "Image", "standard", "comfyui",
        "Text to image with character references, poses, depth and a box per character.", ("text", "item"), ("image",))
planned("edit.fix_spot", "Fix a spot", "Edit", "standard", "comfyui", "Redraws one marked area.", ("image",), ("image",))
planned("edit.extend", "Extend", "Edit", "standard", "comfyui", "Extends the canvas outward.", ("image",), ("image",))
planned("edit.upscale", "Upscale", "Edit", "standard", "comfyui", "Upscales for print or video.", ("image", "video"), ("image", "video"))
planned("edit.remove_background", "Remove background", "Edit", "standard", "comfyui", "Cuts the subject out.", ("image",), ("image",))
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
planned("export.webtoon", "Webtoon slices", "Export", "light", None, "800×1280 slices for webtoon platforms.", ("image",), ("file",))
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
