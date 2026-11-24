"""Recently deleted (decided 23 Nov 2026): everything you delete waits here 3 days, then its files are freed.

Empty clears it now; Delete for good clears one thing now; Shift+Delete on the page skips it. Kept here:
library items (pictures, clips, sounds, characters …), whole projects and books, videos in progress, and chapters
a book was rewound past.
"""
from __future__ import annotations

import json
import shutil
import time
from pathlib import Path

from . import projects
from .library import BIN_DAYS


def _videos_bin(app) -> Path:
    return app.paths.data / "deleted" / "timelines"


def _chapters_bin(app, pid: str) -> Path | None:
    folder = app.project_folder(pid)
    return (folder / "story" / "deleted") if folder else None


def delete_video(app, tid: str, with_project: str | None = None) -> None:
    """A video in progress into Recently deleted (its clips stay where they are). with_project: it went with its
    project, so it's shown with the project and comes back with it."""
    tid = "".join(c for c in str(tid) if c.isalnum())
    folder = app.paths.data / "timelines"
    src = folder / f"{tid}.json"
    if not src.is_file():
        raise KeyError(tid)
    from .videos import pending   # what was still being made for it stops too (deleted means deleted)
    for p in pending(app, tid):
        app.runner.stop_job(p["job"])
    dest = _videos_bin(app)
    dest.mkdir(parents=True, exist_ok=True)
    for f in folder.glob(f"{tid}*"):
        shutil.move(str(f), str(dest / f.name))
    (dest / f"{tid}.deleted").write_text(str(time.time()), encoding="utf-8")
    if with_project:
        (dest / f"{tid}.project").write_text(with_project, encoding="utf-8")


def _with_project(app, tid: str) -> str | None:
    f = _videos_bin(app) / f"{tid}.project"
    return f.read_text(encoding="utf-8").strip() if f.is_file() else None


def restore_project_videos(app, pid: str) -> int:
    d = _videos_bin(app)
    n = 0
    for mark in (d.glob("*.project") if d.is_dir() else []):
        if mark.read_text(encoding="utf-8").strip() == pid:
            mark.unlink(missing_ok=True)
            n += _restore_video(app, mark.stem)
    return n


def forget_project_videos(app, pid: str) -> int:
    d = _videos_bin(app)
    n = 0
    for mark in (list(d.glob("*.project")) if d.is_dir() else []):
        if mark.read_text(encoding="utf-8").strip() == pid:
            n += _forget_video(app, mark.stem)
    return n


def _deleted_videos(app) -> list[dict]:
    out = []
    d = _videos_bin(app)
    if not d.is_dir():
        return out
    for mark in d.glob("*.deleted"):
        tid = mark.stem
        try:
            data = json.loads((d / f"{tid}.json").read_text(encoding="utf-8"))
            when = float(mark.read_text(encoding="utf-8") or 0)
        except (OSError, ValueError):
            continue
        if _with_project(app, tid):
            continue   # shown (and brought back) with its project
        out.append({"id": tid, "name": data.get("name", "Video"), "deleted_at": when, "project_id": data.get("project_id")})
    return sorted(out, key=lambda x: -x["deleted_at"])


def _restore_video(app, tid: str) -> bool:
    d = _videos_bin(app)
    if not (d / f"{tid}.deleted").is_file():
        return False
    folder = app.paths.data / "timelines"
    folder.mkdir(parents=True, exist_ok=True)
    (d / f"{tid}.deleted").unlink()
    for f in d.glob(f"{tid}*"):
        shutil.move(str(f), str(folder / f.name))
    return True


def _forget_video(app, tid: str) -> int:
    d = _videos_bin(app)
    n = 0
    for f in d.glob(f"{tid}*"):
        f.unlink(missing_ok=True)
        n += 1
    return n


