"""Real checks for the characters build (agreed 25 Nov 2026: tests first, then one build). Made-up material only, in
the test copy that is wiped afterwards; pictures go to logs\\small-tests-<time> for Claude to look at.

- cartoon, dog, creature: what Vyru's carry-on check does today with a made-up cartoon character, a made-up dog and
  a made-up creature, and whether a whole-body measure tells the same one from a lookalike. Grounding DINO finds it
  by name ("dog", "green dragon"); SigLIP 2 and the drawn-character model (CCIP) compare the crops. The lookalike is
  drawn the same way as the original still (same words but two details), so the two stills are a fair pair.
- ref2va (after its approved download): MiniMax H3's reference-to-video model with the cafe pair's own reference
  pictures. Does it carry on smoothly from the upload (its start frame, or its last second as a clip, anchored at
  frame 0), or does it only suit new scenes (the same pair somewhere new)? ComfyUI's own R2V example settings.
"""
from __future__ import annotations

import json
import shutil
import time
from pathlib import Path

import numpy as np

SUBJECTS = {
    "cartoon": {
        "style": "cartoon", "people": 1, "find": "woman",
        "a": "a simple cartoon of a made-up young woman with a purple ponytail, round glasses, a yellow raincoat and red "
             "boots, standing on a path in a sunny park, full body, bold outlines and flat bright colours",
        "b": "a simple cartoon of a made-up young woman with a short purple bob and no glasses, a yellow raincoat and "
             "red boots, standing on a path in a sunny park, full body, bold outlines and flat bright colours",
        "move": "she waves at the camera and smiles",
        "more": "she opens a red umbrella and starts walking along the path"},
    "dog": {
        "style": "realistic", "people": 0, "find": "dog",
        "a": "a realistic photo of a made-up beagle with a white blaze down its face and a dark brown patch over its "
             "left eye, sitting on green grass in a garden, full body, daylight",
        "b": "a realistic photo of a made-up beagle with an all-brown head, no white blaze and no eye patch, sitting "
             "on green grass in a garden, full body, daylight",
        "move": "the dog wags its tail and looks around",
        "more": "the dog stands up and trots across the grass towards the camera"},
    "creature": {
        "style": "realistic", "people": 0, "find": "green dragon",
        "a": "a made-up green dragon with golden eyes, small curled horns and a row of orange spikes along its back, "
             "standing on a mossy rock in a misty forest, full body, fantasy film still",
        "b": "a made-up green dragon with blue eyes, long straight horns and no spikes on its back, standing on a "
             "mossy rock in a misty forest, full body, fantasy film still",
        "move": "the green dragon lifts its head and blinks",
        "more": "the green dragon spreads its wings and roars"},
}

# the made-up cafe pair (as Gemma described them in the carry-on real check of 25 Nov 2026), the same for both chains
CAFE = ("Two people at a cafe table by a sunny window: a middle-aged woman with short red hair in a dark green "
        "jacket, and an older man with grey hair, a grey beard and glasses in a navy blue sweater.")
CAFE_MOVES = ("they keep talking and the woman laughs",
              "the man lifts his glass and they both smile",
              "they put their glasses down and keep chatting")
CAFE_SEEDS = (101, 202, 303)


def characters_test(app, api, run, files_of, items_of, report, say, out, pid,
                    scenes=("cartoon", "dog", "creature")) -> None:
    """ref2va, ref2va_chain and look run only when asked for by name ("characters:look"): they need the approved
    download."""
    for key in scenes:
        if key in SUBJECTS:
            try:
                _subject(app, api, run, files_of, items_of, report, say, out, pid, key, SUBJECTS[key])
            except Exception as e:  # noqa: BLE001
                report(False, f"Characters {key}: {type(e).__name__}: {str(e)[:300]}")
    if "ref2va" in scenes:
        try:
            _ref2va(app, run, report, say, out, pid)
        except Exception as e:  # noqa: BLE001
            report(False, f"Reference to video: {type(e).__name__}: {str(e)[:300]}")
    if "look" in scenes:
        try:
            _look(app, api, run, files_of, items_of, report, say, out, pid)
        except Exception as e:  # noqa: BLE001
            report(False, f"Look on a made-up person: {type(e).__name__}: {str(e)[:300]}")
    if "ref2va_chain" in scenes:
        try:
            _ref2va_chain(app, run, report, say, out, pid)
        except Exception as e:  # noqa: BLE001
            report(False, f"Reference to video, three carry-ons: {type(e).__name__}: {str(e)[:300]}")


