"""Finding the SketchUp versions on this PC and installing the Vyru add-on into one of them.

Installing only happens when you press Install for that version (it copies two
files into that SketchUp's Plugins folder); removing takes them out again."""
from __future__ import annotations

import os
import re
import shutil
from pathlib import Path

ADDON = Path(__file__).resolve().parents[1] / "addons" / "sketchup"
CURVED_FROM = (1, 2)   # the add-on version that draws curved parts (turned, ring, handle, arch)


def addon_version(rb: Path) -> str | None:
    """The version written in an add-on's loader file (ex.version = '1.2')."""
    try:
        m = re.search(r"ex\.version\s*=\s*'([\d.]+)'", Path(rb).read_text(encoding="utf-8"))
        return m.group(1) if m else None
    except OSError:
        return None


def _tuple(v) -> tuple:
    try:
        return tuple(int(x) for x in str(v).split("."))
    except ValueError:
        return (0,)


def draws_curves(version) -> bool:
    return _tuple(version) >= CURVED_FROM


def plugin_folders(appdata: str | None = None) -> list[dict]:
    """[{year, plugins, installed}] for every SketchUp found under the user's AppData."""
    base = Path(appdata or os.environ.get("APPDATA", "")) / "SketchUp"
    out = []
    if base.is_dir():
        for d in sorted(base.glob("SketchUp 20*")):
            m = re.search(r"(20\d\d)", d.name)
            plugins = d / "SketchUp" / "Plugins"
            if m:
                have = addon_version(plugins / "vyru_addon.rb")
                ours = addon_version(ADDON / "vyru_addon.rb")
                out.append({"year": int(m.group(1)), "plugins": str(plugins), "installed": have is not None,
                            "version": have, "update": bool(have and ours and _tuple(have) < _tuple(ours))})
    return out


def install(plugins: str) -> list[str]:
    target = Path(plugins)
    target.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(ADDON / "vyru_addon.rb", target / "vyru_addon.rb")
    shutil.copytree(ADDON / "vyru_addon", target / "vyru_addon", dirs_exist_ok=True)
    return [str(target / "vyru_addon.rb"), str(target / "vyru_addon")]


def remove(plugins: str) -> None:
    target = Path(plugins)
    (target / "vyru_addon.rb").unlink(missing_ok=True)
    shutil.rmtree(target / "vyru_addon", ignore_errors=True)
