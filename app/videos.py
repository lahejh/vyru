"""Videos (the video editor review, 23 Nov 2026; the page was called Timeline).

Videos in progress belong to a project. A prompt bar joins, trims, carries on, builds from words, adds voices,
sounds and titles: Gemma says WHAT, Vyru does exactly WHERE, and each request is one undo step. A vague request gets
one question with choices; Gemma answers in the language you wrote in. Long jobs show a scene plan first. "Save video"
is one button (TV / computer, Phone, Square post); a shorter version is its own video in progress.
"""
from __future__ import annotations

import json
import re
import time
from pathlib import Path

from .blocks import register
from .engine.watchdog import PlainError

NOT_MINE = None
SHAPES = {"landscape": "TV / computer", "vertical": "Phone", "square": "Square post"}
FADES = ("none", "short", "long")


class Refused(Exception):
    def __init__(self, status: int, plain: str):
        super().__init__(plain)
        self.status, self.plain = status, plain


def route(app, method, parts, q, body, raw=None):
    if not parts or parts[0] != "videos":
        return NOT_MINE
    from .timeline import Timeline
    try:
        if method == "GET":
            if len(parts) == 1:
                return listing(app, q("project") or None, everywhere=q("all") == "1")
            if parts[1:] == ["voices"]:
                return voices(app)
            if len(parts) == 2:
                return view(app, Timeline.load(app, parts[1]))
            if len(parts) == 3 and parts[2] == "cover":
                from .server import FileReply
                return FileReply(cover(app, Timeline.load(app, parts[1])))
            from .server import _timeline_get
            return _timeline_get(app, parts[1], parts[2:])   # the preview and each clip's media
        if len(parts) == 1:
            return create(app, body)
        tid, op = parts[1], parts[2] if len(parts) > 2 else ""
        if op in ("ask", "script"):   # Gemma reads first (seconds): the video isn't held meanwhile
            t = Timeline.load(app, tid)
            return ask(app, t, str(body.get("text") or "")) if op == "ask" else script(app, t, body)
        with Timeline.change(app, tid) as t:   # a job putting its clip in waits until this change is saved
            return _post(app, t, tid, op, body)
    except Refused:
        raise
    except PlainError as e:
        raise Refused(409, e.plain if hasattr(e, "plain") else str(e)) from None


def _post(app, t, tid: str, op: str, body: dict):
    from .timeline import Timeline
    if op == "delete":
        from .bin import delete_video
        delete_video(app, tid)
        return {"ok": True}
    if op == "discard":   # leaving a new video you never put anything in: it isn't kept (like an empty draft)
        if not any(tr["clips"] for tr in t.data["tracks"]) and not t.data.get("undo") and not pending(app, tid):
            from .bin import _forget_video, delete_video
            delete_video(app, tid)
            _forget_video(app, tid)
            return {"discarded": True}
        return {"discarded": False}
    if op == "redo":
        if not t.redo():
            raise Refused(409, "Nothing to redo.")
        return view(app, t)
    if op == "tie":
        t.doing = "group"
        t.tie([str(x) for x in body.get("clips") or []])
        return view(app, t)
    if op == "untie":
        t.doing = "ungroup"
        t.untie(str(body.get("clip")))
        return view(app, t)
    if op == "fade":
        kind = str(body.get("kind") or "short")
        if kind not in FADES:
            raise Refused(400, "Pick none, short or long.")
        targets = [c["id"] for tr in t.data["tracks"] for c in tr["clips"] if c["kind"] != "text"] if body.get("clip") == "all" else [str(body.get("clip"))]
        t.doing = "fade"
        with t.one_step():
            for cid in targets:
                t.fade(cid, kind)
        return view(app, t)
    if op == "camera":
        t.doing = "camera move"
        t.camera(str(body.get("clip")), str(body.get("move") or "in"))
        return view(app, t)
    if op == "crop":
        t.doing = "move the crop"
        t.data["crop_x"] = min(max(float(body.get("x", 0.5)), 0.0), 1.0)
        t.data["fit"] = "fill"
        t.save()
        return view(app, t)
    if op == "model":   # the chip in the bar: which video model makes this video's new parts
        from .modelcards import VIDEO_MODELS, installed
        want = str(body.get("model") or "")
        if want not in VIDEO_MODELS or not installed(app, want):
            raise Refused(409, "That video model isn't on this PC.")
        t.data["video_model"] = want
        t.save()
        return view(app, t)
    if op == "faces":   # the faces chip in the bar: keep faces (slower), fast, or automatic
        want = str(body.get("keep_faces") or "auto")
        t.data["keep_faces"] = want if want in ("auto", "on", "off") else "auto"
        t.save()
        return view(app, t)
    if op == "shorter":   # "Make a shorter version": its own video in progress, linked to this one
        return shorter_version(app, t, float(body.get("seconds") or 0))
    if op == "save":
        return save_video(app, t, body)
    if op == "do":
        return do(app, t, list(body.get("steps") or []), body)
    if op == "remove-many":   # several chosen clips out at once: one Undo brings them all back, like any editor
        ids = [str(x) for x in body.get("clips") or []][:500]
        t.doing = f"remove {len(ids)} clips" if len(ids) > 1 else "remove"
        with t.one_step():
            for cid in ids:
                try:
                    t.remove(cid)
                except PlainError:
                    continue   # already gone
        return view(app, t)
    if op == "add-many":   # use my clips / a slideshow from photos: at the end, each with a short fade
        ids = [str(x) for x in body.get("items") or []][:200]
        first = app.library.get(ids[0]) if ids else None
        t.doing = f"add {len(ids)} clips" if len(ids) > 1 else f"add {first['name'][:30]}" if first else "add"
        with t.one_step():
            for iid in ids:
                _add_item(app, t, iid, fade=body.get("fade", "short"))
        first = app.library.get(ids[0]) if ids else None
        if first:
            from .server import _name_after_first
            _name_after_first(app, t, first["name"])
        return view(app, t)
    from .server import _timeline_post   # add, text, move, trim, split, remove, set, shape, rename, undo …
    res = _timeline_post(app, tid, op, body)
    return res if isinstance(res, dict) and "job" in res else view(app, Timeline.load(app, tid))


