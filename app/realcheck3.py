"""The wider real checks (22 Nov 2026): several examples of each part instead of one, all made up.

Videos of different kinds (a person, nature, a camera move, carrying on, a long video from words, a library
character, a talking character, smoothing), three new characters in three styles with three scenes each, edits on
different kinds of pictures, longer and different voices, three different 3D objects, a full timeline from the new
clips, and cleanup for real. Run from the build helper with inbox\\realcheck-mode.json:
    {"mode": "parts", "parts": ["characters_more", "edits_more", "video_more", "timeline_more"]}
"""
from __future__ import annotations

import json
import os
import time
from pathlib import Path

from .realcheck2 import CHECKS, Check

STANDIN = False   # the rehearsal on stand-ins sets this: stand-in clips are 1 s long and the stand-in listener hears a fixed line

CHARACTERS = [
    ("Odile Marchand", "realistic", "a made-up retired lighthouse keeper named Odile Marchand, a woman in her seventies with short "
     "white curly hair, round tortoiseshell glasses, a weathered tanned face and a navy cable-knit sweater", "round glasses",
     ["Odile Marchand reading a letter at a kitchen table by a window, morning light",
      "Odile Marchand walking along a windy cliff path with a walking stick, full body",
      "Odile Marchand laughing while pouring tea, close-up portrait"]),
    ("Kenji Aru", "anime", "a made-up street musician in his early twenties named Kenji Aru, spiky teal hair, freckles, an orange "
     "bomber jacket over a white t-shirt, a guitar strap across his chest", "teal hair",
     ["Kenji Aru playing guitar on a busy made-up train platform, medium shot",
      "Kenji Aru sitting on a rooftop at sunset, guitar on his knees, looking at the sky",
      "Kenji Aru running through rain holding his guitar case over his head, full body"]),
    ("Borin", "cartoon", "a made-up gruff old blacksmith named Borin, a stocky man with a long braided red beard, bushy eyebrows, "
     "a leather apron over a green shirt and a soot-smudged face", "braided red beard",
     ["Borin hammering a glowing sword on an anvil in a dark forge",
      "Borin eating a big bowl of soup at a wooden tavern table, smiling",
      "Borin standing proudly in front of his smithy holding a horseshoe, full body"]),
]


def _scores(checks: dict) -> dict:
    out = {}
    for r in (checks or {}).get("results") or []:
        if r.get("check") == "character_match" and isinstance(r.get("score"), dict):
            out.update(r["score"])
    return out


def _clip_ok(c: Check, name: str, job: dict, res: dict, secs: int, want_seconds: float, keep: str) -> Path | None:
    from . import media
    clip = next((Path(f) for f in res.get("files") or [] if Path(f).suffix.lower() in media.VIDEO_EXT), None)
    info = media.probe(c.app, clip) if clip else {}
    rep = (res.get("checks") or [{}])[0] or {}
    length_ok = STANDIN or abs((info.get("duration") or 0) - want_seconds) < max(2.0, want_seconds * 0.35)
    ok = (job["state"] == "done" and bool(info.get("video")) and length_ok
          and rep.get("ok", True) and not rep.get("extra_people_frames"))
    c.record(name, ok, f"{secs} s to make; {info.get('width')}×{info.get('height')}, {round(info.get('duration') or 0, 1)} s, "
                       f"sound {info.get('audio')}; check {json.dumps({k: rep.get(k) for k in ('ok', 'judged', 'drifting', 'extra_people_frames', 'why')})[:220]}")
    if clip:
        c.keep(keep, [str(clip)])
        c.keep(keep + "-frames", media.sample_frames(c.app, clip, c.out / f"frames-{keep}", 6))
    return clip


def _draw(c: Check, title: str, prompt: str, style: str, **extra) -> tuple[str | None, str | None]:
    job, res, _ = c.job(f"Real check: {title}", "image.draw", {"prompt": prompt, "style": style, "shape": "landscape", **extra})
    return (res.get("files") or [None])[0], (res.get("items") or [None])[0]


# ------------------------------------------------------------------ characters: three styles, three scenes each

def check_characters_more(c: Check) -> None:
    c.made["characters"] = {}
    for name, style, description, trait, scenes in CHARACTERS:
        job, res, secs = c.job(f"Real check: new character {name}", "character.create",
                               {"description": description, "style": style, "fixed_traits": trait, "name": name})
        cid = res.get("character")
        if not cid or job["state"] != "done":
            c.record(f"{name} ({style}): card and sheet options", False, job.get("error_plain") or "")
            continue
        c.app.library.retag(cid, add=["realcheck"])
        c.keep(f"{name.split()[0].lower()}-options", res.get("files"))
        job, res, secs2 = c.job(f"Real check: finish {name}", "character.finish", {"character": cid, "option": 1})
        ready = c.app.library.get(cid)["data"].get("state") == "ready"
        c.record(f"{name} ({style}): card, four sheet options, picked sheet and expressions", ready, f"{secs + secs2} s")
        c.keep(f"{name.split()[0].lower()}-sheet", res.get("files"))
        if not ready:
            continue
        c.made["characters"][name] = cid
        matched, scenes_made, notes = 0, [], []
        for k, scene in enumerate(scenes):
            job, res, secs = c.job(f"Real check: {name} scene {k + 1}", "image.draw",
                                   {"prompt": scene, "style": style, "shape": "landscape", "characters": [cid], "people": 1})
            checks = (res.get("checks") or [{}])[0] or {}
            why = checks.get("why") or []
            like = not any("doesn't look like" in w for w in why) and job["state"] == "done"
            matched += like
            scenes_made += res.get("files") or []
            notes.append(f"scene {k + 1}: {secs} s, {checks.get('tries')} tries, likeness {_scores(checks) or '-'}"
                         + (f", other: {'; '.join(w for w in why if 'look like' not in w)[:90]}" if why else ""))
            if k == 0:
                c.made.setdefault("character_scenes", []).append((res.get("items") or [None])[0])
        c.record(f"{name} ({style}): looks the same in {matched} of {len(scenes)} new scenes", matched == len(scenes), " | ".join(notes))
        c.keep(f"{name.split()[0].lower()}-scenes", scenes_made)


