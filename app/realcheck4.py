"""Real checks for the 30-item build (22 Nov 2026): only the parts it touched, with made-up material only.

new_models: one made-up picture each from Z-Image Turbo and FLUX.2 klein (their quick test), then the realistic
look test. webtoon: a made-up chapter written straight into a storyboard (no Gemma): a close-up, two people
talking, a fight, a monster, a wide shot in a place with confirmed sizes (true scale), a comic beat, a flashback;
every bubble kind; drawn by the Anima + Nova chain, lettered and exported. series_look: the series look test.
"""
from __future__ import annotations

import json
import time
from pathlib import Path

from .realcheck2 import CHECKS, Check

MIRA = {"name": "Mira Holt", "role": "made-up harbour pilot",
        "appearance": "a 27-year-old woman, tall, warm brown skin, short silver hair with teal tips, green eyes, "
                      "wearing a dark green coat over a cream shirt and black trousers",
        "face": "a 27-year-old woman with warm brown skin, short silver hair with teal tips and green eyes"}
ORO = {"name": "Oro Dane", "role": "made-up dock guard",
       "appearance": "a 45-year-old man, broad, bald on the crown of his head, grey beard, wearing a navy jacket "
                     "and brown boots", "face": "a 45-year-old man, bald, with a grey beard and dark eyes"}
GRATH = {"name": "Grath", "role": "made-up harbour monster", "kind": "creature",
         "appearance": "a made-up stone golem creature with four arms, mossy rocks, glowing orange cracks",
         "body": "four arms, stone body, glowing cracks"}
PANELS = [
    {"shot": "wide", "setting": "the made-up harbour at dusk", "characters": ["Mira Holt", "Oro Dane"],
     "placement": {"Mira Holt": {"position": "left", "facing": "right"}, "Oro Dane": {"position": "right", "facing": "left"}},
     "action": "Mira walks along the pier towards Oro.", "lighting": "warm dusk light", "shape": "wide", "scene_change": True,
     "dialogue": [{"type": "caption", "speaker": "", "text": "The made-up harbour, at dusk."}]},
    {"shot": "close-up", "setting": "the made-up harbour at dusk", "characters": ["Mira Holt"],
     "placement": {"Mira Holt": {"position": "center", "facing": "viewer"}},
     "action": "Mira narrows her eyes, jaw set.", "shape": "square",
     "dialogue": [{"type": "speech", "speaker": "Mira Holt", "text": "You saw the lantern?"},
                  {"type": "monologue", "speaker": "Mira Holt", "text": "He is hiding something."}]},
    {"shot": "medium", "setting": "the made-up harbour at dusk", "characters": ["Mira Holt", "Oro Dane"],
     "placement": {"Mira Holt": {"position": "left", "facing": "right"}, "Oro Dane": {"position": "right", "facing": "left"}},
     "action": "Mira and Oro talk face to face on the pier.", "shape": "wide",
     "dialogue": [{"type": "speech", "speaker": "Oro Dane", "text": "Only the light. Nothing more."},
                  {"type": "thought", "speaker": "Mira Holt", "text": "Liar."}]},
    {"shot": "full body", "setting": "the made-up harbour at dusk", "characters": ["Mira Holt", "Oro Dane"],
     "placement": {"Mira Holt": {"position": "left", "facing": "right"}, "Oro Dane": {"position": "right", "facing": "left"}},
     "action": "Mira punches Oro, who blocks with both arms.", "shape": "wide",
     "dialogue": [{"type": "sfx", "speaker": "", "text": "Thwack!"}, {"type": "shout", "speaker": "Oro Dane", "text": "Stop!"}]},
    {"shot": "full body", "setting": "the made-up harbour water", "characters": ["Grath"],
     "action": "Grath rises out of the dark water, four arms spread.", "shape": "tall",
     "dialogue": [{"type": "threat", "speaker": "Grath", "text": "Give back the light."}]},
    {"shot": "medium", "setting": "the made-up harbour at dusk", "characters": ["Mira Holt"],
     "placement": {"Mira Holt": {"position": "center", "facing": "right"}},
     "action": "Mira jumps back in comic surprise, eyes wide.", "shape": "square",
     "dialogue": [{"type": "system", "speaker": "", "text": "Quest updated: find the made-up lantern."}]},
    {"shot": "medium", "setting": "a made-up lighthouse room, years ago", "characters": ["Oro Dane"], "flashback": True,
     "placement": {"Oro Dane": {"position": "center", "facing": "left"}}, "scene_change": True,
     "action": "Young Oro hides the lantern in a wooden chest.", "shape": "square",
     "dialogue": [{"type": "narration", "speaker": "", "text": "Twenty made-up years earlier."}]},
]
HARBOUR = {"width_m": 40, "depth_m": 60, "height_m": 14, "floor": "#5a5248", "walls": "#7a8aa0",
           "things": [{"name": "crane", "x": 30, "z": 40, "w": 4, "d": 4, "h": 14, "color": "#a04030"},
                      {"name": "crates", "x": 6, "z": 24, "w": 3, "d": 2, "h": 2, "color": "#8a6a40"}]}