def listing(app, project: str | None, everywhere: bool = False) -> dict:
    """Videos you're making: this project's, or every project's (private ones only when that project is open).
    Each with its project's name, a cover from its first clip and its length; a new video never touched isn't
    listed (a real report, 24 Nov 2026: five "New video" cards with broken pictures)."""
    from .timeline import Timeline
    from .api2 import tile
    rows = {r["id"]: r for r in app.db.query("SELECT id, name, private FROM projects WHERE deleted_at=0")}
    progress = []
    for v in Timeline.all(app, None if everywhere else project):
        pid = v.get("project_id") or "mystuff"
        row = rows.get(pid)
        if not row or (row["private"] and pid != project):
            continue
        if not v["clips"] and v["name"] == "New video":
            continue
        if v["name"] == "New video":   # older videos made before naming: named after their first clip, like new ones
            v["name"] = _untitled_name(app, Timeline.load(app, v["id"])) or v["name"]
        v["project_id"], v["project_name"] = pid, row["name"]
        v["cover"] = f"/api/videos/{v['id']}/cover?v={int(v['updated'])}" if v.get("has_cover") else None
        progress.append(v)
    finished = [tile(i) for i in app.library.search(tag="timeline", project=project, limit=200, include_private=bool(project))]
    names = {v["id"]: v["name"] for v in progress}
    for v in progress:
        v["shorter_of_name"] = names.get(v.get("shorter_of"))
    return {"in_progress": progress, "finished": finished}


def cover(app, t) -> Path:
    """The video's first picture (its first clip), made once per change."""
    from . import media
    first = next((c for tr in t.data["tracks"] if tr["kind"] == "video" for c in tr["clips"]
                  if c.get("src") and Path(c["src"]).is_file()), None)
    if not first:
        raise Refused(404, "This video has nothing in it yet.")
    out = app.paths.cache / "video_covers" / f"{t.data['id']}-{abs(hash((first['src'], first.get('in', 0)))) % 10**8}.jpg"
    if not out.is_file():
        out.parent.mkdir(parents=True, exist_ok=True)
        if first["kind"] == "image":
            from PIL import Image
            with Image.open(first["src"]) as im:
                im = im.convert("RGB")
                im.thumbnail((640, 640))
                im.save(out, quality=85)
        else:
            media.run_ffmpeg(app, ["-ss", f"{float(first.get('in') or 0):.3f}", "-i", first["src"], "-frames:v", "1",
                                   "-vf", "scale=640:-2", str(out)])
    return out


def pending(app, tid: str) -> list[dict]:
    """What's being made for this video right now (shown on the video as boxes that fill in)."""
    out = []
    for r in app.db.query("SELECT DISTINCT j.id FROM jobs j JOIN steps s ON s.job_id=j.id WHERE j.state IN "
                          "('queued','running','waiting','paused') AND s.params LIKE ?", (f'%"timeline": "{tid}"%',)):
        j = app.jobs.get(r["id"])
        if not j:
            continue
        steps = j.get("steps") or []
        made = [s for s in steps if s.get("block") != "timeline.place"]
        done = sum(1 for s in made if s.get("state") == "done")
        out.append({"job": j["id"], "title": j["title"], "state": j["state"], "progress": j.get("progress") or 0,
                    "parts": len(made), "done": done, "note": app.runner.notes.get(j["id"], ""),
                    "seconds": sum(float((s.get("params") or {}).get("seconds") or 5) for s in made
                                   if (s.get("block") or "").startswith("video."))})
    return out


def create(app, body: dict) -> dict:
    from .library import MY_STUFF
    from .timeline import Timeline
    shape = body.get("shape") if body.get("shape") in SHAPES else "landscape"
    t = Timeline.new(app, str(body.get("name") or "New video").strip()[:80] or "New video", shape, body.get("project") or MY_STUFF)
    from .modelcards import video_model
    t.data["video_model"] = video_model(app, body.get("video_model"))   # the video keeps it (its look stays the same)
    t.save()
    if body.get("add"):
        ids = [str(x) for x in body["add"]][:200]
        first = app.library.get(ids[0]) if ids else None
        t.doing = f"add {len(ids)} clips" if len(ids) > 1 else f"add {first['name'][:30]}" if first else "add"
        with t.one_step():
            for iid in ids:
                _add_item(app, t, iid)
        if first:
            from .server import _name_after_first
            _name_after_first(app, t, first["name"])
    return view(app, t)


