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
        t = Timeline.load(c.app, t.data["id"])   # the render before saved its export into it: the latest version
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


CHECKS.update({"characters_more": check_characters_more, "edits_more": check_edits_more, "video_more": check_video_more,
               "timeline_more": check_timeline_more, "voices_more": check_voices_more, "design_more": check_design_more,
               "cleanup_more": check_cleanup_more, "weak_spots": check_weak_spots})


def design_files(say=print) -> int:
    """3D exports on a made-up design in a test copy of Vyru: the Blender file and the STL with every part joined
    into one solid (no rendering, nothing on the graphics card). Reports the STL's triangles and size."""
    import copy
    import struct
    from . import layout3d as L
    from .realcheck import sandbox_app
    app = sandbox_app("designfiles")
    spec = L.build_spec(copy.deepcopy(next(e["answer"] for e in L.EXAMPLES if e["answer"]["kind"] == "towel ring")),
                        {"width": 180, "depth": 60, "height": 220})
    did = app.library.add("place", "Made-up towel ring", data={"spec": spec, "history": [], "what": "a towel ring"},
                          tags=["design", "3d"])
    bad = 0
    for kind in ("blender", "stl"):
        jid = app.jobs.create(f"export {kind}", [{"name": "Export", "block": "design3d.export", "params": {"design": did, "kind": kind}}],
                              "light", start_now=True)
        t0 = time.time()
        app.runner.run_next()
        job = app.jobs.get(jid)
        if job["state"] != "done":
            say(f"{kind}: FAILED — {job['error_plain']}")
            bad += 1
            continue
        path = Path(job["steps"][0]["result"]["export"])
        line = f"{kind}: ok in {time.time() - t0:.0f} s, {path.name}, {path.stat().st_size / 1024:.0f} KB"
        if kind == "stl":
            data = path.read_bytes()
            tris = struct.unpack("<I", data[80:84])[0] if not data.startswith(b"solid") else data.count(b"facet normal")
            line += f", {tris} triangles"
        say(line)
    return 1 if bad else 0


DESIGN_LOOK = [
    ("a made-up tall clay vase with a round belly, a narrow neck and a thin flared lip", {"width": "16 cm", "depth": "16 cm", "height": "32 cm"}),
    ("a made-up chrome towel ring for a bathroom wall: a round wall plate, a short arm and a ring hanging from it", {"width": "18 cm", "depth": "7 cm", "height": "22 cm"}),
    ("a made-up white coffee mug with a round body and a small handle on its right side", {"width": "12 cm", "depth": "9 cm", "height": "10 cm"}),
    ("a made-up wooden nightstand with four legs, a top and one drawer with a knob", {"width": "45 cm", "depth": "35 cm", "height": "55 cm"}),
]


def design_look(say=print) -> int:
    """The 3D review's designs, built the new way (Gemma names parts and relations, Vyru does the numbers, Gemma looks
    at the render), in a test copy of Vyru. The first picture of each is copied to logs\\design-look-<time> to look at."""
    import shutil
    from .realcheck import sandbox_app
    app = sandbox_app("designlook")
    out = app.paths.root / "logs" / f"design-look-{time.strftime('%Y%m%d-%H%M')}"
    out.mkdir(parents=True, exist_ok=True)
    bad = 0
    for k, (what, sizes) in enumerate(DESIGN_LOOK, 1):
        jid = app.jobs.create(f"design {k}", [{"name": "Build", "block": "design3d.build", "params": {"what": what, **sizes}}],
                              "standard", start_now=True)
        t0 = time.time()
        app.runner.run_next()
        job = app.jobs.get(jid)
        if job["state"] != "done":
            say(f"FAIL  {k}. {what[:50]} — {job['error_plain']}")
            bad += 1
            continue
        res = job["steps"][0]["result"]
        item = app.library.get(res["design"])
        chk = item["data"].get("checked") or {}
        looked = "; ".join(f"{'yes' if a['ok'] else 'NO'}: {a['question']}" for a in chk.get("looked") or [])
        say(f"{'PASS' if not chk.get('left') else 'FAIL'}  {k}. {what[:60]} — {time.time() - t0:.0f} s, parts "
            + ", ".join(f"{p['name']} {p['shape']}" for p in res["parts"]) + f"; left {chk.get('left') or 'none'}")
        say(f"INFO  look: {looked or 'none'}; Gemma fixed: {item['data'].get('fixed') or '-'}")
        say("INFO  relations: " + json.dumps(item["data"]["spec"].get("relations") or [])[:600])
        for n, f in enumerate(item["files"].get("view") or []):
            shutil.copyfile(f, out / f"design{k}_view{n + 1}.png")
        bad += bool(chk.get("left"))
    say(f"Pictures: {out}")
    return 1 if bad else 0


