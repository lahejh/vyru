"""Edits with MOSS image edit (the edit LoRA that is installed): fix a spot, extend
the canvas, restyle, swap an outfit. A spot fix redraws only the marked area
and pastes it back with a soft edge, so the rest of the picture stays exactly
as it was; an extension keeps the original pixels and only fills the new border."""
from __future__ import annotations

import re
import time
from pathlib import Path

from . import media
from .blocks import _keep_result, register, run_comfy
from .engine.watchdog import PlainError
from .graphs import MOSS_CONTROL_LORA, moss_depth_control, MOSS_EDIT_NEGATIVE, moss_edit, moss_edit_masked

KEEP = "Change only that; keep everything else in the picture exactly the same."


def _source(ctx, params) -> Path:
    value = params.get("image") or params.get("picture") or (ctx.earlier_files() or [None])[-1]
    return media.resolve_image(ctx.app, value)


def _run_edit(ctx, params, src: Path, instruction: str, extra_images: list[str] | None = None, checks=("blur",),
              mask: Path | None = None, reference: Path | None = None, characters: list | None = None,
              negative: list[str] | None = None, people: int | None = None, keep_box: tuple | None = None,
              after=None, instead=None, things: list[str] | None = None):
    """One MOSS edit of src (Picture 1) with checks and automatic redraws; returns (file, recipe, report).
    With a mask, only its white part may change (the sampler leaves the rest alone). after(path) -> path
    finishes each try before it is checked (an extension gets its original pixels back first)."""
    from .checks import Request
    from .checks.redraw import draw_checked
    if mask:
        images = [str(src), str(mask)] + ([str(reference)] if reference else [])
        graph = moss_edit_masked(separate_reference=bool(reference))
    else:
        images = [str(src)] + list(extra_images or [])
        graph = moss_edit(len(images), size_from_image=True)
    # the style decides how likeness is measured (faces for photo-like pictures); an edit that keeps the style
    # (fix a spot, extend, outfit swap) measures with the style the picture was made in
    style = params.get("style") or _made_in_style(ctx, params)
    request = Request(subject="", style=style, characters=list(characters or []), people=people, keep_box=keep_box,
                      checks=list(checks) if params.get("checks") != [] else [], source=str(src if not mask else reference or src),
                      things=list(things or []))

    def draw(fixes, seed):
        if instead and (instead[0] in fixes.get("reasons", []) or params.get("_force_instead")):   # another way to draw once this check has failed
            got, recipe = instead[1](fixes, seed)
            if after and got:
                got = [str(after(Path(got[0])))] + list(got[1:])
            return got, recipe
        prompt = instruction + ("" if not fixes["prompt"] else " " + " ".join(fixes["prompt"]))
        negative_text = ", ".join([MOSS_EDIT_NEGATIVE] + list(negative or []) + fixes["negative"])
        got, recipe = run_comfy(ctx, graph, prompt=prompt, negative=negative_text, seed=seed, images=images,
                                poll=params.get("poll"))
        recipe.update({"workflow": "moss_edit_masked" if mask else "moss_edit", "instruction": instruction,
                       "source": str(src)})
        if after and got:
            got = [str(after(Path(got[0])))] + list(got[1:])
        return got, recipe
    try:
        if request.checks:
            files, recipe, report = draw_checked(ctx, draw, request, params.get("seed"))
        else:
            (files, recipe), report = draw({"prompt": [], "negative": []}, params.get("seed")), None
    finally:
        ctx.app.check_models.release()
    return files[0], recipe, report


def _finish(ctx, params, out: Path, recipe: dict, report, kind: str) -> dict:
    from .checks.redraw import summary
    recipe["asked"] = {k: v for k, v in params.items() if k not in ("poll",)}
    recipe["edit"] = kind
    iid = _keep_result(ctx, str(out), recipe, report, params.get("style"))
    ctx.app.library.retag(iid, add=["edit", kind])
    title = {"fix_spot": "Fixed: " + str(params.get("change", ""))[:50], "extend": "Extended picture",
             "restyle": f"Restyled as {params.get('style', '')}", "outfit_swap": "Outfit: " + str(params.get("outfit", ""))[:50]}
    ctx.app.library.update(iid, name=title.get(kind, kind))
    ctx.progress(1.0)
    return {"files": [str(out)], "items": [iid], "checks": [summary(report)] if report else []}


