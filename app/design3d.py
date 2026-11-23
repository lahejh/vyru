"""3D design: from your words (and confirmed sizes) to a parts spec, built in
SketchUp through the Vyru add-on when it is connected, or in Blender otherwise.

The parts spec is the single truth: parts with a shape, a size in millimetres, a
position (their lowest, left, front corner), an optional rotation and a
material. Gemma drafts it; Vyru checks it against the sizes you confirmed
(the overall size always wins) before anything is built. An edit ("make the
handle 5 mm thicker") changes only the part asked for, keeps the old spec for
Undo, and is rebuilt and rendered before and after.
"""
from __future__ import annotations

import copy
import json
import re

from .engine.watchdog import PlainError

SHAPES = ("box", "cylinder", "sphere", "cone", "turned", "ring", "handle", "arch")
BARS = ("ring", "handle", "arch")   # a round bar bent along a curve
SPEC_SCHEMA = {"type": "object", "properties": {
    "kind": {"type": "string"},
    "parts": {"type": "array", "items": {"type": "object", "properties": {
        "name": {"type": "string"}, "shape": {"type": "string", "enum": list(SHAPES)},
        "size_mm": {"type": "array", "items": {"type": "number"}},
        "position_mm": {"type": "array", "items": {"type": "number"}},
        "rotation_deg": {"type": "array", "items": {"type": "number"}},
        "material": {"type": "string"}, "group": {"type": "string"}, "round_mm": {"type": "number"},
        "top_mm": {"type": "number"}, "bar_mm": {"type": "number"}, "wall_mm": {"type": "number"},
        "profile_mm": {"type": "array", "items": {"type": "array", "items": {"type": "number"}}}},
        "required": ["name", "shape", "size_mm", "position_mm"]}},
    "materials": {"type": "array", "items": {"type": "object", "properties": {
        "name": {"type": "string"}, "color": {"type": "array", "items": {"type": "number"}},
        "finish": {"type": "string"}, "metal": {"type": "boolean"}}, "required": ["name", "color"]}}},
    "required": ["kind", "parts"]}

EDIT_SCHEMA = {"type": "object", "properties": {
    "part": {"type": "string"}, "change": {"type": "string", "enum": ["size", "move", "material", "rotate", "remove", "add"]},
    "size_mm": {"type": "array", "items": {"type": "number"}}, "position_mm": {"type": "array", "items": {"type": "number"}},
    "rotation_deg": {"type": "array", "items": {"type": "number"}}, "material": {"type": "string"},
    "new_part": {"type": "object"}}, "required": ["part", "change"]}


def to_mm(value) -> float:
    """'75 cm' -> 750.0 (sizes reach here confirmed with their unit)."""
    from .clients.sketchup import UNIT_MM
    m = re.match(r"\s*([\d.,]+)\s*(mm|cm|m|in|ft)?\s*$", str(value))
    if not m:
        raise PlainError(f"'{value}' isn't a size Vyru can read.", "bad_size")
    return round(float(m.group(1).replace(",", ".")) * UNIT_MM[m.group(2) or "mm"], 3)


def overall(spec: dict) -> list[float]:
    xs = [p["position_mm"][0] + p["size_mm"][0] for p in spec["parts"]] + [p["position_mm"][0] for p in spec["parts"]]
    ys = [p["position_mm"][1] + p["size_mm"][1] for p in spec["parts"]] + [p["position_mm"][1] for p in spec["parts"]]
    zs = [p["position_mm"][2] + p["size_mm"][2] for p in spec["parts"]] + [p["position_mm"][2] for p in spec["parts"]]
    return [round(max(xs) - min(xs), 1), round(max(ys) - min(ys), 1), round(max(zs) - min(zs), 1)]