def small_tests(say=print, parts=("home", "books", "videos", "mic", "person")) -> int:
    """A small real test of what only ran with stand-ins (asked for 23 Nov 2026): Home from a typed request, a short
    Book (plan + one chapter + Word/PDF), Videos (Gemma edits, Save for phone), the microphone (a spoken made-up line
    heard back), and a person in 3D (MPFB). Made-up material only, in a test copy of Vyru wiped afterwards; the pictures
    are copied to logs\\small-tests-<time> to look at."""
    import shutil
    from pathlib import Path as _P
    from .realcheck import sandbox_app
    from .server import route
    app = sandbox_app("smalltests")
    out = app.paths.root / "logs" / f"small-tests-{time.strftime('%Y%m%d-%H%M')}"
    out.mkdir(parents=True, exist_ok=True)
    bad = 0

    def api(method, path, body=None):
        return route(app, method, "/api/" + path, {}, body or {})

    def run(jid, limit=3600):
        t0 = time.time()
        while time.time() - t0 < limit:
            job = app.jobs.get(jid)
            if job["state"] in ("done", "failed", "stopped"):
                return job, time.time() - t0
            if not app.runner.run_next():
                time.sleep(1)
        return app.jobs.get(jid), time.time() - t0

    def files_of(job):
        return [f for s in job["steps"] for f in ((s.get("result") or {}).get("files") or [])]

    def items_of(job):
        return [i for s in job["steps"] for i in ((s.get("result") or {}).get("items") or [])]

    def report(ok, text):
        nonlocal bad
        bad += 0 if ok else 1
        say(f"{'PASS' if ok else 'FAIL'}  {text}")

    pid = api("POST", "projects", {"name": "Made-up small test"})["id"]
    picture = None
    # 1. Home: a typed request, the plan Gemma makes, Start, the picture
    try:
        if "home" not in parts and "videos" not in parts:
            raise LookupError
        t0 = time.time()
        plan = api("POST", "guide/plan", {"text": "a made-up red lighthouse on a rocky island at sunset", "type": "Picture"})
        asked = [q["text"] for q in plan.get("questions") or []]
        for q in plan.get("questions") or []:
            plan = api("POST", "guide/answer", {"plan": plan["id"], "key": q["key"], "you_choose": True})
        say(f"INFO  Home plan in {time.time() - t0:.0f} s: {plan.get('title') or plan.get('template')}; asked {asked or 'nothing'}; "
            f"time shown {plan.get('estimate_s')} s")
        jid = api("POST", "guide/approve", {"plan": plan["id"], "project": pid, "start_now": True})["job"]
        job, secs = run(jid)
        picture = (items_of(job) or [None])[0]
        pics = [f for f in files_of(job) if f.lower().endswith((".png", ".jpg", ".webp"))]
        if pics:
            shutil.copyfile(pics[0], out / "home_picture.png")
        report(job["state"] == "done" and bool(pics), f"Home: picture made in {secs:.0f} s ({job['state']}{': ' + str(job.get('error_plain')) if job['state'] != 'done' else ''})")
    except LookupError:
        pass
    except Exception as e:  # noqa: BLE001
        report(False, f"Home: {type(e).__name__}: {str(e)[:200]}")
    # 2. Books: a made-up book, Gemma's plan and three questions, one chapter, Word and PDF
    try:
        if "books" not in parts:
            raise LookupError
        bid = api("POST", "books", {"title": "Made-up Lantern Keeper", "about": "A made-up lantern keeper in a small harbour town "
                                    "finds a lamp that shows ships that sank years ago."})["id"]
        job, secs = run(api("POST", f"books/{bid}/plan")["job"])
        story = app.story(bid).story()
        report(job["state"] == "done" and bool(story.get("guide")), f"Books: Gemma's plan in {secs:.0f} s; world: {str((story.get('guide') or {}).get('world'))[:120]}")
        api("POST", f"books/{bid}/answers", {"ending": "She lets the lamp go out", "change": "not sure yet", "turn": "The lamp shows her own boat"})
        job, secs = run(api("POST", f"books/{bid}/write", {"count": 1})["job"])
        store = app.story(bid)
        text = store.chapter_text(1) if 1 in store.chapter_numbers() else ""
        words = len(text.split())
        (out / "book_chapter1.txt").write_text(text, encoding="utf-8")
        report(job["state"] == "done" and words > 600, f"Books: chapter 1 written in {secs:.0f} s, {words} words")
        for fmt in ("word", "pdf"):
            p = _P(api("POST", f"books/{bid}/export", {"format": fmt})["path"])
            report(p.is_file() and p.stat().st_size > 2000, f"Books: {fmt} export {p.name}, {p.stat().st_size / 1024:.0f} KB")
    except LookupError:
        pass
    except Exception as e:  # noqa: BLE001
        report(False, f"Books: {type(e).__name__}: {str(e)[:200]}")
    # 3. Videos: a video from the picture, Gemma edits it from words, Save for phone
    try:
        if "videos" not in parts:
            raise LookupError
        if not picture:
            raise RuntimeError("no picture from the Home test")
        v = api("POST", "videos", {"name": "Made-up lighthouse", "project": pid, "add": [picture, picture]})
        t0 = time.time()
        r = api("POST", f"videos/{v['id']}/ask", {"text": "fade everything in slowly and add the title 'The Made-up Light' at the start"})
        clips = r.get("tracks", [{}])[0].get("clips", []) if "tracks" in r else []
        titles = [c for tr in r.get("tracks") or [] if tr["kind"] == "titles" for c in tr["clips"]]
        say(f"INFO  Videos ask in {time.time() - t0:.0f} s: reply {r.get('reply')!r}; question {r.get('question')}; notes {r.get('notes')}")
        report(bool(titles) and all(c.get("fade_in", 0) > 0 for c in clips), f"Videos: Gemma's edit — {len(titles)} title(s), fades {[c.get('fade_in') for c in clips]}")
        u = api("POST", f"videos/{v['id']}/undo")
        report(not [c for tr in u["tracks"] if tr["kind"] == "titles" for c in tr["clips"]], "Videos: one Undo takes the whole request back")
        api("POST", f"videos/{v['id']}/redo")
        job, secs = run(api("POST", f"videos/{v['id']}/save", {"shape": "vertical"})["job"])
        mp4 = [f for f in files_of(job) if f.endswith(".mp4")]
        report(job["state"] == "done" and bool(mp4), f"Videos: saved for phone in {secs:.0f} s: {_P(mp4[0]).name if mp4 else job.get('error_plain')}")
        if mp4:
            shutil.copyfile(mp4[0], out / "video_phone.mp4")
    except LookupError:
        pass
    except Exception as e:  # noqa: BLE001
        report(False, f"Videos: {type(e).__name__}: {str(e)[:200]}")
    # 4. Microphone: a made-up line spoken by Vyru's voice, then heard by the speech model
    try:
        if "mic" not in parts:
            raise LookupError
        line = "Draw a made-up red lighthouse on a rocky island at sunset."
        job, secs = run(app.jobs.create("speak", [{"name": "Speak", "block": "audio.voice", "params": {"text": line}}], "standard", start_now=True))
        wav = [f for f in files_of(job) if f.lower().endswith((".wav", ".mp3", ".flac"))]
        if not wav:
            raise RuntimeError(f"no voice line ({job['state']}: {job.get('error_plain')})")
        from . import speech
        t0 = time.time()
        heard = speech.hear(app, _P(wav[0]).read_bytes())
        got = str(heard.get("text") or "")
        want = set(w.strip(".,").lower() for w in line.split())
        hit = len(want & set(w.strip(".,").lower() for w in got.split())) / len(want)
        report(hit >= 0.8, f"Microphone: heard {got!r} in {time.time() - t0:.0f} s ({hit:.0%} of the words)")
    except LookupError:
        pass
    except Exception as e:  # noqa: BLE001
        report(False, f"Microphone: {type(e).__name__}: {str(e)[:200]}")
    # 5. People in 3D: an MPFB body from words, for panels
    try:
        if "person" not in parts:
            raise LookupError
        from .design_api import mpfb_status
        if not mpfb_status(app)["installed"]:
            raise RuntimeError("MPFB isn't set up yet")
        r = api("POST", "designs/person", {"what": "a made-up tall woman in her thirties with her arms crossed", "use": "panels", "project": pid})
        job, secs = run(r["job"])
        stills = [f for f in files_of(job) if f.endswith(".png")]
        for k, f in enumerate(stills[:4]):
            shutil.copyfile(f, out / f"person_{k + 1}.png")
        report(job["state"] == "done" and len(stills) >= 4, f"People in 3D: {len(stills)} pictures in {secs:.0f} s ({job['state']}{': ' + str(job.get('error_plain')) if job['state'] != 'done' else ''})")
    except LookupError:
        pass
    except Exception as e:  # noqa: BLE001
        report(False, f"People in 3D: {type(e).__name__}: {str(e)[:200]}")
    # 6. Carry on: a made-up video of two made-up people with a black last second (the real case of 23 Nov 2026),
    #    carried on from a time inside it for 10 seconds, typed in words; then a time alone, which asks
    try:
        if "carry" not in parts:
            raise LookupError
        _carry_test(app, api, run, files_of, items_of, report, say, out, pid)
    except LookupError:
        pass
    except Exception as e:  # noqa: BLE001
        report(False, f"Carry on: {type(e).__name__}: {str(e)[:300]}")
    # 7. The people of a made-up video already made by part 6 (quick: no new video)
    try:
        if "people" not in parts:
            raise LookupError
        from . import video_people as vp
        made = sorted((app.paths.root / "logs").glob("small-tests-*/carry_upload.mp4"))
        if not made:
            raise RuntimeError("no made-up upload from an earlier carry-on test")
        t0 = time.time()
        people = vp.people_of_video(app, made[-1], 4.0, None)
        for p in people["people"]:
            shutil.copyfile(p["sheet"], out / f"people_{p['name'].lower().replace(' ', '_')}_sheet.png")
        report(sum(1 for p in people["people"] if p["in_scene"]) == 2, f"People: {len(people['people'])} found in {made[-1].parent.name}\\{made[-1].name} "
               f"({sum(1 for p in people['people'] if p['in_scene'])} in the scene) in {time.time() - t0:.0f} s")
    except LookupError:
        pass
    except Exception as e:  # noqa: BLE001
        report(False, f"People: {type(e).__name__}: {str(e)[:300]}")
    # 8. Everyday videos with real Gemma (24 Nov 2026): more scenes after a clip asks or carries on (never new people
    #    unasked); a long carry-on request is ONE job; deleting the project takes its video and stops the job
    try:
        if "everyday" not in parts:
            raise LookupError
        made = sorted((app.paths.root / "logs").glob("small-tests-*/carry_upload.mp4"))
        if not made:
            raise RuntimeError("no made-up upload from an earlier carry-on test")
        ep = api("POST", "projects", {"name": "Made-up everyday test"})["id"]
        up = app.library.add("result", "Made-up cafe pair", files={"video": [str(made[-1])]}, recipe={"uploaded": made[-1].name},
                             tags=["uploaded", "video"], project_id=ep)
        v = api("POST", "videos", {"name": "Made-up cafe", "project": ep, "add": [up]})
        t0 = time.time()
        r = api("POST", f"videos/{v['id']}/ask", {"text": "add more scenes where they finish their drinks and leave"})
        kinds = [x.get("op") for x in r.get("steps") or []]
        asked = [c.get("label") if isinstance(c, dict) else c for c in ((r.get("question") or {}).get("choices") or [])]
        report(bool(asked and asked[0].startswith("Carry on from")) or (kinds and all(k == "carry_on" for k in kinds)),
               f"Everyday: more scenes after a clip in {time.time() - t0:.0f} s — asked {asked or 'nothing'}, steps {kinds}")
        t0 = time.time()
        r = api("POST", f"videos/{v['id']}/ask", {"text": "carry on with them walking out of the cafe into the street for 30 seconds"})
        plan = r.get("plan") or {}
        say(f"INFO  Everyday: carry-on plan in {time.time() - t0:.0f} s — {plan.get('scenes')}; from {plan.get('from')}, "
            f"goes {plan.get('where')}, sound {plan.get('sound')}; question {r.get('question')}")
        steps = r.get("steps") or (((r.get("question") or {}).get("choices") or [{}])[0].get("steps") if r.get("question") else [])
        before = len(app.jobs.list())
        d = api("POST", f"videos/{v['id']}/do", {"steps": steps, "title": "carry on 30 s"})
        jobs = d.get("jobs") or []
        blocks = [s0["block"] for s0 in app.jobs.get(jobs[0])["steps"]] if jobs else []
        report(len(jobs) == 1 and len(app.jobs.list()) == before + 1 and bool(d.get("pending")),
               f"Everyday: one request, {len(jobs)} job ({blocks}); shown on the video: {[x['title'] for x in d.get('pending') or []]}")
        api("POST", f"projects/{ep}/delete", {"name": "Made-up everyday test"})
        listed = [x["id"] for x in route(app, "GET", "/api/videos", {"all": ["1"]}, {})["in_progress"]]
        report(v["id"] not in listed and (not jobs or app.jobs.get(jobs[0])["state"] == "stopped"),
               f"Everyday: project deleted — its video {'gone' if v['id'] not in listed else 'STILL LISTED'}, its job "
               f"{app.jobs.get(jobs[0])['state'] if jobs else 'none'}")
    except LookupError:
        pass
    except Exception as e:  # noqa: BLE001
        report(False, f"Everyday: {type(e).__name__}: {str(e)[:300]}")
    # 10. The carry-on fixes of 25 Nov 2026 (made-up only): an animated still, two close-ups and three carry-ons
    #     ("carry_fixes" for all of them, or "carry_fixes:closeups", "carry_fixes:chain", "carry_fixes:still")
    try:
        picked = [p.split(":", 1)[1] for p in parts if p.startswith("carry_fixes:")]
        if "carry_fixes" not in parts and not picked:
            raise LookupError
        _carry_fixes_test(app, api, run, files_of, items_of, report, say, out, pid,
                          **({"scenes": tuple(picked)} if picked else {}))
    except LookupError:
        pass
    except Exception as e:  # noqa: BLE001
        report(False, f"Carry-on fixes: {type(e).__name__}: {str(e)[:300]}")
    # 11. The characters build, tests first (agreed 25 Nov 2026; made-up only): a cartoon character, a dog and a
    #     creature carried on, a whole-body measure against a lookalike, and H3 pieces with their ends pinned
    #     ("characters" for all of them, or "characters:cartoon", ":dog", ":creature", ":anchors")
    try:
        picked = [p.split(":", 1)[1] for p in parts if p.startswith("characters:")]
        if "characters" not in parts and not picked:
            raise LookupError
        from .realcheck5 import characters_test
        characters_test(app, api, run, files_of, items_of, report, say, out, pid,
                        **({"scenes": tuple(picked)} if picked else {}))
    except LookupError:
        pass
    except Exception as e:  # noqa: BLE001
        report(False, f"Characters: {type(e).__name__}: {str(e)[:300]}")
    # 12. The fix build of 26 Nov 2026 ("fixes" for all, or "fixes:plan", "fixes:webtoon", "fixes:video")
    try:
        picked = [p.split(":", 1)[1] for p in parts if p.startswith("fixes:")]
        if "fixes" not in parts and not picked:
            raise LookupError
        from .realcheck6 import fixes_test
        fixes_test(app, api, run, files_of, items_of, report, say, out, pid,
                   **({"scenes": tuple(picked)} if picked else {}))
    except LookupError:
        pass
    except Exception as e:  # noqa: BLE001
        report(False, f"Fixes: {type(e).__name__}: {str(e)[:300]}")
    # 9. Wan 2.2 beside MiniMax H3 (24 Nov 2026): the same made-up still made into 5 s by each, then a 5 s carry-on
    #    with Wan; time, size, sharpness at the same screen size, and whether the faces stay the people's
    try:
        if "wan" not in parts:
            raise LookupError
        _wan_test(app, api, run, files_of, items_of, report, say, out)
    except LookupError:
        pass
    except Exception as e:  # noqa: BLE001
        report(False, f"Wan 2.2: {type(e).__name__}: {str(e)[:300]}")
    say(f"Files: {out}")
    return 1 if bad else 0


