"""Video with MiniMax H3 (installed; image to video with sound, slow on 12 GB).

- Animate: a still becomes a clip of a few seconds.
- Carry on: a new clip starts from where the last one stops. The last frame is
  first brought back to the original reference (MOSS image edit with the
  reference sheet or original picture), so faces don't drift clip after clip.
- Long video: Gemma splits what you describe into short shots; each shot is a
  new still or a carry-on; the clips are joined and also placed on a timeline.
- Every clip gets the face check: frames spread over the clip are compared with
  the original reference; a clip that drifts is made again (once by default).
"""
from __future__ import annotations

import json
import time
from pathlib import Path

from . import media
from .blocks import REGISTRY, register, run_comfy
from .engine.watchdog import PlainError
from .graphs import MOSS_EDIT_NEGATIVE, minimax_i2v, moss_edit

QUALITY = {"draft": 0.25, "normal": 0.4, "high": 0.6}   # megapixels; 0.4 is ComfyUI's example on this model
MAX_SECONDS = 10


def _seconds(v) -> float:
    try:
        s = float(str(v).split()[0])
    except (ValueError, IndexError):
        s = 5.0
    return max(2.0, min(s, MAX_SECONDS))


def _size(src: Path, quality: str, shape: str | None = None) -> tuple[int, int]:
    w, h = media.image_size(src)
    if shape == "vertical":
        w, h = 9, 16
    elif shape == "landscape":
        w, h = 16, 9
    return media.fit_size(w, h, QUALITY.get(quality, 0.4), 32)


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


def check_clip(ctx, clip: Path, refs: list[dict], style: str | None, start: Path | None = None) -> dict:
    """Frames over the clip against the reference: faces must match it, and nobody new may appear who
    isn't in the starting picture. The clip passes when most frames are fine."""
    from .checks import Request
    work = ctx.app.paths.cache / "frames" / clip.stem
    frames = media.sample_frames(ctx.app, clip, work, n=5)
    people = _people_in(ctx, start, style) if start else None
    req = Request(subject="", style=style, characters=refs, people=people,
                  checks=["character_match", "blur"] + (["count"] if people is not None else []))
    reports = [ctx.app.check(str(f), req) for f in frames]
    judged = [r for r in reports if any(x["check"] in ("character_match", "count") and x["ok"] is not None
                                        for x in r["results"])]
    bad = [r for r in judged if not r["ok"]]
    ok = not judged or len(bad) * 2 < len(judged)
    scores = [x.get("score") for r in judged for x in r["results"] if x["check"] == "character_match"]
    extra = sum(1 for r in reports for x in r["results"] if x["check"] == "count" and x["ok"] is False)
    why = []
    if not ok:
        why.append(f"Faces drift from the reference, or someone appears who isn't in the picture, in {len(bad)} of "
                   f"{len(judged)} checked frames" + (f" ({extra} with extra people)" if extra else ""))
    return {"ok": ok, "frames": len(frames), "judged": len(judged), "drifting": len(bad), "scores": scores,
            "extra_people_frames": extra, "why": why}


def _animate(ctx, params, first: Path, prompt: str, last: Path | None = None,
             people_from: Path | None = None, own_start: bool = False) -> tuple[Path, dict, dict | None]:
    seconds = _seconds(params.get("seconds", 5))
    w, h = _size(first, params.get("quality", "normal"), params.get("shape"))
    graph = minimax_i2v(seconds, w, h, turbo=params.get("turbo", True), last_frame=bool(last))
    refs, _ = _anchor_refs(ctx, params, first)
    if own_start:
        # a clip from a still is compared with the still too: the still was checked against the sheet when it
        # was drawn, and here what matters is that the face doesn't drift (a real check: an older woman's wide
        # smile measured as "drifting" from her sheet while staying the same person as in the still)
        refs = [{**r, "references": list(r["references"]) + ([str(first)] if str(first) not in r["references"] else [])}
                for r in refs]
    redraws = int(params.get("redraws", ctx.app.settings.get("video_redraws")))
    tries, best = [], None
    for attempt in range(1 + max(0, redraws)):
        if attempt:
            ctx.safe_point()
        got, recipe = run_comfy(ctx, graph, prompt=prompt, seed=params.get("seed") if attempt == 0 else None,
                                images=[str(first)] + ([str(last)] if last else []), poll=params.get("poll", 2.0),
                                timeout=params.get("timeout", 3 * 3600))
        clip = next((Path(f) for f in got if Path(f).suffix.lower() in media.VIDEO_EXT), None)
        if not clip:
            raise PlainError("ComfyUI finished without a video file.", "no_video")
        report = (check_clip(ctx, clip, refs, params.get("style"), people_from or first)
                  if params.get("checks") != [] else None)
        tries.append((clip, recipe, report))
        ctx.app.log.write("video_check", job=ctx.job["id"], attempt=attempt + 1,
                          ok=(report or {}).get("ok", True), drifting=(report or {}).get("drifting", 0))
        if not report or report["ok"]:
            break
    keep = next((i for i, t in enumerate(tries) if not t[2] or t[2]["ok"]), None)
    if keep is None:
        keep = min(range(len(tries)), key=lambda i: tries[i][2]["drifting"])
    for i, t in enumerate(tries):
        if i != keep:
            t[0].unlink(missing_ok=True)
    clip, recipe, report = tries[keep]
    recipe.update({"workflow": "minimax_i2v", "seconds": seconds, "width": w, "height": h, "motion": prompt,
                   "first_frame": str(first), "tries": len(tries)})
    return clip, recipe, report


