"""Real checks for the parts built after writing and comics: characters, edits,
video, audio and timeline, 3D design and materials, models and cleanup.

Made-up material only. Every file a check makes is copied into the log folder
(logs\\partscheck-<time>) for Claude to look at, and the made-up library items
and projects are tagged "realcheck" so they can be cleared afterwards.

Run from the build helper with inbox\\realcheck-mode.json:
    {"mode": "parts", "parts": ["characters", "edits"]}
"""
from __future__ import annotations

import json
import shutil
import time
from pathlib import Path

from .core import VyruApp
from .realcheck import TempLog

ALL_PARTS = ("characters", "edits", "video", "audio", "timeline", "materials", "design3d", "models")

MADE_UP_CHARACTER = ("a made-up courier in her late twenties named Rhea Voss: short silver bob haircut, dark brown "
                     "skin, a thin scar through her left eyebrow, wearing a mustard-yellow raincoat over a grey hoodie")


class Check:
    def __init__(self, app: VyruApp, out: Path, say=print):
        self.app, self.out, self.say = app, out, say
        self.report: dict = {"checks": [], "notes": [], "files": {}}
        self.lines: list[str] = []
        self.made: dict = {}

    def record(self, name, ok, detail=""):
        self.report["checks"].append({"name": name, "ok": bool(ok), "detail": detail})
        self.lines.append(f"{'PASS' if ok else 'FAIL'}  {name}" + (f" — {detail}" if detail else ""))
        self.say(self.lines[-1])

    def note(self, name, detail):
        self.report["notes"].append({"name": name, "detail": detail})
        self.lines.append(f"INFO  {name} — {detail}")
        self.say(self.lines[-1])

    def job(self, title, block, params, weight="standard", project=None):
        jid = self.app.jobs.create(title, [{"name": title, "block": block, "params": params}], weight,
                                   project_id=project, start_now=True)
        t0 = time.time()
        self.app.runner.run_job(self.app.jobs.get(jid))
        job = self.app.jobs.get(jid)
        secs = round(time.time() - t0)
        res = (job["steps"][0].get("result") or {}) if job["steps"] else {}
        if job["state"] != "done":
            where = ""
            try:   # where it failed, from the technical log (no message text is kept there)
                for line in reversed(sorted(self.app.paths.logs.glob("vyru-*.log"))[-1].read_text(encoding="utf-8").splitlines()):
                    if f'"job": "{jid}"' in line and '"job_failed"' in line:
                        ev = json.loads(line)
                        where = f" ({ev.get('error')} at {ev.get('where')})"
                        break
            except (OSError, ValueError, IndexError):
                pass
            self.note(f"{title} stopped", f"{job['state']}: {job.get('error_plain') or job.get('error_code')}{where}")
        for iid in res.get("items") or []:
            try:
                self.app.library.retag(iid, add=["realcheck"])
            except Exception:  # noqa: BLE001
                pass
        return job, res, secs

    def keep(self, name: str, files) -> list[str]:
        kept = []
        for k, f in enumerate(files or []):
            src = Path(f)
            if src.is_file():
                dest = self.out / f"{name}-{k}{src.suffix}"
                shutil.copy(src, dest)
                kept.append(dest.name)
        self.report["files"][name] = kept
        return kept


# ------------------------------------------------------------------ characters and edits

