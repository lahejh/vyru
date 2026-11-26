"""Projects are folders (decided 23 Nov 2026).

Everything made or uploaded lands in the open project, else in My stuff (a normal folder). A book is a project of
the kind "book" (it shows under Books and under Projects). A project can be private (out of Home, search, covers
and prompt history), packed away (zipped small, space freed, unpacked on request) or deleted by typing its name:
then it and what only it holds wait in Recently deleted for 3 days.
"""
from __future__ import annotations

import json
import os
import secrets
import shutil
import time
import zipfile
from pathlib import Path

from .library import BIN_DAYS, MY_STUFF, SHARED_KINDS

PICTURE_EXT = (".png", ".jpg", ".jpeg", ".webp")


class ProjectError(ValueError):
    """A plain sentence for the page."""


def ensure_my_stuff(app) -> str:
    if not app.db.one("SELECT 1 FROM projects WHERE id=?", (MY_STUFF,)):
        folder = secrets.token_hex(8)
        (app.paths.projects / folder).mkdir(parents=True, exist_ok=True)
        app.db.execute("INSERT INTO projects(id, name, folder, created, kind, updated) VALUES (?,?,?,?,?,?)",
                       (MY_STUFF, "My stuff", folder, time.time(), "folder", time.time()))
    return MY_STUFF


def migrate(app) -> dict:
    """Once, after the update: every item gets its project (from where it was used or where its file is, else My
    stuff), books are marked as books, the starter materials become built-ins, deletions get their date."""
    if app.db.one("SELECT value FROM meta WHERE key='projects_v2'"):
        return {}
    ensure_my_stuff(app)
    folders = {r["folder"]: r["id"] for r in app.db.query("SELECT id, folder FROM projects")}
    moved = 0
    for r in app.db.query("SELECT id, kind FROM items WHERE project_id IS NULL"):
        if r["kind"] in SHARED_KINDS:
            continue
        pid = None
        use = app.db.one("SELECT project_id FROM item_usage WHERE item_id=? ORDER BY project_id", (r["id"],))
        if use and app.db.one("SELECT 1 FROM projects WHERE id=?", (use["project_id"],)):
            pid = use["project_id"]
        if not pid:
            for f in app.db.query("SELECT path FROM item_files WHERE item_id=?", (r["id"],)):
                parts = Path(f["path"]).parts
                for i, part in enumerate(parts[:-1]):
                    if part.lower() == "projects" and i + 1 < len(parts) and parts[i + 1] in folders:
                        pid = folders[parts[i + 1]]
                        break
                if pid:
                    break
        app.db.execute("UPDATE items SET project_id=? WHERE id=?", (pid or MY_STUFF, r["id"]))
        moved += 1
    books = 0
    for p in app.db.query("SELECT id, folder FROM projects WHERE id<>?", (MY_STUFF,)):
        story = app.paths.projects / p["folder"] / "story"
        has = (story / "chapters").is_dir() and any((story / "chapters").glob("*.json"))
        if not has and (story / "story.json").is_file():
            try:
                has = bool((json.loads((story / "story.json").read_text(encoding="utf-8")) or {}).get("premise"))
            except (OSError, ValueError):
                has = False
        if has:
            app.db.execute("UPDATE projects SET kind='book' WHERE id=?", (p["id"],))
            books += 1
    app.db.execute("UPDATE items SET builtin=1 WHERE kind='material' AND tags LIKE '%\"starter\"%'")
    app.db.execute("UPDATE items SET deleted_at=updated WHERE deleted=1 AND deleted_at=0")
    app.db.execute("UPDATE projects SET updated=created WHERE updated=0")
    # search reads your words too now: index every item again
    for r in app.db.query("SELECT id FROM items WHERE deleted=0"):
        item = app.library.get(r["id"])
        if item:
            with app.db.transaction() as db:
                app.library._reindex(db, item["id"], item["name"], item["tags"], item["data"], item["recipe"])
    app.db.execute("INSERT OR REPLACE INTO meta(key, value) VALUES ('projects_v2', ?)", (str(time.time()),))
    app.log.write("projects_migrated", items=moved, books=books)
    return {"items": moved, "books": books}


# ----------------------------------------------------------------- looking at projects

def _row(app, pid: str, deleted: bool = False):
    row = app.db.one("SELECT * FROM projects WHERE id=?" + ("" if deleted else " AND deleted_at=0"), (pid,))
    if not row:
        raise ProjectError("That project isn't there any more.")
    return row


def folder_of(app, pid: str) -> Path:
    return app.paths.projects / _row(app, pid, deleted=True)["folder"]


