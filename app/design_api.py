"""The 3D page's API (the 3D review, 23 Nov 2026): designs in a project, one big view you spin, the overall size,
sizes on hover, typed exact numbers, "Turn it around", "Change it", "Export" (pictures, a video, files for SketchUp,
Blender or 3D printing), "Get changes from SketchUp", and people as MPFB bodies (a Blender add-on download, shown first).
"""
from __future__ import annotations

import json
import re
import time
from pathlib import Path

from . import design3d as d3
from .blocks import register
from .engine.watchdog import PlainError

NOT_MINE = None
EXAMPLES = ["A small oak side table with a shelf, 50 × 40 × 55 cm",
            "A white mug with a handle on the right, 12 × 9 × 10 cm",
            "A chrome towel ring for the bathroom wall, 18 × 6 × 22 cm"]
EXPORTS = {"pictures": "Pictures", "video": "Video", "sketchup": "SketchUp file", "blender": "Blender file", "stl": "For 3D printing (STL)"}
MPFB = {"file": "mpfb-2.0.16.zip", "size": "42.9 MB", "source": "extensions.blender.org (MakeHuman Community, GPL-3.0)",
        "id": "mpfb", "what": "MPFB, a free Blender add-on that makes human bodies"}
SIZE_WORDS = re.compile(r"(\d+(?:[.,]\d+)?)\s*[x×*]\s*(\d+(?:[.,]\d+)?)\s*[x×*]\s*(\d+(?:[.,]\d+)?)\s*(mm|cm|m|in)\b", re.I)


class Refused(Exception):
    def __init__(self, status: int, plain: str):
        super().__init__(plain)
        self.status, self.plain = status, plain


def cm(v: float) -> str:
    return f"{v / 10:.1f}".rstrip("0").rstrip(".")


def size_line(mm: list[float]) -> str:
    return " × ".join(cm(v) for v in mm) + " cm"


def sizes_from(text: str) -> dict:
    m = SIZE_WORDS.search(text or "")
    if not m:
        return {}
    unit = m.group(4).lower()
    return {k: f"{m.group(i + 1).replace(',', '.')} {unit}" for i, k in enumerate(("width", "depth", "height"))}


def route(app, method, parts, q, body, raw=None):
    if not parts or parts[0] != "designs":
        return NOT_MINE
    try:
        if method == "GET":
            if len(parts) == 1:
                return listing(app, q("project") or None)
            if parts[1] == "mpfb":
                return mpfb_status(app)
            if len(parts) == 2:
                return view(app, parts[1])
            return NOT_MINE
        if len(parts) == 1:
            return create(app, body)
        if parts[1] == "mpfb" and parts[2:] == ["install"]:
            return _start(app, "Get MPFB for people in 3D", [{"name": "Download and set up MPFB", "block": "design3d.mpfb_install", "params": {}}],
                          "light", body)
        if parts[1] == "person":
            return person(app, body)
        did, op = parts[1], parts[2] if len(parts) > 2 else ""
        item = _item(app, did)
        if op == "change":
            if body.get("undo"):
                return _start(app, f"Undo on {item['name']}", [{"name": "Undo", "block": "design3d.edit", "params": {"design": did, "undo": True}}], "standard", body, item)
            text = str(body.get("text") or "").strip()
            if not text:
                raise Refused(400, "Say what to change.")
            return _start(app, f"Change {item['name']}", [{"name": "Change it", "block": "design3d.edit", "params": {"design": did, "change": text[:500]}}],
                          "standard", body, item)
        if op == "part":   # exact numbers typed on a part (cm in the boxes, mm inside)
            name = str(body.get("name") or "")
            part = next((p for p in item["data"]["spec"]["parts"] if p["name"] == name), None)
            if not part:
                raise Refused(404, "That part isn't in the design any more.")
            size = [round(float(v) * 10, 2) for v in body.get("size_cm") or []]
            if len(size) != 3 or min(size) <= 0:
                raise Refused(400, "Give the width, depth and height.")
            edit = {"part": name, "change": "size", "size_mm": size}
            return _start(app, f"Change {name}", [{"name": "Change it", "block": "design3d.edit", "params": {"design": did, "change": f"{name} to exact size", "edit": edit}}],
                          "standard", body, item)
        if op == "turn":
            secs = max(2, min(int(float(body.get("seconds") or 6)), 30))
            return _start(app, f"Turn {item['name']} around", [{"name": "Turntable video", "block": "design3d.render",
                          "params": {"design": did, "kind": "turntable", "seconds": secs}}], "heavy", body, item)
        if op == "export":
            kind = body.get("kind")
            if kind not in EXPORTS:
                raise Refused(400, "Pick what to export.")
            if kind in ("pictures", "video"):
                block = {"name": EXPORTS[kind], "block": "design3d.render", "params": {"design": did, "kind": "stills" if kind == "pictures" else "turntable"}}
                return _start(app, f"{EXPORTS[kind]} of {item['name']}", [block], "heavy", body, item)
            return _start(app, f"{EXPORTS[kind]}: {item['name']}", [{"name": "Export", "block": "design3d.export", "params": {"design": did, "kind": kind}}],
                          "light", body, item)
        if op == "styled":   # "Draw it in a style": the design's shape, drawn as a picture
            return _start(app, f"{item['name']} drawn in a style", [{"name": "Draw it", "block": "design3d.styled", "params": {
                "design": did, "style": str(body.get("style") or "painted")[:40], "scene": str(body.get("scene") or "")[:300]}}],
                "standard", body, item)
        if op == "from-sketchup":
            return _start(app, f"Changes from SketchUp: {item['name']}", [{"name": "Get changes", "block": "design3d.from_sketchup", "params": {"design": did}}],
                          "standard", body, item)
        return NOT_MINE
    except Refused:
        raise
    except PlainError as e:
        raise Refused(409, getattr(e, "plain", str(e))) from None