# ------------------------------------------------------------------ edits on different kinds of pictures

def _earlier_scenes(c: Check) -> list[str]:
    """Scenes drawn with the made-up real-check characters in an earlier run (realistic first, then anime), so
    the edits can be checked again without drawing the characters again."""
    chars = {i["id"]: i["data"].get("style") for i in c.app.library.search(kind="character", tag="realcheck", limit=50)}
    found = {}
    for item in c.app.library.search(kind="result", limit=400):
        asked = (item.get("recipe") or {}).get("asked") or {}
        cid = next((x for x in asked.get("characters") or [] if x in chars), None)
        if (cid and chars[cid] in ("realistic", "anime") and chars[cid] not in found and item["files"].get("image")
                and not item["files"].get("video") and asked.get("prompt")):
            found[chars[cid]] = item["id"]
    return [found[k] for k in ("realistic", "anime") if k in found]


def check_edits_more(c: Check) -> None:
    pictures = [i for i in c.made.get("character_scenes") or [] if i][:2] or _earlier_scenes(c)
    _, land = _draw(c, "landscape to edit", "a made-up mountain lake with a wooden jetty at dawn, no people", "cartoon", people=0)
    _, room = _draw(c, "room to edit", "a made-up cosy reading room with a green armchair, a lamp and a bookshelf, no people", "painted", people=0)
    plan = []
    if len(pictures) > 0:
        plan.append((pictures[0], "realistic portrait", [("Fix a spot", "edit.fix_spot", {"change": "a made-up small vase of yellow flowers", "box": [0.7, 0.55, 0.95, 0.95]}),
                                                         ("Extend taller", "edit.extend", {"direction": "taller", "amount": "0.4"}),
                                                         ("Restyle as painted", "edit.restyle", {"style": "painted"}),
                                                         ("Swap outfit", "edit.outfit_swap", {"outfit": "a made-up red raincoat"})]))
    if len(pictures) > 1:
        plan.append((pictures[1], "anime scene", [("Fix a spot", "edit.fix_spot", {"change": "a made-up flock of birds", "box": [0.05, 0.05, 0.45, 0.35]}),
                                                  ("Extend to the right", "edit.extend", {"direction": "right", "amount": "0.5"}),
                                                  ("Restyle as realistic", "edit.restyle", {"style": "realistic"}),
                                                  ("Swap outfit", "edit.outfit_swap", {"outfit": "a made-up black hoodie"})]))
    if land:
        plan.append((land, "cartoon landscape", [("Fix a spot", "edit.fix_spot", {"change": "a made-up small red rowing boat on the water", "box": [0.35, 0.55, 0.65, 0.8]}),
                                                 ("Extend wider", "edit.extend", {"direction": "wider", "amount": "0.5"}),
                                                 ("Restyle as anime", "edit.restyle", {"style": "anime"})]))
    if room:
        plan.append((room, "painted interior", [("Fix a spot", "edit.fix_spot", {"change": "a made-up sleeping orange cat on the armchair", "box": [0.3, 0.4, 0.6, 0.75]}),
                                                ("Extend to the left", "edit.extend", {"direction": "left", "amount": "0.4"}),
                                                ("Restyle as manhwa", "edit.restyle", {"style": "manhwa"})]))
    for base, kind, edits in plan:
        c.keep(f"edit-source-{kind.replace(' ', '-')}", c.app.library.get(base)["files"].get("image", []))
        for title, block, params in edits:
            job, res, secs = c.job(f"Real check: {title.lower()} on a {kind}", block, {"image": base, **params})
            checks = (res.get("checks") or [{}])[0] if res.get("checks") else {}
            c.record(f"{title} on a {kind}", job["state"] == "done" and ((checks or {}).get("ok", True) or STANDIN),
                     f"{secs} s; {json.dumps({'ok': (checks or {}).get('ok'), 'tries': (checks or {}).get('tries'), 'likeness': _scores(checks)})}")
            c.keep(f"{kind.replace(' ', '-')}-{title.lower().replace(' ', '-')}", res.get("files"))


# ------------------------------------------------------------------ videos of different kinds

