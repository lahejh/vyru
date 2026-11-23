"""Installing the Vyru add-on into every SketchUp on this PC and checking it answers (asked for by you,
22 Nov 2026). Run from the build helper with inbox\\realcheck-mode.json: {"mode": "sketchup"}.

Steps: find the SketchUp versions (program folders and AppData), copy the add-on into each Plugins folder
(2017 and later), then check it. A SketchUp that is already open is never touched (it has your model in
it): it only gets a "hello". When none is open, the newest SketchUp is started on an empty model, a small
made-up design is built, resized and undone through the add-on, and that SketchUp is closed again.
"""
from __future__ import annotations

import os
import re
import subprocess
import time
from pathlib import Path

MIN_YEAR = 2017   # the add-on uses only what SketchUp 2017 and later support


def programs(roots: list[str] | None = None) -> list[dict]:
    """[{year, exe}] for every SketchUp program folder."""
    roots = roots or [os.environ.get(k, "") for k in ("ProgramW6432", "ProgramFiles", "ProgramFiles(x86)")]
    found = {}
    for root in [r for r in roots if r]:
        for d in Path(root, "SketchUp").glob("SketchUp 20*"):
            m = re.search(r"(20\d\d)", d.name)
            exe = next((e for e in (d / "SketchUp.exe", d / "SketchUp" / "SketchUp.exe") if e.is_file()), None)
            if m and exe:   # newer versions keep the program one folder deeper
                found.setdefault(int(m.group(1)), str(exe))
    return [{"year": y, "exe": e} for y, e in sorted(found.items())]


def running_pids() -> list[int]:
    """Process ids of SketchUp programs open now (Windows)."""
    if os.name != "nt":
        return []
    out = subprocess.run(["tasklist", "/FI", "IMAGENAME eq SketchUp.exe", "/FO", "CSV", "/NH"],
                         capture_output=True, text=True, timeout=30).stdout
    return [int(m.group(1)) for m in re.finditer(r'"SketchUp\.exe","(\d+)"', out)]


def _empty_model(exe: str) -> Path | None:
    """A copy of one of SketchUp's own empty templates, opened as the model so no welcome window waits."""
    from .paths import Paths
    templates = sorted(Path(exe).parent.glob("resources/*/Templates/*.skp"))
    pick = next((t for t in templates if "millimet" in t.name.lower()), templates[0] if templates else None)
    if not pick:
        return None
    folder = Paths().logs / "sketchup-check"
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / "made-up-check.skp"
    target.write_bytes(pick.read_bytes())
    return target


def _hello(port: int, wait: float, client_factory) -> dict | None:
    from .clients.http import ServiceDown
    end = time.time() + wait
    while True:
        try:
            return client_factory(port).hello()
        except (ServiceDown, OSError, ValueError):
            if time.time() >= end:
                return None
            time.sleep(2)


def _try_design(client, say) -> bool:
    """A small made-up design built, read back, resized and undone in the SketchUp Vyru started."""
    parts = [
        {"name": "made-up check base", "shape": "box", "size_mm": [400, 300, 20], "position_mm": [0, 0, 0],
         "material": "made-up oak"},
        {"name": "made-up check post", "shape": "cylinder", "size_mm": [40, 40, 300], "position_mm": [180, 130, 20],
         "material": "made-up steel"},
        {"name": "made-up check shade", "shape": "cone", "size_mm": [200, 200, 120], "position_mm": [100, 50, 320],
         "material": "made-up linen", "top_mm": 100}]
    mats = [{"name": "made-up oak", "color": [0.6, 0.45, 0.3]}, {"name": "made-up steel", "color": [0.7, 0.7, 0.72]},
            {"name": "made-up linen", "color": [0.9, 0.88, 0.8]}]
    ok = True
    built = client.call("build", parts=parts, materials=mats)
    names = sorted(built.get("parts") or [])
    good = names == sorted(p["name"] for p in parts)
    say(f"{'PASS' if good else 'FAIL'}  Built a made-up design of 3 parts (box, cylinder, cut-off cone) — {names}")
    ok &= good
    listed = client.call("list_parts")
    sizes = {n: v.get("size_mm") for n, v in (listed or {}).items()}
    good = sizes.get("made-up check base") == [400, 300, 20]
    say(f"{'PASS' if good else 'FAIL'}  Parts read back in millimetres — {sizes}")
    ok &= good
    changed = client.call("set_size", name="made-up check base", axis="x", mm=500)
    good = (changed or {}).get("size_mm") == [500.0, 300, 20] or (changed or {}).get("size_mm") == [500, 300, 20]
    say(f"{'PASS' if good else 'FAIL'}  One part resized exactly (400 → 500 mm wide) — {changed}")
    ok &= good
    left = {}
    for _ in range(2):   # the resize, then the build (SketchUp runs an undo a moment after it is asked)
        client.call("undo")
        time.sleep(1)
    for _ in range(5):
        left = client.call("list_parts") or {}
        if not left:
            break
        time.sleep(1)
    good = not left
    say(f"{'PASS' if good else 'FAIL'}  Undone in SketchUp, the model is empty again — {sorted(left) or 'no parts'}")
    return ok and good