def clean_spec(raw: dict, sizes_mm: dict | None) -> dict:
    """Keep only usable parts, make names unique, move the object to the origin and scale it so its overall
    size is exactly what you confirmed (Gemma's numbers never override yours)."""
    parts, seen = [], set()
    for p in raw.get("parts") or []:
        try:
            size = [abs(float(v)) for v in p["size_mm"]][:3]
            pos = [float(v) for v in (p.get("position_mm") or [0, 0, 0])][:3]
        except (KeyError, TypeError, ValueError):
            continue
        if len(size) < 3 or min(size) <= 0 or len(pos) < 3:
            continue
        name = re.sub(r"\s+", " ", str(p.get("name") or "part").replace("_", " ")).strip()[:60] or "part"
        base, k = name, 2
        while name.lower() in seen:
            name, k = f"{base} {k}", k + 1
        seen.add(name.lower())
        part = {"name": name, "shape": p.get("shape") if p.get("shape") in SHAPES else "box", "size_mm": size,
                "position_mm": pos, "material": str(p.get("material") or "default")[:40]}
        if p.get("rotation_deg"):
            part["rotation_deg"] = [float(v) for v in p["rotation_deg"]][:3]
        if p.get("group"):
            part["group"] = str(p["group"])[:40]
        if p.get("round_mm"):
            part["round_mm"] = max(0.0, min(float(p["round_mm"]), min(size) / 2))
        if part["shape"] == "cone" and isinstance(p.get("top_mm"), (int, float)):
            part["top_mm"] = round(max(0.0, min(float(p["top_mm"]), min(size[0], size[1]))), 2)
        if part["shape"] == "turned":
            prof = _profile(p.get("profile_mm")) if p.get("profile_mm") else p.get("profile")
            if not prof:
                part["shape"] = "cylinder"   # no usable profile: a plain round part of the same size
            else:
                part["profile"] = prof
                if p.get("wall_mm"):
                    part["wall_mm"] = round(max(0.0, min(float(p["wall_mm"]), min(size[0], size[2]) / 4)), 2)
        if part["shape"] in BARS:
            bar = float(p.get("bar_mm") or size[1])
            # a bent bar is thin next to its loop (a real check: a 65 mm bar on an 18 cm towel ring)
            share = 3 if part["shape"] == "handle" else 6
            part["bar_mm"] = round(max(1.0, min(bar, min(size[0], size[2]) / share)), 2)
            part["size_mm"][1] = max(part["size_mm"][1], part["bar_mm"])
        if part["shape"] in ("cylinder", "cone", "sphere", "turned") and abs(size[0] - size[1]) <= 0.02 * max(size[0], size[1]):
            part["round"] = True   # round as Gemma drew it: kept round (see problems)
        parts.append(part)
    if not parts:
        raise PlainError("Gemma couldn't turn that into parts. Describe the design a little more.", "no_parts")
    mats = []
    for m in raw.get("materials") or []:
        if isinstance(m, dict) and m.get("name"):
            col = [max(0.0, min(float(c), 1.0)) for c in (m.get("color") or [0.8, 0.8, 0.8])][:3]
            mats.append({"name": str(m["name"])[:40], "color": col + [0.8] * (3 - len(col)),
                         "finish": m.get("finish") if m.get("finish") in ("matte", "satin", "honed", "polished") else "satin",
                         "metal": bool(m.get("metal"))})
    spec = {"kind": str(raw.get("kind") or "design")[:60], "parts": parts, "materials": mats}
    _square_turns(parts)
    mins = [min(p["position_mm"][i] for p in parts) for i in range(3)]
    for p in parts:
        p["position_mm"] = [round(p["position_mm"][i] - mins[i], 2) for i in range(3)]
    if sizes_mm:
        target = [sizes_mm.get("width"), sizes_mm.get("depth"), sizes_mm.get("height")]
        now = overall(spec)
        for i, t in enumerate(target):
            if t and now[i] and abs(now[i] - t) > 0.05:
                f = t / now[i]
                for p in parts:
                    p["size_mm"][i] = round(p["size_mm"][i] * f, 2)
                    p["position_mm"][i] = round(p["position_mm"][i] * f, 2)
        _keep_round(spec)
    return spec


def _profile(raw) -> list[list[float]] | None:
    """[[width, height], ...] in mm -> the same shape as fractions of the widest width and the full height,
    bottom to top (so scaling the part to your sizes scales its curve too)."""
    try:
        pts = sorted(((abs(float(w)), float(h)) for w, h in raw), key=lambda t: t[1])
    except (TypeError, ValueError):
        return None
    pts = [t for t in pts if t[1] >= 0]
    if len(pts) < 2:
        return None
    wmax, h0, h1 = max(w for w, _ in pts), pts[0][1], pts[-1][1]
    if wmax <= 0 or h1 - h0 <= 0:
        return None
    return [[round(w / wmax, 4), round((h - h0) / (h1 - h0), 4)] for w, h in pts]