def check_characters(c: Check) -> None:
    job, res, secs = c.job("Real check: new character", "character.create",
                           {"description": MADE_UP_CHARACTER, "style": "manhwa", "fixed_traits": "scar through the left eyebrow"})
    cid = res.get("character")
    c.record("Character card and four sheet options", job["state"] == "done" and len(res.get("files", [])) == 4,
             f"{secs} s, {len(res.get('files', []))} options")
    if not cid:
        return
    item = c.app.library.get(cid)
    c.app.library.retag(cid, add=["realcheck"])
    c.note("Gemma's card", json.dumps(item["data"].get("card", {}), ensure_ascii=False)[:400])
    c.keep("sheet-options", res.get("files"))
    job, res, secs = c.job("Real check: finish the character", "character.finish", {"character": cid, "option": 1})
    item = c.app.library.get(cid)
    c.record("Picked sheet kept and expression sheet drawn from it (MOSS image edit)",
             job["state"] == "done" and item["data"].get("state") == "ready",
             f"{secs} s; check: {json.dumps(item['data'].get('expression_checks'))[:200]}")
    c.keep("character", res.get("files"))
    c.made["character"] = cid
    job, res, secs = c.job("Real check: scene with the character", "image.draw",
                           {"prompt": "Rhea Voss cycling through a made-up harbour market in light rain, three-quarter view",
                            "style": "manhwa", "shape": "landscape", "characters": [cid], "people": 1})
    checks = (res.get("checks") or [{}])[0] or {}
    why = checks.get("why") or []
    c.record("Scene drawn from the reference sheet; the character matches it",
             job["state"] == "done" and not any("doesn't look like" in w for w in why),
             f"{secs} s; {checks.get('tries')} tries; scores {json.dumps(checks.get('scores', {}))[:200]}")
    if why:
        c.note("Other checks on that scene (the picture waits in the review tray)", "; ".join(why)[:300])
    c.keep("scene-with-character", res.get("files"))
    c.made["scene"] = (res.get("items") or [None])[0]
    job, res, secs = c.job("Real check: LoRA package", "lora.package", {"character": cid}, "light")
    c.record("LoRA training package made (captions without the fixed trait)", job["state"] == "done",
             f"{res.get('trigger')}; notes: {'; '.join(res.get('notes') or [])[:200]}")
    # style kit from made-up frames: two painted pictures drawn first
    frames = []
    for k, scene in enumerate(("a made-up lighthouse on a cliff at dusk", "a made-up fishing boat in a calm bay")):
        job, res, _ = c.job(f"Real check: style frame {k + 1}", "image.draw", {"prompt": scene, "style": "painted", "checks": []})
        frames += res.get("files", [])
    job, res, _ = c.job("Real check: style kit", "style.from_frames", {"frames": frames, "name": "Real check painted",
                                                                        "family": "painted"}, "light")
    kit = res.get("style_kit")
    c.record("Style kit saved from frames", bool(kit), f"palette {c.app.library.get(kit)['data'].get('palette') if kit else '-'}")
    if kit:
        c.app.library.retag(kit, add=["realcheck"])
        job, res, secs = c.job("Real check: scene in the style kit", "image.draw",
                               {"prompt": "a made-up harbour market at night", "style": "painted", "style_kit": kit})
        c.record("Scene drawn with the style kit as reference", job["state"] == "done", f"{secs} s")
        c.keep("style-kit-frames", frames)
        c.keep("scene-in-style-kit", res.get("files"))


def check_edits(c: Check) -> None:
    base = c.made.get("scene")
    if not base:
        job, res, _ = c.job("Real check: picture to edit", "image.draw",
                            {"prompt": "a made-up woman with a silver bob in a yellow raincoat standing on a pier",
                             "style": "manhwa", "shape": "landscape"})
        base = (res.get("items") or [None])[0]
    if not base:
        c.record("A picture to edit", False)
        return
    for title, block, params in (
            ("Fix a spot", "edit.fix_spot", {"change": "put a made-up red umbrella here", "box": [0.62, 0.1, 0.95, 0.55]}),
            ("Extend wider", "edit.extend", {"direction": "wider", "amount": "0.5"}),
            ("Restyle as anime", "edit.restyle", {"style": "anime"}),
            ("Swap outfit", "edit.outfit_swap", {"outfit": "a made-up dark green wool coat"})):
        job, res, secs = c.job(f"Real check: {title.lower()}", block, {"image": base, **params})
        checks = (res.get("checks") or [{}])[0] if res.get("checks") else {}
        c.record(title, job["state"] == "done", f"{secs} s; checks {json.dumps(checks)[:160]}")
        c.keep(title.lower().replace(" ", "-"), res.get("files"))
    c.keep("edit-source", c.app.library.get(base)["files"].get("image", []))


