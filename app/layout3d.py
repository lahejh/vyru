"""3D layout (the 3D review, 23 Nov 2026): Gemma names the parts and how they sit together ("the handle beside the
cup, on its right, halfway up"; "the ring hanging from the wall plate"); Vyru works out every position exactly from
those relations and the parts' sizes, so nothing floats, hides inside another part or ends up on the wrong side.
Round parts can lie down (a towel bar, a rolling pin). The overall size you confirmed always wins: the parts are
scaled and laid out again until it fits.

Gemma then looks at the render and answers plain yes/no questions it wrote from your words ("Is the lip a thin edge
at the top of the vase?"); a "no" goes back to Gemma as the thing to fix.
"""
from __future__ import annotations

import copy
import json

from . import design3d as d3

RELATIONS = ("on_floor", "on_wall", "on_top_of", "under", "beside", "in_front_of", "behind", "inside", "through",
             "hanging_from", "around")
SIDES = ("left", "right", "front", "back", "middle")
CORNERS = ("none", "front-left", "front-right", "back-left", "back-right")
AXES = ("up", "left-right", "front-back")

LAYOUT_SCHEMA = {"type": "object", "properties": {
    "kind": {"type": "string"},
    "parts": {"type": "array", "items": {"type": "object", "properties": {
        "name": {"type": "string"}, "shape": {"type": "string", "enum": list(d3.SHAPES)},
        "size_mm": {"type": "array", "items": {"type": "number"}},
        "axis": {"type": "string", "enum": list(AXES)},
        "material": {"type": "string"}, "group": {"type": "string"}, "round_mm": {"type": "number"},
        "top_mm": {"type": "number"}, "bar_mm": {"type": "number"}, "wall_mm": {"type": "number"},
        "profile_mm": {"type": "array", "items": {"type": "array", "items": {"type": "number"}}}},
        "required": ["name", "shape", "size_mm"]}},
    "relations": {"type": "array", "items": {"type": "object", "properties": {
        "part": {"type": "string"}, "rel": {"type": "string", "enum": list(RELATIONS)}, "to": {"type": "string"},
        "side": {"type": "string", "enum": list(SIDES)}, "corner": {"type": "string", "enum": list(CORNERS)},
        "height": {"type": "number"}, "inset_mm": {"type": "number"}}, "required": ["part", "rel"]}},
    "materials": {"type": "array", "items": {"type": "object", "properties": {
        "name": {"type": "string"}, "color": {"type": "array", "items": {"type": "number"}},
        "finish": {"type": "string"}, "metal": {"type": "boolean"}}, "required": ["name", "color"]}},
    "fixed": {"type": "string"}},
    "required": ["kind", "parts", "relations"]}