def _smooth(profile: list[list[float]], n: int = 33) -> list[list[float]]:
    """A smooth outline through the given widths (monotone cubic: no bulges the points don't ask for), so a
    vase is curved, not a stack of cones; a corner given twice at one height stays a corner."""
    zs = [z for _, z in profile]
    if len(profile) < 3 or len(set(zs)) != len(zs):
        return profile
    import numpy as np
    z = np.array(zs, float)
    f = np.array([w for w, _ in profile], float)
    hk = np.diff(z)
    dk = np.diff(f) / hk
    m = np.zeros_like(f)
    m[0], m[-1] = dk[0], dk[-1]
    for k in range(1, len(f) - 1):
        if dk[k - 1] * dk[k] > 0:
            w1, w2 = 2 * hk[k] + hk[k - 1], hk[k] + 2 * hk[k - 1]
            m[k] = (w1 + w2) / (w1 / dk[k - 1] + w2 / dk[k])
    out = []
    for t in np.linspace(z[0], z[-1], n):
        k = min(int(np.searchsorted(z, t, side="right") - 1), len(z) - 2)
        s_ = (t - z[k]) / hk[k]
        h00, h10, h01, h11 = 2 * s_**3 - 3 * s_**2 + 1, s_**3 - 2 * s_**2 + s_, -2 * s_**3 + 3 * s_**2, s_**3 - s_**2
        out.append([float(h00 * f[k] + h10 * hk[k] * m[k] + h01 * f[k + 1] + h11 * hk[k] * m[k + 1]), float(t)])
    return out


def geometry(part: dict) -> dict:
    """What the builders (Blender and the SketchUp add-on) draw for a curved part, in mm inside the part's box
    (0..width, 0..depth, 0..height): a turned part's outline from its axis (r, z), a bent bar's path and radius."""
    import math
    w, d, h = (float(v) for v in part["size_mm"])
    shape = part["shape"]
    if shape == "turned":
        r_max = min(w, d) / 2
        outer = [[f * r_max, z * h] for f, z in _smooth(part.get("profile") or [[1, 0], [1, 1]])]
        wall = float(part.get("wall_mm") or 0)
        if wall <= 0:
            poly = [[0.0, 0.0]] + outer + [[0.0, h]]
        else:   # hollow: up the outside, over the rim, down the inside to a floor one wall thick
            inner = [[max(r - wall, 0.0), max(z, wall)] for r, z in outer][::-1]
            inner = [pt for pt in inner if pt[1] >= wall]
            poly = [[0.0, 0.0]] + outer + inner + [[0.0, wall]]
        clean = []
        for pt in poly:
            pt = [round(pt[0], 3), round(pt[1], 3)]
            if not clean or pt != clean[-1]:
                clean.append(pt)
        return {"profile_local_mm": clean, "axis_mm": [w / 2, d / 2]}
    if shape in BARS:
        r = float(part.get("bar_mm") or d) / 2
        n = 48
        if shape == "ring":
            pts = [[w / 2 + (w / 2 - r) * math.cos(2 * math.pi * k / n), d / 2, h / 2 + (h / 2 - r) * math.sin(2 * math.pi * k / n)]
                   for k in range(n)]
            closed = True
        elif shape == "arch":
            pts = [[w / 2 + (w / 2 - r) * math.cos(math.pi * (1 - k / n)), d / 2, (h - r) * math.sin(math.pi * (1 - k / n))]
                   for k in range(n + 1)]
            closed = False
        else:   # handle: leaves x = 0 at the top, reaches out to x = width, comes back at the bottom
            pts = [[(w - r) * math.cos(math.pi / 2 - math.pi * k / n), d / 2,
                    h / 2 + (h / 2 - r) * math.sin(math.pi / 2 - math.pi * k / n)] for k in range(n + 1)]
            closed = False
        return {"path_local_mm": [[round(v, 3) for v in pt] for pt in pts], "bar_r_mm": round(r, 3), "closed": closed}
    return {}


