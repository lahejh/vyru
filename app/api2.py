"""API for the 23 Nov 2026 build: projects as folders, the Shared area, Recently deleted, versions, bulk moves and
tags, search, uploads in pieces, Home's lists. server.route() asks here first; None means "not mine"."""
from __future__ import annotations

import time

from . import bin as recycle
from . import projects as P
from . import uploads
from .library import BuiltIn, Locked, MY_STUFF, SHARED_KINDS

NOT_MINE = None
PICTURE_ROLES = ("image", "sheet", "view", "option", "sample", "albedo", "reference")
SHELVES = [("characters", "Characters", "character"), ("styles", "Styles", "style_kit"), ("voices", "Voices", "voice"),
           ("materials", "Materials", "material"), ("places", "Places", "place"), ("sounds", "Sounds", None)]


class Refused(Exception):
    def __init__(self, status: int, plain: str, code: str = ""):
        super().__init__(plain)
        self.status, self.plain, self.code = status, plain, code


def kind_word(item: dict) -> str:
    """What an item is, in the words the page uses."""
    files, tags = item.get("files") or {}, item.get("tags") or []
    if item["kind"] == "result":
        if files.get("video"):
            return "Video"
        if files.get("audio"):
            return "Sound"
        if "3d" in tags or files.get("file"):
            return "3D file" if not files.get("image") else "Picture"
        return "Picture"
    return {"character": "Character", "style_kit": "Style", "voice": "Voice", "material": "Material",
            "place": "3D design", "pose": "Pose"}.get(item["kind"], "Item")


def tile(item: dict) -> dict:
    """What a tile needs (paths stay on the server)."""
    files = item.get("files") or {}
    return {"id": item["id"], "name": item["name"], "kind": item["kind"], "type": kind_word(item),
            "tags": item.get("tags") or [], "updated": item["updated"], "created": item["created"],
            "project_id": item.get("project_id"), "locked": item.get("locked", False), "builtin": item.get("builtin", False),
            "shared": item.get("shared", False), "versions": item.get("stack_size", 1), "stack": item.get("stack") or item["id"],
            "picture": any(files.get(r) for r in PICTURE_ROLES), "video": bool(files.get("video")),
            "audio": bool(files.get("audio")), "review": "review" in (item.get("tags") or []),
            "taken": (item.get("data") or {}).get("taken"), "batch": (item.get("data") or {}).get("batch"),
            "state": (item.get("data") or {}).get("state")}


def _ids(body) -> list[str]:
    return [str(i) for i in (body.get("ids") or []) if i][:5000]


def route(app, method: str, parts: list[str], q, body: dict, raw: bytes | None = None):
    if method == "GET":
        return _get(app, parts, q)
    return _post(app, parts, q, body, raw)


# ------------------------------------------------------------------ GET

def _look_kinds(app, tray) -> dict:
    """How many pictures and how many videos wait for a look (the banner said "pictures" for videos)."""
    out = {"picture": 0, "video": 0}
    for i in tray:
        iid = i["id"] if isinstance(i, dict) else i
        item = app.library.get(iid) if isinstance(iid, str) else None
        out["video" if item and (item.get("files") or {}).get("video") else "picture"] += 1
    return out


