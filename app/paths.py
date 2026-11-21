"""Folder layout of a Vyru install (C:\\Vyru on Windows).

Code, templates, workflows, the SketchUp add-on and docs are in Git.
Everything else (data, library, projects, cache, backups, logs, private
Python and tools) stays out of Git and never leaves the PC.
"""
from __future__ import annotations

import os
from pathlib import Path

IN_GIT = ["app", "web", "templates", "workflows", "addons/sketchup", "docs", "tests"]
NOT_IN_GIT = ["python", "tools", "data", "library", "projects", "cache", "backups", "logs", "models"]


class Paths:
    """All folders, resolved from one root."""

    def __init__(self, root: str | os.PathLike | None = None):
        if root is None:
            root = os.environ.get("VYRU_ROOT") or Path(__file__).resolve().parent.parent
        self.root = Path(root).resolve()

    def __repr__(self) -> str:
        return f"Paths({str(self.root)!r})"

    # code side
    @property
    def app(self) -> Path: return self.root / "app"
    @property
    def web(self) -> Path: return self.root / "web"
    @property
    def templates(self) -> Path: return self.root / "templates"
    @property
    def workflows(self) -> Path: return self.root / "workflows"
    @property
    def addons(self) -> Path: return self.root / "addons"
    @property
    def docs(self) -> Path: return self.root / "docs"
    @property
    def tests(self) -> Path: return self.root / "tests"

    # data side
    @property
    def python(self) -> Path: return self.root / "python"
    @property
    def tools(self) -> Path: return self.root / "tools"
    @property
    def data(self) -> Path: return self.root / "data"
    @property
    def library(self) -> Path: return self.root / "library"
    @property
    def projects(self) -> Path: return self.root / "projects"
    @property
    def cache(self) -> Path: return self.root / "cache"
    @property
    def backups(self) -> Path: return self.root / "backups"
    @property
    def logs(self) -> Path: return self.root / "logs"
    @property
    def models(self) -> Path: return self.root / "models"

    @property
    def database(self) -> Path: return self.data / "vyru.db"
    @property
    def settings_file(self) -> Path: return self.data / "settings.json"

    def ensure(self) -> "Paths":
        """Create every folder that should exist. Safe to call often."""
        for name in IN_GIT:
            (self.root / name).mkdir(parents=True, exist_ok=True)
        for name in NOT_IN_GIT:
            getattr(self, name).mkdir(parents=True, exist_ok=True)
        for sub in ("characters", "style_kits", "materials", "places", "voices", "poses", "results"):
            (self.library / sub).mkdir(exist_ok=True)
        (self.models / "checks").mkdir(exist_ok=True)
        return self

    def inside(self, path: str | os.PathLike) -> bool:
        """True if path is inside the Vyru folder (used before any delete)."""
        try:
            Path(path).resolve().relative_to(self.root)
            return True
        except ValueError:
            return False


class SandboxPaths(Paths):
    """Vyru's real code, models and tools with a made-up sandbox for everything you make and keep
    (data, library, projects, cache, backups, logs). Used when Claude tests the real page, so your
    own projects and pictures are never shown or touched."""

    def __init__(self, sandbox: str | os.PathLike, root: str | os.PathLike | None = None):
        super().__init__(root)
        self.sandbox = Path(sandbox).resolve()

    def __repr__(self) -> str:
        return f"SandboxPaths({str(self.sandbox)!r}, {str(self.root)!r})"

    data = property(lambda self: self.sandbox / "data")
    library = property(lambda self: self.sandbox / "library")
    projects = property(lambda self: self.sandbox / "projects")
    cache = property(lambda self: self.sandbox / "cache")
    backups = property(lambda self: self.sandbox / "backups")
    logs = property(lambda self: self.sandbox / "logs")