# ------------------------------------------------------------------ whole-body measures (no fixed lists)

def thing_crops(app, pictures: list[Path], phrase: str, folder: Path) -> tuple[list, list[float]]:
    """The best box for the words in each picture (Grounding DINO), cropped; None where it isn't found."""
    from .checks import measures as m
    store = app.check_models
    folder.mkdir(parents=True, exist_ok=True)
    crops, scores = [], []
    for k, p in enumerate(pictures):
        img = m.load_rgb(p)
        hits = m.find_things(img, [phrase], store, box_threshold=0.3)
        if not hits:
            crops.append(None)
            scores.append(0.0)
            continue
        c = m.crop(img, hits[0]["box"], pad=0.05)
        c.save(folder / f"{k:02d}.png")
        crops.append(c)
        scores.append(round(float(hits[0]["score"]), 2))
    return crops, scores


def compare_crops(app, refs: list, groups: dict[str, list]) -> dict:
    """Each group's crops against the reference crops: SigLIP 2 (best likeness, higher is closer) and CCIP (least
    difference, lower is closer). The references are also compared with each other, one left out at a time (the
    spread of the same thing in its own video)."""
    from .checks import measures as m
    store = app.check_models
    refs = [c for c in refs if c is not None]
    if len(refs) < 2:
        return {"refs": len(refs)}
    names, crops = ["ref"] * len(refs), list(refs)
    for g, cs in groups.items():
        for c in cs:
            if c is not None:
                names.append(g)
                crops.append(c)
    sig = m.image_vectors(crops, store)
    S = sig @ sig.T
    D = None
    if store.has("ccip_feat", "ccip_metrics"):
        V = np.concatenate([m.character_vectors(crops[k:k + 16], store) for k in range(0, len(crops), 16)])
        D = m.character_differences(V, store)
    R = list(range(len(refs)))
    out = {"refs": len(refs)}

    def summary(rows):
        def stats(vals):
            vals = sorted(vals)
            return [round(vals[0], 3), round(float(np.median(vals)), 3), round(vals[-1], 3)] if vals else None
        sig_v = [max(S[i, j] for j in R if j != i) for i in rows]
        res = {"n": len(rows), "siglip": stats([float(v) for v in sig_v])}
        if D is not None:
            res["ccip"] = stats([float(min(D[i, j] for j in R if j != i)) for i in rows])
        return res
    out["upload"] = summary(R)
    for g in groups:
        rows = [i for i, n in enumerate(names) if n == g]
        if rows:
            out[g] = summary(rows)
    return out