def _item(app, did: str) -> dict:
    item = app.library.get(did)
    if not item or "design" not in item["tags"]:
        raise Refused(404, "That design isn't there any more.")
    return item


def _start(app, title, steps, weight, body, item=None) -> dict:
    tonight = bool(body.get("overnight")) and weight == "heavy"
    pid = body.get("project") or ((item or {}).get("used_in") or [None])[0]
    jid = app.jobs.create(title, steps, weight, project_id=pid, start_now=not tonight, overnight=tonight)
    app.runner.publish_job(jid)
    return {"job": jid, "tonight": tonight}


def listing(app, project: str | None) -> dict:
    from .api2 import tile
    # designs and people are shared things (Places, Characters): listed in the projects they were made or used in
    def here(kind, tag):
        rows = app.library.search(kind=kind, tag=tag, limit=500, include_private=True)
        # (each row already says where it's used: it was looked up a second time per item, code review 24 Nov 2026)
        return [tile(i) for i in rows if not project or project in (i.get("used_in") or [])]
    designs, people = here("place", "design"), here("character", "3d")
    return {"designs": designs, "people": people, "examples": EXAMPLES if not designs and not people else [],
            "sketchup": _sketchup_on(app)}


def _sketchup_on(app) -> bool:
    try:
        from .design_blocks import sketchup
        return bool(sketchup(app))
    except Exception:  # noqa: BLE001 — not set up: simply off
        return False


def view(app, did: str) -> dict:
    item = _item(app, did)
    spec = item["data"]["spec"]
    mats = {m["name"]: m for m in spec.get("materials", [])}
    built = d3.for_builders(spec)
    parts = []
    for p, b in zip(spec["parts"], built["parts"]):
        m = mats.get(p["material"]) or {}
        parts.append({"name": p["name"], "shape": b["shape"], "size_mm": p["size_mm"], "position_mm": p["position_mm"],
                      "draw": {k: b[k] for k in ("size_mm", "position_mm", "rotation_deg", "profile_local_mm", "axis_mm",
                                                 "path_local_mm", "bar_r_mm", "closed", "top_mm") if k in b},
                      "material": p["material"], "colour": m.get("color", [0.75, 0.75, 0.75]), "metal": bool(m.get("metal")),
                      "size_line": size_line(p["size_mm"])})
    overall = d3.overall(spec)
    exports = {k: {**v, "label": EXPORTS.get(k, k)} for k, v in (item["data"].get("exports") or {}).items()}
    return {"id": item["id"], "name": item["name"], "what": item["data"].get("what", ""), "overall_mm": overall,
            "size_line": size_line(overall), "parts": parts, "fixed": item["data"].get("fixed") or "",
            "last_change": item["data"].get("last_change") or "", "can_undo": bool(item["data"].get("history")),
            "built_in": item["data"].get("built_in", "Blender"), "sketchup_note": item["data"].get("sketchup_note") or "",
            "picture": bool(item["files"].get("image")), "exports": exports, "sketchup": _sketchup_on(app),
            "project_id": (item.get("used_in") or [None])[0]}