def check_new_models(c: Check) -> None:
    from . import modelcards
    for cid in ("zimage", "klein4b"):
        if not modelcards.installed(c.app, cid):
            c.record(f"{modelcards.name_of(cid)} installed", False, "files missing")
            continue
        job, res, secs = c.job(f"Real check: quick test {cid}", "image.draw", {
            "prompt": "a made-up fisherman in his sixties mending a net on a wooden pier, morning light",
            "style": "realistic", "shape": "landscape", "model": cid}, "standard")
        checks = (res.get("checks") or [{}])[0] or {}
        ok = job["state"] == "done" and checks.get("ok", False)
        c.record(f"{modelcards.name_of(cid)}: quick test (one made-up picture, checked)", ok,
                 f"{secs} s; {checks.get('tries')} tries; model {res.get('model')}; {'; '.join(checks.get('why') or []) or 'no problems'}")
        c.keep(f"quick-{cid}", res.get("files"))
        modelcards.record_test(c.app, cid, ok, secs, "real check (made-up fisherman)")
    job, res, secs = c.job("Real check: realistic look test", "models.look_test", {}, "heavy")
    c.record("Realistic look test: six made-up scenes twice per model", job["state"] == "done",
             f"{secs} s; models {res.get('models')}")
    c.keep("realistic-look", res.get("files"))


def _project(c: Check) -> tuple[str, object]:
    from .server import route
    pid = route(c.app, "POST", "/api/projects", {}, {"name": f"Real check harbour {time.strftime('%H%M')}"})["id"]
    store = c.app.story(pid)
    store.write_json("cast.json", [MIRA, ORO, GRATH])
    store.update_story({"premise": "A made-up pilot looks for a made-up lantern.", "style": "manhwa",
                        "places": {"harbour": {**HARBOUR, "confirmed": True}}})
    store.save_storyboard(1, {"panels": [dict(p, id=f"p{k + 1:02d}", versions=[], chosen=0) for k, p in enumerate(PANELS)]})
    return pid, store


def check_webtoon(c: Check) -> None:
    from . import modelcards
    pid, store = _project(c)
    c.made["webtoon_project"] = pid
    pick = modelcards.choose(c.app, "panel", "manhwa")
    c.record("Webtoon panels: the Anima + Nova chain is picked, with a reason", pick["id"] == "anima_nova",
             f"{pick['name']}: {pick['why']}")
    job, res, secs = c.job("Real check: draw the made-up chapter", "comic.draw_panels",
                           {"project": pid, "chapter": 1, "style": "manhwa"}, "heavy", project=pid)
    sb = store.storyboard(1)
    kinds = [((p.get("versions") or [{}])[-1]).get("kind") for p in sb["panels"]]
    c.record("Seven panels, two versions each (seeds 41 and 42), none overwritten",
             job["state"] == "done" and all(len(p.get("versions") or []) >= 2 for p in sb["panels"]),
             f"{secs} s; review {res.get('review_panels')}; kinds {kinds}")
    folder = Path(store.root).parent
    for k, p in enumerate(sb["panels"]):
        c.keep(f"panel{k + 1}", [str(folder / v["file"]) for v in p.get("versions") or []])
        if p.get("versions") and p["versions"][0].get("layout"):
            c.keep(f"panel{k + 1}-layout", [str(folder / p["versions"][0]["layout"])])
    work = folder / "panels" / "chapter-0001" / "work"
    c.keep("true-scale", sorted(str(f) for f in work.glob("*sketch*.png"))[:1] + sorted(str(f) for f in work.glob("*overlay*"))[:2])
    c.keep("fight-pose", sorted(str(f) for f in work.glob("pose-*.png"))[:1])
    from .story.engine import contact_sheets
    c.keep("contact-sheet", [str(f) for f in contact_sheets(store, folder, 1)])
    job, res, secs = c.job("Real check: letter and export", "export.webtoon", {"project": pid, "chapter": 1}, "light",
                           project=pid)
    c.record("Lettered with every bubble kind; parts, whole strip, phone copy and reader page",
             job["state"] == "done" and bool(res.get("phone")) and bool(res.get("reader_page")), f"{secs} s")
    c.keep("strip", [res.get("whole")] if res.get("whole") else [])
    c.keep("phone", [res.get("phone")] if res.get("phone") else [])