def _subject(app, api, run, files_of, items_of, report, say, out, pid, key, spec) -> None:
    from . import media
    from . import video_people as vp
    work = app.paths.cache / "characters_test" / key
    work.mkdir(parents=True, exist_ok=True)
    stills = {}
    for which in ("a", "b"):
        job, secs = run(app.jobs.create(f"made-up {key} {which}", [{"name": "Draw", "block": "image.draw", "params": {
            "prompt": spec[which], "style": spec["style"], "people": spec["people"], "shape": "landscape"}}],
            "standard", project_id=pid, start_now=True))
        pic = next((f for f in files_of(job) if f.lower().endswith((".png", ".jpg", ".webp"))), None)
        if job["state"] != "done" or not pic:
            raise RuntimeError(f"no made-up picture {which} ({job['state']}: {job.get('error_plain')})")
        stills[which] = ((items_of(job) or [None])[0], Path(pic))
        shutil.copyfile(pic, out / f"ch_{key}_{which}.png")
    t0 = time.time()
    job, secs = run(app.jobs.create(f"made-up {key} clip", [{"name": "Animate", "block": "video.animate", "params": {
        "image": stills["a"][0], "motion": spec["move"], "seconds": 5}}], "heavy", project_id=pid, start_now=True))
    clip = next((f for f in files_of(job) if f.endswith(".mp4")), None)
    if job["state"] != "done" or not clip:
        raise RuntimeError(f"no clip ({job['state']}: {job.get('error_plain')})")
    item = app.library.get((items_of(job) or [""])[0]) or {}
    first_checks = (item.get("data") or {}).get("checks") or {}
    upload = work / "upload.mp4"
    shutil.copyfile(clip, upload)
    shutil.copyfile(clip, out / f"ch_{key}_upload.mp4")
    say(f"INFO  {key}: still a and b drawn, 5 s clip from a in {secs / 60:.1f} min; Vyru's check of the clip ok "
        f"{first_checks.get('ok')} {first_checks.get('why')}")
    iid = app.library.add("result", f"Made-up {key}", files={"video": [str(upload)]}, recipe={"uploaded": upload.name},
                          tags=["uploaded", "video"], project_id=pid)
    if spec["people"] == 0:   # "Who's in this video?": the animal or creature gets a card (Gemma names it)
        t1 = time.time()
        cast = api("POST", f"library/{iid}/cast", {})
        cards = cast.get("cards") or []
        say(f"INFO  {key}: Who's in this video? ({time.time() - t1:.0f} s) "
            f"{[(c['name'], c['kind'], c.get('what'), c.get('seen')) for c in cards]}")
        pics = [Path(x) for c in cards for x in c.get("pictures") or [] if Path(x).is_file()]
        if pics:
            vp.contact_sheet(pics, out / f"ch_{key}_cards.jpg", width=192, columns=4)
    r = api("POST", f"library/{iid}/carry_on", {"motion": spec["more"] + ", for 10 seconds", "seconds": 5})
    if "job" not in r:
        raise RuntimeError(f"asked instead of starting: {r.get('question')}")
    job, secs = run(r["job"], limit=3 * 3600)
    res = job["steps"][0].get("result") or {}
    if job["state"] != "done" or not res.get("files"):
        raise RuntimeError(f"the carry-on didn't finish ({job['state']}: {job.get('error_plain')})")
    new = Path(res["files"][0])
    shutil.copyfile(new, out / f"ch_{key}_new_part.mp4")
    say(f"INFO  {key}: carry-on events {job_events(app, job['id'], ('keep_faces', 'carry_things', 'carry_on_things', 'video_check'))}")
    item = app.library.get(res["items"][0]) or {}
    checks = (item.get("data") or {}).get("checks") or {}
    people = vp.people_of_video(app, upload, None, None)
    up_frames = media.sample_frames(app, upload, work / "frames_upload", n=8)
    new_frames = media.sample_frames(app, new, work / "frames_new", n=12)
    vp.contact_sheet(up_frames, out / f"ch_{key}_upload.jpg", width=384, columns=4)
    vp.contact_sheet(new_frames, out / f"ch_{key}_new_part.jpg", width=384, columns=4)
    phrase = spec["find"]
    up_c, up_s = thing_crops(app, up_frames, phrase, work / "crops_upload")
    new_c, new_s = thing_crops(app, new_frames, phrase, work / "crops_new")
    a_c, a_s = thing_crops(app, [stills["a"][1]], phrase, work / "crops_a")
    b_c, b_s = thing_crops(app, [stills["b"][1]], phrase, work / "crops_b")
    crops = sorted((work / "crops_upload").glob("*.png")) + sorted((work / "crops_new").glob("*.png"))
    if crops:
        vp.contact_sheet(crops + sorted((work / "crops_a").glob("*.png")) + sorted((work / "crops_b").glob("*.png")),
                         out / f"ch_{key}_crops.jpg", width=192, columns=8)
    got = compare_crops(app, up_c, {"new": new_c, "still_a": a_c, "lookalike_b": b_c})
    found_up = sum(1 for c in up_c if c is not None)
    found_new = sum(1 for c in new_c if c is not None)
    report(found_up >= len(up_frames) // 2 and found_new >= len(new_frames) // 2,
           f"Characters {key}: carry-on 10 s in {secs / 60:.1f} min ({(time.time() - t0) / 60:.1f} min with the clip); "
           f"Vyru found {len(people['people'])} people ({people.get('style')}, {people.get('family')}); Vyru's check "
           f"ok {checks.get('ok')} tries {checks.get('tries')} {checks.get('why')}; '{phrase}' found in {found_up}/{len(up_frames)} "
           f"upload frames {up_s}, {found_new}/{len(new_frames)} new frames {new_s}, still a {a_s}, lookalike b {b_s}; "
           f"measures [least, median, most]: {json.dumps(got)}")