def check(say=print, appdata: str | None = None, roots: list[str] | None = None, port: int | None = None,
          launch=None, pids=None, client_factory=None, wait: float = 180, build_in_open: bool = False,
          clear_vyru_parts: bool = False) -> int:
    """build_in_open: only when you've opened a new, empty model for it — the made-up design is built in the
    open SketchUp, then undone."""
    from .clients.sketchup import SketchUpClient
    from .config import Settings
    from .paths import Paths
    from .sketchup_install import install, plugin_folders
    port = port or int(Settings(Paths().settings_file).get("sketchup_port"))
    client_factory = client_factory or (lambda p: SketchUpClient(p, timeout=20))
    progs = programs(roots)
    folders = {f["year"]: f for f in plugin_folders(appdata)}
    base = Path(appdata or os.environ.get("APPDATA", "")) / "SketchUp"
    for p in progs:   # a SketchUp never opened yet has no AppData folder: its Plugins folder is the usual one
        folders.setdefault(p["year"], {"year": p["year"], "plugins": str(base / f"SketchUp {p['year']}" / "SketchUp" / "Plugins"),
                                       "installed": False})
    say(f"INFO  SketchUp programs: {', '.join(str(p['year']) for p in progs) or 'none found'}; "
        f"settings folders: {', '.join(str(y) for y in sorted(folders)) or 'none'}")
    if not folders:
        say("FAIL  No SketchUp found on this PC.")
        return 1
    failed = 0
    installed = []
    for year in sorted(folders):
        f = folders[year]
        if year < MIN_YEAR:
            say(f"INFO  SketchUp {year}: older than {MIN_YEAR}, the add-on isn't installed there")
            continue
        try:
            files = install(f["plugins"])
            same = all(Path(x).exists() for x in files)
            installed.append(year)
            say(f"{'PASS' if same else 'FAIL'}  SketchUp {year}: add-on {'updated' if f['installed'] else 'installed'} in {f['plugins']}")
            failed += not same
        except OSError as e:
            failed += 1
            say(f"FAIL  SketchUp {year}: couldn't copy the add-on ({e})")
    if not installed:
        return 1
    open_now = (pids or running_pids)()
    if clear_vyru_parts and not open_now:   # the parts are in your model: nothing to do until it is open
        say("WAIT  SketchUp isn't open: open the model with Vyru's parts in it, then ask again (nothing was started)")
        return 1   # never 3: the build helper would take 3 as "Vyru is open" and run the full real check later
    if open_now:
        hello = _hello(port, 4, client_factory)
        if hello and clear_vyru_parts:   # with your OK: only the groups Vyru made are taken out (one undo step)
            client = client_factory(port)
            before = sorted(client.call("list_parts") or {})
            client.call("build", parts=[], materials=[], replace=True)
            after = sorted(client.call("list_parts") or {})
            say(f"{'PASS' if not after else 'FAIL'}  Took out the {len(before)} part(s) Vyru had made in the open model "
                f"({', '.join(before)[:300]}); your own drawing was left alone")
            return 0 if not after else 1
        if hello and build_in_open:
            say(f"PASS  The open SketchUp answers (SketchUp {hello.get('sketchup')}, add-on {hello.get('addon')})")
            client = client_factory(port)
            if client.call("list_parts"):
                say("FAIL  The open model already has parts made by Vyru, so nothing was built in it")
                return 1
            try:
                failed += not _try_design(client, say)
            except Exception as e:  # noqa: BLE001
                failed += 1
                say(f"FAIL  The made-up design couldn't be built: {type(e).__name__}: {str(e)[:200]}")
        elif hello:
            say(f"PASS  The open SketchUp answers (SketchUp {hello.get('sketchup')}, add-on {hello.get('addon')}); "
                "your open model was not touched")
            try:   # only looks: which parts made by Vyru are in the open model
                parts = sorted(client_factory(port).call("list_parts") or {})
                say(f"INFO  Parts made by Vyru in the open model: {len(parts)}" + (f" ({', '.join(parts)[:400]})" if parts else ""))
            except Exception:  # noqa: BLE001
                pass
        else:
            say("INFO  SketchUp is open, so it wasn't touched; it loads the add-on the next time it starts")
        return 1 if failed else 0
    exe = next((p["exe"] for p in reversed(progs) if p["year"] in installed), None)
    if not exe:
        say("INFO  No SketchUp program found to start; it loads the add-on the next time it starts")
        return 1 if failed else 0
    log = Path(os.environ.get("TEMP") or os.environ.get("TMP") or ".") / "vyru_sketchup_addon.log"
    log.unlink(missing_ok=True)
    model = _empty_model(exe)
    say(f"INFO  Starting {exe} on {'a copy of its empty template' if model else 'an empty model'} to check the add-on "
        "(closed again afterwards)")
    proc = (launch or (lambda e: subprocess.Popen([e] + ([str(model)] if model else []))))(exe)
    try:
        hello = _hello(port, wait, client_factory)
        if not hello:
            seen = log.read_text(encoding="utf-8", errors="replace").strip() if log.exists() else ""
            if "listening" in seen or "not listening" in seen:
                why = f"the add-on wrote: {seen.splitlines()[-1]}"
            elif seen:
                why = ("SketchUp found the add-on but didn't switch it on: it is probably asking whether to allow "
                       "the unsigned extension 'Vyru' (Extension Manager)")
            else:
                why = "SketchUp didn't get as far as its add-ons (a welcome, sign-in or licence window may be waiting)"
            say(f"FAIL  SketchUp started but the add-on didn't answer within {int(wait)} s: {why}")
            return 1
        say(f"PASS  The add-on answers inside SketchUp {hello.get('sketchup')} (add-on {hello.get('addon')})")
        try:
            failed += not _try_design(client_factory(port), say)
        except Exception as e:  # noqa: BLE001 - reported, then SketchUp is closed
            failed += 1
            say(f"FAIL  The made-up design couldn't be built: {type(e).__name__}: {str(e)[:200]}")
    finally:
        try:
            proc.kill()   # only the SketchUp started here, with nothing of yours in it
        except Exception:  # noqa: BLE001
            pass
        say("INFO  Closed the SketchUp started for the check")
    return 1 if failed else 0