def create(app, body: dict) -> dict:
    what = str(body.get("what") or "").strip()[:600]
    if not what:
        raise Refused(400, "Say what to make.")
    sizes = {k: str(body[k]) for k in ("width", "depth", "height") if body.get(k)}
    if len(sizes) < 3:
        sizes = {**sizes_from(what), **sizes}
    if len(sizes) < 3:   # a wrong size is costly in 3D: asked, never guessed
        return {"ask_size": True, "what": what}
    params = {"what": what, **sizes}
    for k in ("image", "material", "notes"):
        if body.get(k):
            params[k] = body[k]
    return _start(app, f"Design: {what[:50]}", [{"name": "Build the design", "block": "design3d.build", "params": params}],
                  "standard", body)


# ------------------------------------------------------------------ exports and SketchUp changes

def _export_name(item: dict, kind: str, ext: str) -> str:
    safe = "".join(ch for ch in item["name"] if ch.isalnum() or ch in " -_,()")[:50].strip() or "design"
    return f"{safe} - {EXPORTS[kind].split(' (')[0]}{ext}"


@register("design3d.export", "Export a design", "3D design", "light", None,
          "A file of the design for SketchUp (named components), Blender, or 3D printing (all parts joined into one "
          "solid, in millimetres), saved in the project's folder. Exports are never deleted by Vyru.",
          accepts=("model",), produces=("file",))
def _export(ctx, params):
    from .design_blocks import _design_item, build_and_render, sketchup, _in_sketchup  # noqa: F401
    item = _design_item(ctx, params.get("design"))
    kind = params.get("kind")
    spec = item["data"]["spec"]
    folder = ctx.app.output_folder({**ctx.job, "project_id": ctx.job.get("project_id") or (item.get("used_in") or [None])[0]}).parent / "exports"
    folder.mkdir(parents=True, exist_ok=True)
    ext = {"sketchup": ".skp", "blender": ".blend", "stl": ".stl"}[kind]
    out = folder / _export_name(item, kind, ext)
    n = 2
    while out.exists():
        out = folder / _export_name(item, kind, f" ({n}){ext}")
        n += 1
    if kind == "sketchup":
        su = sketchup(ctx.app)
        if not su:
            raise PlainError("Open SketchUp (with the Vyru add-on) to save a SketchUp file, then press Export again.", "no_sketchup")
        from .design3d import geometry
        from .layout3d import lying
        parts = [{**q, **geometry(q)} for q in (lying(p) for p in spec["parts"])]
        su.call("save_copy", path=str(out), name=item["name"][:60], parts=parts, materials=spec.get("materials", []))
    else:
        tmp = ctx.app.paths.library / "places" / item["id"] / f"export_{int(time.time())}"
        res = build_and_render(ctx, spec, tmp, "export", only_files=True, **({"stl": str(out)} if kind == "stl" else {}))
        if kind == "blender":
            import shutil
            shutil.copyfile(res["files"]["blend"], out)
    exports = dict(item["data"].get("exports") or {})
    exports[kind] = {"path": str(out), "at": time.time(), "name": out.name}   # the last export of each kind is shown
    ctx.app.library.update(item["id"], data={"exports": exports})
    return {"files": [str(out)], "items": [], "export": str(out)}


@register("design3d.from_sketchup", "Get changes from SketchUp", "3D design", "standard", "blender",
          "Reads where each part of the design is now in SketchUp (moved, resized, another material) and brings "
          "those changes into Vyru's design, as one step you can undo.", accepts=("model",), produces=("model", "image"))