def check_video_more(c: Check) -> None:
    from . import media
    from .models_admin import download_suggested, model_status
    sug = {s["id"]: s for s in model_status(c.app)["suggested"]}
    if not sug.get("frame_interpolation", {}).get("installed") and c.app.settings.get("internet_allowed"):
        t0 = time.time()
        try:
            got = download_suggested(c.app, "frame_interpolation")
            c.record("Frame smoothing model downloaded (approved by you) and checked", bool(got), f"{round(time.time() - t0)} s")
        except Exception as e:  # noqa: BLE001
            c.record("Frame smoothing model downloaded (approved by you) and checked", False, f"{type(e).__name__}: {str(e)[:200]}")
    # 1. a person brought to life
    still, _ = _draw(c, "still of a person", "a made-up elderly fisherman mending a net on a wooden dock, natural light", "realistic", people=1)
    c.keep("v1-still", [still] if still else [])
    person = None
    if still:
        job, res, secs = c.job("Real check: animate a person", "video.animate", {"image": still, "motion": "he looks up from the net, smiles and nods", "seconds": 5}, "heavy")
        person = _clip_ok(c, "Video 1: a person brought to life (face kept, nobody new)", job, res, secs, 5, "v1-person")
    # 2. nature, no people
    nature, _ = _draw(c, "still of nature", "a made-up waterfall in a mossy forest, sunbeams, no people", "painted", people=0)
    calm = None
    if nature:
        job, res, secs = c.job("Real check: animate nature", "video.animate", {"image": nature, "motion": "water falls, mist drifts, leaves sway", "seconds": 4}, "heavy")
        calm = _clip_ok(c, "Video 2: nature with no people (nobody appears)", job, res, secs, 4, "v2-nature")
    # 3. a camera move over a still
    city, _ = _draw(c, "still of a city", "a made-up empty neon city street at night, rain puddles reflecting signs, no people", "anime", people=0)
    if city:
        job, res, secs = c.job("Real check: camera move", "video.animate", {"image": city, "motion": "subtle natural movement", "camera": "zoom_in", "seconds": 4}, "heavy")
        _clip_ok(c, "Video 3: a camera move over a still (slow push in)", job, res, secs, 4, "v3-camera")
    # 4. carrying on the person clip
    if person:
        job, res, secs = c.job("Real check: carry on the person", "video.extend", {"video": str(person), "motion": "he stands up and walks along the dock", "seconds": 5, "anchor": still}, "heavy")
        files = res.get("files") or []
        clip = _clip_ok(c, "Video 4: carried on from the last frame (same face, joined)", job, res, secs, 5, "v4-carry-on")
        if len(files) > 1:
            info = media.probe(c.app, Path(files[1]))
            c.note("Video 4 joined length", f"{round(info.get('duration') or 0, 1)} s")
            c.keep("v4-joined", [files[1]])
        c.made["person_clip"] = clip
    # 5. a long video from words (Gemma plans the shots)
    job, res, secs = c.job("Real check: long video from words", "video.long",
                           {"description": "a made-up paper boat sails down a rainy street, slips into a drain, and comes out on a sunny canal where ducks swim past",
                            "seconds": 12, "style": "cartoon"}, "heavy")
    shots = res.get("shots") or []
    item_checks = []
    for iid in (res.get("items") or [])[1:]:
        it = c.app.library.get(iid)
        if it and it["data"].get("checks"):
            item_checks.append(it["data"]["checks"].get("ok"))
    long_clip = _clip_ok(c, f"Video 5: a long video from words ({len(shots)} shots planned by Gemma, joined)", job, {**res, "checks": [{"ok": all(x is not False for x in item_checks)}]}, secs, 12, "v5-long")
    c.note("Video 5 shots", json.dumps([{k: s.get(k) for k in ("start", "seconds", "motion")} for s in shots], ensure_ascii=False)[:500])
    c.made["long_clip"] = long_clip
    # 6. a library character from its sheet
    cid = next(iter((c.made.get("characters") or {}).values()), None)
    if not cid:
        found = [i for i in c.app.library.search(kind="character", tag="realcheck") if i["data"].get("state") == "ready"]
        found.sort(key=lambda i: i["data"].get("style") != "realistic")   # the hardest likeness first
        cid = found[0]["id"] if found else None
    if cid:
        cname = c.app.library.get(cid)["name"]
        _, portrait_item = _draw(c, "portrait of the character", f"{cname}, portrait, three-quarter view, natural light", c.app.library.get(cid)["data"].get("style", "realistic"),
                                 characters=[cid], people=1)
        if portrait_item:
            job, res, secs = c.job("Real check: character video", "video.animate", {"image": portrait_item, "motion": "turns to the camera and smiles", "seconds": 5, "characters": [cid]}, "heavy")
            _clip_ok(c, f"Video 6: a library character ({cname}) from the sheet (face kept)", job, res, secs, 5, "v6-character")
            # 7. a talking character: the clip moves the mouth; Vyru's voice is laid over it on the timeline
            job, res, secs = c.job("Real check: talking character", "video.animate", {"image": portrait_item, "motion": "she talks warmly to the camera, her lips moving as she speaks, small nods", "seconds": 5, "characters": [cid]}, "heavy")
            talk = _clip_ok(c, f"Video 7: {cname} talking to the camera (mouth moves)", job, res, secs, 5, "v7-talking")
            job, res, _ = c.job("Real check: the talking line", "audio.voice", {"text": "Welcome back to the made-up harbour. The lamps are lit, and the sea is calm tonight.", "per_line": False})
            line = (res.get("files") or [None])[0]
            if talk and line:
                from .timeline import Timeline
                t = Timeline.new(c.app, "Real check talking", "landscape")
                t.add_clip("video", str(talk))
                t.add_clip("voice", line, start=0.3)
                t.subtitles_from_text("Welcome back to the made-up harbour. The lamps are lit, and the sea is calm tonight.", 0.3)
                job, res, secs = c.job("Real check: talking video with the voice", "timeline.render", {"timeline": t.data["id"], "preset": "landscape"}, "heavy")
                out = (res.get("files") or [None])[0]
                info = media.probe(c.app, Path(out)) if out else {}
                c.record("Video 7: the voice line and subtitles laid over the talking clip (timeline)", job["state"] == "done" and info.get("audio"),
                         f"{secs} s; {round(info.get('duration') or 0, 1)} s. Note: the mouth is not synced to the words (no lip-sync model).")
                c.keep("v7-talking-with-voice", res.get("files"))
            c.made["character_clip"] = (res.get("files") or [None])[0]
    # 8. smoothing (frame interpolation) on the nature clip
    if calm and c.app.settings.get("smoothing_model"):
        before = media.probe(c.app, calm)
        job, res, secs = c.job("Real check: smoothing", "video.smooth", {"video": str(calm)}, "heavy")
        out = (res.get("files") or [None])[0]
        after = media.probe(c.app, Path(out)) if out else {}
        c.record("Video 8: smoothing doubles the frames (same length)", job["state"] == "done" and (after.get("fps") or 0) >= 1.8 * (before.get("fps") or 99),
                 f"{secs} s; {before.get('fps')} → {after.get('fps')} frames a second; {round(after.get('duration') or 0, 1)} s")
        c.keep("v8-smoothed", res.get("files"))