def for_builders(spec: dict) -> dict:
    """The spec as the builders get it: curved parts carry their drawn outline or path."""
    from .layout3d import lying
    out = copy.deepcopy(spec)
    out["parts"] = [lying(p) for p in out["parts"]]   # round parts lying down are drawn upright, turned a quarter
    for p in out["parts"]:
        p.update(geometry(p))
    return out


def _keep_round(spec: dict) -> None:
    """Scaling to your overall size can squeeze a round part oval. It is made round again (around its
    centre) when that doesn't change the overall size; when the part itself sets the overall size (a real
    check: a mug's body), it is left and reported, so Gemma can lay the parts out again."""
    target = overall(spec)
    for p in spec["parts"]:
        p.pop("squeezed", None)
        x, y = p["size_mm"][0], p["size_mm"][1]
        if not p.get("round") or abs(x - y) <= 0.02 * max(x, y):
            continue
        before = (list(p["size_mm"]), list(p["position_mm"]))
        d = min(x, y)
        p["position_mm"][0] = round(p["position_mm"][0] + (x - d) / 2, 2)
        p["position_mm"][1] = round(p["position_mm"][1] + (y - d) / 2, 2)
        p["size_mm"][0] = p["size_mm"][1] = d
        if any(abs(a - b) > 0.5 for a, b in zip(overall(spec), target)):
            p["size_mm"], p["position_mm"] = before
            if abs(x - y) > 0.1 * max(x, y):
                p["squeezed"] = True


def _quarter_turns(rot) -> list[int] | None:
    """[x, y, z] turns in quarters when every angle is a multiple of 90 degrees, else None."""
    out = []
    for r in (list(rot or []) + [0, 0, 0])[:3]:
        q = float(r) / 90.0
        if abs(q - round(q)) > 0.01:
            return None
        out.append(int(round(q)) % 4)
    return out


def _turned_size(size: list[float], turns: list[int]) -> list[float]:
    s = list(size)
    for axis, n in enumerate(turns):
        if n % 2:   # a quarter turn about one axis swaps the other two
            a, b = [i for i in range(3) if i != axis]
            s[a], s[b] = s[b], s[a]
    return s


def _square_turns(parts: list[dict], tol: float = 2.0) -> None:
    """A box turned by quarter turns is just a box with its sides swapped. Gemma gives sizes as the part
    stands, but sometimes adds a turn as well (a real check: a bookshelf's back panel turned 90 degrees stuck
    out of both sides). The turn is dropped when the box fits the rest of the object without it, or baked into
    the size when only the turned box fits."""
    for p in parts:
        turns = _quarter_turns(p.get("rotation_deg")) if p["shape"] == "box" and p.get("rotation_deg") else None
        if turns is None:
            continue
        others = [q for q in parts if q is not p]
        turned = _turned_size(p["size_mm"], turns)
        if not others or turned == p["size_mm"]:
            p.pop("rotation_deg", None)
            continue
        lo = [min(q["position_mm"][i] for q in others) for i in range(3)]
        hi = [max(q["position_mm"][i] + q["size_mm"][i] for q in others) for i in range(3)]
        centre = [p["position_mm"][i] + p["size_mm"][i] / 2 for i in range(3)]

        def fits(size):
            return all(centre[i] - size[i] / 2 >= lo[i] - tol and centre[i] + size[i] / 2 <= hi[i] + tol for i in range(3))
        if fits(p["size_mm"]):
            p.pop("rotation_deg", None)
        elif fits(turned):
            p["position_mm"] = [round(centre[i] - turned[i] / 2, 2) for i in range(3)]
            p["size_mm"] = [round(v, 2) for v in turned]
            p.pop("rotation_deg", None)