@register("edit.fix_spot", "Fix a spot", "Edit", "standard", "comfyui",
          "Redraws only the area you mark (for example hair that shouldn't be there) and pastes it back with a "
          "soft edge; the rest of the picture stays exactly as it was. Without a marked area the whole picture "
          "is edited by your instruction.", accepts=("image",), produces=("image",))
def _fix_spot(ctx, params):
    src = _source(ctx, params)
    change = str(params.get("change") or "").strip()
    if not change:
        raise PlainError("Say what should change in that spot.", "no_change")
    work = ctx.app.paths.cache / "edits" / f"{int(time.time() * 1000)}"
    work.mkdir(parents=True, exist_ok=True)
    box = params.get("box")
    if box:
        info = media.crop_area(src, box, work / "area.png")
        area, (aw, ah) = media.to_multiple(work / "area.png", work / "area16.png", 1.0)
        cx0, cy0, cx1, cy1 = info["crop"]
        sx, sy = aw / (cx1 - cx0), ah / (cy1 - cy0)
        bx0, by0, bx1, by1 = info["box"]
        mask = media.mask_picture((aw, ah), [(int((bx0 - cx0) * sx), int((by0 - cy0) * sy), int((bx1 - cx0) * sx),
                                              int((by1 - cy0) * sy))], work / "mask.png", grow=16)
        edited, recipe, report = _run_edit(ctx, params, area, f"{change.rstrip('.')}, in the middle of the picture. "
                                                              f"{KEEP}", mask=mask)
        out = media.paste_area(src, Path(edited), info, Path(edited).with_name(f"fixed_{src.stem}.png"))
        recipe["box"] = info["box"]
    else:
        edited, recipe, report = _run_edit(ctx, params, src, f"{change.rstrip('.')}. {KEEP}")
        out = Path(edited)
    return _finish(ctx, params, out, recipe, report, "fix_spot")