# ------------------------------------------------------------------ a full timeline from the new clips

def check_timeline_more(c: Check) -> None:
    from . import media
    from .standins import sample_wav
    from .timeline import Timeline
    clips = [x for x in (c.made.get("long_clip"), c.made.get("person_clip")) if x]
    if not clips:
        c.record("Timeline from the new clips", False, "no clips from the video check")
        return
    t = Timeline.new(c.app, "Real check full timeline", "landscape")
    for k, clip in enumerate(clips):
        added = t.add_clip("video", str(clip))
        t.set(added["id"], fade_in=0.3 if k else 0, fade_out=0.3)
    job, res, _ = c.job("Real check: narration for the timeline", "audio.voice",
                        {"text": "A paper boat set out on a rainy morning. Nobody saw it go. By noon it had found the sea.", "per_line": False})
    narration = (res.get("files") or [None])[0]
    if narration:
        t.add_clip("voice", narration, start=0.5)
    job, res, _ = c.job("Real check: rain for the timeline", "audio.effects", {"description": "made-up light rain on a city street", "seconds": 6})
    if res.get("files"):
        t.add_clip("effects", res["files"][0], start=0)
    music = c.out / "made-up-music-long.wav"
    music.write_bytes(sample_wav(max(10.0, t.duration()), 48000, 196.0))
    t.add_clip("music", str(music), start=0)
    t.add_text("titles", "The Paper Boat", 0.0, 2.5, "middle")
    if narration:
        job, res, secs = c.job("Real check: subtitles from the narration", "audio.transcribe", {"audio": narration}, "light")
        srt = (res.get("files") or [None])[0]
        heard = Path(srt).read_text(encoding="utf-8") if srt else ""
        c.record("Subtitles written from the narration (faster-whisper)", "paper boat" in heard.lower() or (STANDIN and "-->" in heard), f"{secs} s; {heard.count('-->')} lines")
        t.subtitles_from_text("A paper boat set out on a rainy morning. Nobody saw it go. By noon it had found the sea.", 0.5)
    for preset, fit in (("landscape", "bars"), ("vertical", "fill")):
        t.set_fit(fit)
        job, res, secs = c.job(f"Real check: final video ({preset})", "timeline.render", {"timeline": t.data["id"], "preset": preset}, "heavy")
        out = (res.get("files") or [None])[0]
        info = media.probe(c.app, Path(out)) if out else {}
        want = (1920, 1080) if preset == "landscape" else (1080, 1920)
        c.record(f"Final video {preset} ({'black bars' if fit == 'bars' else 'filled'}): clips, narration, rain, music under the voice, title, subtitles",
                 job["state"] == "done" and (info.get("width"), info.get("height")) == want and info.get("audio"),
                 f"{secs} s; {round(info.get('duration') or 0, 1)} s")
        if out:
            c.keep(f"timeline-{preset}", [out])
            c.keep(f"timeline-{preset}-frames", media.sample_frames(c.app, Path(out), c.out / f"frames-timeline-{preset}", 5))


# ------------------------------------------------------------------ voices: longer, different, another language

def check_voices_more(c: Check) -> None:
    story = ("The made-up harbour wakes slowly. First the gulls, then the bakers, then the boats. "
             "Odile walks the pier every morning, counting the ropes as if they might run away. "
             "Nobody remembers when the lighthouse last went dark, but everyone remembers the night it did. "
             "Today the sea is quiet, and the fog lifts early. It is, she thinks, a good day for a letter.")
    job, res, secs = c.job("Real check: long narration", "audio.voice", {"text": story, "per_line": False})
    heard = res.get("speech_checks") or []
    c.record("A long narration (5 sentences) is spoken, listened to and every sentence matches",
             job["state"] == "done" and heard and all(h.get("match", 0) >= 0.85 for h in heard),
             f"{secs} s; " + "; ".join(f"{h['match']} ({h['tries']} tries, cut {h['cut_s']} s)" for h in heard))
    narration = (res.get("files") or [None])[0]
    c.keep("voice-narration-long", res.get("files"))
    if narration:
        job, res, _ = c.job("Real check: second voice from a sample", "voice.from_sample", {"sample": narration, "name": "Real check storyteller", "language": "en"}, "light")
        vid = res.get("voice")
        c.record("A voice saved from a 20-second sample", bool(vid), "; ".join(res.get("notes") or []))
        if vid:
            c.app.library.retag(vid, add=["realcheck"])
            lines = "Is anyone there?\nI brought the lantern oil, like you asked.\nCareful, the third step is loose."
            job, res, secs = c.job("Real check: character lines", "audio.voice", {"voice": vid, "text": lines})
            heard = res.get("speech_checks") or []
            c.record("Three character lines in the saved voice, one file each, all matched",
                     len(res.get("files") or []) == 3 and all(h.get("match", 0) >= 0.85 for h in heard), f"{secs} s; matches {[h.get('match') for h in heard]}")
            c.keep("voice-character-lines", res.get("files"))
    job, res, secs = c.job("Real check: lively line", "audio.voice", {"text": "We did it! The boat is back, and it's bringing the whole crew home!", "per_line": False, "exaggeration": 0.8})
    heard = res.get("speech_checks") or []
    c.record("A lively, more expressive line", job["state"] == "done" and all(h.get("match", 0) >= 0.85 for h in heard), f"{secs} s; matches {[h.get('match') for h in heard]}")
    c.keep("voice-lively", res.get("files"))
    job, res, secs = c.job("Real check: German line", "audio.voice", {"text": "Willkommen im erfundenen Hafen. Die Laternen brennen, und die Boote sind zurück.", "per_line": False, "language": "de"})
    heard = res.get("speech_checks") or []
    c.record("Another language (German), listened to in German", job["state"] == "done" and all(h.get("match", 0) >= 0.8 for h in heard),
             f"{secs} s; heard: " + "; ".join(h.get("heard", "")[:70] + " (cut " + str(h.get("cut_s")) + " s)" for h in heard))
    c.keep("voice-german", res.get("files"))


