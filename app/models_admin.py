"""Models and updates, and cleanup and storage.

Models: what is installed (by purpose, size and which blocks use it), what a
job found missing, and suggestions waiting for your approval. A download only
starts after you approve it on the Models card (file, size, source and licence
shown); it lands in the right ComfyUI folder, is checked against its checksum,
and the job that needed it can then be run again.

Cleanup at four levels: (1) the card is freed between jobs (automatic);
(2) working files: Vyru's own cache and previews older than a week (automatic,
with a dry run here too); (3) the system advisor only suggests (big ComfyUI
outputs, unused or duplicate model files) and never deletes models or programs;
(4) projects: archive into one zip, or delete fully after a dry run.
"""
from __future__ import annotations

import hashlib
import os
import shutil
import time
import zipfile
from pathlib import Path

from .downloads import Item

UTILITIES = [
    {"id": "upscalers", "name": "Upscalers (Real-ESRGAN)", "files": ["RealESRGAN_x4plus.pth", "RealESRGAN_x4plus_anime_6B.pth"],
     "used_by": "Upscale, upscale for print", "fits_12gb": True},
    {"id": "birefnet", "name": "Background removal (BiRefNet)", "files": ["birefnet.safetensors"], "used_by": "Remove background", "fits_12gb": True},
]


def _installed_sets() -> list[dict]:
    """The model sets Vyru was built with (from the model cards) and the helper models."""
    from .modelcards import CARDS
    return [{"id": c.id, "name": c.name, "files": list(c.files), "used_by": c.used_by, "fits_12gb": c.fits != "too big"}
            for c in CARDS if c.base] + UTILITIES


INSTALLED = _installed_sets()

SUGGESTED = {
    "frame_interpolation": {"name": "Frame smoothing (FILM)", "purpose": "Smoother video: adds in-between frames.",
                            "size": "65.7 MB", "fits_12gb": True, "used_by": "Smooth and upscale video",
                            "setting": ("smoothing_model", "film_net_fp16.safetensors"),
                            "item": Item(100, "Frame smoothing (FILM)", "comfy", "frame_interpolation", "Apache 2.0",
                                         repo="Comfy-Org/frame_interpolation",
                                         files=("frame_interpolation/film_net_fp16.safetensors",))},
    "moss_depth_control": {"name": "MOSS colour and depth control LoRA", "purpose": "Draws a 3D design (or any depth "
                           "picture) in a style while keeping its exact shapes.", "size": "313 MB", "fits_12gb": True,
                           "used_by": "Draw the design in a style (stronger shape guide)",
                           "item": Item(101, "MOSS colour and depth control", "comfy", "loras", "MOSS-Image licence",
                                        repo="Comfy-Org/MOSS-Image", files=("loras/moss_image_color_depth_control.safetensors",))},
    # the microphone's speech model (decided 23 Nov 2026); usually already there for subtitles
    "speech": {"name": "Speech to text (Whisper large-v3 turbo)", "purpose": "Talk instead of typing; runs on the processor.",
               "size": "1.6 GB", "fits_12gb": True, "used_by": "The microphone in the prompt bars, and subtitles",
               "present": lambda app: (app.paths.models / "speech" / "whisper-large-v3-turbo" / "model.bin").is_file(),
               "item": Item(15, "Speech model", "vyru", "models/speech/whisper-large-v3-turbo", "MIT",
                            repo="mobiuslabsgmbh/faster-whisper-large-v3-turbo",
                            files=("model.bin", "config.json", "preprocessor_config.json", "tokenizer.json", "vocabulary.json"))},
}


def model_status(app) -> dict:
    index = app.model_index
    index.refresh()
    installed = [{**m, "present": [f for f in m["files"] if index.has(f)], "missing": [f for f in m["files"] if not index.has(f)]}
                 for m in INSTALLED]
    suggested = []
    for sid, s in SUGGESTED.items():
        files = [f.rsplit("/", 1)[-1] for f in s["item"].files]
        suggested.append({"id": sid, "name": s["name"], "purpose": s["purpose"], "size": s["size"], "fits_12gb": s["fits_12gb"],
                          "used_by": s["used_by"], "licence": s["item"].licence, "source": f"huggingface.co/{s['item'].repo}",
                          "files": files, "installed": s["present"](app) if "present" in s else all(index.has(f) for f in files)})
    from .modelcards import new_models, overview
    return {"installed": installed, "suggested": suggested, "cards": overview(app), "new_models": new_models(app),
            "models_dir": str(index.dir or ""),
            "internet_allowed": bool(app.settings.get("internet_allowed"))}


def download_suggested(app, sid: str, progress=None, opener=None) -> list[str]:
    """Only after your approval (the Models card). Fetch, verify, put in place, switch the setting on."""
    from . import downloads
    if not app.settings.get("internet_allowed"):
        raise PermissionError("Internet use is off in Settings, so nothing can be downloaded.")
    s = SUGGESTED[sid]
    models = app.settings.get("comfy_models_dir")
    kw = {"opener": opener} if opener else {}
    item = downloads.resolve(s["item"], app.paths.root, Path(models) if models else None, **kw)
    got = [str(downloads.download(spec, app.paths.cache / "downloads", progress=progress, **kw)) for spec in item.specs]
    if s.get("setting"):
        app.settings.set(*s["setting"])
    app.model_index.refresh()
    app.log.write("model_installed", id=sid, files=len(got))
    return got


