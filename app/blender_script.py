"""Runs inside Blender (bpy): `blender -b --factory-startup -P blender_script.py -- job.json`.

Builds a design from Vyru's parts spec (every part a named object, sizes in mm),
applies materials (colour or texture maps, with the finish setting the
roughness), frames a camera, and renders: realistic stills, a turntable video's
frames, and depth and outline passes to guide drawing. Saves the .blend and a
.glb beside them. Writes its answer to job["result_file"].

Nothing here touches the network; Cycles uses the NVIDIA card (OptiX, then
CUDA) when Blender can see it, the processor otherwise.
"""
import json
import math
import os
import sys
import traceback

import bpy  # noqa: E402 — only exists inside Blender

FINISH_ROUGHNESS = {"matte": 0.85, "satin": 0.45, "honed": 0.3, "polished": 0.06}


def reset():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.unit_settings.system = "METRIC"
    scene.unit_settings.length_unit = "MILLIMETERS"
    return scene


def material(spec: dict, cache: dict):
    key = json.dumps(spec, sort_keys=True)
    if key in cache:
        return cache[key]
    m = bpy.data.materials.new(spec.get("name") or "material")
    m.use_nodes = True
    nt = m.node_tree
    bsdf = nt.nodes.get("Principled BSDF")
    rgb = spec.get("color") or [0.8, 0.8, 0.8]
    # colours are given as people (and Gemma) think of them, in sRGB; Blender's shader wants linear values
    lin = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in (float(v) for v in rgb[:3])]
    bsdf.inputs["Base Color"].default_value = (*lin, 1.0)
    bsdf.inputs["Roughness"].default_value = FINISH_ROUGHNESS.get(spec.get("finish", "satin"), 0.45)
    if spec.get("metal"):
        bsdf.inputs["Metallic"].default_value = 1.0
    if spec.get("albedo") and os.path.isfile(spec["albedo"]):
        size = float(spec.get("size_mm") or 600) / 1000.0
        tex_coord = nt.nodes.new("ShaderNodeTexCoord")
        mapping = nt.nodes.new("ShaderNodeMapping")
        mapping.inputs["Scale"].default_value = (1 / size, 1 / size, 1 / size)
        nt.links.new(tex_coord.outputs["Object"], mapping.inputs["Vector"])
        img = nt.nodes.new("ShaderNodeTexImage")
        img.image = bpy.data.images.load(spec["albedo"])
        img.projection = "BOX"
        img.projection_blend = 0.2
        nt.links.new(mapping.outputs["Vector"], img.inputs["Vector"])
        nt.links.new(img.outputs["Color"], bsdf.inputs["Base Color"])
        if spec.get("normal") and os.path.isfile(spec["normal"]):
            nimg = nt.nodes.new("ShaderNodeTexImage")
            nimg.image = bpy.data.images.load(spec["normal"])
            nimg.image.colorspace_settings.name = "Non-Color"
            nimg.projection = "BOX"
            nt.links.new(mapping.outputs["Vector"], nimg.inputs["Vector"])
            nmap = nt.nodes.new("ShaderNodeNormalMap")
            nmap.inputs["Strength"].default_value = 0.6
            nt.links.new(nimg.outputs["Color"], nmap.inputs["Color"])
            nt.links.new(nmap.outputs["Normal"], bsdf.inputs["Normal"])
    cache[key] = m
    return m