def _add_item(app, t, iid: str, at: float | None = None, fade: str = "") -> dict | None:
    item = app.library.get(iid)
    if not item:
        return None
    for role, track in (("video", "video"), ("image", "video"), ("audio", "voice" if "voice" in item["tags"] else
                                                                  "effects" if "effects" in item["tags"] else "music")):
        if item["files"].get(role):
            c = t.add_clip(track, item["files"][role][0], at, item=iid)
            if fade in ("short", "long"):
                t.fade(c["id"], fade)
            return c
    return None


def _untitled_name(app, t) -> str | None:
    """A video still called "New video" with clips in it takes its first clip's name (and keeps it)."""
    from .server import _clip_name, _name_after_first
    if t.data.get("name") not in ("New video", "", None):
        return t.data.get("name")
    first = min((c for c in t.track("video")["clips"]), key=lambda c: c["start"], default=None)
    if not first:
        return None
    _name_after_first(app, t, _clip_name(app, first))
    return t.data.get("name")


def view(app, t) -> dict:
    from .server import _clip_name
    _untitled_name(app, t)
    d = t.to_dict()
    pv = t.folder(app) / f"{t.data['id']}_preview.mp4"
    d["preview_at"] = pv.stat().st_mtime if pv.is_file() else None
    tied, used = {}, set()
    for tr in d["tracks"]:
        for c in tr["clips"]:
            c["name"] = c.get("text") or _clip_name(app, c)
            if c.get("item"):   # "✓ In this video" on the clip and on its other versions
                it = app.library.get(c["item"]) or {}
                used.update(x for x in (c["item"], it.get("stack")) if x)
            # a deleted clip leaves a named gap, the moment it's deleted (its file waits 3 days in Recently deleted)
            gone_item = bool(c.get("item")) and not app.library.get(c["item"]) and bool(app.library.get(c["item"], deleted=True))
            c["gap"] = bool(c.get("src")) and (not Path(c["src"]).is_file() or gone_item)
            c["has_preview"] = bool(c.get("item") and (app.library.get(c["item"]) or {}).get("files", {}).get("preview"))
            c.pop("src", None)
            if c.get("tie"):
                tied.setdefault(c["tie"], []).append(c["id"])
    d["tied"] = tied
    d["used"] = sorted(used)
    # who's in this video's clips (their cards, when found): the Speech panel offers each a voice, the faces strip shows them
    people, seen = [], set()
    from .video_cast import ready as cast_ready
    for tr in d["tracks"]:
        if tr["kind"] != "video":
            continue
        for c in tr["clips"]:
            it = app.library.get(c["item"]) if c.get("item") else None
            cast = cast_ready(it) if it and (it.get("files") or {}).get("video") else None
            for card in (cast or {}).get("cards") or []:
                if card.get("kind") in ("person", "character") and card["name"] not in seen and card.get("pictures"):
                    seen.add(card["name"])
                    people.append({"name": card["name"], "picture": f"/api/library/{it['id']}/cast/{card['id']}/0", "item": it["id"]})
    d["people"] = people[:12]
    from .estimates import all_times
    d["times"] = all_times(app)
    d["shapes"] = SHAPES
    pid = d.get("project_id") or "mystuff"
    row = app.db.one("SELECT name, private FROM projects WHERE id=?", (pid,))
    d["project_id"], d["project_name"] = pid, (row["name"] if row else "My stuff")
    d["pending"] = pending(app, d["id"])
    from .modelcards import video_model, video_models
    d["video_model"] = video_model(app, d.get("video_model"))
    d["video_models"] = video_models(app)
    from .video_blocks import reference_ready
    d["keep_faces"] = d.get("keep_faces") or "auto"
    d["keep_faces_ready"] = reference_ready(app)
    return d


def voices(app) -> list[dict]:
    out = [{"id": "", "name": "Vyru's own voice", "sample": None}]
    for v in app.library.search(kind="voice", limit=200, include_private=True):
        out.append({"id": v["id"], "name": v["name"], "sample": f"/api/library/{v['id']}/file/sample/0" if v["files"].get("sample") else None})
    return out


# ------------------------------------------------------------------ a shorter version, saving the video

def shorter_version(app, t, seconds: float):
    from .timeline import Timeline
    if seconds <= 0:
        raise Refused(400, "Say how long the shorter version should be.")
    new = Timeline.new(app, f"{t.data['name']}, {int(round(seconds))} s"[:80], t.data.get("shape", "landscape"),
                       t.data.get("project_id"))
    keep = {k: v for k, v in t.data.items() if k not in ("id", "name", "undo", "redo", "made", "exports", "shorter_of")}
    new.data.update(json.loads(json.dumps(keep)))
    new.data["shorter_of"] = t.data["id"]
    new.save()
    new.shorter(seconds)
    new.data["undo"], new.data["redo"] = [], []
    new.save()
    return view(app, new)