# ------------------------------------------------------------------ cleanup

def _size(p: Path) -> int:
    if p.is_file():
        return p.stat().st_size
    return sum(f.stat().st_size for f in p.rglob("*") if f.is_file())


def working_files(app, older_days: float = 7) -> list[dict]:
    """Level 2: Vyru's own cache (frames, edit crops, downloads in progress, timeline previews) older than a week."""
    cutoff = time.time() - older_days * 86400
    out = []
    for base in (app.paths.cache,):
        if base.is_dir():
            for p in base.rglob("*"):
                if p.is_file() and p.stat().st_mtime < cutoff:
                    out.append({"path": str(p), "bytes": p.stat().st_size})
    tl = app.paths.data / "timelines"
    if tl.is_dir():
        for p in tl.glob("*_preview.mp4"):
            if p.stat().st_mtime < cutoff:
                out.append({"path": str(p), "bytes": p.stat().st_size})
    return out


def clean_working_files(app, dry_run: bool = True, older_days: float = 7) -> dict:
    found = working_files(app, older_days)
    if not dry_run:
        for f in found:
            p = Path(f["path"])
            if app.paths.inside(p):
                p.unlink(missing_ok=True)
        app.log.write("cleanup_working", files=len(found))
    return {"dry_run": dry_run, "files": len(found), "bytes": sum(f["bytes"] for f in found),
            "examples": [Path(f["path"]).name for f in found[:10]]}


def advisor(app, big_mb: int = 500) -> dict:
    """Level 3: suggestions only — nothing here is ever deleted by Vyru."""
    tips = []
    out_dir = app.settings.get("comfy_output_dir")
    if out_dir and Path(out_dir).is_dir():
        size = _size(Path(out_dir))
        if size > 1 << 30:
            tips.append({"what": "ComfyUI's output folder", "bytes": size,
                         "why": "Pictures ComfyUI saved by itself (outside Vyru). Look through them and delete what you don't need."})
    models = app.settings.get("comfy_models_dir")
    if models and Path(models).is_dir():
        used = {f.lower() for m in INSTALLED for f in m["files"]}
        seen: dict[tuple, Path] = {}
        for p in Path(models).rglob("*"):
            if not p.is_file() or p.stat().st_size < big_mb << 20:
                continue
            key = (p.stat().st_size, _head_hash(p))
            if key in seen:
                tips.append({"what": p.name, "bytes": p.stat().st_size, "why": f"Looks like the same file as {seen[key].name}."})
            seen[key] = p
            if p.name.lower() not in used and "vyru" not in str(p).lower():
                tips.append({"what": p.name, "bytes": p.stat().st_size,
                             "why": "A big model none of Vyru's templates use (other programs or your own workflows may)."})
    total, used_b, free = shutil.disk_usage(app.paths.root)
    return {"tips": tips, "disk_free_gb": round(free / 1e9, 1), "low_space": free / 1e9 < float(app.settings.get("low_space_gb")),
            "vyru_gb": round(sum(_size(getattr(app.paths, n)) for n in ("library", "projects", "cache", "data")
                                 if getattr(app.paths, n).exists()) / 1e9, 2)}


def _head_hash(p: Path) -> str:
    with open(p, "rb") as f:
        return hashlib.sha1(f.read(1 << 20)).hexdigest()


def project_plan(app, pid: str) -> dict:
    """Level 4 dry run: what deleting a project would remove, and which library items only it uses."""
    folder = app.project_folder(pid)
    if folder is None:
        raise KeyError(pid)
    only = app.library.only_used_in(pid)
    return {"folder_bytes": _size(folder) if folder.exists() else 0,
            "files": sum(1 for f in folder.rglob("*") if f.is_file()) if folder.exists() else 0,
            "only_here": [{"id": i, "name": (app.library.get(i) or {}).get("name", "?")} for i in only]}


def archive_project(app, pid: str) -> Path:
    folder = app.project_folder(pid)
    row = app.db.one("SELECT name FROM projects WHERE id=?", (pid,))
    out = app.paths.backups / "archives" / f"{''.join(c for c in row['name'] if c.isalnum() or c in ' -_')[:40].strip() or 'project'}_{time.strftime('%Y%m%d-%H%M')}.zip"
    out.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for f in folder.rglob("*"):
            if f.is_file():
                z.write(f, f.relative_to(folder))
    app.db.execute("UPDATE projects SET archived=1 WHERE id=?", (pid,))
    app.log.write("project_archived", files=sum(1 for _ in folder.rglob("*")))
    return out


def delete_project(app, pid: str, also_items: list[str] | None = None) -> dict:
    """Delete a project fully (after its dry run): story, pictures, videos, drafts and exports. Shared library
    items stay; items used only here are deleted only when you said so."""
    folder = app.project_folder(pid)
    plan = project_plan(app, pid)
    if folder and app.paths.inside(folder) and folder.exists():
        shutil.rmtree(folder)
    removed = []
    for iid in also_items or []:
        if iid in {x["id"] for x in plan["only_here"]}:
            app.library.remove(iid)
            removed.append(iid)
    app.db.execute("DELETE FROM item_usage WHERE project_id=?", (pid,))
    app.db.execute("DELETE FROM projects WHERE id=?", (pid,))
    app.log.write("project_deleted", files=plan["files"], items=len(removed))
    return {"deleted_files": plan["files"], "removed_items": len(removed)}