def _keep_clip(ctx, clip: Path, recipe: dict, report: dict | None, name: str, params: dict) -> str:
    still = media.poster(ctx.app, clip, clip.with_suffix(".jpg"), at=0.0)
    recipe["asked"] = {k: v for k, v in params.items() if k != "poll"}
    tags = ["made", "video"] + (["review"] if report and not report["ok"] else [])
    data = {"checks": {"ok": report["ok"], "why": report["why"], "tries": recipe.get("tries", 1),
                       "scores": report["scores"]}} if report else None
    iid = ctx.app.library.add("result", name[:80], recipe=recipe, files={"video": [str(clip)], "image": [str(still)]},
                              tags=tags, data=data)
    if ctx.job.get("project_id"):
        ctx.app.library.use(iid, ctx.job["project_id"])
    return iid


def motion_prompt(motion: str, camera: str = "", people: bool = False) -> str:
    m = motion.strip().rstrip(".")
    words = {"zoom_in": "The camera slowly pushes in.", "zoom_out": "The camera slowly pulls back.",
             "pan_left": "The camera pans slowly to the left.", "pan_right": "The camera pans slowly to the right.",
             "orbit": "The camera slowly orbits around the subject.", "still": "The camera stays still."}
    keep = (" Natural, smooth movement; everyone keeps the same face, hair and clothes throughout." if people else
            " Natural, smooth movement in the same style as the picture. No people appear.")
    return (f"{m}. " if m else "") + words.get(camera, "") + keep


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
                       poll=poll)
    return Path(got[0])


@register("video.extend", "Carry on a video", "Video", "heavy", "comfyui",
          "Starts a new clip from the end of a video. The last frame is first brought back to the original "
          "reference (photo or sheet), so faces stay the same over many clips; the clips can be joined.",
          accepts=("video",), produces=("video",))
def _video_extend(ctx, params):
    src = params.get("video") or next((f for f in reversed(ctx.earlier_files())
                                       if Path(f).suffix.lower() in media.VIDEO_EXT), None)
    prev = media.resolve_file(ctx.app, src, ("video",))
    work = ctx.app.paths.cache / "video" / f"{int(time.time() * 1000)}"
    work.mkdir(parents=True, exist_ok=True)
    end = original = media.last_frame(ctx.app, prev, work / "last.png")
    params = {**params, "style": _style_of(ctx, params)}
    style = params.get("style")
    refs, anchors = _anchor_refs(ctx, {**params, "anchor": params.get("anchor")}, end)
    before = _people_in(ctx, original, style)
    # Re-anchoring brings faces back; a reference with nobody in it has no faces to bring back, and asking
    # the editor for "the person" there would invent one.
    faces_in_anchor = bool(params.get("characters")) or bool(params.get("anchor") and
                                                            _people_in(ctx, Path(anchors[0]), style))
    if faces_in_anchor and anchors:
        fixed = reanchor(ctx, end, anchors, style, params.get("poll"))
        after = _people_in(ctx, fixed, style)
        if before is not None and after is not None and after > before:
            ctx.app.log.write("reanchor_skipped", job=ctx.job["id"], before=before, after=after)
        elif _reanchor_worse(ctx, original, fixed, refs, style):
            # a real check: the re-anchored frame of an old fisherman came back as a young woman
            ctx.app.log.write("reanchor_skipped", job=ctx.job["id"], less_alike=True)
        else:
            end = fixed
    people = bool(params.get("characters")) or bool(before)
    prompt = motion_prompt(str(params.get("motion") or "The scene carries on naturally"), params.get("camera", ""), people)
    clip, recipe, report = _animate(ctx, params, end, prompt, people_from=original)
    recipe["carried_on_from"] = str(prev)
    if params.get("anchor"):
        recipe["anchor"] = str(media.resolve_image(ctx.app, params["anchor"]))   # the next carry-on keeps the same anchor
    files = [str(clip)]
    if params.get("join", True):
        joined = media.join_clips(ctx.app, [prev, clip], clip.with_name(f"joined_{clip.stem}.mp4"), work / "join")
        files.append(str(joined))
    iid = _keep_clip(ctx, clip, recipe, report, "Carried on: " + str(params.get("motion") or "")[:50], params)
    items = [iid]
    if len(files) > 1:
        items.append(ctx.app.library.add("result", "Joined video", recipe={"clips": [str(prev), str(clip)]},
                                         files={"video": [files[1]]}, tags=["made", "video", "joined"]))
    ctx.progress(1.0)
    return {"files": files, "items": items, "checks": [report] if report else []}