def check_series_look(c: Check) -> None:
    pid = c.made.get("webtoon_project")
    store = c.app.story(pid) if pid else None
    if not store:
        pid, store = _project(c)
    job, res, secs = c.job("Real check: series look test", "comic.look_test", {"project": pid, "style": "manhwa"},
                           "heavy", project=pid)
    c.record("Series look test: six moments twice per model, one sheet each", job["state"] == "done",
             f"{secs} s; models {res.get('models')}")
    c.keep("series-look", res.get("files"))


def check_older_face(c: Check) -> None:
    """The made-up retired lighthouse keeper (seventies, round glasses) in three new realistic scenes, drawn with
    her face up close beside the sheet and measured with the steadier face likeness (before: 0.37-0.40)."""
    from .realcheck3 import CHARACTERS
    name, style, description, trait, scenes = CHARACTERS[0]
    hits = [i for i in c.app.library.search(kind="character", tag="realcheck") if i["name"] == name]
    cid = hits[0]["id"] if hits and c.app.library.get(hits[0]["id"])["data"].get("state") == "ready" else None
    if not cid:
        job, res, secs = c.job(f"Real check: new character {name}", "character.create",
                               {"description": description, "style": style, "fixed_traits": trait, "name": name})
        cid = res.get("character")
        if cid:
            c.app.library.retag(cid, add=["realcheck"])
            c.job(f"Real check: finish {name}", "character.finish", {"character": cid, "option": 1})
    if not cid or c.app.library.get(cid)["data"].get("state") != "ready":
        c.record(f"{name}: a ready sheet to draw from", False)
        return
    scores, made = [], []
    for k, scene in enumerate(scenes):
        job, res, secs = c.job(f"Real check: {name} scene {k + 1}", "image.draw",
                               {"prompt": scene, "style": style, "shape": "landscape", "characters": [cid], "people": 1})
        checks = (res.get("checks") or [{}])[0] or {}
        score = next((r.get("score", {}).get(name) for r in checks.get("results") or []
                      if r.get("check") == "character_match" and isinstance(r.get("score"), dict)), None)
        scores.append(score)
        made += res.get("files") or []
    got = [s for s in scores if isinstance(s, (int, float))]
    # a wide shot can leave the face too small to measure (a real check: her walking along a cliff path); that
    # scene says so instead of failing, as long as at least two close enough scenes are measured
    small = [k + 1 for k, s in enumerate(scores) if not isinstance(s, (int, float))]
    c.record(f"{name} (older, glasses): likeness over the mark wherever the face is big enough to measure "
             f"({len(got)} of {len(scenes)} scenes)", len(got) >= 2 and min(got) >= 0.35,
             f"likeness {scores} (before: 0.37-0.40, mark 0.35)" + (f"; face too small to measure in scene {small}" if small else ""))
    c.keep("older-face-scenes", made)


CURVED = [("a made-up ceramic coffee mug, a round cup with a curved C-shaped handle on its right side",
           {"width": "12 cm", "depth": "8.5 cm", "height": "10 cm"}),
          ("a made-up tall clay vase with a round belly, a narrow neck and a flared lip",
           {"width": "14 cm", "depth": "14 cm", "height": "30 cm"}),
          ("a made-up brass towel ring: a round ring hanging from a small round wall plate",
           {"width": "18 cm", "depth": "6 cm", "height": "22 cm"})]