def turned_mesh(name: str, profile_mm, axis_mm, size_m, segments: int = 64):
    """A part turned on a lathe: its outline (r, z in mm from the axis) swept round the axis. Built centred on
    the part's box, like the other shapes."""
    import bmesh
    bm = bmesh.new()
    cx, cy = axis_mm[0] / 1000.0 - size_m[0] / 2, axis_mm[1] / 1000.0 - size_m[1] / 2
    rows = []
    for r_mm, z_mm in profile_mm:
        r, z = r_mm / 1000.0, z_mm / 1000.0 - size_m[2] / 2
        if r < 1e-6:
            rows.append([bm.verts.new((cx, cy, z))] * segments)   # on the axis: one point
        else:
            rows.append([bm.verts.new((cx + r * math.cos(2 * math.pi * k / segments),
                                       cy + r * math.sin(2 * math.pi * k / segments), z)) for k in range(segments)])
    for i in range(len(rows)):
        a, b = rows[i], rows[(i + 1) % len(rows)]
        for k in range(segments):
            quad = [a[k], b[k], b[(k + 1) % segments], a[(k + 1) % segments]]
            face = [v for j, v in enumerate(quad) if v is not quad[j - 1]]
            if len(set(face)) >= 3:
                try:
                    bm.faces.new(face)
                except ValueError:
                    pass   # (a face already there)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    mesh = bpy.data.meshes.new(name)
    bm.to_mesh(mesh)
    bm.free()
    for poly in mesh.polygons:
        poly.use_smooth = True
    ob = bpy.data.objects.new(name, mesh)
    bpy.context.scene.collection.objects.link(ob)
    return ob


def bar_mesh(name: str, path_mm, radius_mm: float, closed: bool, size_m):
    """A round bar bent along a path (mm inside the part's box), built centred on the part's box."""
    cu = bpy.data.curves.new(name, "CURVE")
    cu.dimensions = "3D"
    cu.bevel_depth = radius_mm / 1000.0
    cu.bevel_resolution = 6
    cu.use_fill_caps = True
    sp = cu.splines.new("POLY")
    sp.points.add(len(path_mm) - 1)
    for i, (x, y, z) in enumerate(path_mm):
        sp.points[i].co = (x / 1000.0 - size_m[0] / 2, y / 1000.0 - size_m[1] / 2, z / 1000.0 - size_m[2] / 2, 1.0)
    sp.use_cyclic_u = bool(closed)
    ob = bpy.data.objects.new(name, cu)
    bpy.context.scene.collection.objects.link(ob)
    for other in bpy.context.selected_objects:
        other.select_set(False)
    ob.select_set(True)
    bpy.context.view_layer.objects.active = ob
    bpy.ops.object.convert(target="MESH")
    ob = bpy.context.active_object
    for poly in ob.data.polygons:
        poly.use_smooth = True
    return ob


def add_part(p: dict, materials: dict, cache: dict):
    s = [float(v) / 1000.0 for v in p["size_mm"]]          # width (x), depth (y), height (z), metres
    pos = [float(v) / 1000.0 for v in p.get("position_mm", [0, 0, 0])]   # its min corner
    shape = p.get("shape", "box")
    if p.get("profile_local_mm") or p.get("path_local_mm"):   # curved parts: drawn at their true size
        if p.get("profile_local_mm"):
            ob = turned_mesh(p["name"], p["profile_local_mm"], p["axis_mm"], s)
        else:
            ob = bar_mesh(p["name"], p["path_local_mm"], float(p["bar_r_mm"]), p.get("closed"), s)
        ob.name = p["name"]
        ob.location = (pos[0] + s[0] / 2, pos[1] + s[1] / 2, pos[2] + s[2] / 2)
        rot = p.get("rotation_deg") or [0, 0, 0]
        ob.rotation_euler = tuple(math.radians(float(r)) for r in rot)
        return _finish_part(ob, p, materials, cache)
    if shape == "cylinder":
        bpy.ops.mesh.primitive_cylinder_add(vertices=48, radius=0.5, depth=1.0)
    elif shape == "sphere":
        bpy.ops.mesh.primitive_uv_sphere_add(segments=48, ring_count=24, radius=0.5)
    elif shape == "cone":   # top_mm: its width at the top (0 = a point; a lampshade is a cut-off cone)
        top = max(0.0, min(float(p.get("top_mm") or 0) / max(float(p["size_mm"][0]), 1e-6), 1.0))
        bpy.ops.mesh.primitive_cone_add(vertices=48, radius1=0.5, radius2=0.5 * top, depth=1.0)
    else:
        bpy.ops.mesh.primitive_cube_add(size=1.0)
    ob = bpy.context.active_object
    ob.name = p["name"]
    ob.scale = (s[0], s[1], s[2])
    ob.location = (pos[0] + s[0] / 2, pos[1] + s[1] / 2, pos[2] + s[2] / 2)
    rot = p.get("rotation_deg") or [0, 0, 0]
    ob.rotation_euler = tuple(math.radians(float(r)) for r in rot)
    bpy.ops.object.transform_apply(scale=True)
    if shape == "box" and float(p.get("round_mm") or 0) > 0:
        mod = ob.modifiers.new("round", "BEVEL")
        mod.width = float(p["round_mm"]) / 1000.0
        mod.segments = 4
    return _finish_part(ob, p, materials, cache)