def save_video(app, t, body: dict) -> dict:
    """One button: the shape as plain words, subtitles on the video or as a separate file. Saving the same shape
    again asks: replace it, or keep both."""
    shape = body.get("shape") if body.get("shape") in SHAPES else t.data.get("shape", "landscape")
    before = (t.data.get("exports") or {}).get(shape)
    if before and app.library.get(before) and body.get("again") not in ("replace", "keep"):
        return {"ask": f"You saved this video for {SHAPES[shape].lower()} before. Replace it, or keep both?", "shape": shape}
    if before and body.get("again") == "replace":
        try:
            app.library.remove(before)   # into Recently deleted, never gone at once
        except Exception:  # noqa: BLE001 — a protected one stays; both are kept then
            pass
    name = f"{t.data['name']}, {SHAPES[shape].split(' /')[0].lower()}"
    if before and body.get("again") == "keep":
        name += f" ({time.strftime('%H.%M')})"
    weight = "heavy"
    tonight = bool(body.get("overnight"))
    jid = app.jobs.create(f"Save {t.data['name']} for {SHAPES[shape].lower()}", [{"name": "Save the video", "block": "timeline.render",
                          "params": {"timeline": t.data["id"], "preset": shape, "name": name,
                                     "burn_subtitles": body.get("subtitles", "video") == "video",
                                     "srt": body.get("subtitles") == "file"}}], weight, project_id=t.data.get("project_id"),
                          start_now=not tonight, overnight=tonight)
    app.runner.publish_job(jid)
    return {"job": jid, "tonight": tonight, "name": name}


# ------------------------------------------------------------------ the prompt bar: Gemma says what, Vyru does where

ASK_SYSTEM = """You help someone edit a video. Turn their request into steps from this list, using clip names
exactly as listed. Reply with JSON only:
{"reply": "<one short sentence in the language the request was written in>",
 "question": null or {"text": "...", "choices": ["...", "..."]},
 "steps": [ ... ]}
Steps:
 {"op": "join"} — close the gaps so the clips play back to back
 {"op": "shorter", "seconds": N} — make this video about N seconds long
 {"op": "shorter_version", "seconds": N} — a separate, shorter copy
 {"op": "carry_on", "after": "<clip name or end>", "scenes": [{"what": "what happens", "place": "", "seconds": N, "camera": "", "show_everyone": false, "new_people": false}]}
   — new scenes that continue with the same people; "place" only when that scene moves somewhere else (for example
   "a beach at sunset"), otherwise ""; "seconds" only when they said how long (otherwise 5); "camera" only when they
   ask for a camera move: "zoom_in", "zoom_out", "pan_left", "pan_right", "orbit" or "still" (leave the move out of
   "what"); "show_everyone" true when they want to see everyone or the people together; "new_people" true only when
   they ask for someone who isn't in the video yet to appear in that scene
 {"op": "build", "description": "...", "seconds": N} — a new video made from words
 {"op": "voice", "text": "...", "who": "<voice or character name, or empty>"} — a spoken line
 {"op": "sound", "describe": "...", "at": seconds or null} — a sound effect
 {"op": "title", "text": "...", "at": seconds}
 {"op": "subtitles"} — subtitles from the voices
 {"op": "fade", "clip": "<name or all>", "kind": "none|short|long"}
 {"op": "camera", "clip": "<name>", "move": "in|out|left|right"} — move the camera over a still
 {"op": "life", "clip": "<name>", "motion": "..."} — bring a still to life
 {"op": "remove", "clip": "<name>"}
 {"op": "move", "clip": "<name>", "to": seconds or "start" or "end"}
 {"op": "music"} — the person wants music (Vyru doesn't make music; they add their own)
If the request is vague (for example "make it better"), give no steps and ask ONE question with 3-4 short choices.
When the video already has a clip and the request says what happens next or adds scenes with the people in it, use
carry_on (it keeps the same people and place), never build: build makes brand-new people from words and is only for a
separate new video. Don't add sounds, music or voices nobody asked for."""
LONG_OPS = ("carry_on", "build", "life")


def _summary(t) -> dict:
    from .timeline import clip_length
    rows = []
    for tr in t.data["tracks"]:
        for k, c in enumerate(tr["clips"]):
            rows.append({"track": tr["kind"], "name": c.get("text") or Path(c.get("src", "")).stem or f"clip {k + 1}",
                         "start": round(c["start"], 1), "seconds": round(clip_length(c), 1), "kind": c["kind"]})
    return {"name": t.data["name"], "seconds": t.duration(), "clips": rows}


def _named(app, t, name) -> dict | None:
    from .server import _clip_name
    if not name:
        return None
    want = str(name).strip().lower()
    best = None
    for tr in t.data["tracks"]:
        for k, c in enumerate(tr["clips"]):
            names = {(c.get("text") or "").lower(), _clip_name(app, c).lower(), Path(c.get("src", "")).stem.lower(), f"clip {k + 1}"}
            if want in names:
                return c
            if any(want and want in n for n in names if n):
                best = best or c
    return best


