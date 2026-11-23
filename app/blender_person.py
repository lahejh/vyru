"""Run inside Blender (with the user's settings, so MPFB is on): an MPFB human from body settings, a default rig
posed by bone angles, drawn flat with outlines (a cartoon look for panels), saved as .blend (and .glb when rigged)."""
import json
import math
import os
import sys
import traceback

import bpy


def human(macros):
    from bl_ext.blender_org.mpfb.services.humanservice import HumanService   # MPFB's own entry point
    basemesh = HumanService.create_human()
    for key, value in macros.items():
        try:
            from bl_ext.blender_org.mpfb.services.targetservice import TargetService
            TargetService.set_macro_value(basemesh, key, float(value))
        except Exception:  # noqa: BLE001 — an unknown setting is skipped
            pass
    try:
        from bl_ext.blender_org.mpfb.services.targetservice import TargetService
        TargetService.reapply_macro_details(basemesh)
    except Exception:  # noqa: BLE001
        pass
    return basemesh


def rig(basemesh):
    from bl_ext.blender_org.mpfb.services.humanservice import HumanService
    HumanService.add_builtin_rig(basemesh, "default")
    return next(o for o in bpy.data.objects if o.type == "ARMATURE")


def pose(armature, angles):
    bpy.context.view_layer.objects.active = armature
    bpy.ops.object.mode_set(mode="POSE")
    for name, rot in (angles or {}).items():
        bone = armature.pose.bones.get(name) or armature.pose.bones.get(name.replace("_l", ".L").replace("_r", ".R"))
        if bone is None or not isinstance(rot, (list, tuple)) or len(rot) != 3:
            continue
        bone.rotation_mode = "XYZ"
        bone.rotation_euler = tuple(math.radians(float(v)) for v in rot)
    bpy.ops.object.mode_set(mode="OBJECT")


def cartoon(scene):
    scene.render.engine = "BLENDER_WORKBENCH"
    scene.display.shading.light = "FLAT"
    scene.display.shading.color_type = "SINGLE"
    scene.display.shading.single_color = (0.92, 0.88, 0.84)
    scene.render.use_freestyle = True
    scene.render.line_thickness = 1.4
    scene.render.film_transparent = True


def main(job_file):
    job = json.load(open(job_file, encoding="utf-8"))
    result = {"ok": True, "files": {}}
    try:
        bpy.ops.wm.read_homefile(use_empty=True)
        scene = bpy.context.scene
        body = human(job["macros"])
        arm = rig(body)
        pose(arm, job.get("pose"))
        cartoon(scene)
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