def _files(app, pid: str) -> list[Path]:
    """Every file the project holds: its folder, plus its items' files kept elsewhere (counted once)."""
    seen: dict[str, Path] = {}
    folder = folder_of(app, pid)
    if folder.is_dir():
        for f in folder.rglob("*"):
            if f.is_file():
                seen[str(f.resolve())] = f
    for r in app.db.query("SELECT f.path FROM item_files f JOIN items i ON i.id=f.item_id "
                          "WHERE i.project_id=? AND i.deleted=0", (pid,)):
        p = Path(r["path"])
        try:
            if p.is_file() and app.paths.inside(p):
                seen.setdefault(str(p.resolve()), p)
        except OSError:
            continue
    return list(seen.values())


def size(app, pid: str) -> int:
    total = 0
    for f in _files(app, pid):
        try:
            total += f.stat().st_size
        except OSError:
            pass
    return total


def cover(app, pid: str, row=None) -> str | None:
    """The cover: the one you picked, else the newest picture in it. Private projects show no picture."""
    row = row or _row(app, pid)
    if row["private"]:
        return None
    if row["cover"] and app.db.one("SELECT 1 FROM items WHERE id=? AND deleted=0", (row["cover"],)):
        return row["cover"]
    for r in app.db.query("SELECT i.id FROM items i JOIN item_files f ON f.item_id=i.id WHERE i.project_id=? AND "
                          "i.deleted=0 AND f.role IN ('image','sheet','view') ORDER BY i.updated DESC LIMIT 20", (pid,)):
        return r["id"]
    return None


def card(app, pid: str, with_size: bool = True) -> dict:
    row = _row(app, pid)
    n = app.db.one("SELECT COUNT(*) n FROM items WHERE project_id=? AND deleted=0 AND (stack IS NULL OR chosen>0)",
                   (pid,))["n"]
    last = app.db.one("SELECT MAX(updated) t FROM items WHERE project_id=? AND deleted=0", (pid,))["t"]
    out = {"id": pid, "name": row["name"], "kind": row["kind"], "private": bool(row["private"]),
           "packed": bool(row["archived"]), "items": n, "cover": cover(app, pid, row), "created": row["created"],
           "updated": max(row["updated"] or 0, last or 0, row["created"]), "my_stuff": pid == MY_STUFF}
    # what you see in it, counted the way you see it: pictures and the like, plus videos (the UI check of 26 Nov 2026:
    # "0 things · 231 MB")
    try:
        from .timeline import Timeline
        out["videos"] = sum(1 for v in Timeline.all(app, pid) if v.get("clips"))
    except Exception:  # noqa: BLE001
        out["videos"] = 0
    out["things"] = n + out["videos"]
    if row["kind"] == "book":
        try:
            store = app.story(pid)
            nums = store.chapter_numbers()
            out["chapters"] = len(nums)
            sts = [store.status(k) for k in nums]
            out["words"] = sum(int(x.get("words") or 0) for x in sts)
            out["imported"] = any(x.get("source") == "imported" for x in sts)
            if not out["cover"] and not row["private"]:   # a book's cover: one of its characters' sheets
                for c in store.cast():
                    if c.get("library_id") and app.db.one("SELECT 1 FROM items WHERE id=? AND deleted=0", (c["library_id"],)):
                        out["cover"] = c["library_id"]
                        break
        except (KeyError, OSError, ValueError):
            out["chapters"], out["words"] = 0, 0
    if with_size:
        out["bytes"] = size(app, pid)
    if row["archived"]:
        out["packed_file"] = json.loads(row["settings"] or "{}").get("packed")
    return out


def listing(app, kind: str | None = None, packed: bool = False) -> list[dict]:
    ensure_my_stuff(app)
    sql = "SELECT id FROM projects WHERE deleted_at=0 AND archived=?"
    args: list = [int(packed)]
    if kind:
        sql += " AND kind=?"
        args.append(kind)
    cards = [card(app, r["id"]) for r in app.db.query(sql, args)]
    cards.sort(key=lambda c: (not c["my_stuff"] if kind is None else 0, -c["updated"]))
    if kind is None:   # My stuff after the most recent work, so your projects come first
        mine = [c for c in cards if c["my_stuff"]]
        cards = [c for c in cards if not c["my_stuff"]] + mine
    return cards


# ----------------------------------------------------------------- changing projects

def create(app, name: str, kind: str = "folder", private: bool = False) -> str:
    name = str(name or "").strip()[:80]
    if not name:
        raise ProjectError("Give the project a name.")
    if kind not in ("folder", "book"):
        kind = "folder"
    pid = app.create_project(name)
    app.db.execute("UPDATE projects SET kind=?, private=?, updated=? WHERE id=?", (kind, int(bool(private)), time.time(), pid))
    return pid


