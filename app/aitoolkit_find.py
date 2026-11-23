"""Where is AI Toolkit on this PC? A read-only look (asked for on 23 Nov 2026: "I already have AI Toolkit on PC one").

It only looks at folder names and a few of AI Toolkit's own files (run.py, its git version, its Python's package
list). It never opens pictures, captions, configs or trained LoRAs, never starts AI Toolkit and never touches the
graphics card. `Documents\\Manhwa Library` is never entered.
"""
from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
from pathlib import Path

NO_WINDOW = 0x08000000 if sys.platform == "win32" else 0
NEVER = {"manhwa library", "windows", "$recycle.bin", "system volume information", "programdata", "appdata",
         "node_modules", ".git", "venv", ".venv", "__pycache__", "site-packages", "onedrive", "google drive",
         "program files", "program files (x86)", "comfy-desktop"}
UI_PORT = 8675   # AI Toolkit's own web page
PACKAGES = ("import importlib.metadata as m, json\nout = {}\nfor k in ('torch', 'diffusers', 'transformers'):\n"
            "    try:\n        out[k] = m.version(k)\n    except Exception:\n        pass\nprint(json.dumps(out))")


def looks_like_toolkit(folder: Path) -> bool:
    """ostris/ai-toolkit: run.py beside a 'toolkit' package (and usually 'ui' and 'config')."""
    try:
        return (folder / "run.py").is_file() and (folder / "toolkit").is_dir()
    except OSError:
        return False


def search(roots: list[Path], depth: int = 3) -> list[Path]:
    """Folders that are AI Toolkit, down to `depth` levels under each root (names only)."""
    found, seen = [], set()

    def walk(d: Path, left: int):
        try:
            key = str(d.resolve()).lower()
        except OSError:
            return
        if key in seen:
            return
        seen.add(key)
        if looks_like_toolkit(d):
            found.append(d)
            return
        if left <= 0:
            return
        try:
            subs = [x for x in d.iterdir() if x.is_dir() and not x.name.startswith(".")]
        except OSError:
            return
        for x in subs:
            if x.name.lower() in NEVER or x.is_symlink():
                continue
            walk(x, left - 1)
    for r in roots:
        if r.is_dir():
            walk(r, depth)
    return found


def default_roots() -> list[Path]:
    home = Path(os.environ.get("USERPROFILE") or Path.home())
    roots = [home, home / "Desktop", home / "Documents", home / "Downloads", Path("C:/"), Path("C:/pinokio/api"),
             home / "pinokio" / "api"]
    if sys.platform == "win32":
        from .backup import _fixed_drives
        roots += _fixed_drives()   # other disks inside the PC (never cloud drives)
    return [r for r in roots if r.exists()]


def ui_answers(port: int = UI_PORT, timeout: float = 1.5) -> bool:
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=timeout):
            return True
    except OSError:
        return False


def describe(folder: Path, runner=subprocess.run) -> dict:
    """What can be said without starting it: its Python, torch version (from the package list, not imported),
    its git version, whether the web page is part of it."""
    info = {"folder": str(folder), "ui_folder": (folder / "ui").is_dir()}
    for py in (folder / "venv" / "Scripts" / "python.exe", folder / ".venv" / "Scripts" / "python.exe",
               folder.parent / "python_embeded" / "python.exe", folder / "python" / "python.exe"):
        if py.is_file():
            info["python"] = str(py)
            try:
                out = runner([str(py), "-c", PACKAGES], capture_output=True, text=True, timeout=60,
                             creationflags=NO_WINDOW)
                info["packages"] = json.loads((out.stdout or "{}").strip().splitlines()[-1] or "{}")
            except (OSError, ValueError, IndexError, subprocess.TimeoutExpired):
                info["packages"] = None
            break
    head = folder / ".git" / "HEAD"
    if head.is_file():
        ref = head.read_text(encoding="utf-8", errors="replace").strip()
        if ref.startswith("ref: "):
            refp = folder / ".git" / ref[5:]
            info["git"] = (refp.read_text(encoding="utf-8").strip()[:10] if refp.is_file() else ref[5:])
        else:
            info["git"] = ref[:10]
    try:
        info["changed"] = max(p.stat().st_mtime for p in (folder / "run.py", folder / "toolkit"))
    except OSError:
        pass
    return info


def main(say=print) -> int:
    say("Looking for AI Toolkit on this PC (folder names only; nothing is opened or started) …")
    found = search(default_roots())
    say(f"AI Toolkit's web page on port {UI_PORT}: {'answers' if ui_answers() else 'not running'}")
    if not found:
        say("NOT FOUND in your user folders, C:\\ or the other disks (3 levels down).")
        return 1
    for f in found:
        d = describe(f)
        say("FOUND  " + json.dumps(d))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