def ask(app, t, text: str) -> dict:
    from .guide.gemma import parse_json
    text = text.strip()[:1500]
    if not text:
        raise Refused(400, "Say what to do with the video.")
    raw = app.ollama.generate(app.guide_model(), json.dumps({"request": text, "video": _summary(t)}, ensure_ascii=False),
                              system=ASK_SYSTEM, json_format=True)
    data = parse_json(raw) or {}
    steps = [s for s in data.get("steps") or [] if isinstance(s, dict) and s.get("op")]
    if data.get("question") and not steps:
        q = data["question"]
        return {"question": {"text": str(q.get("text") or "")[:200], "choices": [str(c)[:60] for c in q.get("choices") or []][:4]},
                "reply": data.get("reply", "")}
    if not steps:
        return {"question": {"text": "What should change?", "choices": ["Make it shorter", "Add music", "Smoother cuts", "Add a title"]},
                "reply": data.get("reply", "")}
    # a video with a clip in it, and Gemma wants new people from words: ask instead of guessing (a real report,
    # 24 Nov 2026: asking for more scenes made scenes with different people)
    clip = next((c for c in sorted(t.track("video")["clips"], key=lambda c: c["start"], reverse=True) if c["kind"] == "video"), None)
    if clip and any(x["op"] == "build" for x in steps) and not any(x["op"] == "carry_on" for x in steps) and not _says_new(text):
        from .server import _clip_name
        name = _clip_name(app, clip)
        scenes = [{"what": str(x.get("description") or "")[:1500], "place": "", "seconds": float(x.get("seconds") or 5)}
                  for x in steps if x["op"] == "build"]
        keep = [x for x in steps if x["op"] != "build"]
        return {"question": {"text": f"Carry on from {name} with the same people, or make a separate new video?",
                             "choices": [{"label": f"Carry on from {name}", "steps": keep + [{"op": "carry_on", "after": "end", "scenes": scenes}]},
                                         {"label": "A separate new video", "steps": steps}]},
                "reply": data.get("reply", ""), "title": text[:80]}
    if any(s["op"] in LONG_OPS for s in steps):   # long jobs: a scene plan first
        scenes = []
        for s in steps:
            if s["op"] == "carry_on":
                for x in _scenes(s):
                    scenes.append({"text": x["what"] + (f" (somewhere new: {x['place']})" if x["place"] else ""),
                                   "seconds": x["seconds"]})
            elif s["op"] == "build":
                scenes.append({"text": s.get("description", ""), "seconds": float(s.get("seconds") or 20)})
            elif s["op"] == "life":
                scenes.append({"text": s.get("motion", ""), "seconds": 5})
        # about five minutes for each five seconds on PC one's 12 GB card (a real carry-on, 23 Nov 2026: 5.5 min)
        est = int(sum(max(5, x["seconds"]) for x in scenes) / 5 * 300)
        plan = {"scenes": scenes, "estimate_s": est}
        carry = next((s for s in steps if s["op"] == "carry_on"), None)
        if carry:
            from .server import _clip_name
            src, is_last = _carry_source(app, t, carry)
            if src:
                plan["from"] = _clip_name(app, src)
                plan["where"] = "at the end" if is_last else f"right after {plan['from']}"
                plan["sound"] = app.settings.get("carry_on_sound") or "original"
        return {"plan": plan, "steps": steps, "reply": data.get("reply", ""), "title": text[:80]}
    from .timeline import Timeline
    with Timeline.change(app, t.data["id"]) as fresh:   # the latest version: a job may have finished while Gemma read
        return do(app, fresh, steps, {}, reply=data.get("reply", ""))


def _carry_source(app, t, step: dict):
    """The clip a carry-on continues: the one you named; otherwise the video's last clip, or its last moving clip
    when the video ends on a picture (the people come from a clip, never a still). Also: is it the last one?"""
    after = _named(app, t, step.get("after")) if step.get("after") not in (None, "", "end") else None
    vclips = sorted(t.track("video")["clips"], key=lambda c: c["start"] + c["out"] - c["in"])
    src = after if after and after["kind"] == "video" else next((c for c in reversed(vclips) if c["kind"] == "video"), None)
    return src, bool(src) and src is vclips[-1]


def _says_new(text: str) -> bool:
    """You asked for a separate new video in so many words (then there's nothing to ask)."""
    return bool(re.search(r"\b(new|separate|another|different)\s+(video|clip|film)\b", text, re.I))


