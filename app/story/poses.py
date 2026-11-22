"""Stick figures for poses (OpenPose's 18 points and colours), drawn by Vyru itself: no model, no download.

Each pose is written for a person 1.0 tall, feet at (0, 0), facing right (x forward, y up). Vyru places it at a
spot and height in the panel, mirrored for a person facing left. Used for two-person fights (ControlNet pose for
Nova Anime XL, then each side repainted on its own) and for the people in true-scale layouts.
"""
from __future__ import annotations

from PIL import Image, ImageDraw

# OpenPose order: nose, neck, r-shoulder, r-elbow, r-wrist, l-shoulder, l-elbow, l-wrist, r-hip, r-knee, r-ankle,
# l-hip, l-knee, l-ankle, r-eye, l-eye, r-ear, l-ear
LIMBS = [(1, 2), (1, 5), (2, 3), (3, 4), (5, 6), (6, 7), (1, 8), (8, 9), (9, 10), (1, 11), (11, 12), (12, 13), (1, 0),
         (0, 14), (14, 16), (0, 15), (15, 17)]
COLOURS = [(255, 0, 0), (255, 85, 0), (255, 170, 0), (255, 255, 0), (170, 255, 0), (85, 255, 0), (0, 255, 0),
           (0, 255, 85), (0, 255, 170), (0, 255, 255), (0, 170, 255), (0, 85, 255), (0, 0, 255), (85, 0, 255),
           (170, 0, 255), (255, 0, 255), (255, 0, 170), (255, 0, 85)]


def _head(nose_x, nose_y, fwd=1):
    """Eyes and ears around the nose of a person facing right (seen a little from the side)."""
    return [(nose_x - 0.005 * fwd, nose_y + 0.02), (nose_x - 0.025 * fwd, nose_y + 0.02),
            (nose_x - 0.035 * fwd, nose_y + 0.005), (nose_x - 0.065 * fwd, nose_y + 0.005)]


def _pose(nose, neck, rs, re, rw, ls, le, lw, rh, rk, ra, lh, lk, la):
    r_eye, l_eye, r_ear, l_ear = _head(*nose)
    return [nose, neck, rs, re, rw, ls, le, lw, rh, rk, ra, lh, lk, la, r_eye, l_eye, r_ear, l_ear]


POSES = {
    "stand": _pose((0.03, 0.92), (0.0, 0.83), (-0.02, 0.82), (-0.03, 0.66), (-0.02, 0.52), (0.04, 0.82), (0.05, 0.66),
                   (0.05, 0.52), (-0.02, 0.52), (-0.02, 0.27), (-0.03, 0.02), (0.05, 0.52), (0.05, 0.27), (0.05, 0.02)),
    "walk": _pose((0.05, 0.92), (0.02, 0.83), (0.0, 0.82), (-0.06, 0.67), (-0.07, 0.53), (0.06, 0.82), (0.12, 0.68),
                  (0.15, 0.56), (0.0, 0.52), (0.1, 0.29), (0.12, 0.02), (0.05, 0.52), (-0.05, 0.28), (-0.12, 0.04)),
    "run": _pose((0.12, 0.88), (0.07, 0.8), (0.04, 0.79), (-0.06, 0.7), (-0.03, 0.58), (0.11, 0.79), (0.2, 0.7),
                 (0.26, 0.78), (0.0, 0.5), (0.18, 0.36), (0.12, 0.12), (0.05, 0.5), (-0.1, 0.32), (-0.26, 0.24)),
    "punch": _pose((0.08, 0.9), (0.04, 0.81), (0.0, 0.8), (-0.04, 0.68), (0.02, 0.62), (0.09, 0.8), (0.24, 0.8),
                   (0.38, 0.8), (-0.01, 0.51), (-0.1, 0.27), (-0.18, 0.02), (0.06, 0.51), (0.14, 0.27), (0.16, 0.02)),
    "kick": _pose((-0.05, 0.9), (-0.06, 0.81), (-0.1, 0.8), (-0.16, 0.66), (-0.12, 0.55), (-0.02, 0.8), (0.04, 0.68),
                  (0.06, 0.6), (-0.05, 0.52), (-0.06, 0.27), (-0.07, 0.02), (0.02, 0.52), (0.22, 0.6), (0.42, 0.68)),
    "block": _pose((0.02, 0.9), (0.0, 0.81), (-0.03, 0.8), (0.04, 0.72), (0.06, 0.88), (0.04, 0.8), (0.1, 0.74),
                   (0.11, 0.9), (-0.02, 0.51), (-0.1, 0.28), (-0.15, 0.02), (0.05, 0.51), (0.1, 0.28), (0.12, 0.02)),
    "dodge": _pose((-0.14, 0.78), (-0.1, 0.7), (-0.14, 0.69), (-0.2, 0.56), (-0.16, 0.46), (-0.05, 0.7), (0.0, 0.58),
                   (0.04, 0.5), (-0.03, 0.45), (-0.12, 0.24), (-0.14, 0.02), (0.04, 0.45), (0.14, 0.24), (0.18, 0.02)),
    "fall": _pose((-0.42, 0.3), (-0.32, 0.32), (-0.33, 0.36), (-0.36, 0.5), (-0.3, 0.6), (-0.3, 0.28), (-0.36, 0.16),
                  (-0.44, 0.1), (-0.06, 0.24), (0.14, 0.32), (0.32, 0.2), (-0.04, 0.2), (0.16, 0.12), (0.34, 0.04)),
    "swing": _pose((0.05, 0.9), (0.02, 0.81), (-0.02, 0.8), (-0.08, 0.92), (-0.04, 1.04), (0.06, 0.8), (0.0, 0.94),
                   (-0.02, 1.04), (0.0, 0.51), (-0.08, 0.28), (-0.15, 0.02), (0.06, 0.51), (0.14, 0.28), (0.18, 0.02)),
    "grab": _pose((0.1, 0.88), (0.06, 0.8), (0.03, 0.79), (0.16, 0.74), (0.3, 0.74), (0.1, 0.79), (0.22, 0.7),
                  (0.34, 0.68), (0.0, 0.5), (0.04, 0.26), (-0.04, 0.02), (0.06, 0.5), (0.14, 0.26), (0.16, 0.02)),
    "crouch": _pose((0.06, 0.6), (0.02, 0.52), (-0.02, 0.51), (0.0, 0.38), (0.06, 0.3), (0.06, 0.51), (0.12, 0.38),
                    (0.16, 0.3), (-0.04, 0.3), (0.12, 0.2), (0.0, 0.02), (0.02, 0.3), (0.18, 0.16), (0.1, 0.02)),
    "jump": _pose((0.06, 1.12), (0.03, 1.03), (0.0, 1.02), (-0.04, 1.16), (-0.02, 1.28), (0.07, 1.02), (0.12, 1.16),
                  (0.12, 1.28), (0.0, 0.74), (0.1, 0.56), (0.0, 0.4), (0.05, 0.74), (0.16, 0.6), (0.1, 0.44)),
}
WORDS = {   # words in a panel's action -> pose
    "punch": "punch", "strike": "punch", "hit": "punch", "jab": "punch", "kick": "kick", "block": "block",
    "guard": "block", "parry": "block", "dodge": "dodge", "duck": "dodge", "evade": "dodge", "fall": "fall",
    "knocked": "fall", "thrown": "fall", "slash": "swing", "swing": "swing", "cut": "swing", "grab": "grab",
    "grapple": "grab", "seize": "grab", "crouch": "crouch", "kneel": "crouch", "jump": "jump", "leap": "jump",
    "run": "run", "charge": "run", "dash": "run", "walk": "walk",
}