EXAMPLES = [
    {"design": "a mug with a handle on the right, 12 x 9 x 10 cm",
     "answer": {"kind": "mug", "parts": [
         {"name": "cup", "shape": "turned", "size_mm": [85, 85, 100], "profile_mm": [[78, 0], [82, 50], [85, 100]],
          "wall_mm": 4, "material": "white glaze"},
         {"name": "handle", "shape": "handle", "size_mm": [32, 10, 62], "bar_mm": 10, "material": "white glaze"}],
         "relations": [{"part": "cup", "rel": "on_floor"},
                       {"part": "handle", "rel": "beside", "to": "cup", "side": "right", "height": 0.55}],
         "materials": [{"name": "white glaze", "color": [0.93, 0.93, 0.9], "finish": "polished"}]}},
    {"design": "a towel ring for a bathroom wall, 18 x 6 x 22 cm",
     "answer": {"kind": "towel ring", "parts": [
         {"name": "wall plate", "shape": "box", "size_mm": [60, 8, 60], "material": "chrome", "round_mm": 3},
         {"name": "arm", "shape": "cylinder", "axis": "front-back", "size_mm": [16, 40, 16], "material": "chrome"},
         {"name": "ring", "shape": "ring", "size_mm": [180, 8, 160], "bar_mm": 8, "material": "chrome"}],
         "relations": [{"part": "wall plate", "rel": "on_wall"},
                       {"part": "arm", "rel": "in_front_of", "to": "wall plate"},
                       {"part": "ring", "rel": "hanging_from", "to": "arm"}],
         "materials": [{"name": "chrome", "color": [0.8, 0.8, 0.82], "finish": "polished", "metal": True}]}},
    {"design": "a side table with four legs and a shelf, 50 x 40 x 55 cm",
     "answer": {"kind": "side table", "parts": [
         {"name": "top", "shape": "box", "size_mm": [500, 400, 20], "material": "oak"},
         {"name": "front left leg", "shape": "box", "size_mm": [35, 35, 530], "material": "oak"},
         {"name": "front right leg", "shape": "box", "size_mm": [35, 35, 530], "material": "oak"},
         {"name": "back left leg", "shape": "box", "size_mm": [35, 35, 530], "material": "oak"},
         {"name": "back right leg", "shape": "box", "size_mm": [35, 35, 530], "material": "oak"},
         {"name": "shelf", "shape": "box", "size_mm": [430, 330, 18], "material": "oak"}],
         "relations": [{"part": "front left leg", "rel": "on_floor"},
                       {"part": "top", "rel": "on_top_of", "to": "front left leg", "corner": "front-left", "inset_mm": -20},
                       {"part": "front right leg", "rel": "under", "to": "top", "corner": "front-right", "inset_mm": 20},
                       {"part": "back left leg", "rel": "under", "to": "top", "corner": "back-left", "inset_mm": 20},
                       {"part": "back right leg", "rel": "under", "to": "top", "corner": "back-right", "inset_mm": 20},
                       {"part": "shelf", "rel": "under", "to": "top", "height": 0.25}],
         "materials": [{"name": "oak", "color": [0.7, 0.52, 0.33], "finish": "satin"}]}},
]

SYSTEM = (
    "You describe physical objects as simple solid parts for a 3D program, in millimetres, and say how the parts sit "
    "together. Vyru works out every position from what you say, so give NO positions. Each part: a clear name, a shape "
    "(box, cylinder, sphere, cone, turned, ring, handle, arch), size_mm [width left-right, depth front-back, height] as "
    "the part stands, a material, and for parts that belong together a group. Round parts (cylinder, cone, turned) "
    "stand upright unless you give axis 'left-right' or 'front-back' (a towel bar, a rolling pin, a rod lying down); "
    "size_mm is still the size as it lies. 'turned' is a round solid turned on a lathe: give profile_mm, its width at "
    "heights from the bottom up [[width, height], ...]; a lip, rim, neck, foot or belly is part of that outline, not a "
    "separate part; give wall_mm for a hollow one. 'ring' is an upright loop of round bar, 'arch' an upside-down U "
    "standing on its ends, 'handle' a C open towards the part it is fixed to; for these give bar_mm. A cone narrows to "
    "top_mm. Relations, one per part: on_floor; on_wall (fixed to the wall behind it); on_top_of, under, inside, "
    "beside, in_front_of, behind, through, hanging_from, around another part ('to'). Say where: side (left, right, "
    "front, back, middle), corner (front-left, …) and height (0 = bottom of that part, 1 = its top, 0.5 halfway up), "
    "inset_mm to keep a leg in from the edge; 'under' with a height puts a part that far up from the floor (a low "
    "shelf between legs). Use as few parts as make the design recognisable. List each material once "
    "with an RGB colour (0..1) and a finish (matte, satin, honed, polished). Answer in JSON only.")


def messages(what: str, sizes: dict, notes: str = "", materials: list[str] | None = None, images: bool = False) -> list[dict]:
    msgs = [{"role": "system", "content": SYSTEM}]
    for ex in EXAMPLES:
        msgs.append({"role": "user", "content": json.dumps({"design": ex["design"]})})
        msgs.append({"role": "assistant", "content": json.dumps(ex["answer"])})
    msgs.append({"role": "user", "content": json.dumps({"design": what, "overall_size_mm": sizes, "notes": notes,
                                                        "materials_wanted": materials or [],
                                                        "picture": "attached" if images else None})})
    return msgs


