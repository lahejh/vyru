"""Audio, timeline rendering and export blocks.

Voices: Chatterbox Multilingual (installed in python\\audio), a voice from the
library (your own sample of 10–30 seconds of clear speech) or the model's
default voice. Subtitles from speech: faster-whisper large-v3-turbo. Sound
effects: Stable Audio 3 small through ComfyUI. Music: files you add (no music
model, decided 21 Nov). Everything runs on this PC.
"""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from PIL import Image

from . import media
from .blocks import register, run_comfy
from .engine.watchdog import PlainError
from .graphs import sound_effect

NO_WINDOW = 0x08000000 if sys.platform == "win32" else 0
LANGUAGES = ("ar", "da", "de", "el", "en", "es", "fi", "fr", "he", "hi", "it", "ja", "ko", "ms", "nl", "no", "pl",
             "pt", "ru", "sv", "sw", "tr", "zh")


def audio_command(app) -> list[str]:
    """The audio environment's Python running audio_worker.py (tests swap in a stand-in)."""
    override = getattr(app, "audio_command", None)
    if override:
        return list(override)
    py = app.settings.get("audio_python") or str(app.paths.python / "audio" / (
        "Scripts/python.exe" if sys.platform == "win32" else "bin/python"))
    if not Path(py).is_file():
        raise PlainError("Vyru's audio environment isn't installed yet (python\\audio).", "no_audio_env")
    return [py, str(Path(__file__).with_name("audio_worker.py"))]


def run_worker(ctx, job: dict, timeout: float = 3600) -> dict:
    ctx.safe_point()
    ctx.acquire_gpu("audio")   # ComfyUI and Gemma give the card up first
    with tempfile.TemporaryDirectory(prefix="vyru-audio-") as tmp:
        job_file, result_file = Path(tmp) / "job.json", Path(tmp) / "result.json"
        job_file.write_text(json.dumps({**job, "result_file": str(result_file)}), encoding="utf-8")
        t0 = time.time()
        proc = subprocess.run([*audio_command(ctx.app), str(job_file)], capture_output=True, text=True,
                              timeout=timeout, creationflags=NO_WINDOW)
        ctx.progress(None)
        if not result_file.exists():
            raise PlainError("The audio helper stopped without an answer.", "audio_failed", fix=proc.stderr[-600:])
        result = json.loads(result_file.read_text(encoding="utf-8"))
    ctx.app.log.write("audio_" + job["task"], ok=result.get("ok"), secs=round(time.time() - t0, 1))
    if not result.get("ok"):
        raise PlainError("The audio helper couldn't finish: " + str(result.get("error", ""))[:200], "audio_failed",
                         fix=result.get("trace", ""))
    return result


def _voice_item(app, ref) -> dict | None:
    """A voice item, or a character's linked voice."""
    if not ref:
        return None
    item = app.library.get(str(ref))
    if item and item["kind"] == "character" and item["data"].get("voice"):
        item = app.library.get(item["data"]["voice"])
    return item if item and item["kind"] == "voice" else None


def _keep_audio(ctx, path: Path, name: str, recipe: dict, tags: list[str]) -> str:
    iid = ctx.app.library.add("result", name[:80], recipe=recipe, files={"audio": [str(path)]}, tags=["made", "audio"] + tags)
    if ctx.job.get("project_id"):
        ctx.app.library.use(iid, ctx.job["project_id"])
    return iid


@register("audio.voice", "Character voice", "Audio", "standard", "audio",
          "Speaks lines in a voice from the library (or a character's voice) with Chatterbox, on this PC. Each "
          "line becomes its own clip, ready for the timeline.", accepts=("text", "item"), produces=("audio",))