def _inside_solid(p: dict, pts, tol: float):
    """Which points (n x 3, mm) are inside the part's own shape grown by tol (round parts are round, a cone
    narrows to its top). Turned round parts are judged by their box."""
    import numpy as np
    lo, hi = _box(p)
    lo, hi = np.array(lo), np.array(hi)
    shape = p["shape"] if not p.get("axis") and (not p.get("rotation_deg") or not any(float(r) for r in p["rotation_deg"])) else "box"
    inz = (pts[:, 2] >= lo[2] - tol) & (pts[:, 2] <= hi[2] + tol)
    if shape == "box":
        return np.all((pts >= lo - tol) & (pts <= hi + tol), axis=1)
    c = (lo + hi) / 2
    r = (hi - lo) / 2
    if shape in BARS:   # near the bar's path
        g = geometry(p)
        path = np.array(g["path_local_mm"]) + lo
        dist = np.sqrt(((pts[:, None, :] - path[None, :, :]) ** 2).sum(axis=2)).min(axis=1)
        return dist <= g["bar_r_mm"] + tol + 0.5 * max(1.0, float(np.linalg.norm(path[1] - path[0])))
    if shape == "turned":   # inside the outline at that height
        prof = p.get("profile") or [[1, 0], [1, 1]]
        t = np.clip((pts[:, 2] - lo[2]) / max(hi[2] - lo[2], 1e-6), 0, 1)
        f = np.interp(t, [z for _, z in prof], [w for w, _ in prof])
        rr = min(r[0], r[1]) * f + tol
        return inz & ((pts[:, 0] - c[0]) ** 2 + (pts[:, 1] - c[1]) ** 2 <= rr ** 2)
    if shape == "sphere":
        return (((pts - c) / (r + tol)) ** 2).sum(axis=1) <= 1.0
    scale = np.ones(len(pts))
    if shape == "cone":
        t = np.clip((pts[:, 2] - lo[2]) / max(hi[2] - lo[2], 1e-6), 0, 1)
        top = float(p.get("top_mm") or 0) / max(float(p["size_mm"][0]), 1e-6)
        scale = 1 - t * (1 - top)
    rx, ry = r[0] * scale + tol, r[1] * scale + tol
    return inz & (((pts[:, 0] - c[0]) / rx) ** 2 + ((pts[:, 1] - c[1]) / ry) ** 2 <= 1.0)


def _points(p: dict, n: int = 11):
    import numpy as np
    n = n if p["shape"] in ("box", "cylinder", "sphere", "cone") or p.get("axis") else 17   # thin bent bars need a finer grid
    lo, hi = _box(p)
    axes = [np.linspace(lo[i], hi[i], n) for i in range(3)]
    grid = np.stack(np.meshgrid(*axes, indexing="ij"), axis=-1).reshape(-1, 3)
    return grid[_inside_solid(p, grid, 0.01)]


def touches(a: dict, b: dict, tol: float = 2.0) -> bool:
    """Do two parts touch, by their real shapes (a handle beside the round body of a mug can be inside the
    body's box but still hang in the air)?"""
    if _gap(a, b) > tol:
        return False
    if a["shape"] == "box" and b["shape"] == "box":
        return True
    pa, pb = _points(a), _points(b)
    return bool(len(pa) and _inside_solid(b, pa, tol).any()) or bool(len(pb) and _inside_solid(a, pb, tol).any())


def _box(p: dict) -> tuple[list[float], list[float]]:
    lo = [float(v) for v in p["position_mm"]]
    return lo, [lo[i] + float(p["size_mm"][i]) for i in range(3)]


def _gap(a: dict, b: dict) -> float:
    """How far apart two parts are (0 when they touch or overlap), by their boxes."""
    (al, ah), (bl, bh) = _box(a), _box(b)
    return max(max(bl[i] - ah[i], al[i] - bh[i], 0.0) for i in range(3))


def _inside(a: dict, b: dict, tol: float = 1.0) -> bool:
    (al, ah), (bl, bh) = _box(a), _box(b)
    return all(al[i] >= bl[i] - tol and ah[i] <= bh[i] + tol for i in range(3))


def _volume(p: dict) -> float:
    return p["size_mm"][0] * p["size_mm"][1] * p["size_mm"][2]


def _shared(a: dict, b: dict) -> float:
    (al, ah), (bl, bh) = _box(a), _box(b)
    v = 1.0
    for i in range(3):
        v *= max(0.0, min(ah[i], bh[i]) - max(al[i], bl[i]))
    return v


def _solid_share(a: dict, b: dict) -> float:
    """How much of either part lies inside the other, by their real shapes (a mug's C handle has its ends set
    into the cup, but its box overlaps the cup by far more)."""
    best = 0.0
    for x, y in ((a, b), (b, a)):
        pts = _points(x)
        if len(pts):
            best = max(best, float(_inside_solid(y, pts, 0.0).mean()))
    return best


