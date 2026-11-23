"""Blocks for 3D design and materials (see design3d.py, blender_script.py, materials.py)."""
from __future__ import annotations

import re

import base64
import json
import shutil
import time
from pathlib import Path

from . import design3d as d3
from . import media
from .blocks import register, run_comfy
from .engine.watchdog import PlainError


def blender(app):
    from .clients.background import BlenderClient
    override = getattr(app, "blender_command", None)
    if override:
        return BlenderClient(list(override))
    exe = app.settings.get("blender_exe")
    if not exe or not Path(exe).is_file():
        raise PlainError("Blender isn't set up yet: put the path to blender.exe in Settings.", "no_blender")
    return BlenderClient(exe)


def sketchup(app):
    """The SketchUp add-on, if SketchUp is open with it; None otherwise (Blender then builds alone)."""
    from .clients.sketchup import SketchUpClient
    from .clients.http import ServiceDown
    if getattr(app, "sketchup_off", False):   # real checks never build in your open SketchUp
        return None
    client = SketchUpClient(int(app.settings.get("sketchup_port")), timeout=5)
    try:
        client.hello()
        return client
    except (ServiceDown, OSError, ValueError):
        return None


def _gemma(ctx):
    from .story.writer import Gemma
    return Gemma(ctx)


def _in_sketchup(ctx, su, cmd: str, **args) -> str:
    """Sends the design to SketchUp too, when it's open. Blender has already built it, so a problem on the
    SketchUp side is reported, never a failed job (a part of the same name already in the open model, say)."""
    if not su:
        return ""
    from .clients.http import ServiceDown
    from .clients.sketchup import SketchUpError
    note = ""
    if isinstance(args.get("parts"), list):   # curved parts carry their drawn outline or path
        from .design3d import geometry
        args["parts"] = [{**p, **geometry(p)} for p in args["parts"]]
        if any(p.get("profile_local_mm") or p.get("path_local_mm") for p in args["parts"]):
            from .sketchup_install import draws_curves
            try:
                version = (su.hello() or {}).get("addon")
            except (SketchUpError, ServiceDown, OSError, ValueError):
                version = None
            if version and version != "standin" and not draws_curves(version):
                note = (f"SketchUp's Vyru add-on is version {version}: curved parts show as boxes there until you "
                        "update it (Settings → SketchUp → Install).")
    try:
        su.call(cmd, **args)
        return note
    except (SketchUpError, ServiceDown, OSError, ValueError) as e:
        ctx.app.log.write("sketchup_skipped", job=ctx.job["id"], error=type(e).__name__)
        return f"Built in Blender only: SketchUp said {str(e)[:120]}"


def build_and_render(ctx, spec: dict, out_dir: Path, stem: str, **job) -> dict:
    """Build the spec in Blender (in the background, no window) and render it."""
    ctx.safe_point()
    ctx.acquire_gpu("blender")
    t0 = time.time()
    from .design3d import for_builders
    res = blender(ctx.app).run(Path(__file__).with_name("blender_script.py"),
                               {"spec": for_builders(spec), "out_dir": str(out_dir), "stem": stem, **job},
                               timeout=job.get("timeout", 3 * 3600))
    ctx.app.log.write("blender_run", ok=res.get("ok"), secs=round(time.time() - t0, 1), device=res.get("device", "-"))
    ctx.progress(None)
    if not res.get("ok"):
        raise PlainError("Blender couldn't build or render the design: " + str(res.get("error", ""))[:200],
                         "blender_failed", fix=res.get("trace", ""))
    return res


def _material_specs(app, spec: dict, material_ref) -> dict:
    """A library material (from a photo or the free library) replaces the design's main material."""
    item = app.library.get(str(material_ref)) if material_ref else None
    if not item or item["kind"] != "material":
        return spec
    biggest = max(spec["parts"], key=lambda p: p["size_mm"][0] * p["size_mm"][1] * p["size_mm"][2])
    name = item["name"]
    for p in spec["parts"]:
        if p["material"] == biggest["material"]:
            p["material"] = name
    spec["materials"] = [m for m in spec.get("materials", []) if m["name"] != name] + [{
        "name": name, "color": item["data"].get("colour", [0.8, 0.8, 0.8]), "finish": item["data"].get("finish", "satin"),
        "albedo": (item["files"].get("albedo") or [""])[0], "normal": (item["files"].get("normal") or [""])[0],
        "size_mm": item["data"].get("size_mm", 600)}]
    return spec


def _design_item(ctx, iid) -> dict:
    item = ctx.app.library.get(str(iid or ""))
    if not item or "design" not in item["tags"] or not item["data"].get("spec"):
        raise PlainError("Pick a design from the library first.", "no_design")
    return item


