"""Build helper — only for the build, started by you with BuildHelper.bat.

Claude's shell on this PC can't start Windows programs, so while this window is
open it watches C:\\Vyru\\inbox\\ for a request file and runs ONE of Vyru's own
checks — nothing else:

  selfcheck        every automatic test
  realcheck        the real check on the graphics card (made-up pictures only)
  check-installed  the read-only list of what's installed
  setup            installs what's still missing from the approved list
  node-info        saves ComfyUI's description of every node (read-only)
  heatcheck        20 made-up pictures in a row, logging the card temperature
  qualitycheck     the quality checks on made-up good and bad pictures
  writingcheck     a made-up chapter written, made into a lettered webtoon, and a made-up novel imported

Each run is a fresh Vyru process, so the newest code is always used. Output goes
live to logs\\helper-<id>.txt. Close this window to stop it.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

from .paths import Paths

ALLOWED = {
    "selfcheck": ["-m", "app.selfcheck"],
    "realcheck": ["-m", "app.realcheck", "--yes"],
    "check-installed": ["-m", "app.setup_pc", "--check-only"],
    "setup": ["-m", "app.setup_pc", "--yes"],
    "node-info": ["-m", "app.realcheck", "--node-info"],
    "heatcheck": ["-m", "app.realcheck", "--yes", "--heat", "20"],
    "qualitycheck": ["-m", "app.realcheck", "--yes", "--quality"],
    "writingcheck": ["-m", "app.realcheck", "--yes", "--writing"],
}


def read_request(path: Path) -> tuple[str, list[str]] | None:
    """A request is {"run": "<one of ALLOWED>"}. Anything else is ignored and left for you to see."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    name = data.get("run") if isinstance(data, dict) else None
    if not isinstance(name, str) or name not in ALLOWED or not re.fullmatch(r"[\w-]{1,40}", path.stem):
        return None
    return name, ALLOWED[name]


_STARTED = time.time()


def _code_changed() -> bool:
    here = Path(__file__)
    try:
        return here.stat().st_mtime > _STARTED + 1
    except OSError:
        return False


def serve(paths: Paths, once: bool = False, python: str = sys.executable, say=print) -> None:
    inbox, logs = paths.root / "inbox", paths.logs
    inbox.mkdir(exist_ok=True)
    logs.mkdir(exist_ok=True)
    say(__doc__)
    say("Waiting for requests …")
    later: dict[str, float] = {}   # checks that wait for Vyru to be closed: when to try again
    while True:
        for req in sorted(inbox.glob("*.request")):
            if later.get(req.stem, 0) > time.time():
                continue
            parsed = read_request(req)
            if not parsed:
                req.rename(req.with_suffix(".ignored"))
                say(f"Ignored {req.name} (not one of Vyru's checks).")
                continue
            name, args = parsed
            rid = req.stem
            log = logs / f"helper-{rid}.txt"
            say(time.strftime("%H:%M ") + f"Running {name} …")
            req.rename(req.with_suffix(".running"))
            env = {**os.environ, "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8"}  # °C, arrows and dashes in logs
            with open(log, "w", encoding="utf-8", buffering=1) as out:
                code = subprocess.call([python, "-u", *args], cwd=paths.root, stdout=out, stderr=subprocess.STDOUT,
                                       stdin=subprocess.DEVNULL, env=env)
            if code == 3 and name == "realcheck":   # Vyru is open: the check waits and tries again every minute
                req.with_suffix(".running").rename(req)
                later[rid] = time.time() + 60
                say(time.strftime("%H:%M ") + f"{name} waits until Vyru is closed.")
                continue
            later.pop(rid, None)
            (inbox / f"{rid}.done").write_text(json.dumps({"run": name, "exit": code, "log": log.name}), encoding="utf-8")
            req.with_suffix(".running").unlink(missing_ok=True)
            say(time.strftime("%H:%M ") + f"{name} finished (exit {code}).")
            from .housekeeping import prune
            prune(paths, say)   # each kind of check keeps only its latest run
        if once:
            return
        if _code_changed():  # Claude updated Vyru: start again with the new code
            say("Vyru was updated; restarting the helper with the new version …")
            os.execv(python, [python, "-m", "app.buildhelper"])
        time.sleep(3)


if __name__ == "__main__":
    serve(Paths())