def job_events(app, jid: str, kinds) -> list[dict]:
    found = []
    for f in sorted(app.paths.logs.glob("vyru-*.log")):
        for line in f.read_text(encoding="utf-8", errors="replace").splitlines():
            if f'"job": "{jid}"' in line:
                e = json.loads(line)
                if e.get("event") in kinds:
                    found.append({k: v for k, v in e.items() if k not in ("t", "job")})
    return found


def _look(app, api, run, files_of, items_of, report, say, out, pid) -> None:
    """A look on a made-up person: the woman of the made-up cafe pair gets a made-up silver armour picture dropped on
    her card (only the clothes), then a 10 s carry-on keeping faces: does the armour come on, does her face stay hers?"""
    from . import media
    from . import video_people as vp
    made = sorted((app.paths.root / "logs").glob("small-tests-*/carry_upload.mp4"))
    if not made:
        raise RuntimeError("no made-up upload from an earlier carry-on test")
    work = app.paths.cache / "look_test"
    work.mkdir(parents=True, exist_ok=True)
    upload = work / "made_up_upload.mp4"
    shutil.copyfile(made[-1], upload)
    people0 = vp.people_of_video(app, upload, None, None)
    job, secs = run(app.jobs.create("made-up armour", [{"name": "Draw", "block": "image.draw", "params": {
        "prompt": "a made-up suit of shining silver plate armour on a shop mannequin, full body, plain grey studio "
                  "background, product photo", "style": "realistic", "people": 0, "shape": "portrait"}}], "standard",
        project_id=pid, start_now=True))
    armour = (items_of(job) or [None])[0]
    pic = next((f for f in files_of(job) if f.lower().endswith((".png", ".jpg", ".webp"))), None)
    if job["state"] != "done" or not armour:
        raise RuntimeError(f"no made-up armour picture ({job['state']}: {job.get('error_plain')})")
    shutil.copyfile(pic, out / "look_armour.png")
    iid = app.library.add("result", "Made-up cafe", files={"video": [str(upload)]}, recipe={"uploaded": upload.name},
                          tags=["uploaded", "video"], project_id=pid)
    cast = api("POST", f"library/{iid}/cast", {})
    persons = [c for c in cast.get("cards") or [] if c["kind"] == "person" and c.get("in_scene")]
    if not persons:
        raise RuntimeError(f"no person cards: {[(c['name'], c['kind']) for c in cast.get('cards') or []]}")
    pics = [Path(x) for c in persons for x in (c.get("pictures") or [])[:2] if Path(x).is_file()]
    if pics:
        vp.contact_sheet(pics, out / "look_cards.jpg", width=192, columns=4)
    who = persons[0]
    api("POST", f"library/{iid}/cast", {"op": "rename", "id": who["id"], "name": "Mona"})
    cast = api("POST", f"library/{iid}/cast", {"op": "look", "id": who["id"], "picture": armour, "take": "clothes"})
    card = next(c for c in cast["cards"] if c["id"] == who["id"])
    say(f"INFO  Look: cards {[(c['name'], c['kind']) for c in cast['cards']]}; Mona's looks "
        f"{[x['name'] for x in card.get('looks') or []]}, wearing {card.get('wearing')}")
    r = api("POST", f"library/{iid}/carry_on", {"motion": "they keep talking, for 10 seconds", "seconds": 10,
                                                 "keep_faces": "on"})
    if "job" not in r:
        raise RuntimeError(f"asked instead of starting: {r.get('question')}")
    job, secs = run(r["job"], limit=3 * 3600)
    res = job["steps"][0].get("result") or {}
    if job["state"] != "done" or not res.get("files"):
        raise RuntimeError(f"the carry-on didn't finish ({job['state']}: {job.get('error_plain')})")
    new = Path(res["files"][0])
    shutil.copyfile(new, out / "look_new_part.mp4")
    item = app.library.get(res["items"][0]) or {}
    checks = (item.get("data") or {}).get("checks") or {}
    frames = media.sample_frames(app, new, work / "frames_new", n=12)
    vp.contact_sheet(frames, out / "look_new_part.jpg", width=384, columns=4)
    rep = vp.check_frames(app, frames, people0, None, None, end_matters=False)
    like = {}
    for row in rep["rows"]:
        for name, sc in row["scores"].items():
            like.setdefault(name, []).append(sc)
    report(True, f"Look on a made-up person: 10 s in {secs / 60:.1f} min; Vyru's check ok {checks.get('ok')} tries "
                 f"{checks.get('tries')} {checks.get('why')}; looks kept {item.get('recipe', {}).get('looks')}; faces "
                 f"{ {k: [round(min(v), 2), round(sum(v) / len(v), 2)] for k, v in like.items()} }; events "
                 f"{job_events(app, job['id'], ('keep_faces', 'video_check'))}")