def _floating(parts: list[dict], tol: float) -> list[dict]:
    """Parts not connected to the floor through parts that touch each other."""
    held = [p for p in parts if p["position_mm"][2] <= tol]
    todo = list(held)
    while todo:
        cur = todo.pop()
        for q in parts:
            if q not in held and touches(cur, q, tol):
                held.append(q)
                todo.append(q)
    return [p for p in parts if p not in held]


ROUND = ("cylinder", "turned", "sphere", "cone")


def _handle_host(p: dict, parts: list[dict], tol: float):
    """The round part a C handle is fixed to (a mug's cup), if any."""
    if p["shape"] != "handle":
        return None
    hosts = [q for q in parts if q is not p and q["shape"] in ROUND and _gap(q, p) <= tol]
    return max(hosts, key=_volume) if hosts else None


def _off_centre(p: dict, host: dict) -> float:
    """How far a handle sits from the middle of its round part, front to back (mm)."""
    return (p["position_mm"][1] + p["size_mm"][1] / 2) - (host["position_mm"][1] + host["size_mm"][1] / 2)


def problems(spec: dict, tol: float = 2.0, what: str = "") -> list[str]:
    """What a person would notice at once, measured on the parts themselves (no word lists; whether the design
    matches the words is Gemma's look at the render): parts floating in the air, small parts hidden inside others,
    two parts filling the same space, a round part squeezed oval, a handle off the middle of its cup."""
    parts, out, hidden = spec["parts"], [], set()
    for p in parts:
        host = _handle_host(p, parts, tol)
        if host and abs(_off_centre(p, host)) > 0.15 * host["size_mm"][1]:
            out.append(f"'{p['name']}' sits {'in front of' if _off_centre(p, host) < 0 else 'behind'} the middle of "
                       f"'{host['name']}'")
    for p in _floating(parts, tol):
        below = [q["position_mm"][2] + q["size_mm"][2] for q in parts if q is not p and
                 q["position_mm"][2] + q["size_mm"][2] <= p["position_mm"][2] + tol]
        beside = [q for q in parts if q is not p and _gap(q, p) <= tol]
        if beside:
            near = min(beside, key=lambda q: _gap(q, p))
            out.append(f"'{p['name']}' doesn't touch the rest of the object (it hangs beside '{near['name']}')")
        else:
            out.append(f"'{p['name']}' floats {p['position_mm'][2] - max(below, default=0):g} mm above what is below it")
    for p in parts:
        if p.get("squeezed"):
            out.append(f"'{p['name']}' is round but the overall size squeezed it to {p['size_mm'][0]:g} × {p['size_mm'][1]:g} mm")
    for p in parts:
        hosts = [q for q in parts if q is not p and _volume(q) > _volume(p) * 1.5 and _inside(p, q)]
        if hosts and not any(q["shape"] == "turned" and q.get("wall_mm") for q in hosts):   # (inside a hollow cup is fine)
            host = min(hosts, key=lambda q: (round(_volume(q)), q["position_mm"][1]))
            hidden.add(id(p))
            out.append(f"'{p['name']}' is hidden inside '{host['name']}'")
    for i, a in enumerate(parts):
        for b in parts[i + 1:]:
            if id(a) in hidden or id(b) in hidden:
                continue
            curved = any(x["shape"] in BARS + ("turned",) for x in (a, b))
            if (_solid_share(a, b) > 0.5) if curved else (_shared(a, b) > 0.5 * min(_volume(a), _volume(b))):
                out.append(f"'{a['name']}' and '{b['name']}' fill the same space")
    return out


def parts_like(spec: dict, instruction: str, edit: dict) -> list[str]:
    """The parts a plural names ("the legs", "all the knobs"): every part whose name has that word."""
    words = re.sub(r"[^a-z ]+", " ", instruction.lower()).split()
    out = []
    for w in words:
        if len(w) > 3 and w.endswith("s") and w not in _NOT_PART_WORDS:
            one = w[:-1]
            hits = [p["name"] for p in spec["parts"] if one in re.sub(r"[^a-z ]+", " ", p["name"].lower()).split()]
            if len(hits) > 1:
                out = hits
                break
    return out


