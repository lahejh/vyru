"""The people and details of a video, taken from the video itself (Carry on).

A video you uploaded has no character card to keep its people steady, so Vyru makes one from the video:

- Pictures: one every couple of seconds over the part that's kept, closer together (every half second) in the
  last stretch before the new part starts.
- People: faces are grouped into people (drawn videos: the drawn-character model). For each person the clearest
  views are kept: the face from the front and from the side, another front view from a different moment, and the
  whole body as they look nearest the start (hair and clothes can change during a video). Someone only partly
  seen where the new part starts (half off-screen, from behind, far away) is still known: everybody seen in the
  last stretch counts as being in the scene, and their fuller pictures from earlier are used.
- Details: Gemma looks at moments from the video and writes down the place, each person's look, what's going on,
  the light, the framing and the look of the video, so every new piece is told the same scene.
- The starting frame: never a black, faded or blurred one; Vyru steps back to the last clear frame.
- The check: frames of every new piece against these people. Every face big enough to judge must be one of
  them, and nobody may join the main people of the scene.

All of it stays on this PC, in Vyru's cache, made once per video and starting point.
"""
from __future__ import annotations

import base64
import hashlib
import io
import json
import re
import time
from pathlib import Path

import numpy as np
from PIL import Image

from . import media

STEP_MIN = 1.5          # seconds between pictures over the kept part (longer videos: spread over MAX_FRAMES)
MAX_FRAMES = 150
LAST_STRETCH = 12.0     # the last seconds before the start: who is in the scene
LAST_STEP = 0.5
MIN_SIDE = 40           # faces smaller than this (pixels) are too small to tell people apart
GOOD_SIDE = 64
SAME_FACE = 0.40        # face likeness (InsightFace, 0-1, mirror-averaged) to a person's clearest faces
SAME_FACE_SMALL = 0.30  # small faces (40-64 px) measure lower (marks: one person's 60 px faces 0.20-0.31)
MERGE_FACE = 0.45       # two groups whose faces agree this well (and never share a frame) are one person
SAME_DRAWN = 0.178      # CCIP difference: the model's own published threshold for the same character
MERGE_DRAWN = 0.16
TOP = 5                 # a face is compared with the 5 closest faces of a group, not its average
TRACK_GAP = 1.6         # pictures this close in time can follow a face from one to the next
TRACK_IOU = (0.3, 0.45) # how much two face boxes must overlap: pictures half a second apart / further apart
TRACK_FACE = 0.18       # ... and the faces must still be this alike (a cut to someone else measures about 0)
TRACK_DRAWN = 0.35
KEEP_VECTORS = 24
MAIN_HEIGHT = 0.2       # a "main" person is at least a fifth of the frame tall (background people don't count)
MAX_CARRY = 120.0       # the longest carry-on, in seconds (made as pieces of about PIECE seconds)
PIECE = 5.0
VERSION = 1


# ------------------------------------------------------------------ frames

def _key(video: Path, until: float) -> str:
    st = Path(video).stat()
    raw = f"{VERSION}|{Path(video).resolve()}|{st.st_size}|{int(st.st_mtime)}|{until:.2f}"
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()[:16]


def _frames(app, video: Path, until: float, folder: Path) -> list[tuple[float, Path]]:
    """Pictures over [0, until]: one every STEP_MIN seconds or more (at most MAX_FRAMES), plus one every half
    second over the last stretch. Two ffmpeg runs, not one per picture."""
    folder.mkdir(parents=True, exist_ok=True)
    out: list[tuple[float, Path]] = []
    step = max(STEP_MIN, until / MAX_FRAMES)
    edge = max(0.0, until - LAST_STRETCH)
    if edge > 0.5:
        media.run_ffmpeg(app, ["-t", f"{edge:.3f}", "-i", str(video), "-vf", f"fps=1/{step:.4f}",
                               "-q:v", "3", str(folder / "a_%04d.jpg")])
        for k, p in enumerate(sorted(folder.glob("a_*.jpg"))):
            out.append((round(k * step, 2), p))
    media.run_ffmpeg(app, ["-ss", f"{edge:.3f}", "-t", f"{max(0.3, until - edge):.3f}", "-i", str(video),
                           "-vf", f"fps=1/{LAST_STEP}", "-q:v", "3", str(folder / "b_%04d.jpg")])
    for k, p in enumerate(sorted(folder.glob("b_*.jpg"))):
        out.append((round(edge + k * LAST_STEP, 2), p))
    return out


def frame_stats(img: Image.Image) -> dict:
    from .checks.measures import blur_effect
    g = np.asarray(img.convert("L"), dtype=np.float32)
    return {"mean": round(float(g.mean()), 1), "std": round(float(g.std()), 1), "blur": round(blur_effect(img), 3)}


def typical_stats(stats: list[dict]) -> dict:
    """How bright, how varied and how sharp this video usually is (black frames left out)."""
    lit = [s for s in stats if s["mean"] >= 16] or stats
    if not lit:
        return {"mean": 60.0, "std": 30.0, "blur": 0.5}
    return {k: round(float(np.median([s[k] for s in lit])), 3) for k in ("mean", "std", "blur")}


def is_clear(s: dict, typical: dict | None = None) -> bool:
    """Not black, not faded (much darker or flatter than the video usually is) and not blurred."""
    t = typical or {"mean": 60.0, "std": 30.0, "blur": 0.5}
    return (s["mean"] >= max(16.0, 0.45 * t["mean"]) and s["std"] >= max(8.0, 0.4 * t["std"])
            and s["blur"] <= max(0.6, t["blur"] + 0.1))