# ------------------------------------------------------------------ three different 3D objects

OBJECTS = [
    ("a made-up desk lamp with a round heavy base, a thin straight pole and a cone-shaped shade", {"width": "20 cm", "depth": "20 cm", "height": "50 cm"},
     "make the shade 2 cm wider", "anime"),
    ("a made-up open bookshelf with two sides, a back panel, a top and four shelves", {"width": "80 cm", "depth": "30 cm", "height": "180 cm"},
     "make the top 1 cm thicker", "painted"),
    ("a made-up coffee mug with a round body and a small handle on its right side", {"width": "12 cm", "depth": "9 cm", "height": "10 cm"},
     "make the body 1 cm taller", "cartoon"),
]


def check_design_more(c: Check) -> None:
    from .graphs import MOSS_CONTROL_LORA
    from .models_admin import download_suggested
    if not c.app.model_index.has(MOSS_CONTROL_LORA) and c.app.settings.get("internet_allowed"):
        t0 = time.time()
        try:
            got = download_suggested(c.app, "moss_depth_control")
            c.app.model_index.refresh()
            c.record("MOSS colour and depth control downloaded (approved by you) and checked", bool(got), f"{round(time.time() - t0)} s")
        except Exception as e:  # noqa: BLE001
            c.record("MOSS colour and depth control downloaded (approved by you) and checked", False, f"{type(e).__name__}: {str(e)[:200]}")
    for k, (what, sizes, change, style) in enumerate(OBJECTS, 1):
        job, res, secs = c.job(f"Real check: design {k}", "design3d.build", {"what": what, **sizes})
        did = res.get("design")
        checked = res.get("checked") or {}
        c.record(f"3D object {k}: {what.split(' with ')[0].replace('a made-up ', '')} built from {sizes['width']} × {sizes['depth']} × {sizes['height']}",
                 job["state"] == "done" and bool(did) and not checked.get("left"),
                 f"{secs} s; {len(res.get('parts') or [])} parts; overall {res.get('overall_mm')} mm; found {len(checked.get('found') or [])}, "
                 f"settled {checked.get('settled') or 'nothing'}, left {checked.get('left') or 'none'}")
        if not did:
            continue
        c.app.library.retag(did, add=["realcheck"])
        item = c.app.library.get(did)
        c.keep(f"design{k}-views", item["files"].get("view", []))
        c.note(f"3D object {k} parts", json.dumps([(p["name"], p["shape"], p["size_mm"]) for p in item["data"]["spec"]["parts"]], ensure_ascii=False)[:500])
        job, res, secs = c.job(f"Real check: design {k} change", "design3d.edit", {"design": did, "change": change})
        c.record(f"3D object {k}: '{change}' changed only that part and rebuilt it", job["state"] == "done", f"{secs} s; {res.get('change')}")
        c.keep(f"design{k}-after", res.get("files"))
        job, res, secs = c.job(f"Real check: design {k} styled", "design3d.styled", {"design": did, "style": style})
        wf = c.app.library.get((res.get("items") or [None])[0] or "") or {}
        c.record(f"3D object {k}: drawn as {style}", job["state"] == "done", f"{secs} s; " + ("drawn with the depth control (shape kept from the render)" if (wf.get('recipe') or {}).get('workflow') == "moss_depth_control" else "drawn by editing the render"))
        c.keep(f"design{k}-{style}", res.get("files"))
        if k == 1:
            job, res, secs = c.job("Real check: lamp turntable", "design3d.render", {"design": did, "kind": "turntable", "seconds": 3}, "heavy")
            c.record("3D object 1: turntable video", job["state"] == "done", f"{secs} s for 3 s")
            c.keep("design1-turntable", res.get("files"))


# ------------------------------------------------------------------ cleanup, for real