def _finish_part(ob, p: dict, materials: dict, cache: dict):
    mspec = materials.get(p.get("material") or "") or {"name": p.get("material") or "default", "color": p.get("color")}
    ob.data.materials.append(material(mspec, cache))
    if p.get("group"):
        coll = bpy.data.collections.get(p["group"]) or bpy.data.collections.new(p["group"])
        if coll.name not in bpy.context.scene.collection.children:
            bpy.context.scene.collection.children.link(coll)
        for c in ob.users_collection:
            c.objects.unlink(ob)
        coll.objects.link(ob)
    return ob


def bounds(objs):
    xs, ys, zs = [], [], []
    for ob in objs:
        for v in ob.bound_box:
            w = ob.matrix_world @ __import__("mathutils").Vector(v)
            xs.append(w.x)
            ys.append(w.y)
            zs.append(w.z)
    return (min(xs), min(ys), min(zs)), (max(xs), max(ys), max(zs))


def stage(scene, objs, job):
    (x0, y0, z0), (x1, y1, z1) = bounds(objs)
    cx, cy, cz = (x0 + x1) / 2, (y0 + y1) / 2, (z0 + z1) / 2
    size = max(x1 - x0, y1 - y0, z1 - z0, 0.05)
    radius = max(0.5 * math.sqrt((x1 - x0) ** 2 + (y1 - y0) ** 2 + (z1 - z0) ** 2), 0.03)
    # floor and light
    bpy.ops.mesh.primitive_plane_add(size=size * 12, location=(cx, cy, z0 - 0.0005))
    floor = bpy.context.active_object
    floor.name = "_floor"
    floor.data.materials.append(material({"name": "_floor", "color": [0.82, 0.82, 0.8], "finish": "matte"}, {}))
    world = bpy.data.worlds.new("world")
    scene.world = world
    world.use_nodes = True
    world.node_tree.nodes["Background"].inputs["Color"].default_value = (0.9, 0.92, 0.95, 1)
    world.node_tree.nodes["Background"].inputs["Strength"].default_value = 0.6
    bpy.ops.object.light_add(type="AREA", location=(cx + size * 1.5, cy - size * 2, cz + size * 2.5))
    key = bpy.context.active_object
    key.data.energy = 400 * size * size + 100
    key.data.size = size * 2
    key.rotation_euler = (math.radians(50), 0, math.radians(35))
    target = bpy.data.objects.new("_target", None)
    scene.collection.objects.link(target)
    target.location = (cx, cy, cz)
    bpy.ops.object.camera_add()
    cam = bpy.context.active_object
    cam.name = "_camera"
    cam.data.lens = 50
    track = cam.constraints.new("TRACK_TO")
    track.target = target
    track.track_axis = "TRACK_NEGATIVE_Z"
    track.up_axis = "UP_Y"
    scene.camera = cam
    return cam, target, (cx, cy, cz), radius, floor


def place_camera(cam, center, radius, angle_deg, aspect, elevation_deg=24.0, margin=1.12):
    """Far enough that the whole design (its bounding sphere) fits the narrower side of the picture."""
    sensor = 36.0 / aspect if aspect >= 1 else 36.0 * aspect
    half = math.atan(sensor / 2 / cam.data.lens)
    dist = radius / math.sin(half) * margin
    a, e = math.radians(angle_deg), math.radians(elevation_deg)
    cam.location = (center[0] + dist * math.cos(e) * math.sin(a), center[1] - dist * math.cos(e) * math.cos(a),
                    center[2] + dist * math.sin(e))
    cam.data.clip_end = max(100.0, dist * 4)