SHOTS_SCHEMA = {"type": "object", "properties": {"shots": {"type": "array", "items": {"type": "object", "properties": {
    "start": {"type": "string", "enum": ["new", "continue"]}, "scene": {"type": "string"},
    "motion": {"type": "string"}, "camera": {"type": "string"}, "seconds": {"type": "number"}},
    "required": ["start", "motion", "seconds"]}}}, "required": ["shots"]}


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


@register("video.long", "Long video from shots", "Video", "heavy", "comfyui",
          "Gemma splits what you describe into short shots; each starts from a new still (drawn with your "
          "characters' sheets) or carries on from the shot before, anchored to the original look. The clips are "
          "joined and placed on a timeline. A minute or two is a realistic start on 12 GB.",
          accepts=("text", "item"), produces=("video",))
def _video_long(ctx, params):
    from .story.writer import Gemma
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
    raw = Gemma(ctx).json([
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
            "Only what the idea says; no new characters. Answer in JSON.")},
        {"role": "user", "content": json.dumps({"idea": description, "total_seconds": total})}],
        SHOTS_SCHEMA, temperature=0.4)
    shots = plan_shots(raw, total)
    ctx.app.log.write("video_shots", shots=len(shots), seconds=round(sum(s["seconds"] for s in shots)))
    clips, prev, items = [], None, []
    first_image = params.get("image")
    for k, s in enumerate(shots):
        ctx.safe_point()
        common = {k2: params[k2] for k2 in ("characters", "style", "quality", "shape", "turbo", "poll", "checks", "anchor")
                  if k2 in params}
        if s["start"] == "new" or prev is None:
            if k == 0 and first_image:
                still = str(media.resolve_image(ctx.app, first_image))
            else:
                drawn = REGISTRY["image.draw"].run(ctx, {"prompt": s["scene"], "style": params.get("style", "realistic"),
                                                         "shape": "landscape" if params.get("shape") != "vertical" else "portrait",
                                                         "characters": params.get("characters"), "poll": params.get("poll")})
                still = drawn["files"][0]
            res = _video_animate(ctx, {**common, "image": still, "motion": s["motion"], "camera": s["camera"],
                                       "seconds": s["seconds"]})
        else:
            res = _video_extend(ctx, {**common, "video": str(prev), "motion": s["motion"], "camera": s["camera"],
                                      "seconds": s["seconds"], "join": False})
        prev = Path(res["files"][0])
        clips.append(prev)
        items += res["items"]
        ctx.progress((k + 1) / (len(shots) + 1))
    work = ctx.app.paths.cache / "video" / f"long_{int(time.time())}"
    joined = media.join_clips(ctx.app, clips, clips[-1].with_name(f"video_{int(time.time())}.mp4"), work)
    still = media.poster(ctx.app, joined, joined.with_suffix(".jpg"))
    iid = ctx.app.library.add("result", ("Video: " + description)[:80], recipe={"shots": shots, "clips": [str(c) for c in clips],
                                                                              "asked": {k: v for k, v in params.items() if k != "poll"}},
                              files={"video": [str(joined)], "image": [str(still)]}, tags=["made", "video", "long"])
    timeline = None
    try:
        from .timeline import Timeline
        timeline = Timeline.from_clips(ctx.app, [str(c) for c in clips], name=description[:60]).data["id"]
    except PlainError as e:  # the timeline is a convenience; the joined video is the result
        ctx.app.log.write("timeline_skipped", code=e.code)
    ctx.progress(1.0)
    return {"files": [str(joined)], "items": [iid] + items, "shots": shots, "timeline": timeline}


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
    graph = frame_smoothing(model, int(params.get("multiplier", 2)))
    name = ctx.app.comfy.upload_image(clip.read_bytes(), f"vyru_{clip.name}")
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
            Timeline.load(ctx.app, params["timeline"]).put_over(params["clip"], got["files"][0], float(params.get("at") or 0),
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