def _sides(params, w: int, h: int) -> dict:
    """How much to add on each side, from explicit pixels or a direction and an amount (share of the size)."""
    if any(params.get(k) for k in ("left", "right", "top", "bottom")):
        return {k: int(params.get(k) or 0) for k in ("left", "right", "top", "bottom")}
    amount = float(str(params.get("amount") or "0.5").rstrip("%")) / (100 if "%" in str(params.get("amount", "")) else 1)
    amount = min(max(amount, 0.1), 1.0)
    d = str(params.get("direction") or "wider").lower()
    add_w, add_h = int(w * amount) // 16 * 16, int(h * amount) // 16 * 16
    return {"left": add_w // 2 if d == "wider" else add_w if d == "left" else 0,
            "right": add_w // 2 if d == "wider" else add_w if d == "right" else 0,
            "top": add_h // 2 if d == "taller" else add_h if d == "top" else 0,
            "bottom": add_h // 2 if d == "taller" else add_h if d == "bottom" else 0}


@register("edit.extend", "Extend", "Edit", "standard", "comfyui",
          "Makes the canvas bigger and fills the new border so the scene carries on; the original part keeps "
          "its exact pixels.", accepts=("image",), produces=("image",))
def _extend(ctx, params):
    from PIL import Image
    src = _source(ctx, params)
    w, h = media.image_size(src)
    sides = _sides(params, w, h)
    if not any(sides.values()):
        raise PlainError("Say which way to extend the picture.", "no_direction")
    work = ctx.app.paths.cache / "edits" / f"{int(time.time() * 1000)}"
    work.mkdir(parents=True, exist_ok=True)
    variant = str(params.get("_variant") or "")   # ways of extending compared in the real checks
    filled = media.edge_fill(src, work / "filled.png", **sides, blur=96 if variant == "canvas_soft" else 24)
    full_w, full_h = w + sides["left"] + sides["right"], h + sides["top"] + sides["bottom"]
    canvas, (cw, ch_) = media.to_multiple(filled, work / "canvas16.png", min(1.6, full_w * full_h / 1e6))
    sx, sy = cw / full_w, ch_ / full_h
    keep = (int(sides["left"] * sx), int(sides["top"] * sy), int((sides["left"] + w) * sx), int((sides["top"] + h) * sy))
    border = [b for b in ((0, 0, keep[0], ch_), (keep[2], 0, cw, ch_), (0, 0, cw, keep[1]), (0, keep[3], cw, ch_))
              if b[2] > b[0] and b[3] > b[1]]
    mask = media.mask_picture((cw, ch_), border, work / "mask.png", grow=24)
    note = str(params.get("change") or "").strip()
    where = " and ".join(k for k in ("left", "right", "top", "bottom") if sides[k]) or "edges"
    scene, nobody = _scene(ctx, params, src)
    instruction = (f"Picture 1 is the middle part of a wider picture"
                   + (f" of {scene.rstrip('.')}" if scene else "")
                   + f". Draw the whole wider picture: the same scene carries on past the {where} "
                   f"edge{'s' if ' and ' in where else ''} with more of the same place (the same walls, floor, ground, "
                   + ("sky and objects continue straight across the edge)" if variant == "old_words" else
                      "and sky continue straight across the edge; things cut by the edge are completed, and the new part "
                      "shows other parts of the place, so nothing from Picture 1 appears a second time)")
                   + ", in the same style, light and perspective, sharp "
                   "and detailed everywhere" + (f"; {note.rstrip('.')}" if note else "")
                   + ". Keep everything from Picture 1 exactly as it is. No new place, no borders, no frames, no blur."
                   + (f" {NOBODY}" if nobody and "person" not in note.lower() else ""))
    box = (sides["left"] / full_w, sides["top"] / full_h, (sides["left"] + w) / full_w, (sides["top"] + h) / full_h)
    checks = ("blur", "seam", "repeats") + (("count",) if nobody else ())
    # the things the picture's own words name, for the repeat check (no list of kinds): Vyru's own words when it
    # made the picture, else Gemma's description of it
    from .checks.run import things_in
    words = scene
    if not words and "repeats" in checks and params.get("checks") != []:
        try:
            words = _describe(ctx, src)
        except Exception:  # noqa: BLE001 - without a description the repeat check is skipped
            words = ""
    things = things_in(words)
    def original_back(edited: Path) -> Path:
        with Image.open(edited) as e, Image.open(src) as o:   # the original keeps its exact pixels
            e = e.convert("RGB").resize((w + sides["left"] + sides["right"], h + sides["top"] + sides["bottom"]))
            e.paste(o.convert("RGB"), (sides["left"], sides["top"]))
            e = _even_out_edges(e, sides, w, h)
            # a name of its own for every try: ComfyUI reuses preview names, and two tries with one name made
            # the kept picture disappear when the other try was cleared away (a real check)
            out = edited.with_name(f"extended_{edited.stem}_{time.time_ns()}.png")
            e.save(out)
        edited.unlink(missing_ok=True)
        return out
    if variant.startswith("canvas"):
        instruction = instruction.replace("Picture 1 is the middle part", "Picture 1 has its middle part finished; the blurred "
                                          "band around it is empty space for the rest") 
    out, recipe, report = _run_edit(ctx, params, canvas, instruction, mask=mask,
                                    reference=None if variant.startswith("canvas") else src, checks=checks,
                                    negative=[NOBODY_NEGATIVE] if nobody else None, people=0 if nobody else None,
                                    keep_box=box, after=original_back, things=things)
    out = Path(out)
    recipe["sides"] = sides
    return _finish(ctx, params, out, recipe, report, "extend")


NOBODY = "There are no people in Picture 1: add no people, figures or characters."
NOBODY_NEGATIVE = "people, person, figures, characters, crowd, passers-by"


def _scene(ctx, params, src: Path) -> tuple[str, bool]:
    """What the picture shows in the words it was made from (when Vyru made it), and whether nobody is in it.
    Real checks: a restyled landscape filled up with anime people, and extensions drew a new place (a cafe
    beside a train carriage, a street beside a reading room) when the edit didn't know what the scene was."""
    item = ctx.app.library.get(str(params.get("image") or params.get("picture") or ""))
    asked = ((item or {}).get("recipe") or {}).get("asked") or {}
    words = str(asked.get("prompt") or "").strip()
    if asked.get("people") == 0:
        return words, True
    if asked.get("characters"):
        return words, False
    try:
        from .checks import Request
        report = ctx.app.check(str(src), Request(people=0, style=_made_in_style(ctx, params), checks=["count"]))
        counted = next((r.get("score") or {} for r in report["results"] if r["check"] == "count"), {})
        return words, counted.get("people") == 0
    except Exception:  # noqa: BLE001 - no detector: say nothing about people
        return words, False


def _people_count(ctx, params, src: Path) -> int | None:
    """How many people the detectors find in the picture (None when they can't tell)."""
    try:
        from .checks import Request
        report = ctx.app.check(str(src), Request(people=0, style=_made_in_style(ctx, params), checks=["count"]))
        counted = next((r.get("score") or {} for r in report["results"] if r["check"] == "count"), {})
        n = counted.get("people")
        return n if isinstance(n, int) and n > 0 else None
    except Exception:  # noqa: BLE001
        return None


def _describe(ctx, src: Path) -> str:
    """What a picture shows, in Gemma's words (it can see pictures), for redrawing it from words."""
    import base64
    from .story.writer import Gemma
    raw = Gemma(ctx).json([
        {"role": "system", "content": (
            "Describe the picture so it can be drawn again: every person (look, hair, skin, clothes, pose, where in "
            "the picture), what they hold, the place, the weather and the light, in two plain sentences. No words "
            "about the drawing style. Answer in JSON.")},
        {"role": "user", "content": "Describe this picture."}],
        {"type": "object", "properties": {"description": {"type": "string"}}, "required": ["description"]},
        temperature=0.2, images=[base64.b64encode(Path(src).read_bytes()).decode()])
    return str(raw.get("description") or "").strip()


def _region_redraw(ctx, params, src: Path, style: str, who: str, guard, nobody: bool, described: str | None = None):
    """A second way to restyle, used when the edit moved the scene (a real check: drawn as realistic, a figure
    running through rain came back as a close-up portrait in a field four times): the picture is drawn again
    from its words, guided by a map of its regions, so the layout stays while the style changes."""
    from . import prompts
    state: dict = {}

    def draw(fixes, seed):
        if "map" not in state:
            work = ctx.app.paths.cache / "edits" / f"{int(time.time() * 1000)}"
            work.mkdir(parents=True, exist_ok=True)
            state["map"] = media.region_map(src, work / "regions.png")
            # Gemma's description of what is really there (the words a picture was made from leave the background
            # out: a figure in front of a plain rainy sky came back in a busy street)
            item = ctx.app.library.get(str(params.get("image") or params.get("picture") or ""))
            words = str((((item or {}).get("recipe") or {}).get("asked") or {}).get("prompt") or "").strip()
            if described is not None:   # asked before MOSS loaded (no card swap in the middle of the edit)
                state["words"] = described or words
            else:
                try:
                    state["words"] = _describe(ctx, src) or words
                except PlainError:
                    state["words"] = words
        words = (prompts.LIGHT_AND_CAMERA_WORDS.sub("", prompts.object_style_words(style)).strip(" ,") if nobody
                 else prompts.restyle_words(style)) or style
        text = (f"{state['words'].rstrip('.')}." + (f" {who}" if who and not nobody else "")
                + f" {words.rstrip('.')}. The same composition, framing and light as described."
                + (" No people." if nobody else "") + " " + " ".join(fixes["prompt"]) + f" {prompts.FRAME} {prompts.NO_TEXT}")
        negative = ", ".join([prompts.negative("", 0 if nobody else None)] + list(guard or []) + fixes["negative"])
        got, recipe = run_comfy(ctx, moss_depth_control(kind="color"), prompt=text, negative=negative, seed=seed,
                                images=[str(state["map"])], poll=params.get("poll"))
        recipe.update({"workflow": "moss_region_redraw", "instruction": text, "source": str(src)})
        return got, recipe
    return draw


def _even_out_edges(im, sides: dict, w: int, h: int, band: int = 8, fade: int = 96):
    """Where the new part meets the original, its brightness and colour are shifted to match the original's
    edge, fading out away from it, so no line shows where the original's exact pixels went back (a real check:
    the sky above a portrait came out a little brighter, with a hard line along the top of the picture)."""
    import numpy as np
    from PIL import Image
    a = np.asarray(im, dtype=np.float32).copy()
    H, W = a.shape[:2]
    l, t = sides["left"], sides["top"]

    def smooth(v, k=31):
        if len(v) < 3:
            return v
        k = min(k, len(v) // 2 * 2 + 1)
        pad = np.pad(v, ((k // 2, k // 2), (0, 0)), mode="edge")
        kernel = np.ones(k) / k
        return np.stack([np.convolve(pad[:, c], kernel, mode="valid") for c in range(v.shape[1])], axis=1)
    if t > 0:
        b = min(band, t, h)
        diff = smooth(a[t:t + b, l:l + w].mean(0) - a[t - b:t, l:l + w].mean(0))
        diff = np.pad(diff, ((l, W - l - w), (0, 0)), mode="edge")
        for r in range(t):
            a[r] += diff * max(0.0, 1 - (t - 1 - r) / min(fade, t))
    if sides["bottom"] > 0:
        e = t + h
        b = min(band, H - e, h)
        diff = smooth(a[e - b:e, l:l + w].mean(0) - a[e:e + b, l:l + w].mean(0))
        diff = np.pad(diff, ((l, W - l - w), (0, 0)), mode="edge")
        for r in range(e, H):
            a[r] += diff * max(0.0, 1 - (r - e) / min(fade, H - e))
    if l > 0:
        b = min(band, l, w)
        diff = smooth(a[t:t + h, l:l + b].mean(1) - a[t:t + h, l - b:l].mean(1))
        diff = np.pad(diff, ((t, H - t - h), (0, 0)), mode="edge")
        for c in range(l):
            a[:, c] += diff * max(0.0, 1 - (l - 1 - c) / min(fade, l))
    if sides["right"] > 0:
        e = l + w
        b = min(band, W - e, w)
        diff = smooth(a[t:t + h, e - b:e].mean(1) - a[t:t + h, e:e + b].mean(1))
        diff = np.pad(diff, ((t, H - t - h), (0, 0)), mode="edge")
        for c in range(e, W):
            a[:, c] += diff * max(0.0, 1 - (c - e) / min(fade, W - e))
    out = Image.fromarray(np.clip(a, 0, 255).astype("uint8"))
    out.paste(im.crop((l, t, l + w, t + h)), (l, t))   # the original's own pixels stay exactly as they were
    return out


def _made_in_style(ctx, params) -> str | None:
    item = ctx.app.library.get(str(params.get("image") or params.get("picture") or ""))
    recipe = (item or {}).get("recipe") or {}
    return (recipe.get("asked") or {}).get("style") or recipe.get("style")


def _likeness(ctx, params, src: Path) -> list[dict]:
    """Who the edited picture is compared with: the library characters' sheets, else the picture itself
    (the check skips pictures with nobody in them)."""
    from . import characters as ch
    item = ctx.app.library.get(str(params.get("image") or params.get("picture") or ""))
    asked = ((item or {}).get("recipe") or {}).get("asked") or {}
    chars = ch.check_characters(ch.resolve_characters(ctx.app, asked.get("characters") or params.get("characters")))
    # compared with the picture being edited too: it was checked against the sheet when it was drawn, and an edit
    # should keep that face (a real check: an older woman's face in a raised hood scored low against her sheet)
    chars = [{**c, "references": list(c["references"]) + [str(src)]} for c in chars]
    return chars or [{"name": "the person", "references": [str(src)]}]


def _people_words(ctx, params) -> tuple[str, list[str]]:
    """When the picture came from Vyru with library characters, their own words (look, outfit, never-changing
    traits) go into the instruction, and a skin tone they have is guarded in the negative prompt: the first
    real checks turned a dark-skinned woman light in a restyle. Their sheets are not shown to the edit: shown
    as extra pictures, MOSS pasted parts of the sheet into the scene."""
    from . import characters as ch
    item = ctx.app.library.get(str(params.get("image") or params.get("picture") or ""))
    asked = ((item or {}).get("recipe") or {}).get("asked") or {}
    chars = ch.resolve_characters(ctx.app, asked.get("characters") or params.get("characters"))[:3]
    lines, negative = [], []
    for c in chars:
        card = c.get("card") or {}
        look = ch.appearance(card)
        from .story.reader import read_look
        read = read_look(ctx, {"appearance": look, "description": card.get("description"), "read": card.get("read")})
        skin = str(read.get("skin") or "").strip()   # Gemma read the card's words (no word list)
        if skin and "skin" not in skin.lower():
            skin += " skin"
        if look or skin:
            lines.append(f"{c['name']} keeps their look: {look or skin}" + (f"; their skin stays {skin}" if skin and skin not in look else "") + ".")
        if read.get("skin_tone") == "dark":
            negative += ["pale skin", "light skin", "fair skin", "lighter skin tone"]
        elif read.get("skin_tone") == "light":
            negative += ["dark skin", "tanned skin", "darker skin tone"]
    return " ".join(lines), negative


@register("edit.restyle", "Restyle", "Edit", "standard", "comfyui",
          "Redraws a picture in another style, keeping its people, poses and layout.", accepts=("image",),
          produces=("image",))
def _restyle(ctx, params):
    from . import prompts
    src = _source(ctx, params)
    style = params.get("style") or "painted"
    words = prompts.restyle_words(style) or style
    who, guard = _people_words(ctx, params)
    words_of_scene, nobody = _scene(ctx, params, src)
    # the same number of people afterwards (a real check: restyled as realistic, one musician became three)
    people = None
    if not nobody and not ctx.app.is_busy(words_of_scene, style):
        people = _people_count(ctx, params, src)
    if nobody:
        # no words about eyes or skin either: with "expressive eyes", an anime girl sat down on an empty jetty
        words = prompts.LIGHT_AND_CAMERA_WORDS.sub("", prompts.object_style_words(style)).strip(" ,") or style
        instruction = (f"Redraw Picture 1 as {words.rstrip('.')}. Keep exactly the same place, objects, weather, time "
                       f"of day, light, colours, framing and layout; change only the drawing style. {NOBODY}")
        guard = list(guard or []) + [NOBODY_NEGATIVE]
    else:
        instruction = (f"Redraw Picture 1 as {words.rstrip('.')}. Keep exactly the same people, faces, skin "
                       "tones, hair colours, clothes and their colours, poses, weather, light, framing (how much of each "
                       "person shows) and layout; change only the drawing style." + (f" {who}" if who else ""))
    from .checks.marks import family
    item = ctx.app.library.get(str(params.get("image") or params.get("picture") or ""))
    before = (((item or {}).get("recipe") or {}).get("asked") or {}).get("style")
    # likeness can't be measured between a photo-like and a drawn picture (different measuring models)
    across = before and (family(before) == "realistic") != (family(style) == "realistic")
    checks = ("blur", "layout_kept") if across else ("blur", "character_match", "layout_kept")
    described = None
    if ctx.app.model_index.has(MOSS_CONTROL_LORA) and params.get("checks") != []:
        try:   # Gemma's description for the second way, asked now, before MOSS loads (code review, 24 Nov 2026)
            described = _describe(ctx, src)
        except Exception:  # noqa: BLE001 - asked later if it's needed
            described = None
    instead = ("layout_kept", _region_redraw(ctx, params, src, style, who, guard, nobody, described))
    edited, recipe, report = _run_edit(ctx, {**params, "style": style}, src, instruction,
                                       checks=checks + (("count",) if nobody or people else ()),
                                       characters=[] if nobody else _likeness(ctx, params, src), negative=guard,
                                       people=0 if nobody else people,
                                       instead=instead if ctx.app.model_index.has(MOSS_CONTROL_LORA) else None)
    return _finish(ctx, {**params, "style": style}, Path(edited), recipe, report, "restyle")


@register("edit.outfit_swap", "Swap outfit", "Edit", "standard", "comfyui",
          "Changes the clothes and keeps the person: face, hair, body, pose and background stay the same.",
          accepts=("image",), produces=("image",))
def _outfit_swap(ctx, params):
    src = _source(ctx, params)
    outfit = str(params.get("outfit") or "").strip()
    if not outfit:
        raise PlainError("Say what they should wear instead.", "no_outfit")
    who = str(params.get("who") or "the person").strip()
    _, guard = _people_words(ctx, params)
    instruction = (f"In Picture 1, change only {who}'s clothes to {outfit.rstrip('.')}. Keep the face, skin tone, hair, "
                   "body, pose, hands and background exactly the same. Add no other people.")
    edited, recipe, report = _run_edit(ctx, params, src, instruction,
                                       checks=("blur", "character_match", "layout_kept"), characters=_likeness(ctx, params, src),
                                       negative=guard)
    return _finish(ctx, params, Path(edited), recipe, report, "outfit_swap")


CHANGE_SYSTEM = """Someone typed what to change in their picture. Pick ONE tool for it. Reply with JSON only:
{"tool": "change" | "restyle" | "extend" | "outfit" | "sharper" | "cutout", "style": "", "direction": "", "outfit": "", "who": ""}
- "restyle": only the drawing style changes (for example as a watercolour, in anime style). Put the style, in the
  person's own words, in "style".
- "extend": the picture should show more around it. "direction" is one of wider, taller, left, right, top, bottom.
- "outfit": only what someone wears changes. "outfit" is the new clothes in the person's words; "who" names them if said.
- "sharper": bigger, sharper or more detailed, with nothing else changed.
- "cutout": the background is taken away.
- "change": anything else (add, remove, move, recolour or replace something in the picture).
Use the person's language for the words you copy; answer in English keys."""


@register("edit.change", "Say what to change", "Edit", "standard", "comfyui",
          "You say what to change in a picture; Gemma picks the right tool (or a careful edit of just that), and "
          "everything you didn't mention stays as it is.", accepts=("image",), produces=("image",))
def _change(ctx, params):
    from .blocks import REGISTRY
    from .guide.gemma import parse_json
    text = str(params.get("change") or "").strip()
    if not text:
        raise PlainError("Say what to change.", "no_change")
    tool = {"tool": "change"}
    with ctx.app.ollama.held():   # Gemma's look at the request (and a restyle's description) share one load, all
        try:                      # before MOSS loads; handing the card to ComfyUI lets Gemma go
            ctx.acquire_gpu("gemma")
            raw = ctx.app.ollama.generate(ctx.app.guide_model(), text, system=CHANGE_SYSTEM, json_format=True)
            tool = parse_json(raw) or tool
        except Exception:  # noqa: BLE001 — no guide: a careful edit of just that
            tool = {"tool": "change"}
        return _changed_by(ctx, params, tool)


def _changed_by(ctx, params, tool: dict):
    from .blocks import REGISTRY
    text = str(params.get("change") or "").strip()
    pick = str(tool.get("tool") or "change")
    base = {k: v for k, v in params.items() if k not in ("change",)}
    if pick == "restyle" and tool.get("style"):
        return _restyle(ctx, {**base, "style": str(tool["style"])[:80]})
    if pick == "extend":
        d = str(tool.get("direction") or "wider")
        return REGISTRY["edit.extend"].handler(ctx, {**base, "direction": d if d in ("wider", "taller", "left", "right", "top", "bottom")
                                                     else "wider", "amount": base.get("amount") or "0.5"})
    if pick == "outfit" and tool.get("outfit"):
        return _outfit_swap(ctx, {**base, "outfit": str(tool["outfit"])[:200], "who": str(tool.get("who") or "the person")[:60]})
    if pick == "sharper":
        return REGISTRY["edit.upscale"].handler(ctx, {"images": [base.get("image") or base.get("picture")],
                                                      "style": base.get("style")})
    if pick == "cutout":
        return REGISTRY["edit.remove_background"].handler(ctx, {"images": [base.get("image") or base.get("picture")],
                                                                "style": base.get("style")})
    src = _source(ctx, params)
    _, guard = _people_words(ctx, params)
    instruction = f"In Picture 1, {text.rstrip('.')}. {KEEP}"
    edited, recipe, report = _run_edit(ctx, params, src, instruction, checks=("blur", "layout_kept"),
                                       characters=_likeness(ctx, params, src), negative=guard)
    # nothing changed: the picture model left it as it was (a real report, 24 Nov 2026: Vyru said done anyway).
    # One more try, saying plainly that the change must show; if it still doesn't, it waits for your look.
    same = how_different(src, Path(edited)) < UNCHANGED
    if same:
        Path(edited).unlink(missing_ok=True)
        stronger = f"In Picture 1, {text.rstrip('.')}. Make this change clearly visible: that part must look different from before. {KEEP}"
        edited, recipe, report = _run_edit(ctx, {**params, "seed": None}, src, stronger, checks=("blur", "layout_kept"),
                                           characters=_likeness(ctx, params, src), negative=guard)
        same = how_different(src, Path(edited)) < UNCHANGED
    out = _finish(ctx, params, Path(edited), recipe, report, "change")
    iid = out["items"][0]
    ctx.app.library.update(iid, name=("Changed: " + text)[:80])
    if same:
        ctx.app.log.write("change_unchanged", job=ctx.job["id"])
        ctx.app.library.retag(iid, add=["review"], remove=["accepted"], data={"checks": {
            "ok": False, "unchanged": True, "why": ["It came back almost the same as before: the picture model didn't make "
                                                    "that change. Try Fix a spot: mark the part and say what it should be."]}})
        out["unchanged"] = True
    return out


# how_different under this: the same picture. Measured on real edits of 24 Nov 2026: three changes that came back
# unchanged 0.0010-0.0022, eleven real changes 0.0096-0.32 (MOSS redraws the whole picture, so an unchanged edit
# still differs a little everywhere; this counts only clearly changed places).
UNCHANGED = 0.003


def how_different(a: Path, b: Path) -> float:
    """The share of the picture that clearly changed (0 = nothing): both softened a little so redrawing noise
    doesn't count, then the places whose colour moved by more than a quarter."""
    import numpy as np
    from PIL import Image, ImageFilter
    try:
        with Image.open(a) as x, Image.open(b) as y:
            size = (384, max(1, round(384 * x.height / max(1, x.width))))
            pa = np.asarray(x.convert("RGB").resize(size).filter(ImageFilter.GaussianBlur(2)), dtype=np.float32)
            pb = np.asarray(y.convert("RGB").resize(size).filter(ImageFilter.GaussianBlur(2)), dtype=np.float32)
        return float((np.abs(pa - pb).max(axis=2) / 255.0 > 0.25).mean())
    except (OSError, ValueError):
        return 1.0