def clear_frame_before(app, video: Path, at: float, out: Path, typical: dict | None = None,
                       duration: float | None = None) -> tuple[Path, float]:
    """The last clear frame at or just before `at` (seconds), saved to `out`, and its time. Black, faded and
    blurred frames are skipped: a quarter second at a time for the first 8 seconds back, then a second at a time
    (a real case, 23 Nov 2026: an uploaded film ended on a completely black frame, and the carry-on drew a made-up
    scene from it)."""
    from .checks.measures import load_rgb
    dur = duration if duration is not None else (media.probe(app, video)["duration"] or 0.0)
    at = min(max(0.0, float(at)), dur)
    out.parent.mkdir(parents=True, exist_ok=True)
    backs = [0.04, 0.12] + [0.25 * k for k in range(1, 33)] + [8.0 + k for k in range(1, 53)]
    first = None
    for n, back in enumerate(backs):
        t = at - back
        if t < 0:
            break
        f = out.parent / f"try_{int(t * 1000):09d}.png"
        if n == 0 and at >= dur - 0.05:   # the very end: the last frame itself (a seek that close finds nothing)
            media.last_frame(app, video, f)
            fps = media.probe(app, video).get("fps") or 24
            t = max(0.0, dur - 1.0 / fps)
        else:
            media.run_ffmpeg(app, ["-ss", f"{t:.3f}", "-i", str(video), "-frames:v", "1", str(f)])
        if not f.is_file():
            continue
        first = first or (f, t)
        if is_clear(frame_stats(load_rgb(f)), typical):
            f.replace(out)
            return out, round(t, 3)
    if first:   # nothing clear within a minute back: the frame at the point asked for
        first[0].replace(out)
        return out, round(first[1], 3)
    media.last_frame(app, video, out)
    return out, round(dur, 3)


# ------------------------------------------------------------------ what kind of video it is

def style_of_frames(app, pictures: list[Path]) -> str:
    """realistic, anime, painted or cartoon, from what the pictures look like (SigLIP 2, the same sentences the
    style check uses). A video it can't measure counts as realistic, the usual uploaded video."""
    from .checks import measures as m
    store = app.check_models
    if not pictures or not store.has("prompt_image", "prompt_text") or not store.has_tokenizer():
        return "realistic"
    try:
        imgs = [m.load_rgb(p) for p in pictures[:8]]
        anchors = m.text_vectors(list(m.STYLE_KINDS.values()), store)
        votes = (m.image_vectors(imgs, store) @ anchors.T).argmax(axis=1)
        kinds = list(m.STYLE_KINDS)
        return kinds[int(np.bincount(votes, minlength=len(kinds)).argmax())]
    except Exception:  # noqa: BLE001 - no measuring model: the usual uploaded video
        return "realistic"


# ------------------------------------------------------------------ sightings: faces or drawn characters

def _frontal(kps) -> float:
    """1 for a face looking straight at the camera, 0 for a profile (the nose against the middle of the eyes)."""
    (lx, _), (rx, _), (nx, _) = kps[0], kps[1], kps[2]
    dist = abs(rx - lx)
    if dist < 1:
        return 0.0
    return float(max(0.0, min(1.0, 1 - 2 * abs(nx - (lx + rx) / 2) / dist)))


def _face_sightings(frames: list[tuple[float, Path]], store) -> list[dict]:
    from .checks import measures as m
    out = []
    for t, p in frames:
        img = m.load_rgb(p)
        for f in m.faces(img, store, conf=0.6):
            x0, y0, x1, y1 = f["box"]
            side = min(x1 - x0, y1 - y0)
            if side < MIN_SIDE:
                continue
            front = _frontal(f["kps"])
            out.append({"t": t, "frame": str(p), "box": f["box"], "side": side, "score": f["score"], "front": front,
                        "vec": m.face_vector(img, f["kps"], store),
                        "quality": side * f["score"] * (0.5 + 0.5 * front)})
    return out


def _drawn_sightings(frames: list[tuple[float, Path]], store) -> list[dict]:
    from .checks import measures as m
    out, crops = [], []
    for t, p in frames:
        img = m.load_rgb(p)
        for b in m.people_drawn(img, store, 0.327):
            x0, y0, x1, y1 = b["box"]
            if y1 - y0 < 0.15 * img.height:
                continue
            crops.append(m.crop(img, b["box"]))
            out.append({"t": t, "frame": str(p), "box": b["box"], "side": y1 - y0, "score": b.get("score", 0.5),
                        "front": 1.0, "quality": (y1 - y0) * b.get("score", 0.5)})
    if crops:
        vecs = np.concatenate([m.character_vectors(crops[k:k + 16], store) for k in range(0, len(crops), 16)])
        for s, v in zip(out, vecs):
            s["vec"] = v
    return out


def _sameness(sightings: list[dict], family: str, store) -> np.ndarray:
    """How alike every two sightings are, higher is more alike (faces: likeness; drawn: minus the difference)."""
    v = np.stack([s["vec"] for s in sightings]).astype(np.float32)
    if family == "realistic":
        return v @ v.T
    from .checks import measures as m
    return -m.character_differences(v, store)


