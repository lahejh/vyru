"""True-scale layouts for wide shots (asked for 22 Nov 2026, from your earlier manhwa pipeline).

Each place has its size in metres (width across, depth away from the camera, height) and the things in it; each
character has a height. For a wide or full shot Vyru places a camera, works out where everything lands in the
panel (a plain pinhole camera, the maths done here, not by Gemma), draws a flat colour sketch and a pose map at
true size, and checks the framing rules:
- big places (4 m high or more, or 100 m² or more): at least half the panel above the heads is architecture;
- small rooms (under 20 m²): framed chest-up, with pieces of the room around;
- a reference object (a thing of the place) is in the frame;
- nobody is hidden behind someone else or cut off by the frame.
The camera is moved until the rules pass. After drawing, the people found in the picture are compared with the
layout's boxes; a miss is drawn again. Figures under a tenth of the panel's height get a gentler repaint and hires.
Gemma only suggests sizes from the story's words; you confirm them.
"""
from __future__ import annotations

import math
import re

from PIL import Image, ImageDraw

from . import poses

DEFAULT_HEIGHT = {"f": 1.63, "m": 1.75, None: 1.70}
PEOPLE_COLOURS = [(214, 92, 92), (92, 132, 214), (96, 176, 110), (210, 170, 70), (160, 100, 190), (70, 170, 170)]


def height_of(card: dict) -> float:
    """A character's height in metres: from their card ('180 cm', '1.8 m', 'tall', 'short'), else typical."""
    from .tags import gender_of
    text = " ".join(str(card.get(k) or "") for k in ("height", "appearance", "face"))
    if card.get("height_cm"):
        return float(card["height_cm"]) / 100
    m = re.search(r"(\d{3})\s*cm\b", text) or re.search(r"\b(1[.,]\d{1,2})\s*m\b", text)
    if m:
        v = float(m.group(1).replace(",", "."))
        return v / 100 if v > 3 else v
    base = DEFAULT_HEIGHT.get(gender_of(text), 1.70)
    from .panels import age_of
    age = age_of(text)
    if age is not None and age < 14:
        base = 0.8 + age * 0.055
    if re.search(r"\b(very tall|towering|giant)\b", text, re.I):
        return base + 0.2
    if re.search(r"\btall\b", text, re.I):
        return base + 0.1
    if re.search(r"\b(short|small|petite)\b", text, re.I):
        return base - 0.1
    return base


class Camera:
    def __init__(self, x, y, z, pitch_deg=0.0, fov_deg=60.0, size=(1216, 832)):
        self.x, self.y, self.z = x, y, z
        self.pitch = math.radians(pitch_deg)
        self.size = size
        self.f = (size[0] / 2) / math.tan(math.radians(fov_deg) / 2)

    def to_cam(self, p):
        rx, ry, rz = p[0] - self.x, p[1] - self.y, p[2] - self.z
        s, c = math.sin(self.pitch), math.cos(self.pitch)
        depth = -ry * s + rz * c          # looking along +z, tilted down by pitch
        up = ry * c + rz * s
        return rx, up, depth

    def project_cam(self, q):
        rx, up, depth = q
        w, h = self.size
        return (w / 2 + self.f * rx / depth, h / 2 - self.f * up / depth)

    def project(self, p):
        q = self.to_cam(p)
        return self.project_cam(q) if q[2] > 0.05 else None


def _clip(poly_cam, near=0.1):
    """Keep the part of a polygon (camera space) in front of the camera."""
    out = []
    n = len(poly_cam)
    for k in range(n):
        a, b = poly_cam[k], poly_cam[(k + 1) % n]
        ina, inb = a[2] >= near, b[2] >= near
        if ina:
            out.append(a)
        if ina != inb:
            t = (near - a[2]) / (b[2] - a[2])
            out.append(tuple(a[i] + t * (b[i] - a[i]) for i in range(3)))
    return out