def check_cleanup_more(c: Check) -> None:
    """The graphics card on the real Vyru; files, archive and delete in a made-up sandbox, so nothing of yours is
    touched (the same code runs as on your own projects)."""
    from .models_admin import archive_project, clean_working_files, delete_project, project_plan
    from .realcheck import sandbox_app
    c.app.gpu.release_all()
    time.sleep(3)
    r = c.app.monitor.read()
    c.record("The graphics card is handed back after the jobs (nothing of Vyru's holds it)", c.app.gpu.holder is None,
             f"holder {c.app.gpu.holder}; {r.used_mb} of {r.total_mb} MB in use by everything on the PC")
    app = sandbox_app("cleanupcheck")
    try:
        old = app.paths.cache / "frames" / "made-up-old.tmp"
        new = app.paths.cache / "frames" / "made-up-new.tmp"
        old.parent.mkdir(parents=True, exist_ok=True)
        old.write_bytes(b"x" * 4096)
        new.write_bytes(b"y" * 4096)
        past = time.time() - 9 * 86400
        os.utime(old, (past, past))
        dry = clean_working_files(app, dry_run=True)
        listed, kept_on_dry = "made-up-old.tmp" in dry["examples"], old.exists()
        clean_working_files(app, dry_run=False)
        c.record("Working files: the dry run lists an old file and removes nothing; the clean-up removes it and keeps the new one",
                 listed and kept_on_dry and not old.exists() and new.exists(), f"dry run listed {dry['files']} file(s)")
        a = app.create_project("Made-up archive me")
        b = app.create_project("Made-up delete me")
        shared = app.library.add("result", "Made-up shared item")
        only = app.library.add("result", "Made-up item only in B")
        for iid, pid in ((shared, a), (shared, b), (only, b)):
            app.library.use(iid, pid)
        for pid in (a, b):
            drafts = app.project_folder(pid) / "story" / "drafts"
            drafts.mkdir(parents=True, exist_ok=True)
            (drafts / "draft-made-up.md").write_text("A made-up draft.", encoding="utf-8")
        zipped = archive_project(app, a)
        hidden = app.db.one("SELECT archived FROM projects WHERE id=?", (a,))["archived"] == 1
        c.record("Archive: the project is packed into one zip and hidden", zipped.is_file() and hidden, f"{zipped.name}, {zipped.stat().st_size} bytes")
        plan = project_plan(app, b)
        folder = app.project_folder(b)
        res = delete_project(app, b, [only])
        c.record("Delete: the dry run lists what goes; the folder with its draft goes, the item only it used goes, the shared item stays",
                 [i["name"] for i in plan["only_here"]] == ["Made-up item only in B"] and not folder.exists()
                 and app.library.get(only) is None and app.library.get(shared) is not None,
                 f"{plan['files']} files listed; removed items {res.get('removed_items')}")
    finally:
        app.close()


# ------------------------------------------------------------------ the weak spots: measuring and trying ways

FACE_LABELS = [   # drawings of the made-up designs from the wider test, looked at by Claude: True = has a face
    ("partscheck-20261122-1140", "design1-anime-0.png", True), ("partscheck-20261122-1140", "design3-cartoon-0.png", True),
    ("partscheck-20261122-1140", "design2-painted-0.png", False),
    ("partscheck-20261122-1207", "design1-anime-0.png", True), ("partscheck-20261122-1207", "design3-cartoon-0.png", True),
    ("partscheck-20261122-1207", "design2-painted-0.png", False),
    ("partscheck-20261122-1317", "design1-anime-0.png", False), ("partscheck-20261122-1317", "design3-cartoon-0.png", True),
    ("partscheck-20261122-1317", "design2-painted-0.png", False)]
FACE_WHAT = {"design1": "desk lamp", "design2": "bookshelf", "design3": "coffee mug"}


def check_weak_try(c: Check) -> None:
    """Measures for the face check on earlier made-up drawings, a restyle that failed before, and four ways of
    extending a busy made-up room (kept for looking at)."""
    from .checks import measures as m
    from .checks.run import face_on_object
    store = c.app.check_models
    rows = []
    for folder, name, face in FACE_LABELS:
        f = c.app.paths.logs / folder / name
        if f.is_file():
            score = face_on_object(m.load_rgb(f), FACE_WHAT[name.split("-")[0]], store)
            rows.append((face, score))
            c.note(f"Face lean {folder[-4:]} {name}", f"{score:+.4f} ({'face' if face else 'no face'})")
    store.release()
    faces = [s for f, s in rows if f]
    plain = [s for f, s in rows if not f]
    if faces and plain:
        c.record("Face lean tells drawings with a face from plain ones", min(faces) > max(plain),
                 f"with a face {min(faces):+.4f}..{max(faces):+.4f}; plain {min(plain):+.4f}..{max(plain):+.4f}")
    scenes = _earlier_scenes(c)
    if len(scenes) > 1:
        job, res, secs = c.job("Real check: restyle as realistic again", "edit.restyle", {"image": scenes[1], "style": "realistic"})
        checks = (res.get("checks") or [{}])[0] or {}
        wf = (c.app.library.get((res.get("items") or [""])[0]) or {}).get("recipe", {}).get("workflow")
        c.record("Anime picture restyled as realistic keeps its layout", job["state"] == "done" and checks.get("ok", False),
                 f"{secs} s; {checks.get('tries')} tries; kept: {wf}")
        c.keep("weak-restyle-source", c.app.library.get(scenes[1])["files"].get("image", []))
        c.keep("weak-restyle-realistic", res.get("files"))
    if scenes and len(scenes) > 1:   # the region redraw on its own, two seeds, kept for looking at
        for seed in (11, 12):
            job, res, secs = c.job(f"Real check: region redraw {seed}", "edit.restyle",
                                   {"image": scenes[1], "style": "realistic", "_force_instead": True, "checks": [], "seed": seed})
            c.keep(f"weak-region-{seed}", res.get("files"))
        maps = sorted((c.app.paths.cache / "edits").glob("*/regions.png"), key=lambda f: f.stat().st_mtime)
        c.keep("weak-region-map", [str(maps[-1])] if maps else [])
    _, room = _draw(c, "busy room", "a made-up cosy reading room with a green armchair, a standing lamp, a side table, a "
                    "bookshelf and a window, no people", "painted", people=0)
    if room:
        c.keep("weak-room", c.app.library.get(room)["files"].get("image", []))
        for variant in ("old_words", ""):
            job, res, secs = c.job(f"Real check: extend room {variant or 'now'}", "edit.extend",
                                   {"image": room, "direction": "left", "amount": "0.4", "_variant": variant, "checks": []})
            checks = (res.get("checks") or [{}])[0] or {}
            c.note(f"Extend left, way '{variant or 'now'}'", f"{secs} s; {checks.get('tries')} tries; ok {checks.get('ok')}")
            c.keep(f"weak-extend-{variant or 'now'}", res.get("files"))