def pose_for(text: str, default: str = "stand") -> str:
    import re
    for w in re.findall(r"[a-z]+", (text or "").lower()):
        for key, pose in WORDS.items():
            if w.startswith(key):
                return pose
    return default


def place(pose: str, feet_x: float, feet_y: float, height: float, facing: str = "right") -> list[tuple]:
    """The 18 points in pixels for a person of `height` px standing at (feet_x, feet_y)."""
    fwd = -1 if facing == "left" else 1
    return [(feet_x + x * height * fwd, feet_y - y * height) for x, y in POSES.get(pose, POSES["stand"])]


def bbox(points: list[tuple], pad: float = 0.12) -> tuple:
    xs, ys = [p[0] for p in points], [p[1] for p in points]
    h = max(ys) - min(ys)
    return (min(xs) - pad * h, min(ys) - pad * h * 1.4, max(xs) + pad * h, max(ys) + pad * h * 0.3)


def draw(size: tuple[int, int], people: list[list[tuple]], stick: int | None = None) -> Image.Image:
    """OpenPose-style stick figures on black."""
    img = Image.new("RGB", size, (0, 0, 0))
    over = Image.new("RGB", size, (0, 0, 0))
    d, od = ImageDraw.Draw(img), ImageDraw.Draw(over)
    for pts in people:
        h = max(p[1] for p in pts) - min(p[1] for p in pts)
        width = stick or max(3, int(h * 0.012))
        for k, (a, b) in enumerate(LIMBS):
            od.line([pts[a], pts[b]], fill=COLOURS[k], width=width)
        for k, (x, y) in enumerate(pts):
            r = max(3, width)
            d.ellipse((x - r, y - r, x + r, y + r), fill=COLOURS[k])
    img = Image.blend(img, over, 0.6)
    d = ImageDraw.Draw(img)
    for pts in people:
        h = max(p[1] for p in pts) - min(p[1] for p in pts)
        r = max(3, int(h * 0.012))
        for k, (x, y) in enumerate(pts):
            d.ellipse((x - r, y - r, x + r, y + r), fill=COLOURS[k])
    return img


def fight(size: tuple[int, int], left_pose: str, right_pose: str, gap: float = 0.22) -> tuple[Image.Image, list[tuple]]:
    """Two people facing each other across the middle: the pose picture and each person's box (left, right)."""
    w, h = size
    height = h * 0.78
    feet = h * 0.92
    a = place(left_pose, w * (0.5 - gap), feet, height, "right")
    b = place(right_pose, w * (0.5 + gap), feet, height, "left")
    return draw(size, [a, b]), [bbox(a), bbox(b)]


def mask_for(size: tuple[int, int], box: tuple, soft: int = 12) -> Image.Image:
    """White where one person is repainted, black elsewhere (soft edge)."""
    from PIL import ImageFilter
    m = Image.new("L", size, 0)
    ImageDraw.Draw(m).rectangle(tuple(int(v) for v in box), fill=255)
    return m.filter(ImageFilter.GaussianBlur(soft)).convert("RGB")