def _poly(cam, d, pts, fill):
    q = _clip([cam.to_cam(p) for p in pts])
    if len(q) >= 3:
        d.polygon([cam.project_cam(x) for x in q], fill=fill)


def _shade(rgb, k):
    return tuple(max(0, min(255, int(v * k))) for v in rgb)


def _hex(c, fallback):
    if isinstance(c, (list, tuple)) and len(c) == 3:
        return tuple(int(v) for v in c)
    m = re.fullmatch(r"#?([0-9a-fA-F]{6})", str(c or ""))
    return tuple(int(m.group(1)[i:i + 2], 16) for i in (0, 2, 4)) if m else fallback


def layout(place: dict, people: list[dict], cam: Camera) -> dict:
    """Draw the sketch and the pose map. people: [{"name", "x", "z", "height", "pose", "facing"}] in metres.
    Returns {"sketch", "pose", "boxes": {name: box px}, "things": {name: box px}}."""
    W, D, H = float(place["width_m"]), float(place["depth_m"]), float(place["height_m"])
    size = cam.size
    sketch = Image.new("RGB", size, (235, 235, 238))
    d = ImageDraw.Draw(sketch)
    floor, walls = _hex(place.get("floor"), (150, 120, 90)), _hex(place.get("walls"), (190, 190, 180))
    small = W * D < 20
    if small or H < 4:
        _poly(cam, d, [(0, H, 0), (W, H, 0), (W, H, D), (0, H, D)], _shade(walls, 1.12))   # ceiling
    _poly(cam, d, [(0, 0, 0), (W, 0, 0), (W, 0, D), (0, 0, D)], floor)
    _poly(cam, d, [(0, 0, 0), (0, 0, D), (0, H, D), (0, H, 0)], _shade(walls, 0.85))
    _poly(cam, d, [(W, 0, 0), (W, 0, D), (W, H, D), (W, H, 0)], _shade(walls, 0.95))
    _poly(cam, d, [(0, 0, D), (W, 0, D), (W, H, D), (0, H, D)], walls)
    things = {}
    items = sorted(place.get("things") or [], key=lambda t: -(float(t.get("z", 0)) + float(t.get("d", 0)) / 2))
    for t in items:   # back to front
        x0, z0 = float(t.get("x", 0)), float(t.get("z", 0))
        w, dd, h = float(t.get("w", 1)), float(t.get("d", 1)), float(t.get("h", 1))
        y0 = float(t.get("y", 0))
        col = _hex(t.get("color"), (120, 110, 100))
        _poly(cam, d, [(x0, y0 + h, z0), (x0 + w, y0 + h, z0), (x0 + w, y0 + h, z0 + dd), (x0, y0 + h, z0 + dd)], _shade(col, 1.15))
        side_x = x0 if cam.x < x0 else x0 + w
        _poly(cam, d, [(side_x, y0, z0), (side_x, y0, z0 + dd), (side_x, y0 + h, z0 + dd), (side_x, y0 + h, z0)], _shade(col, 0.8))
        _poly(cam, d, [(x0, y0, z0), (x0 + w, y0, z0), (x0 + w, y0 + h, z0), (x0, y0 + h, z0)], col)
        pts = [cam.project((px, py, pz)) for px in (x0, x0 + w) for py in (y0, y0 + h) for pz in (z0, z0 + dd)]
        pts = [p for p in pts if p]
        if pts:
            things[t.get("name", "thing")] = (min(p[0] for p in pts), min(p[1] for p in pts),
                                              max(p[0] for p in pts), max(p[1] for p in pts))
    boxes, skeletons = {}, []
    for k, pr in enumerate(sorted(people, key=lambda p: -float(p["z"]))):
        feet = cam.project((pr["x"], 0, pr["z"]))
        head = cam.project((pr["x"], pr["height"], pr["z"]))
        if not feet or not head:
            continue
        hpx = feet[1] - head[1]
        pts = poses.place(pr.get("pose", "stand"), feet[0], feet[1], hpx, pr.get("facing", "right"))
        skeletons.append(pts)
        box = poses.bbox(pts, pad=0.08)
        col = PEOPLE_COLOURS[k % len(PEOPLE_COLOURS)]
        w = hpx * 0.13
        d.rounded_rectangle((feet[0] - w, head[1] + hpx * 0.12, feet[0] + w, feet[1]), radius=int(w * 0.6), fill=col)
        r = hpx * 0.065
        d.ellipse((head[0] - r, head[1], head[0] + r, head[1] + 2 * r), fill=_shade(col, 1.15))
        boxes[pr["name"]] = box
    pose_img = poses.draw(size, skeletons)
    return {"sketch": sketch, "pose": pose_img, "boxes": boxes, "things": things}


