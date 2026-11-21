"""Technical log. Holds times, counts and codes — never story text or prompts.

Every value passed in is checked: numbers, booleans and short codes
(no spaces) pass; anything that looks like free text is replaced by
"<text:N>" with only its length kept. So a prompt or a line of story can't
end up in a log file even by mistake.
"""
from __future__ import annotations

import json
import re
import threading
import time
from pathlib import Path

_CODE = re.compile(r"^[A-Za-z0-9_.:/\\\-+=#%@]{0,80}$")


def clean(value):
    """Return a log-safe version of one value."""
    if value is None or isinstance(value, (bool, int, float)):
        return value
    if isinstance(value, str):
        return value if _CODE.match(value) else f"<text:{len(value)}>"
    if isinstance(value, (list, tuple)):
        return [clean(v) for v in value[:20]]
    if isinstance(value, dict):
        return {str(k)[:40]: clean(v) for k, v in list(value.items())[:20]}
    return f"<{type(value).__name__}>"


class TechLog:
    def __init__(self, folder: Path | None):
        self.folder = Path(folder) if folder else None
        self._lock = threading.Lock()
        self.recent: list[dict] = []  # kept in memory for the System screen and tests

    def write(self, event: str, **fields) -> dict:
        entry = {"t": round(time.time(), 3), "event": clean(event)}
        entry.update({k: clean(v) for k, v in fields.items()})
        with self._lock:
            self.recent.append(entry)
            del self.recent[:-500]
            if self.folder:
                self.folder.mkdir(parents=True, exist_ok=True)
                day = time.strftime("%Y%m%d")
                with open(self.folder / f"vyru-{day}.log", "a", encoding="utf-8") as f:
                    f.write(json.dumps(entry, ensure_ascii=False) + "\n")
        return entry

    def find(self, event: str) -> list[dict]:
        return [e for e in self.recent if e["event"] == event]


NULL_LOG = TechLog(None)
