"""The one small database: library, jobs, history and search.

Pictures, clips, audio and 3D files stay as normal files in folders; the
database only points at them.
"""
from __future__ import annotations

import json
import sqlite3
import threading
from pathlib import Path

SCHEMA_VERSION = 2

SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT);

CREATE TABLE IF NOT EXISTS projects (
    id TEXT PRIMARY KEY, name TEXT NOT NULL, folder TEXT NOT NULL,
    created REAL NOT NULL, archived INTEGER NOT NULL DEFAULT 0,
    settings TEXT NOT NULL DEFAULT '{}'
);

CREATE TABLE IF NOT EXISTS jobs (
    id TEXT PRIMARY KEY, project_id TEXT, template_id TEXT, title TEXT NOT NULL,
    weight TEXT NOT NULL, state TEXT NOT NULL, current_step INTEGER NOT NULL DEFAULT 0,
    progress REAL NOT NULL DEFAULT 0, started_by_user INTEGER NOT NULL DEFAULT 0,
    overnight INTEGER NOT NULL DEFAULT 0, error_code TEXT, error_plain TEXT,
    created REAL NOT NULL, updated REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS jobs_state ON jobs(state, created);

CREATE TABLE IF NOT EXISTS steps (
    job_id TEXT NOT NULL, idx INTEGER NOT NULL, name TEXT NOT NULL, block TEXT NOT NULL,
    state TEXT NOT NULL, params TEXT NOT NULL DEFAULT '{}', result TEXT,
    attempts INTEGER NOT NULL DEFAULT 0, started REAL, finished REAL,
    PRIMARY KEY (job_id, idx)
);

CREATE TABLE IF NOT EXISTS items (
    id TEXT PRIMARY KEY, kind TEXT NOT NULL, name TEXT NOT NULL,
    version INTEGER NOT NULL DEFAULT 1, parent_id TEXT, locked INTEGER NOT NULL DEFAULT 0,
    folder TEXT NOT NULL DEFAULT '', favourite INTEGER NOT NULL DEFAULT 0,
    tags TEXT NOT NULL DEFAULT '[]', recipe TEXT NOT NULL DEFAULT '{}',
    data TEXT NOT NULL DEFAULT '{}', created REAL NOT NULL, updated REAL NOT NULL,
    deleted INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS items_kind ON items(kind, deleted);

CREATE TABLE IF NOT EXISTS item_files (
    item_id TEXT NOT NULL, role TEXT NOT NULL, path TEXT NOT NULL,
    PRIMARY KEY (item_id, role, path)
);

CREATE TABLE IF NOT EXISTS item_usage (
    item_id TEXT NOT NULL, project_id TEXT NOT NULL, PRIMARY KEY (item_id, project_id)
);

CREATE VIRTUAL TABLE IF NOT EXISTS items_fts USING fts5(id UNINDEXED, name, tags, notes);

CREATE TABLE IF NOT EXISTS history (
    id INTEGER PRIMARY KEY AUTOINCREMENT, scope TEXT NOT NULL, action TEXT NOT NULL,
    params TEXT NOT NULL, inverse TEXT NOT NULL, created REAL NOT NULL,
    undone INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS history_scope ON history(scope, id);
"""


class Database:
    """Thread-safe wrapper: one connection, one lock. Plenty for one user."""

    def __init__(self, path: Path | str | None):
        self.path = ":memory:" if path in (None, ":memory:") else str(path)
        if self.path != ":memory:":
            Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(self.path, check_same_thread=False, isolation_level=None)
        self._conn.row_factory = sqlite3.Row
        self._lock = threading.RLock()
        with self._lock:
            if self.path != ":memory:":
                self._conn.execute("PRAGMA journal_mode=WAL")
            self._conn.execute("PRAGMA foreign_keys=ON")
            self._conn.executescript(SCHEMA)
            self._conn.execute(
                "INSERT OR IGNORE INTO meta(key, value) VALUES ('schema_version', ?)", (str(SCHEMA_VERSION),)
            )
            self._add_columns()

    # columns added after the first build (23 Nov 2026): projects are folders, every item lives in one project
    # (or the Shared area), versions stack, Recently deleted keeps things 3 days, built-ins are protected
    ADDED = {
        "projects": [("kind", "TEXT NOT NULL DEFAULT 'folder'"), ("private", "INTEGER NOT NULL DEFAULT 0"),
                     ("cover", "TEXT NOT NULL DEFAULT ''"), ("deleted_at", "REAL NOT NULL DEFAULT 0"),
                     ("updated", "REAL NOT NULL DEFAULT 0")],
        "items": [("project_id", "TEXT"), ("stack", "TEXT"), ("chosen", "INTEGER NOT NULL DEFAULT 0"),
                  ("deleted_at", "REAL NOT NULL DEFAULT 0"), ("builtin", "INTEGER NOT NULL DEFAULT 0")],
    }

    def _add_columns(self) -> None:
        for table, cols in self.ADDED.items():
            have = {r[1] for r in self._conn.execute(f"PRAGMA table_info({table})")}
            for name, decl in cols:
                if name not in have:
                    self._conn.execute(f"ALTER TABLE {table} ADD COLUMN {name} {decl}")
        self._conn.execute("CREATE INDEX IF NOT EXISTS items_project ON items(project_id, deleted)")
        self._conn.execute("CREATE INDEX IF NOT EXISTS items_stack ON items(stack)")

    def execute(self, sql: str, params=()) -> sqlite3.Cursor:
        with self._lock:
            return self._conn.execute(sql, params)

    def query(self, sql: str, params=()) -> list[sqlite3.Row]:
        with self._lock:
            return self._conn.execute(sql, params).fetchall()

    def one(self, sql: str, params=()) -> sqlite3.Row | None:
        with self._lock:
            return self._conn.execute(sql, params).fetchone()

    def transaction(self):
        return _Tx(self)

    def close(self) -> None:
        with self._lock:
            self._conn.close()


class _Tx:
    """One transaction. A transaction opened inside another (the same thread holds the lock) becomes a savepoint
    of the outer one instead of failing with "cannot start a transaction within a transaction" (code review,
    24 Nov 2026: nothing nests today, this keeps a future change from breaking it)."""

    def __init__(self, db: Database):
        self.db = db
        self.name = ""

    def __enter__(self):
        self.db._lock.acquire()
        depth = getattr(self.db, "_tx_depth", 0)
        if depth:
            self.name = f"vyru_sp{depth}"
            self.db._conn.execute(f"SAVEPOINT {self.name}")
        else:
            self.db._conn.execute("BEGIN")
        self.db._tx_depth = depth + 1
        return self.db

    def __exit__(self, exc_type, exc, tb):
        try:
            self.db._tx_depth -= 1
            if self.name:
                if exc_type:
                    self.db._conn.execute(f"ROLLBACK TO {self.name}")
                self.db._conn.execute(f"RELEASE {self.name}")
            else:
                self.db._conn.execute("ROLLBACK" if exc_type else "COMMIT")
        finally:
            self.db._lock.release()
        return False


def dumps(value) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True)


def loads(text: str | None, default=None):
    if text is None:
        return default
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        return default