def group_people(sightings: list[dict], sameness: np.ndarray, family: str) -> list[list[int]]:
    """Sightings grouped into people. Clear sightings first, so a group starts from a good view; a sighting joins
    the group it's most like (its 5 closest members) if that's close enough, never a group that already has
    someone in the same frame; then groups that agree well and never share a frame are joined."""
    if not sightings:
        return []
    realistic = family == "realistic"
    order = sorted(range(len(sightings)), key=lambda i: -sightings[i]["quality"])
    groups: list[list[int]] = []
    frames: list[set] = []

    def close(i, members):
        row = np.sort(sameness[i, members])[::-1]
        return float(row[:TOP].mean())

    for i in order:
        s = sightings[i]
        need = (SAME_FACE if s["side"] >= GOOD_SIDE else SAME_FACE_SMALL) if realistic else -SAME_DRAWN
        best, at = None, None
        for k, members in enumerate(groups):
            if s["frame"] in frames[k]:
                continue
            c = close(i, members)
            if c >= need and (best is None or c > best):
                best, at = c, k
        if at is None:
            groups.append([i])
            frames.append({s["frame"]})
        else:
            groups[at].append(i)
            frames[at].add(s["frame"])
    merge = MERGE_FACE if realistic else -MERGE_DRAWN
    _follow(sightings, sameness, groups, frames, TRACK_FACE if realistic else -TRACK_DRAWN)
    joined = True
    while joined:
        joined = False
        for a in range(len(groups)):
            for b in range(a + 1, len(groups)):
                if frames[a] & frames[b]:
                    continue
                block = np.sort(sameness[np.ix_(groups[a], groups[b])].ravel())[::-1]
                if float(block[:TOP].mean()) >= merge:
                    groups[a] += groups.pop(b)
                    frames[a] |= frames.pop(b)
                    joined = True
                    break
            if joined:
                break
    return groups


def _overlap(a, b) -> float:
    x0, y0, x1, y1 = max(a[0], b[0]), max(a[1], b[1]), min(a[2], b[2]), min(a[3], b[3])
    inter = max(0, x1 - x0) * max(0, y1 - y0)
    union = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
    return inter / union if union > 0 else 0.0


def _follow(sightings: list[dict], sameness: np.ndarray, groups: list[list[int]], frames: list[set], least: float) -> None:
    """Following a face from one picture to the next: someone turning their head measures as two people (front
    views and side views), but stays in the same place between pictures a moment apart. Groups joined that way
    become one person, never two groups that share a picture (a real check, 23 Nov 2026: a made-up woman's side
    views and front views became two people)."""
    gid = {i: k for k, members in enumerate(groups) for i in members}
    order = sorted(range(len(sightings)), key=lambda i: sightings[i]["t"])
    for a_pos, i in enumerate(order):
        for j in order[a_pos + 1:]:
            dt = sightings[j]["t"] - sightings[i]["t"]
            if dt > TRACK_GAP:
                break
            if dt <= 0 or sightings[i]["frame"] == sightings[j]["frame"]:
                continue
            need = TRACK_IOU[0] if dt <= 0.6 else TRACK_IOU[1]
            if _overlap(sightings[i]["box"], sightings[j]["box"]) < need or sameness[i, j] < least:
                continue
            a, b = gid[i], gid[j]
            if a == b or not groups[a] or not groups[b] or frames[a] & frames[b]:
                continue
            for m in groups[b]:
                gid[m] = a
            groups[a] += groups[b]
            frames[a] |= frames[b]
            groups[b], frames[b] = [], set()
    keep = [k for k, g in enumerate(groups) if g]
    groups[:] = [groups[k] for k in keep]
    frames[:] = [frames[k] for k in keep]


# ------------------------------------------------------------------ reference pictures

def _upscale(img: Image.Image, min_side: int) -> Image.Image:
    scale = min_side / max(1, min(img.size))
    if scale > 1:
        img = img.resize((round(img.width * scale), round(img.height * scale)), Image.LANCZOS)
    return img


def _face_crop(img: Image.Image, box) -> Image.Image:
    x0, y0, x1, y1 = box
    w, h = x1 - x0, y1 - y0
    return _upscale(img.crop((max(0, int(x0 - 0.6 * w)), max(0, int(y0 - 0.6 * h)), min(img.width, int(x1 + 0.6 * w)),
                              min(img.height, int(y1 + 0.9 * h)))), 320)


def _body_box(img: Image.Image, face_box, store) -> list | None:
    """The person around a face (people detector), when they're at least a third of the frame tall."""
    from .checks import measures as m
    if not store.has("objects"):
        return None
    cx, cy = (face_box[0] + face_box[2]) / 2, (face_box[1] + face_box[3]) / 2
    found = [d["box"] for d in m.objects(img, store, 0.45) if d["label"] == "person"
             and d["box"][0] <= cx <= d["box"][2] and d["box"][1] <= cy <= d["box"][3]
             and d["box"][3] - d["box"][1] >= img.height / 3]
    return min(found, key=lambda b: (b[2] - b[0]) * (b[3] - b[1])) if found else None


def sheet_of(pictures: list[Path], out: Path, height: int = 512, max_width: int = 2400) -> Path:
    """Pictures side by side at one height: one reference picture for a person (or for everyone)."""
    imgs = []
    for p in pictures:
        with Image.open(p) as im:
            im = im.convert("RGB")
            imgs.append(im.resize((max(1, round(im.width * height / im.height)), height), Image.LANCZOS))
    width = sum(i.width for i in imgs) + 8 * (len(imgs) - 1)
    sheet = Image.new("RGB", (max(1, width), height), (255, 255, 255))
    x = 0
    for i in imgs:
        sheet.paste(i, (x, 0))
        x += i.width + 8
    if sheet.width > max_width:
        sheet = sheet.resize((max_width, round(height * max_width / sheet.width)), Image.LANCZOS)
    out.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out)
    return out