def fix_messages(first: list[dict], raw: dict, found: list[str]) -> list[dict]:
    return first + [{"role": "assistant", "content": json.dumps(raw)},
                    {"role": "user", "content": "Vyru built it and found: " + "; ".join(found) + ". Fix only that "
                     "(change parts, shapes, outlines or relations), keep everything else, and answer with the whole "
                     "design in the same JSON, with 'fixed': one short plain sentence saying what you changed."}]


# ------------------------------------------------------------------ laying the parts out

def _parts(raw: dict) -> list[dict]:
    """Gemma's parts, cleaned like any spec (names unique, sizes usable), still without positions."""
    for p in raw.get("parts") or []:
        if isinstance(p, dict):
            p["position_mm"] = [0, 0, 0]
    spec = d3.clean_spec({"parts": raw.get("parts") or [], "materials": raw.get("materials") or []}, None)
    by_old = {}

    def usable(p):
        try:
            size = [abs(float(v)) for v in p["size_mm"]][:3]
        except (KeyError, TypeError, ValueError):
            return False
        return len(size) == 3 and min(size) > 0
    for old, new in zip([p for p in raw.get("parts") or [] if isinstance(p, dict) and usable(p)], spec["parts"]):
        by_old[str(old.get("name") or "").strip().lower()] = new
        axis = axis_of(new["shape"], new["size_mm"], old.get("axis"))
        if axis == "up" and old.get("axis") == "up":
            new.pop("axis", None)
        if axis in ("left-right", "front-back") and new["shape"] in ("cylinder", "cone", "turned"):
            new["axis"] = axis
            new.pop("round", None)
    spec["names"] = by_old
    return spec


def axis_of(shape, size, given=None) -> str:
    """Which way a round part's axis runs: as Gemma said, else from its sizes — the two equal sides are the circle,
    the third is the axis (a real check: a towel ring's round wall plate given as 60 × 15 × 60 was drawn upright and
    squashed)."""
    if given in AXES or shape not in ("cylinder", "cone", "turned"):
        return given if given in AXES else "up"
    try:
        x, y, z = (float(v) for v in size[:3])
    except (TypeError, ValueError):
        return "up"
    near = lambda a, b: abs(a - b) <= 0.08 * max(a, b, 1e-6)  # noqa: E731
    if not near(x, y) and near(x, z):
        return "front-back"
    if not near(x, y) and near(y, z):
        return "left-right"
    return "up"


def _find(spec: dict, name) -> dict | None:
    key = str(name or "").strip().lower()
    if not key:
        return None
    hit = spec["names"].get(key)
    if hit:
        return hit
    for p in spec["parts"]:
        if p["name"].lower() == key:
            return p
    close = [p for p in spec["parts"] if key in p["name"].lower() or p["name"].lower() in key]
    return close[0] if len(close) == 1 else None


def _radius_at(p: dict, z: float) -> float:
    """How far a round part's surface is from its axis at height z (mm, world): a turned part by its outline."""
    w = min(p["size_mm"][0], p["size_mm"][1]) / 2
    if p["shape"] == "turned" and p.get("profile"):
        t = (z - p["position_mm"][2]) / max(p["size_mm"][2], 1e-6)
        t = min(max(t, 0.0), 1.0)
        prof = d3._smooth(p["profile"])
        for (f0, z0), (f1, z1) in zip(prof, prof[1:]):
            if z0 <= t <= z1:
                k = 0 if z1 == z0 else (t - z0) / (z1 - z0)
                return w * (f0 + (f1 - f0) * k)
        return w * prof[-1][0]
    if p["shape"] == "cone":
        t = min(max((z - p["position_mm"][2]) / max(p["size_mm"][2], 1e-6), 0.0), 1.0)
        top = float(p.get("top_mm") or 0) / max(p["size_mm"][0], 1e-6)
        return w * (1 - t * (1 - top))
    return w