@register("design3d.build", "Build a design", "3D design", "standard", "blender",
          "Gemma turns what you want (and the sizes you confirmed) into named parts; Vyru checks the sizes, builds "
          "the design in SketchUp through the Vyru add-on when SketchUp is open, and always in Blender for the "
          "previews. Any kind of design: furniture, products, tableware, signs, rooms.", accepts=("text", "image", "file"),
          produces=("model", "image"))
def _design_build(ctx, params):
    what = str(params.get("what") or params.get("description") or "").strip()
    if not what:
        raise PlainError("Say what to design.", "no_what")
    sizes = {k: d3.to_mm(params[k]) for k in ("width", "depth", "height") if params.get(k)}
    if len(sizes) < 3 and not params.get("allow_unsized"):
        raise PlainError("Confirm the width, depth and height first — a wrong size is costly in 3D.", "no_sizes")
    images = []
    if params.get("image"):   # a sketch, photo or floor plan: Gemma looks at it
        pic = media.resolve_image(ctx.app, params["image"])
        images = [base64.b64encode(pic.read_bytes()).decode()]
    mat = ctx.app.library.get(str(params.get("material"))) if params.get("material") else None
    wanted = [mat["name"] if mat else str(params["material"])] if params.get("material") else []
    first = d3.spec_messages(what, sizes, str(params.get("notes") or ""), wanted)
    gemma = _gemma(ctx)
    raw = gemma.json(first, d3.SPEC_SCHEMA, temperature=0.3, images=images or None)
    spec = d3.clean_spec(raw, sizes)
    found = d3.problems(spec, what=what)
    log = {"found": found, "rounds": 0}
    for _ in range(2):   # Gemma fixes what Vyru found; the version with the fewest problems is kept
        if not found:
            break
        log["rounds"] += 1
        raw2 = gemma.json(d3.fix_messages(first, raw, found), d3.SPEC_SCHEMA, temperature=0.2)
        try:
            spec2 = d3.clean_spec(raw2, sizes)
        except PlainError:
            continue
        found2 = d3.problems(spec2, what=what)
        if len(found2) < len(found):
            raw, spec, found = raw2, spec2, found2
    if found:
        # settling, then putting your overall size back, can open a gap again (a mug's handle slid onto the
        # body moves out when the mug is stretched back to its width): a few rounds, keeping the best
        log["settled"] = []
        best = (len(found), spec)
        for _ in range(4):
            settled, done = d3.settle(spec)
            log["settled"] += done
            spec = d3.clean_spec(settled, sizes)
            left = d3.problems(spec, what=what)
            if len(left) < best[0]:
                best = (len(left), spec)
            if not left or not done:
                break
        spec = best[1]
    log["left"] = d3.problems(spec, what=what)
    spec = _material_specs(ctx.app, spec, params.get("material"))
    did = ctx.app.library.add("place", (what[:1].upper() + what[1:])[:80], data={"spec": spec, "history": [],
                                                                                 "sizes_mm": sizes, "what": what},
                              tags=["design", "3d"])
    out = ctx.app.paths.library / "places" / did
    res = build_and_render(ctx, spec, out, "design", angles=[35, -35], passes=True, samples=48,
                           resolution=[1280, 960])
    files = res["files"]
    ctx.app.library.set_files(did, "image", [files["stills"][0]])
    ctx.app.library.set_files(did, "view", files["stills"])
    ctx.app.library.set_files(did, "model", [files["blend"], files["glb"]])
    ctx.app.library.set_files(did, "guide", [files.get("depth", ""), files.get("outline", "")] if files.get("depth") else [])
    su = sketchup(ctx.app)
    su_note = _in_sketchup(ctx, su, "build", name=what[:60], parts=spec["parts"], materials=spec.get("materials", []))
    if su_note:
        su = None
    ctx.app.library.update(did, data={"built_in": "SketchUp and Blender" if su else "Blender", "parts": res.get("parts", []),
                                      "checked": log, **({"sketchup_note": su_note} if su_note else {})})
    if ctx.job.get("project_id"):
        ctx.app.library.use(did, ctx.job["project_id"])
    ctx.progress(1.0)
    return {"files": files["stills"], "items": [did], "design": did, "parts": d3.parts_table(spec),
            "overall_mm": d3.overall(spec), "checked": log}


@register("design3d.edit", "Edit a part", "3D design", "standard", "blender",
          "Changes only the part you name (\"make the handle 5 mm thicker\"), rebuilds and renders it, with a "
          "before and after; Undo brings the last version back.", accepts=("model",), produces=("model", "image"))