# ------------------------------------------------------------------ the cafe pair: measures shared by anchors and ref2va

def cafe_pair(app, work: Path) -> dict:
    """The made-up cafe upload of the earlier carry-on tests, its people and a clear start frame at its end."""
    from . import media
    from . import video_people as vp
    from .video_blocks import _size
    made = sorted((app.paths.root / "logs").glob("small-tests-*/carry_upload.mp4"))
    if not made:
        raise RuntimeError("no made-up upload from an earlier carry-on test")
    work.mkdir(parents=True, exist_ok=True)
    upload = work / "made_up_upload.mp4"
    shutil.copyfile(made[-1], upload)
    dur = media.probe(app, upload)["duration"]
    people = vp.people_of_video(app, upload, None, None)
    scene = vp.scene_people(people)
    start, at = vp.clear_frame_before(app, upload, dur, work / "start.png", duration=dur)
    w, h = _size(start, "normal")
    return {"upload": upload, "dur": dur, "people": people, "scene": scene, "names": [p["name"] for p in scene],
            "sheets": [p["sheet"] for p in scene][:2], "people_file": Path(people["folder"]) / "people.json",
            "start": start, "at": at, "w": w, "h": h}


def measure_people(app, clip: Path, cafe: dict, work: Path, out: Path, name: str) -> dict:
    """8 frames of a clip against the cafe pair: likeness per person, frames with both, strangers."""
    from . import media
    from . import video_people as vp
    frames = media.sample_frames(app, clip, work / f"frames_{name}", n=8)
    rep = vp.check_frames(app, frames, cafe["people"], None, None, end_matters=False)
    like = {}
    for r in rep["rows"]:
        for who, s_ in r["scores"].items():
            if who != "someone else":
                like.setdefault(who, []).append(s_)
    vp.contact_sheet(frames, out / f"{name}.jpg", width=384, columns=4)
    return {"like": {x: round(float(np.mean(like[x])), 3) if x in like else None for x in cafe["names"]},
            "both": sum(1 for r in rep["rows"] if all(x in r["scores"] for x in cafe["names"])),
            "strangers": sum(r["unknown"] for r in rep["rows"]), "frames": len(frames)}


