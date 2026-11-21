"""Undo and redo, per scope (a project, the library, settings)."""
from __future__ import annotations

import time

from .db import Database, dumps, loads


class History:
    def __init__(self, db: Database):
        self.db = db

    def record(self, scope: str, action: str, params: dict, inverse: dict) -> int:
        # a new action clears anything that was undone (no branching redo)
        self.db.execute("DELETE FROM history WHERE scope=? AND undone=1", (scope,))
        cur = self.db.execute("INSERT INTO history(scope, action, params, inverse, created) VALUES (?,?,?,?,?)",
                              (scope, action, dumps(params), dumps(inverse), time.time()))
        return cur.lastrowid

    def undo(self, scope: str) -> dict | None:
        """Mark the last action undone and return the call that reverses it."""
        row = self.db.one("SELECT * FROM history WHERE scope=? AND undone=0 ORDER BY id DESC LIMIT 1", (scope,))
        if not row:
            return None
        self.db.execute("UPDATE history SET undone=1 WHERE id=?", (row["id"],))
        return loads(row["inverse"])

    def redo(self, scope: str) -> dict | None:
        row = self.db.one("SELECT * FROM history WHERE scope=? AND undone=1 ORDER BY id ASC LIMIT 1", (scope,))
        if not row:
            return None
        self.db.execute("UPDATE history SET undone=0 WHERE id=?", (row["id"],))
        return {"action": row["action"], "params": loads(row["params"])}

    def list(self, scope: str, limit: int = 100) -> list[dict]:
        rows = self.db.query("SELECT id, action, created, undone FROM history WHERE scope=? ORDER BY id DESC LIMIT ?",
                             (scope, limit))
        return [dict(r) for r in rows]