def _carry_test(app, api, run, files_of, items_of, report, say, out, pid) -> None:
    import shutil
    from pathlib import Path as _P
    from . import media
    from . import video_people as vp
    t0 = time.time()
    job, secs = run(app.jobs.create("made-up pair", [{"name": "Draw", "block": "image.draw", "params": {
        "prompt": "a realistic photo of two made-up people at a small cafe table by a window, waist up: a woman in her "
                  "thirties with short copper-red hair in a dark green jacket on the left, and an older man with a short "
                  "grey beard and round glasses in a navy sweater on the right, each holding a glass, daylight",
        "style": "realistic", "people": 2, "shape": "landscape"}}], "standard", project_id=pid, start_now=True))
    still = (items_of(job) or [None])[0]
    if job["state"] != "done" or not still:
        raise RuntimeError(f"no made-up picture ({job['state']}: {job.get('error_plain')})")
    job, secs = run(app.jobs.create("made-up clip", [{"name": "Animate", "block": "video.animate", "params": {
        "image": still, "motion": "they talk and smile at each other", "seconds": 5}}], "heavy", project_id=pid, start_now=True))
    clip = next((f for f in files_of(job) if f.endswith(".mp4")), None)
    if job["state"] != "done" or not clip:
        raise RuntimeError(f"no made-up clip ({job['state']}: {job.get('error_plain')})")
    info = media.probe(app, _P(clip))
    work = app.paths.cache / "carry_test"
    work.mkdir(parents=True, exist_ok=True)
    black = work / "black.mp4"
    media.run_ffmpeg(app, ["-f", "lavfi", "-i", f"color=black:size={info['width']}x{info['height']}:rate=24:duration=1",
                           "-pix_fmt", "yuv420p", str(black)])
    joined0 = media.join_clips(app, [_P(clip), black], work / "made_up_joined.mp4", work / "join")
    # its own made-up background sound: a 523 Hz hum over soft noise, so the new part's sound can be told apart from
    # anything the video model makes up (24 Nov 2026: carried-on parts use the video's own background sound)
    length = media.probe(app, joined0)["duration"]
    hum = work / "made_up_hum.wav"
    media.run_ffmpeg(app, ["-f", "lavfi", "-i", f"sine=frequency=523:duration={length:.2f}:sample_rate=48000",
                           "-f", "lavfi", "-i", f"anoisesrc=color=pink:amplitude=0.02:duration={length:.2f}:sample_rate=48000",
                           "-filter_complex", "[0:a]volume=0.3[a];[a][1:a]amix=inputs=2:normalize=0", "-ac", "2", str(hum)])
    upload = media.replace_audio(app, joined0, hum, work / "made_up_upload.mp4")
    iid = app.library.add("result", "Made-up upload", files={"video": [str(upload)]}, recipe={"uploaded": "made_up_upload.mp4"},
                          tags=["uploaded", "video"], project_id=pid)
    shutil.copyfile(upload, out / "carry_upload.mp4")
    say(f"INFO  Carry on: made-up upload of {media.probe(app, upload)['duration']:.1f} s ready in {time.time() - t0:.0f} s")
    # a time alone: Vyru asks what happens next, with the frame and Gemma's ideas
    t1 = time.time()
    q = api("POST", f"library/{iid}/carry_on", {"motion": "cut the video at 0:03", "seconds": 5})
    report("question" in q and q.get("at") == 3.0, f"Carry on: a time alone asks — {(q.get('question') or {}).get('text')!r}, "
           f"ideas {(q.get('question') or {}).get('choices')}, at {q.get('at')} ({time.time() - t1:.0f} s)")
    # time, length and what happens, all typed
    t1 = time.time()
    r = api("POST", f"library/{iid}/carry_on", {"motion": "from 0:04 they clink their glasses and laugh, for 10 seconds", "seconds": 5})
    if "job" not in r:
        raise RuntimeError(f"asked instead of starting: {r}")
    params = app.jobs.get(r["job"])["steps"][0]["params"]
    report(params.get("start_at") == 4.0 and params.get("seconds") == 10.0 and "clink" in str(params.get("motion")),
           f"Carry on: Gemma read the box in {time.time() - t1:.0f} s — start {params.get('start_at')}, {params.get('seconds')} s, "
           f"what {params.get('motion')!r}")
    job, secs = run(r["job"], limit=4 * 3600)
    res = (job["steps"][0].get("result") or {})
    files = res.get("files") or []
    if job["state"] != "done" or len(files) < 2:
        raise RuntimeError(f"the carry-on didn't finish ({job['state']}: {job.get('error_plain')})")
    new, joined = _P(files[0]), _P(files[1])
    shutil.copyfile(new, out / "carry_new_part.mp4")
    shutil.copyfile(joined, out / "carry_joined.mp4")
    item = app.library.get(res["items"][0])
    rec = item["recipe"]
    nd, jd = media.probe(app, new)["duration"], media.probe(app, joined)["duration"]
    report(abs(res.get("started_at", 0) - 4.0) < 0.2 and abs(jd - (res.get("started_at", 0) + nd)) < 0.5,
           f"Carry on: started at {res.get('started_at')} s; new part {nd:.1f} s in {rec.get('pieces')} pieces; joined {jd:.1f} s; "
           f"made in {secs / 60:.0f} min")
    people = vp.people_of_video(app, upload, 4.0, None)
    for p in people["people"]:
        shutil.copyfile(p["sheet"], out / f"carry_{p['name'].lower().replace(' ', '_')}_sheet.png")
    if _P(people.get("folder", "")).joinpath("moments.jpg").is_file():
        shutil.copyfile(_P(people["folder"]) / "moments.jpg", out / "carry_moments.jpg")
    # the two made-up people at the table; people seen only in the background (other guests) don't count
    report(sum(1 for p in people["people"] if p["in_scene"]) == 2, f"Carry on: people found {len(people['people'])} "
           f"({sum(1 for p in people['people'] if p['in_scene'])} in the scene), style {people['style']}, "
           f"{len(people['frames'])} pictures in {people['seconds']} s")
    details = rec.get("details") or {}
    (out / "carry_details.json").write_text(json.dumps({"details": details, "beats": rec.get("beats")}, indent=1), encoding="utf-8")
    report(bool(details.get("people")) and bool(details.get("place")), f"Carry on: Gemma's details — place {details.get('place')!r}; "
           f"people {details.get('people')}; look {details.get('look')!r}")
    checks = (item.get("data") or {}).get("checks") or {}
    report("review" not in item["tags"], f"Carry on: the people check — ok {checks.get('ok')}, tries {checks.get('tries')}, "
           f"why {checks.get('why')}")
    frames = media.sample_frames(app, joined, work / "joined_frames", n=8)
    vp.contact_sheet(frames, out / "carry_joined_frames.jpg", width=384, columns=4)
    hum_new, hum_old = _hum_share(app, new, work / "new_sound.wav"), _hum_share(app, upload, work / "old_sound.wav")
    report(hum_new > 0.5 * hum_old and hum_new > 0.05, f"Carry on: the new part has the video's own background sound — the "
           f"made-up 523 Hz hum is {hum_new:.0%} of its sound ({hum_old:.0%} in the upload); sound setting "
           f"{app.settings.get('carry_on_sound')}")