def update(app, pid: str, name: str | None = None, private: bool | None = None, cover_item: str | None = None,
           kind: str | None = None) -> dict:
    _row(app, pid)
    if kind in ("folder", "book") and pid != MY_STUFF:
        app.db.execute("UPDATE projects SET kind=? WHERE id=?", (kind, pid))
    if name is not None:
        name = str(name).strip()[:80]
        if not name:
            raise ProjectError("Give the project a name.")
        app.db.execute("UPDATE projects SET name=? WHERE id=?", (name, pid))
    if private is not None:
        app.db.execute("UPDATE projects SET private=? WHERE id=?", (int(bool(private)), pid))
    if cover_item is not None:
        app.db.execute("UPDATE projects SET cover=? WHERE id=?", (str(cover_item), pid))
    app.db.execute("UPDATE projects SET updated=? WHERE id=?", (time.time(), pid))
    return card(app, pid)


def delete(app, pid: str, typed: str) -> dict:
    """Deleting a whole project needs its name typed. It and what only it holds go to Recently deleted
    (3 days); shared things it used stay."""
    row = _row(app, pid)
    if pid == MY_STUFF:
        raise ProjectError("My stuff is where things land when no project is open, so it can't be deleted. "
                           "Delete what's in it instead.")
    if " ".join(str(typed or "").split()).casefold() != " ".join(row["name"].split()).casefold():
        raise ProjectError(f"Type the project's name exactly ({row['name']}) to delete it.")
    now = time.time()
    n = 0
    for r in app.db.query("SELECT id, locked FROM items WHERE project_id=? AND deleted=0", (pid,)):
        app.db.execute("UPDATE items SET deleted=1, deleted_at=?, updated=? WHERE id=?", (now, now, r["id"]))
        app.db.execute("DELETE FROM items_fts WHERE id=?", (r["id"],))
        n += 1
    app.db.execute("UPDATE projects SET deleted_at=? WHERE id=?", (now, pid))
    # its videos in progress go with it (a real report, 24 Nov 2026: a video of a deleted project still played)
    from .bin import delete_video
    from .timeline import Timeline
    videos = 0
    for v in Timeline.all(app, pid, with_deleted_projects=True):
        try:
            delete_video(app, v["id"], with_project=pid)
            videos += 1
        except KeyError:
            continue
    # and what was still being made for it stops (it would land in a project that's gone)
    stopped = 0
    for r in app.db.query("SELECT id FROM jobs WHERE project_id=? AND state IN ('queued','running','waiting','paused')", (pid,)):
        app.runner.stop_job(r["id"])
        stopped += 1
    app.log.write("project_to_bin", items=n, videos=videos, jobs_stopped=stopped)
    return {"items": n, "name": row["name"], "videos": videos, "jobs": stopped}


def restore(app, pid: str) -> bool:
    row = app.db.one("SELECT * FROM projects WHERE id=? AND deleted_at>0", (pid,))
    if not row:
        return False
    for r in app.db.query("SELECT id FROM items WHERE project_id=? AND deleted=1 AND deleted_at>=?",
                          (pid, row["deleted_at"] - 1)):
        app.db.execute("UPDATE items SET deleted=0, deleted_at=0 WHERE id=?", (r["id"],))
        item = app.library.get(r["id"])
        with app.db.transaction() as db:
            app.library._reindex(db, item["id"], item["name"], item["tags"], item["data"], item["recipe"])
    app.db.execute("UPDATE projects SET deleted_at=0, updated=? WHERE id=?", (time.time(), pid))
    from .bin import restore_project_videos
    restore_project_videos(app, pid)
    return True


def deleted(app) -> list[dict]:
    return [{"id": r["id"], "name": r["name"], "kind": r["kind"], "deleted_at": r["deleted_at"]}
            for r in app.db.query("SELECT * FROM projects WHERE deleted_at>0 ORDER BY deleted_at DESC")]


def forget(app, pid: str) -> int:
    """Delete for good: its folder and its items' files (only those no other item uses)."""
    row = app.db.one("SELECT * FROM projects WHERE id=? AND deleted_at>0", (pid,))
    if not row:
        return 0
    ids = [r["id"] for r in app.db.query("SELECT id FROM items WHERE project_id=? AND deleted=1", (pid,))]
    files = app.library._free(ids, app.paths.root)
    folder = app.paths.projects / row["folder"]
    if folder.is_dir() and app.paths.inside(folder):
        files += sum(1 for f in folder.rglob("*") if f.is_file())
        shutil.rmtree(folder, ignore_errors=True)
    app.db.execute("DELETE FROM item_usage WHERE project_id=?", (pid,))
    app.db.execute("DELETE FROM projects WHERE id=?", (pid,))
    from .bin import forget_project_videos
    files += forget_project_videos(app, pid)
    app.log.write("project_deleted", files=files)
    return files


def purge(app, older_days: float = BIN_DAYS) -> int:
    cutoff = time.time() - older_days * 86400
    return sum(forget(app, r["id"]) or 1 for r in app.db.query(
        "SELECT id FROM projects WHERE deleted_at>0 AND deleted_at<?", (cutoff,)))


