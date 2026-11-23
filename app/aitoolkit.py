"""Teach Vyru a face (decided 23 Nov 2026): a LoRA trained on whichever PC you work on, with that PC's AI Toolkit.

Vyru finds AI Toolkit (PC one: C:\\Users\\USER\\AI-Toolkit-Easy-Install\\AI-Toolkit, its own embedded Python), writes
the training set and a config from the recipe in app/lora.py, and runs AI Toolkit's run.py hidden (no browser page,
no black window) when you press Teach it; the process ends when training ends. The LoRA goes into ComfyUI's
loras\\Vyru folder and is tested on real panels: the face must read right in 7 of 8 hard prompts.

Only for returning main characters; until it's done, the reference sheet keeps the face right. The first run on a
12 GB card is a short test (the helper's "aitoolkit-test" mode) that measures memory and time per step.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import time
import zipfile
from pathlib import Path

from .engine.watchdog import PlainError

NO_WINDOW = 0x08000000 if sys.platform == "win32" else 0
NOVA = "NovaAnimeXL_IL_v19.safetensors"
TEST_STEPS = 30
STEP_GUESS_S = 1.6   # seconds per step at 1024 px on a 12 GB card, until the test has measured it


def find(app) -> dict | None:
    """Where AI Toolkit is: your setting, else the usual places, else a look under your home folder (names only)."""
    from .aitoolkit_find import looks_like_toolkit, search
    cand = []
    if app.settings.get("aitoolkit_dir"):
        cand.append(Path(app.settings.get("aitoolkit_dir")))
    home = Path(os.environ.get("USERPROFILE") or Path.home())
    cand += [home / "AI-Toolkit-Easy-Install" / "AI-Toolkit", home / "ai-toolkit", home / "AI-Toolkit"]
    folder = next((c for c in cand if looks_like_toolkit(c)), None)
    cache = app.paths.data / "aitoolkit.json"
    if not folder and cache.is_file():
        try:
            f = Path(json.loads(cache.read_text(encoding="utf-8"))["folder"])
            folder = f if looks_like_toolkit(f) else None
        except (OSError, ValueError, KeyError):
            folder = None
    if not folder and os.name == "nt":
        hits = search([home], depth=3)
        folder = hits[0] if hits else None
    if not folder:
        return None
    py = app.settings.get("aitoolkit_python")
    pys = [Path(py)] if py else []
    pys += [folder.parent / "python_embeded" / "python.exe", folder / "venv" / "Scripts" / "python.exe",
            folder / ".venv" / "Scripts" / "python.exe", folder / "venv" / "bin" / "python"]
    python = next((p for p in pys if p.is_file()), None)
    cache.write_text(json.dumps({"folder": str(folder), "python": str(python or "")}), encoding="utf-8")
    return {"folder": folder, "python": python}


def _nova_file(app) -> Path | None:
    models = app.settings.get("comfy_models_dir")
    if not models:
        return None
    for sub in ("checkpoints", "diffusion_models"):
        for f in (Path(models) / sub).rglob(NOVA):
            return f
    return None


def _speed(app) -> float:
    note = app.paths.data / "aitoolkit_test.json"
    try:
        return float(json.loads(note.read_text(encoding="utf-8")).get("seconds_per_step") or STEP_GUESS_S)
    except (OSError, ValueError):
        return STEP_GUESS_S


def face_status(app, iid: str) -> dict:
    from .lora import BASE_SETTINGS
    item = app.library.get(iid)
    if not item or item["kind"] != "character":
        raise PlainError("That isn't a character.", "no_character")
    data = item["data"]
    out = {"ready": True, "why": "", "fix": "", "trained": bool((data.get("loras") or {}).get("nova")),
           "tries": len(data.get("lora_tries") or []), "passed": (data.get("lora_test") or {}).get("passed"),
           "total": (data.get("lora_test") or {}).get("total"),
           "pictures": len(item["files"].get("sheet", [])) * 3 + len(item["files"].get("reference", [])) + len(data.get("picked_panels") or []),
           "estimate_s": int(BASE_SETTINGS["steps"] * _speed(app) + 600)}
    if data.get("state") != "ready":
        out.update(ready=False, why="Pick the character's sheet first.")
    elif not find(app):
        out.update(ready=False, why="This PC can't teach faces yet: AI Toolkit wasn't found. Her sheet keeps her looking right meanwhile.",
                   fix="Set up teaching faces")
    elif not _nova_file(app):
        out.update(ready=False, why="The picture model faces are taught on (Nova Anime XL) isn't in ComfyUI's models folder.",
                   fix="See the models")
    return out


def teach_job(app, iid: str, overnight: bool = False, again: bool = False) -> dict:
    st = face_status(app, iid)
    if not st["ready"]:
        raise PlainError(st["why"], "cant_teach")
    if again and st["tries"] >= 3:
        raise PlainError("Three tries didn't pass, so Vyru stopped: the sheet or the panels probably disagree about the "
                         "face. Pick panels that look most like her, then try again.", "lora_stopped")
    item = app.library.get(iid)
    steps = [{"name": "Gather the pictures", "block": "lora.package", "params": {"subject": iid, "family": "nova"}},
             {"name": "Teach the face", "block": "lora.train", "params": {"subject": iid}},
             {"name": "Put it in place", "block": "lora.import", "params": {"subject": iid, "family": "nova"}},
             {"name": "Test it on real panels", "block": "lora.check", "params": {"subject": iid}}]
    jid = app.jobs.create(f"Teach Vyru {item['name']}'s face", steps, "heavy", start_now=not overnight, overnight=overnight)
    app.runner.publish_job(jid)
    return {"job": jid, "tonight": overnight}


def write_config(package_zip: Path, work: Path, folder_python: dict, steps: int | None = None, resolution: int | None = None,
                 nova: Path | None = None) -> Path:
    """Unpack the training set and write AI Toolkit's config with real paths (the package uses relative ones)."""
    if work.exists():
        shutil.rmtree(work)
    work.mkdir(parents=True)
    with zipfile.ZipFile(package_zip) as z:
        for n in z.namelist():
            if ".." in Path(n).parts or Path(n).is_absolute():
                raise ValueError("unsafe path in the training set")
        z.extractall(work)
    cfg = json.loads((work / "config.json").read_text(encoding="utf-8"))
    proc = cfg["config"]["process"][0]
    proc["training_folder"] = str(work / "output")
    proc["datasets"][0]["folder_path"] = str(work / "dataset")
    proc["sample"]["prompts"] = []   # Vyru tests on real panels instead of the trainer's samples
    if steps:
        proc["train"]["steps"] = steps
        proc["save"]["save_every"] = steps
    if resolution:
        proc["datasets"][0]["resolution"] = [resolution]
    if nova:
        proc["model"] = {"name_or_path": str(nova), "is_xl": True}
    proc["train"]["disable_sampling"] = True
    out = work / "vyru_train.yaml"
    out.write_text(json.dumps(cfg, indent=1), encoding="utf-8")   # JSON is valid YAML for AI Toolkit's loader
    return out