def frame_gap(a: Path, b: Path) -> float:
    """How different two frames are (mean of absolute differences, 0-255)."""
    from .checks import measures as m
    x = np.asarray(m.load_rgb(a).convert("RGB").resize((256, 160)), dtype=np.float32)
    y = np.asarray(m.load_rgb(b).convert("RGB").resize((256, 160)), dtype=np.float32)
    return round(float(np.abs(x - y).mean()), 1)


def first_frame(app, clip: Path, out: Path) -> Path:
    from . import media
    media.run_ffmpeg(app, ["-i", str(clip), "-frames:v", "1", str(out)])
    return out


# ------------------------------------------------------------------ ref2va: reference to video (after its download)

def _register_ref_block() -> None:
    from .blocks import REGISTRY, register, run_comfy
    if "test.h3_ref" in REGISTRY:
        return

    @register("test.h3_ref", "Test: H3 from references", "System", "heavy", "comfyui",
              "Real check only, made-up material: one 5 s MiniMax H3 clip from reference pictures.")
    def _ref(ctx, params):
        from .video_blocks import _free_comfy
        guide = params.get("guide")
        from .graphs import minimax_r2v
        g = minimax_r2v(len(params["refs"]), 5, int(params["w"]), int(params["h"]), guide)
        images = list(params["refs"]) + ([params["start"]] if guide == "image" else [])
        if guide == "clip":
            g["32"]["inputs"]["file"] = ctx.app.comfy.upload_file(params["clip"], "vyru_last_second.mp4")
        _free_comfy(ctx)   # the fl2va model and this one don't both fit
        t0 = time.time()
        got, _ = run_comfy(ctx, g, prompt=params["prompt"], seed=int(params["seed"]), images=images, poll=2.0,
                           timeout=3 * 3600)
        _free_comfy(ctx)
        clip = next(f for f in got if f.lower().endswith(".mp4"))
        return {"files": [clip], "secs": round(time.time() - t0, 1)}