def _upright_round(p: dict) -> bool:
    return p["shape"] in ("cylinder", "cone", "turned", "sphere") and not p.get("axis")


def _face_the_host(child: dict, rel: dict) -> None:
    """A thin board placed in front of, behind or beside something faces it: its thin side goes toward the part it's
    fixed to (a real check: Gemma gave a drawer front as 420 × 320 × 13, lying flat). Measured on the sizes."""
    S = child["size_mm"]
    if child["shape"] != "box":
        return
    thin = S.index(min(S))
    rest = sorted(v for i, v in enumerate(S) if i != thin)
    if S[thin] > 0.25 * rest[0]:
        return
    r, side = rel["rel"], rel.get("side")
    want = 1 if r in ("in_front_of", "behind") or (r == "beside" and side in ("front", "back")) else 0 if r == "beside" else None
    if want is not None and want != thin:
        S[thin], S[want] = S[want], S[thin]


def _spread(spec: dict, rels: dict) -> None:
    """Several parts with the same relation to the same part and no corner or side given (four legs under a top)
    would all land in one spot: they are spread to the corners, or the sides, by how many there are."""
    groups = {}
    for p in spec["parts"]:
        rel = rels.get(id(p))
        if rel and rel.get("to") and rel["rel"] in ("under", "on_top_of", "inside", "beside", "in_front_of") \
                and (rel.get("corner") in (None, "none")) and (rel.get("side") in (None, "middle")):
            alike = tuple(round(v / 5) for v in sorted(p["size_mm"]))   # parts of one size (the legs, not the drawer)
            groups.setdefault((str(rel["to"]).lower(), rel["rel"], rel.get("height"), alike), []).append(p)
    for (_, how, _, _), group in groups.items():
        if len(group) < 2:
            continue
        if how in ("under", "on_top_of", "inside") and len(group) == 4:
            for p, c in zip(group, ("front-left", "front-right", "back-left", "back-right")):
                rels[id(p)] = {**rels[id(p)], "corner": c}
        elif how in ("under", "on_top_of", "inside", "in_front_of") and len(group) == 2:
            for p, side in zip(group, ("left", "right")):
                rels[id(p)] = {**rels[id(p)], "side": side}
        elif how == "beside" and len(group) == 2:
            for p, side in zip(group, ("left", "right")):
                rels[id(p)] = {**rels[id(p)], "side": side}
        else:   # in a row, evenly, left to right
            for k, p in enumerate(group):
                rels[id(p)] = {**rels[id(p)], "row": (k, len(group))}


def _alike(a: dict, b: dict) -> bool:
    return a["shape"] == b["shape"] and all(abs(x - y) <= 0.05 * max(x, y, 1) for x, y in zip(sorted(a["size_mm"]), sorted(b["size_mm"])))


