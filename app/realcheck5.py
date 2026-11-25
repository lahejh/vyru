"""Real checks for the characters build (agreed 25 Nov 2026: tests first, then one build). Made-up material only, in
the test copy that is wiped afterwards; pictures go to logs\\small-tests-<time> for Claude to look at.

- cartoon, dog, creature: what Vyru's carry-on check does today with a made-up cartoon character, a made-up dog and
  a made-up creature, and whether a whole-body measure tells the same one from a lookalike. Grounding DINO finds it
  by name ("dog", "green dragon"); SigLIP 2 and the drawn-character model (CCIP) compare the crops. The lookalike is
  drawn the same way as the original still (same words but two details), so the two stills are a fair pair.
- anchors: MiniMax H3 with the installed model, three 5 s pieces in a row from the made-up cafe pair, plain (each
  piece starts from the last one's end) against pinned (each piece's end anchored with MiniMaxH3AddGuide to a checked
  picture: its draft's last frame with the faces brought back by MOSS). Does pinning stop the drift?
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
BRING_BACK = ("Keep Picture 1 exactly as it is: same pose, framing, camera angle, light and background. The person who "
              "looks like Picture 2 must match Picture 2 exactly, and the person who looks like Picture 3 must match "
              "Picture 3 exactly: the same faces, hair, skin tone, body shape and clothes. Change nothing else.")


def characters_test(app, api, run, files_of, items_of, report, say, out, pid,
                    scenes=("cartoon", "dog", "creature", "anchors")) -> None:
    for key in scenes:
        if key in SUBJECTS:
            try:
                _subject(app, api, run, files_of, items_of, report, say, out, pid, key, SUBJECTS[key])
            except Exception as e:  # noqa: BLE001
                report(False, f"Characters {key}: {type(e).__name__}: {str(e)[:300]}")
    if "anchors" in scenes:
        try:
            _anchors(app, run, files_of, report, say, out, pid)
        except Exception as e:  # noqa: BLE001
            report(False, f"Anchors: {type(e).__name__}: {str(e)[:300]}")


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
    r = api("POST", f"library/{iid}/carry_on", {"motion": spec["more"] + ", for 10 seconds", "seconds": 5})
    if "job" not in r:
        raise RuntimeError(f"asked instead of starting: {r.get('question')}")
    job, secs = run(r["job"], limit=3 * 3600)
    res = job["steps"][0].get("result") or {}
    if job["state"] != "done" or not res.get("files"):
        raise RuntimeError(f"the carry-on didn't finish ({job['state']}: {job.get('error_plain')})")
    new = Path(res["files"][0])
    shutil.copyfile(new, out / f"ch_{key}_new_part.mp4")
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


# ------------------------------------------------------------------ anchors: pinning a piece's end

def _register_piece_block() -> None:
    """A test-only block (registered in the test copy's process only): one 5 s H3 piece, plain or with its end
    pinned to a checked picture, freeing ComfyUI between H3 and MOSS as carry-on does (they don't fit together)."""
    from .blocks import REGISTRY, register, run_comfy
    if "test.h3_piece" in REGISTRY:
        return

    @register("test.h3_piece", "Test: an H3 piece", "System", "heavy", "comfyui",
              "Real check only, made-up material: one 5 s MiniMax H3 piece, plain or with its end pinned.")
    def _piece(ctx, params):
        from . import media
        from . import video_people as vp
        from .graphs import MOSS_EDIT_NEGATIVE, _n, minimax_i2v, moss_edit
        from .video_blocks import _free_comfy
        work = Path(params["work"])
        work.mkdir(parents=True, exist_ok=True)
        first = Path(params["first"])

        def h3(pin=None):
            g = minimax_i2v(5, int(params["w"]), int(params["h"]))
            if pin:
                g["30"] = _n("LoadImage", "Pinned end", image="vyru_pin.png")
                g["31"] = _n("MiniMaxH3AddGuide", "Pin the end", positive=["10", 0], latent=["10", 1], frame_idx=-1,
                             vae=["5", 0], image=["30", 0])
                g["12"]["inputs"]["conditioning"] = ["31", 0]
            got, _ = run_comfy(ctx, g, prompt=params["prompt"], seed=int(params["seed"]),
                               images=[str(first)] + ([str(pin)] if pin else []), poll=2.0, timeout=3600)
            return next(Path(f) for f in got if f.lower().endswith(".mp4"))

        t0 = time.time()
        draft = Path(params["draft"]) if params.get("draft") else h3()
        result = {"files": [str(draft)], "draft": str(draft), "draft_s": round(time.time() - t0, 1)}
        if not params.get("pin"):
            return result
        people = json.loads(Path(params["people"]).read_text(encoding="utf-8"))
        last = media.last_frame(ctx.app, draft, work / "draft_last.png")
        t1 = time.time()
        _free_comfy(ctx)
        got, _ = run_comfy(ctx, moss_edit(1 + len(params["sheets"]), size_from_image=True, megapixels=0.6),
                           prompt=BRING_BACK, negative=MOSS_EDIT_NEGATIVE, images=[str(last)] + list(params["sheets"]),
                           poll=2.0, timeout=900)
        _free_comfy(ctx)
        fixed = Path(got[0])
        n = len([p for p in people["people"] if p.get("in_scene")]) or None
        before = vp.likeness(vp.check_frames(ctx.app, [last], people, n, None, end_matters=False))
        after = vp.likeness(vp.check_frames(ctx.app, [fixed], people, n, None, end_matters=False))
        pin = fixed if after > before else last
        shutil.copyfile(pin, work / "pin.png")
        t2 = time.time()
        pinned = h3(work / "pin.png")
        _free_comfy(ctx)
        result.update({"files": [str(pinned)], "pinned": str(pinned), "pin": str(work / "pin.png"),
                       "pin_from_moss": pin == fixed, "likeness_last": round(before, 3), "likeness_moss": round(after, 3),
                       "moss_s": round(t2 - t1, 1), "pinned_s": round(time.time() - t2, 1)})
        return result


def _anchors(app, run, files_of, report, say, out, pid) -> None:
    from . import media
    from . import video_people as vp
    from .checks import measures as m
    from .video_blocks import _size, motion_prompt
    made = sorted((app.paths.root / "logs").glob("small-tests-*/carry_upload.mp4"))
    if not made:
        raise RuntimeError("no made-up upload from an earlier carry-on test")
    _register_piece_block()
    work = app.paths.cache / "anchors_test"
    work.mkdir(parents=True, exist_ok=True)
    upload = work / "made_up_upload.mp4"
    shutil.copyfile(made[-1], upload)
    dur = media.probe(app, upload)["duration"]
    people = vp.people_of_video(app, upload, None, None)
    scene = vp.scene_people(people)
    names = [p["name"] for p in scene]
    sheets = [p["sheet"] for p in scene][:2]
    people_file = Path(people["folder"]) / "people.json"
    start, at = vp.clear_frame_before(app, upload, dur, work / "start.png", duration=dur)
    w, h = _size(start, "normal")
    say(f"INFO  Anchors: made-up cafe upload {dur:.1f} s, start at {at:.2f} s, {w}x{h}, people in the scene {names}")

    def piece(k, first, pin, draft=None):
        params = {"work": str(work / f"{'pinned' if pin else 'plain'}_{k}"), "first": str(first), "w": w, "h": h,
                  "seed": CAFE_SEEDS[k], "prompt": motion_prompt(CAFE_MOVES[k], "still", people=True) + " " + CAFE,
                  "pin": pin, "draft": str(draft) if draft else None, "people": str(people_file), "sheets": sheets}
        job, secs = run(app.jobs.create(f"made-up anchor piece {k + 1}", [{"name": "Piece", "block": "test.h3_piece",
                                                                           "params": params}], "heavy", project_id=pid,
                                        start_now=True), limit=2 * 3600)
        res = job["steps"][0].get("result") or {}
        if job["state"] != "done" or not res.get("files"):
            raise RuntimeError(f"piece {k + 1} ({'pinned' if pin else 'plain'}) didn't finish ({job['state']}: "
                               f"{job.get('error_plain')})")
        return res, secs

    def measure(clip, name):
        frames = media.sample_frames(app, clip, work / f"frames_{name}", n=8)
        rep = vp.check_frames(app, frames, people, None, None, end_matters=False)
        like = {}
        for r in rep["rows"]:
            for who, s in r["scores"].items():
                if who != "someone else":
                    like.setdefault(who, []).append(s)
        vp.contact_sheet(frames, out / f"an_{name}.jpg", width=384, columns=4)
        return {"like": {x: round(float(np.mean(like[x])), 3) if x in like else None for x in names},
                "both": sum(1 for r in rep["rows"] if all(x in r["scores"] for x in names)),
                "strangers": sum(r["unknown"] for r in rep["rows"]), "frames": len(frames)}

    def gap(a: Path, b: Path) -> float:
        """How different two frames are (mean of absolute differences, 0-255)."""
        x = np.asarray(m.load_rgb(a).convert("RGB").resize((256, 160)), dtype=np.float32)
        y = np.asarray(m.load_rgb(b).convert("RGB").resize((256, 160)), dtype=np.float32)
        return round(float(np.abs(x - y).mean()), 1)

    base = measure(upload, "0_upload")
    say(f"INFO  Anchors: the upload against its own people: {base}")
    chains = {}
    for mode in ("plain", "pinned"):
        first, prev_end, rows, joins, held, times, drafts = start, None, [], [], [], [], []
        for k in range(3):
            draft = chains["plain"]["clips"][0] if mode == "pinned" and k == 0 else None   # same start and seed
            res, secs = piece(k, first, mode == "pinned", draft)
            clip = Path(res["files"][0])
            shutil.copyfile(clip, out / f"an_{mode}_{k + 1}.mp4")
            ends = media.last_frame(app, clip, work / f"{mode}_{k + 1}_end.png")
            begins = work / f"{mode}_{k + 1}_begin.png"
            media.run_ffmpeg(app, ["-i", str(clip), "-frames:v", "1", str(begins)])
            if prev_end is not None:   # the join as you see it: the last piece's real end, this piece's start
                joins.append(gap(prev_end, begins))
            prev_end = ends
            if mode == "pinned":
                held.append(gap(Path(res["pin"]), ends))
                drafts.append({x: res.get(x) for x in ("pin_from_moss", "likeness_last", "likeness_moss", "draft_s",
                                                       "moss_s", "pinned_s")})
            rows.append(measure(clip, f"{mode}_{k + 1}"))
            times.append(round(secs / 60, 1))
            chains.setdefault(mode, {"clips": []})["clips"].append(clip)
            first = Path(res["pin"]) if mode == "pinned" else ends
        chains[mode].update({"rows": rows, "joins": joins, "held": held, "times": times, "drafts": drafts})
        say(f"INFO  Anchors {mode}: minutes per piece {times}; joins (the last piece's end against the next one's "
            f"start, 0-255) {joins}" + (f"; each piece's end against its pin {held}; pins {drafts}" if mode == "pinned" else ""))
    joined = {mode: media.join_clips(app, chains[mode]["clips"], work / f"{mode}_joined.mp4", work / f"{mode}_join")
              for mode in chains}
    for mode, f in joined.items():
        shutil.copyfile(f, out / f"an_{mode}_joined.mp4")
    lines = []
    for x in names:
        lines.append(f"{x} {base['like'].get(x)} → plain " + " → ".join(str(r["like"].get(x)) for r in chains["plain"]["rows"])
                     + " | pinned " + " → ".join(str(r["like"].get(x)) for r in chains["pinned"]["rows"]))
    worst = {mode: min((v for r in chains[mode]["rows"] for v in r["like"].values() if v is not None), default=0.0)
             for mode in chains}
    strangers = {mode: [r["strangers"] for r in chains[mode]["rows"]] for mode in chains}
    report(worst["pinned"] >= worst["plain"] and sum(strangers["pinned"]) <= sum(strangers["plain"]),
           "Anchors, likeness per person, upload → pieces 1, 2, 3: " + "; ".join(lines)
           + f"; both seen plain {[r['both'] for r in chains['plain']['rows']]} pinned {[r['both'] for r in chains['pinned']['rows']]} "
           f"of 8; strangers {strangers}; least likeness plain {worst['plain']:.3f}, pinned {worst['pinned']:.3f}")