def _audio_voice(ctx, params):
    text = str(params.get("text") or params.get("lines") or "").strip()
    if not text:
        raise PlainError("Write the lines to speak first.", "no_text")
    item = _voice_item(ctx.app, params.get("voice"))
    sample = (item or {}).get("files", {}).get("sample", [""])[0] if item else ""
    language = params.get("language") or (item or {}).get("data", {}).get("language") or ctx.app.settings.get("voice_language")
    if language not in LANGUAGES:
        language = "en"
    model_dir = ctx.app.paths.models / "voices" / "chatterbox"
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()] if params.get("per_line", True) else [text]
    folder = ctx.app.output_folder(ctx.job)
    folder.mkdir(parents=True, exist_ok=True)
    files, items, checks = [], [], []
    # every line in one go, the voice model loaded once, and every line spoken (it stopped silently after 50 and
    # loaded the model again for each line: code review, 24 Nov 2026); the helper still closes afterwards, so the
    # card is free again
    stamp = int(time.time())
    outs = [str(folder / f"voice_{stamp}_{k + 1:03d}.wav") for k in range(len(lines))]
    batch = run_worker(ctx, {"task": "voice_lines", "lines": [{"text": ln, "out": o} for ln, o in zip(lines, outs)],
                             "language": language, "sample": sample, "model_dir": str(model_dir),
                             "exaggeration": params.get("exaggeration", 0.5),
                             "check_model_dir": str(ctx.app.paths.models / "speech" / "whisper-large-v3-turbo")},
                       timeout=600 + 120 * len(lines))
    speed = float(params.get("speed") or 1.0)
    if abs(speed - 1.0) > 0.02:   # the Speed slider in Videos' Speech panel: faster or slower, same voice
        from .media import run_ffmpeg
        for res in batch["results"]:
            src = Path(res["file"])
            tmp = src.with_name(src.stem + "_speed.wav")
            run_ffmpeg(ctx.app, ["-y", "-i", str(src), "-filter:a", f"atempo={max(0.5, min(2.0, speed)):.2f}", str(tmp)], timeout=120)
            tmp.replace(src)
            if res.get("seconds"):
                res["seconds"] = res["seconds"] / speed
    for k, (line, res) in enumerate(zip(lines, batch["results"])):
        files.append(res["file"])
        heard = res.get("checks") or []
        poor = [h for h in heard if h.get("match", 1) < 0.85]
        items.append(_keep_audio(ctx, Path(res["file"]), f"{(item or {}).get('name', 'Voice')}: {line[:50]}",
                                 {"asked": {"text": line, "voice": params.get("voice"), "language": language},
                                  "seconds": res.get("seconds"), "listened": heard},
                                 ["voice"] + (["review"] if poor else [])))
        checks += heard
        ctx.progress((k + 1) / len(lines))
    return {"files": files, "items": items, "speech_checks": checks}


@register("audio.effects", "Sound effects", "Audio", "standard", "comfyui",
          "A sound effect from a description (Stable Audio 3 small, through ComfyUI).", accepts=("text",),
          produces=("audio",))
def _audio_effects(ctx, params):
    text = str(params.get("description") or params.get("prompt") or "").strip()
    sounds = [ln.strip(" -•") for ln in text.splitlines() if ln.strip(" -•")]   # one sound per line
    if not sounds:
        raise PlainError("Describe the sound.", "no_text")
    seconds = max(1.0, min(float(params.get("seconds") or 4), 30.0))
    files, items = [], []
    for k, what in enumerate(sounds[:20]):
        ctx.safe_point()
        got, recipe = run_comfy(ctx, sound_effect(seconds), prompt=what, negative=params.get("negative", "music, speech, voice"),
                                poll=params.get("poll"))
        sound = next((Path(f) for f in got if Path(f).suffix.lower() in media.AUDIO_EXT), None)
        if not sound:
            raise PlainError("ComfyUI finished without a sound file.", "no_audio")
        items.append(_keep_audio(ctx, sound, "Sound: " + what[:60], {**recipe, "asked": {"description": what, "seconds": seconds}},
                                 ["effects"]))
        files.append(str(sound))
        ctx.progress((k + 1) / len(sounds))
    return {"files": files, "items": items}


@register("audio.transcribe", "Subtitles from voice", "Audio", "light", "audio",
          "Writes subtitles from speech (faster-whisper, on this PC) and can put them on a timeline.",
          accepts=("audio", "video"), produces=("text",))
def _audio_transcribe(ctx, params):
    src = media.resolve_file(ctx.app, params.get("audio") or params.get("video") or (ctx.earlier_files() or [""])[-1],
                             ("audio", "video"))
    work = ctx.app.paths.cache / "audio" / f"{int(time.time() * 1000)}"
    work.mkdir(parents=True, exist_ok=True)
    wav = work / "speech.wav"
    media.run_ffmpeg(ctx.app, ["-i", str(src), "-vn", "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le", str(wav)])
    res = run_worker(ctx, {"task": "transcribe", "audio": str(wav), "language": params.get("language", ""),
                           "model_dir": str(ctx.app.paths.models / "speech" / "whisper-large-v3-turbo")})
    segments = res["segments"]
    from .timeline import Timeline, _srt_time
    srt = "\n".join(f"{k}\n{_srt_time(s['start'])} --> {_srt_time(s['end'])}\n{s['text']}\n"
                    for k, s in enumerate(segments, 1))
    out = ctx.app.output_folder(ctx.job) / f"{src.stem}.srt"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(srt, encoding="utf-8")
    if params.get("timeline"):
        with Timeline.change(ctx.app, params["timeline"]) as t:
            t.subtitles_from_segments(segments, float(params.get("offset", 0)))
    return {"files": [str(out)], "segments": len(segments), "language": res.get("language")}


@register("voice.from_sample", "New voice from a sample", "Audio", "light", None,
          "Saves a voice to the library from 10–30 seconds of clear speech you add (yours or made-up); every "
          "voice line can then speak in it.", accepts=("audio",), produces=("item",))