# ----------------------------------------------------------------- pack away (archive) and unpack

def _same_file_key(path) -> str:
    """One spelling for a file however it was written (slashes, letter case on Windows, "..", relative)."""
    p = Path(path)
    try:
        p = p.resolve()
    except OSError:
        p = p.absolute()
    return os.path.normcase(str(p))


def _used_elsewhere(app, pid: str) -> set[str]:
    """Files something outside this project still uses: items of other projects and of the Shared area, and clips
    in other projects' videos (also videos in Recently deleted, which can come back)."""
    keys = {_same_file_key(r["path"]) for r in app.db.query(
        "SELECT f.path FROM item_files f JOIN items i ON i.id=f.item_id WHERE i.deleted=0 AND "
        "(i.project_id IS NULL OR i.project_id<>?)", (pid,))}
    for folder in (app.paths.data / "timelines", app.paths.data / "deleted" / "timelines"):
        for f in (folder.glob("*.json") if folder.is_dir() else []):
            try:
                d = json.loads(f.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            if (d.get("project_id") or MY_STUFF) == pid:
                continue
            keys |= {_same_file_key(c["src"]) for t in d.get("tracks", []) for c in t.get("clips", []) if c.get("src")}
    return keys


def pack_away(app, pid: str) -> dict:
    """Pack a finished project into one zip on this PC and free the space it took. Nothing is deleted until the
    zip has been read back complete. Unpack brings every file back to where it was."""
    row = _row(app, pid)
    if pid == MY_STUFF:
        raise ProjectError("My stuff can't be packed away.")
    files = _files(app, pid)
    # a file something else also uses stays where it is: compared in one spelling (the code review of 24 Nov 2026
    # found paths written two ways slipping through, so a shared file could be packed and removed)
    elsewhere = _used_elsewhere(app, pid)
    files = [f for f in files if _same_file_key(f) not in elsewhere]
    safe = "".join(c for c in row["name"] if c.isalnum() or c in " -_")[:40].strip() or "project"
    out = app.paths.backups / "packed" / f"{safe}_{time.strftime('%Y%m%d-%H%M')}.zip"
    out.parent.mkdir(parents=True, exist_ok=True)
    manifest = []
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED, allowZip64=True) as z:
        for k, f in enumerate(files):
            arc = f"files/{k:06d}{f.suffix}"
            z.write(f, arc)
            manifest.append({"arc": arc, "path": str(f), "bytes": f.stat().st_size})
        z.writestr("manifest.json", json.dumps({"project": pid, "name": row["name"], "files": manifest}, indent=1))
    with zipfile.ZipFile(out) as z:   # read it back before anything is removed
        if z.testzip() is not None or len(z.namelist()) != len(manifest) + 1:
            out.unlink(missing_ok=True)
            raise ProjectError("The packed copy didn't check out, so nothing was removed. Try again.")
    freed = 0
    for m in manifest:
        p = Path(m["path"])
        if app.paths.inside(p) and p.is_file():
            freed += m["bytes"]
            p.unlink()
    settings = json.loads(row["settings"] or "{}")
    settings["packed"] = str(out)
    app.db.execute("UPDATE projects SET archived=1, settings=? WHERE id=?", (json.dumps(settings), pid))
    app.log.write("project_packed", files=len(manifest), freed=freed)
    return {"file": str(out), "freed": freed, "files": len(manifest)}


def unpack(app, pid: str) -> dict:
    row = app.db.one("SELECT * FROM projects WHERE id=? AND archived=1", (pid,))
    if not row:
        raise ProjectError("That project isn't packed away.")
    settings = json.loads(row["settings"] or "{}")
    src = Path(settings.get("packed") or "")
    if not src.is_file():
        raise ProjectError(f"The packed file isn't there any more ({src.name or 'unknown'}).")
    n = 0
    with zipfile.ZipFile(src) as z:
        manifest = json.loads(z.read("manifest.json"))
        for m in manifest["files"]:
            dest = Path(m["path"])
            if not app.paths.inside(dest) or ".." in Path(m["arc"]).parts:
                continue
            dest.parent.mkdir(parents=True, exist_ok=True)
            with z.open(m["arc"]) as a, open(dest, "wb") as b:
                shutil.copyfileobj(a, b)
            n += 1
    settings.pop("packed", None)
    app.db.execute("UPDATE projects SET archived=0, settings=?, updated=? WHERE id=?", (json.dumps(settings), time.time(), pid))
    src.unlink()
    return {"files": n}


def biggest(app, n: int = 5) -> list[dict]:
    cards = [card(app, r["id"]) for r in app.db.query("SELECT id FROM projects WHERE deleted_at=0 AND archived=0")]
    return sorted(cards, key=lambda c: -c.get("bytes", 0))[:n]