def _merge_rims(spec: dict, rels: dict) -> None:
    """A thin round part stacked on a turned part (a lip, a rim, a foot) is the turned part's outline going on, not
    a disc: it joins the outline (a real check: a vase's lip came out as a wide flat disc). Measured on the sizes."""
    for p in list(spec["parts"]):
        rel = rels.get(id(p)) or {}
        host = _find(spec, rel.get("to")) if rel.get("rel") in ("on_top_of", "under") else None
        if not host or host is p or host["shape"] != "turned" or p["shape"] not in ("turned", "cylinder", "cone") \
                or p.get("axis") or host.get("axis") or p["size_mm"][2] > 0.15 * host["size_mm"][2]:
            continue
        hw, hh, ph = min(host["size_mm"][:2]), host["size_mm"][2], p["size_mm"][2]
        pw = min(p["size_mm"][:2])
        prof = [[f * hw, z * hh] for f, z in (host.get("profile") or [[1, 0], [1, 1]])]
        if p["shape"] == "turned" and p.get("profile"):
            extra = [[f * pw, z * ph] for f, z in p["profile"]]
        elif p["shape"] == "cone":
            extra = [[pw, 0], [float(p.get("top_mm") or 0), ph]]
        else:
            extra = [[pw, 0], [pw, ph]]
        if rel["rel"] == "on_top_of":
            new = prof + [[w, hh + z] for w, z in extra if hh + z > hh or w != prof[-1][0]][1:] + [[extra[-1][0], hh + ph]]
        else:
            new = [[w, z] for w, z in extra[:-1]] + [[w, ph + z] for w, z in prof]
        wmax, top = max(w for w, _ in new), hh + ph
        pts, seen = [], set()
        for w, z in sorted(new, key=lambda t: t[1]):
            key = round(z / top, 4)
            if key not in seen:
                seen.add(key)
                pts.append([round(w / wmax, 4), key])
        host["profile"] = pts
        host["size_mm"] = [wmax, wmax, top]
        spec["parts"].remove(p)
        rels.pop(id(p), None)


def _turn_wall_discs(spec: dict, rels: dict) -> None:
    """A flat round part fixed to a wall, or in front of or behind something, faces it (a real check: a towel
    ring's round wall plate stood up like a cup). Measured on the sizes."""
    for p in spec["parts"]:
        rel = rels.get(id(p)) or {}
        if p["shape"] in ("cylinder", "turned", "cone") and not p.get("axis") and rel.get("rel") in ("on_wall", "in_front_of", "behind") \
                and p["size_mm"][2] < 0.5 * min(p["size_mm"][:2]):
            w, d, h = p["size_mm"]
            p["axis"], p["size_mm"] = "front-back", [w, h, w]
            p.pop("round", None)


def _legs_under(spec: dict, rels: dict) -> None:
    """Parts alike that stand on the floor (legs) while another part sits on one of them: they all go under that part
    (then _spread sends them to its corners). A real check: four legs 'on the floor' and the top 'on top of the
    front left leg' put the legs in a row."""
    for p in spec["parts"]:
        rel = rels.get(id(p)) or {}
        under = _find(spec, rel.get("to")) if rel.get("rel") == "on_top_of" else None
        if not under:
            continue
        group = [q for q in spec["parts"] if q is not p and _alike(q, under)
                 and (rels.get(id(q)) or {}).get("rel") in (None, "on_floor")]
        if len(group) < 2:
            continue
        rels[id(p)] = {"part": p["name"], "rel": "on_floor"}
        for q in group:
            rels[id(q)] = {"part": q["name"], "rel": "under", "to": p["name"], "inset_mm": rel.get("inset_mm") or 0}
        spec["parts"].remove(p)   # it is laid out first: everything else hangs off it
        spec["parts"].insert(0, p)


def _unhide(spec: dict, rels: dict) -> bool:
    """A small part that ended up inside a bigger one (a knob 'on top of' a drawer that the top covers) goes onto
    the front of the part it's fixed to instead. Measured, after laying out; True when something moved."""
    moved = False
    for p in spec["parts"]:
        rel = rels.get(id(p)) or {}
        if rel.get("rel") in ("in_front_of", None, "on_floor", "on_wall"):
            continue
        hosts = [q for q in spec["parts"] if q is not p and d3._volume(q) > d3._volume(p) * 1.5 and d3._inside(p, q)]
        if hosts and not any(q["shape"] == "turned" and q.get("wall_mm") for q in hosts):
            rels[id(p)] = {**rel, "rel": "in_front_of"}
            moved = True
    return moved