def true_colours(scene):
    """AgX (Blender's default) washes colours out; its Punchy look keeps wood looking like wood."""
    for look in ("AgX - Punchy", "Punchy"):
        try:
            scene.view_settings.look = look
            return look
        except (TypeError, ValueError):
            continue
    return None


def use_gpu(scene, samples):
    scene.render.engine = "CYCLES"
    scene.cycles.samples = int(samples)
    scene.cycles.use_denoising = True
    try:
        prefs = bpy.context.preferences.addons["cycles"].preferences
        for kind in ("OPTIX", "CUDA"):
            try:
                prefs.compute_device_type = kind
                prefs.refresh_devices()
                gpus = [d for d in prefs.devices if d.type == kind]
                if gpus:
                    for d in prefs.devices:
                        d.use = d.type == kind
                    scene.cycles.device = "GPU"
                    return kind
            except TypeError:
                continue
    except Exception:  # noqa: BLE001
        pass
    scene.cycles.device = "CPU"
    return "CPU"


def render_still(scene, path):
    scene.render.filepath = path
    scene.render.image_settings.file_format = "PNG"
    bpy.ops.render.render(write_still=True)
    return path


def passes(scene, cam, out_dir, stem):
    """Outline and depth pictures from the camera, to guide drawing in a style. Depth is drawn with a material
    override (white near, black far), which works the same in every Blender version."""
    scene.render.engine = "BLENDER_WORKBENCH"
    shading = scene.display.shading
    shading.light = "FLAT"
    shading.color_type = "SINGLE"
    shading.single_color = (1, 1, 1)
    shading.show_object_outline = True
    shading.object_outline_color = (0, 0, 0)
    shading.show_cavity = True
    outline = render_still(scene, os.path.join(out_dir, f"{stem}_outline.png"))
    objs = [o for o in scene.objects if o.type == "MESH" and not o.hide_render]
    (x0, y0, z0), (x1, y1, z1) = bounds(objs)
    import mathutils
    corners = [mathutils.Vector((x, y, z)) for x in (x0, x1) for y in (y0, y1) for z in (z0, z1)]
    dists = [(c - cam.matrix_world.translation).length for c in corners]
    near, far = max(0.001, min(dists)), max(dists) + 0.001
    m = bpy.data.materials.new("_depth")
    m.use_nodes = True
    nt = m.node_tree
    nt.nodes.clear()
    camdata = nt.nodes.new("ShaderNodeCameraData")
    rng = nt.nodes.new("ShaderNodeMapRange")
    rng.inputs["From Min"].default_value = near
    rng.inputs["From Max"].default_value = far
    rng.inputs["To Min"].default_value = 1.0
    rng.inputs["To Max"].default_value = 0.0
    emit = nt.nodes.new("ShaderNodeEmission")
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    nt.links.new(camdata.outputs["View Z Depth"], rng.inputs["Value"])
    nt.links.new(rng.outputs["Result"], emit.inputs["Color"])
    nt.links.new(emit.outputs["Emission"], out.inputs["Surface"])
    layer = scene.view_layers[0]
    old_world = scene.world
    black = bpy.data.worlds.new("_black")
    black.use_nodes = True
    black.node_tree.nodes["Background"].inputs["Color"].default_value = (0, 0, 0, 1)
    scene.world = black
    layer.material_override = m
    scene.render.engine = "CYCLES"
    scene.cycles.samples = 1
    scene.cycles.use_denoising = False
    depth = render_still(scene, os.path.join(out_dir, f"{stem}_depth.png"))
    layer.material_override = None
    scene.world = old_world
    return outline, depth


