"""Uploads up to 500 MB, sent in pieces with progress (decided 23 Nov 2026).

Pictures, videos and sounds you upload go into the open project (else My stuff) as items, so Fix, Extend,
Animate and Carry on work on them. A novel goes into its book's imports. The date a photo or clip was taken is
read from the file; files sent together are kept together (one batch). Big videos get a light preview copy for
smooth playback; it is only ever cleared by Cleanup's "Free up".
"""
from __future__ import annotations

import json
import re
import secrets
import shutil
import subprocess
import time
from pathlib import Path

MAX_BYTES = 500 * 1024 * 1024
PIECE = 8 * 1024 * 1024
PICTURES = (".png", ".jpg", ".jpeg", ".webp", ".bmp", ".gif", ".heic")
VIDEOS = (".mp4", ".mov", ".webm", ".mkv", ".avi", ".m4v")
SOUNDS = (".wav", ".mp3", ".m4a", ".ogg", ".flac", ".aac")
DOCS = (".docx", ".txt", ".md", ".pdf")
PREVIEW_OVER = 150 * 1024 * 1024   # a light copy for videos bigger than this (or wider than 1920)


class UploadError(ValueError):
    pass


def _safe(name: str) -> str:
    return re.sub(r"[^\w.\- ]+", "_", Path(str(name or "upload")).name)[:120].strip() or "upload"


def _incoming(app) -> Path:
    d = app.paths.cache / "incoming"
    d.mkdir(parents=True, exist_ok=True)
    return d


def start(app, name: str, size: int, project: str | None, purpose: str = "", batch: str = "") -> dict:
    name = _safe(name)
    suffix = Path(name).suffix.lower()
    if suffix not in PICTURES + VIDEOS + SOUNDS + DOCS:
        raise UploadError("Vyru takes pictures, videos, sounds, or a novel as Word (.docx), text or PDF.")
    if int(size or 0) > MAX_BYTES:
        raise UploadError("That file is bigger than 500 MB. Make a shorter or smaller copy first.")
    if int(size or 0) <= 0:
        raise UploadError("That file is empty.")
    uid = secrets.token_hex(8)
    meta = {"name": name, "size": int(size), "project": project or None, "purpose": purpose, "received": 0,
            "batch": str(batch or "")[:24], "started": time.time()}
    (_incoming(app) / f"{uid}.json").write_text(json.dumps(meta), encoding="utf-8")
    (_incoming(app) / f"{uid}.part").write_bytes(b"")
    return {"upload": uid, "piece": PIECE}


def _meta(app, uid: str) -> tuple[dict, Path, Path]:
    uid = "".join(c for c in str(uid) if c.isalnum())[:32]
    m, part = _incoming(app) / f"{uid}.json", _incoming(app) / f"{uid}.part"
    if not m.is_file() or not part.is_file():
        raise UploadError("That upload was stopped. Start it again.")
    return json.loads(m.read_text(encoding="utf-8")), m, part


def piece(app, uid: str, offset: int, data: bytes) -> dict:
    meta, m, part = _meta(app, uid)
    have = part.stat().st_size
    if int(offset) != have:   # a piece sent twice or out of order: say where to carry on
        return {"received": have}
    if have + len(data) > meta["size"]:
        raise UploadError("More arrived than the file's size.")
    with open(part, "ab") as f:
        f.write(data)
    meta["received"] = have + len(data)
    m.write_text(json.dumps(meta), encoding="utf-8")
    return {"received": meta["received"]}


def taken_at(path: Path) -> float | None:
    """When a photo or clip was taken, from the file itself (EXIF, or the video's creation time)."""
    suffix = path.suffix.lower()
    try:
        if suffix in PICTURES:
            from PIL import Image
            with Image.open(path) as im:
                exif = im.getexif()
                raw = exif.get_ifd(0x8769).get(36867) or exif.get(306)   # DateTimeOriginal, else DateTime
            if raw:
                return time.mktime(time.strptime(str(raw).strip()[:19], "%Y:%m:%d %H:%M:%S"))
        if suffix in VIDEOS:
            info = _probe_json(path)
            raw = ((info.get("format") or {}).get("tags") or {}).get("creation_time")
            if raw:
                return time.mktime(time.strptime(raw[:19], "%Y-%m-%dT%H:%M:%S"))
    except Exception:  # noqa: BLE001 — no date is fine
        return None
    return None