def _place_one(child: dict, rel: dict, host: dict) -> None:
    _face_the_host(child, rel)
    S = child["size_mm"]
    lo = list(host["position_mm"])
    hi = [lo[i] + host["size_mm"][i] for i in range(3)]
    mid = [(lo[i] + hi[i]) / 2 for i in range(3)]
    inset = float(rel.get("inset_mm") or 0)
    corner = rel.get("corner") if rel.get("corner") in CORNERS else "none"
    side = rel.get("side") if rel.get("side") in SIDES else "middle"
    h = rel.get("height")
    h = None if h is None else min(max(float(h), 0.0), 1.0)
    pos = [mid[i] - S[i] / 2 for i in range(3)]

    def align(axis, mode):
        if mode == "min":
            pos[axis] = lo[axis] + inset
        elif mode == "max":
            pos[axis] = hi[axis] - S[axis] - inset

    def corner_align():
        if corner != "none":
            fb, lr = corner.split("-")
            align(0, "min" if lr == "left" else "max")
            align(1, "min" if fb == "front" else "max")
        elif side in ("left", "right"):
            align(0, "min" if side == "left" else "max")
        elif side in ("front", "back"):
            align(1, "min" if side == "front" else "max")

    def at_height():
        if h is not None:
            pos[2] = lo[2] + h * host["size_mm"][2] - S[2] / 2
            pos[2] = min(max(pos[2], lo[2] - S[2] / 2), hi[2] - S[2] / 2)

    r = rel["rel"]
    if r == "on_top_of":
        pos[2] = hi[2]
        corner_align()
    elif r == "under":
        pos[2] = lo[2] - S[2] if h is None else h * max(lo[2] - S[2], 0.0)
        corner_align()
    elif r == "inside":
        corner_align()
        pos[2] = lo[2] + (h if h is not None else 0.0) * max(host["size_mm"][2] - S[2], 0.0)
    elif r in ("through", "around"):
        if h is not None:
            at_height()
        elif r == "around":
            pos[2] = lo[2]
    elif r in ("beside", "in_front_of", "behind"):
        way = {"in_front_of": "front", "behind": "back"}.get(r, side if side != "middle" else "right")
        axis, out = (0 if way in ("left", "right") else 1), way in ("right", "back")
        if h is not None:
            at_height()
        else:
            pos[2] = lo[2] if r == "beside" else mid[2] - S[2] / 2
        other = 1 - axis
        if corner != "none":
            fb, lr = corner.split("-")
            align(other, ("min" if lr == "left" else "max") if other == 0 else ("min" if fb == "front" else "max"))
        elif other == 0 and side in ("left", "right"):
            align(0, "min" if side == "left" else "max")
        if _upright_round(host):   # against the curved surface at the child's height, not the box around it
            reach = _radius_at(host, pos[2] + S[2] / 2)
            pos[axis] = mid[axis] + reach if out else mid[axis] - reach - S[axis]
        else:
            pos[axis] = hi[axis] if out else lo[axis] - S[axis]
    elif r == "hanging_from":
        thin_front = host["size_mm"][1] == min(host["size_mm"]) and host["size_mm"][1] < 0.5 * S[2]
        if thin_front:   # from a plate on the wall: in front of it, its top at the plate's middle
            pos[1] = lo[1] - S[1]
            pos[2] = mid[2] - S[2]
        else:            # from an arm or hook: below it, its top touching
            pos[2] = lo[2] - S[2] + min(float(child.get("bar_mm") or 0), host["size_mm"][2] / 2)
            if host["size_mm"][1] > 2 * S[1]:   # a long arm sticking out: hang near its outer end
                pos[1] = lo[1] + 0.2 * host["size_mm"][1] - S[1] / 2
        if side in ("left", "right"):
            align(0, "min" if side == "left" else "max")
    if rel.get("row") and r not in ("beside",):   # one of several in a row across the host
        k, n = rel["row"]
        pos[0] = lo[0] + (k + 0.5) * host["size_mm"][0] / n - S[0] / 2
    child["position_mm"] = [round(v, 3) for v in pos]


