"""Video with MiniMax H3 (installed; image to video with sound, slow on 12 GB).

- Animate: a still becomes a clip of a few seconds.
- Carry on: a new part starts from a point in a video (the end, or a time you
  give), from the last clear frame there. The people and details come from the
  video itself (video_people): its people are the reference, Gemma's look at it
  tells every piece the same place, people, light and look. Longer carry-ons are
  made as pieces of about five seconds, each starting where the one before
  stopped; a piece's last frame is brought back to the people (MOSS image edit
  with their sheets) only when their faces drifted. Every piece is checked
  against the people and made again when someone changed or someone new joined.
- Long video: Gemma splits what you describe into short shots; each shot is a
  new still or a carry-on; the clips are joined and also placed on a timeline.
- Every clip gets the face check: frames spread over the clip are compared with
  the original reference; a clip that drifts is made again (once by default).
"""
from __future__ import annotations

import json
import math
import re
import time
from pathlib import Path

from . import media
from . import video_people as vp
from .blocks import REGISTRY, register, run_comfy
from .engine.watchdog import PlainError
from .graphs import (H3_REF_UNET, MOSS_EDIT_NEGATIVE, REF_GUIDE_FRAMES, REF_MAX_PICTURES, minimax_i2v, minimax_r2v,
                     moss_edit)

QUALITY = {"draft": 0.25, "normal": 0.4, "high": 0.6}   # megapixels; 0.4 is ComfyUI's example on this model
WAN22_QUALITY = {"draft": 0.4, "normal": 0.9, "high": 0.9}   # 1280×704 (0.9 MP) is the Wan 2.2 5B example's size
WAN22_MAX_SECONDS = 5.0   # the example's 121 frames; longer videos are made of pieces
MAX_SECONDS = 10

# one MOSS picture takes about a minute (loading included); past ten minutes it is stuck, not slow, and is stopped
# so the job can say so instead of holding the card for an hour
MOSS_TIMEOUT = 600


def _seconds(v) -> float:
    try:
        s = float(str(v).split()[0])
    except (ValueError, IndexError):
        s = 5.0
    return max(2.0, min(s, MAX_SECONDS))


def _size(src: Path, quality: str, shape: str | None = None, sizes: dict | None = None) -> tuple[int, int]:
    w, h = media.image_size(src)
    if shape == "vertical":
        w, h = 9, 16
    elif shape == "landscape":
        w, h = 16, 9
    sizes = sizes or QUALITY
    return media.fit_size(w, h, sizes.get(quality, sizes["normal"]), 32)


def _anchor_refs(ctx, params, first: Path) -> tuple[list[dict], list[str]]:
    """What the face check compares with: library characters' sheets, else the original picture."""
    from . import characters as ch
    chars = ch.resolve_characters(ctx.app, params.get("characters"))
    if chars:
        return ch.check_characters(chars), [c["references"][0] for c in chars if c["references"]]
    anchor = params.get("anchor")
    anchor_path = media.resolve_image(ctx.app, anchor) if anchor else first
    return [{"name": "the person", "references": [str(anchor_path)]}], [str(anchor_path)]


def _style_of(ctx, params) -> str | None:
    """The style the picture or clip was made in (it decides how faces are compared: the face model for
    photo-like pictures, the drawn-character model otherwise), when it isn't given."""
    if params.get("style"):
        return params["style"]
    for key in ("image", "picture", "anchor", "video"):
        ref = params.get(key)
        if not ref:
            continue
        item = ctx.app.library.get(str(ref)) or ctx.app.library.get(ctx.app.library.find_by_file(str(ref)) or "")
        recipe = (item or {}).get("recipe") or {}
        asked = recipe.get("asked") or {}
        style = asked.get("style") or recipe.get("style")
        if not style and asked.get("image") and key == "video":   # a clip: the still it was animated from
            return _style_of(ctx, {"image": asked["image"]})
        if style:
            return style
    return None


def _face_score(ctx, picture: Path, refs: list[dict], style: str | None) -> tuple[bool | None, float | None]:
    """(passes, score) of the likeness check for one picture; the score is higher-is-closer for photo-like
    pictures and lower-is-closer for drawn ones (see checks.marks)."""
    from .checks import Request
    r = ctx.app.check(str(picture), Request(subject="", style=style, characters=refs, checks=["character_match"]))
    found = next((x for x in r["results"] if x["check"] == "character_match"), {})
    scores = [v for v in (found.get("score") or {}).values() if isinstance(v, (int, float))]
    return found.get("ok"), (scores[0] if scores else None)


def _people_in(ctx, picture: Path, style: str | None) -> int | None:
    from .checks import Request
    r = ctx.app.check(str(picture), Request(subject="", style=style, people=0, checks=["count"]))
    found = next((x for x in r["results"] if x["check"] == "count" and x.get("ok") is not None), None)
    return (found.get("score") or {}).get("people") if found else None


def check_clip(ctx, clip: Path, refs: list[dict], style: str | None, start: Path | None = None,
               allow_new: bool = False) -> dict:
    """Frames over the clip against the reference: faces must match it, nobody new may appear who isn't in the
    starting picture (unless you asked for someone new), and the colours may not move away from the starting
    picture. One wrong frame fails the clip (decided 24 Nov 2026: a photo of a baby blinking got a woman added and
    its colours changed, and passed because most frames were fine). Blur fails it only when most frames are
    blurred (a quick movement blurs a frame or two)."""
    from .checks import Request
    from .checks.measures import load_rgb
    work = ctx.app.paths.cache / "frames" / clip.stem
    frames = media.sample_frames(ctx.app, clip, work, n=8)
    people = _people_in(ctx, start, style) if start else None
    req = Request(subject="", style=style, characters=refs, people=people,
                  checks=["character_match", "blur"] + (["count"] if people is not None else []))
    reports = [ctx.app.check(str(f), req) for f in frames]
    start_cast = vp.cell_casts(load_rgb(start)) if start is not None and Path(start).is_file() else None
    failed = [{x["check"] for x in r["results"] if x["ok"] is False} for r in reports]
    shifts = [round(vp.colour_shift(vp.cell_casts(load_rgb(f)), start_cast), 2) if start_cast is not None else 0.0
              for f in frames]
    faces = [i for i, f in enumerate(failed) if "character_match" in f]
    extra = [i for i, f in enumerate(failed) if "count" in f and not allow_new]
    colours = [i for i, s in enumerate(shifts) if s > vp.COLOUR_FLOOR]
    blurred = [i for i, f in enumerate(failed) if "blur" in f]
    bad = sorted(set(faces) | set(extra) | set(colours))
    still = vp.frozen([load_rgb(f) for f in frames])   # a clip that doesn't move at all (a stuck video model)
    ok = not bad and len(blurred) * 2 <= len(frames) and not still
    judged = [r for r in reports if any(x["check"] in ("character_match", "count") and x["ok"] is not None
                                        for x in r["results"])]
    scores = [x.get("score") for r in judged for x in r["results"] if x["check"] == "character_match"]
    why = []
    if not ok:
        parts = []
        if faces:
            parts.append(f"a face drifts from the reference in {len(faces)} of {len(frames)} frames")
        if extra:
            parts.append(f"someone appears who isn't in the picture in {len(extra)} of {len(frames)} frames")
        if colours:
            parts.append(f"the colours change in {len(colours)} of {len(frames)} frames")
        if len(blurred) * 2 > len(frames):
            parts.append(f"{len(blurred)} of {len(frames)} frames are blurred")
        if still:
            parts.append("the clip doesn't move: the picture froze")
        text = "; ".join(parts)
        why.append(text[0].upper() + text[1:] + ".")
    return {"ok": ok, "frames": len(frames), "judged": len(judged), "drifting": len(bad), "scores": scores,
            "extra_people_frames": len(extra), "colour_frames": len(colours), "colour_shifts": shifts,
            "frozen": bool(still), "why": why}