def _ref2va(app, run, report, say, out, pid) -> None:
    from . import media
    from .video_blocks import motion_prompt
    _register_ref_block()
    work = app.paths.cache / "ref2va_test"
    cafe = cafe_pair(app, work)
    refs, tags = [], []
    for k, p in enumerate(cafe["scene"][:2], 1):   # each person's clearest views: face, side, body (3 each at most)
        mine = [r for r in p["references"]][:3]
        tags.append(f"<Subject {k}> is the person in " + " and ".join(f"<Picture {len(refs) + i + 1}>" for i in range(len(mine))))
        refs += mine
    if not refs:
        raise RuntimeError("no reference pictures of the made-up pair")
    for i, r in enumerate(refs, 1):
        shutil.copyfile(r, out / f"rv_ref_{i}{Path(r).suffix}")
    who = ". ".join(tags) + "."
    last = work / "last_second.mp4"   # the 22 frames up to the clear start frame (the upload ends on black)
    media.run_ffmpeg(app, ["-ss", f"{max(0.0, cafe['at'] - 22 / 24):.3f}", "-i", str(cafe["upload"]), "-frames:v", "22",
                           "-an", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-r", "24", str(last)])
    carry = motion_prompt(CAFE_MOVES[0], "still", people=True)
    cases = [
        ("1_start_frame", "image", f"{who} {CAFE} {carry}"),
        ("2_last_second", "clip", f"{who} {CAFE} {carry}"),
        ("3_new_place", None, f"{who} The same two people walk side by side along a path in a sunny park, talking "
                              f"and smiling. The camera follows them. Natural, smooth movement. Everyone keeps the same "
                              f"face, hair, skin tone, body and clothes throughout."),
    ]
    rows = {}
    base = measure_people(app, cafe["upload"], cafe, work, out, "rv_0_upload")
    for name, guide, prompt in cases:
        params = {"refs": refs, "guide": guide, "start": str(cafe["start"]), "clip": str(last), "prompt": prompt,
                  "seed": CAFE_SEEDS[0], "w": cafe["w"], "h": cafe["h"]}
        job, secs = run(app.jobs.create(f"made-up reference clip {name}", [{"name": "Clip", "block": "test.h3_ref",
                                                                             "params": params}], "heavy", project_id=pid,
                                        start_now=True), limit=3 * 3600)
        res = job["steps"][0].get("result") or {}
        if job["state"] != "done" or not res.get("files"):
            report(False, f"Reference to video {name}: didn't finish ({job['state']}: {job.get('error_plain')})")
            continue
        clip = Path(res["files"][0])
        shutil.copyfile(clip, out / f"rv_{name}.mp4")
        got = measure_people(app, clip, cafe, work, out, f"rv_{name}")
        got["minutes"] = round(secs / 60, 1)
        if guide:   # a carry-on: how its first frame meets the upload's last clear one
            got["join"] = frame_gap(cafe["start"], first_frame(app, clip, work / f"{name}_begin.png"))
        rows[name] = got
        say(f"INFO  Reference to video {name}: {got}")
    worst = {k: min((v for v in r["like"].values() if v is not None), default=0.0) for k, r in rows.items()}
    report(bool(rows) and all(r["strangers"] == 0 for r in rows.values()),
           f"Reference to video, likeness per person (upload {base['like']}): "
           + "; ".join(f"{k} {r['like']} both {r['both']}/8 strangers {r['strangers']}"
                       + (f" join {r['join']}" if "join" in r else "") + (f" {r['minutes']} min" if "minutes" in r else "")
                       for k, r in rows.items()) + f"; least likeness {worst}")


# ------------------------------------------------------------------ ref2va: three carry-ons in a row (the drift test)

CHAIN_BEATS = ("they keep talking and the woman laughs",
               "the woman laughs and the man smiles at her",
               "the man lifts his glass and they both smile",
               "the man drinks from his glass and puts it down",
               "they put their glasses down on the table",
               "they keep chatting, looking at each other")
GUIDE_FRAMES = 22   # the last second carried into each piece (a valid H3 clip length: 17k + 5)


def _ref2va_chain(app, run, report, say, out, pid) -> None:
    """The drift test of 25 Nov 2026 again, with H3 reference to video: three carry-ons of 10 s (two 5 s pieces each)
    from the made-up cafe pair. Every piece gets the same references (each person's clearest views from the upload,
    and the upload's start frame for the place and framing) and the last second before it as a clip at frame 0, so
    the people come from the upload every time, not from the piece before. Asks for one continuous shot. Measured like
    the fl2va chain (0.72 -> 0.63 -> 0.55 against the upload, run 147)."""
    from . import media
    from . import video_people as vp
    from .checks import measures as m
    from .video_blocks import motion_prompt
    _register_ref_block()
    work = app.paths.cache / "ref2va_chain"
    cafe = cafe_pair(app, work)
    refs, tags = [], []
    for k, p in enumerate(cafe["scene"][:2], 1):
        mine = [r for r in p["references"]][:3]
        tags.append(f"<Subject {k}> is the person in " + " and ".join(f"<Picture {len(refs) + i + 1}>" for i in range(len(mine))))
        refs += mine
    if not refs:
        raise RuntimeError("no reference pictures of the made-up pair")
    refs.append(str(cafe["start"]))
    who = ". ".join(tags) + f". <Picture {len(refs)}> shows the place and how the shot is framed."
    shot = ("One continuous shot with no cuts: a medium-wide shot of both of them at the table, both always fully in "
            "view, framed as in <Picture %d>." % len(refs))

    def last_second(video: Path, until: float, dest: Path) -> Path:
        media.run_ffmpeg(app, ["-ss", f"{max(0.0, until - GUIDE_FRAMES / 24):.3f}", "-i", str(video), "-frames:v",
                               str(GUIDE_FRAMES), "-an", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-r", "24", str(dest)])
        return dest

    guide = last_second(cafe["upload"], cafe["at"], work / "guide_0.mp4")
    prev_end = cafe["start"]
    parts, joins, times, cuts = [], [], [], []
    for k, beat in enumerate(CHAIN_BEATS):
        prompt = f"{who} {CAFE} {motion_prompt(beat, 'still', people=True)} {shot}"
        params = {"refs": refs, "guide": "clip", "start": str(cafe["start"]), "clip": str(guide), "prompt": prompt,
                  "seed": 101 * (k + 1), "w": cafe["w"], "h": cafe["h"]}
        job, secs = run(app.jobs.create(f"made-up reference carry-on {k + 1}", [{"name": "Clip", "block": "test.h3_ref",
                                                                                 "params": params}], "heavy",
                                        project_id=pid, start_now=True), limit=3 * 3600)
        res = job["steps"][0].get("result") or {}
        if job["state"] != "done" or not res.get("files"):
            raise RuntimeError(f"piece {k + 1} didn't finish ({job['state']}: {job.get('error_plain')})")
        clip = Path(res["files"][0])
        new = work / f"piece_{k + 1}.mp4"   # without the carried-in second it starts with
        media.run_ffmpeg(app, ["-i", str(clip), "-ss", f"{GUIDE_FRAMES / 24:.4f}", "-c:v", "libx264", "-pix_fmt",
                               "yuv420p", "-c:a", "aac", str(new)])
        joins.append(frame_gap(prev_end, first_frame(app, new, work / f"piece_{k + 1}_begin.png")))
        prev_end = media.last_frame(app, new, work / f"piece_{k + 1}_end.png")
        frames = media.sample_frames(app, new, work / f"cut_check_{k + 1}", n=8)   # pushed in or cut to a close-up?
        cuts.append(sum(1 for f in frames if (vp.main_people(app, m.load_rgb(f), "realistic") or 0) < 2))
        parts.append(new)
        times.append(round(secs / 60, 1))
        guide = last_second(new, media.probe(app, new)["duration"], work / f"guide_{k + 1}.mp4")
    rows = []
    for c in range(3):
        seg = media.join_clips(app, parts[2 * c:2 * c + 2], work / f"carry_on_{c + 1}.mp4", work / f"join_{c + 1}")
        shutil.copyfile(seg, out / f"rc_carry_on_{c + 1}.mp4")
        rows.append(measure_people(app, seg, cafe, work, out, f"rc_carry_on_{c + 1}"))
    joined = media.join_clips(app, parts, work / "chain.mp4", work / "join_all")
    shutil.copyfile(joined, out / "rc_chain_joined.mp4")
    base = measure_people(app, cafe["upload"], cafe, work, out, "rc_0_upload")
    names = cafe["names"]
    worst = min((v for r in rows for v in r["like"].values() if v is not None), default=0.0)
    say(f"INFO  Reference to video, three carry-ons: minutes per piece {times}; joins (0-255) {joins}; frames with "
        f"fewer than both people per piece (of 8) {cuts}")
    report(worst >= 0.65 and all(r["strangers"] == 0 for r in rows),
           "Reference to video, three carry-ons of 10 s, likeness per person, upload → 1 → 2 → 3: "
           + "; ".join(f"{x} {base['like'].get(x)} → " + " → ".join(str(r["like"].get(x)) for r in rows) for x in names)
           + f"; both seen {[r['both'] for r in rows]} of 8; strangers {[r['strangers'] for r in rows]}; least {worst:.3f} "
           "(fl2va, run 147: 0.72 → 0.63 → 0.55)")