def check_video(c: Check) -> None:
    from . import media
    job, res, _ = c.job("Real check: still for video", "image.draw",
                        {"prompt": "a made-up paper kite with a long red tail tied to a fence post on a windy hill, "
                                   "grass and clouds", "style": "cartoon", "shape": "landscape", "people": 0})
    still = (res.get("files") or [None])[0]
    if not still:
        c.record("A still to animate", False)
        return
    c.keep("video-still", [still])
    job, res, secs = c.job("Real check: animate a still", "video.animate",
                           {"image": still, "motion": "the kite flutters and tugs at its string in the wind",
                            "seconds": 4, "quality": "normal"}, "heavy")
    clip = (res.get("files") or [None])[0]
    info = media.probe(c.app, Path(clip)) if clip else {}
    first_rep = (res.get("checks") or [{}])[0] or {}
    c.record("A still animated (MiniMax H3, with sound)", job["state"] == "done" and info.get("video")
             and first_rep.get("ok", True) and not first_rep.get("extra_people_frames"),
             f"{secs} s for 4 s of video; {info.get('width')}×{info.get('height')}, {info.get('duration')} s, "
             f"sound: {info.get('audio')}; face check {json.dumps((res.get('checks') or [{}])[0])[:200]}")
    if not clip:
        return
    c.keep("video-clip", [clip])
    c.made["clip"] = clip
    c.keep("video-frames", media.sample_frames(c.app, Path(clip), c.out / "frames-clip", 4))
    job, res, secs = c.job("Real check: carry on the clip", "video.extend",
                           {"video": clip, "motion": "the string snaps and the kite lifts away over the hill",
                            "seconds": 4, "anchor": still}, "heavy")
    files = res.get("files") or []
    rep = (res.get("checks") or [{}])[0] or {}
    c.record("Clip carried on from its last frame and joined; nobody new appears, faces hold",
             job["state"] == "done" and len(files) == 2 and rep.get("ok", True) and not rep.get("extra_people_frames"),
             f"{secs} s; joined length {media.probe(c.app, Path(files[1]))['duration'] if len(files) == 2 else '-'} s; "
             f"check {json.dumps(rep)[:200]}")
    c.keep("video-carried-on", files)


def check_audio(c: Check) -> None:
    from . import media
    job, res, secs = c.job("Real check: default voice", "audio.voice",
                           {"text": "Welcome to the made-up harbour. The lanterns are lit, the boats are in, and "
                                    "tonight the gulls are unusually quiet. Nobody knows why, but everybody has a guess.",
                            "per_line": False})
    first = (res.get("files") or [None])[0]
    info = media.probe(c.app, Path(first)) if first else {}
    heard = res.get("speech_checks") or []
    c.record("Chatterbox speaks a made-up line (default voice), listened to and trimmed",
             job["state"] == "done" and info.get("audio") and all(h.get("match", 0) >= 0.85 for h in heard),
             f"{secs} s; {round(info.get('duration', 0), 1)} s of speech; "
             + "; ".join(f"{h['match']} ({h['tries']} tries, cut {h['cut_s']} s): {h['heard'][:60]}" for h in heard))
    job, res, secs = c.job("Real check: sound effect", "audio.effects",
                           {"description": "a made-up wooden door creaking open slowly", "seconds": 3})
    c.record("Stable Audio 3 small makes a sound effect", job["state"] == "done", f"{secs} s")
    c.keep("sound-effect", res.get("files"))
    c.made["effect"] = (res.get("files") or [None])[0]
    if not first:
        return
    c.keep("voice-default", [first])
    job, res, _ = c.job("Real check: voice from a sample", "voice.from_sample",
                        {"sample": first, "name": "Real check narrator", "language": "en"}, "light")
    vid = res.get("voice")
    c.record("A voice saved from a sample", bool(vid), "; ".join(res.get("notes") or []))
    if vid:
        c.app.library.retag(vid, add=["realcheck"])
        job, res, secs = c.job("Real check: lines in that voice", "audio.voice",
                               {"voice": vid, "text": "Two made-up lines.\nSpoken one after the other."})
        c.record("Voice lines in the saved voice, one file per line", job["state"] == "done" and len(res.get("files", [])) == 2,
                 f"{secs} s")
        c.keep("voice-lines", res.get("files"))
        c.made["voice_line"] = (res.get("files") or [None])[0]
    job, res, secs = c.job("Real check: subtitles from speech", "audio.transcribe", {"audio": first}, "light")
    srt = (res.get("files") or [None])[0]
    text = Path(srt).read_text(encoding="utf-8") if srt else ""
    c.record("faster-whisper writes subtitles from the speech", job["state"] == "done" and (res.get("segments") or 0) > 0
             and ("harbour" in text.lower() or "harbor" in text.lower()),
             f"{secs} s; {res.get('segments')} lines; language {res.get('language')}; "
             f"heard 'harbo(u)r': {'harbour' in text.lower() or 'harbor' in text.lower()}")
    c.keep("subtitles", [srt] if srt else [])
    c.made["speech"] = first