def _design_edit(ctx, params):
    item = _design_item(ctx, params.get("design"))
    spec = item["data"]["spec"]
    history = list(item["data"].get("history") or [])
    if params.get("undo"):
        if not history:
            raise PlainError("Nothing to undo on this design.", "nothing_to_undo")
        new, what = history.pop(), "Undo: the version before the last change."
    else:
        instruction = str(params.get("change") or "").strip()
        if not instruction:
            raise PlainError("Say what to change.", "no_change")
        edit = (params.get("edit") or d3.quick_edit(spec, instruction)
                or _gemma(ctx).json(d3.edit_messages(spec, instruction), d3.EDIT_SCHEMA, temperature=0.2))
        # "1 cm thicker" is worked out exactly once Gemma has said which part (a real check: Gemma named the
        # part but gave a size that couldn't be used)
        exact = d3.quick_edit(spec, instruction, str(edit.get("part") or "")) if not params.get("edit") else None
        new, what = d3.apply_edit(spec, exact or edit)
        history.append(spec)
    before = (item["files"].get("image") or [None])[0]
    out = ctx.app.paths.library / "places" / item["id"] / f"v{len(history) + 1}_{int(time.time())}"
    res = build_and_render(ctx, new, out, "design", angles=[35, -35], passes=True, samples=48, resolution=[1280, 960])
    files = res["files"]
    lib = ctx.app.library
    lib.set_files(item["id"], "image", [files["stills"][0]])
    lib.set_files(item["id"], "view", files["stills"])
    lib.set_files(item["id"], "model", [files["blend"], files["glb"]])
    if before:
        lib.set_files(item["id"], "before", [before])
    lib.update(item["id"], data={"spec": new, "history": history[-20:], "last_change": what,
                                 "parts": res.get("parts", [])})
    su = sketchup(ctx.app)
    _in_sketchup(ctx, su, "build", name=item["data"].get("what", "design")[:60], parts=new["parts"],
                 materials=new.get("materials", []), replace=True)
    return {"files": files["stills"], "items": [item["id"]], "change": what, "before": before}


@register("design3d.render", "Render in Blender", "3D design", "heavy", "blender",
          "Realistic stills, or a turntable video around the design, rendered in Blender in the background.",
          accepts=("model",), produces=("image", "video"))