def finish(app, uid: str) -> dict:
    from .library import MY_STUFF
    meta, m, part = _meta(app, uid)
    if part.stat().st_size != meta["size"]:
        raise UploadError("The file didn't arrive in one piece. Try again.")
    name, suffix = meta["name"], Path(meta["name"]).suffix.lower()
    pid = meta.get("project") or MY_STUFF
    if not app.db.one("SELECT 1 FROM projects WHERE id=? AND deleted_at=0", (pid,)):
        pid = MY_STUFF
    folder = app.project_folder(pid) or app.paths.data / "uploads"
    if suffix in DOCS:
        target_dir = folder / "story" / "imports"
    else:
        target_dir = folder / "uploads"
    target_dir.mkdir(parents=True, exist_ok=True)
    target = target_dir / name
    n = 1
    while target.exists():
        target = target_dir / f"{Path(name).stem}-{n}{Path(name).suffix}"
        n += 1
    shutil.move(str(part), str(target))
    m.unlink(missing_ok=True)
    out = {"path": str(target), "name": target.name, "bytes": meta["size"], "project": pid}
    if suffix in DOCS:
        return out
    role = "image" if suffix in PICTURES else "video" if suffix in VIDEOS else "audio"
    files = {role: [str(target)]}
    if role == "video":   # a still to show on its tile and to start edits from
        still = _still(target)
        if still:
            files["image"] = [str(still)]
    taken = taken_at(target)
    data = {"uploaded": True, "original_name": name, "bytes": meta["size"]}
    if taken:
        data["taken"] = taken
    if meta.get("batch"):
        data["batch"] = meta["batch"]
    tags = ["uploaded", {"image": "picture", "video": "video", "audio": "audio"}[role]]
    iid = app.library.add("result", Path(name).stem[:80], data=data, recipe={"uploaded": name}, tags=tags,
                          files=files, project_id=pid)
    out["item"] = iid
    if role == "video" and needs_preview(target):
        out["preview"] = app.jobs.create("Light copy for smooth playback", [{"name": "Light copy", "block": "media.preview",
                                         "params": {"item": iid}}], "light", project_id=pid, start_now=True)
        app.runner.publish_job(out["preview"])
    if role == "video" and meta.get("purpose") != "look":
        from .video_cast import find_soon
        find_soon(app, iid)   # the faces strip is ready when you open the video (the UI build of 26 Nov 2026)
    app.log.write("uploaded", kind=role, bytes=meta["size"])
    return out


def stop(app, uid: str) -> None:
    try:
        meta, m, part = _meta(app, uid)
    except UploadError:
        return
    m.unlink(missing_ok=True)
    part.unlink(missing_ok=True)


def _probe_json(path: Path) -> dict:
    from .media import ffmpeg_exe
    try:
        exe = ffmpeg_exe(None, "ffprobe")
        out = subprocess.run([exe, "-v", "error", "-show_entries", "format_tags=creation_time:stream=width,height",
                              "-of", "json", str(path)], capture_output=True, text=True, timeout=60, **_hidden())
        return json.loads(out.stdout or "{}")
    except Exception:  # noqa: BLE001
        return {}


def _still(video: Path) -> Path | None:
    from .media import ffmpeg_exe
    try:
        exe = ffmpeg_exe()
    except Exception:  # noqa: BLE001
        return None
    out = video.with_suffix(".still.jpg")
    try:
        subprocess.run([exe, "-y", "-loglevel", "error", "-ss", "0.5", "-i", str(video), "-frames:v", "1", "-q:v", "3",
                        str(out)], capture_output=True, timeout=60, **_hidden())
    except (OSError, subprocess.SubprocessError):
        return None
    return out if out.is_file() else None


def _hidden() -> dict:
    import os
    return {"creationflags": 0x08000000} if os.name == "nt" else {}


def needs_preview(video: Path) -> bool:
    try:
        if video.stat().st_size > PREVIEW_OVER:
            return True
        info = _probe_json(video)
        return any((s.get("width") or 0) > 1920 for s in info.get("streams") or [])
    except Exception:  # noqa: BLE001
        return False


def make_preview(app, iid: str) -> Path | None:
    """A 720p copy for smooth playback in the editor (veryfast); kept until Cleanup's Free up clears it."""
    from .media import ffmpeg_exe
    item = app.library.get(iid)
    src = Path((item or {}).get("files", {}).get("video", [""])[0])
    if not item or not src.is_file():
        return None
    exe = ffmpeg_exe(app)
    out_dir = app.paths.cache / "previews"
    out_dir.mkdir(parents=True, exist_ok=True)
    out = out_dir / f"{iid}.mp4"
    subprocess.run([exe, "-y", "-loglevel", "error", "-i", str(src), "-vf", "scale=-2:720", "-c:v", "libx264",
                    "-preset", "veryfast", "-crf", "26", "-c:a", "aac", "-b:a", "128k", str(out)],
                   capture_output=True, timeout=3600, **_hidden())
    if out.is_file():
        app.library.set_files(iid, "preview", [str(out)])
        return out
    return None


def previews(app) -> list[dict]:
    d = app.paths.cache / "previews"
    return [{"path": str(f), "bytes": f.stat().st_size} for f in d.glob("*.mp4")] if d.is_dir() else []


def free_previews(app) -> int:
    """Only Cleanup's Free up calls this: the light copies go (the originals stay)."""
    n = 0
    for p in previews(app):
        f = Path(p["path"])
        iid = f.stem
        try:
            item = app.library.get(iid)
            if item and item["files"].get("preview"):
                app.db.execute("DELETE FROM item_files WHERE item_id=? AND role='preview'", (iid,))
        except Exception:  # noqa: BLE001
            pass
        f.unlink(missing_ok=True)
        n += p["bytes"]
    return n


def stale_incoming(app, older_hours: float = 24) -> int:
    """Pieces of uploads that were never finished, after a day."""
    cutoff = time.time() - older_hours * 3600
    n = 0
    for f in _incoming(app).glob("*"):
        if f.stat().st_mtime < cutoff:
            f.unlink(missing_ok=True)
            n += 1
    return n