def do(app, t, steps: list[dict], body: dict, reply: str = "") -> dict:
    """Carry out the steps: quick ones at once, as ONE undo step; everything that takes time as ONE job for the
    whole request (a real report, 24 Nov 2026: a 30-second video became six separate jobs)."""
    jobs, notes = [], []
    long_steps: list[dict] = []
    builds: list[dict] = []
    weight = "standard"

    from .modelcards import video_model
    vmodel = video_model(app, t.data.get("video_model"))   # each video keeps its model, so its look doesn't change
    faces = t.data.get("keep_faces") or "auto"

    def group(parts: list[dict], place: dict) -> None:
        """Add one part of the request: its making steps, then putting only what they made in the video."""
        first = len(long_steps)
        for part in parts:
            if str(part.get("block") or "").startswith("video."):
                part["params"] = {**part["params"], "video_model": part["params"].get("video_model") or vmodel}
                if faces in ("on", "off") and "keep_faces" not in part["params"]:
                    part["params"]["keep_faces"] = faces == "on"
        long_steps.extend(parts)
        long_steps.append({**place, "params": {**place["params"], "from_step": first}})

    t.doing = "the request" + (f": {str(body.get('title'))[:40]}" if body.get("title") else "")
    with t.one_step():
        for s in steps:
            op = s.get("op")
            if op == "join":
                at = 0.0
                for c in sorted(t.track("video")["clips"], key=lambda c: c["start"]):
                    c["start"] = round(at, 3)
                    at += c["out"] - c["in"]
            elif op == "shorter":
                _shorter_inline(t, float(s.get("seconds") or 0))
            elif op == "shorter_version":
                v = shorter_version(app, t, float(s.get("seconds") or 0))
                notes.append(f"Made a shorter version: {v['name']}.")
            elif op == "fade":
                kind = s.get("kind") if s.get("kind") in FADES else "short"
                for tr in t.data["tracks"]:
                    for c in tr["clips"]:
                        if c["kind"] != "text" and (s.get("clip") == "all" or c is _named(app, t, s.get("clip"))):
                            t.fade(c["id"], kind)
            elif op == "camera":
                c = _named(app, t, s.get("clip"))
                if c and c["kind"] == "image":
                    t.camera(c["id"], s.get("move") if s.get("move") in ("in", "out", "left", "right") else "in")
            elif op == "remove":
                c = _named(app, t, s.get("clip"))
                if c:
                    t.remove(c["id"])
                    notes.append("Removed from this video. The clip is still in your clips.")
            elif op == "move":
                c = _named(app, t, s.get("clip"))
                if c:
                    to = s.get("to")
                    at = 0.0 if to == "start" else t.track_end(t.find(c["id"])[0]) if to == "end" else float(to or 0)
                    t.move(c["id"], at)
            elif op == "title":
                at = float(s.get("at") or 0)
                t.add_text("titles", str(s.get("text") or "")[:120], at, at + 3, "middle")
            elif op == "music":
                notes.append("Vyru doesn't make music. Press + Music to add your own.")
            elif op == "subtitles":
                for c in t.track("voice")["clips"]:
                    long_steps.append({"name": "Subtitles", "block": "audio.transcribe",
                                       "params": {"audio": _src(t, c), "timeline": t.data["id"], "offset": c["start"] - c["in"]}})
            elif op == "voice":
                voice = _voice_for(app, s.get("who"))
                at = t.duration()
                group([{"name": "Speak it", "block": "audio.voice", "params": {"text": str(s.get("text") or "")[:600], "voice": voice}}],
                      {"name": "Put it in the video", "block": "timeline.place", "params": {"timeline": t.data["id"], "track": "voice", "at": at}})
            elif op == "sound":
                at = s.get("at")
                group([{"name": "Make the sound", "block": "audio.effects", "params": {"description": str(s.get("describe") or "")[:300]}}],
                      {"name": "Put it in the video", "block": "timeline.place", "params": {"timeline": t.data["id"], "track": "effects", "at": at}})
            elif op == "carry_on":
                last, is_last = _carry_source(app, t, s)
                if not last:
                    notes.append("Carrying on needs a video clip to continue from. Add one, or bring a picture to life first.")
                    continue
                steps_ = []
                src = last.get("item") or _src(t, last)
                # where the clip stops on the timeline (it may be trimmed): the new part starts there
                try:
                    from . import media
                    full = media.probe(app, media.resolve_file(app, src, ("video",)))["duration"] or 0.0
                except Exception:  # noqa: BLE001 - not readable now: from its end
                    full = 0.0
                stop = round(float(last.get("out") or 0), 3)
                at = stop if 0 < stop < full - 0.05 else None
                for k, sc in enumerate(_scenes(s)):
                    p = {"motion": sc["what"], "seconds": sc["seconds"], "join": False}
                    for key in ("new_people", "show_everyone", "camera"):
                        if sc.get(key):
                            p[key] = sc[key]
                    if k == 0:   # the first scene starts from your clip; the others from the scene before
                        p.update({"video": src, "start_at": at})
                        if sc["place"]:
                            p["people_from"] = {"video": src, "until": at}
                    if sc["place"]:
                        steps_.append({"name": f"Scene {k + 1}", "block": "video.new_place", "params": {**p, "place": sc["place"]}})
                    else:
                        steps_.append({"name": f"Scene {k + 1}", "block": "video.extend", "params": p})
                group(steps_, {"name": "Put it in the video", "block": "timeline.place", "params": {
                    "timeline": t.data["id"], "track": "video", "at": None, "all": True, "trim_to_start": last["id"],
                    **({} if is_last else {"after_clip": last["id"]})}})
                weight = "heavy"
            elif op == "build":   # every "from words" part of one request is ONE video: one shot plan, one job
                builds.append({"description": str(s.get("description") or "")[:2000], "seconds": float(s.get("seconds") or 20)})
            elif op == "life":
                c = _named(app, t, s.get("clip"))
                if not c or c["kind"] != "image":
                    notes.append("Bringing to life works on a still picture.")
                    continue
                group([{"name": "Bring it to life", "block": "video.animate", "params": {
                    "image": c.get("item") or _src(t, c), "motion": str(s.get("motion") or "")[:1500], "seconds": max(3.0, c["out"] - c["in"])}}],
                    {"name": "Put it in the video", "block": "timeline.place", "params": {"timeline": t.data["id"], "replace": c["id"]}})
                weight = "heavy"
        if builds:
            total = sum(b["seconds"] for b in builds)
            words = builds[0]["description"] if len(builds) == 1 else "\n".join(
                f"Scene {k + 1} (about {b['seconds']:g} s): {b['description']}" for k, b in enumerate(builds))
            group([{"name": "Make the video", "block": "video.long", "params": {"description": words[:4000], "seconds": total,
                                                                                "shape": t.data.get("shape")}}],
                  {"name": "Put it in the video", "block": "timeline.place", "params": {"timeline": t.data["id"], "track": "video", "at": None, "all": True}})
            weight = "heavy"
    if long_steps:
        title = str(body.get("title") or "").strip()
        jobs.append(_job(app, t, ("Video: " + title)[:80] if title else f"Making {t.data['name']}", long_steps, weight, body))
        if t.data.get("name") in ("New video", "", None) and title:
            t.data["name"] = title[:60]
            t.save()
    out = view(app, t)
    out["reply"] = reply
    out["notes"] = notes
    out["jobs"] = jobs
    return out