REPEAT_LABELS = [   # extensions from the wider test, looked at by Claude: True = something repeated beside the join
    ("partscheck-20261122-1207", "edit-source-painted-interior-0.png", "painted-interior-extend-to-the-left-0.png", "left", True),
    ("partscheck-20261122-1420", "edit-source-painted-interior-0.png", "painted-interior-extend-to-the-left-0.png", "left", True),
    ("partscheck-20261122-1043", "edit-source-painted-interior-0.png", "painted-interior-extend-to-the-left-0.png", "left", False),
    ("partscheck-20261122-1835", "weak-room-0.png", "weak-extend-now-0.png", "left", False),
    ("partscheck-20261122-1835", "weak-room-0.png", "weak-extend-words-0.png", "left", False),
    ("partscheck-20261122-1207", "edit-source-cartoon-landscape-0.png", "cartoon-landscape-extend-wider-0.png", "wider", False),
    ("partscheck-20261122-1420", "edit-source-cartoon-landscape-0.png", "cartoon-landscape-extend-wider-0.png", "wider", False),
    ("partscheck-20261122-1207", "edit-source-anime-scene-0.png", "anime-scene-extend-to-the-right-0.png", "right", False)]


def check_weak_repeats(c: Check) -> None:
    """The repeat check measured on earlier made-up extensions (and the newest pair from the weak-spot run)."""
    from PIL import Image
    from .checks import measures as m
    from .checks.run import repeated_things
    labels = list(REPEAT_LABELS)
    newest = sorted(c.app.paths.logs.glob("partscheck-*/weak-extend-old_words-0.png"))
    if newest:
        f = newest[-1].parent.name
        labels += [(f, "weak-room-0.png", "weak-extend-now-0.png", "left", True),
                   (f, "weak-room-0.png", "weak-extend-old_words-0.png", "left", False)]
    store = c.app.check_models
    rep, plain = [], []
    for folder, src, ext, way, repeated in labels:
        a, b = c.app.paths.logs / folder / src, c.app.paths.logs / folder / ext
        if not (a.is_file() and b.is_file()):
            continue
        with Image.open(a) as o:
            w, h = o.size
        img = m.load_rgb(b)
        W, H = img.size
        l = {"left": W - w, "right": 0, "wider": (W - w) // 2}[way]
        pairs = repeated_things(img, (l / W, 0, (l + w) / W, 1), store)
        top = pairs[0]["likeness"] if pairs else 0.0
        (rep if repeated else plain).append(top)
        c.note(f"Repeats {folder[-4:]} {ext}", f"{'repeated' if repeated else 'fine'}: {pairs[:3]}")
    store.release()
    if rep and plain:
        c.record("The repeat check tells repeated things from fine extensions", min(rep) > max(plain),
                 f"repeated {min(rep):.3f}..{max(rep):.3f}; fine {min(plain):.3f}..{max(plain):.3f}")


def check_weak_spots(c: Check) -> None:
    """The four weak spots of the wider test, checked again after their fixes."""
    chars = {i["data"].get("style"): i["id"] for i in c.app.library.search(kind="character", tag="realcheck", limit=50)
             if i["data"].get("state") == "ready"}
    if chars.get("anime"):
        job, res, secs = c.job("Real check: one person on a busy platform", "image.draw",
                               {"prompt": "Kenji Aru playing guitar on a busy made-up train platform, medium shot",
                                "style": "anime", "shape": "landscape", "characters": [chars["anime"]], "people": 1})
        checks = (res.get("checks") or [{}])[0] or {}
        c.record("One person asked for on a busy platform: passes with people in the background", job["state"] == "done"
                 and checks.get("ok", False), f"{secs} s; {checks.get('tries')} tries; {'; '.join(checks.get('why') or []) or 'no problems'}")
        c.keep("weak2-busy-platform", res.get("files"))
    scenes = _earlier_scenes(c)
    if len(scenes) > 1:
        job, res, secs = c.job("Real check: anime picture as realistic", "edit.restyle", {"image": scenes[1], "style": "realistic"})
        checks = (res.get("checks") or [{}])[0] or {}
        wf = (c.app.library.get((res.get("items") or [""])[0]) or {}).get("recipe", {}).get("workflow")
        c.record("Anime picture restyled as realistic keeps its layout", job["state"] == "done" and checks.get("ok", False),
                 f"{secs} s; {checks.get('tries')} tries; kept: {wf}; {'; '.join(checks.get('why') or []) or 'no problems'}")
        c.keep("weak2-restyle-source", c.app.library.get(scenes[1])["files"].get("image", []))
        c.keep("weak2-restyle-realistic", res.get("files"))
    _, room = _draw(c, "busy room", "a made-up cosy reading room with a green armchair, a standing lamp, a side table, a "
                    "bookshelf and a window, no people", "painted", people=0)
    if room:
        c.keep("weak2-room", c.app.library.get(room)["files"].get("image", []))
        for way in ("left", "right"):
            job, res, secs = c.job(f"Real check: extend room {way}", "edit.extend", {"image": room, "direction": way, "amount": "0.4"})
            checks = (res.get("checks") or [{}])[0] or {}
            c.record(f"Busy room extended to the {way} without repeating things", job["state"] == "done" and checks.get("ok", False),
                     f"{secs} s; {checks.get('tries')} tries; {'; '.join(checks.get('why') or []) or 'no problems'}")
            c.keep(f"weak2-extend-{way}", res.get("files"))
    _, land = _draw(c, "landscape", "a made-up mountain lake with a wooden jetty at dawn, no people", "cartoon", people=0)
    if land:
        job, res, secs = c.job("Real check: extend landscape", "edit.extend", {"image": land, "direction": "wider", "amount": "0.5"})
        checks = (res.get("checks") or [{}])[0] or {}
        c.record("Landscape still extends well", job["state"] == "done" and checks.get("ok", False),
                 f"{secs} s; {checks.get('tries')} tries")
        c.keep("weak2-extend-landscape", res.get("files"))
    mugs = [i for i in c.app.library.search(kind="place", tag="realcheck", limit=50) if "mug" in i["name"].lower()]
    if mugs:
        for style in ("cartoon", "cartoon", "anime"):
            job, res, secs = c.job(f"Real check: mug as {style}", "design3d.styled", {"design": mugs[0]["id"], "style": style})
            checks = (res.get("checks") or [{}])[0] or {}
            score = next((r.get("score") for r in checks.get("results") or [] if r.get("check") == "object_face"), None)
            c.record(f"Mug drawn as {style} without a face", job["state"] == "done" and checks.get("ok", False),
                     f"{secs} s; {checks.get('tries')} tries; face lean {score}")
            c.keep(f"weak2-mug-{style}", res.get("files"))


RESTYLE_LABELS = [  # (folder, source, result, Claude's verdict: True = the same place)
    ("partscheck-20261122-1043", "edit-source-realistic-portrait-0.png", "realistic-portrait-restyle-as-painted-0.png", True),
    ("partscheck-20261122-1043", "edit-source-anime-scene-0.png", "anime-scene-restyle-as-realistic-0.png", False),
    ("partscheck-20261122-1207", "edit-source-anime-scene-0.png", "anime-scene-restyle-as-realistic-0.png", True),
    ("partscheck-20261122-1207", "edit-source-cartoon-landscape-0.png", "cartoon-landscape-restyle-as-anime-0.png", True),
    ("partscheck-20261122-1207", "edit-source-painted-interior-0.png", "painted-interior-restyle-as-manhwa-0.png", True),
    ("partscheck-20261122-1317", "edit-source-anime-scene-0.png", "anime-scene-restyle-as-realistic-0.png", False),
    ("partscheck-20261122-1402", "edit-source-anime-scene-0.png", "anime-scene-restyle-as-realistic-0.png", False),
    ("partscheck-20261122-1420", "edit-source-cartoon-landscape-0.png", "cartoon-landscape-restyle-as-anime-0.png", True),
    ("partscheck-20261122-1906", "weak2-restyle-source-0.png", "weak2-restyle-realistic-0.png", True),
    ("partscheck-20261122-1924", "weak2-restyle-source-0.png", "weak2-restyle-realistic-0.png", False),
    ("partscheck-20261122-0107", "edit-source-0.png", "restyle-as-anime-0.png", True),
    ("partscheck-20261122-0238", "edit-source-0.png", "restyle-as-anime-0.png", True),
    ("partscheck-20261122-0308", "edit-source-0.png", "restyle-as-anime-0.png", True),
    ("partscheck-20261122-0326", "edit-source-0.png", "restyle-as-anime-0.png", True),
    ("partscheck-20261122-0336", "edit-source-0.png", "restyle-as-anime-0.png", True)]


def check_weak_places(c: Check) -> None:
    """How alike the place is before and after a restyle, by SigLIP 2 (whole picture, and the edges only, where
    the place shows around the people), on earlier made-up restyles Claude looked at."""
    from PIL import Image
    from .checks import measures as m
    store = c.app.check_models

    def edges(img):
        w, h = img.size
        out = img.copy()
        out.paste((127, 127, 127), (int(w * 0.25), int(h * 0.15), int(w * 0.75), h))   # the middle, where people stand
        return out
    same, moved = [], []
    for folder, src, res, ok in RESTYLE_LABELS:
        a, b = c.app.paths.logs / folder / src, c.app.paths.logs / folder / res
        if not (a.is_file() and b.is_file()):
            continue
        ia, ib = m.load_rgb(a), m.load_rgb(b)
        whole = float(m.image_vector(ia, store) @ m.image_vector(ib, store))
        rim = float(m.image_vector(edges(ia), store) @ m.image_vector(edges(ib), store))
        (same if ok else moved).append((round(whole, 3), round(rim, 3)))
        c.note(f"Place {folder[-4:]} {res[:30]}", f"{'same place' if ok else 'MOVED'}: whole {whole:.3f}, edges {rim:.3f}")
    store.release()
    if same and moved:
        for k, name in ((0, "whole"), (1, "edges")):
            c.record(f"SigLIP ({name}) tells a moved scene from a kept one", min(s[k] for s in same) > max(x[k] for x in moved),
                     f"kept {min(s[k] for s in same):.3f}..{max(s[k] for s in same):.3f}; moved {min(x[k] for x in moved):.3f}..{max(x[k] for x in moved):.3f}")


CHECKS.update({"characters_more": check_characters_more, "edits_more": check_edits_more, "video_more": check_video_more,
               "timeline_more": check_timeline_more, "voices_more": check_voices_more, "design_more": check_design_more,
               "cleanup_more": check_cleanup_more, "weak_try": check_weak_try, "weak_repeats": check_weak_repeats,
               "weak_spots": check_weak_spots, "weak_places": check_weak_places})