def _references(k: int, members: list[dict], family: str, until: float, folder: Path, store) -> list[str]:
    """A person's clearest views: face from the front, from the side, another front view from a different
    moment, and the whole body as they look nearest the start."""
    from .checks import measures as m
    pics: list[str] = []
    cache: dict[str, Image.Image] = {}

    def img(frame):
        if frame not in cache:
            cache[frame] = m.load_rgb(frame)
        return cache[frame]

    def save(picture: Image.Image, role: str):
        p = folder / f"person_{k}_{role}.png"
        picture.save(p)
        pics.append(str(p))

    if family == "realistic":
        fronts = sorted((s for s in members if s["front"] >= 0.6), key=lambda s: -s["quality"])
        sides = sorted((s for s in members if s["front"] < 0.45 and s["side"] >= 48), key=lambda s: -s["side"])
        if fronts:
            save(_face_crop(img(fronts[0]["frame"]), fronts[0]["box"]), "face")
        if sides:
            save(_face_crop(img(sides[0]["frame"]), sides[0]["box"]), "side")
        other = next((s for s in fronts[1:] if fronts and abs(s["t"] - fronts[0]["t"]) >= 15), None)
        if other:
            save(_face_crop(img(other["frame"]), other["box"]), "face2")
        if not fronts and not sides:   # only half-turned views: the clearest one
            best = max(members, key=lambda s: s["quality"])
            save(_face_crop(img(best["frame"]), best["box"]), "face")
        for s in sorted(members, key=lambda s: -s["t"])[:10]:   # the body: latest first (today's clothes)
            box = _body_box(img(s["frame"]), s["box"], store)
            if box:
                save(_upscale(m.crop(img(s["frame"]), box), 384), "body")
                break
    else:
        best = sorted(members, key=lambda s: -s["quality"])
        latest = max(members, key=lambda s: s["t"])
        save(_upscale(m.crop(img(best[0]["frame"]), best[0]["box"]), 384), "look")
        if latest is not best[0]:
            save(_upscale(m.crop(img(latest["frame"]), latest["box"]), 384), "latest")
        other = next((s for s in best[1:] if abs(s["t"] - best[0]["t"]) >= 15), None)
        if other:
            save(_upscale(m.crop(img(other["frame"]), other["box"]), 384), "look2")
    return pics


# ------------------------------------------------------------------ the people of a video

