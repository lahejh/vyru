"""Keeping Vyru's own logs and check folders from piling up (asked for 22 Nov 2026).

Each kind of check keeps only its latest run; build-helper logs and requests keep the last few; Vyru's day logs
keep two weeks. Only Vyru's own files in logs\\ and inbox\\ are touched; nothing of your work."""
from __future__ import annotations

import re
import shutil
import time
from pathlib import Path

KEEP_LATEST = {   # kind of file or folder in logs\ -> how many of the newest to keep
    "partscheck": 1, "selfcheck": 1, "writingcheck": 1, "qualitycheck": 1, "realcheck": 1, "servecheck": 1,
    "guidecheck": 1, "setup": 1, "heatcheck": 1, "cleanupcheck": 1, "helper": 5,
}
DAY_LOGS_DAYS = 14
INBOX_KEEP = 5


def _kind(name: str) -> str | None:
    m = re.match(r"([a-z]+)-\d", name)
    return m.group(1) if m and m.group(1) in KEEP_LATEST else None


def prune(paths, say=None) -> dict:
    """Removes older check runs, helper logs, day logs and helper requests. Returns what was removed."""
    removed = {"folders": 0, "files": 0}
    logs = Path(paths.logs)
    if logs.is_dir():
        groups: dict[str, list[Path]] = {}
        for p in logs.iterdir():
            kind = _kind(p.name)
            if kind:
                groups.setdefault(kind, []).append(p)
        for kind, items in groups.items():
            items.sort(key=lambda p: p.stat().st_mtime, reverse=True)
            for old in items[KEEP_LATEST[kind]:]:
                _remove(old, removed)
        cutoff = time.time() - DAY_LOGS_DAYS * 86400
        for p in logs.glob("vyru-*.log"):
            if p.stat().st_mtime < cutoff:
                _remove(p, removed)
        for name in ("sheets",):
            if (logs / name).exists():
                _remove(logs / name, removed)
    inbox = Path(paths.root) / "inbox"
    if inbox.is_dir():
        done = sorted((p for p in inbox.glob("*.done")), key=lambda p: p.stat().st_mtime, reverse=True)
        for old in done[INBOX_KEEP:]:
            _remove(old, removed)
            req = old.with_suffix(".request")
            if req.exists():
                _remove(req, removed)
        for p in inbox.glob("*.ignored"):
            _remove(p, removed)
    if say and (removed["folders"] or removed["files"]):
        say(f"Tidied old check runs and logs: {removed['folders']} folders, {removed['files']} files.")
    return removed


def _remove(p: Path, removed: dict) -> None:
    try:
        if p.is_dir():
            shutil.rmtree(p, ignore_errors=True)
            removed["folders"] += 1
        else:
            p.unlink(missing_ok=True)
            removed["files"] += 1
    except OSError:
        pass