def _carry_fixes_test(app, api, run, files_of, items_of, report, say, out, pid,
                      scenes=("still", "closeups", "chain")) -> None:
    """The carry-on fixes of 25 Nov 2026, on made-up material only (the made-up cafe pair of the earlier carry-on
    tests, and a made-up baby picture): an animated still that must stay one person; "zoom out, show the two people"
    from a close-up with one face and from a close-up of bodies and hands; three carry-ons in a row of 10 s each.
    Reports what Vyru's own checks said, and measures on its own how close the faces stay to the made-up upload; the
    pictures go to the logs folder for Claude to look at."""
    import shutil
    from pathlib import Path as _P
    from . import media
    from . import video_people as vp
    from .checks import measures as m
    made = sorted((app.paths.root / "logs").glob("small-tests-*/carry_upload.mp4"))
    if not made:
        raise RuntimeError("no made-up upload from an earlier carry-on test")
    work = app.paths.cache / "carry_fixes"
    work.mkdir(parents=True, exist_ok=True)
    upload = work / "made_up_upload.mp4"
    shutil.copyfile(made[-1], upload)
    info = media.probe(app, upload)
    W, H = int(info["width"]), int(info["height"])
    store = app.check_models
    t0 = time.time()
    people0 = vp.people_of_video(app, upload, 5.0, None)
    names = [p["name"] for p in people0["people"] if p["in_scene"]]
    say(f"INFO  Made-up upload: {info['duration']:.1f} s, {W}x{H}; people {[(p['name'], p['in_scene'], p['seen']) for p in people0['people']]}; "
        f"looks {[{k: v for k, v in (p.get('look') or {}).items() if k != 'torso'} for p in people0['people']]} ({time.time() - t0:.0f} s)")

    def segment(video, a, b, name):
        seg = work / f"{name}.mp4"
        media.run_ffmpeg(app, ["-ss", f"{a:.3f}", "-t", f"{max(0.5, b - a):.3f}", "-i", str(video), "-an", "-c:v", "libx264",
                               "-pix_fmt", "yuv420p", str(seg)])
        return seg

    def measure(video, name, n=8):
        """Frames of a clip against the made-up pair of the upload: likeness per person, frames with both, strangers."""
        frames = media.sample_frames(app, video, work / f"frames_{name}", n=n)
        rep = vp.check_frames(app, frames, people0, None, None, end_matters=False)
        like = {}
        for r in rep["rows"]:
            for who, s in r["scores"].items():
                if who != "someone else":
                    like.setdefault(who, []).append(s)
        both = sum(1 for r in rep["rows"] if all(x in r["scores"] for x in names))
        skins = [r["measures"].get(x, {}).get("skin") for r in rep["rows"] for x in names if r["measures"].get(x, {}).get("skin") is not None]
        bodies = [r["measures"].get(x, {}).get("body") for r in rep["rows"] for x in names if r["measures"].get(x, {}).get("body") is not None]
        vp.contact_sheet(frames, out / f"cf_{name}.jpg", width=384, columns=4)
        return {"like": {k: round(sum(v) / len(v), 3) for k, v in like.items()}, "seen": {k: len(v) for k, v in like.items()},
                "both": both, "frames": len(frames), "strangers": sum(r["unknown"] for r in rep["rows"]),
                "changed": sum(1 for r in rep["rows"] if r["changed"]),
                "skin_max": round(max(skins), 1) if skins else None, "body_min": round(min(bodies), 3) if bodies else None}

    def hum(video, out_file):
        length = media.probe(app, video)["duration"]
        wav = work / f"{out_file.stem}_hum.wav"
        media.run_ffmpeg(app, ["-f", "lavfi", "-i", f"sine=frequency=523:duration={length:.2f}:sample_rate=48000",
                               "-f", "lavfi", "-i", f"anoisesrc=color=pink:amplitude=0.02:duration={length:.2f}:sample_rate=48000",
                               "-filter_complex", "[0:a]volume=0.3[a];[a][1:a]amix=inputs=2:normalize=0", "-ac", "2", str(wav)])
        return media.replace_audio(app, video, wav, out_file)

    def events(jid):
        found = []
        for f in sorted(app.paths.logs.glob("vyru-*.log")):
            for line in f.read_text(encoding="utf-8", errors="replace").splitlines():
                if f'"job": "{jid}"' in line and any(f'"event": "{e}"' in line for e in (
                        "carry_start", "fresh_start", "fresh_start_skipped", "carry_on_check", "video_check", "reanchored",
                        "reanchor_skipped", "carry_ready")):
                    found.append(json.loads(line))
        with open(out / "cf_events.jsonl", "a", encoding="utf-8") as fh:
            for e in found:
                fh.write(json.dumps(e) + "\n")
        return found

    base = measure(segment(upload, 0.0, 5.0, "upload_part"), "0_upload")
    say(f"INFO  The upload itself against its own people (the baseline): {base}")

    # 1. an animated still stays one person (the real case of 24 Nov 2026: a photo of a baby blinking got a woman
    #    added and its colours changed, and the clip passed)
    try:
        if "still" not in scenes:
            raise LookupError
        job, secs = run(app.jobs.create("made-up baby", [{"name": "Draw", "block": "image.draw", "params": {
            "prompt": "a realistic photo of a made-up baby lying on a soft cream blanket, looking up at the camera, "
                      "close-up, soft daylight", "style": "realistic", "people": 1, "shape": "landscape"}}], "standard",
            project_id=pid, start_now=True))
        still = (items_of(job) or [None])[0]
        pic = next((f for f in files_of(job) if f.lower().endswith((".png", ".jpg", ".webp"))), None)
        if job["state"] != "done" or not still:
            raise RuntimeError(f"no made-up picture ({job['state']}: {job.get('error_plain')})")
        shutil.copyfile(pic, out / "cf_1_still.png")
        job, secs = run(app.jobs.create("made-up blink", [{"name": "Animate", "block": "video.animate", "params": {
            "image": still, "motion": "the baby blinking", "seconds": 5}}], "heavy", project_id=pid, start_now=True))
        clip = next((f for f in files_of(job) if f.endswith(".mp4")), None)
        if job["state"] != "done" or not clip:
            raise RuntimeError(f"no clip ({job['state']}: {job.get('error_plain')})")
        shutil.copyfile(clip, out / "cf_1_blink.mp4")
        item = app.library.get((items_of(job) or [""])[0]) or {}
        checks = (item.get("data") or {}).get("checks") or {}
        frames = media.sample_frames(app, _P(clip), work / "frames_blink", n=12)
        vp.contact_sheet(frames, out / "cf_1_blink.jpg", width=384, columns=4)
        start_cast = vp.frame_cast(m.load_rgb(pic))
        mains = [vp.main_people(app, m.load_rgb(f), "realistic") for f in frames]
        big = [sum(1 for x in m.faces(m.load_rgb(f), store, conf=0.6) if min(x["box"][2] - x["box"][0], x["box"][3] - x["box"][1]) >= 80)
               for f in frames]
        shift = max(float(((vp.frame_cast(m.load_rgb(f)) - start_cast) ** 2).sum() ** 0.5) for f in frames)
        alone = max(m_ or 0 for m_ in mains) <= 1 and max(big) <= 1
        flagged = "review" in (item.get("tags") or [])
        report(alone or flagged, f"Animated still: {secs / 60:.1f} min, tries {checks.get('tries')}; people per frame {mains}, "
               f"big faces {big}, most colour shift {shift:.1f}; Vyru's check ok {checks.get('ok')} {checks.get('why')}"
               + ("" if alone else " — someone else appeared" + (", and Vyru caught it" if flagged else ", and Vyru MISSED it")))
    except LookupError:
        pass
    except Exception as e:  # noqa: BLE001
        report(False, f"Animated still: {type(e).__name__}: {str(e)[:300]}")

    # 2 and 3. "zoom out, show the two people" from a close-up: one with one face and the other person's shoulder,
    #    one of bodies and hands only (the real cases of 24 Nov 2026: different people came back)
    frame = work / "at_4_5.png"
    media.run_ffmpeg(app, ["-ss", "4.5", "-i", str(upload), "-frames:v", "1", str(frame)])
    img = m.load_rgb(frame)
    pair = sorted((f["box"] for f in m.faces(img, store, conf=0.6) if f["box"][3] - f["box"][1] >= 80), key=lambda b: b[0])
    if len(pair) < 2:
        report(False, f"Close-ups: the pair's faces weren't found in the upload ({pair})")
        pair = []
    crops = []
    if pair and "closeups" in scenes:
        left, right = pair[0], pair[-1]
        w = (right[0] - 10) // 2 * 2
        h = int(round(w * H / W)) // 2 * 2
        cy = (left[1] + left[3]) / 2
        y0 = int(min(max(0, cy - 0.45 * h), H - h))
        crops.append(("2_one_face", (0, y0, w, y0 + h), "just zoom out, show the two people"))
        y0 = int(max(left[3], right[3]) + 12)
        h = (H - y0) // 2 * 2
        w = int(round(h * W / H)) // 2 * 2
        x0 = int(min(max(0, W / 2 - w / 2), W - w))
        crops.append(("3_hands", (x0, y0, x0 + w, y0 + h), "zoom out, show the two people"))
    for name, (x0, y0, x1, y1), text in crops:
        try:
            full, close = work / f"{name}_full.mp4", work / f"{name}_close.mp4"
            media.run_ffmpeg(app, ["-t", "4.5", "-i", str(upload), "-an", "-c:v", "libx264", "-pix_fmt", "yuv420p", str(full)])
            media.run_ffmpeg(app, ["-ss", "2.5", "-t", "2.5", "-i", str(upload), "-an", "-vf",
                                   f"crop={x1 - x0}:{y1 - y0}:{x0}:{y0},scale={W}:{H}:flags=lanczos", "-c:v", "libx264",
                                   "-pix_fmt", "yuv420p", str(close)])
            joined = media.join_clips(app, [full, close], work / f"{name}_joined.mp4", work / f"{name}_join")
            video = hum(joined, work / f"{name}_upload.mp4")
            shutil.copyfile(video, out / f"cf_{name}_upload.mp4")
            iid = app.library.add("result", f"Made-up close-up {name}", files={"video": [str(video)]},
                                  recipe={"uploaded": video.name}, tags=["uploaded", "video"], project_id=pid)
            r = api("POST", f"library/{iid}/carry_on", {"motion": text, "seconds": 5})
            if "job" not in r:
                raise RuntimeError(f"asked instead of starting: {r.get('question')}")
            params = app.jobs.get(r["job"])["steps"][0]["params"]
            job, secs = run(r["job"], limit=3 * 3600)
            res = job["steps"][0].get("result") or {}
            if job["state"] != "done" or not res.get("files"):
                raise RuntimeError(f"didn't finish ({job['state']}: {job.get('error_plain')})")
            new = _P(res["files"][0])
            shutil.copyfile(new, out / f"cf_{name}_new_part.mp4")
            item = app.library.get(res["items"][0])
            rec, checks = item["recipe"], (item.get("data") or {}).get("checks") or {}
            ev = events(r["job"])
            first = _P(rec.get("first_frame") or "")
            if first.is_file():
                shutil.copyfile(first, out / f"cf_{name}_start_picture.png")
            start_ev = next((e for e in ev if e["event"] == "carry_start"), {})
            tries = [e for e in ev if e["event"] == "fresh_start"]
            got = measure(new, name)
            report(bool(rec.get("new_start")) and got["both"] >= got["frames"] // 2 and not got["strangers"],
                   f"Close-up {name}: Gemma read camera {params.get('camera')!r}, everyone {params.get('show_everyone')}; started at "
                   f"{res.get('started_at')} s (close-up from 4.5 s); bodies {start_ev.get('bodies')}, faceless {start_ev.get('faceless')}, "
                   f"shown {start_ev.get('shown')}; new start picture {bool(rec.get('new_start'))} after {len(tries)} tries; "
                   f"{secs / 60:.1f} min; Vyru's check ok {checks.get('ok')} tries {checks.get('tries')} {checks.get('why')}; "
                   f"against the upload's people: {got}")
        except Exception as e:  # noqa: BLE001
            report(False, f"Close-up {name}: {type(e).__name__}: {str(e)[:300]}")

    # 4. three carry-ons in a row, 10 s each (the real case of 24 Nov 2026: faces and bodies drifted after 3-4)
    try:
        if "chain" not in scenes:
            raise LookupError
        iid = app.library.add("result", "Made-up cafe pair", files={"video": [str(upload)]}, recipe={"uploaded": upload.name},
                              tags=["uploaded", "video"], project_id=pid)
        cur, starts, final = iid, [], None
        for k, text in enumerate(("they keep talking and the woman laughs, for 10 seconds",
                                  "the man lifts his glass and they both smile, for 10 seconds",
                                  "they put their glasses down and keep chatting, for 10 seconds"), 1):
            r = api("POST", f"library/{cur}/carry_on", {"motion": text, "seconds": 5})
            if "job" not in r:
                raise RuntimeError(f"carry-on {k} asked instead of starting: {r.get('question')}")
            job, secs = run(r["job"], limit=3 * 3600)
            res = job["steps"][0].get("result") or {}
            if job["state"] != "done" or len(res.get("files") or []) < 2:
                raise RuntimeError(f"carry-on {k} didn't finish ({job['state']}: {job.get('error_plain')})")
            item = app.library.get(res["items"][0])
            checks = (item.get("data") or {}).get("checks") or {}
            ev = events(r["job"])
            redone = sum(1 for e in ev if e["event"] == "video_check") - (item["recipe"].get("pieces") or 0)
            starts.append(float(res.get("started_at") or 0))
            final, cur = _P(res["files"][1]), item["id"]
            say(f"INFO  Carry-on {k} of 3: {secs / 60:.1f} min, {item['recipe'].get('pieces')} pieces, {max(0, redone)} remade; "
                f"Vyru's check ok {checks.get('ok')} {checks.get('why')}; beats {item['recipe'].get('beats')}")
        shutil.copyfile(final, out / "cf_4_chain_joined.mp4")
        end = media.probe(app, final)["duration"]
        rows = []
        for k, a in enumerate(starts):
            b = starts[k + 1] if k + 1 < len(starts) else end
            rows.append(measure(segment(final, a, b, f"chain_{k + 1}"), f"4_chain_{k + 1}"))
        drift = {x: [r["like"].get(x) for r in rows] for x in names}
        worst = min((v for x in names for v in drift[x] if v is not None), default=0)
        report(all(r["strangers"] == 0 for r in rows) and worst >= 0.35,
               f"Three carry-ons: likeness per person, upload → 1 → 2 → 3: "
               + "; ".join(f"{x} {base['like'].get(x)} → {' → '.join(str(v) for v in drift[x])}" for x in names)
               + f"; both seen {[r['both'] for r in rows]} of {rows[0]['frames'] if rows else 0} frames; strangers {[r['strangers'] for r in rows]}; "
               f"skin most {[r['skin_max'] for r in rows]}; body least {[r['body_min'] for r in rows]}")
    except LookupError:
        pass
    except Exception as e:  # noqa: BLE001
        report(False, f"Three carry-ons: {type(e).__name__}: {str(e)[:300]}")


