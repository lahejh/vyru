"""Real checks for the characters build (agreed 25 Nov 2026: tests first, then one build). Made-up material only, in
the test copy that is wiped afterwards; pictures go to logs\\small-tests-<time> for Claude to look at.

- cartoon, dog, creature: what Vyru's carry-on check does today with a made-up cartoon character, a made-up dog and
  a made-up creature, and whether a whole-body measure tells the same one from a lookalike. Grounding DINO finds it
  by name ("dog", "green dragon"); SigLIP 2 and the drawn-character model (CCIP) compare the crops. The lookalike is
  drawn the same way as the original still (same words but two details), so the two stills are a fair pair.
- anchors: MiniMax H3 with the installed model, three 5 s pieces in a row from the made-up cafe pair, plain (each
  piece starts from the last one's end) against pinned (each piece's end anchored with MiniMaxH3AddGuide to a checked
  picture: its draft's last frame with the faces brought back by MOSS). Does pinning stop the drift?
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
BRING_BACK = ("Keep Picture 1 exactly as it is: same pose, framing, camera angle, light and background. The person who "
              "looks like Picture 2 must match Picture 2 exactly, and the person who looks like Picture 3 must match "
              "Picture 3 exactly: the same faces, hair, skin tone, body shape and clothes. Change nothing else.")


def characters_test(app, api, run, files_of, items_of, report, say, out, pid,
                    scenes=("cartoon", "dog", "creature", "anchors")) -> None:
    """ref2va and ref2va_chain run only when asked for by name ("characters:ref2va"): they need the approved download."""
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
    if "ref2va" in scenes:
        try:
            _ref2va(app, run, report, say, out, pid)
        except Exception as e:  # noqa: BLE001
            report(False, f"Reference to video: {type(e).__name__}: {str(e)[:300]}")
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
    from .video_blocks import motion_prompt
    _register_piece_block()
    work = app.paths.cache / "anchors_test"
    cafe = cafe_pair(app, work)
    upload, start, w, h, names = cafe["upload"], cafe["start"], cafe["w"], cafe["h"], cafe["names"]
    say(f"INFO  Anchors: made-up cafe upload {cafe['dur']:.1f} s, start at {cafe['at']:.2f} s, {w}x{h}, people in the "
        f"scene {names}")

    def piece(k, first, pin, draft=None):
        params = {"work": str(work / f"{'pinned' if pin else 'plain'}_{k}"), "first": str(first), "w": w, "h": h,
                  "seed": CAFE_SEEDS[k], "prompt": motion_prompt(CAFE_MOVES[k], "still", people=True) + " " + CAFE,
                  "pin": pin, "draft": str(draft) if draft else None, "people": str(cafe["people_file"]),
                  "sheets": cafe["sheets"]}
        job, secs = run(app.jobs.create(f"made-up anchor piece {k + 1}", [{"name": "Piece", "block": "test.h3_piece",
                                                                           "params": params}], "heavy", project_id=pid,
                                        start_now=True), limit=2 * 3600)
        res = job["steps"][0].get("result") or {}
        if job["state"] != "done" or not res.get("files"):
            raise RuntimeError(f"piece {k + 1} ({'pinned' if pin else 'plain'}) didn't finish ({job['state']}: "
                               f"{job.get('error_plain')})")
        return res, secs

    def measure(clip, name):
        return measure_people(app, clip, cafe, work, out, f"an_{name}")

    gap = frame_gap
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
            begins = first_frame(app, clip, work / f"{mode}_{k + 1}_begin.png")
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


# ------------------------------------------------------------------ ref2va: reference to video (after its download)

H3_REF_UNET = "minimax_h3_ref2va_pruned_int8_convrot.safetensors"   # approved download, 25 Nov 2026 (catalogue 30)
REF_STEPS = 20   # ComfyUI's R2V example: 20 steps without the turbo LoRA (references hold better)


def r2v_graph(n_refs: int, seconds: float, width: int, height: int, guide: str | None = None) -> dict:
    """ComfyUI's "MiniMax H3: Reference to Video" example in API format: up to 9 reference pictures (Picture 1..n in
    the prompt), 20 steps, res_multistep. guide: "image" anchors a picture at frame 0 (where the new part starts),
    "clip" anchors a short clip (the upload's last second) at frame 0 with MiniMaxH3AddGuide."""
    from .graphs import H3_AUDIO_VAE, H3_CLIP, H3_FPS, H3_VAE, PROMPT, SAVE_VIDEO, _n, h3_length
    if not 1 <= n_refs <= 9:
        raise ValueError("H3 takes one to nine reference pictures")
    g: dict[str, dict] = {}
    for i in range(n_refs):   # LoadImage nodes first and in order: they are filled with the pictures in this order
        g[f"4{i}"] = _n("LoadImage", f"Picture {i + 1}", image=f"vyru_ref_{i + 1}.png")
    if guide == "image":
        g["30"] = _n("LoadImage", "Start", image="vyru_start.png")
    g["1"] = _n("UNETLoader", unet_name=H3_REF_UNET, weight_dtype="default")
    g["4"] = _n("CLIPLoader", clip_name=H3_CLIP, type="minimax", device="default")
    g["5"] = _n("VAELoader", "Video VAE", vae_name=H3_VAE)
    g["6"] = _n("VAELoader", "Audio VAE", vae_name=H3_AUDIO_VAE)
    g["10"] = _n("MiniMaxH3ReferenceToVideo", "References", clip=["4", 0], prompt=PROMPT, width=width, height=height,
                 length=h3_length(seconds), ref_image_size="match", vae=["5", 0], audio_vae=["6", 0],
                 **{f"ref_images.ref_image_{i}": [f"4{i}", 0] for i in range(n_refs)})
    cond = ["10", 0]
    if guide == "clip":
        g["32"] = _n("LoadVideo", "Last second", file="vyru_last_second.mp4")
        g["33"] = _n("GetVideoComponents", video=["32", 0])
    if guide:
        g["31"] = _n("MiniMaxH3AddGuide", "Start here", positive=cond, latent=["10", 1], frame_idx=0, vae=["5", 0],
                     image=["30", 0] if guide == "image" else ["33", 0])
        cond = ["31", 0]
    g["11"] = _n("RandomNoise", noise_seed=42)
    g["12"] = _n("BasicGuider", model=["1", 0], conditioning=cond)
    g["13"] = _n("KSamplerSelect", sampler_name="res_multistep")
    g["14"] = _n("BasicScheduler", model=["1", 0], scheduler="simple", steps=REF_STEPS, denoise=1.0)
    g["15"] = _n("SamplerCustomAdvanced", noise=["11", 0], guider=["12", 0], sampler=["13", 0], sigmas=["14", 0],
                 latent_image=["10", 1])
    g["16"] = _n("VAEDecode", samples=["15", 0], vae=["5", 0])
    g["17"] = _n("VAEDecodeAudio", samples=["15", 0], vae=["6", 0])
    g["18"] = _n("CreateVideo", images=["16", 0], audio=["17", 0], fps=float(H3_FPS))
    g["19"] = _n("SaveVideo", video=["18", 0], filename_prefix="video/vyru_ref", **SAVE_VIDEO)
    return g


def _register_ref_block() -> None:
    from .blocks import REGISTRY, register, run_comfy
    if "test.h3_ref" in REGISTRY:
        return

    @register("test.h3_ref", "Test: H3 from references", "System", "heavy", "comfyui",
              "Real check only, made-up material: one 5 s MiniMax H3 clip from reference pictures.")
    def _ref(ctx, params):
        from .video_blocks import _free_comfy
        guide = params.get("guide")
        g = r2v_graph(len(params["refs"]), 5, int(params["w"]), int(params["h"]), guide)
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
    plain = sorted((app.paths.root / "logs").glob("small-tests-*/an_plain_1.mp4"))
    if plain:   # the same start, move and seed with the installed fl2va model (the anchors test)
        got = measure_people(app, plain[-1], cafe, work, out, "rv_fl2va_plain_1")
        got["join"] = frame_gap(cafe["start"], first_frame(app, plain[-1], work / "fl2va_begin.png"))
        rows["fl2va"] = got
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