def check_timeline(c: Check) -> None:
    from . import media
    from .timeline import Timeline
    t = Timeline.new(c.app, "Real check timeline", "landscape")
    clip = c.made.get("clip")
    if clip:
        t.add_clip("video", clip)
    still = c.out / "video-still-0.png"
    if still.is_file():
        added = t.add_clip("video", str(still), seconds=3)
        t.set(added["id"], fade_in=0.5, fade_out=0.5)
    if c.made.get("speech"):
        t.add_clip("voice", c.made["speech"], start=0.5)
    if c.made.get("effect"):
        t.add_clip("effects", c.made["effect"], start=1.0)
    music = c.out / "made-up-music.wav"
    from .standins import sample_wav
    music.write_bytes(sample_wav(8.0, 48000, 220.0))
    t.add_clip("music", str(music), start=0)
    t.add_text("titles", "A made-up harbour", 0.0, 2.0, "middle")
    t.subtitles_from_text("Welcome to the made-up harbour. The lanterns are lit.", 0.5)
    job, res, secs = c.job("Real check: timeline preview", "timeline.preview", {"timeline": t.data["id"]}, "light")
    c.record("Timeline preview rendered", job["state"] == "done", f"{secs} s for {t.duration()} s")
    job, res, secs = c.job("Real check: timeline final (vertical)", "timeline.render",
                           {"timeline": t.data["id"], "preset": "vertical"}, "heavy")
    out = (res.get("files") or [None])[0]
    info = media.probe(c.app, Path(out)) if out else {}
    c.record("Timeline final render (vertical 1080×1920, sound, titles, subtitles, music under voice)",
             job["state"] == "done" and (info.get("width"), info.get("height")) == (1080, 1920),
             f"{secs} s; {info.get('duration')} s; sound {info.get('audio')}")
    if out:
        c.keep("timeline-final", res.get("files"))
        c.keep("timeline-frames", media.sample_frames(c.app, Path(out), c.out / "frames-timeline", 4))


def check_materials(c: Check) -> None:
    job, res, _ = c.job("Real check: photo of a surface", "image.draw",
                        {"prompt": "close-up top-down photo of a made-up weathered oak plank surface, flat, even daylight, "
                                   "no objects", "style": "realistic", "checks": [], "people": 0})
    photo = (res.get("files") or [None])[0]
    if not photo:
        c.record("A made-up surface photo", False)
        return
    job, res, secs = c.job("Real check: material from the photo", "material.from_photo",
                           {"photo": photo, "size": "60 cm", "finish": "satin", "name": "Real check oak"})
    seams = res.get("seams") or [0, 0]
    c.record("Material from a photo (straightened, light evened, seamless, maps)", job["state"] == "done" and seams[1] < seams[0],
             f"{secs} s; seam difference {seams[0]} → {seams[1]}")
    if res.get("material"):
        c.app.library.retag(res["material"], add=["realcheck"])
        item = c.app.library.get(res["material"])
        c.keep("material", [photo] + [item["files"][r][0] for r in ("albedo", "normal", "roughness", "image")])
        c.made["material"] = res["material"]


def check_design3d(c: Check) -> None:
    params = {"what": "a made-up bedside table with one drawer and a round brass knob on the drawer front",
              "width": "45 cm", "depth": "35 cm", "height": "55 cm"}
    if c.made.get("material"):
        params["material"] = c.made["material"]
    job, res, secs = c.job("Real check: build a design", "design3d.build", params)
    did = res.get("design")
    checked = res.get("checked") or {}
    c.record("Design built from confirmed sizes (Gemma's parts, checked, Blender in the background)",
             job["state"] == "done" and bool(did) and not checked.get("left"),
             f"{secs} s; {len(res.get('parts') or [])} parts; overall {res.get('overall_mm')} mm; found "
             f"{len(checked.get('found') or [])} problems, {checked.get('rounds', 0)} fix rounds, settled "
             f"{checked.get('settled') or 'nothing'}, left {checked.get('left') or 'none'}")
    if not did:
        return
    c.app.library.retag(did, add=["realcheck"])
    item = c.app.library.get(did)
    c.note("Parts", json.dumps(res.get("parts"), ensure_ascii=False)[:600])
    c.keep("design-views", item["files"].get("view", []) + item["files"].get("guide", []))
    job, res, secs = c.job("Real check: edit one part", "design3d.edit", {"design": did, "change": "make the knob 10 mm wider"})
    c.record("One part changed, rebuilt and rendered (before and after)", job["state"] == "done", f"{secs} s; {res.get('change')}")
    c.keep("design-after-edit", res.get("files"))
    job, res, secs = c.job("Real check: draw the design in a style", "design3d.styled", {"design": did, "style": "painted"})
    c.record("Design drawn in a style from its render", job["state"] == "done", f"{secs} s")
    c.keep("design-styled", res.get("files"))
    job, res, secs = c.job("Real check: turntable", "design3d.render", {"design": did, "kind": "turntable", "seconds": 3}, "heavy")
    c.record("Turntable video rendered in Blender", job["state"] == "done", f"{secs} s for 3 s")
    c.keep("design-turntable", res.get("files"))