def apply_edit(spec: dict, edit: dict) -> tuple[dict, str]:
    """One change to one part (or, for a material, 'all': the whole design). Returns (new spec, what changed)."""
    new = copy.deepcopy(spec)
    if edit.get("change") == "material" and str(edit.get("part", "")).lower() in ("all", "it", "everything"):
        name = str(edit.get("material") or "").strip()[:40]
        if not name:
            raise PlainError("Say which material.", "bad_edit")
        for p in new["parts"]:
            p["material"] = name
        if name not in {m["name"] for m in new.get("materials", [])}:
            new.setdefault("materials", []).append({"name": name, "color": [0.8, 0.8, 0.8], "finish": "satin"})
        return new, f"The whole design is now {name}."
    names = {p["name"].lower(): p for p in new["parts"]}
    target = names.get(str(edit.get("part", "")).lower())
    if target is None:   # a close name: "handle" for "door handle"
        hits = [p for n, p in names.items() if str(edit.get("part", "")).lower() in n]
        target = hits[0] if len(hits) == 1 else None
    change = edit.get("change")
    if change == "add":
        p = edit.get("new_part") or {}
        added = clean_spec({"parts": [p]}, None)["parts"][0]
        added["position_mm"] = [float(v) for v in (p.get("position_mm") or [0, 0, 0])][:3]
        new["parts"].append(added)
        return new, f"Added {added['name']}."
    if target is None:
        raise PlainError(f"There's no part called '{edit.get('part')}'. Parts: "
                         + ", ".join(p["name"] for p in spec["parts"]), "no_part")
    if change == "size":
        size = [abs(float(v)) for v in (edit.get("size_mm") or [])][:3]
        if len(size) == 1 and target["shape"] == "sphere":
            size = size * 3
        elif len(size) == 2 and target["shape"] in ("cylinder", "cone"):
            size = [size[0], size[0], size[1]]
        if len(size) != 3 or min(size) <= 0:
            raise PlainError("That size can't be used.", "bad_size")
        old = target["size_mm"]
        # grow around the part's centre, so a thicker handle stays where it was
        target["position_mm"] = [round(target["position_mm"][i] - (size[i] - old[i]) / 2, 2) for i in range(3)]
        target["size_mm"] = size
        return new, f"{target['name']}: {' × '.join(f'{v:g}' for v in old)} mm → {' × '.join(f'{v:g}' for v in size)} mm."
    if change == "move":
        target["position_mm"] = [float(v) for v in edit.get("position_mm") or target["position_mm"]][:3]
        return new, f"Moved {target['name']}."
    if change == "rotate":
        target["rotation_deg"] = [float(v) for v in edit.get("rotation_deg") or [0, 0, 0]][:3]
        return new, f"Turned {target['name']}."
    if change == "material":
        target["material"] = str(edit.get("material") or target["material"])[:40]
        if target["material"] not in {m["name"] for m in new.get("materials", [])}:
            new.setdefault("materials", []).append({"name": target["material"], "color": [0.8, 0.8, 0.8], "finish": "satin"})
        return new, f"{target['name']} is now {target['material']}."
    if change == "remove":
        new["parts"] = [p for p in new["parts"] if p is not target]
        return new, f"Removed {target['name']}."
    raise PlainError("Vyru couldn't tell what to change.", "bad_edit")


_GROW = {"wider": (0, 1), "narrower": (0, -1), "deeper": (1, 1), "shallower": (1, -1), "taller": (2, 1),
         "higher": (2, 1), "shorter": (2, -1), "lower": (2, -1), "thicker": (None, 1), "thinner": (None, -1),
         "longer": ("long", 1), "bigger": ("all", 1), "larger": ("all", 1), "smaller": ("all", -1)}