def _from_sketchup(ctx, params):
    from .design_blocks import _design_item, sketchup, build_and_render
    item = _design_item(ctx, params.get("design"))
    su = sketchup(ctx.app)
    if not su:
        raise PlainError("Open SketchUp with this design in it first.", "no_sketchup")
    now = su.call("read_parts") or {}
    spec = item["data"]["spec"]
    new = json.loads(json.dumps(spec))
    said = []
    for p in new["parts"]:
        got = now.get(p["name"])
        if not got:
            continue
        built = got.get("built_bounds")
        cur = list(got["min_mm"]) + [got["min_mm"][i] + got["size_mm"][i] for i in range(3)]
        if built and all(abs(a - b) < 0.5 for a, b in zip(built, cur)) and got.get("material") in (None, p["material"]):
            continue   # untouched in SketchUp
        if built:
            delta = [cur[i] - built[i] for i in range(3)]
            grow = [(cur[i + 3] - cur[i]) - (built[i + 3] - built[i]) for i in range(3)]
            if any(abs(v) >= 0.5 for v in grow):
                p["size_mm"] = [round(max(p["size_mm"][i] + grow[i], 0.5), 2) for i in range(3)]
                said.append(f"{p['name']} resized")
            if any(abs(v) >= 0.5 for v in delta):
                p["position_mm"] = [round(p["position_mm"][i] + delta[i], 2) for i in range(3)]
                said.append(f"{p['name']} moved")
        if got.get("material") and got["material"] != p["material"]:
            p["material"] = str(got["material"])[:40]
            if p["material"] not in {m["name"] for m in new.get("materials", [])}:
                new.setdefault("materials", []).append({"name": p["material"], "color": [0.8, 0.8, 0.8], "finish": "satin"})
            said.append(f"{p['name']} is now {p['material']}")
    if not said:
        return {"files": [], "items": [item["id"]], "change": "Nothing was changed in SketchUp."}
    history = list(item["data"].get("history") or []) + [spec]
    out = ctx.app.paths.library / "places" / item["id"] / f"v{len(history) + 1}_{int(time.time())}"
    res = build_and_render(ctx, new, out, "design", angles=[35, -35], passes=True, samples=48, resolution=[1280, 960])
    lib = ctx.app.library
    lib.set_files(item["id"], "image", [res["files"]["stills"][0]])
    lib.set_files(item["id"], "view", res["files"]["stills"])
    lib.set_files(item["id"], "model", [res["files"]["blend"], res["files"]["glb"]])
    what = "From SketchUp: " + "; ".join(said) + "."
    lib.update(item["id"], data={"spec": new, "history": history[-20:], "last_change": what})
    return {"files": res["files"]["stills"], "items": [item["id"]], "change": what}


# ------------------------------------------------------------------ people as MPFB bodies

def _mpfb_note(app):
    """MPFB lives in the user's Blender, not in a project: its note is kept in the real data folder (a test copy of
    Vyru sees it too)."""
    return app.paths.root / "data" / "mpfb.json"


def mpfb_status(app) -> dict:
    f = _mpfb_note(app)
    try:
        have = json.loads(f.read_text(encoding="utf-8")) if f.is_file() else {}
    except (OSError, ValueError):
        have = {}
    return {**MPFB, "installed": bool(have.get("installed")), "version": have.get("version")}


MPFB_INSTALL = r'''
import json, sys, traceback
import bpy
job = json.load(open(sys.argv[sys.argv.index("--") + 1], encoding="utf-8"))
out = {"ok": True}
try:
    try:
        bpy.context.preferences.system.use_online_access = True
    except Exception:
        pass
    bpy.ops.extensions.repo_sync_all()
    repos = list(bpy.context.preferences.extensions.repos)
    idx = next(i for i, r in enumerate(repos) if "extensions.blender.org" in (r.remote_url or ""))
    bpy.ops.extensions.package_install(repo_index=idx, pkg_id="mpfb", enable_on_install=True)
    bpy.ops.wm.save_userpref()
    import addon_utils
    out["installed"] = any("mpfb" in m.__name__ for m in addon_utils.modules() if addon_utils.check(m.__name__)[1])
except Exception as e:
    out = {"ok": False, "error": f"{type(e).__name__}: {str(e)[:300]}", "trace": traceback.format_exc()[-1200:]}
json.dump(out, open(job["result_file"], "w"))
'''


@register("design3d.mpfb_install", "Get MPFB", "3D design", "light", None,
          "Blender downloads MPFB (mpfb-2.0.16.zip, 42.9 MB, from extensions.blender.org) and turns it on. Only "
          "when you press the button.", accepts=(), produces=())