_STEP = re.compile(r"(\d+)\s*/\s*(\d+)\s*\[")


def run_training(tool: dict, config: Path, on_step=None, stop=None, timeout: float = 6 * 3600) -> dict:
    """AI Toolkit's run.py, hidden; progress read from its own step counter. Returns the last line and the time."""
    if not tool.get("python"):
        raise PlainError("AI Toolkit's Python wasn't found next to it.", "no_aitoolkit_python")
    t0 = time.time()
    env = {**os.environ, "PYTHONUNBUFFERED": "1", "PYTHONIOENCODING": "utf-8"}
    proc = subprocess.Popen([str(tool["python"]), "run.py", str(config)], cwd=str(tool["folder"]), stdout=subprocess.PIPE,
                            stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace", creationflags=NO_WINDOW, env=env)
    last, tail = "", []
    try:
        for chunk in iter(lambda: proc.stdout.read(512), ""):
            tail = (tail + [chunk])[-40:]
            for m in _STEP.finditer(chunk):
                if on_step:
                    on_step(int(m.group(1)), int(m.group(2)))
            if stop and stop():
                proc.kill()
                raise PlainError("Teaching stopped.", "stopped")
            if time.time() - t0 > timeout:
                proc.kill()
                raise PlainError("Teaching took far too long and was stopped.", "too_long")
        code = proc.wait()
    finally:
        if proc.poll() is None:
            proc.kill()
    text = "".join(tail)
    last = text.strip().splitlines()[-1] if text.strip() else ""
    if code != 0:
        why = "your computer's graphics memory was too small" if "out of memory" in text.lower() else last[-200:]
        raise PlainError(f"AI Toolkit stopped: {why}", "training_failed", fix=text[-1500:])
    return {"seconds": round(time.time() - t0, 1), "last": last[-300:]}


def newest_lora(work: Path) -> Path | None:
    found = sorted((work / "output").rglob("*.safetensors"), key=lambda p: p.stat().st_mtime)
    return found[-1] if found else None


# ------------------------------------------------------------------ the quick 12 GB test (from the build helper)

def quick_test(say=print) -> int:
    """A short training on made-up pictures (no one real): 30 steps at 768 px, measuring time per step and whether
    12 GB is enough. Writes data\\aitoolkit_test.json. Run by the build helper in a test copy of Vyru."""
    from PIL import Image, ImageDraw

    from . import lora as lo
    from .core import VyruApp
    from .realcheck import sandbox_app
    app = sandbox_app("aitoolkit-test")
    try:
        tool = find(app)
        if not tool:
            say("FAIL  AI Toolkit not found")
            return 1
        nova = _nova_file(app)
        if not nova:
            say("FAIL  Nova Anime XL isn't in ComfyUI's checkpoints")
            return 1
        say(f"INFO  AI Toolkit: {tool['folder']} · Python: {tool['python']} · base: {nova.name}")
        pics = []
        tmp = app.paths.cache / "made-up-faces"
        tmp.mkdir(parents=True, exist_ok=True)
        for k in range(6):   # simple made-up drawings: a round face with a coloured fringe; nobody real
            im = Image.new("RGB", (768, 768), (230, 225, 215))
            d = ImageDraw.Draw(im)
            d.ellipse((234, 180, 534, 520), fill=(240, 205, 180), outline=(60, 40, 30), width=6)
            d.pieslice((214, 140, 554, 420), 180, 360, fill=(40 + k * 20, 60, 140))
            d.ellipse((310, 320, 340, 350), fill=(30, 30, 30))
            d.ellipse((428, 320, 458, 350), fill=(30, 30, 30))
            f = tmp / f"made-up-{k}.png"
            im.save(f)
            pics.append((str(f), "mdupfc_test, a made-up drawn person, plain background"))
        zip_path = lo.build_package(tmp, "made-up-test", "character", "mdupfc_test", pics, {}, family="nova")
        cfg = write_config(zip_path, app.paths.cache / "aitoolkit-test-run", tool, steps=TEST_STEPS, resolution=768, nova=nova)
        app.gpu.acquire("training")
        peak = {"mb": 0, "first": None, "last": None, "n": 0}

        def step(n, total):
            r = app.monitor.read()
            peak["mb"] = max(peak["mb"], r.used_mb or 0)
            now = time.time()
            if peak["first"] is None:
                peak["first"] = (n, now)
            peak["last"], peak["n"] = (n, now), n
            if n % 10 == 0:
                say(f"INFO  step {n}/{total} · card memory {r.used_mb} MB of {r.total_mb} MB")
        res = run_training(tool, cfg, on_step=step, timeout=3600)
        (n0, t0), (n1, t1) = peak["first"] or (0, 0), peak["last"] or (0, 0)
        per = round((t1 - t0) / (n1 - n0), 2) if n1 > n0 else round(res["seconds"] / TEST_STEPS, 2)
        out = newest_lora(app.paths.cache / "aitoolkit-test-run")
        summary = (f"{TEST_STEPS} steps in {res['seconds']} s (with loading); about {per} s a step; card memory peak "
                   f"{peak['mb']} MB; LoRA file {'made' if out else 'missing'}")
        from .paths import Paths
        Paths().data.joinpath("aitoolkit_test.json").write_text(json.dumps({"seconds_per_step": per, "peak_mb": peak["mb"],
                                                                         "summary": summary, "when": time.time()}), encoding="utf-8")
        say(("PASS  " if out else "FAIL  ") + summary)
        return 0 if out else 1
    finally:
        app.gpu.release_all()
        app.close()