def _get(app, parts, q):
    if parts == ["projects"]:
        packed = q("packed") == "1"
        return P.listing(app, kind=q("kind") or None, packed=packed)
    if len(parts) == 2 and parts[0] == "projects":
        try:
            c = P.card(app, parts[1])
        except P.ProjectError as e:
            raise Refused(404, str(e)) from None
        # things of other projects (or the Shared area) used here; never what already lives here (a real report,
        # 24 Nov 2026: every carry-on showed twice in its own project)
        c["shared_used"] = [tile(i) for i in (app.library.get(r["item_id"]) for r in app.db.query(
            "SELECT item_id FROM item_usage WHERE project_id=?", (parts[1],))) if i and i.get("project_id") != parts[1]]
        tray = app.library.review_tray(parts[1])
        c["to_look_at"] = len(tray)
        c["look_kinds"] = _look_kinds(app, tray)
        from .timeline import Timeline
        c["videos"] = [v for v in Timeline.all(app, parts[1]) if v["clips"] or v["name"] != "New video"]
        return c
    if len(parts) == 3 and parts[0] == "projects" and parts[2] == "items":
        try:
            P.card(app, parts[1], with_size=False)
        except P.ProjectError as e:
            raise Refused(404, str(e)) from None
        items = app.library.search(q("q"), project=parts[1], limit=min(int(q("limit", "300") or 300), 2000),
                                   offset=int(q("offset", "0") or 0), sort=q("sort", "new"), include_private=True)
        t = q("type")
        rows = [tile(i) for i in items]
        return [r for r in rows if not t or r["type"] == t]
    if parts == ["shared"]:
        out = []
        for key, label, kind in SHELVES:
            if kind:
                items = app.library.search(kind=kind, limit=500, include_private=True)
            else:   # sounds you shared: any sound kept for every project
                items = [i for i in app.library.search(tag="shared", limit=500, include_private=True)
                         if i["files"].get("audio")]
            if kind == "place":
                items = [i for i in items if "design" in i["tags"] or i["kind"] == "place"]
            out.append({"key": key, "label": label, "items": [tile(i) for i in items]})
        return out
    if parts == ["search"]:
        since = _day(q("since"))
        until = _day(q("until"), end=True)
        items = app.library.search(q("q"), who=q("who"), project=q("project") or None, since=since, until=until,
                                   include_private=q("private") == "1", limit=min(int(q("limit", "200") or 200), 1000))
        t = q("type")
        rows = [tile(i) for i in items]
        return [r for r in rows if not t or r["type"] == t]
    if parts == ["bin"]:
        return recycle.listing(app)
    if len(parts) == 3 and parts[0] == "library" and parts[2] == "versions":
        return [dict(tile(i), chosen=bool(i.get("chosen")), picked=i.get("chosen") == 2)
                for i in app.library.stack_versions(parts[1])]
    if parts == ["home"]:
        return home(app, q("project") or None)
    if parts == ["storage"]:
        return storage(app)
    return NOT_MINE


def _day(text: str, end: bool = False):
    if not text:
        return None
    try:
        t = time.mktime(time.strptime(text[:10], "%Y-%m-%d"))
        return t + 86400 if end else t
    except ValueError:
        return None


def home(app, project: str | None) -> dict:
    """Home's lists: the newest results (one row), what waits to be looked at, and where you left off."""
    private = {r["id"] for r in app.db.query("SELECT id FROM projects WHERE private=1")}
    if project and project in private:
        private.discard(project)
    recent = [i for i in app.library.search(kind="result", limit=40, project=project, include_private=bool(project))
              if i.get("project_id") not in private and "uploaded" not in i["tags"]][:6]
    look = [i for i in app.library.review_tray(project) if i.get("project_id") not in private]
    left_off = []
    for r in app.db.query("SELECT id, name, kind FROM projects WHERE deleted_at=0 AND archived=0 AND private=0 "
                          "AND id<>? ORDER BY updated DESC LIMIT 3", (MY_STUFF,)):
        if r["kind"] == "book":
            try:
                store = app.story(r["id"])
                nums = store.chapter_numbers()
            except (KeyError, OSError):
                nums = []
            if nums:
                last = nums[-1]
                st = store.status(last)
                what = (f"Draw chapter {last}'s webtoon" if st["written"] and not st["panels"] else
                        f"Write chapter {last + 1}" if st["written"] else f"Finish chapter {last}")
                left_off.append({"project": r["id"], "name": r["name"], "what": what, "go": "books"})
    from .timeline import Timeline
    try:
        vids = [v for v in Timeline.all(app) if v.get("project_id") not in private and v.get("clips")][:1]
    except Exception:  # noqa: BLE001
        vids = []
    for v in vids:
        left_off.append({"video": v["id"], "name": v["name"], "what": "Keep editing", "go": "videos",
                         "project_id": v.get("project_id"), "cover": f"/api/videos/{v['id']}/cover" if v.get("has_cover") else None})
    first_run = not app.db.one("SELECT 1 FROM jobs LIMIT 1") and not app.db.one("SELECT 1 FROM items WHERE kind='result' LIMIT 1")
    return {"recent": [tile(i) for i in recent], "to_look_at": len(look), "look_kinds": _look_kinds(app, look),
            "look_ids": [i["id"] for i in look][:200], "left_off": left_off[:2], "first_run": first_run}