def _hum_share(app, video, wav) -> float:
    """How much of a clip's sound is the made-up 523 Hz hum (0 to 1): the share of the spectrum's energy near 523 Hz."""
    import wave
    import numpy as np
    from . import media
    if not media.has_audio(app, video):
        return 0.0
    media.run_ffmpeg(app, ["-i", str(video), "-vn", "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le", str(wav)])
    with wave.open(str(wav), "rb") as w:
        x = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float32)
    if x.size < 1600:
        return 0.0
    spec = np.abs(np.fft.rfft(x * np.hanning(x.size))) ** 2
    freqs = np.fft.rfftfreq(x.size, 1 / 16000)
    total = spec[(freqs > 40) & (freqs < 8000)].sum()
    return float(spec[(freqs > 513) & (freqs < 533)].sum() / total) if total > 0 else 0.0


MPFB_INFO = r'''
import json, sys, inspect, traceback
import bpy
job = json.load(open(sys.argv[sys.argv.index("--") + 1], encoding="utf-8"))
out = {}
try:
    from bl_ext.blender_org.mpfb.services.humanservice import HumanService
    from bl_ext.blender_org.mpfb.services.targetservice import TargetService
    out["human"] = [n for n in dir(HumanService) if not n.startswith("_")]
    out["target"] = [n for n in dir(TargetService) if not n.startswith("_")]
    for n in ("set_macro_value", "reapply_macro_details", "get_macro_value", "set_all_macro_values"):
        f = getattr(TargetService, n, None)
        out["sig_" + n] = str(inspect.signature(f)) if f else None
    out["sig_create_human"] = str(inspect.signature(HumanService.create_human))
    out["sig_add_builtin_rig"] = str(inspect.signature(HumanService.add_builtin_rig))
    bpy.ops.wm.read_homefile(use_empty=True)
    body = HumanService.create_human()
    out["macros_before"] = {k: v for k, v in (TargetService.get_macro_info_dict_from_basemesh(body) if hasattr(TargetService, "get_macro_info_dict_from_basemesh") else {}).items()} if False else None
    HumanService.add_builtin_rig(body, "default")
    arm = next(o for o in bpy.data.objects if o.type == "ARMATURE")
    out["bones"] = [b.name for b in arm.pose.bones][:200]
    out["engines"] = [e.identifier for e in bpy.types.RenderSettings.bl_rna.properties["engine"].enum_items]
except Exception as e:
    out["error"] = f"{type(e).__name__}: {e}"
    out["trace"] = traceback.format_exc()[-1500:]
json.dump(out, open(job["result_file"], "w"))
'''