def _deleted_chapters(app) -> list[dict]:
    out = []
    for r in app.db.query("SELECT id, name, folder FROM projects WHERE deleted_at=0 AND kind='book'"):
        d = app.paths.projects / r["folder"] / "story" / "deleted"
        if not d.is_dir():
            continue
        for batch in d.iterdir():
            meta = batch / "removed.json"
            if not meta.is_file():
                continue
            try:
                m = json.loads(meta.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            ch = m.get("chapters") or []
            label = f"Chapter {ch[0]}" if len(ch) == 1 else f"Chapters {ch[0]}–{ch[-1]}" if ch else "Chapters"
            out.append({"id": f"{r['id']}:{batch.name}", "name": f"{label} of {r['name']}", "deleted_at": m.get("at", 0)})
    return out


def listing(app) -> dict:
    """What's in Recently deleted, newest first, with how long each still waits."""
    items = [{"id": i["id"], "name": i["name"], "kind": i["kind"], "deleted_at": i["deleted_at"],
              "project_id": i.get("project_id"), "has_picture": bool(set(i["files"]) & {"image", "sheet", "view", "albedo", "sample"})}
             for i in app.library.recently_deleted()]
    gone_projects = projects.deleted(app)
    in_gone = {p["id"] for p in gone_projects}
    items = [i for i in items if i["project_id"] not in in_gone]   # shown with their project
    now = time.time()
    rows = ([{**i, "type": "item"} for i in items] + [{**p, "type": "project"} for p in gone_projects]
            + [{**v, "type": "video"} for v in _deleted_videos(app)] + [{**c, "type": "chapters"} for c in _deleted_chapters(app)])
    for r in rows:
        r["days_left"] = max(0.0, round(BIN_DAYS - (now - (r.get("deleted_at") or now)) / 86400, 1))
    rows.sort(key=lambda r: -(r.get("deleted_at") or 0))
    return {"days": BIN_DAYS, "rows": rows}


def restore(app, rows: list[dict]) -> int:
    from .story.store import StoryStore
    n = 0
    for r in rows:
        kind, rid = r.get("type"), str(r.get("id") or "")
        if kind == "item":
            n += app.library.restore(rid)
        elif kind == "project":
            n += projects.restore(app, rid)
        elif kind == "video":
            n += _restore_video(app, rid)
        elif kind == "chapters" and ":" in rid:
            pid, batch = rid.split(":", 1)
            try:
                n += StoryStore(app.project_folder(pid) / "story").restore_removed(batch)
            except (KeyError, TypeError, OSError, ValueError):
                continue
    return n


def forget(app, rows: list[dict]) -> int:
    """Delete for good, now. Returns how many of the rows were really deleted: one each, whatever they held (it
    counted every item row whether it was still there or not, and a book row once per chapter: code review,
    24 Nov 2026)."""
    from .story.store import StoryStore
    n = 0
    for r in rows:
        kind, rid = r.get("type"), str(r.get("id") or "")
        if kind == "item":
            if app.library.get(rid) is None and app.library.get(rid, deleted=True) is not None:
                app.library.delete_for_good([rid], app.paths.root)
                n += 1
        elif kind == "project":
            if app.db.one("SELECT 1 FROM projects WHERE id=? AND deleted_at>0", (rid,)):
                projects.forget(app, rid)
                n += 1
        elif kind == "video":
            n += 1 if _forget_video(app, rid) else 0
        elif kind == "chapters" and ":" in rid:
            pid, batch = rid.split(":", 1)
            folder = app.project_folder(pid)
            if folder:
                n += 1 if StoryStore(folder / "story").forget_removed(batch) else 0
    return n


def empty(app) -> int:
    rows = listing(app)["rows"]
    return forget(app, rows)


def purge_all(app, older_days: float = BIN_DAYS) -> dict:
    """The daily tidy: whatever waited longer than 3 days is freed."""
    cutoff = time.time() - older_days * 86400
    old = [r for r in listing(app)["rows"] if (r.get("deleted_at") or 0) < cutoff]
    out = app.library.purge(app.paths.root, older_days)
    out["other"] = forget(app, [r for r in old if r["type"] != "item"])
    return out