def _mpfb_install(ctx, params):
    from .design_blocks import blender
    script = ctx.app.paths.data / "mpfb_install.py"
    script.parent.mkdir(parents=True, exist_ok=True)
    script.write_text(MPFB_INSTALL, encoding="utf-8")
    res = blender(ctx.app).run(script, {}, timeout=1800, factory=False)
    if not res.get("ok") or not res.get("installed"):
        raise PlainError("Blender couldn't set up MPFB: " + str(res.get("error") or "it didn't turn on")[:200], "mpfb_failed",
                         fix=res.get("trace", ""))
    _mpfb_note(ctx.app).parent.mkdir(parents=True, exist_ok=True)
    _mpfb_note(ctx.app).write_text(json.dumps({"installed": True, "version": "2.0.16", "at": time.time()}), encoding="utf-8")
    return {"files": [], "items": []}


PERSON_SYSTEM = ("Turn a description of a person into body settings for a 3D human maker and a pose. Values 0..1: "
                 "gender (0 woman, 1 man), age (0.5 = 25 years, 1 = 90 years; 0.1875 = 11 years), muscle, weight, height, "
                 "proportions (1 = long-legged idealised, as in manhwa). Pose: degrees for these bones only, [x, y, z], each "
                 "turned from the starting pose (standing, arms angled down and out to the sides, about 45 degrees): upperarm_l, upperarm_r, lowerarm_l, "
                 "lowerarm_r, thigh_l, thigh_r, shin_l, shin_r, spine, neck, head. "
                 'Answer in JSON only: {"name": "...", "gender": n, "age": n, "muscle": n, "weight": n, "height": n, '
                 '"proportions": n, "pose": {"bone": [x, y, z]}}')


def person(app, body: dict) -> dict:
    if not mpfb_status(app)["installed"]:
        return {"needs": mpfb_status(app)}
    what = str(body.get("what") or "").strip()[:600]
    if not what:
        raise Refused(400, "Describe the person.")
    use = body.get("use") if body.get("use") in ("panels", "animation") else "panels"
    return _start(app, f"Person in 3D: {what[:40]}", [{"name": "Make the body", "block": "design3d.person",
                  "params": {"what": what, "use": use, "manhwa": bool(body.get("manhwa", True))}}], "standard", body)


@register("design3d.person", "A person in 3D", "3D design", "standard", "blender",
          "An MPFB body from your words, posed by words, drawn in a flat cartoon look. For panels: pictures from a "
          "few angles. For animation: a rigged Blender file too.", accepts=("text",), produces=("image", "model"))
def _person(ctx, params):
    from .design_blocks import blender, _gemma
    if not mpfb_status(ctx.app)["installed"]:
        raise PlainError("People in 3D need MPFB. Get it on the 3D page first.", "no_mpfb")
    what = str(params.get("what") or "")
    data = _gemma(ctx).json([{"role": "system", "content": PERSON_SYSTEM}, {"role": "user", "content": what}],
                            {"type": "object"}, temperature=0.2)
    macros = {k: min(max(float(data.get(k, 0.5)), 0.0), 1.0) for k in ("gender", "age", "muscle", "weight", "height", "proportions")}
    if params.get("manhwa"):
        macros["proportions"] = max(macros["proportions"], 0.85)
    out = ctx.app.output_folder(ctx.job) / f"person_{int(time.time())}"
    ctx.acquire_gpu("blender")
    res = blender(ctx.app).run(Path(__file__).with_name("blender_person.py"),
                               {"macros": macros, "pose": data.get("pose") or {}, "out_dir": str(out),
                                "rigged": params.get("use") == "animation"}, timeout=3600, factory=False)
    if not res.get("ok"):
        raise PlainError("Blender couldn't make the person: " + str(res.get("error", ""))[:200], "person_failed", fix=res.get("trace", ""))
    files = res["files"]
    label = "For animation" if params.get("use") == "animation" else "For panels"
    iid = ctx.app.library.add("character", str(data.get("name") or what[:40]).strip()[:60] or "Person",
                              data={"what": what, "macros": macros, "pose": data.get("pose") or {}, "use": label, "state": "ready"},
                              files={"image": files["stills"][:1], "view": files["stills"], "model": [f for f in (files.get("blend"), files.get("glb")) if f]},
                              tags=["3d", "person", label.lower()])
    return {"files": files["stills"], "items": [iid]}