def _voice_from_sample(ctx, params):
    src = media.resolve_file(ctx.app, params.get("sample"), ("audio", "file"))
    vid = ctx.app.library.add("voice", str(params.get("name") or "New voice")[:60],
                              data={"language": params.get("language") or ctx.app.settings.get("voice_language"),
                                    "notes": str(params.get("notes") or "")}, tags=["voice"])
    folder = ctx.app.paths.library / "voices" / vid
    folder.mkdir(parents=True, exist_ok=True)
    sample = folder / "sample.wav"
    media.run_ffmpeg(ctx.app, ["-i", str(src), "-t", "30", "-ac", "1", "-ar", "24000", str(sample)])
    seconds = media.probe(ctx.app, sample)["duration"]
    ctx.app.library.set_files(vid, "sample", [str(sample)])
    ctx.app.library.update(vid, data={"sample_seconds": round(seconds, 1)})
    if params.get("character"):
        ctx.app.library.update(str(params["character"]), data={"voice": vid})
    notes = [] if seconds >= 8 else ["The sample is short; 10–30 seconds of clear speech copies a voice better."]
    return {"items": [vid], "voice": vid, "notes": notes, "files": [str(sample)]}


# ------------------------------------------------------------------ timeline and export

@register("timeline.render", "Timeline render", "Timeline", "heavy", None,
          "The final render of a timeline with ffmpeg in a platform size (landscape, vertical or square), with "
          "an .srt subtitle file beside it.", accepts=("timeline",), produces=("video",))
def _timeline_render(ctx, params):
    from .timeline import Timeline
    t = Timeline.load(ctx.app, params.get("timeline"))
    preset = params.get("preset") or t.data.get("shape", "landscape")
    folder = ctx.app.output_folder(ctx.job)
    folder.mkdir(parents=True, exist_ok=True)
    name = str(params.get("name") or f"{t.data['name']} ({preset})")
    safe = "".join(ch for ch in name if ch.isalnum() or ch in " -_,()")[:60].strip() or "video"
    out = folder / f"{safe}.mp4"
    n = 2
    while out.exists():
        out = folder / f"{safe} ({n}).mp4"
        n += 1
    ctx.safe_point()
    t.render(out, preset=preset, burn_subtitles=params.get("burn_subtitles", True))
    files = [str(out)]
    if t.track("subtitles")["clips"] and params.get("srt", True):
        srt = out.with_suffix(".srt")
        srt.write_text(t.srt(), encoding="utf-8")
        files.append(str(srt))
    still = media.poster(ctx.app, out, out.with_suffix(".jpg"), at=min(1.0, t.duration() / 2))
    iid = ctx.app.library.add("result", name, recipe={"timeline": t.data["id"], "preset": preset},
                              files={"video": [str(out)], "image": [str(still)]}, tags=["made", "video", "timeline"])
    with Timeline.change(ctx.app, params.get("timeline")) as t:   # the latest version: you may have edited meanwhile
        t.data.setdefault("exports", {})[preset] = iid   # saving this shape again asks: replace it, or keep both
        t.save()
    ctx.progress(1.0)
    return {"files": files, "items": [iid]}


@register("timeline.preview", "Timeline preview", "Timeline", "light", None,
          "A quick low-resolution render of the timeline to watch while editing.", accepts=("timeline",),
          produces=("video",))
def _timeline_preview(ctx, params):
    from .timeline import Timeline
    t = Timeline.load(ctx.app, params.get("timeline"))
    out = Timeline.folder(ctx.app) / f"{t.data['id']}_preview.mp4"
    t.render(out, preview=True)
    return {"files": [str(out)], "timeline": t.data["id"]}


@register("export.video_preset", "Platform video", "Export", "standard", None,
          "Fits a video to a platform size: vertical 1080×1920 or landscape 1920×1080 (or square), with black "
          "bars, or filled and cropped evenly if you choose.", accepts=("video",), produces=("file",))
def _export_video_preset(ctx, params):
    from .timeline import PRESETS
    src = media.resolve_file(ctx.app, params.get("video") or (ctx.earlier_files() or [""])[-1], ("video",))
    preset = params.get("preset") or "vertical"
    if preset not in ("vertical", "landscape", "square"):
        raise PlainError("Pick vertical, landscape or square.", "bad_preset")
    w, h = PRESETS[preset]
    out = ctx.app.output_folder(ctx.job) / f"{src.stem}_{preset}.mp4"
    out.parent.mkdir(parents=True, exist_ok=True)
    fit = "fill" if params.get("fit") == "fill" else "bars"
    media.normalise_clip(ctx.app, src, out, w, h, fps=int(params.get("fps", 30)), fit=fit)
    iid = ctx.app.library.add("result", f"{src.stem} ({preset})", recipe={"source": str(src), "preset": preset},
                              files={"video": [str(out)]}, tags=["made", "video", "export"])
    return {"files": [str(out)], "items": [iid]}