def _animate(ctx, params, first: Path, prompt: str, last: Path | None = None,
             people_from: Path | None = None, own_start: bool = False, check=None) -> tuple[Path, dict, dict | None]:
    """check: the caller's own check of a clip (the people of a video); it gets at least two remakes, and a clip
    whose faces were hard to see ("unsure") is made once more before it's kept for your look.
    params["reference"] = {"pictures": [...], "guide": clip or None}: MiniMax H3 from the people's own pictures (keep
    faces); the guide is the last second before the new part, whose frames come back first and are cut off."""
    seconds = _seconds(params.get("seconds", 5))
    from .modelcards import video_model
    model = video_model(ctx.app, params.get("video_model"))
    ref = params.get("reference")
    guide = None
    if ref:
        model = "h3_reference"
        w, h = _size(first, params.get("quality", "normal"), params.get("shape"))
        guide = ref.get("guide")
        graph = minimax_r2v(len(ref["pictures"]), seconds + (REF_GUIDE_FRAMES / 24 if guide else 0), w, h,
                            "clip" if guide else None, turbo=params.get("turbo", True))
    elif model == "wan22":   # sharper; its own size and length (made for 5 s at 1280×704), no sound of its own
        from .graphs import wan22_i2v
        seconds = min(seconds, WAN22_MAX_SECONDS)
        w, h = _size(first, params.get("quality", "normal"), params.get("shape"), sizes=WAN22_QUALITY)
        graph = wan22_i2v(seconds, w, h)
    else:
        w, h = _size(first, params.get("quality", "normal"), params.get("shape"))
        graph = minimax_i2v(seconds, w, h, turbo=params.get("turbo", True), last_frame=bool(last))
    if getattr(ctx.app, "_last_video_model", model) != model:   # the two don't share the 12 GB card: free it first
        _free_comfy(ctx)
    ctx.app._last_video_model = model
    redraws = int(params.get("redraws", ctx.app.settings.get("video_redraws")))
    if check is None:
        refs, _ = _anchor_refs(ctx, params, first)
        if own_start:
            # a clip from a still is compared with the still too: the still was checked against the sheet when it
            # was drawn, and here what matters is that the face doesn't drift (a real check: an older woman's wide
            # smile measured as "drifting" from her sheet while staying the same person as in the still)
            refs = [{**r, "references": list(r["references"]) + ([str(first)] if str(first) not in r["references"] else [])}
                    for r in refs]
        check = lambda clip: check_clip(ctx, clip, refs, params.get("style"), people_from or first,   # noqa: E731
                                        allow_new=bool(params.get("new_people")))
    else:
        redraws = max(redraws, 2)
    tries = []
    for attempt in range(1 + max(0, redraws)):
        if attempt:
            ctx.safe_point()
        if ref:
            if guide:
                graph["32"]["inputs"]["file"] = ctx.app.comfy.upload_file(guide, f"vyru_{Path(guide).name}")
            images = [str(x) for x in ref["pictures"]]
        else:
            images = [str(first)] + ([str(last)] if last else [])
        got, recipe = run_comfy(ctx, graph, prompt=prompt, seed=params.get("seed") if attempt == 0 else None,
                                images=images, poll=params.get("poll", 2.0), timeout=params.get("timeout", 3 * 3600))
        clip = next((Path(f) for f in got if Path(f).suffix.lower() in media.VIDEO_EXT), None)
        if not clip:
            raise PlainError("ComfyUI finished without a video file.", "no_video")
        if guide:
            clip = _cut_guide(ctx, clip)
        report = check(clip) if params.get("checks") != [] else None
        tries.append((clip, recipe, report))
        ctx.app.log.write("video_check", job=ctx.job["id"], attempt=attempt + 1, ok=(report or {}).get("ok", True),
                          unsure=bool((report or {}).get("unsure")), drifting=(report or {}).get("drifting", 0))
        if not report or (report["ok"] and not report.get("unsure")):
            break
        if report["ok"] and sum(1 for t in tries if t[2] and t[2].get("unsure")) >= 2:
            break   # faces hard to see twice: the scene shows them that way; kept for your look

    def rank(i):
        r = tries[i][2]
        if not r:
            return (0, 0, 0)
        return (0 if r["ok"] and not r.get("unsure") else 1 if r["ok"] else 2, r.get("drifting", 0), -r.get("matched_frames", 0))
    keep = min(range(len(tries)), key=lambda i: (rank(i), i))
    for i, t in enumerate(tries):
        if i != keep and Path(t[0]) != Path(tries[keep][0]):   # never the kept one (a real check lost it so)
            t[0].unlink(missing_ok=True)
    clip, recipe, report = tries[keep]
    recipe.update({"workflow": {"wan22": "wan22_i2v", "h3_reference": "minimax_r2v"}.get(model, "minimax_i2v"),
                   "video_model": "h3" if model == "h3_reference" else model, "seconds": seconds, "width": w,
                   "height": h, "motion": prompt, "first_frame": str(first), "tries": len(tries)})
    if ref:
        recipe["keep_faces"] = True
        recipe["turbo"] = bool(params.get("turbo", True))
    return clip, recipe, report


def _keep_clip(ctx, clip: Path, recipe: dict, report: dict | None, name: str, params: dict,
               more_files: dict | None = None, more_tags=()) -> str:
    """One library card for a clip. It lands in the job's project (no extra "used here" link: that listed every
    carry-on twice in its project, a real report of 24 Nov 2026)."""
    still = media.poster(ctx.app, clip, clip.with_suffix(".jpg"), at=0.0)
    recipe["asked"] = {k: v for k, v in params.items() if k != "poll"}
    tags = ["made", "video", *more_tags] + (["review"] if report and (not report["ok"] or report.get("unsure")) else [])
    data = {"checks": {"ok": report["ok"], "why": report["why"], "tries": recipe.get("tries", 1),
                       "scores": report["scores"]}} if report else None
    files = {"video": [str(clip)], "image": [str(still)], **(more_files or {})}
    return ctx.app.library.add("result", name[:80], recipe=recipe, files=files, tags=tags, data=data)


CAMERA_WORDS = {
    "zoom_in": "The camera moves in closer, smoothly, a real camera move.",
    "zoom_out": "The camera pulls back to a wider shot, smoothly, a real camera move.",
    "pan_left": "The camera pans smoothly to the left.", "pan_right": "The camera pans smoothly to the right.",
    "orbit": "The camera moves smoothly around them.", "still": "The camera stays still on a tripod."}
CAMERAS = tuple(CAMERA_WORDS)
FRAMING_MOVES = ("zoom_in", "zoom_out")   # a change of framing: made once, at the start of a carry-on


def motion_prompt(motion: str, camera: str = "", people: bool = False) -> str:
    """What happens, the camera move as its own sentence, then what stays the same. Only positive words: the video
    model runs without a negative side (CFG 1), so "no one new appears" can bring in the very people it names
    (decided 24 Nov 2026). A scene without people doesn't mention people at all."""
    m = motion.strip().rstrip(".")
    keep = (" Natural, smooth movement. Everyone keeps the same face, hair, skin tone, body and clothes throughout."
            if people else " Natural, smooth movement in the same style as the picture.")
    return (f"{m}. " if m else "") + CAMERA_WORDS.get(camera, "") + keep


def carry_prompt(motion: str, details: dict, camera: str = "", people: bool = True) -> str:
    """What happens, then the video's own details (same place, same people, same light and look)."""
    base = motion_prompt(motion, camera, people)
    scene = vp.scene_words(details)
    return f"{base} {scene}".strip() if scene else base


@register("video.animate", "Animate", "Video", "heavy", "comfyui",
          "Animates a still into a clip of a few seconds with MiniMax H3 (with sound). The face check compares "
          "frames over the clip with the original and makes a drifting clip again.", accepts=("image",),
          produces=("video",))
def _video_animate(ctx, params):
    src = params.get("image") or params.get("picture") or next(
        (f for f in reversed(ctx.earlier_files()) if Path(f).suffix.lower() in media.IMAGE_EXT), None)
    first = media.resolve_image(ctx.app, src)
    params = {**params, "style": _style_of(ctx, {**params, "image": src})}
    last = media.resolve_image(ctx.app, params["last_image"]) if params.get("last_image") else None
    people = bool(params.get("characters")) or bool(_people_in(ctx, first, params.get("style")))
    prompt = motion_prompt(str(params.get("motion") or ""), params.get("camera", ""), people)
    clip, recipe, report = _animate(ctx, params, first, prompt, last, own_start=True)
    iid = _keep_clip(ctx, clip, recipe, report, "Clip: " + (str(params.get("motion") or "animated still"))[:60], params)
    ctx.progress(1.0)
    return {"files": [str(clip)], "items": [iid], "checks": [report] if report else []}


def _reanchor_worse(ctx, original: Path, fixed: Path, refs: list[dict], style: str | None) -> bool:
    """True when the re-anchored frame looks less like the reference than the frame it started from."""
    from .checks.marks import family
    ok_before, before = _face_score(ctx, original, refs, style)
    ok_after, after = _face_score(ctx, fixed, refs, style)
    if after is None:
        return before is not None       # the face was lost
    if before is None:
        return ok_after is False
    closer = after >= before if family(style) == "realistic" else after <= before
    return not closer


def reanchor(ctx, frame: Path, refs: list[str], style: str | None, poll: float | None = None) -> Path:
    """Bring a clip's last frame back to the original look before the next clip starts from it."""
    if not refs:
        return frame
    graph = moss_edit(1 + min(len(refs), 2), size_from_image=True)
    words = " ".join(f"The person who looks like Picture {k + 2} must match Picture {k + 2} exactly: same face, hair "
                     "and outfit." for k in range(min(len(refs), 2)))
    prompt = (f"Keep Picture 1 exactly as it is: same pose, framing, camera angle, light and background. {words} "
              "Change nothing else.")
    got, _ = run_comfy(ctx, graph, prompt=prompt, negative=MOSS_EDIT_NEGATIVE, images=[str(frame)] + refs[:2],
                       poll=poll, timeout=MOSS_TIMEOUT)
    return Path(got[0])