def _design_render(ctx, params):
    item = _design_item(ctx, params.get("design"))
    spec = item["data"]["spec"]
    out = ctx.app.output_folder(ctx.job) / f"render_{item['id']}_{int(time.time())}"
    kind = params.get("kind") or "stills"
    if kind == "turntable":
        seconds = max(2, min(int(float(params.get("seconds") or 6)), 30))
        res = build_and_render(ctx, spec, out, "render", angles=[35], samples=24, resolution=[1280, 720],
                               turntable_frames=seconds * 24, turntable_samples=int(params.get("samples", 16)))
        video = out / "turntable.mp4"
        media.run_ffmpeg(ctx.app, ["-framerate", "24", "-i", str(Path(res["files"]["frames"]) / "f%04d.png"),
                                   "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "18", str(video)])
        shutil.rmtree(res["files"]["frames"], ignore_errors=True)
        iid = ctx.app.library.add("result", f"Turntable: {item['name']}"[:80], recipe={"design": item["id"], "seconds": seconds},
                                  files={"video": [str(video)], "image": [res["files"]["stills"][0]]}, tags=["made", "video", "3d"])
        return {"files": [str(video)], "items": [iid]}
    res = build_and_render(ctx, spec, out, "render", angles=[35, -35, 120], samples=int(params.get("samples", 128)),
                           resolution=[1920, 1440])
    items = [ctx.app.library.add("result", f"Render {k + 1}: {item['name']}"[:80], recipe={"design": item["id"]},
                                 files={"image": [f]}, tags=["made", "3d", "render"]) for k, f in enumerate(res["files"]["stills"])]
    return {"files": res["files"]["stills"], "items": items}


@register("design3d.styled", "Draw the design in a style", "3D design", "standard", "comfyui",
          "Draws the 3D design as a picture in any style (MOSS image edit with the Blender render as the guide), "
          "keeping its shapes and proportions.", accepts=("model",), produces=("image",))
def _design_styled(ctx, params):
    from . import prompts
    from .graphs import MOSS_EDIT_NEGATIVE, moss_edit
    item = _design_item(ctx, params.get("design"))
    render = (item["files"].get("image") or [None])[0]
    if not render:
        raise PlainError("Build the design first.", "no_render")
    style = params.get("style") or "painted"
    scene = str(params.get("scene") or "").strip()
    # an object stays an object: drawn as anime or cartoon, a lamp and a mug came back with eyes and a smile
    prompt = (f"Redraw this 3D render as {prompts.object_style_words(style).rstrip('.') or style}. Keep exactly the same object, "
              "shapes, proportions, parts and colours" + (f"; place it in {scene}" if scene else "; plain soft background")
              + ". It is a thing, not a character: no face, eyes or mouth. No text.")
    negative = MOSS_EDIT_NEGATIVE + ", face, eyes, mouth, smile, cartoon character, mascot, person"
    from .graphs import MOSS_CONTROL_LORA, moss_depth_control
    depth = next((g for g in item["files"].get("guide") or [] if "depth" in Path(g).name and Path(g).is_file()), None)
    control = bool(depth and ctx.app.model_index.has(MOSS_CONTROL_LORA) and params.get("control", True))
    mats = ", ".join(sorted({p["material"] for p in item["data"].get("spec", {}).get("parts", [])}))[:200]

    def draw(fixes, seed):
        more = (" " + " ".join(fixes["prompt"])) if fixes["prompt"] else ""
        neg = ", ".join([negative] + fixes["negative"])
        if control:
            # the depth guide from Blender keeps every shape exactly; the words give the style and the materials
            words = (f"A product illustration of {item['data'].get('what') or item['name']}, made of {mats}, drawn as "
                     f"{prompts.object_style_words(style).rstrip('.') or style}" + (f", in {scene}" if scene else ", plain soft background")
                     + ". A thing, not a character: no face, eyes or mouth." + more + " No text.")
            got, recipe = run_comfy(ctx, moss_depth_control(), prompt=words, negative=neg, seed=seed,
                                    images=[depth], poll=params.get("poll"))
            recipe["workflow"] = "moss_depth_control"
        else:
            got, recipe = run_comfy(ctx, moss_edit(1, size_from_image=True), prompt=prompt + more, negative=neg,
                                    seed=seed, images=[render], poll=params.get("poll"))
        return got, recipe
    # a check that the thing didn't get a face, with redraws (words alone didn't stop a cartoon mug smiling)
    from .checks import Request
    from .checks.redraw import draw_checked, summary
    what = str(item["data"].get("spec", {}).get("kind") or item["data"].get("what") or item["name"])[:120]
    what = re.sub(r"(?i)^(a|an|the)\s+(made-up\s+)?", "", what).strip() or "object"
    request = Request(subject=what, style=style, kind="object", checks=["object_face"] if params.get("checks") != [] else [])
    try:
        if request.checks:
            got, recipe, report = draw_checked(ctx, draw, request, params.get("seed"))
        else:
            (got, recipe), report = draw({"prompt": [], "negative": []}, params.get("seed")), None
    finally:
        ctx.app.check_models.release()
    iid = ctx.app.library.add("result", f"{item['name']} ({style})"[:80], recipe={**recipe, "design": item["id"], "style": style},
                              files={"image": got}, tags=["made", "3d", style] + (["review"] if report and not report["ok"] else []),
                              data={"checks": summary(report)} if report else None)
    return {"files": got, "items": [iid], "checks": [summary(report)] if report else []}


@register("material.from_photo", "Material from a photo", "Materials", "standard", None,
          "Turns a photo of any surface into a material: straightened, lighting evened out, seamless, with surface "
          "maps, at the real size you confirm and with a finish (matte, satin, honed, polished).",
          accepts=("image",), produces=("item",))
def _material_from_photo(ctx, params):
    from . import materials as mt
    src = media.resolve_image(ctx.app, params.get("photo") or params.get("image"))
    if not params.get("size"):
        raise PlainError("Confirm the real size the photo shows (for example one tile = 60 cm).", "no_size")
    size_mm = d3.to_mm(params["size"])
    finish = params.get("finish") if params.get("finish") in mt.FINISHES else "satin"
    corners = params.get("corners")
    if isinstance(corners, str):
        try:
            corners = json.loads(corners)
        except ValueError:
            corners = None
    mid = ctx.app.library.add("material", str(params.get("name") or "New material")[:60],
                              data={"size_mm": size_mm, "finish": finish, "source": "photo"}, tags=["material", finish])
    out = ctx.app.paths.library / "materials" / mid
    made = mt.from_photo(src, out, finish, corners)
    for role, f in made["files"].items():
        ctx.app.library.set_files(mid, role, [f])
    shutil.copyfile(src, out / f"source{src.suffix.lower()}")
    ctx.app.library.set_files(mid, "source", [str(out / f"source{src.suffix.lower()}")])
    ctx.app.library.update(mid, data={"colour": mt.average_colour(Path(made["files"]["albedo"])),
                                      "seam_before": made["seam_before"], "seam_after": made["seam_after"]})
    ctx.progress(1.0)
    return {"files": [made["files"]["image"]], "items": [mid], "material": mid, "seams": [made["seam_before"], made["seam_after"]]}
