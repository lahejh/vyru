"""Stand-in for Blender running blender_script.py: same job file in, same answer out, with small real
pictures, so the 3D blocks can be tested without Blender (made-up designs only)."""
import json
import os
import sys

from PIL import Image


def main():
    args = sys.argv[sys.argv.index("--") + 1:]
    job = json.load(open(args[0], encoding="utf-8"))
    out, stem = job["out_dir"], job.get("stem", "design")
    os.makedirs(out, exist_ok=True)
    if any(p.get("name") == "BREAK" for p in job["spec"]["parts"]):
        json.dump({"ok": False, "error": "RuntimeError: made-up failure"}, open(job["result_file"], "w"))
        return
    files = {"stills": []}
    if job.get("stl"):
        open(job["stl"], "wb").write(b"solid made-up\nendsolid made-up\n")
        files["stl"] = job["stl"]
    if job.get("only_files"):
        for ext in ("blend", "glb"):
            f = os.path.join(out, f"{stem}.{ext}")
            open(f, "wb").write(b"made-up " + ext.encode())
            files[ext] = f
        json.dump({"ok": True, "files": files, "parts": [], "device": "standin"}, open(job["result_file"], "w"))
        return
    for k, _ in enumerate(job.get("angles", [35])):
        f = os.path.join(out, f"{stem}_view{k + 1}.png")
        Image.new("RGB", tuple(job.get("resolution", [320, 240])), (90 + 40 * k, 120, 160)).save(f)
        files["stills"].append(f)
    if job.get("turntable_frames"):
        d = os.path.join(out, f"{stem}_frames")
        os.makedirs(d, exist_ok=True)
        for i in range(int(job["turntable_frames"])):
            Image.new("RGB", (320, 240), (i * 3 % 255, 100, 140)).save(os.path.join(d, f"f{i:04d}.png"))
        files["frames"] = d
    if job.get("passes"):
        for name in ("outline", "depth"):
            f = os.path.join(out, f"{stem}_{name}.png")
            Image.new("RGB", (320, 240), (200, 200, 200)).save(f)
            files[name] = f
    for ext in ("blend", "glb"):
        f = os.path.join(out, f"{stem}.{ext}")
        open(f, "wb").write(b"made-up " + ext.encode())
        files[ext] = f
    parts = [{"name": p["name"], "size_mm": p["size_mm"]} for p in job["spec"]["parts"]]
    json.dump({"ok": True, "files": files, "parts": parts, "device": "standin"}, open(job["result_file"], "w"))


if __name__ == "__main__":
    main()