def _made_recipe(ctx, video: Path) -> dict:
    """The recipe of a clip Vyru made ({} for a video of your own)."""
    iid = ctx.app.library.find_by_file(str(video))
    item = ctx.app.library.get(iid) if iid else None
    return dict((item or {}).get("recipe") or {})


def _source_item(ctx, video: Path, given=None) -> dict | None:
    item = ctx.app.library.get(str(given)) if given and not Path(str(given)).is_file() else None
    if item and (item.get("files") or {}).get("video"):
        return item
    iid = ctx.app.library.find_by_file(str(video))
    return ctx.app.library.get(iid) if iid else None


def _cast_of(ctx, video: Path, given=None) -> dict | None:
    """The cards of a video ("Who's in this video?"): its own, or those of the video it carries on from (a carried-on
    card is the same video going on: the names and looks go with it)."""
    item = _source_item(ctx, video, given)
    for _ in range(20):
        if not item:
            return None
        cast = (item.get("data") or {}).get("cast")
        if cast:
            return cast
        item = ctx.app.library.get(str((item.get("recipe") or {}).get("continues") or ""))
    return None


def _say(ctx, note: str) -> None:
    """A short note on what the job is doing now (part 2 of 6), shown where you are; empty clears it."""
    runner, job = getattr(ctx, "runner", None), getattr(ctx, "job", None)
    if not runner or not job or not hasattr(runner, "notes"):
        return
    if note:
        runner.notes[job["id"]] = note
    else:
        runner.notes.pop(job["id"], None)
    try:
        runner.publish_job(job["id"])
    except Exception:  # noqa: BLE001 - only a note
        pass


def carried_name(source: str, seconds: float) -> str:
    """'Beach walk + 30 s'; carrying on again adds up ('Beach walk + 45 s') instead of growing a chain."""
    m = re.match(r"^(.*) \+ (\d+) s$", source or "")
    base, before = (m.group(1), int(m.group(2))) if m else ((source or "Video").strip(), 0)
    return f"{base} + {before + int(round(seconds))} s"[:80]


def _sound_for(ctx, clip: Path, source: dict | None, prev: Path, until: float, seconds: float, work: Path,
               how: str | None = None) -> Path:
    """A carried-on part's sound (decided 24 Nov 2026): the original video's background sound by default, not the
    video model's made-up sound or music; or the model's own sound, or silence (Settings). A video made from words
    has no original sound, so its shots keep the model's own (how="model")."""
    how = how or ctx.app.settings.get("carry_on_sound") or "original"
    if how == "model":
        return clip
    bg = None
    if how == "original":
        src = media.resolve_file(ctx.app, (source or {}).get("video") or str(prev), ("video",))
        at = (source or {}).get("until")
        bg = vp.background_sound(ctx.app, src, float(at if at not in (None, "") else until), seconds, work / "sound")
    out = media.replace_audio(ctx.app, clip, bg, clip.with_name(f"{clip.stem}_s{clip.suffix}"))
    clip.unlink(missing_ok=True)
    return out


def _earlier_video(ctx) -> str | None:
    return next((f for f in reversed(ctx.earlier_files()) if Path(f).suffix.lower() in media.VIDEO_EXT
                 and not Path(f).name.startswith("joined_")), None)


BEATS_SCHEMA = {"type": "object", "properties": {"beats": {"type": "array", "items": {"type": "string"}}},
                "required": ["beats"]}


BEATS_SYSTEM = """A video carries on with a new part made of pieces of about {piece} seconds each ({n} of them), one
after another, each starting exactly where the one before stopped. Write one short beat per piece, in order, for a video
model. Each beat says only what moves in that piece, in the same place with the same people as in the details.
When there are people, name each one by where they are and how they look, from the details (for example "the woman
on the left in the red coat"), and say what each of them does, also the one who only listens or watches. Write only
what happens, in plain positive words: never what doesn't happen or what to avoid (no "no", "not", "without",
"never"). No names, no cuts to other places, nobody who isn't in the details unless "someone new" is asked for.
Leave camera moves out. Reply with JSON only: {{"beats": ["...", ...]}}"""


def _beats(ctx, what: str, details: dict, n: int, piece: float, new_people: bool = False) -> list[str]:
    """What happens, as one short beat per piece (in order), with each person's action tied to where they are and
    how they look. One piece with nobody described: the words as they are."""
    if n <= 1 and not (details or {}).get("people"):
        return [what]
    from .story.writer import Gemma
    try:
        raw = Gemma(ctx).json([
            {"role": "system", "content": BEATS_SYSTEM.format(n=n, piece=f"{piece:g}")},
            {"role": "user", "content": json.dumps({"what happens": what, "details": details, "pieces": n,
                                                    "someone new": bool(new_people)}, ensure_ascii=False)}],
            BEATS_SCHEMA, temperature=0.4, num_predict=1500)
        beats = [str(b).strip()[:1000] for b in raw.get("beats") or [] if str(b).strip()][:n]
    except Exception as e:  # noqa: BLE001 - no split: every piece carries on with the same words
        ctx.app.log.write("carry_on_beats_failed", error=type(e).__name__)
        beats = []
    if not beats:
        return [what] * n
    return beats + [beats[-1]] * (n - len(beats))


# ------------------------------------------------------------------ keep faces: MiniMax H3 from the people's pictures

KEEP_FACES_PIECE_MIN = 4.5     # minutes for a 5 s piece made from references, checks included (fast: about 1.5)


def reference_ready(app) -> bool:
    """The reference model is in ComfyUI's models folder (or the folder isn't known, as in tests)."""
    idx = getattr(app, "model_index", None)
    return not (idx and getattr(idx, "dir", None)) or idx.has(H3_REF_UNET)


def keep_faces_choice(ctx, params: dict, people: dict | None, total: float, wider: bool,
                      things: list | None = None) -> tuple[bool, str]:
    """Keep faces (MiniMax H3 from the people's own pictures, about four times slower) or fast (from the frame before)
    — the user's choice of 25 Nov 2026: automatic, with a chip to pick either. Automatic keeps faces when there are
    people and the carry-on is longer than one piece, or has to show someone the start frame doesn't (a zoom out,
    "show everyone", someone without a face): a real check showed faces drifting 0.89 -> 0.55 over three carry-ons
    from the frame before, and holding at 0.75-0.80 from their pictures."""
    want = params.get("keep_faces")
    want = None if want in (None, "", "auto") else want in (True, "on", "true", "yes", 1)
    if want is False:
        return False, "fast"
    if not ((people and vp.scene_people(people)) or things):
        return False, "nobody to keep" if want else "no people"
    if not reference_ready(ctx.app):
        return False, "the reference model isn't installed"
    if want:
        return True, "asked"
    from .modelcards import video_model
    if video_model(ctx.app, params.get("video_model")) == "wan22":
        return False, "Wan 2.2 carries on with itself"
    if wider:
        return True, "someone to show isn't in the frame"
    if total > vp.PIECE + 0.5:
        return True, "longer than one piece"
    return False, "one short piece with the faces showing"


def frame_with_everyone(app, people: dict) -> Path | None:
    """The latest picture from the video in which everyone in the scene shows (for a wider shot's framing)."""
    from .checks.measures import load_rgb
    want = len(vp.scene_people(people))
    for t, f in sorted(people.get("frames") or [], key=lambda x: -float(x[0])):
        if Path(f).is_file() and (vp.main_people(app, load_rgb(f), people.get("family", "realistic")) or 0) >= want:
            return Path(f)
    return None


