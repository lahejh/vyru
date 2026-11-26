"""Asset library: characters, style kits, materials, places and props, voices,
poses and every result. Each item keeps its recipe (prompt, seed, models,
settings, sources) so anything can be made again."""
from __future__ import annotations

import json
import shutil
import threading
import time
import uuid
import zipfile
from contextlib import contextmanager
from pathlib import Path

from .db import Database, dumps, loads

KINDS = ("character", "style_kit", "material", "place", "voice", "pose", "result")
KIND_FOLDERS = {"character": "characters", "style_kit": "style_kits", "material": "materials", "place": "places",
                "voice": "voices", "pose": "poses", "result": "results"}
PACKAGE_VERSION = 1
# The Shared area: things made to be used again in any project (decided 23 Nov 2026). Everything else lives in
# exactly one project; with no project open it lands in My stuff, a normal folder.
SHARED_KINDS = ("character", "style_kit", "voice", "material", "place", "pose")
MY_STUFF = "mystuff"
BIN_DAYS = 3   # Recently deleted keeps things 3 days


class Locked(PermissionError):
    pass


class BuiltIn(PermissionError):
    """A built-in (a starter material) is only deleted when you confirm it."""


def _fts_notes(name: str, tags, data: dict, recipe: dict) -> str:
    """What search reads besides the name and tags: your notes, the words you asked with and who is in it."""
    asked = recipe.get("asked") or {}
    words = [str(data.get("notes", "")), str(data.get("description", ""))]
    for k in ("prompt", "description", "subject", "scene", "idea", "change", "motion", "text", "who", "outfit"):
        v = asked.get(k) if isinstance(asked, dict) else None
        if isinstance(v, str):
            words.append(v)
    for k in ("prompt", "description", "change", "motion"):
        if isinstance(recipe.get(k), str):
            words.append(recipe[k])
    who = data.get("who") or recipe.get("who") or (asked.get("characters") if isinstance(asked, dict) else None) or []
    if isinstance(who, str):
        who = [who]
    words += [str(w) for w in who if isinstance(w, (str, int))]
    return " ".join(w for w in words if w)[:4000]


def _changes(fn):
    """After a change the open pages are told, so a list never shows something deleted, renamed or moved
    (a deleted character stayed on Home until a refresh, 26 Nov 2026)."""
    import functools

    @functools.wraps(fn)
    def wrapper(self, *a, **kw):
        out = fn(self, *a, **kw)
        if self.on_change:
            try:
                self.on_change(fn.__name__)
            except Exception:  # noqa: BLE001 - telling the pages must never break the change itself
                pass
        return out
    return wrapper


