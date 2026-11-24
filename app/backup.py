"""Backups of what can't be made again, kept on this PC and taking as little space as possible.

What is kept: your projects (stories, storyboards, picks and the panels you kept), your library (characters,
style kits, your own materials, places, voices, designs), Vyru's database and settings. What is left out
because it can be made or fetched again: models, the cache, logs, check runs, contact sheets, exports and
Vyru's own working copies.

How it saves space: every file is stored once by its content (a file that didn't change between backups, or
the same picture in two places, costs nothing more), and text-like files are packed. Old backups are thinned
to 7 daily, 4 weekly and 6 monthly ones, and the whole store stays under the size you set (the oldest go
first; the newest is always kept). If this PC has a second fixed drive with room, the store goes there, so a
failing drive doesn't take your work and its backups together; otherwise it is in C:\\Vyru\\backups\\store.

Restoring never overwrites anything: files come back into a new folder, restored\\<date>.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import os
import shutil
import sys
import time
import zlib
from pathlib import Path

KEEP = {"daily": 7, "weekly": 4, "monthly": 6}
LEFT_OUT_FOLDERS = {"work", "exports", "sheets", "review", "cache", "tmp", "__pycache__"}   # made again on demand
LEFT_OUT_ENDINGS = (".tmp", ".part", ".lock", "-journal", "-wal", "-shm", "_preview.mp4")   # (timeline previews: made again)
PACKED = {".json", ".txt", ".md", ".db", ".sqlite", ".csv", ".srt", ".html", ".svg", ".skp", ".blend", ".obj", ".wav"}
STORE_NAME = "Vyru backups"


# ------------------------------------------------------------------ where

def _local_disk(letter: str) -> bool:
    """A real disk inside this PC: Windows names it \\Device\\HarddiskVolumeN, and it is NTFS or ReFS. Cloud
    drives that look like fixed drives (Google Drive's G:, for one, met on PC one) are not, so nothing is ever
    backed up to a folder that syncs to the internet."""
    import ctypes
    k32 = ctypes.windll.kernel32
    buf = ctypes.create_unicode_buffer(1024)
    if not k32.QueryDosDeviceW(f"{letter}:", buf, 1024) or not buf.value.startswith("\\Device\\HarddiskVolume"):
        return False
    fs = ctypes.create_unicode_buffer(64)
    name = ctypes.create_unicode_buffer(261)
    if not k32.GetVolumeInformationW(f"{letter}:\\", name, 261, None, None, None, fs, 64):
        return False
    return fs.value.upper() in ("NTFS", "REFS")


def _fixed_drives() -> list[Path]:
    """Other disks inside this PC (Windows), largest free space first; never USB sticks, network or cloud drives."""
    if sys.platform != "win32":
        return []
    import ctypes
    import string
    out = []
    mask = ctypes.windll.kernel32.GetLogicalDrives()
    for i, letter in enumerate(string.ascii_uppercase):
        if mask & (1 << i) and letter not in ("A", "B", "C"):
            root = f"{letter}:\\"
            try:
                if ctypes.windll.kernel32.GetDriveTypeW(root) == 3 and _local_disk(letter):
                    out.append(Path(root))
            except OSError:
                continue
    return sorted(out, key=lambda p: -shutil.disk_usage(p).free)


def store_folder(paths, settings) -> Path:
    """Your chosen folder; else a second fixed drive with room; else C:\\Vyru\\backups\\store."""
    chosen = str(settings.get("backup_folder") or "").strip()
    if chosen:
        return Path(chosen)
    need = float(settings.get("backup_limit_gb") or 20) * 1024 ** 3
    for drive in _fixed_drives():
        try:
            if shutil.disk_usage(drive).free > 2 * need:
                (drive / STORE_NAME).mkdir(exist_ok=True)   # (a drive Vyru can't write to is passed over)
                return drive / STORE_NAME
        except OSError:
            continue
    return Path(paths.backups) / "store"


# ------------------------------------------------------------------ what

def _wanted(rel: Path) -> bool:
    parts = set(p.lower() for p in rel.parts[:-1])
    return not (parts & LEFT_OUT_FOLDERS) and not rel.name.lower().endswith(LEFT_OUT_ENDINGS)


def sources(paths) -> list[tuple[str, Path]]:
    """(name in the backup, folder or file) of everything that can't be made again."""
    return [("projects", Path(paths.projects)), ("library", Path(paths.library)), ("data", Path(paths.data))]


def _files(paths):
    for name, base in sources(paths):
        if base.is_file():
            yield f"{name}", base
        elif base.is_dir():
            for f in sorted(base.rglob("*")):
                if f.is_file():
                    rel = f.relative_to(base)
                    if name == "data" and f.name == "vyru.db":
                        continue   # the database is copied safely below, not read while Vyru writes it
                    if _wanted(rel):
                        yield f"{name}/{rel.as_posix()}", f


# ------------------------------------------------------------------ the store

class Store:
    def __init__(self, folder: Path):
        self.folder = Path(folder)
        self.objects = self.folder / "objects"
        self.snapshots = self.folder / "snapshots"

    def ensure(self) -> "Store":
        self.objects.mkdir(parents=True, exist_ok=True)
        self.snapshots.mkdir(parents=True, exist_ok=True)
        return self

    def _object(self, digest: str) -> Path:
        return self.objects / digest[:2] / digest

    def put(self, f: Path) -> tuple[str, int]:
        """Stores a file by its content (once); returns (digest, stored bytes it added, 0 if already there)."""
        h = hashlib.sha256()
        with open(f, "rb") as fh:
            for chunk in iter(lambda: fh.read(1 << 20), b""):
                h.update(chunk)
        digest = h.hexdigest()
        target = self._object(digest)
        if target.exists():
            return digest, 0
        target.parent.mkdir(parents=True, exist_ok=True)
        # a megabyte at a time (a 500 MB video isn't read into memory: code review, 24 Nov 2026)
        packed = f.suffix.lower() in PACKED
        tmp = target.with_suffix(".tmp")
        size = f.stat().st_size
        if packed:
            z = zlib.compressobj(6)
            with open(f, "rb") as src, open(tmp, "wb") as out:
                out.write(b"Z")
                for chunk in iter(lambda: src.read(1 << 20), b""):
                    out.write(z.compress(chunk))
                out.write(z.flush())
            if tmp.stat().st_size - 1 >= size * 0.9:   # hardly smaller: kept as it is
                packed = False
        if not packed:
            with open(f, "rb") as src, open(tmp, "wb") as out:
                out.write(b"R")
                shutil.copyfileobj(src, out, 1 << 20)
        stored = tmp.stat().st_size
        os.replace(tmp, target)
        return digest, stored

    def get(self, digest: str) -> bytes:
        raw = self._object(digest).read_bytes()
        return zlib.decompress(raw[1:]) if raw[:1] == b"Z" else raw[1:]

    def write_to(self, digest: str, dest: Path) -> None:
        """A stored file written back, a megabyte at a time."""
        with open(self._object(digest), "rb") as src, open(dest, "wb") as out:
            kind = src.read(1)
            if kind == b"Z":
                z = zlib.decompressobj()
                for chunk in iter(lambda: src.read(1 << 20), b""):
                    out.write(z.decompress(chunk))
                out.write(z.flush())
            else:
                shutil.copyfileobj(src, out, 1 << 20)

    def list(self) -> list[dict]:
        out = []
        for f in sorted(self.snapshots.glob("*.json")):
            try:
                snap = json.loads(f.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            out.append({"id": f.stem, "when": snap["when"], "files": len(snap["files"]),
                        "bytes": sum(e["size"] for e in snap["files"].values())})
        return out

    def snapshot(self, sid: str) -> dict:
        return json.loads((self.snapshots / f"{sid}.json").read_text(encoding="utf-8"))

    def size(self) -> int:
        return sum(f.stat().st_size for f in self.folder.rglob("*") if f.is_file())

    def drop(self, sid: str) -> None:
        (self.snapshots / f"{sid}.json").unlink(missing_ok=True)

    def collect(self) -> int:
        """Removes stored content no backup refers to any more; returns bytes freed."""
        used = set()
        for s in self.list():
            used.update(e["hash"] for e in self.snapshot(s["id"])["files"].values())
        freed = 0
        for d in self.objects.glob("*"):
            for f in d.glob("*"):
                if f.name not in used:
                    freed += f.stat().st_size
                    f.unlink(missing_ok=True)
        return freed


def _copy_database(paths, work: Path) -> Path | None:
    """A consistent copy of Vyru's database even while Vyru is open (SQLite's own backup)."""
    import sqlite3
    db = Path(paths.database)
    if not db.is_file():
        return None
    out = work / "vyru.db"
    src = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    dst = sqlite3.connect(out)
    try:
        src.backup(dst)
    finally:
        src.close()
        dst.close()
    return out


def keep_which(snaps: list[dict], now: dt.datetime) -> set[str]:
    """7 daily, 4 weekly and 6 monthly backups (the newest of each day, week and month), and always the newest."""
    keep: set[str] = set()
    if not snaps:
        return keep
    newest_first = sorted(snaps, key=lambda s: s["when"], reverse=True)
    keep.add(newest_first[0]["id"])
    for kind, n in KEEP.items():
        seen = []
        for s in newest_first:
            t = dt.datetime.fromisoformat(s["when"])
            key = t.date() if kind == "daily" else tuple(t.isocalendar()[:2]) if kind == "weekly" else (t.year, t.month)
            if key not in seen:
                seen.append(key)
                if len(seen) <= n:
                    keep.add(s["id"])
    return keep


def run(paths, settings, say=None, now: dt.datetime | None = None) -> dict:
    """One backup: new and changed files are stored, old backups thinned, the store kept under its limit."""
    now = now or dt.datetime.now()
    folder = store_folder(paths, settings)
    floor = float(settings.get("low_space_gb") or 50) * 1024 ** 3
    folder.mkdir(parents=True, exist_ok=True)
    if shutil.disk_usage(folder).free < floor:
        return {"ok": False, "why": f"Not backed up: less than {settings.get('low_space_gb')} GB free on that drive.",
                "folder": str(folder)}
    store = Store(folder).ensure()
    t0 = time.time()
    files, added, new_files = {}, 0, 0
    work = Path(paths.cache) / "backup"
    work.mkdir(parents=True, exist_ok=True)
    try:
        db = _copy_database(paths, work)
        todo = list(_files(paths)) + ([("data/vyru.db", db)] if db else [])
        for name, f in todo:
            try:
                st = f.stat()
                digest, n = store.put(f)
            except OSError:
                continue   # a file in use or gone since: the next backup takes it
            files[name] = {"hash": digest, "size": st.st_size, "mtime": int(st.st_mtime)}
            added += n
            new_files += n > 0
    finally:
        shutil.rmtree(work, ignore_errors=True)
    sid = now.strftime("%Y%m%d-%H%M%S")
    (store.snapshots / f"{sid}.json").write_text(json.dumps({"when": now.isoformat(timespec="seconds"),
                                                             "files": files}), encoding="utf-8")
    snaps = store.list()
    keep = keep_which(snaps, now)
    for s in snaps:
        if s["id"] not in keep:
            store.drop(s["id"])
    freed = store.collect()
    limit = float(settings.get("backup_limit_gb") or 20) * 1024 ** 3
    dropped_for_size = 0
    while store.size() > limit:
        older = sorted(store.list(), key=lambda s: s["when"])[:-1]   # the newest always stays
        if not older:
            break
        store.drop(older[0]["id"])
        freed += store.collect()
        dropped_for_size += 1
    result = {"ok": True, "id": sid, "folder": str(folder), "files": len(files), "new_or_changed": new_files,
              "added_bytes": added, "freed_bytes": freed, "store_bytes": store.size(), "backups": len(store.list()),
              "dropped_for_size": dropped_for_size, "seconds": round(time.time() - t0, 1)}
    (folder / "last.json").write_text(json.dumps(result), encoding="utf-8")
    if say:
        say(f"Backed up {len(files)} files ({new_files} new or changed, {added / 1e6:.1f} MB added) to {folder}.")
    return result


def last(paths, settings) -> dict | None:
    try:
        return json.loads((store_folder(paths, settings) / "last.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def due(paths, settings, now: float | None = None) -> bool:
    """A daily backup is due (backups on and the last one more than a day ago)."""
    if settings.get("backups") != "daily":
        return False
    done = last(paths, settings)
    if not done or not done.get("ok"):
        return True
    try:
        when = dt.datetime.strptime(done["id"], "%Y%m%d-%H%M%S").timestamp()
    except (KeyError, ValueError):
        return True
    return (now or time.time()) - when >= 20 * 3600


def restore(paths, settings, sid: str, only: str | None = None) -> Path:
    """Brings a backup (or the files under one path of it) back into a new folder; nothing is overwritten."""
    store = Store(store_folder(paths, settings))
    snap = store.snapshot(sid)
    out = Path(paths.root) / "restored" / sid
    n = 1
    while out.exists():
        out = Path(paths.root) / "restored" / f"{sid}-{n}"
        n += 1
    for name, e in snap["files"].items():
        if only and not (name == only or name.startswith(only.rstrip("/") + "/")):
            continue
        target = out / name
        target.parent.mkdir(parents=True, exist_ok=True)
        store.write_to(e["hash"], target)
        os.utime(target, (e["mtime"], e["mtime"]))
    return out