def chapter_pictures(ctx, params) -> list[str]:
    """The chosen picture of every panel of a chapter of the open project, in order."""
    from .story.blocks import _chapter, project_folder, story_for
    store, folder = story_for(ctx, params), project_folder(ctx, params)
    sb = store.storyboard(_chapter(params)) or {}
    out = []
    for p in sb.get("panels", []):
        if p.get("versions"):
            out.append(str(folder / p["versions"][p.get("chosen", 0)]["file"]))
    if not out:
        raise PlainError("That chapter has no drawn panels yet.", "no_panels")
    return out


def _pictures(ctx, params) -> list[Path]:
    srcs = params.get("images") or params.get("pictures") or (
        chapter_pictures(ctx, params) if params.get("chapter") else None) or ctx.earlier_files()
    if isinstance(srcs, str):
        srcs = [s for s in srcs.split("|") if s]
    out = []
    for s in srcs or []:
        try:
            p = media.resolve_image(ctx.app, s)
        except PlainError:
            continue
        if p.suffix.lower() in media.IMAGE_EXT:
            out.append(p)
    if not out:
        raise PlainError("There are no pictures to put together yet.", "no_pictures")
    return out


LAYOUTS = {"strip4": (1, 4), "grid4": (2, 2), "grid6": (2, 3), "row3": (3, 1), "single": (1, 1)}


@register("comic.page", "Comic page", "Comics", "light", None,
          "Puts panels together on a page: a four-panel strip, a 2×2 or 2×3 grid, or one illustration, with "
          "white gutters, at print size (A4 at 300 dpi).", accepts=("image",), produces=("image",))
def _comic_page(ctx, params):
    pics = _pictures(ctx, params)
    layout = params.get("layout") or ("strip4" if len(pics) == 4 else "grid6" if len(pics) > 4 else "single")
    cols, rows = LAYOUTS.get(layout, LAYOUTS["grid4"])
    page_w, page_h = (2480, 3508) if params.get("paper", "a4") == "a4" else (2550, 3300)
    margin, gutter = 120, 40
    cell_w = (page_w - 2 * margin - (cols - 1) * gutter) // cols
    cell_h = (page_h - 2 * margin - (rows - 1) * gutter) // rows
    page = Image.new("RGB", (page_w, page_h), "white")
    for k, p in enumerate(pics[:cols * rows]):
        with Image.open(p) as im:
            im = im.convert("RGB")
            scale = min(cell_w / im.width, cell_h / im.height)
            im = im.resize((max(1, int(im.width * scale)), max(1, int(im.height * scale))), Image.LANCZOS)
            x = margin + (k % cols) * (cell_w + gutter) + (cell_w - im.width) // 2
            y = margin + (k // cols) * (cell_h + gutter) + (cell_h - im.height) // 2
            page.paste(im, (x, y))
    out = ctx.app.output_folder(ctx.job) / f"page_{int(time.time())}.png"
    out.parent.mkdir(parents=True, exist_ok=True)
    page.save(out, dpi=(300, 300))
    iid = ctx.app.library.add("result", f"Comic page ({layout})", recipe={"layout": layout, "panels": [str(p) for p in pics]},
                              files={"image": [str(out)]}, tags=["made", "comic", "page"])
    return {"files": [str(out)], "items": [iid]}


@register("export.pdf", "Print PDF", "Export", "light", None,
          "Pages or pictures as one print-ready PDF (A4 at 300 dpi, each page fitted with a margin).",
          accepts=("image",), produces=("file",))
def _export_pdf(ctx, params):
    pics = _pictures(ctx, params)
    pages = []
    for p in pics:
        with Image.open(p) as im:
            im = im.convert("RGB")
            page = Image.new("RGB", (2480, 3508), "white")
            scale = min(2240 / im.width, 3268 / im.height)
            im = im.resize((max(1, int(im.width * scale)), max(1, int(im.height * scale))), Image.LANCZOS)
            page.paste(im, ((2480 - im.width) // 2, (3508 - im.height) // 2))
            pages.append(page)
    out = ctx.app.output_folder(ctx.job) / f"{params.get('name', 'print')}_{int(time.time())}.pdf"
    out.parent.mkdir(parents=True, exist_ok=True)
    pages[0].save(out, "PDF", resolution=300, save_all=True, append_images=pages[1:])
    iid = ctx.app.library.add("result", f"Print PDF ({len(pages)} pages)", recipe={"pages": [str(p) for p in pics]},
                              files={"file": [str(out)]}, tags=["made", "export", "pdf"])
    return {"files": [str(out)], "items": [iid]}