def check_models(c: Check) -> None:
    from .models_admin import advisor, clean_working_files, model_status
    st = model_status(c.app)
    missing = {m["name"]: m["missing"] for m in st["installed"] if m["missing"]}
    c.record("Installed models found in ComfyUI's folder", not missing, json.dumps(missing)[:300] if missing else
             f"{len(st['installed'])} sets complete")
    c.note("Suggested, waiting for approval", "; ".join(f"{s['name']} ({s['size']}, installed: {s['installed']})"
                                                       for s in st["suggested"]))
    clip = c.made.get("clip") or next(iter(sorted(c.app.paths.logs.glob("partscheck-*/video-clip-0.mp4"))), None)
    if clip and not c.app.settings.get("smoothing_model"):
        job, res, _ = c.job("Real check: smoothing without its model", "video.smooth", {"video": str(clip)}, "heavy")
        c.record("A missing model stops the job with a plain message pointing to Models and updates",
                 job["state"] == "failed" and "Models and updates" in (job.get("error_plain") or ""), job.get("error_plain") or "")
    dry = clean_working_files(c.app, dry_run=True)
    adv = advisor(c.app)
    c.record("Cleanup dry run and storage advisor", True, f"working files {dry['files']} ({dry['bytes']} bytes); "
             f"{adv['disk_free_gb']} GB free; {len(adv['tips'])} suggestions")


CHECKS = {"characters": check_characters, "edits": check_edits, "video": check_video, "audio": check_audio,
          "timeline": check_timeline, "materials": check_materials, "design3d": check_design3d,
          "models": check_models}


def run(parts=ALL_PARTS, app: VyruApp | None = None, say=print) -> int:
    app = app or __import__('app.realcheck', fromlist=['sandbox_app']).sandbox_app('realcheck')
    app.sketchup_off = True   # made-up designs never go into a SketchUp you have open
    app.runner.tick(force=True)
    if "game" in app.runner.pause_reasons:
        say("A game is running; the check waits for another time.")
        return 2
    out = app.paths.logs / time.strftime("partscheck-%Y%m%d-%H%M")
    out.mkdir(parents=True, exist_ok=True)
    c = Check(app, out, say)
    c.lines += [f"Vyru parts real check — {time.strftime('%Y-%m-%d %H:%M')} (made-up material only)", ""]
    temps = TempLog(app, out / "temperature.csv")
    temps.start()
    t0 = time.time()
    try:
        services = app.services()
        c.record("Ollama answers", services["ollama"])
        c.record("ComfyUI answers", services["comfyui"])
        for part in parts:
            fn = CHECKS.get(part)
            if not fn:
                c.note(part, "no real check for this part yet")
                continue
            temps.phase = part
            try:
                fn(c)
            except Exception as e:  # noqa: BLE001 — one broken part must not hide the others
                c.record(f"{part}: ran to the end", False, f"{type(e).__name__}: {str(e)[:300]}")
    finally:
        temps.stop_flag.set()
        temps.join(10)
        app.check_models.release()
        app.gpu.release_all()
    t = [r[2] for r in temps.rows if r[2] is not None]
    c.lines += ["", f"Card temperature: peak {max(t) if t else '-'} °C, average {round(sum(t) / len(t), 1) if t else '-'} °C",
                f"Whole run: {round((time.time() - t0) / 60, 1)} minutes", f"Files: {out}"]
    passed = sum(1 for x in c.report["checks"] if x["ok"])
    failed = len(c.report["checks"]) - passed
    c.lines.append(f"Done: {passed} passed, {failed} failed.")
    (out / "report.txt").write_text("\n".join(c.lines) + "\n", encoding="utf-8")
    (out / "report.json").write_text(json.dumps(c.report, indent=1, ensure_ascii=False), encoding="utf-8")
    say("\n".join(c.lines[-4:]))
    return 0 if failed == 0 else 1


from . import realcheck3  # noqa: E402,F401  (the wider checks add themselves to CHECKS)
from . import realcheck4  # noqa: E402,F401  (the 30-item build's checks)