def _overlap(a, b) -> float:
    ix = max(0.0, min(a[2], b[2]) - max(a[0], b[0]))
    iy = max(0.0, min(a[3], b[3]) - max(a[1], b[1]))
    area = max(1e-6, (a[2] - a[0]) * (a[3] - a[1]))
    return ix * iy / area


def problems(place: dict, people: list[dict], cam: Camera, drawn: dict) -> list[str]:
    W, D, H = float(place["width_m"]), float(place["depth_m"]), float(place["height_m"])
    w, h = cam.size
    out = []
    big = H >= 4 or W * D >= 100
    small = W * D < 20
    heads = [b[1] for b in drawn["boxes"].values()]
    if big and heads and min(heads) < h * 0.5:
        out.append("big place: less than half the panel above the heads is architecture")
    if small and drawn["boxes"]:
        bottoms = [b[3] for b in drawn["boxes"].values()]
        if max(bottoms) < h * 1.05:
            out.append("small room: not framed chest-up")
    in_frame = [b for b in drawn["things"].values() if b[2] > 0 and b[0] < w and b[3] > 0 and b[1] < h]
    if (place.get("things") or []) and not in_frame:
        out.append("no reference object in the frame")
    names = list(drawn["boxes"])
    for a in names:
        ba = drawn["boxes"][a]
        if ba[0] < -0.02 * w or ba[2] > 1.02 * w or (ba[1] < -0.02 * h and not small):
            out.append(f"{a} is cut off by the frame")
        for b in names:
            if a != b:
                za = next(p["z"] for p in people if p["name"] == a)
                zb = next(p["z"] for p in people if p["name"] == b)
                if za > zb and _overlap(ba, drawn["boxes"][b]) > 0.5:
                    out.append(f"{a} is hidden behind {b}")
    return out


def frame(place: dict, people: list[dict], shot: str = "wide", size=(1216, 832)) -> dict:
    """Find a camera that passes the rules: from the front of the place, pulled back and raised or lowered step by
    step. Returns the layout plus the camera, the problems left (empty when all rules pass) and small_figures."""
    W, D, H = float(place["width_m"]), float(place["depth_m"]), float(place["height_m"])
    small = W * D < 20
    big = H >= 4 or W * D >= 100
    tallest = max([p["height"] for p in people] or [1.7])
    best = None
    if small:   # chest-up: far enough that everyone fits across, the frame's lower edge at chest height
        xs = [p["x"] for p in people] or [W / 2]
        zs = sorted(p["z"] for p in people) or [D / 2]
        half_v = math.tan(math.radians(30)) * size[1] / size[0]
        tries = []
        for cut in (0.72, 0.55, 0.45):   # chest-up first; lower only to bring a thing of the room into the frame
            for margin in (0.9, 0.8, 0.7):
                dist = (max(xs) - min(xs) + 0.8) / (2 * math.tan(math.radians(30))) / margin
                cam_y = cut * tallest + half_v * dist
                tries.append(((min(xs) + max(xs)) / 2, cam_y, zs[0] - dist, 0.0))
    else:
        eye = 1.6 if "low" not in (shot or "") else 0.6
        if "bird" in (shot or "") or "high" in (shot or ""):
            eye = min(H - 0.3, max(3.0, H * 0.8))
        tries = []
        for back in (0.0, 1.5, 3.0, 5.0, 8.0, 12.0):
            for pitch in ((-8.0, -4.0, 0.0) if big else (0.0, 6.0, 12.0)):
                tries.append((W / 2, eye, -back, pitch + (25.0 if eye > 2.5 else 0.0)))
    for x, y, z, pitch in tries:
        cam = Camera(x, y, z, pitch, size=size)
        drawn = layout(place, people, cam)
        probs = problems(place, people, cam, drawn)
        if best is None or len(probs) < len(best["problems"]):
            best = {**drawn, "camera": {"x": x, "y": y, "z": z, "pitch": pitch}, "problems": probs}
        if not probs:
            break
    heights = [b[3] - b[1] for b in best["boxes"].values()]
    best["small_figures"] = bool(heights) and min(heights) < size[1] / 10
    return best


