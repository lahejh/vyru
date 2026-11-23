"""Asset library: characters, style kits, materials, places and props, voices,
poses and every result. Each item keeps its recipe (prompt, seed, models,
settings, sources) so anything can be made again."""
from __future__ import annotations

import json
import shutil
import time
import uuid
import zipfile
from pathlib import Path

from .db import Database, dumps, loads

KINDS = ("character", "style_kit", "material", "place", "voice", "pose", "result")
KIND_FOLDERS = {"character": "characters", "style_kit": "style_kits", "material": "materials", "place": "places",
                "voice": "voices", "pose": "poses", "result": "results"}
PACKAGE_VERSION = 1


class Locked(PermissionError):
    pass


class Library:
    def __init__(self, db: Database, root: Path):
        self.db, self.root = db, Path(root)

    # ------------------------------------------------------------ basics
    def add(self, kind: str, name: str, data: dict | None = None, recipe: dict | None = None,
            tags: list[str] | None = None, folder: str = "", files: dict[str, list[str]] | None = None,
            parent_id: str | None = None, version: int = 1) -> str:
        if kind not in KINDS:
            raise ValueError(f"unknown kind {kind}")
        iid = uuid.uuid4().hex[:12]
        now = time.time()
        tags = sorted(set(tags or []))
        with self.db.transaction() as db:
            db.execute("INSERT INTO items(id, kind, name, version, parent_id, folder, tags, recipe, data, created,"
                       " updated) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                       (iid, kind, name, version, parent_id, folder, dumps(tags), dumps(recipe or {}),
                        dumps(data or {}), now, now))
            for role, paths in (files or {}).items():
                for p in paths:
                    db.execute("INSERT OR IGNORE INTO item_files(item_id, role, path) VALUES (?,?,?)", (iid, role, str(p)))
            db.execute("INSERT INTO items_fts(id, name, tags, notes) VALUES (?,?,?,?)",
                       (iid, name, " ".join(tags), str((data or {}).get("notes", ""))))
        return iid

    def get(self, iid: str) -> dict | None:
        row = self.db.one("SELECT * FROM items WHERE id=? AND deleted=0", (iid,))
        if not row:
            return None
        item = dict(row)
        item["tags"] = loads(item["tags"], [])
        item["recipe"] = loads(item["recipe"], {})
        item["data"] = loads(item["data"], {})
        item["locked"] = bool(item["locked"])
        files: dict[str, list[str]] = {}
        for f in self.db.query("SELECT role, path FROM item_files WHERE item_id=? ORDER BY path", (iid,)):
            files.setdefault(f["role"], []).append(f["path"])
        item["files"] = files
        item["used_in"] = [r["project_id"] for r in self.db.query(
            "SELECT project_id FROM item_usage WHERE item_id=?", (iid,))]
        return item

    def update(self, iid: str, *, name: str | None = None, data: dict | None = None,
               tags: list[str] | None = None, recipe: dict | None = None) -> str:
        """Change an item. A locked item is never changed: a new version is made instead."""
        item = self.get(iid)
        if not item:
            raise KeyError(iid)
        new_name = name if name is not None else item["name"]
        new_data = {**item["data"], **(data or {})}
        new_tags = tags if tags is not None else item["tags"]
        new_recipe = recipe if recipe is not None else item["recipe"]
        if item["locked"]:
            return self.add(item["kind"], new_name, new_data, new_recipe, new_tags, item["folder"], item["files"],
                            parent_id=iid, version=item["version"] + 1)
        with self.db.transaction() as db:
            db.execute("UPDATE items SET name=?, data=?, tags=?, recipe=?, updated=? WHERE id=?",
                       (new_name, dumps(new_data), dumps(sorted(set(new_tags))), dumps(new_recipe), time.time(), iid))
            db.execute("DELETE FROM items_fts WHERE id=?", (iid,))
            db.execute("INSERT INTO items_fts(id, name, tags, notes) VALUES (?,?,?,?)",
                       (iid, new_name, " ".join(new_tags), str(new_data.get("notes", ""))))
        return iid

    def set_files(self, iid: str, role: str, paths: list[str], replace: bool = True) -> None:
        """Give an item its files of one role (a character's sheet, a style kit's frames)."""
        item = self.get(iid)
        if not item:
            raise KeyError(iid)
        if item["locked"]:
            raise Locked("This item is locked; unlock it first or make a new version.")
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

    def retag(self, iid: str, add=(), remove=(), data: dict | None = None) -> str:
        item = self.get(iid)
        if not item:
            raise KeyError(iid)
        tags = (set(item["tags"]) - set(remove)) | set(add)
        return self.update(iid, tags=sorted(tags), data=data)

    # ------------------------------------------------------------ review tray
    def to_review(self, path: str, checks: dict) -> str:
        """A picture that failed its checks: into the review tray with the reasons."""
        iid = self.find_by_file(path)
        if iid:
            return self.retag(iid, add=["review"], remove=["accepted"], data={"checks": checks})
        return self.add("result", Path(path).stem, files={"image": [str(path)]}, tags=["review"],
                        data={"checks": checks})

    def review_tray(self) -> list[dict]:
        return self.search(kind="result", tag="review")

    def accept(self, iid: str) -> str:
        """You accept a picture as it is: out of the review tray."""
        return self.retag(iid, add=["accepted"], remove=["review"])

    def reject(self, iid: str, why: str = "You rejected it.") -> str:
        """You reject an accepted picture: back into the review tray to redo or fix."""
        item = self.get(iid)
        if not item:
            raise KeyError(iid)
        checks = dict(item["data"].get("checks") or {})
        checks["why"] = list(checks.get("why") or []) + [why]
        checks["ok"] = False
        return self.retag(iid, add=["review"], remove=["accepted"], data={"checks": checks})

    def lock(self, iid: str, locked: bool = True) -> None:
        self.db.execute("UPDATE items SET locked=? WHERE id=?", (int(locked), iid))

    def favourite(self, iid: str, on: bool = True) -> None:
        self.db.execute("UPDATE items SET favourite=? WHERE id=?", (int(on), iid))

    def use(self, iid: str, project_id: str) -> None:
        self.db.execute("INSERT OR IGNORE INTO item_usage(item_id, project_id) VALUES (?,?)", (iid, project_id))

    def remove(self, iid: str) -> None:
        """Deleted at once from the library; its files stay a week (Undo brings it back), then purge() frees them."""
        item = self.get(iid)
        if item and item["locked"]:
            raise Locked("Unlock this item before deleting it.")
        self.db.execute("UPDATE items SET deleted=1, updated=? WHERE id=?", (time.time(), iid))
        self.db.execute("DELETE FROM items_fts WHERE id=?", (iid,))

    def restore(self, iid: str) -> bool:
        """Undo a delete (while its files are still there)."""
        row = self.db.one("SELECT * FROM items WHERE id=? AND deleted=1", (iid,))
        if not row:
            return False
        self.db.execute("UPDATE items SET deleted=0, updated=? WHERE id=?", (time.time(), iid))
        item = self.get(iid)
        self.db.execute("INSERT INTO items_fts(id, name, tags, notes) VALUES (?,?,?,?)",
                        (iid, item["name"], " ".join(item["tags"]), str(item["data"].get("notes", ""))))
        return True

    def purge(self, root: Path, older_days: float = 7) -> dict:
        """Frees the files of items deleted more than a week ago (only files inside the Vyru folder that no other
        item still uses), then forgets the items."""
        cutoff = time.time() - older_days * 86400
        gone = [r["id"] for r in self.db.query("SELECT id FROM items WHERE deleted=1 AND updated < ?", (cutoff,))]
        if not gone:
            return {"items": 0, "files": 0}
        root = Path(root).resolve()
        files = 0
        for iid in gone:
            for f in self.db.query("SELECT path FROM item_files WHERE item_id=?", (iid,)):
                p = Path(f["path"])
                used = self.db.one("SELECT COUNT(*) n FROM item_files fi JOIN items i ON i.id = fi.item_id "
                                   "WHERE fi.path=? AND i.deleted=0", (f["path"],))["n"]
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
                db.execute("DELETE FROM items WHERE id=?", (iid,))
        return {"items": len(gone), "files": files}

    # ------------------------------------------------------------ finding
    def search(self, text: str = "", kind: str | None = None, tag: str | None = None,
               favourites: bool = False, limit: int = 100) -> list[dict]:
        sql, args = "SELECT i.id FROM items i", []
        where = ["i.deleted=0"]
        if text.strip():
            terms = " ".join(f'"{t}"*' for t in text.replace('"', " ").split())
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
        sql += " WHERE " + " AND ".join(where) + " ORDER BY i.updated DESC LIMIT ?"
        args.append(limit)
        return [self.get(r["id"]) for r in self.db.query(sql, args)]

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
        """Items used by this project and no other (asked about when a project is deleted)."""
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