def merged_stl(objs, path):
    """All parts joined into one solid (boolean union) for 3D printing, in millimetres."""
    copies = []
    for o in objs:
        c = o.copy()
        c.data = o.data.copy()
        bpy.context.collection.objects.link(c)
        copies.append(c)
    bpy.ops.object.select_all(action="DESELECT")
    for c in copies:
        c.select_set(True)
    bpy.context.view_layer.objects.active = copies[0]
    bpy.ops.object.convert(target="MESH")   # bevels and turns applied
    base = copies[0]
    for other in copies[1:]:
        mod = base.modifiers.new("union", "BOOLEAN")
        mod.operation = "UNION"
        mod.object = other
        for solver in ("EXACT", "MANIFOLD", "FLOAT"):
            try:
                mod.solver = solver
                break
            except (TypeError, ValueError):
                continue
        bpy.context.view_layer.objects.active = base
        bpy.ops.object.modifier_apply(modifier=mod.name)
    for other in copies[1:]:
        bpy.data.objects.remove(other, do_unlink=True)
    bpy.ops.object.select_all(action="DESELECT")
    base.select_set(True)
    if hasattr(bpy.ops.wm, "stl_export"):
        bpy.ops.wm.stl_export(filepath=path, export_selected_objects=True, global_scale=1000.0)
    else:
        bpy.ops.export_mesh.stl(filepath=path, use_selection=True, global_scale=1000.0)
    bpy.data.objects.remove(base, do_unlink=True)
    return path


def main(job_file):
    with open(job_file, encoding="utf-8") as f:
        job = json.load(f)
    result = {"ok": True, "files": {}}
    try:
        scene = reset()
        spec = job["spec"]
        materials = {m["name"]: m for m in spec.get("materials", [])}
        cache = {}
        objs = [add_part(p, materials, cache) for p in spec["parts"]]
        result["parts"] = [{"name": o.name, "size_mm": [round(d * 1000, 1) for d in o.dimensions]} for o in objs]
        out_dir, stem = job["out_dir"], job.get("stem", "design")
        os.makedirs(out_dir, exist_ok=True)
        blend = os.path.join(out_dir, f"{stem}.blend")
        glb = os.path.join(out_dir, f"{stem}.glb")
        bpy.ops.export_scene.gltf(filepath=glb, export_format="GLB", use_selection=False)
        result["files"]["glb"] = glb
        if job.get("stl"):
            result["files"]["stl"] = merged_stl(objs, job["stl"])
        if job.get("only_files"):   # an export: no rendering
            bpy.ops.wm.save_as_mainfile(filepath=blend)
            result["files"]["blend"] = blend
            result["files"]["stills"] = []
            with open(job["result_file"], "w", encoding="utf-8") as f:
                json.dump(result, f)
            return
        cam, target, center, size, floor = stage(scene, objs, job)
        w, h = job.get("resolution", [1280, 960])
        scene.render.resolution_x, scene.render.resolution_y = int(w), int(h)
        result["device"] = use_gpu(scene, job.get("samples", 64))
        result["look"] = true_colours(scene)
        stills = []
        for k, angle in enumerate(job.get("angles", [35])):
            place_camera(cam, center, size, angle, w / h)
            stills.append(render_still(scene, os.path.join(out_dir, f"{stem}_view{k + 1}.png")))
        result["files"]["stills"] = stills
        if job.get("turntable_frames"):
            n = int(job["turntable_frames"])
            frames_dir = os.path.join(out_dir, f"{stem}_frames")
            os.makedirs(frames_dir, exist_ok=True)
            scene.cycles.samples = int(job.get("turntable_samples", 24))
            for i in range(n):
                place_camera(cam, center, size, 360.0 * i / n, w / h)
                render_still(scene, os.path.join(frames_dir, f"f{i:04d}.png"))
            result["files"]["frames"] = frames_dir
        if job.get("passes"):
            place_camera(cam, center, size, job.get("angles", [35])[0], w / h)
            floor.hide_render = True
            result["files"]["outline"], result["files"]["depth"] = passes(scene, cam, out_dir, stem)
            floor.hide_render = False
        bpy.ops.wm.save_as_mainfile(filepath=blend)
        result["files"]["blend"] = blend
    except Exception as e:  # noqa: BLE001
        result = {"ok": False, "error": f"{type(e).__name__}: {str(e)[:300]}", "trace": traceback.format_exc()[-1500:]}
    with open(job["result_file"], "w", encoding="utf-8") as f:
        json.dump(result, f)


if __name__ == "__main__":
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    main(argv[0])