def place(raw: dict) -> dict:
    """Positions from relations. A part whose host can't be found stands on the floor beside the rest."""
    spec = _parts(raw)
    parts = spec["parts"]
    rels = {}
    for rel in raw.get("relations") or []:
        if not isinstance(rel, dict) or rel.get("rel") not in RELATIONS:
            continue
        p = _find(spec, rel.get("part"))
        if p is not None and (id(p) not in rels or rels[id(p)]["rel"] in ("on_floor", "on_wall")):
            rels[id(p)] = rel
    _merge_rims(spec, rels)
    _turn_wall_discs(spec, rels)
    _legs_under(spec, rels)
    _spread(spec, rels)
    placed = set()
    roots = [p for p in parts if rels.get(id(p), {}).get("rel") in (None, "on_floor", "on_wall") or
             _find(spec, rels[id(p)].get("to")) in (None, p)]
    x = 0.0
    for p in roots[:1]:
        p["position_mm"] = [0.0, 0.0, 0.0]
        placed.add(id(p))
        x = p["size_mm"][0]
    for _ in range(len(parts) + 1):
        moved = False
        for p in parts:
            if id(p) in placed:
                continue
            rel = rels.get(id(p))
            host = _find(spec, rel.get("to")) if rel else None
            if host is not None and host is not p and id(host) in placed:
                _place_one(p, rel, host)
                placed.add(id(p))
                moved = True
        if not moved:
            break
    for p in parts:   # left over: on the floor (or wall) beside what's there
        if id(p) not in placed:
            p["position_mm"] = [round(x + 20, 3), 0.0, 0.0]
            x += 20 + p["size_mm"][0]
            placed.add(id(p))
            for q in parts:   # and whatever hangs off it
                rel = rels.get(id(q))
                if q is not p and id(q) not in placed and rel and _find(spec, rel.get("to")) is p:
                    _place_one(q, rel, p)
                    placed.add(id(q))
    if not raw.get("_again") and _unhide(spec, rels):   # once: hidden small parts onto the front, then lay out again
        again = dict(raw, _again=True)
        again["relations"] = [{**rels[id(p)], "part": p["name"]} for p in parts if id(p) in rels]
        again["parts"] = [{**q, "profile_mm": [[f * min(q["size_mm"][:2]), z * q["size_mm"][2]] for f, z in q["profile"]]}
                          if q.get("profile") else q for q in parts]
        return place(again)
    spec.pop("names", None)
    spec["kind"] = str(raw.get("kind") or "design")[:60]
    spec["relations"] = [{**rels[id(p)], "part": p["name"]} for p in parts if id(p) in rels]
    return spec


def _scale_parts(raw: dict, f: list[float]) -> dict:
    """Scale every part's size (and outline widths) by f per axis; round parts stay round."""
    new = copy.deepcopy(raw)
    for p in new.get("parts") or []:
        try:
            s = [float(v) for v in p["size_mm"]][:3]
        except (KeyError, TypeError, ValueError):
            continue
        if p.get("shape") in ("cylinder", "cone", "turned"):
            p["axis"] = axis_of(p.get("shape"), s, p.get("axis"))   # from the sizes Gemma gave, kept from here on
        s = [s[i] * f[i] for i in range(3)] if len(s) == 3 else s
        if p.get("shape") in ("cylinder", "cone", "turned", "sphere", "ring", "arch", "handle"):
            axis = p.get("axis") or "up"
            pair = {"up": (0, 1), "left-right": (1, 2), "front-back": (0, 2)}[axis if axis in AXES else "up"]
            if p.get("shape") == "sphere":
                g = (s[0] * s[1] * s[2]) ** (1 / 3)
                s = [g, g, g]
            elif p.get("shape") not in ("ring", "arch", "handle"):
                d = (s[pair[0]] * s[pair[1]]) ** 0.5
                s[pair[0]] = s[pair[1]] = d
        p["size_mm"] = [round(v, 3) for v in s]
        for k in ("top_mm", "bar_mm", "wall_mm"):
            if isinstance(p.get(k), (int, float)):
                p[k] = round(float(p[k]) * min(f), 3)
    for r in new.get("relations") or []:
        if isinstance(r.get("inset_mm"), (int, float)):
            r["inset_mm"] = round(float(r["inset_mm"]) * min(f[0], f[1]), 3)
    return new