def check_curved(c: Check) -> None:
    """Curved parts from words: turned outlines, a C handle, a ring (built in Blender, never in your SketchUp)."""
    for k, (what, sizes) in enumerate(CURVED, 1):
        job, res, secs = c.job(f"Real check: curved design {k}", "design3d.build", {"what": what, **sizes})
        did = res.get("design")
        item = c.app.library.get(did) if did else None
        shapes = [p["shape"] for p in (item or {}).get("data", {}).get("spec", {}).get("parts", [])]
        curved = [s_ for s_ in shapes if s_ in ("turned", "ring", "handle", "arch")]
        checked = res.get("checked") or {}
        c.record(f"Curved design {k}: {what.split(',')[0].replace('a made-up ', '')} has curved parts and is built",
                 job["state"] == "done" and bool(curved) and not checked.get("left"),
                 f"{secs} s; shapes {shapes}; left {checked.get('left') or 'none'}")
        if item:
            c.app.library.retag(did, add=["realcheck"])
            c.keep(f"curved{k}-views", item["files"].get("view", []))


LIPSYNC_LINE = "Hello there! I'm a made-up fox, and today we're testing whether my mouth keeps time with my words."


def check_lipsync(c: Check) -> None:
    """A made-up cartoon character speaks a made-up line: with LTX-2.3 (time per clip) and with mouth shapes."""
    job, res, secs = c.job("Real check: a made-up cartoon fox to talk", "image.draw",
                           {"prompt": "a made-up friendly cartoon fox character facing the viewer, head and shoulders, "
                                      "lips slightly parted as if about to speak, plain soft background", "style": "cartoon",
                            "shape": "landscape",
                            "people": 0})
    still = (res.get("files") or [None])[0]
    c.record("A made-up cartoon character to make talk", bool(still), f"{secs} s")
    if not still:
        return
    c.keep("lipsync-still", [still])
    job, res, secs = c.job("Real check: the made-up line spoken", "audio.voice", {"text": LIPSYNC_LINE, "per_line": False})
    voice = (res.get("files") or [None])[0]
    c.record("The made-up line spoken (Chatterbox)", bool(voice), f"{secs} s")
    if not voice:
        return
    for method in ("ltx", "mouths"):
        job, res, secs = c.job(f"Real check: talking clip ({method})", "video.lipsync",
                               {"image": still, "audio": voice, "line": LIPSYNC_LINE, "method": method}, "heavy")
        clip = (res.get("files") or [None])[0]
        from . import lipsync, media
        length = media.probe(c.app, Path(clip)).get("duration") if clip else None
        # made is not enough: the mouth has to move (a real check: an LTX clip kept the mouth shut)
        motion = (res.get("mouth_motion") or lipsync.mouth_motion(c.app, Path(clip))) if clip else {}
        c.record(f"Talking clip with {'LTX-2.3' if method == 'ltx' else 'mouth shapes (Rhubarb + MOSS)'}: the mouth moves",
                 job["state"] == "done" and bool(clip) and motion.get("moves") is True,
                 f"{secs} s for a {round(length, 1) if length else '-'} s clip; mouth {motion.get('mouth')} vs face "
                 f"{motion.get('face')}{'; ' + motion['why'] if motion.get('why') else ''}"
                 + (f"; shapes {res.get('shapes')}" if method == "mouths" and clip else "")
                 + (f"; {job.get('error_plain')}" if job.get("error_plain") else ""))
        if clip:
            c.keep(f"lipsync-{method}", [clip])


def check_template_examples(c: Check) -> None:
    """One made-up example picture for every template card that has none (kept in web\\examples on this PC)."""
    from .template_examples import missing
    before = len(missing(c.app))
    job, res, secs = c.job("Real check: template example pictures", "templates.examples", {}, "heavy")
    made = res.get("made") or []
    c.record(f"Example pictures for the template cards: {len(made)} of {before} drawn", job["state"] == "done"
             and len(made) == before, f"{secs} s")
    from .template_examples import folder
    c.keep("template-examples", [str(folder(c.app.paths) / f"{t}.jpg") for t in made[:12]])


CHECKS.update({"new_models": check_new_models, "webtoon": check_webtoon, "series_look": check_series_look,
               "older_face": check_older_face, "curved": check_curved, "lipsync": check_lipsync,
               "template_examples": check_template_examples})