def _shorter_inline(t, seconds: float) -> None:
    from .timeline import clip_length
    total = t.duration()
    if seconds <= 0 or seconds >= total:
        return
    k = seconds / total
    at = 0.0
    for c in sorted(t.track("video")["clips"], key=lambda c: c["start"]):
        length = max(0.8, clip_length(c) * k)
        c["out"], c["start"] = round(c["in"] + length, 3), round(at, 3)
        at += length
    for tr in t.data["tracks"]:
        if tr["kind"] == "video":
            continue
        for c in list(tr["clips"]):
            c["start"] = round(c["start"] * k, 3)
            if c["start"] >= seconds:
                tr["clips"].remove(c)
            elif c["start"] + clip_length(c) > seconds:
                c["out"] = round(c["in"] + seconds - c["start"], 3)


def _src(t, c) -> str:
    return c.get("src") or ""


def _scenes(step: dict) -> list[dict]:
    """A carry-on's scenes from Gemma, cleaned: what happens, where (only when it moves), how long."""
    from .video_people import CAMERAS, MAX_CARRY, PIECE
    out = []
    for x in step.get("scenes") or []:
        if isinstance(x, str):
            x = {"what": x}
        if not isinstance(x, dict):
            continue
        what = str(x.get("what") or x.get("text") or "").strip()[:1500]
        place = str(x.get("place") or "").strip()[:200]
        try:
            secs = float(x.get("seconds") or PIECE)
        except (TypeError, ValueError):
            secs = PIECE
        camera = str(x.get("camera") or "").strip().lower().replace(" ", "_")
        camera = camera if camera in CAMERAS else ""
        if what or place or camera:
            out.append({"what": what or "The scene carries on naturally", "place": place,
                        "seconds": max(2.0, min(secs, MAX_CARRY)), "new_people": x.get("new_people") is True,
                        "camera": camera, "show_everyone": x.get("show_everyone") is True})
    return out or [{"what": "The scene carries on naturally", "place": "", "seconds": PIECE}]


def _voice_for(app, who) -> str | None:
    if not who:
        return None
    want = str(who).lower()
    for v in app.library.search(kind="voice", limit=200, include_private=True):
        if want in v["name"].lower():
            return v["id"]
    for ch in app.library.search(kind="character", limit=200, include_private=True):
        if want in ch["name"].lower() and ch["data"].get("voice"):
            return ch["data"]["voice"]
    return None


def _job(app, t, title, steps, weight, body) -> str:
    tonight = bool(body.get("overnight")) and weight == "heavy"
    jid = app.jobs.create(title, steps, weight, project_id=t.data.get("project_id"), start_now=not tonight, overnight=tonight)
    app.runner.publish_job(jid)
    return jid


SCRIPT_SYSTEM = """Read a script someone pasted and list who says what, in order. Keep each line's words exactly.
Lines without a speaker belong to the narrator. Reply with JSON only: {"lines": [{"who": "...", "line": "..."}]}"""