def reference_pictures(people: dict | None, place: Path | None, most: int = REF_MAX_PICTURES,
                       things: list | None = None, changing=()) -> tuple[list[str], str]:
    """Each person's clearest views from the video (three at most each), each animal or creature on the video's cards
    (two pictures each), and a picture of the place and framing, and the words that tie them together (<Subject 1>
    is the person in <Picture 1> and <Picture 2>...). changing: the names whose new look comes on during this shot."""
    scene = list(vp.scene_people(people or {"people": []})) + [
        {"name": t["name"], "label": t["name"], "references": t["pictures"][:2],
         "thing": t["kind"] if t["kind"] != "thing" else (t.get("what") or "thing")} for t in things or []]
    room = most - (1 if place else 0)
    each = max(1, min(3, room // max(1, len(scene))))
    pics, words = [], []
    for k, p in enumerate(scene, 1):
        mine = [r for r in p.get("references") or [] if Path(r).is_file()][:each]
        if not mine or len(pics) + len(mine) > room:
            continue
        label = p.get("label") or p["name"]
        what = f"the {p['thing']}" if p.get("thing") else "the person"
        words.append(f"<Subject {k}> ({label}) is {what} in "
                     + " and ".join(f"<Picture {len(pics) + i + 1}>" for i in range(len(mine))))
        pics += mine
        look = p.get("new_look")   # a look on the card: the outfit picture as one more reference, and the words for it
        if look and (not look.get("picture") or (len(pics) < room and Path(look["picture"]).is_file())):
            from .video_cast import look_words
            if look.get("picture"):
                pics.append(look["picture"])
            words.append(f"<Subject {k}> ({label}) " + look_words(look, len(pics), during=label in changing))
    if place and pics:
        pics.append(str(place))
        words.append(f"<Picture {len(pics)}> shows the place and how the shot is framed")
    return pics, (". ".join(words) + ".") if words else ""


def one_shot(place_n: int | None, wider: bool) -> str:
    """Asked for in so many words: the reference model otherwise pushes in or cuts to a close-up (a real check)."""
    framed = f", framed as in <Picture {place_n}>" if place_n else ""
    if wider:
        return f"One continuous shot with no cuts: the camera ends on a wider shot with everyone fully in view{framed}."
    return f"One continuous shot with no cuts{framed}, everyone in it always fully in view."


def last_second(app, video: Path, until: float, out: Path) -> Path:
    """The last second before a point, as a short clip to carry into the next piece."""
    media.run_ffmpeg(app, ["-ss", f"{max(0.0, until - REF_GUIDE_FRAMES / 24):.3f}", "-i", str(video), "-frames:v",
                           str(REF_GUIDE_FRAMES), "-an", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-r", "24", str(out)])
    return out


def _cut_guide(ctx, clip: Path) -> Path:
    """A piece made with the last second carried in starts with that second again: cut it off (sound too)."""
    dur = media.probe(ctx.app, clip)["duration"] or 0.0
    cut = REF_GUIDE_FRAMES / 24
    if dur < cut + 0.5:
        return clip
    out, n = clip.with_name(f"{clip.stem}_new{clip.suffix}"), 1
    while out.exists():   # ComfyUI names every try the same once its own copy is deleted: each try keeps its own file
        out, n = clip.with_name(f"{clip.stem}_new{n}{clip.suffix}"), n + 1
    args = ["-i", str(clip), "-ss", f"{cut:.4f}", "-c:v", "libx264", "-pix_fmt", "yuv420p"]
    args += ["-c:a", "aac"] if media.has_audio(ctx.app, clip) else ["-an"]
    media.run_ffmpeg(ctx.app, args + [str(out)])
    clip.unlink(missing_ok=True)
    return out


def _people_check(ctx, people: dict, start_count: int | None, style: str | None, work: Path,
                  allow_new: bool = False, start: Path | None = None, also: list | None = None):
    """A clip's check against the people of the video: twelve frames over the clip (whole people, and the colours
    against the picture the clip started from, or the video's own pictures when the framing changes)."""
    def check(clip: Path) -> dict:
        frames = media.sample_frames(ctx.app, clip, work / "check" / clip.stem, n=12)
        report = vp.check_frames(ctx.app, frames, people, start_count, style, allow_new=allow_new, start=start,
                                 also=also)
        ctx.app.log.write("carry_on_check", job=ctx.job["id"], ok=report["ok"], unsure=report.get("unsure", False),
                          strangers=sum(r["unknown"] for r in report["rows"]), extra=report["extra_people_frames"],
                          changed=report.get("changed_frames", 0), colours=report.get("colour_frames", 0),
                          measures=[r.get("measures") for r in report["rows"]],
                          shifts=[r.get("colour_shift") for r in report["rows"]])
        return report
    return check


def _looks_on(people: dict | None) -> dict:
    """{name: look} for the people wearing a new look from their card (kept with the clip it went into)."""
    return {p.get("label") or p["name"]: p["new_look"]["name"] for p in (people or {}).get("people") or []
            if p.get("new_look")}


def _with_things(ctx, check, things: list[dict], work: Path):
    """A piece's check with the animals and creatures that should be in it: one gone in most frames, or turned into
    something else, fails the piece (a lookalike of the same kind can't be told apart by measure: see video_cast)."""
    from .video_cast import check_things

    def both(clip: Path) -> dict:
        report = check(clip)
        try:
            frames = media.sample_frames(ctx.app, clip, work / "things" / clip.stem, n=8)
            got = check_things(ctx.app, frames, things)
        except Exception as e:  # noqa: BLE001 - no measuring models: the people's check stands alone
            ctx.app.log.write("carry_things_failed", job=ctx.job["id"], error=type(e).__name__)
            return report
        ctx.app.log.write("carry_on_things", job=ctx.job["id"], ok=got["ok"], measures=got["measures"])
        if got["ok"]:
            return {**report, "things": got["measures"]}
        return {**report, "ok": False, "why": list(report.get("why") or []) + got["why"], "things": got["measures"],
                "drifting": report.get("drifting", 0) + len(got["gone"]) + len(got["changed"])}
    return both


def _bring_back(ctx, frame: Path, people: dict, style: str | None, start_count: int | None, poll=None) -> Path:
    """A piece's last frame, brought back to the people of the video before the next piece starts from it: only
    when a face there drifted (a frame whose faces still match is left alone, so the joins don't jump), and the
    edited frame is used only when it matches them better."""
    sheets = vp.sheets_for_moss(people)
    if not sheets:
        return frame
    before = vp.check_frames(ctx.app, [frame], people, start_count, style, end_matters=False)
    row = before["rows"][0] if before["rows"] else {}
    if not row.get("faces"):
        return frame          # no face to bring back: editing would invent one
    if not row.get("unknown") and not row.get("extra") and not row.get("changed"):
        return frame          # still the same people: no edit (each one swaps models and can make the join jump)
    if len(sheets) == 1:
        words = ("The people in Picture 1 must match the people in Picture 2 exactly: the same faces, hair, skin "
                 "tone, body shape and clothes.")
    else:
        words = ("The person who looks like Picture 2 must match Picture 2 exactly, and the person who looks like "
                 "Picture 3 must match Picture 3 exactly: the same faces, hair, skin tone, body shape and clothes.")
    prompt = (f"Keep Picture 1 exactly as it is: same pose, framing, camera angle, light and background. {words} "
              "Change nothing else.")
    # the video model and MOSS don't both fit: free the card (and memory) first, so MOSS loads from disk instead of
    # pushing the video model around (a real check, 23 Nov 2026: 12 GB card full, 4 GB of memory left, 15+ minutes)
    _free_comfy(ctx)
    got, _ = run_comfy(ctx, moss_edit(1 + len(sheets), size_from_image=True, megapixels=0.6), prompt=prompt,
                       negative=MOSS_EDIT_NEGATIVE, images=[str(frame)] + sheets, poll=poll,
                       timeout=MOSS_TIMEOUT)
    _free_comfy(ctx)
    fixed = Path(got[0])
    after = vp.check_frames(ctx.app, [fixed], people, start_count, style, end_matters=False)
    if vp.likeness(after) > vp.likeness(before):
        ctx.app.log.write("reanchored", job=ctx.job["id"])
        return fixed
    ctx.app.log.write("reanchor_skipped", job=ctx.job["id"], less_alike=True)
    return frame


def _shown(report: dict) -> set:
    """Who a one-picture check recognised."""
    rows = report.get("rows") or [{}]
    return {k for k in rows[0].get("scores", {}) if k != "someone else"}


def _faces_seen(row: dict) -> int:
    """Faces a picture shows at all: recognised, someone else's, turned away or too small to tell."""
    return sum(int(row.get(k) or 0) for k in ("matched", "unknown", "turned", "small"))


def _free_comfy(ctx) -> None:
    try:
        ctx.app.comfy.free()
    except Exception as e:  # noqa: BLE001 - only slower without it
        ctx.app.log.write("comfy_free_failed", error=type(e).__name__)


def _join_reports(reports: list[dict | None]) -> dict | None:
    got = [r for r in reports if r]
    if not got:
        return None
    why = []
    for r in got:
        why += [w for w in r.get("why", []) if w not in why]
    return {"ok": all(r["ok"] for r in got), "unsure": any(r.get("unsure") for r in got),
            "frames": sum(r.get("frames", 0) for r in got), "judged": sum(r.get("judged", 0) for r in got),
            "drifting": sum(r.get("drifting", 0) for r in got), "matched_frames": sum(r.get("matched_frames", 0) for r in got),
            "extra_people_frames": sum(r.get("extra_people_frames", 0) for r in got),
            "scores": [x for r in got for x in r.get("scores", [])], "why": why}


@register("video.extend", "Carry on a video", "Video", "heavy", "comfyui",
          "Carries a video on from a point (the end, or a time you give) for the length you choose, from the last "
          "clear frame there. The people and details come from the video itself; longer carry-ons are made as "
          "pieces of about five seconds, each checked against the people and made again if someone changed.",
          accepts=("video",), produces=("video",))
def _video_extend(ctx, params):
    from . import characters as ch
    src = params.get("video") or _earlier_video(ctx)
    if not src:
        raise PlainError("There's no video to carry on from.", "no_video")
    prev = media.resolve_file(ctx.app, src, ("video",))
    dur = media.probe(ctx.app, prev)["duration"] or 0.0
    total = max(2.0, min(float(params.get("seconds") or vp.PIECE), vp.MAX_CARRY))
    at = params.get("start_at")
    at = dur if at in (None, "") else max(0.5, min(float(at), dur))
    work = ctx.app.paths.cache / "video" / f"{int(time.time() * 1000)}"
    work.mkdir(parents=True, exist_ok=True)
    made = _made_recipe(ctx, prev)
    began = time.monotonic()
    if not params.get("video_model") and made.get("video_model"):   # a clip carries on with the model that made it
        params = {**params, "video_model": made["video_model"]}
    style = _style_of(ctx, params)
    chars = ch.resolve_characters(ctx.app, params.get("characters"))
    people, details, source, things = None, {}, None, []
    if not chars:
        # who's in it, from the original video (a chain of carry-ons keeps going back to it)
        source = params.get("people_from") or made.get("people_from") or {"video": str(prev), "until": at}
        people = vp.people_of_video(ctx.app, media.resolve_file(ctx.app, source["video"], ("video",)),
                                    source.get("until"), style)
        style = style or people["style"]
        from .video_cast import labelled_people, without_animal_faces   # the names on the video's cards ("Mona")
        cast = _cast_of(ctx, prev, params.get("video"))
        people = labelled_people(without_animal_faces(ctx.app, people), cast)
        things = [c for c in (cast or {}).get("cards") or [] if c.get("kind") in ("animal", "creature", "thing")]
    params = {**params, "style": style}
    start, t0 = vp.clear_frame_before(ctx.app, prev, at, work / "start.png", (people or {}).get("typical"), dur)
    if things:   # the animals and creatures in the frame where it starts, or named in the request ("Rex comes back")
        from .video_cast import things_in, things_named
        here = set(things_in(ctx.app, start, things)) | set(things_named(things, str(params.get("motion") or "")))
        ctx.app.log.write("carry_things", job=ctx.job["id"], cards=len(things), wanted=len(here))
        things = [t for t in things if t["name"] in here]
    from .checks.measures import load_rgb
    if people:
        details = (params["details"] if "details" in params else made.get("details")) or (
            {} if "details" in params else vp.video_details(ctx, people, start))
        start_count = vp.main_people(ctx.app, load_rgb(start), people["family"])
        present = bool(start_count) or bool(vp.scene_people(people)) or bool(_people_in(ctx, start, style))
    else:
        start_count = None
        present = True
    allow_new = bool(params.get("new_people"))
    wider = False
    camera = params.get("camera") if params.get("camera") in CAMERAS else ""
    if camera == "zoom_out":   # a wider shot shows everyone in the scene: from their pictures, not made up
        params = {**params, "show_everyone": True}
    if people and people["people"]:
        # is everyone in the frame clearly shown where it starts (or everyone in the scene, when you asked to see
        # them all)? If not, the video model would make them up: their own pictures bring them in (keep faces).
        # People who stepped out of the frame stay out.
        seen = vp.check_frames(ctx.app, [start], people, None, style, end_matters=False)
        row = (seen.get("rows") or [None])[0]
        shown = _shown(seen)
        measured = vp.faceless_bodies(ctx.app, load_rgb(start), people["family"])
        if measured:   # each main person in the frame: does their body show a face at all?
            bodies, faceless = measured
        else:          # can't tell per person: more people than faces
            bodies = start_count or 0
            faceless = max(0, bodies - (_faces_seen(row) if row else 0))
        wanted = bodies
        if params.get("show_everyone"):   # "zoom out, show the two of them": everyone in the scene
            wanted = max(bodies, len(vp.scene_people(people)))
            faceless = max(faceless, sum(1 for p in vp.scene_people(people) if p["name"] not in shown))
        cast = vp.cast_at(people, wanted) if row else []
        ctx.app.log.write("carry_start", job=ctx.job["id"], bodies=bodies, faceless=faceless, shown=len(shown),
                          wanted=wanted, show_everyone=bool(params.get("show_everyone")))
        # someone in the frame shows no face (cut off, from behind, a close-up of hands), or you asked to see them all
        wider = bool(cast and faceless and any(p["name"] not in shown for p in cast))
        if wider:
            start_count = max(start_count or 0, len(cast))
            present = True
    keep, why = keep_faces_choice(ctx, params, people, total, wider, things)
    pics, ref_words, place = [], "", None
    if keep:
        place = (frame_with_everyone(ctx.app, people) if wider else None) or start
        pics, ref_words = reference_pictures(people, place, things=things)
        # a new look picked on a card comes on during the first piece (the scene goes on without a cut), unless the
        # clip it carries on from already had it on
        changing = {p["label"] for p in (people or {}).get("people") or []
                    if p.get("new_look") and (made.get("looks") or {}).get(p.get("label")) != p["new_look"]["name"]}
        first_words = reference_pictures(people, place, things=things, changing=changing)[1] if changing else ref_words
        keep = bool(pics)
    ctx.app.log.write("keep_faces", job=ctx.job["id"], on=keep, why=why, pictures=len(pics))
    n = max(1, math.ceil(total / vp.PIECE - 0.01))
    piece = round(total / n, 2)
    what = str(params.get("motion") or "").strip() or "The scene carries on naturally"
    beats = _beats(ctx, what, details, n, piece, allow_new)
    ctx.app.log.write("carry_ready", job=ctx.job["id"], secs=round(time.monotonic() - began, 1), pieces=n,
                      keep_faces=keep)
    # a frame of your own video is the truth; a frame Vyru made may have drifted
    if made.get("made_from") is not None:   # a joined video: yours up to made_from, Vyru's after it
        real_start = t0 <= float(made["made_from"]) + 0.05
    else:
        real_start = not made.get("workflow")
    frame = start
    clips, lengths, reports, recipe = [], [], [], {}
    for k in range(n):
        ctx.safe_point()
        _say(ctx, f"making part {k + 1} of {n}" if n > 1 else "")   # shown on the video and in Jobs
        if not keep and (k or not real_start):   # keeping faces goes back to their own pictures every piece
            if people and people["people"]:
                frame = _bring_back(ctx, frame, people, style, start_count, params.get("poll"))
            elif chars:
                refs, anchors = _anchor_refs(ctx, params, frame)
                fixed = reanchor(ctx, frame, anchors, style, params.get("poll"))
                frame = frame if _reanchor_worse(ctx, frame, fixed, refs, style) else fixed
        # a zoom is made once, at the start; a pan, an orbit or a still camera goes on through every piece
        move = camera if (k == 0 or camera not in FRAMING_MOVES) else ""
        prompt = carry_prompt(beats[k], details, move, present)
        # a zoom or a wider start fills the picture with what the starting frame didn't show: its colours are
        # compared with the video's own pictures too
        reframed = bool(move in FRAMING_MOVES or (wider and k == 0))
        also = ([f for _, f in people.get("frames") or []] + ([str(place)] if place else [])) if reframed and people else None
        check = (_people_check(ctx, people, start_count, style, work, allow_new, start=frame, also=also)
                 if people and people["people"] else None)
        if things:   # the animals and creatures beside the people (or beside the clip's own check)
            base = check or (lambda clip, f=frame: check_clip(ctx, clip, _anchor_refs(ctx, params, f)[0], style, f,   # noqa: E731
                                                              allow_new=allow_new))
            check = _with_things(ctx, base, things, work)
        piece_params = {**params, "seconds": piece}
        if keep:   # the last second before it carried in, the people from their own pictures
            until = t0 if k == 0 else (lengths[-1] or media.probe(ctx.app, clips[-1])["duration"])
            guide = last_second(ctx.app, prev if k == 0 else clips[-1], until, work / f"guide_{k}.mp4")
            prompt = f"{first_words if k == 0 else ref_words} {prompt} {one_shot(len(pics), wider and k == 0)}"
            piece_params["reference"] = {"pictures": pics, "guide": str(guide)}
        clip, recipe, report = _animate(ctx, piece_params, frame, prompt, people_from=frame, check=check)
        clips.append(clip)
        reports.append(report)
        lengths.append(None)
        if k < n - 1:   # the next piece starts from this one's last clear frame, and this one is cut there
            clip_dur = media.probe(ctx.app, clip)["duration"] or 0.0
            frame, t_end = vp.clear_frame_before(ctx.app, clip, clip_dur, work / f"end_{k}.png",
                                                 (people or {}).get("typical"), clip_dur)
            lengths[-1] = t_end if t_end < clip_dur - 0.05 else None
        ctx.progress((k + 1) / (n + 2))
    _say(ctx, "putting it together" if n > 1 else "")
    if len(clips) == 1:
        new = clips[0]
    else:
        new = media.join_clips(ctx.app, clips, clips[-1].with_name(f"carried_on_{clips[-1].stem}.mp4"), work / "pieces",
                               lengths=lengths)
        for c in clips:
            c.unlink(missing_ok=True)
    new = _sound_for(ctx, new, source, prev, t0, total, work, params.get("sound"))
    report = _join_reports(reports)
    recipe.update({"carried_on_from": str(prev), "started_at": t0, "seconds": total, "pieces": n, "beats": beats,
                   "first_frame": str(start), "motion": carry_prompt(what, details, camera, present),
                   "sound": ctx.app.settings.get("carry_on_sound") or "original"})
    recipe["faces"] = {"kept": keep, "why": why}
    looks = _looks_on(people)
    if looks and keep:
        recipe["looks"] = looks
    if source:
        recipe.update({"people_from": source, "details": details})
    if params.get("anchor"):
        recipe["anchor"] = str(media.resolve_image(ctx.app, params["anchor"]))
    src_item = _source_item(ctx, prev, params.get("video"))
    if src_item:
        recipe["continues"] = src_item["id"]
    files = [str(new)]
    if params.get("join", True):
        # one card: the whole video (yours up to the start, then the new part), with the new part inside it
        keep = t0 if t0 < dur - 0.05 else None   # carried on from a point before the end: the rest isn't used
        joined = media.join_clips(ctx.app, [prev, new], new.with_name(f"joined_{new.stem}.mp4"), work / "join",
                                  lengths=[keep, None])
        files.append(str(joined))
        recipe.update({"made_from": t0, "clips": [str(prev), str(new)]})   # Vyru's part starts at t0
        name = carried_name((src_item or {}).get("name") or prev.stem, total)
        iid = _keep_clip(ctx, joined, recipe, report, name, params, more_files={"new_part": [str(new)]},
                         more_tags=["joined", "carried"])
    else:
        label = f"Carried on from {vp.clock(t0)}: " if t0 < dur - 0.05 else "Carried on: "
        iid = _keep_clip(ctx, new, recipe, report, label + str(params.get("motion") or "")[:50], params,
                         more_tags=["carried"])
    _say(ctx, "")
    ctx.progress(1.0)
    return {"files": files, "items": [iid], "checks": [report] if report else [], "started_at": t0}


@register("video.new_place", "Same people, new place", "Video", "heavy", "comfyui",
          "A scene that moves somewhere else, with the same people: MiniMax H3 draws them from their own pictures in "
          "your video (keep faces), and the clip is checked against them.",
          accepts=("video",), produces=("video",))
def _video_new_place(ctx, params):
    src = params.get("video") or _earlier_video(ctx)
    if not src:
        raise PlainError("There's no video to take the people from.", "no_video")
    prev = media.resolve_file(ctx.app, src, ("video",))
    place = str(params.get("place") or "").strip()
    if not place:
        raise PlainError("Say where the scene moves to.", "no_place")
    if not reference_ready(ctx.app):
        raise PlainError("Putting the same people somewhere new needs MiniMax H3's reference model. Models and "
                         "updates can fetch it after your approval.", "model_missing", fix="open_models")
    work = ctx.app.paths.cache / "video" / f"place_{int(time.time() * 1000)}"
    work.mkdir(parents=True, exist_ok=True)
    made = _made_recipe(ctx, prev)
    style = _style_of(ctx, params)
    source = params.get("people_from") or made.get("people_from") or {"video": str(prev), "until": None}
    people = vp.people_of_video(ctx.app, media.resolve_file(ctx.app, source["video"], ("video",)), source.get("until"), style)
    style = style or people["style"]
    from .video_cast import labelled_people   # the names and looks on the video's cards (after a cut, a look is on)
    people = labelled_people(people, _cast_of(ctx, prev, params.get("video")))
    end, _ = vp.clear_frame_before(ctx.app, prev, 1e9, work / "end.png", people.get("typical"))
    details = dict((params["details"] if "details" in params else made.get("details")) or (
        {} if "details" in params else vp.video_details(ctx, people, end)))
    # a real check (25 Nov 2026): MOSS drew new, generic people from the words; H3 from their own pictures kept them
    pics, words = reference_pictures(people, None)
    if not pics:
        raise PlainError("Vyru couldn't see the people in your video clearly enough to put them somewhere new. Carry "
                         "on in the same place instead, or carry on from a part where their faces show.", "no_people")
    scene = vp.scene_people(people)
    what = str(params.get("motion") or "").strip() or "The scene carries on naturally"
    details["place"] = place
    prompt = (f"{words} They are now {place.rstrip('.')}. "
              + carry_prompt(what, details, params.get("camera", ""), True) + " " + one_shot(None, False))
    check = _people_check(ctx, people, len(scene) or None, style, work, bool(params.get("new_people")), start=None)
    # new places stay on the 20-step example for now: the speed-up's first test (26 Nov, request 166) put a glowing
    # green patch in the park's background in every frame; carry-ons with the speed-up looked right
    clip, recipe, report = _animate(ctx, {"turbo": False, **params, "style": style,
                                          "seconds": params.get("seconds") or vp.PIECE,
                                          "reference": {"pictures": pics, "guide": None}}, end, prompt,
                                    people_from=end, check=check)
    clip = _sound_for(ctx, clip, source, prev, float(source.get("until") or 0) or media.probe(ctx.app, prev)["duration"],
                      float(params.get("seconds") or vp.PIECE), work)
    recipe.update({"people_from": source, "details": details, "place": place})
    if _looks_on(people):
        recipe["looks"] = _looks_on(people)
    iid = _keep_clip(ctx, clip, recipe, report, f"New place: {place}"[:80], params)
    ctx.progress(1.0)
    return {"files": [str(clip)], "items": [iid], "checks": [report] if report else []}


SHOTS_SCHEMA = {"type": "object", "properties": {"shots": {"type": "array", "items": {"type": "object", "properties": {
    "start": {"type": "string", "enum": ["new", "continue"]}, "scene": {"type": "string", "maxLength": 600},
    "motion": {"type": "string", "maxLength": 300},
    "camera": {"type": "string", "enum": ["zoom_in", "zoom_out", "pan_left", "pan_right", "orbit", "still"]},
    "seconds": {"type": "number"}},
    "required": ["start", "motion", "seconds"]}}}, "required": ["shots"]}
ONE_SHOT_SECONDS = 8.0   # up to this long, a video is one shot: no split, Gemma isn't asked


def shots_schema(total: float) -> dict:
    """The shot list's form with room for only as many shots as the length needs (3 s each at the least), so an
    answer can't run on until it's cut off."""
    import copy
    schema = copy.deepcopy(SHOTS_SCHEMA)
    schema["properties"]["shots"]["minItems"] = 1
    schema["properties"]["shots"]["maxItems"] = max(1, min(60, int(math.ceil(total / 3.0))))
    return schema


def salvage_shots(text: str) -> dict | None:
    """A shot list cut off part way: keep every shot that was finished."""
    i = (text or "").find("[")
    if i < 0:
        return None
    dec, shots, j = json.JSONDecoder(), [], i + 1
    while True:
        while j < len(text) and text[j] in " \t\r\n,":
            j += 1
        if j >= len(text) or text[j] != "{":
            break
        try:
            obj, j = dec.raw_decode(text, j)
        except json.JSONDecodeError:
            break
        if isinstance(obj, dict):
            shots.append(obj)
    return {"shots": shots} if shots else None


def plan_shots(raw: dict, total: float, shot_seconds: float = 5.0) -> list[dict]:
    """Gemma's shot list, cleaned: the first shot is always new, lengths add up to about the total."""
    shots = []
    for s in (raw.get("shots") or [])[:200]:
        if not isinstance(s, dict) or not str(s.get("motion") or "").strip():
            continue
        shots.append({"start": "continue" if s.get("start") == "continue" and shots else "new",
                      "scene": str(s.get("scene") or "").strip(), "motion": str(s["motion"]).strip(),
                      "camera": s.get("camera") if s.get("camera") in ("zoom_in", "zoom_out", "pan_left", "pan_right",
                                                                         "orbit", "still") else "",
                      "seconds": _seconds(s.get("seconds", shot_seconds))})
    if not shots:
        raise PlainError("Gemma couldn't split that into shots. Say a little more about what happens.", "no_shots")
    while sum(s["seconds"] for s in shots) > total + shot_seconds and len(shots) > 1:
        shots.pop()
    for s in shots:
        if s["start"] == "new" and not s["scene"]:
            s["scene"] = s["motion"]
    return shots


def fit_shots(shots: list[dict], most: float) -> list[dict]:
    """A new shot longer than the model makes in one go becomes a new shot of that length, then a carry-on for the
    rest (same motion), so the video keeps its length."""
    out = []
    for s in shots:
        if s["start"] == "new" and s["seconds"] > most + 0.5:
            out.append({**s, "seconds": most})
            out.append({**s, "start": "continue", "scene": "", "seconds": round(s["seconds"] - most, 2)})
        else:
            out.append(s)
    return out


@register("video.long", "Long video from shots", "Video", "heavy", "comfyui",
          "Gemma splits what you describe into short shots; each starts from a new still (drawn with your "
          "characters' sheets) or carries on from the shot before, anchored to the original look. The clips are "
          "joined and placed on a timeline. A minute or two is a realistic start on 12 GB.",
          accepts=("text", "item"), produces=("video",))
def _video_long(ctx, params):
    total = max(4.0, min(float(params.get("seconds") or 30), 1200))
    description = str(params.get("description") or params.get("script") or "").strip()
    if not description and params.get("chapter"):   # a trailer: the chapter's summary from the story memory
        from .story.blocks import _chapter, story_for
        store = story_for(ctx, params)
        n = _chapter(params)
        mem = store.memory()
        summary = (mem.get("summaries") or {}).get(str(n), "")
        if not summary:
            raise PlainError("That chapter has no summary in the story memory yet.", "no_summary")
        description = f"A trailer for this chapter: {summary}"
    if not description:
        raise PlainError("Describe what happens in the video.", "no_description")
    note = ""
    if total <= ONE_SHOT_SECONDS:   # one shot: your own words are the scene and the motion
        raw = {"shots": [{"start": "new", "scene": description, "motion": description, "seconds": total}]}
    else:
        raw, note = _split_shots(ctx, description, total, _who_for_shots(ctx, params.get("characters")))
    gemma_said = raw
    shots = plan_shots(raw, total)
    shots = _fill_length(shots, total)
    from .modelcards import video_model
    if video_model(ctx.app, params.get("video_model")) == "wan22":
        shots = fit_shots(shots, WAN22_MAX_SECONDS)
    if params.get("plan_only"):   # Claude's grading of Gemma's shot lists: the plan, nothing drawn
        return {"shots": shots, "gemma_shots": gemma_said, "note": note, "files": [], "items": []}
    return _make_long(ctx, params, description, shots, note, gemma_said)


def _who_for_shots(ctx, refs) -> list[dict]:
    """The picked characters for the shot list: their names and how they look (the card test of 26 Nov 2026: Gemma
    wasn't told who "she" was and wrote "a woman in a long dress", so Mira lost her jeans)."""
    from . import characters as ch
    return [{"name": c["name"], "looks": ch.appearance(c.get("card") or {})}
            for c in ch.resolve_characters(ctx.app, refs or [])]


def _split_shots(ctx, description: str, total: float, who: list[dict] | None = None) -> tuple[dict, str]:
    """Gemma's shot list, bounded to the length; a cut-off answer keeps its finished shots. If Gemma can't answer in
    form twice, the video is one continuous shot of your words instead of a failed job (said in the result)."""
    from .story.writer import Gemma
    try:
        return _ask_shots(Gemma(ctx), description, total, who), ""
    except PlainError as e:
        if e.code != "bad_json":
            raise
        ctx.app.log.write("shots_fallback", seconds=round(total))
        return ({"shots": [{"start": "new", "scene": description, "motion": description, "seconds": total}]},
                "Gemma couldn't split it into shots, so it's one continuous shot of your words.")


def _fill_length(shots: list[dict], total: float) -> list[dict]:
    """Shots shorter in all than asked are carried on to the length (a 10 s video stays 10 s)."""
    have = sum(s["seconds"] for s in shots)
    if total - have > 1.0:
        last = shots[-1]
        shots = shots + [{**last, "start": "continue", "scene": "", "seconds": round(total - have, 2)}]
    return shots


def _ask_shots(gemma, description: str, total: float, who: list[dict] | None = None) -> dict:
    from .guide.lesson import examples_text
    most = max(1, int(math.ceil(total / 3.0)))
    ask = {"idea": description, "total_seconds": total, "at_most_shots": most}
    if who:
        ask["characters"] = who
    return gemma.json([
        {"role": "system", "content": (
            "Split a video idea into short shots of 3 to 8 seconds for an image-to-video model. 'start' is 'new' "
            "when the shot needs a new still (new place or angle; then 'scene' describes that still), or "
            "'continue' when it carries on from the shot before. 'motion' says what moves. 'camera' is one of "
            "zoom_in, zoom_out, pan_left, pan_right, orbit, still. Keep the total close to the seconds asked. "
            "When the idea moves to a different place (for example from a street to a canal), that shot must be "
            "'new': carrying on can't change the place. "
            "Each new shot's still is drawn on its own, without seeing the other shots, so its 'scene' must name and "
            "describe every main subject in full with the same words each time (for example 'a small white folded "
            "paper boat', never just 'the boat'). "
            "When 'characters' are given, 'she', 'he' or 'they' in the idea mean them: call each by name in 'scene' "
            "and 'motion' and never describe their clothes, hair or looks (their own pictures show them; 'looks' is "
            "only so you know who is who). "
            "Name every thing plainly so it can't be read two ways: a red toy kite on a string, not a red kite; a "
            "computer mouse, not a mouse. "
            "Only what the idea says; no new characters or animals. In 'scene', give each thing its look and the place "
            "in common words (harbor, stone pier, dusk), with the light and time of day. "
            "Keep 'scene' and 'motion' short and plain (under 60 and 30 "
            "words), and use no more shots than 'at_most_shots'. Answer in JSON.\n" + examples_text())},
        {"role": "user", "content": json.dumps(ask, ensure_ascii=False)}],
        shots_schema(total), temperature=0.4, num_predict=min(4096, 250 + 220 * most), salvage=salvage_shots)


def _make_long(ctx, params, description: str, shots: list[dict], note: str = "", gemma_said: dict | None = None) -> dict:
    ctx.app.log.write("video_shots", shots=len(shots), seconds=round(sum(s["seconds"] for s in shots)))
    clips, prev, items, stills = [], None, [], []
    first_image = params.get("image")
    for k, s in enumerate(shots):
        ctx.safe_point()
        common = {k2: params[k2] for k2 in ("characters", "style", "quality", "shape", "turbo", "poll", "checks", "anchor",
                                           "video_model") if k2 in params}
        if s["start"] == "new" or prev is None:
            if k == 0 and first_image:
                still = str(media.resolve_image(ctx.app, first_image))
            else:
                drawn = REGISTRY["image.draw"].run(ctx, {"prompt": s["scene"], "style": params.get("style", "realistic"),
                                                         "shape": "landscape" if params.get("shape") != "vertical" else "portrait",
                                                         "characters": params.get("characters"), "poll": params.get("poll")})
                still = drawn["files"][0]
                stills += drawn.get("items") or []
            res = _video_animate(ctx, {**common, "image": still, "motion": s["motion"], "camera": s["camera"],
                                       "seconds": s["seconds"]})
        else:
            res = _video_extend(ctx, {**common, "video": str(prev), "motion": s["motion"], "camera": s["camera"],
                                      "seconds": s["seconds"], "join": False, "details": {}, "sound": "model"})
        prev = Path(res["files"][0])
        clips.append(prev)
        items += res["items"]
        ctx.progress((k + 1) / (len(shots) + 1))
    work = ctx.app.paths.cache / "video" / f"long_{int(time.time())}"
    # each clip as long as its shot, the whole as long as asked (the card test made 12.2 s of a 10 s video)
    total = float(params.get("seconds") or sum(s["seconds"] for s in shots))
    lengths, left = [], total
    for s in shots:
        take = max(0.5, min(float(s["seconds"]), left)) if left > 0.25 else 0.0
        lengths.append(take)
        left -= take
    keep = [(c, ln) for c, ln in zip(clips, lengths) if ln > 0]
    joined = media.join_clips(ctx.app, [c for c, _ in keep], clips[-1].with_name(f"video_{int(time.time())}.mp4"), work,
                              lengths=[ln for _, ln in keep])
    still = media.poster(ctx.app, joined, joined.with_suffix(".jpg"))
    iid = ctx.app.library.add("result", ("Video: " + description)[:80], recipe={"shots": shots, "clips": [str(c) for c in clips],
                                                                              "asked": {k: v for k, v in params.items() if k != "poll"},
                                                                              "gemma_shots": gemma_said or {}, "note": note,
                                                                              "parts": stills + items},
                              files={"video": [str(joined)], "image": [str(still)]}, tags=["made", "video", "long"])
    timeline = None
    try:
        from .timeline import Timeline
        timeline = Timeline.from_clips(ctx.app, [str(c) for c in clips], name=description[:60]).data["id"]
    except PlainError as e:  # the timeline is a convenience; the joined video is the result
        ctx.app.log.write("timeline_skipped", code=e.code)
    ctx.progress(1.0)
    out = {"files": [str(joined)], "items": [iid] + items, "shots": shots, "timeline": timeline}
    if note:
        out["note"] = note
    return out


@register("video.smooth", "Smooth and upscale video", "Video", "heavy", "comfyui",
          "Makes motion smoother by adding in-between frames (a frame-interpolation model, offered as a download "
          "with your approval).", accepts=("video",), produces=("video",))
def _video_smooth(ctx, params):
    from .graphs import frame_smoothing
    src = params.get("video") or next((f for f in reversed(ctx.earlier_files())
                                       if Path(f).suffix.lower() in media.VIDEO_EXT), None)
    clip = media.resolve_file(ctx.app, src, ("video",))
    model = params.get("model") or ctx.app.settings.get("smoothing_model")
    if not model:
        raise PlainError("Smoother video needs a frame-interpolation model that isn't installed yet. "
                         "Models and updates can fetch one after you approve it.", "model_missing",
                         fix="models:frame_interpolation")
    own_fps = media.probe(ctx.app, clip).get("fps") or None
    graph = frame_smoothing(model, int(params.get("multiplier", 2)), own_fps)
    name = ctx.app.comfy.upload_file(clip, f"vyru_{clip.name}")
    graph["1"]["inputs"]["file"] = name
    got, recipe = run_comfy(ctx, graph, poll=params.get("poll", 2.0))
    videos = [Path(f) for f in got if Path(f).suffix.lower() in media.VIDEO_EXT]
    out = next((v for v in videos if "smooth" in v.name), videos[-1] if videos else None)
    if not out:
        raise PlainError("ComfyUI finished without a video file.", "no_video")
    before, after = media.probe(ctx.app, clip), media.probe(ctx.app, out)
    frames = lambda i: (i.get("fps") or 0) * (i.get("duration") or 0)   # noqa: E731
    if frames(before) and frames(after) < 1.5 * frames(before):
        raise PlainError("The smoothing came back without the in-between frames. Try again; if it happens again, "
                         "the smoothing model may need reinstalling in Models and updates.", "not_smoothed")
    iid = ctx.app.library.add("result", "Smoother: " + clip.stem, recipe={**recipe, "source": str(clip)},
                              files={"video": [str(out)]}, tags=["made", "video", "smooth"])
    return {"files": [str(out)], "items": [iid]}


@register("video.lipsync", "Talking clip (lip sync)", "Video", "heavy", "comfyui",
          "A character from one picture speaks a voice line, mouth in time with the words: with LTX-2.3 when it "
          "is installed, or with mouth shapes (Rhubarb hears the shapes, MOSS draws the mouth once per shape).",
          accepts=("image", "audio"), produces=("video",))
def _video_lipsync(ctx, params):
    src = params.get("image") or params.get("picture") or next(
        (f for f in reversed(ctx.earlier_files()) if Path(f).suffix.lower() in media.IMAGE_EXT), None)
    work = ctx.app.paths.cache / "lipsync" / f"in_{int(time.time() * 1000)}"
    work.mkdir(parents=True, exist_ok=True)
    if src and Path(str(src)).suffix.lower() in media.VIDEO_EXT and Path(str(src)).is_file():   # a clip: one frame of it
        src = str(media.poster(ctx.app, Path(str(src)), work / "frame.png", at=float(params.get("frame_at") or 0)))
    still = media.resolve_image(ctx.app, src)
    if params.get("audio"):
        audio = media.resolve_file(ctx.app, params["audio"], ("audio",))
        if params.get("audio_to") is not None:   # only the part of the voice that plays over this clip
            a, b = float(params.get("audio_from") or 0), float(params["audio_to"])
            if b - a < 0.3:
                raise PlainError("The voice and the clip hardly overlap. Move the voice under the clip first.", "no_overlap")
            part = work / "voice_part.wav"
            media.run_ffmpeg(ctx.app, ["-ss", f"{a:.3f}", "-to", f"{b:.3f}", "-i", str(audio), str(part)])
            audio = part
    elif str(params.get("line") or "").strip():
        voice = REGISTRY["audio.voice"].fn(ctx, {"text": params["line"], "voice": params.get("voice"), "per_line": False})
        audio = Path(voice["files"][0])
    else:
        raise PlainError("Give the voice line to speak (or a voice recording).", "no_audio")
    got = _talking_clip(ctx, params, still, audio)
    if params.get("timeline") and params.get("clip"):   # from the timeline: the talking clip goes where the picture was
        from .timeline import Timeline
        try:
            with Timeline.change(ctx.app, params["timeline"]) as t:   # the latest version: you may have edited meanwhile
                t.put_over(params["clip"], got["files"][0], float(params.get("at") or 0),
                           item=(got.get("items") or [None])[0])
            got["timeline"] = params["timeline"]
        except PlainError as e:
            ctx.app.log.write("lipsync_not_placed", why=str(e))
            got["note"] = "The talking clip is in the Library (the timeline changed, so it wasn't put on it)."
    return got


def _talking_clip(ctx, params, still: Path, audio: Path):
    from . import lipsync
    from .graphs import moss_edit_masked
    method = params.get("method") or "auto"
    if method in ("auto", "ltx") and ltx_ready(ctx.app):
        got = _lipsync_ltx(ctx, params, still, audio)
        motion = lipsync.mouth_motion(ctx.app, Path(got["files"][0]))
        got["mouth_motion"] = motion
        ctx.app.log.write("lipsync_mouth", method="ltx", moves=motion.get("moves"), mouth=motion.get("mouth"),
                          face=motion.get("face"))
        if method == "ltx" or motion.get("moves") is not False:
            return got
        # LTX-2.3 kept the mouth still: the mouth-shapes way instead (its clip stays in the Library)
        ctx.app.library.retag(got["items"][0], add=["review"], data={"checks": {
            "ok": False, "why": "The mouth hardly moves in this clip, so Vyru made it again with mouth shapes."}})
        method = "mouths"
        note = "LTX-2.3 moved the head but not the mouth, so Vyru used mouth shapes instead."
    else:
        note = None
    if method == "ltx":
        raise PlainError("LTX-2.3 lip sync isn't ready on this PC yet (its files or the GGUF nodes are missing).",
                         "no_ltx")
    work = ctx.app.paths.cache / "lipsync" / f"{int(time.time() * 1000)}"
    work.mkdir(parents=True, exist_ok=True)
    canvas, size = media.to_multiple(still, work / "still16.png", 1.0)
    from PIL import Image
    box = lipsync.find_mouth(ctx.app, Image.open(canvas).convert("RGB"))
    if not box:
        raise PlainError("Vyru couldn't find a mouth in that picture. Try a picture where the face is clearly "
                         "visible.", "no_mouth")
    mbox = lipsync.mouth_box(box, size)
    mask = media.mask_picture(size, [mbox], work / "mask.png", grow=4)
    cues = lipsync.mouth_cues(ctx.app, audio, str(params.get("line") or ""))
    shapes = [s for s in lipsync.shapes_used(cues) if s in lipsync.MOUTHS] or ["X"]
    mouths = {}
    graph = moss_edit_masked()
    for k, shape in enumerate(shapes):
        ctx.progress(k / (len(shapes) + 1))
        prompt = (f"Change only the mouth of the character: {lipsync.MOUTHS[shape]}. Keep the face, eyes, head, "
                  "drawing style, colours, light and everything else exactly the same.")
        got, _ = run_comfy(ctx, graph, prompt=prompt, negative=MOSS_EDIT_NEGATIVE, seed=41,
                           images=[str(canvas), str(mask)], poll=params.get("poll"))
        mouths[shape] = Path(got[0])
    folder = ctx.app.output_folder(ctx.job)
    out = lipsync.compose(canvas, mouths, mbox, cues, audio, folder / f"talking_{int(time.time())}.mp4", ctx.app)
    recipe = {"workflow": "lipsync_mouths", "shapes": shapes, "cues": len(cues), "mouth_box": list(mbox),
              "audio": str(audio)}
    iid = _keep_clip(ctx, out, recipe, None, "Talking clip: " + str(params.get("line") or "voice")[:60], params)
    ctx.progress(1.0)
    return {"files": [str(out)], "items": [iid], "method": "mouths", "shapes": shapes, **({"note": note} if note else {})}


def ltx_ready(app) -> bool:
    """LTX-2.3 lip sync can run: its graph is known, ComfyUI has its nodes and the model files are there."""
    from . import graphs
    if not hasattr(graphs, "ltx_lipsync"):
        return False
    nodes = app.comfy_nodes() or set()
    g = graphs.ltx_lipsync()
    if not {n["class_type"] for n in g.values()} <= nodes:
        return False
    from .clients.comfy import read_workflow
    return all(app.model_index.has(f) for f in read_workflow(g).models)


def _lipsync_ltx(ctx, params, still: Path, audio: Path):
    from . import graphs
    seconds = min(float(media.probe(ctx.app, audio).get("duration") or 5.0), float(params.get("max_seconds", 10)))
    graph = graphs.ltx_lipsync(seconds=seconds)
    # LTX's lip-sync advice: describe the speaking mouth and the mood, not motion or camera (those fight the voice)
    line = str(params.get("line") or "").strip()
    prompt = str(params.get("motion") or (
        "Close-up of the character from the picture speaking to the viewer, clearly talking: the mouth opens and closes "
        "with every word, lips and jaw forming each sound, teeth and tongue visible when the mouth is open, a warm, "
        "friendly expression. Same drawing style, colours and background as the picture."
        + (f' The character says: "{line[:300]}"' if line else "")))
    got, recipe = run_comfy(ctx, graph, prompt=prompt, images=[str(still)], audio=str(audio), poll=params.get("poll"))
    clip = Path(got[0])
    recipe.update({"workflow": "ltx_lipsync", "seconds": seconds})
    iid = _keep_clip(ctx, clip, recipe, None, "Talking clip: " + str(params.get("line") or "voice")[:60], params)
    return {"files": [str(clip)], "items": [iid], "method": "ltx"}
