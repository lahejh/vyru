"""Run inside Blender (with the user's settings, so MPFB is on): an MPFB human from body settings, a default rig
posed by bone angles, drawn flat with outlines (a cartoon look for panels), saved as .blend (and .glb when rigged)."""
import json
import math
import os
import sys
import traceback

import bpy


def human(macros):
    """MPFB's own entry point, with the body settings as its macro dictionary (checked on PC one, MPFB 2.0.16)."""
    from bl_ext.blender_org.mpfb.services.humanservice import HumanService
    from bl_ext.blender_org.mpfb.services.targetservice import TargetService
    details = TargetService.get_default_macro_info_dict()
    for key, value in macros.items():
        if key in details and not isinstance(details[key], dict):
            details[key] = float(value)
    return HumanService.create_human(macro_detail_dict=details)


def rig(basemesh):
    from bl_ext.blender_org.mpfb.services.humanservice import HumanService
    HumanService.add_builtin_rig(basemesh, "default")
    return next(o for o in bpy.data.objects if o.type == "ARMATURE")


BONES = {"upperarm_l": "upperarm01.L", "upperarm_r": "upperarm01.R", "lowerarm_l": "lowerarm01.L", "lowerarm_r": "lowerarm01.R",
         "thigh_l": "upperleg01.L", "thigh_r": "upperleg01.R", "shin_l": "lowerleg01.L", "shin_r": "lowerleg01.R",
         "spine": "spine03", "neck": "neck01", "head": "head"}   # MPFB's default rig (PC one, 23 Nov 2026)


def pose(armature, angles):
    bpy.context.view_layer.objects.active = armature
    bpy.ops.object.mode_set(mode="POSE")
    for name, rot in (angles or {}).items():
        bone = armature.pose.bones.get(BONES.get(name, name))
        if bone is None or not isinstance(rot, (list, tuple)) or len(rot) != 3:
            continue
        bone.rotation_mode = "XYZ"
        bone.rotation_euler = tuple(math.radians(float(v)) for v in rot)
    bpy.ops.object.mode_set(mode="OBJECT")


def cartoon(scene, objs):
    """Flat colour with clean outlines (Freestyle works with EEVEE, not Workbench: a real check drew no lines)."""
    scene.render.engine = "BLENDER_EEVEE"
    mat = bpy.data.materials.new("Vyru flat")
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    emit = nt.nodes.new("ShaderNodeEmission")
    emit.inputs["Color"].default_value = (0.92, 0.86, 0.80, 1.0)
    emit.inputs["Strength"].default_value = 1.0
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    nt.links.new(emit.outputs[0], out.inputs[0])
    for o in objs:
        if o.type == "MESH":
            o.data.materials.clear()
            o.data.materials.append(mat)
    scene.view_settings.view_transform = "Standard"
    scene.render.use_freestyle = True
    scene.render.line_thickness_mode = "ABSOLUTE"
    scene.render.line_thickness = 2.0
    scene.render.film_transparent = True
    for vl in scene.view_layers:   # an empty start file has no line set: without one nothing is drawn (a real check)
        vl.use_freestyle = True
        fs = vl.freestyle_settings
        ls = fs.linesets[0] if len(fs.linesets) else fs.linesets.new("Outlines")
        ls.show_render = True
        ls.select_by_visibility = True
        ls.select_by_edge_types = True
        ls.select_silhouette = ls.select_border = ls.select_crease = True
        if ls.linestyle is None:
            ls.linestyle = bpy.data.linestyles.new("Vyru outline")
        ls.linestyle.color = (0.12, 0.1, 0.1)
        ls.linestyle.thickness = 2.0


def main(job_file):
    job = json.load(open(job_file, encoding="utf-8"))
    result = {"ok": True, "files": {}}
    try:
        bpy.ops.wm.read_homefile(use_empty=True)
        scene = bpy.context.scene
        body = human(job["macros"])
        arm = rig(body)
        pose(arm, job.get("pose"))
        cartoon(scene, [body] + [o for o in bpy.data.objects if o.parent is body])
        cam_data = bpy.data.cameras.new("cam")
        cam = bpy.data.objects.new("cam", cam_data)
        scene.collection.objects.link(cam)
        scene.camera = cam
        h = max(body.dimensions) or 1.7
        scene.render.resolution_x, scene.render.resolution_y = 896, 1344
        out = job["out_dir"]
        os.makedirs(out, exist_ok=True)
        stills = []
        for k, angle in enumerate((0, 35, -35, 90)):
            a = math.radians(angle)
            cam.location = (math.sin(a) * h * 2.2, -math.cos(a) * h * 2.2, h * 0.55)
            cam.rotation_euler = (math.radians(88), 0, a)
            scene.render.filepath = os.path.join(out, f"person_{k + 1}.png")
            bpy.ops.render.render(write_still=True)
            stills.append(scene.render.filepath)
        result["files"]["stills"] = stills
        blend = os.path.join(out, "person.blend")
        bpy.ops.wm.save_as_mainfile(filepath=blend)
        result["files"]["blend"] = blend
        if job.get("rigged"):
            glb = os.path.join(out, "person.glb")
            bpy.ops.export_scene.gltf(filepath=glb, export_format="GLB")
            result["files"]["glb"] = glb
    except Exception as e:  # noqa: BLE001
        result = {"ok": False, "error": f"{type(e).__name__}: {str(e)[:300]}", "trace": traceback.format_exc()[-1500:]}
    with open(job["result_file"], "w", encoding="utf-8") as f:
        json.dump(result, f)


if __name__ == "__main__":
    main(sys.argv[sys.argv.index("--") + 1])