def script(app, t, body: dict) -> dict:
    """'Who speaks?': any pasted text works as a script; it's shown back as names and lines to check, then each
    line is spoken in its voice and the subtitles come from the same script."""
    text = str(body.get("text") or "").strip()[:20000]
    if body.get("lines"):   # checked by you: speak them
        at = t.duration() if body.get("at") is None else float(body["at"])
        steps = []
        for ln in body["lines"][:200]:
            speed = max(0.7, min(1.4, float(body.get("speed") or 1.0)))
            steps.append({"name": f"{ln.get('who') or 'Narrator'}: {str(ln.get('line'))[:30]}", "block": "audio.voice",
                          "params": {"text": str(ln.get("line") or "")[:600], "voice": ln.get("voice") or _voice_for(app, ln.get("who")),
                                     "speed": speed}})
            place = {"timeline": t.data["id"], "track": "voice", "at": None, "first_at": at}
            if body.get("subtitles", True):   # the Subtitles switch in the Speech panel
                place["subtitle"] = str(ln.get("line") or "")[:300]
            steps.append({"name": "Put it in the video", "block": "timeline.place", "params": place})
        return {"job": _job(app, t, "Voices from the script", steps, "standard", body)}
    lines = []
    for raw in text.splitlines():   # "NAME: line" is read directly; anything else is read by Gemma
        m = re.match(r"^\s*([A-Z][\w .'-]{0,30}):\s*(.+)$", raw)
        if m:
            lines.append({"who": m.group(1).strip(), "line": m.group(2).strip()})
        elif raw.strip():
            lines = []
            break
    if not lines and text:
        from .guide.gemma import parse_json
        data = parse_json(app.ollama.generate(app.guide_model(), text, system=SCRIPT_SYSTEM, json_format=True)) or {}
        lines = [{"who": str(x.get("who") or "Narrator")[:40], "line": str(x.get("line") or "")[:600]} for x in data.get("lines") or [] if x.get("line")]
    return {"lines": lines}


@register("timeline.place", "Put it in the video", "Video", "light", None,
          "Puts what the step before made into the video in progress: at the end, at a set time, or in place of a "
          "still it brought to life; each is one undo step.", accepts=("video", "audio"), produces=("timeline",))
def _place(ctx, params):
    """Put on the latest version of the video, with nobody else in between (you may have edited it while the job
    ran: those edits stay)."""
    from .timeline import Timeline
    with Timeline.change(ctx.app, params.get("timeline")) as t:
        return _place_in(ctx, params, t)


def _place_in(ctx, params, t):
    files = ctx.earlier_files()
    if params.get("from_step") is not None:   # one request, several parts: only what this part made
        job = ctx.runner.store.get(ctx.job["id"])
        files = [f for s in job["steps"][int(params["from_step"]):ctx.idx] for f in ((s.get("result") or {}).get("files") or [])]
    audio = [f for f in files if Path(f).suffix.lower() in (".wav", ".mp3", ".flac", ".m4a", ".ogg")]
    video = [f for f in files if Path(f).suffix.lower() in (".mp4", ".mov", ".webm", ".mkv")]
    track = params.get("track") or "video"
    picked = audio if track != "video" else video
    if not picked:
        raise PlainError("Nothing came out to put in the video.", "nothing_made")
    if not params.get("all"):
        picked = picked[-1:]
    # Undo names it ("Undo: add the new part", not "the last change")
    t.doing = {"video": "add the new part", "voice": "add the speech", "music": "add the music", "effects": "add the sound"}.get(track, "add")
    with t.one_step():
        if params.get("trim_to_start"):   # the clip it carries on from stops where the new part starts (a black or
            started = None                # blurred end of it is left out, as in a joined carry-on)
            job = ctx.runner.store.get(ctx.job["id"]) if getattr(ctx, "runner", None) else None
            for s in (job or {}).get("steps") or []:
                r = s.get("result") or {}
                if isinstance(r, dict) and r.get("started_at") is not None:
                    started = float(r["started_at"])
                    break
            try:
                _, c = t.find(params["trim_to_start"])
            except PlainError:
                c = None
            if c and started is not None and c["in"] + 0.1 < started < c["out"] - 0.05:
                end_before, cut = c["start"] + c["out"] - c["in"], round(c["out"] - started, 3)
                c["out"] = round(started, 3)
                for o in t.track(track)["clips"]:
                    if o is not c and o["start"] >= end_before - 0.01:
                        o["start"] = round(o["start"] - cut, 3)
        if params.get("replace"):
            tr, c = t.find(params["replace"])
            t.put_over(c["id"], picked[-1], c["start"])
        else:
            at = params.get("at")
            if at is None and params.get("first_at") is not None and not t.track(track)["clips"]:
                at = float(params["first_at"])
            ripple = None
            if params.get("after_clip"):   # carried on from a clip in the middle: right after it; the rest moves along
                try:
                    _, ac = t.find(params["after_clip"])
                    at = ripple = round(ac["start"] + ac["out"] - ac["in"], 3)
                except PlainError:
                    pass
            for f in picked:
                later = [o for o in t.track(track)["clips"] if ripple is not None and o["start"] >= ripple - 0.01]
                c = t.add_clip(track, f, at, item=ctx.app.library.find_by_file(str(f)))
                if ripple is not None:
                    span = round(c["out"] - c["in"], 3)
                    for o in later:
                        o["start"] = round(o["start"] + span, 3)
                    ripple = at = round(c["start"] + span, 3)
                if params.get("subtitle"):
                    t.add_text("subtitles", params["subtitle"], c["start"], c["start"] + (c["out"] - c["in"]))
                if ripple is None:
                    at = None
    return {"timeline": t.data["id"], "files": []}