def people_of_video(app, video, until: float | None = None, style: str | None = None) -> dict:
    """Everyone seen in a video up to `until` (seconds; the end if not given), with reference pictures, a sheet
    each, face (or drawn-character) measurements for the check, and who is in the scene at `until`.
    Made once per video and starting point (cache\\video_people)."""
    from .checks import measures as m
    from .checks.marks import style_kind
    video = Path(video)
    dur = media.probe(app, video)["duration"] or 0.0
    until = dur if until is None else max(0.5, min(float(until), dur))
    folder = app.paths.cache / "video_people" / _key(video, until)
    saved = folder / "people.json"
    if saved.is_file():
        try:
            data = json.loads(saved.read_text(encoding="utf-8"))
            if data.get("version") == VERSION and all(Path(p).is_file() for x in data["people"] for p in x["references"]):
                return data
        except (OSError, ValueError, KeyError):
            pass
    t0 = time.time()
    frames = _frames(app, video, until, folder / "frames")
    stats = [frame_stats(m.load_rgb(p)) for _, p in frames]
    typical = typical_stats(stats)
    lit = [p for (_, p), s in zip(frames, stats) if s["mean"] >= 16]
    kind = style_kind(style) if style else style_of_frames(app, lit[:: max(1, len(lit) // 8)] or lit)
    family = "realistic" if kind == "realistic" else "drawn"
    store = app.check_models
    note = ""
    if family == "realistic" and store.has("face_detect", "face_embed"):
        sightings = _face_sightings(frames, store)
    elif family == "drawn" and store.has("person", "ccip_feat", "ccip_metrics"):
        sightings = _drawn_sightings(frames, store)
    else:
        sightings, note = [], "The face models aren't installed, so the people couldn't be measured."
    groups = group_people(sightings, _sameness(sightings, family, store), family) if sightings else []
    people = []
    for members in groups:
        ms = [sightings[i] for i in members]
        seen_scene = [s["t"] for s in ms if s["t"] >= until - LAST_STRETCH]
        clear = max(s["side"] for s in ms) >= GOOD_SIDE
        if len(ms) < 2 and not clear:
            continue   # one small glimpse: not enough to know someone
        people.append({"members": ms, "seen": len(ms), "first": min(s["t"] for s in ms),
                       "last": max(s["t"] for s in ms), "in_scene": bool(seen_scene) and (clear or len(ms) >= 3)})
    people.sort(key=lambda p: (not p["in_scene"], -p["last"] if p["in_scene"] else -p["seen"]))
    out_people = []
    for k, p in enumerate(people, 1):
        refs = _references(k, p["members"], family, until, folder, store)
        if not refs:
            continue
        top = sorted(p["members"], key=lambda s: -s["quality"])[:KEEP_VECTORS]
        vec_file = folder / f"person_{k}.npy"
        np.save(vec_file, np.stack([s["vec"] for s in top]).astype(np.float32))
        out_people.append({"name": f"Person {k}", "references": refs, "sheet": str(sheet_of([Path(r) for r in refs], folder / f"person_{k}_sheet.png")),
                           "vectors": str(vec_file), "seen": p["seen"], "first": p["first"], "last": p["last"],
                           "in_scene": p["in_scene"]})
    scene = [p for p in out_people if p["in_scene"]]
    group = None
    if len(scene) > 2:   # MOSS takes three pictures: more than two people share one sheet
        group = str(sheet_of([Path(p["references"][0]) for p in scene] +
                             [Path(r) for p in scene for r in p["references"] if "_body" in r][:3], folder / "everyone_sheet.png"))
    data = {"version": VERSION, "video": str(video), "until": round(until, 3), "style": kind, "family": family,
            "typical": typical, "people": out_people, "group_sheet": group, "note": note, "folder": str(folder),
            "frames": [[t, str(p)] for t, p in frames], "seconds": round(time.time() - t0, 1)}
    folder.mkdir(parents=True, exist_ok=True)
    saved.write_text(json.dumps(data, indent=1), encoding="utf-8")
    app.log.write("video_people", people=len(out_people), in_scene=len(scene), frames=len(frames), style=kind,
                  secs=data["seconds"])
    return data


def scene_people(people: dict) -> list[dict]:
    """The people in the scene where the new part starts (everyone known, if nobody was seen there lately)."""
    found = [p for p in people.get("people", []) if p.get("in_scene")]
    return found


def check_references(people: dict) -> list[dict]:
    """The people as the character check knows them: a name and reference pictures each."""
    return [{"name": p["name"], "references": list(p["references"])} for p in people.get("people", [])]


def sheets_for_moss(people: dict) -> list[str]:
    """At most two pictures for MOSS: one sheet per person in the scene, or one sheet with everyone."""
    scene = scene_people(people)
    if len(scene) > 2 and people.get("group_sheet"):
        return [people["group_sheet"]]
    return [p["sheet"] for p in scene[:2]]


# ------------------------------------------------------------------ the check

def main_people(app, img: Image.Image, family: str) -> int | None:
    """How many main people (at least a fifth of the frame tall) the frame shows; None if it can't be counted."""
    from .checks import measures as m
    store = app.check_models
    try:
        if family == "realistic" and store.has("objects"):
            boxes = [d["box"] for d in m.objects(img, store, 0.5) if d["label"] == "person"]
        elif store.has("person"):
            boxes = [b["box"] for b in m.people_drawn(img, store, 0.327)]
        else:
            return None
    except Exception:  # noqa: BLE001 - a detector that fails counts as "can't count"
        return None
    return sum(1 for b in boxes if b[3] - b[1] >= MAIN_HEIGHT * img.height)


def check_frames(app, frames: list[Path], people: dict, start_count: int | None, style: str | None = None,
                 end_matters: bool = True) -> dict:
    """Frames of a new piece against the people of the video. A frame is wrong when it shows a face (big enough to
    judge) that isn't one of them, or more main people than where the piece started. The piece passes with at
    most one wrong frame, and none of the last two when the next piece starts from its end. When people are
    expected but hardly any face could be judged, it's "unsure" (made again once, then shown for your look)."""
    from .checks import measures as m
    store = app.check_models
    family = people.get("family", "realistic")
    marks = app.check_marks.get("character_match", style or people.get("style"))
    known = []
    for p in people.get("people", []):
        try:
            known.append((p["name"], np.load(p["vectors"])))
        except (OSError, ValueError, KeyError):
            continue
    face_models = store.has("face_detect", "face_embed") if family == "realistic" else store.has("person", "ccip_feat", "ccip_metrics")
    rows = []
    for f in frames:
        img = m.load_rgb(f)
        row = {"frame": Path(f).name, "faces": 0, "matched": 0, "unknown": 0, "scores": {}, "main": None, "bad": False}
        if known and face_models and m.measurable(img):
            if family == "realistic":
                min_px = marks.get("min_face_px", 80)
                for face in m.faces(img, store, conf=0.6):
                    x0, y0, x1, y1 = face["box"]
                    if min(x1 - x0, y1 - y0) < min_px:
                        continue
                    v = m.face_vector(img, face["kps"], store)
                    name, best = max(((n, float((vs @ v).max())) for n, vs in known), key=lambda x: x[1])
                    row["faces"] += 1
                    if best >= marks.get("min_face", 0.35):
                        row["matched"] += 1
                        row["scores"][name] = max(row["scores"].get(name, 0.0), round(best, 3))
                    else:
                        row["unknown"] += 1
                        row["scores"]["someone else"] = round(best, 3)
            else:
                crops = [m.crop(img, b["box"]) for b in m.people_drawn(img, store, 0.327)
                         if b["box"][3] - b["box"][1] >= MAIN_HEIGHT * img.height]
                if crops:
                    here = m.character_vectors(crops, store)
                    for c in range(len(crops)):
                        diffs = [(n, float(m.character_differences(np.concatenate([here[c:c + 1], vs]), store)[0, 1:].min()))
                                 for n, vs in known]
                        name, best = min(diffs, key=lambda x: x[1])
                        row["faces"] += 1
                        if best <= marks.get("max_difference", SAME_DRAWN):
                            row["matched"] += 1
                            row["scores"][name] = round(best, 3)
                        else:
                            row["unknown"] += 1
                            row["scores"]["someone else"] = round(best, 3)
        row["main"] = main_people(app, img, family) if m.measurable(img) else None
        extra = start_count is not None and row["main"] is not None and row["main"] > start_count
        row["extra"] = bool(extra)
        row["bad"] = row["unknown"] > 0 or bool(extra)
        rows.append(row)
    bad = [i for i, r in enumerate(rows) if r["bad"]]
    late = [i for i in bad if i >= len(rows) - 2] if end_matters else []
    ok = len(bad) <= 1 and not late
    matched_frames = sum(1 for r in rows if r["matched"])
    unsure = ok and bool(known) and face_models and matched_frames < min(3, len(rows))
    why = []
    unknown_frames = sum(1 for r in rows if r["unknown"])
    extra_frames = sum(1 for r in rows if r["extra"])
    if not ok:
        parts = []
        if unknown_frames:
            parts.append(f"a face that isn't one of the people in your video in {unknown_frames} of {len(rows)} frames")
        if extra_frames:
            parts.append(f"someone new joins the scene in {extra_frames} of {len(rows)} frames")
        why.append("The people changed: " + " and ".join(parts) + ".")
    elif unsure:
        why.append("The faces were hard to see in the new part, so Vyru couldn't be sure they're the same people. "
                   "Have a look.")
    return {"ok": ok, "unsure": bool(unsure), "frames": len(rows), "judged": sum(1 for r in rows if r["faces"] or r["main"] is not None),
            "drifting": len(bad), "matched_frames": matched_frames, "extra_people_frames": extra_frames,
            "scores": [r["scores"] for r in rows], "rows": rows, "why": why}


def likeness(report: dict) -> float:
    """One number for how well a single frame's faces match (higher is better), for choosing between two frames."""
    rows = report.get("rows") or []
    vals = [v for r in rows for k, v in r["scores"].items() if k != "someone else"]
    penalty = sum(r["unknown"] for r in rows) + sum(1 for r in rows if r.get("extra"))
    return (float(np.mean(vals)) if vals else 0.0) - penalty


# ------------------------------------------------------------------ the details (Gemma's look)

DETAILS_SCHEMA = {"type": "object", "properties": {
    "place": {"type": "string"},
    "people": {"type": "array", "items": {"type": "string"}},
    "happening": {"type": "string"},
    "light": {"type": "string"},
    "camera": {"type": "string"},
    "look": {"type": "string"}}, "required": ["place", "people", "happening", "light", "camera", "look"]}

DETAILS_SYSTEM = """You look at six moments from a video, in order (left to right, then the next row). The last
moment is where the video will carry on. Write down what is really there, so a video model can carry on the very same
scene without changing anything:
- place: where it is and what stays in view, in a few words
- people: one line per person in the last moments, left to right, with what makes them recognisable (rough age, hair,
  clothes and colours, anything they hold or wear); [] if nobody is there
- happening: what is going on in the last moment
- light: the light, its colour and the time of day
- camera: how the shot is framed (close-up, waist up, wide...) and how the camera moves
- look: the look of the video (a real phone video, a film, an anime, a cartoon, a 3D animation...)
Only what you can see. No names, no guesses about who anyone is, nothing about the video's quality.
Reply with JSON only."""


def contact_sheet(pictures: list[Path], out: Path, width: int = 512, columns: int = 3) -> Path:
    imgs = []
    for p in pictures:
        with Image.open(p) as im:
            im = im.convert("RGB")
            imgs.append(im.resize((width, max(1, round(im.height * width / im.width))), Image.LANCZOS))
    h = max(i.height for i in imgs)
    rows = (len(imgs) + columns - 1) // columns
    sheet = Image.new("RGB", (columns * width + (columns - 1) * 6, rows * h + (rows - 1) * 6), (0, 0, 0))
    for k, i in enumerate(imgs):
        sheet.paste(i, ((k % columns) * (width + 6), (k // columns) * (h + 6)))
    out.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out, quality=90)
    return out


def _b64(path: Path) -> str:
    return base64.b64encode(Path(path).read_bytes()).decode()


def details_moments(people: dict, start: Path) -> list[Path]:
    """Six moments: two from earlier in the kept part, three from the last stretch, then the starting frame."""
    frames = [(float(t), Path(p)) for t, p in people.get("frames", []) if Path(p).is_file()]
    until = float(people.get("until") or 0)
    early = [p for t, p in frames if t < until - LAST_STRETCH]
    late = [p for t, p in frames if t >= until - LAST_STRETCH]
    pick = []
    if early:
        pick += [early[len(early) // 3], early[(2 * len(early)) // 3]] if len(early) > 1 else early[:1]
    if late:
        pick += [late[int(k * (len(late) - 1) / 3)] for k in range(3)] if len(late) > 2 else late
    return (pick + [Path(start)])[-6:]


def video_details(ctx, people: dict, start: Path) -> dict:
    """Gemma's look at the video (place, each person's look, what's going on, light, framing, look), made once
    per video and starting point. {} when the guide model can't see pictures."""
    app = ctx.app
    if not people.get("folder"):
        return {}
    folder = Path(people["folder"])
    saved = folder / "details.json"
    if saved.is_file():
        try:
            return json.loads(saved.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            pass
    try:
        if not app.ollama.can_see(app.guide_model()):
            return {}
    except Exception:  # noqa: BLE001 - Gemma isn't there: no details, the frames still carry the scene
        return {}
    from .story.writer import Gemma
    sheet = contact_sheet(details_moments(people, start), folder / "moments.jpg")
    try:
        raw = Gemma(ctx).json([{"role": "system", "content": DETAILS_SYSTEM},
                               {"role": "user", "content": "Six moments from the video, in order. The last one is where it carries on."}],
                              DETAILS_SCHEMA, temperature=0.2, num_predict=900, images=[_b64(sheet)])
    except Exception as e:  # noqa: BLE001 - a bad answer: carry on without the details
        app.log.write("video_details_failed", error=type(e).__name__)
        return {}
    data = {k: (str(raw.get(k) or "").strip()[:300]) for k in ("place", "happening", "light", "camera", "look")}
    data["people"] = [str(x).strip()[:200] for x in (raw.get("people") or []) if str(x).strip()][:6]
    saved.write_text(json.dumps(data, indent=1), encoding="utf-8")
    app.log.write("video_details", people=len(data["people"]))
    return data


def scene_words(details: dict) -> str:
    """The details as sentences for the video model: the same place, the same people, the same light and look."""
    if not details:
        return ""
    parts = []
    if details.get("place"):
        parts.append(f"The same place: {details['place'].rstrip('.')}.")
    if details.get("people"):
        parts.append("The same people: " + "; ".join(p.rstrip(".") for p in details["people"]) + ".")
    if details.get("light"):
        parts.append(f"The same light: {details['light'].rstrip('.')}.")
    if details.get("look"):
        parts.append(f"The same look: {details['look'].rstrip('.')}.")
    return " ".join(parts)


# ------------------------------------------------------------------ reading the Carry on box

READ_SCHEMA = {"type": "object", "properties": {
    "start_at": {"type": ["number", "string", "null"]}, "seconds": {"type": ["number", "null"]},
    "what": {"type": "string"}}, "required": ["start_at", "seconds", "what"]}

READ_SYSTEM = """Someone wants to carry a video on with a new part. The video is {length} long. From what they typed,
reply with JSON only:
- start_at: where the new part starts, in seconds from the beginning (for example "at 3:15" or "cut it at 3 minutes 15
  seconds" is 195); null when they didn't say (it starts at the end)
- seconds: how long the new part should be, in seconds, when they said it (for example "for 20 seconds", "half a
  minute"); otherwise null
- what: what happens next in the new part, in their own words, without the times and lengths; "" when they only said
  where to start or how long
Answer in English for "what" if they wrote in another language, keeping their meaning."""


def clock(seconds: float) -> str:
    s = int(round(seconds))
    return f"{s // 60}:{s % 60:02d}"


def _seconds_value(v) -> float | None:
    """A number of seconds from Gemma's answer: 195, "195", "3:15" or "1:02:03"."""
    if v is None or v == "":
        return None
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        return float(v)
    text = str(v).strip()
    if re.fullmatch(r"\d+(\.\d+)?", text):
        return float(text)
    if re.fullmatch(r"\d+(:\d{1,2}){1,2}(\.\d+)?", text):
        total = 0.0
        for part in text.split(":"):
            total = total * 60 + float(part)
        return total
    return None


def read_request(app, text: str, duration: float) -> dict:
    """Gemma reads what was typed in the Carry on box: where to start, how long, what happens next.
    If Gemma isn't answering, the words are what happens next and it starts at the end."""
    from .guide.gemma import parse_json
    out = {"start_at": None, "seconds": None, "what": text.strip()}
    if not text.strip():
        out["what"] = ""
        return out
    try:
        raw = app.ollama.generate(app.guide_model(), json.dumps({"typed": text.strip()[:600]}, ensure_ascii=False),
                                  system=READ_SYSTEM.replace("{length}", clock(duration)), json_format=True,
                                  options={"temperature": 0})
        data = parse_json(raw) or {}
    except Exception as e:  # noqa: BLE001 - Gemma isn't answering: the words as they are
        app.log.write("carry_on_read_failed", error=type(e).__name__)
        return out
    at = _seconds_value(data.get("start_at"))
    if at is not None and 0 < at < duration - 0.05:
        out["start_at"] = round(at, 3)
    secs = _seconds_value(data.get("seconds"))
    if secs:
        out["seconds"] = max(2.0, min(secs, MAX_CARRY))
    if "what" in data:
        out["what"] = str(data.get("what") or "").strip()[:300]
    return out


SUGGEST_SYSTEM = """This picture is where a video will carry on. Suggest four short things that could happen next
(3 to 8 words each), with the same people in the same place, and only what fits what you can see. No names.
Reply with JSON only: {"next": ["...", "...", "...", "..."]}"""


def suggestions(app, picture: Path) -> list[str]:
    from .guide.gemma import parse_json
    try:
        model = app.guide_model()
        if not app.ollama.can_see(model):
            return []
        raw = app.ollama.generate(model, "Four things that could happen next.", system=SUGGEST_SYSTEM,
                                  json_format=True, images=[_b64(picture)])
        return [str(x).strip()[:70] for x in ((parse_json(raw) or {}).get("next") or []) if str(x).strip()][:4]
    except Exception:  # noqa: BLE001 - no suggestions: you type it
        return []


def picture_data(picture: Path, width: int = 480) -> str:
    """A small copy of a picture as a data address, for showing it in the question."""
    with Image.open(picture) as im:
        im = im.convert("RGB")
        im = im.resize((width, max(1, round(im.height * width / im.width))), Image.LANCZOS)
        buf = io.BytesIO()
        im.save(buf, "JPEG", quality=82)
    return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()


def quick_typical(app, video: Path, duration: float, folder: Path, n: int = 6) -> dict:
    """The video's usual brightness and sharpness from a few frames (for finding a clear starting frame fast)."""
    from .checks.measures import load_rgb
    folder.mkdir(parents=True, exist_ok=True)
    stats = []
    for i in range(n):
        f = folder / f"usual_{i}.png"
        media.run_ffmpeg(app, ["-ss", f"{duration * (i + 0.5) / n:.3f}", "-i", str(video), "-frames:v", "1", str(f)])
        if f.is_file():
            stats.append(frame_stats(load_rgb(f)))
    return typical_stats(stats)


# ------------------------------------------------------------------ the video's own background sound

def _speech_spans(app, wav16: Path) -> list[list[float]] | None:
    """Where people speak, from the audio helper (processor only, so the card isn't touched). None if it can't say."""
    import subprocess
    import tempfile
    from .audio_blocks import audio_command
    try:
        cmd = audio_command(app)
    except Exception:  # noqa: BLE001 - no audio environment
        return None
    with tempfile.TemporaryDirectory(prefix="vyru-vad-") as tmp:
        job, res = Path(tmp) / "job.json", Path(tmp) / "result.json"
        job.write_text(json.dumps({"task": "speech_spans", "audio": str(wav16), "result_file": str(res)}), encoding="utf-8")
        try:
            subprocess.run([*cmd, str(job)], capture_output=True, text=True, timeout=600, creationflags=media.NO_WINDOW)
            out = json.loads(res.read_text(encoding="utf-8"))
        except (OSError, ValueError, subprocess.SubprocessError):
            return None
    return out.get("spans") if out.get("ok") else None


def quiet_parts(spans: list[list[float]], length: float, pad: float = 0.25, least: float = 0.6) -> list[tuple[float, float]]:
    """The stretches with nobody speaking, newest first (each at least `least` seconds)."""
    talk = sorted((max(0.0, a - pad), min(length, b + pad)) for a, b in spans)
    out, at = [], 0.0
    for a, b in talk:
        if a - at >= least:
            out.append((at, a))
        at = max(at, b)
    if length - at >= least:
        out.append((at, length))
    return sorted(out, key=lambda x: -x[1])


def background_sound(app, video: Path, until: float, seconds: float, folder: Path) -> Path | None:
    """The video's own background sound for a new part of `seconds`: the stretches without speech from the minute
    and a half before `until`, newest first, joined and looped with soft edges. None when the video has no sound or
    nothing but speech (the new part is silent then: Vyru can't make new speech in the people's own voices).
    Decided 24 Nov 2026: carried-on parts use the original sound, not the video model's made-up sound or music."""
    video = Path(video)
    if not media.has_audio(app, video):
        return None
    folder.mkdir(parents=True, exist_ok=True)
    start = max(0.0, float(until) - 90.0)
    length = max(0.0, float(until) - start)
    if length < 0.6:
        return None
    wav16, full = folder / "bg16k.wav", folder / "bg.wav"
    media.run_ffmpeg(app, ["-ss", f"{start:.3f}", "-t", f"{length:.3f}", "-i", str(video), "-vn", "-ac", "1", "-ar", "16000",
                           "-c:a", "pcm_s16le", str(wav16)])
    media.run_ffmpeg(app, ["-ss", f"{start:.3f}", "-t", f"{length:.3f}", "-i", str(video), "-vn", "-ac", "2", "-ar", "48000",
                           "-c:a", "pcm_s16le", str(full)])
    spans = _speech_spans(app, wav16)
    if spans is None:
        app.log.write("background_sound", found=False, why="no_voice_finder")
        return None
    parts, total = [], 0.0
    for a, b in quiet_parts(spans, length):
        parts.append((a, b))
        total += b - a
        if total >= seconds + 1:
            break
    if total < 1.0:
        app.log.write("background_sound", found=False, why="all_speech")
        return None
    pieces = []
    for k, (a, b) in enumerate(sorted(parts)):
        f = folder / f"quiet_{k:02d}.wav"
        fade = min(0.15, (b - a) / 4)
        media.run_ffmpeg(app, ["-ss", f"{a:.3f}", "-t", f"{b - a:.3f}", "-i", str(full), "-af",
                               f"afade=t=in:d={fade:.3f},afade=t=out:st={max(0.0, b - a - fade):.3f}:d={fade:.3f}",
                               "-c:a", "pcm_s16le", str(f)])
        if f.is_file():
            pieces.append(f)
    if not pieces:
        return None
    listing = folder / "quiet.txt"
    listing.write_text("".join(f"file '{p.as_posix()}'\n" for p in pieces), encoding="utf-8")
    joined = folder / "quiet_joined.wav"
    media.run_ffmpeg(app, ["-f", "concat", "-safe", "0", "-i", str(listing), "-c", "copy", str(joined)])
    out = folder / "background.wav"
    media.run_ffmpeg(app, ["-stream_loop", "-1", "-i", str(joined), "-t", f"{seconds:.3f}", "-af",
                           f"afade=t=in:d=0.3,afade=t=out:st={max(0.0, seconds - 0.6):.3f}:d=0.6", "-c:a", "pcm_s16le", str(out)])
    app.log.write("background_sound", found=True, quiet_s=round(total, 1), pieces=len(pieces))
    return out if out.is_file() else None