WEIGHT_GUESS = {"light": 30, "standard": 90, "heavy": 600}


def estimate(app, template) -> int:
    """About how long a job of this kind takes on this PC: the middle of the last few, else a rough guess."""
    rows = app.db.query("SELECT j.updated - MIN(s.started) AS took FROM jobs j JOIN steps s ON s.job_id=j.id "
                        "WHERE j.template_id=? AND j.state='done' AND s.started IS NOT NULL GROUP BY j.id "
                        "ORDER BY j.updated DESC LIMIT 7", (template.id,))
    took = sorted(r["took"] for r in rows if r["took"] and r["took"] > 0)
    if took:
        return int(took[len(took) // 2])
    return WEIGHT_GUESS.get(template.weight, 90)


def storage(app) -> dict:
    """Cleanup's one bar: Vyru's files, projects, Recently deleted, light copies, and free space."""
    import shutil as _sh
    from .models_admin import _size
    cards = P.listing(app) + P.listing(app, packed=True)
    proj = sum(c.get("bytes", 0) for c in cards)
    prev = sum(p["bytes"] for p in uploads.previews(app))
    bin_rows = recycle.listing(app)["rows"]
    bin_bytes = 0
    for r in bin_rows:
        if r["type"] == "item":
            for f in app.db.query("SELECT path FROM item_files WHERE item_id=?", (r["id"],)):
                try:
                    from pathlib import Path as _P
                    bin_bytes += _P(f["path"]).stat().st_size
                except OSError:
                    pass
    total, used, free = _sh.disk_usage(app.paths.root)
    vyru = _size(app.paths.root) if app.paths.root.exists() else 0
    return {"disk_total": total, "disk_free": free, "vyru": vyru, "projects": proj, "previews": prev,
            "bin": bin_bytes, "bin_count": len(bin_rows), "biggest": P.biggest(app)}


# ------------------------------------------------------------------ POST

def _post(app, parts, q, body, raw):
    try:
        return _post_inner(app, parts, q, body, raw)
    except P.ProjectError as e:
        raise Refused(400, str(e)) from None
    except uploads.UploadError as e:
        raise Refused(400, str(e)) from None


def _post_inner(app, parts, q, body, raw):
    if parts == ["projects"]:
        pid = P.create(app, body.get("name"), body.get("kind") or "folder", bool(body.get("private")))
        return {"id": pid, "project": P.card(app, pid)}
    if len(parts) == 3 and parts[0] == "projects" and parts[2] in ("update", "delete", "restore", "pack", "unpack"):
        pid, op = parts[1], parts[2]
        if op == "update":
            return P.update(app, pid, body.get("name"), body.get("private"), body.get("cover"), body.get("kind"))
        if op == "delete":
            return P.delete(app, pid, str(body.get("name") or ""))
        if op == "restore":
            return {"ok": P.restore(app, pid)}
        if op == "pack":
            return P.pack_away(app, pid)
        return P.unpack(app, pid)
    if parts == ["library", "move"]:
        pid = str(body.get("project") or "")
        if not app.db.one("SELECT 1 FROM projects WHERE id=? AND deleted_at=0", (pid,)):
            raise Refused(404, "That project isn't there any more.")
        ids = _ids(body)
        moved = app.library.move(ids, pid)
        skipped = len(ids) - len(moved)
        return {"moved": moved, "shared_stayed": skipped}
    if parts == ["library", "tag"]:
        add = [str(t) for t in body.get("add") or []]
        remove = [str(t) for t in body.get("remove") or []]
        return {"tagged": app.library.tag(_ids(body), add, remove)}
    if parts == ["library", "use"]:   # use from another project without moving it
        pid = str(body.get("project") or "")
        for iid in _ids(body):
            app.library.use(iid, pid)
        return {"ok": True}
    if len(parts) == 3 and parts[0] == "library" and parts[2] == "choose":
        app.library.choose(parts[1])
        return {"ok": True}
    if len(parts) == 3 and parts[0] == "library" and parts[2] == "share":
        item = app.library.get(parts[1])
        if not item:
            raise Refused(404, "That isn't there any more.")
        if item["kind"] in SHARED_KINDS:
            return {"ok": True}
        on = body.get("on", True) is not False
        if on:
            app.db.execute("UPDATE items SET project_id=NULL WHERE id=?", (item["id"],))
            if item.get("project_id"):
                app.library.use(item["id"], item["project_id"])
            app.library.retag(item["id"], add=["shared"])
        else:
            app.db.execute("UPDATE items SET project_id=? WHERE id=?", (body.get("project") or MY_STUFF, item["id"]))
            app.library.retag(item["id"], remove=["shared"])
        return {"ok": True}
    if parts == ["library", "delete"]:
        return delete_items(app, _ids(body), bool(body.get("confirm_builtin")), bool(body.get("for_good")),
                            bool(body.get("select_all")))
    if parts == ["library", "restore"]:
        return {"restored": [i for i in _ids(body) if app.library.restore(i)]}
    if parts == ["bin", "restore"]:
        return {"restored": recycle.restore(app, list(body.get("rows") or []))}
    if parts == ["bin", "forget"]:
        return {"forgotten": recycle.forget(app, list(body.get("rows") or []))}
    if parts == ["bin", "empty"]:
        return {"forgotten": recycle.empty(app)}
    if parts == ["uploads", "start"]:
        return uploads.start(app, body.get("name"), int(body.get("size") or 0), body.get("project"),
                             str(body.get("purpose") or ""), str(body.get("batch") or ""))
    if len(parts) == 3 and parts[0] == "uploads" and parts[2] == "piece":
        if raw is None:
            raise Refused(400, "That piece of the file didn't arrive.")
        return uploads.piece(app, parts[1], int(q("offset", "0") or 0), raw)
    if len(parts) == 3 and parts[0] == "uploads" and parts[2] == "finish":
        return uploads.finish(app, parts[1])
    if len(parts) == 3 and parts[0] == "uploads" and parts[2] == "stop":
        uploads.stop(app, parts[1])
        return {"ok": True}
    if parts == ["cleanup", "free-up"]:
        return free_up(app, body)
    return NOT_MINE


def delete_items(app, ids: list[str], confirm_builtin: bool, for_good: bool, select_all: bool) -> dict:
    """One or many. Select all skips built-ins and protected things; deleting a built-in on its own asks first."""
    deleted, locked, builtin = [], 0, []
    for iid in ids:
        item = app.library.get(iid)
        if not item:
            continue
        if item["locked"]:
            locked += 1
            continue
        if item["builtin"] and (select_all or not confirm_builtin):
            builtin.append({"id": iid, "name": item["name"]})
            continue
        try:
            app.library.remove(iid, confirm_builtin=confirm_builtin, for_good=for_good)
        except (Locked, BuiltIn):
            continue
        deleted.append(iid)
    app.log.write("library_deleted", items=len(deleted), locked=locked, builtin=len(builtin), for_good=for_good)
    return {"deleted": deleted, "locked": locked, "builtin": builtin if not select_all else len(builtin),
            "for_good": for_good}


def free_up(app, body: dict) -> dict:
    """Cleanup's Free up: what you left ticked goes (light copies, Recently deleted, unpicked versions, working
    files). Shows nothing it didn't list first."""
    want = set(body.get("what") or [])
    freed = 0
    if "previews" in want:
        freed += uploads.free_previews(app)
    if "bin" in want:
        recycle.empty(app)
    if "working" in want:
        from .models_admin import clean_working_files
        r = clean_working_files(app, dry_run=False)
        freed += int(r.get("bytes") or 0)
    if "versions" in want:   # versions you didn't pick, after asking
        for r in app.db.query("SELECT id FROM items WHERE deleted=0 AND stack IS NOT NULL AND chosen=0 AND locked=0"):
            app.library.remove(r["id"])
        recycle.empty(app)
    return {"freed": freed}