def mpfb_info(say=print) -> int:
    from .core import VyruApp
    from .design_blocks import blender
    app = VyruApp.__new__(VyruApp)   # only the settings and paths are needed
    from .config import Settings
    from .paths import Paths
    app.paths = Paths()
    app.settings = Settings(app.paths.settings_file)
    script = app.paths.logs / "mpfb_info.py"
    script.write_text(MPFB_INFO, encoding="utf-8")
    res = blender(app).run(script, {}, timeout=600, factory=False)
    say(json.dumps(res, indent=1)[:12000])
    return 0 if "error" not in res else 1


def _wan_test(app, api, run, files_of, items_of, report, say, out) -> None:
    import shutil
    from pathlib import Path as _P
    from PIL import Image
    from . import media
    from . import modelcards
    from . import video_people as vp
    from .checks.measures import blur_effect
    if not modelcards.installed(app, "wan22"):
        raise RuntimeError("Wan 2.2's files aren't in ComfyUI's models folder yet")
    made = sorted((app.paths.root / "logs").glob("small-tests-*/carry_upload.mp4"))
    if not made:
        raise RuntimeError("no made-up upload from an earlier carry-on test")
    pid = api("POST", "projects", {"name": "Made-up model compare"})["id"]
    work = app.paths.cache / "wan_test"
    work.mkdir(parents=True, exist_ok=True)
    upload = work / "made_up_cafe.mp4"
    shutil.copyfile(made[-1], upload)
    iid = app.library.add("result", "Made-up cafe pair", files={"video": [str(upload)]}, recipe={"uploaded": upload.name},
                          tags=["uploaded", "video"], project_id=pid)
    still = media.poster(app, upload, work / "made_up_still.png", at=2.0)
    shutil.copyfile(still, out / "wan_still.png")

    def sharp(clip):   # the blur effect at one screen size (1280 wide), lower is crisper
        frames = media.sample_frames(app, _P(clip), work / f"frames_{_P(clip).stem}", n=5)
        vals = []
        for f in frames:
            with Image.open(f) as im:
                vals.append(blur_effect(im.convert("RGB").resize((1280, round(1280 * im.height / im.width)))))
        return sum(vals) / len(vals), frames

    results = {}
    for model in ("h3", "wan22"):
        job, secs = run(app.jobs.create(f"made-up clip ({model})", [{"name": "Animate", "block": "video.animate", "params": {
            "image": str(still), "motion": "they raise their glasses and laugh together", "seconds": 5,
            "video_model": model}}], "heavy", project_id=pid, start_now=True), limit=3 * 3600)
        clip = next((f for f in files_of(job) if f.endswith(".mp4")), None)
        if job["state"] != "done" or not clip:
            report(False, f"{modelcards.name_of(model)}: no clip ({job['state']}: {job.get('error_plain')})")
            continue
        info = media.probe(app, _P(clip))
        blur, frames = sharp(clip)
        item = app.library.get(items_of(job)[0])
        checks = (item.get("data") or {}).get("checks") or {}
        results[model] = {"secs": secs, "blur": blur, "ok": checks.get("ok", True), "size": f"{info['width']}x{info['height']}",
                          "sound": bool(info.get("audio"))}
        shutil.copyfile(clip, out / f"wan_compare_{model}.mp4")
        vp.contact_sheet(frames, out / f"wan_compare_{model}_frames.jpg", width=384, columns=5)
        say(f"INFO  {modelcards.name_of(model)}: 5 s clip in {secs / 60:.1f} min, {results[model]['size']}, "
            f"blur effect {blur:.3f} (lower is crisper), sound {results[model]['sound']}, face check ok {checks.get('ok')}, "
            f"tries {checks.get('tries')}")
    w = results.get("wan22")
    report(bool(w) and w["ok"], f"Wan 2.2: a 5 s clip from a made-up still, faces kept: {w}")
    if w and results.get("h3"):
        report(True, f"Compared at one screen size: Wan blur {w['blur']:.3f} vs H3 {results['h3']['blur']:.3f}; "
               f"time {w['secs'] / 60:.1f} vs {results['h3']['secs'] / 60:.1f} min")
    # a carry-on with Wan from the made-up cafe clip
    r = api("POST", f"library/{iid}/carry_on", {"motion": "from 0:04 they clink their glasses and laugh, for 5 seconds",
                                               "seconds": 5, "video_model": "wan22"})
    if "job" not in r:
        raise RuntimeError(f"asked instead of starting: {r}")
    job, secs = run(r["job"], limit=3 * 3600)
    res = (job["steps"][0].get("result") or {})
    files = res.get("files") or []
    ok = job["state"] == "done" and len(files) >= 2
    if ok:
        item = app.library.get(res["items"][0])
        checks = (item.get("data") or {}).get("checks") or {}
        shutil.copyfile(files[1], out / "wan_carry_joined.mp4")
        frames = media.sample_frames(app, _P(files[1]), work / "carry_frames", n=8)
        vp.contact_sheet(frames, out / "wan_carry_frames.jpg", width=384, columns=4)
        ok = "review" not in item["tags"]
        report(ok, f"Wan 2.2 carry-on: {media.probe(app, _P(files[0]))['duration']:.1f} s new part in {secs / 60:.1f} min, "
               f"people check ok {checks.get('ok')}, tries {checks.get('tries')}, model {item['recipe'].get('video_model')}")
    else:
        report(False, f"Wan 2.2 carry-on didn't finish ({job['state']}: {job.get('error_plain')})")
    # where the time went (the test copy is wiped afterwards): Gemma's answers, freeing the card, each piece
    kept = ("job_start", "job_done", "gemma_call", "room_for_gemma", "carry_ready", "video_check", "video_people",
            "video_details", "reanchored", "reanchor_skipped", "comfy_free_failed")
    events = [e for e in app.log.recent if e.get("event") in kept]
    (out / "wan_events.json").write_text(json.dumps(events, indent=1), encoding="utf-8")
    calls = [e for e in events if e["event"] == "gemma_call"]
    if calls:
        slow = [e for e in calls if (e.get("words_per_s") or 99) < 15]
        say(f"INFO  Gemma: {len(calls)} answers, {sum(e['secs'] for e in calls) / 60:.1f} min in all, "
            f"{len(slow)} slow (under 15 words a second); room made {len(app.log.find('room_for_gemma'))} times")
    if w:   # its quick test on this PC: Vyru offers it once it passed
        modelcards.record_test(app, "wan22", bool(w["ok"]) and ok, round(w["secs"]), "made-up still and carry-on")
        real = modelcards._tests_file(app)
        from .paths import Paths
        dest = Path(Paths().data) / "model_tests.json"
        try:   # the test copy's note goes to your Vyru too, so the chip offers Wan there
            mine = json.loads(dest.read_text(encoding="utf-8")) if dest.is_file() else {}
            mine["wan22"] = json.loads(real.read_text(encoding="utf-8"))["wan22"]
            dest.write_text(json.dumps(mine, indent=1), encoding="utf-8")
        except (OSError, ValueError, KeyError):
            pass