class Library:
    on_change = None   # set by the app: called with the change's name after anything in the library changes

    def __init__(self, db: Database, root: Path):
        self.db, self.root = db, Path(root)
        self._here = threading.local()

    # ------------------------------------------------------------ where new things land
    @contextmanager
    def landing(self, project_id: str | None, stack_of: str | None = None):
        """While a job runs, what it makes lands in the job's project (else My stuff); a redraw of a picture
        (Again, Not right, Draw another) stacks onto it as another version."""
        old = (getattr(self._here, "project", None), getattr(self._here, "stack_of", None))
        self._here.project, self._here.stack_of = project_id, stack_of
        try:
            yield
        finally:
            self._here.project, self._here.stack_of = old

    def _project_for(self, kind: str, project_id: str | None) -> str | None:
        if kind in SHARED_KINDS:
            return None
        pid = project_id or getattr(self._here, "project", None) or MY_STUFF
        return pid

    # ------------------------------------------------------------ basics
    @_changes
    def add(self, kind: str, name: str, data: dict | None = None, recipe: dict | None = None,
            tags: list[str] | None = None, folder: str = "", files: dict[str, list[str]] | None = None,
            parent_id: str | None = None, version: int = 1, project_id: str | None = None,
            stack_of: str | None = None, builtin: bool = False) -> str:
        if kind not in KINDS:
            raise ValueError(f"unknown kind {kind}")
        iid = uuid.uuid4().hex[:12]
        now = time.time()
        tags = sorted(set(tags or []))
        pid = self._project_for(kind, project_id)
        stack = None
        if stack_of is None and kind == "result":
            stack_of = getattr(self._here, "stack_of", None)
        if stack_of:   # another version of an earlier one: they stack under one tile
            row = self.db.one("SELECT id, stack, project_id FROM items WHERE id=?", (stack_of,))
            if row:
                stack = row["stack"] or row["id"]
                if kind not in SHARED_KINDS and row["project_id"]:
                    pid = row["project_id"]
        with self.db.transaction() as db:
            db.execute("INSERT INTO items(id, kind, name, version, parent_id, folder, tags, recipe, data, created,"
                       " updated, project_id, stack, builtin) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                       (iid, kind, name, version, parent_id, folder, dumps(tags), dumps(recipe or {}),
                        dumps(data or {}), now, now, pid, stack, int(builtin)))
            for role, paths in (files or {}).items():
                for p in paths:
                    db.execute("INSERT OR IGNORE INTO item_files(item_id, role, path) VALUES (?,?,?)", (iid, role, str(p)))
            db.execute("INSERT INTO items_fts(id, name, tags, notes) VALUES (?,?,?,?)",
                       (iid, name, " ".join(tags), _fts_notes(name, tags, data or {}, recipe or {})))
            if stack:   # the newest version is the one shown, unless you picked one yourself
                picked = db.execute("SELECT COUNT(*) FROM items WHERE (stack=? OR id=?) AND chosen=2", (stack, stack)).fetchone()[0]
                if not picked:
                    db.execute("UPDATE items SET chosen=0 WHERE stack=? OR id=?", (stack, stack))
                    db.execute("UPDATE items SET chosen=1 WHERE id=?", (iid,))
                    db.execute("UPDATE items SET stack=? WHERE id=?", (stack, stack))
            # a shared thing made inside a project is listed as used there
            here = project_id or getattr(self._here, "project", None)
            if kind in SHARED_KINDS and here:
                db.execute("INSERT OR IGNORE INTO item_usage(item_id, project_id) VALUES (?,?)", (iid, here))
        return iid

    def get(self, iid: str, deleted: bool = False) -> dict | None:
        row = self.db.one("SELECT * FROM items WHERE id=?" + ("" if deleted else " AND deleted=0"), (iid,))
        if not row:
            return None
        item = dict(row)
        item["tags"] = loads(item["tags"], [])
        item["recipe"] = loads(item["recipe"], {})
        item["data"] = loads(item["data"], {})
        item["locked"] = bool(item["locked"])
        item["builtin"] = bool(item.get("builtin"))
        item["shared"] = item["kind"] in SHARED_KINDS or (item["project_id"] is None and "shared" in item["tags"])
        files: dict[str, list[str]] = {}
        for f in self.db.query("SELECT role, path FROM item_files WHERE item_id=? ORDER BY path", (iid,)):
            files.setdefault(f["role"], []).append(f["path"])
        item["files"] = files
        item["used_in"] = [r["project_id"] for r in self.db.query(
            "SELECT project_id FROM item_usage WHERE item_id=?", (iid,))]
        sid = item.get("stack") or iid
        item["stack_size"] = self.db.one("SELECT COUNT(*) n FROM items WHERE deleted=0 AND (stack=? OR id=?)",
                                         (sid, sid))["n"] if item.get("stack") else 1
        return item

    def _reindex(self, db, iid: str, name: str, tags, data: dict, recipe: dict) -> None:
        db.execute("DELETE FROM items_fts WHERE id=?", (iid,))
        db.execute("INSERT INTO items_fts(id, name, tags, notes) VALUES (?,?,?,?)",
                   (iid, name, " ".join(tags), _fts_notes(name, tags, data, recipe)))

    @_changes
    def update(self, iid: str, *, name: str | None = None, data: dict | None = None,
               tags: list[str] | None = None, recipe: dict | None = None) -> str:
        """Change an item. A protected item is never changed: a new version is made instead."""
        item = self.get(iid)
        if not item:
            raise KeyError(iid)
        new_name = name if name is not None else item["name"]
        new_data = {**item["data"], **(data or {})}
        new_tags = tags if tags is not None else item["tags"]
        new_recipe = recipe if recipe is not None else item["recipe"]
        if item["locked"]:
            return self.add(item["kind"], new_name, new_data, new_recipe, new_tags, item["folder"], item["files"],
                            parent_id=iid, version=item["version"] + 1, project_id=item["project_id"])
        with self.db.transaction() as db:
            db.execute("UPDATE items SET name=?, data=?, tags=?, recipe=?, updated=? WHERE id=?",
                       (new_name, dumps(new_data), dumps(sorted(set(new_tags))), dumps(new_recipe), time.time(), iid))
            self._reindex(db, iid, new_name, new_tags, new_data, new_recipe)
        return iid

    @_changes
    def set_files(self, iid: str, role: str, paths: list[str], replace: bool = True) -> None:
        """Give an item its files of one role (a character's sheet, a style kit's frames)."""
        item = self.get(iid)
        if not item:
            raise KeyError(iid)
        if item["locked"]:
            raise Locked("This item is protected from deleting and changing; take the protection off first.")
        with self.db.transaction() as db:
            if replace:
                db.execute("DELETE FROM item_files WHERE item_id=? AND role=?", (iid, role))
            for p in paths:
                db.execute("INSERT OR IGNORE INTO item_files(item_id, role, path) VALUES (?,?,?)", (iid, role, str(p)))
            db.execute("UPDATE items SET updated=? WHERE id=?", (time.time(), iid))

    def find_by_file(self, path: str) -> str | None:
        row = self.db.one("SELECT f.item_id FROM item_files f JOIN items i ON i.id = f.item_id "
                          "WHERE f.path=? AND i.deleted=0 ORDER BY i.updated DESC", (str(path),))
        return row["item_id"] if row else None

    @_changes
    def retag(self, iid: str, add=(), remove=(), data: dict | None = None) -> str:
        item = self.get(iid)
        if not item:
            raise KeyError(iid)
        tags = (set(item["tags"]) - set(remove)) | set(add)
        if item["locked"] and not data:   # tags are labels, not a change to the work: no new version
            self.db.execute("UPDATE items SET tags=?, updated=? WHERE id=?", (dumps(sorted(tags)), time.time(), iid))
            with self.db.transaction() as db:
                self._reindex(db, iid, item["name"], sorted(tags), item["data"], item["recipe"])
            return iid
        return self.update(iid, tags=sorted(tags), data=data)

    # ------------------------------------------------------------ review tray
    def to_review(self, path: str, checks: dict) -> str:
        """A picture that failed its checks: into the review tray with the reasons."""
        iid = self.find_by_file(path)
        if iid:
            return self.retag(iid, add=["review"], remove=["accepted"], data={"checks": checks})
        return self.add("result", Path(path).stem, files={"image": [str(path)]}, tags=["review"],
                        data={"checks": checks})

    def review_tray(self, project_id: str | None = None) -> list[dict]:
        return self.search(kind="result", tag="review", project=project_id, stacks=False, include_private=True)

    @_changes
    def accept(self, iid: str) -> str:
        """You accept a picture as it is: out of the review tray."""
        return self.retag(iid, add=["accepted"], remove=["review"])

    @_changes
    def reject(self, iid: str, why: str = "You rejected it.") -> str:
        """You reject an accepted picture: back into the review tray to redo or fix."""
        item = self.get(iid)
        if not item:
            raise KeyError(iid)
        checks = dict(item["data"].get("checks") or {})
        checks["why"] = list(checks.get("why") or []) + [why]
        checks["ok"] = False
        return self.retag(iid, add=["review"], remove=["accepted"], data={"checks": checks})

    @_changes
    def lock(self, iid: str, locked: bool = True) -> None:
        self.db.execute("UPDATE items SET locked=? WHERE id=?", (int(locked), iid))

    @_changes
    def favourite(self, iid: str, on: bool = True) -> None:
        self.db.execute("UPDATE items SET favourite=? WHERE id=?", (int(on), iid))

    @_changes
    def use(self, iid: str, project_id: str) -> None:
        self.db.execute("INSERT OR IGNORE INTO item_usage(item_id, project_id) VALUES (?,?)", (iid, project_id))

    # ------------------------------------------------------------ projects, tags and versions
    @_changes
    def move(self, ids: list[str], project_id: str) -> list[str]:
        """Move things to another project (shared things stay shared). Files stay where they are on disk."""
        moved = []
        for iid in ids:
            row = self.db.one("SELECT kind, stack FROM items WHERE id=? AND deleted=0", (iid,))
            if not row or row["kind"] in SHARED_KINDS:
                continue
            sid = row["stack"] or iid   # a picture moves with all its versions
            self.db.execute("UPDATE items SET project_id=?, updated=? WHERE (id=? OR stack=?) AND kind NOT IN (%s)"
                            % ",".join("?" * len(SHARED_KINDS)), (project_id, time.time(), sid, sid, *SHARED_KINDS))
            moved.append(iid)
        return moved

    @_changes
    def tag(self, ids: list[str], add=(), remove=()) -> int:
        n = 0
        for iid in ids:
            if self.get(iid):
                self.retag(iid, add=[t.strip()[:40] for t in add if t.strip()], remove=remove)
                n += 1
        return n

    @_changes
    def choose(self, iid: str) -> None:
        """This version is the one shown on its stack (your pick wins over 'the newest')."""
        row = self.db.one("SELECT stack FROM items WHERE id=?", (iid,))
        if not row:
            raise KeyError(iid)
        sid = row["stack"] or iid
        with self.db.transaction() as db:
            db.execute("UPDATE items SET chosen=0 WHERE stack=? OR id=?", (sid, sid))
            db.execute("UPDATE items SET chosen=2 WHERE id=?", (iid,))

    def stack_versions(self, iid: str) -> list[dict]:
        row = self.db.one("SELECT stack FROM items WHERE id=?", (iid,))
        if not row:
            return []
        sid = row["stack"] or iid
        rows = self.db.query("SELECT id FROM items WHERE deleted=0 AND (stack=? OR id=?) ORDER BY created", (sid, sid))
        return [self.get(r["id"]) for r in rows]

    # ------------------------------------------------------------ deleting: Recently deleted for 3 days
    @_changes
    def remove(self, iid: str, confirm_builtin: bool = False, for_good: bool = False) -> None:
        """Into Recently deleted (3 days, then its files are freed). A protected item stays; a built-in only goes
        when you confirmed it; for_good (Shift+Delete) skips Recently deleted."""
        item = self.get(iid)
        if item and item["locked"]:
            raise Locked("It's protected from deleting. Take the protection off first.")
        if item and item["builtin"] and not confirm_builtin:
            raise BuiltIn(f"{item['name']} comes with Vyru. Delete it anyway?")
        now = time.time()
        self.db.execute("UPDATE items SET deleted=1, deleted_at=?, updated=? WHERE id=?", (now, now, iid))
        self.db.execute("DELETE FROM items_fts WHERE id=?", (iid,))
        if item and item.get("stack"):   # the stack shows another version now
            sid = item["stack"]
            if not self.db.one("SELECT 1 FROM items WHERE deleted=0 AND chosen>0 AND (stack=? OR id=?)", (sid, sid)):
                nxt = self.db.one("SELECT id FROM items WHERE deleted=0 AND (stack=? OR id=?) ORDER BY created DESC",
                                  (sid, sid))
                if nxt:
                    self.db.execute("UPDATE items SET chosen=1 WHERE id=?", (nxt["id"],))
        if for_good:
            self._free([iid], self.root.parent)

    @_changes
    def restore(self, iid: str) -> bool:
        """Bring something back from Recently deleted (while its files are still there)."""
        row = self.db.one("SELECT * FROM items WHERE id=? AND deleted=1", (iid,))
        if not row:
            return False
        if row["project_id"] and not self.db.one("SELECT 1 FROM projects WHERE id=? AND deleted_at=0",
                                                 (row["project_id"],)):
            self.db.execute("UPDATE items SET project_id=? WHERE id=?", (MY_STUFF, iid))   # its project is gone
        self.db.execute("UPDATE items SET deleted=0, deleted_at=0, updated=? WHERE id=?", (time.time(), iid))
        item = self.get(iid)
        with self.db.transaction() as db:
            self._reindex(db, iid, item["name"], item["tags"], item["data"], item["recipe"])
        return True

    def recently_deleted(self) -> list[dict]:
        rows = self.db.query("SELECT id FROM items WHERE deleted=1 ORDER BY COALESCE(NULLIF(deleted_at, 0), updated) DESC")
        out = []
        for r in rows:
            item = self.get(r["id"], deleted=True)
            if item:
                item["deleted_at"] = item.get("deleted_at") or item["updated"]
                out.append(item)
        return out

    def _free(self, ids: list[str], root: Path) -> int:
        """Delete the files of these items for good (only files inside the Vyru folder no other item uses)."""
        root = Path(root).resolve()
        files = 0
        for iid in ids:
            for f in self.db.query("SELECT path FROM item_files WHERE item_id=?", (iid,)):
                p = Path(f["path"])
                used = self.db.one("SELECT COUNT(*) n FROM item_files fi JOIN items i ON i.id = fi.item_id "
                                   "WHERE fi.path=? AND i.deleted=0 AND i.id<>?", (f["path"], iid))["n"]
                try:
                    inside = p.resolve().is_relative_to(root)
                except (OSError, ValueError):
                    inside = False
                if not used and inside and p.is_file():
                    p.unlink(missing_ok=True)
                    files += 1
            with self.db.transaction() as db:
                db.execute("DELETE FROM item_files WHERE item_id=?", (iid,))
                db.execute("DELETE FROM item_usage WHERE item_id=?", (iid,))
                db.execute("DELETE FROM items_fts WHERE id=?", (iid,))
                db.execute("DELETE FROM items WHERE id=?", (iid,))
        return files

    @_changes
    def delete_for_good(self, ids: list[str], root: Path) -> int:
        ids = [r["id"] for r in self.db.query(f"SELECT id FROM items WHERE deleted=1 AND id IN ({','.join('?' * len(ids))})",
                                               tuple(ids))] if ids else []
        return self._free(ids, root)

    @_changes
    def purge(self, root: Path, older_days: float = BIN_DAYS) -> dict:
        """Frees the files of things deleted more than 3 days ago, then forgets them."""
        cutoff = time.time() - older_days * 86400
        gone = [r["id"] for r in self.db.query(
            "SELECT id FROM items WHERE deleted=1 AND COALESCE(NULLIF(deleted_at, 0), updated) < ?", (cutoff,))]
        if not gone:
            return {"items": 0, "files": 0}
        return {"items": len(gone), "files": self._free(gone, root)}

    # ------------------------------------------------------------ finding
    def search(self, text: str = "", kind: str | None = None, tag: str | None = None,
               favourites: bool = False, limit: int = 100, project: str | None = None, shared: bool | None = None,
               who: str = "", since: float | None = None, until: float | None = None,
               include_private: bool = False, stacks: bool = True, offset: int = 0, sort: str = "new") -> list[dict]:
        """Offline search: words (name, tags, your words, notes), who's in it, dates and project. Private projects
        stay out unless asked; versions show as one tile (the chosen one)."""
        sql, args = "SELECT i.id FROM items i", []
        where = ["i.deleted=0"]
        terms = " ".join(f'"{t}"*' for t in (text + " " + who).replace('"', " ").split())
        if terms.strip():
            sql += " JOIN items_fts f ON f.id = i.id"
            where.append("items_fts MATCH ?")
            args.append(terms)
        if kind:
            where.append("i.kind=?")
            args.append(kind)
        if tag:
            where.append("i.tags LIKE ?")
            args.append(f'%"{tag}"%')
        if favourites:
            where.append("i.favourite=1")
        if project:
            where.append("i.project_id=?")
            args.append(project)
        if shared is True:
            where.append(f"(i.kind IN ({','.join('?' * len(SHARED_KINDS))}) OR (i.project_id IS NULL AND i.tags LIKE '%\"shared\"%'))")
            args += list(SHARED_KINDS)
        elif shared is False:
            where.append("i.project_id IS NOT NULL")
        if since:
            where.append("i.created >= ?")
            args.append(since)
        if until:
            where.append("i.created < ?")
            args.append(until)
        if not include_private and not project:
            where.append("(i.project_id IS NULL OR i.project_id NOT IN (SELECT id FROM projects WHERE private=1))")
        if stacks:
            where.append("(i.stack IS NULL OR i.chosen>0)")
        order = "i.name COLLATE NOCASE" if sort == "name" else "i.updated DESC"
        sql += " WHERE " + " AND ".join(where) + f" ORDER BY {order} LIMIT ? OFFSET ?"
        args += [limit, offset]
        return [x for x in (self.get(r["id"]) for r in self.db.query(sql, args)) if x]
    def versions(self, iid: str) -> list[dict]:
        chain, current = [], self.get(iid)
        while current:
            chain.append(current)
            current = self.get(current["parent_id"]) if current["parent_id"] else None
        return chain

    def make_again(self, iid: str) -> dict:
        """The recipe needed to remake this item exactly; 'variations' changes only the seed."""
        item = self.get(iid)
        if not item:
            raise KeyError(iid)
        return dict(item["recipe"])

    def only_used_in(self, project_id: str) -> list[str]:
        """Shared things used by this project and no other."""
        rows = self.db.query(
            "SELECT item_id FROM item_usage GROUP BY item_id HAVING COUNT(*)=1 AND MAX(project_id)=?", (project_id,))
        return [r["item_id"] for r in rows]

    # ------------------------------------------------------------ packages between PCs
    def export_package(self, ids: list[str], out_file: Path) -> Path:
        out_file = Path(out_file)
        items = [self.get(i) for i in ids]
        manifest = {"vyru_package": PACKAGE_VERSION, "created": time.time(), "items": []}
        with zipfile.ZipFile(out_file, "w", zipfile.ZIP_DEFLATED) as z:
            for item in items:
                if not item:
                    continue
                entry = {k: item[k] for k in ("id", "kind", "name", "version", "tags", "recipe", "data", "folder")}
                entry["files"] = {}
                for role, paths in item["files"].items():
                    for p in paths:
                        src = Path(p)
                        if src.exists():
                            arc = f"files/{item['id']}/{role}/{src.name}"
                            z.write(src, arc)
                            entry["files"].setdefault(role, []).append(arc)
                manifest["items"].append(entry)
            z.writestr("manifest.json", json.dumps(manifest, ensure_ascii=False, indent=1))
        return out_file

    @_changes
    def import_package(self, package: Path) -> list[str]:
        new_ids = []
        with zipfile.ZipFile(package) as z:
            manifest = json.loads(z.read("manifest.json"))
            if manifest.get("vyru_package") != PACKAGE_VERSION:
                raise ValueError("This package was made by a different Vyru version.")
            for entry in manifest["items"]:
                files: dict[str, list[str]] = {}
                target_dir = self.root / KIND_FOLDERS[entry["kind"]] / uuid.uuid4().hex[:12]
                for role, arcs in entry.get("files", {}).items():
                    for arc in arcs:
                        if ".." in Path(arc).parts or Path(arc).is_absolute():
                            raise ValueError("Unsafe path in package")
                        dest = target_dir / role / Path(arc).name
                        dest.parent.mkdir(parents=True, exist_ok=True)
                        with z.open(arc) as src, open(dest, "wb") as out:
                            shutil.copyfileobj(src, out)
                        files.setdefault(role, []).append(str(dest))
                new_ids.append(self.add(entry["kind"], entry["name"], entry["data"], entry["recipe"],
                                        entry["tags"], entry.get("folder", ""), files))
        return new_ids