def build_spec(raw: dict, sizes_mm: dict | None) -> dict:
    """Lay the parts out, then scale and lay out again until the overall size is the one you confirmed; the last
    small difference is taken up by the plain scaling every spec gets (d3.clean_spec)."""
    spec = place(raw)
    if sizes_mm:
        target = [sizes_mm.get("width"), sizes_mm.get("depth"), sizes_mm.get("height")]
        cur = raw
        for _ in range(4):
            now = d3.overall(spec)
            f = [(t / n) if t and n else 1.0 for t, n in zip(target, now)]
            if all(abs(v - 1) < 0.01 for v in f):
                break
            cur = _scale_parts(cur, f)
            spec = place(cur)
    rels = spec.pop("relations", [])
    out = d3.clean_spec(spec, sizes_mm)
    for p in out["parts"]:
        old = next((q for q in spec["parts"] if q["name"] == p["name"]), {})
        if old.get("axis"):
            p["axis"] = old["axis"]
            p.pop("round", None)
    out["relations"] = rels
    return out


def lying(part: dict) -> dict:
    """A round part lying down, as the builders draw it: the upright part, turned a quarter (same centre)."""
    axis = part.get("axis")
    if axis not in ("left-right", "front-back"):
        return part
    p = copy.deepcopy(part)
    w, d, h = p["size_mm"]
    centre = [p["position_mm"][i] + p["size_mm"][i] / 2 for i in range(3)]
    if axis == "left-right":   # length along x: upright [h, d, w] turned about y
        p["size_mm"], p["rotation_deg"] = [h, d, w], [0, 90, 0]
    else:                      # length along y: upright [w, h, d] turned about x
        p["size_mm"], p["rotation_deg"] = [w, h, d], [90, 0, 0]
    p["position_mm"] = [round(centre[i] - p["size_mm"][i] / 2, 3) for i in range(3)]
    return p


# ------------------------------------------------------------------ Gemma looks at the render

QUESTIONS_SYSTEM = ("Someone asked for a 3D design. Write 3 to 5 plain yes/no questions a person would ask when "
                    "looking at a picture of it, each about something the words ask for (where a part is, its shape, "
                    "what it is fixed to), worded so that 'yes' means it is right. Answer in JSON only: "
                    '{"questions": ["..."]}')
LOOK_SYSTEM = ("Look at the picture of a 3D design and answer each question with yes or no, honestly, from what you "
               'see. Answer in JSON only: {"answers": [{"question": "...", "answer": "yes" or "no", "why": "a few words"}]}')


def questions(gemma, what: str) -> list[str]:
    data = gemma.json([{"role": "system", "content": QUESTIONS_SYSTEM}, {"role": "user", "content": what}],
                      {"type": "object", "properties": {"questions": {"type": "array", "items": {"type": "string"}}}},
                      temperature=0.2)
    return [str(q).strip()[:200] for q in data.get("questions") or [] if str(q).strip()][:5]


def look(gemma, qs: list[str], picture_b64: str) -> list[dict]:
    if not qs:
        return []
    data = gemma.json([{"role": "system", "content": LOOK_SYSTEM},
                       {"role": "user", "content": json.dumps({"questions": qs})}],
                      {"type": "object", "properties": {"answers": {"type": "array", "items": {"type": "object"}}}},
                      temperature=0.1, images=[picture_b64])
    out = []
    for k, q in enumerate(qs):
        a = (data.get("answers") or [])[k] if k < len(data.get("answers") or []) else {}
        ans = str((a or {}).get("answer") or "").strip().lower()
        out.append({"question": q, "ok": ans.startswith("y"), "why": str((a or {}).get("why") or "")[:120]})
    return out