def people_for(panel: dict, cards: list[dict], place: dict) -> list[dict]:
    """Where each person stands: left, centre or right across the place, the middle third of its depth."""
    W, D = float(place["width_m"]), float(place["depth_m"])
    placement = panel.get("placement") or {}
    out = []
    for k, c in enumerate(cards):
        pl = placement.get(c.get("name"), {}) or {}
        pos = pl.get("position") or ("left" if k == 0 else "right" if k == 1 else "center")
        spread = 0.12 if W * D < 20 else 0.18   # people stand closer together in a small room
        x = {"left": 0.5 - spread, "center": 0.5, "right": 0.5 + spread, "background": 0.5}.get(pos, 0.5) * W
        z = D * (0.75 if pos == "background" else 0.45 + 0.04 * k)
        facing = pl.get("facing") if pl.get("facing") in ("left", "right") else ("right" if x < W / 2 else "left")
        out.append({"name": c.get("name"), "x": x, "z": z, "height": height_of(c),
                    "pose": poses.pose_for(panel.get("action") or "", "stand"), "facing": facing})
    return out


def place_for(story: dict, panel: dict) -> dict | None:
    """The confirmed place whose name is in the panel's setting."""
    setting = (panel.get("setting") or "").lower()
    for name, place in (story.get("places") or {}).items():
        if place.get("confirmed") and name.lower() in setting:
            return place
    return None


def wants_scale(panel: dict) -> bool:
    shot = (panel.get("shot") or "").lower()
    return any(w in shot for w in ("wide", "full", "establishing", "bird", "long"))


def overlay(render_path, boxes: dict, out_path) -> None:
    """The layout's boxes drawn over the render, for looking at."""
    with Image.open(render_path) as im:
        im = im.convert("RGB")
        d = ImageDraw.Draw(im)
        for name, b in boxes.items():
            d.rectangle(tuple(int(v) for v in b), outline=(255, 60, 60), width=4)
            d.text((b[0] + 6, b[1] + 6), name, fill=(255, 60, 60))
        im.save(out_path)


def misses(found: list[tuple], boxes: dict, min_iou: float = 0.3) -> list[str]:
    """People of the layout with no drawn person near their box."""
    def iou(a, b):
        ix = max(0.0, min(a[2], b[2]) - max(a[0], b[0]))
        iy = max(0.0, min(a[3], b[3]) - max(a[1], b[1]))
        inter = ix * iy
        union = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
        return inter / union if union > 0 else 0.0
    return [name for name, b in boxes.items() if not any(iou(b, f) >= min_iou for f in found)]


SIZES_SYSTEM = ("You estimate the real size of a place from a story's words, for a drawing layout. Answer JSON: "
                "{\"width_m\", \"depth_m\", \"height_m\", \"things\": [{\"name\", \"w\", \"d\", \"h\"}], "
                "\"question\": \"<one question for the writer if a size really matters and is unclear, else empty>\"}. "
                "Typical sizes only; never invent story facts.")