def find_part(spec: dict, words: str) -> dict | None:
    """The part an instruction names: its whole name, else the one part whose name words all appear."""
    text = " " + re.sub(r"[^a-z0-9 ]+", " ", words.lower()) + " "
    hits = [p for p in spec["parts"] if f" {p['name'].lower()} " in text]
    if not hits:
        hits = [p for p in spec["parts"]
                if all(f" {w} " in text for w in re.sub(r"[^a-z0-9 ]+", " ", p["name"].lower()).split())]
    if not hits:   # "the knob" for a part named "knob 2": its base name, if only one part has it
        def base(name):
            return " ".join(re.sub(r"[^a-z0-9 ]+", " ", re.sub(r"\s+\d+$", "", name.lower())).split())
        hits = [p for p in spec["parts"] if base(p["name"]) and " " + base(p["name"]) + " " in text]
    if not hits:   # "the top" for "top panel", "the body" for "mug body": a word only one part's name has
        said = [w for w in text.split() if w not in _NOT_PART_WORDS and not w.isdigit()]
        for w in said:
            owners = [p for p in spec["parts"] if w in re.sub(r"[^a-z0-9 ]+", " ", p["name"].lower()).split()]
            if len(owners) == 1:
                hits = owners
                break
    longest = max((len(p["name"]) for p in hits), default=0)
    hits = [p for p in hits if len(p["name"]) == longest]
    return hits[0] if len(hits) == 1 else None


_NOT_PART_WORDS = {"make", "the", "a", "an", "it", "its", "by", "to", "and", "of", "mm", "cm", "m", "in", "more", "bit",
                   "little", "please", "part", "panel", "piece", "thicker", "thinner", "taller", "shorter", "higher",
                   "lower", "wider", "narrower", "deeper", "shallower", "longer", "bigger", "smaller", "move", "turn"}


def quick_edit(spec: dict, instruction: str, part_name: str | None = None) -> dict | None:
    """'make the knob 10 mm wider', 'the top 2 cm thicker': worked out exactly, without asking Gemma.
    Round parts grow evenly (a wider knob stays round). part_name: the part Gemma named, when the words
    alone don't say which part."""
    m = re.search(r"(\d+(?:[.,]\d+)?)\s*(mm|cm|m|in)\b\s*(" + "|".join(_GROW) + r")\b", instruction.lower())
    part = (find_part(spec, instruction) or (find_part(spec, part_name) if part_name else None)) if m else None
    if not m or part is None:
        return None
    from .clients.sketchup import UNIT_MM
    delta = float(m.group(1).replace(",", ".")) * UNIT_MM[m.group(2)] * _GROW[m.group(3)][1]
    axis = _GROW[m.group(3)][0]
    size = list(part["size_mm"])
    if axis == "all" or part["shape"] == "sphere":
        axes = [0, 1, 2]
    elif part["shape"] in ("cylinder", "cone") and axis in (0, 1):
        axes = [0, 1]
    elif axis is None:   # thicker: a rod or handle grows both thin sides, a board or disc only its thinnest
        order = sorted(range(3), key=lambda i: size[i])
        rod = abs(size[order[0]] - size[order[1]]) <= 0.05 * max(size[order[1]], 1e-6)
        axes = order[:2] if rod else order[:1]
    elif axis == "long":
        axes = [size.index(max(size))]
    else:
        axes = [axis]
    for i in axes:
        size[i] = round(size[i] + delta, 2)
    if min(size) <= 0:
        raise PlainError(f"{part['name']} would have no size left. Try a smaller change.", "bad_size")
    return {"part": part["name"], "change": "size", "size_mm": size}


def edit_messages(spec: dict, instruction: str) -> list[dict]:
    return [
        {"role": "system", "content": (
            "You change one part of a 3D design. Given the parts (sizes in mm: width, depth, height; positions of "
            "their lowest left front corner) and an instruction, answer which part changes and how (part 'all' for the whole "
            "design, for example 'make it oak'): change is size "
            "(give the part's full new size_mm), move (new position_mm), rotate, material (a material name), "
            "remove, or add (new_part with name, shape, size_mm, position_mm, material). Change nothing else. "
            "'5 mm thicker' adds 5 mm to the part's smallest side. Answer in JSON only.")},
        {"role": "user", "content": json.dumps({"parts": [{k: p[k] for k in ("name", "shape", "size_mm", "position_mm",
                                                                              "material")} for p in spec["parts"]],
                                                "instruction": instruction})},
    ]


def parts_table(spec: dict) -> list[dict]:
    return [{"name": p["name"], "shape": p["shape"], "size_mm": p["size_mm"], "material": p["material"],
             "group": p.get("group", "")} for p in spec["parts"]]
