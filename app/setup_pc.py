"""One-time setup on this PC. Setup.bat runs it with a Python you already have.

1. Checks what's installed (read-only).
2. Shows what's still missing, with exact sizes and sources.
3. Only after you type Y: makes Vyru's Python environment (reusing the
   packages you already have), installs what's missing, and downloads the
   approved models into the right folders, each checked against its checksum.

ComfyUI's own program files are never changed, and its Python only gets the
packages of a custom node you approved (ComfyUI-GGUF: gguf, sentencepiece,
protobuf). Everything is written to a plain log in logs\\setup-*.txt.
"""
from __future__ import annotations

import sys as _sys

for _stream in (_sys.stdout, _sys.stderr):  # a Windows console without UTF-8 must never crash a run
    try:
        _stream.reconfigure(errors="replace")
    except (AttributeError, ValueError):
        pass

import os
import subprocess
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path

from . import downloads, inventory
from .config import Settings
from .paths import Paths

TORCH_INDEX = "https://download.pytorch.org/whl/cu124"
NO_WINDOW = inventory.NO_WINDOW


@dataclass
class Step:
    title: str
    size: str
    action: object          # callable run after approval
    source: str = ""


@dataclass
class Plan:
    steps: list[Step] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)


def comfy_models_default() -> Path | None:
    local = os.environ.get("LOCALAPPDATA")
    if not local:
        return None
    p = Path(local) / "Comfy-Desktop" / "ComfyUI-Shared" / "models"
    return p if p.is_dir() else None


def comfy_python_guesses() -> tuple:
    local = os.environ.get("LOCALAPPDATA", "")
    found = []
    base = Path(local) / "Comfy-Desktop" / "ComfyUI-Installs"
    if base.is_dir():
        for pattern in ("*/.venv/Scripts/python.exe", "*/*/.venv/Scripts/python.exe"):
            found += [str(p) for p in base.glob(pattern)]
    docs = Path(os.environ.get("USERPROFILE", "")) / "Documents" / "ComfyUI" / ".venv" / "Scripts" / "python.exe"
    if docs.exists():
        found.append(str(docs))
    return tuple(found)


class Runner:
    """Runs commands and keeps a plain log. Swappable in tests."""

    def __init__(self, log: list[str]):
        self.log = log

    QUIET = 900.0   # stopped when it has printed nothing at all for this long (it's stuck)

    def __call__(self, cmd: list[str], timeout: float = 3600, quiet: float | None = None) -> int:
        """Runs a command and shows its output live, so long installs don't look stuck. It's stopped when it has
        printed nothing at all for `quiet` seconds, or after `timeout` in all (code review, 24 Nov 2026: the old
        check only ran when a whole new line came, so a stuck install waited forever). Any output counts, also
        pip's progress bar, which redraws one line without starting a new one, so a big healthy download isn't
        taken for stuck."""
        import threading
        quiet = self.QUIET if quiet is None else quiet
        self.log.append("$ " + " ".join(cmd))
        p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, bufsize=0, creationflags=NO_WINDOW)
        tail: list[str] = []
        last = [time.monotonic()]

        def show(raw: bytes):
            line = raw.decode("utf-8", "replace").rstrip()
            if line:
                print("     " + line[:150], flush=True)
                tail.append(line)
                del tail[:-40]

        def read():
            pending = b""
            while True:
                chunk = p.stdout.read(4096)
                if not chunk:
                    break
                last[0] = time.monotonic()
                pending += chunk
                *lines, pending = pending.split(b"\n")
                for ln in lines:   # Windows ends lines with \r\n; a progress bar redraws with \r alone
                    show(ln.rstrip(b"\r").split(b"\r")[-1])   # only its last state
            if pending:
                show(pending.rstrip(b"\r").split(b"\r")[-1])
        reader = threading.Thread(target=read, daemon=True)
        reader.start()
        start = time.monotonic()
        stopped = ""
        while p.poll() is None:
            now = time.monotonic()
            if now - last[0] > quiet:
                stopped = f"stopped: nothing printed for {int(quiet)} s"
            elif now - start > timeout:
                stopped = f"stopped: still running after {int(timeout)} s"
            if stopped:
                p.kill()
                break
            time.sleep(0.2)
        code = p.wait()
        reader.join(5)
        self.log += ["  " + line for line in tail] + ([f"  ({stopped})"] if stopped else [])
        return code


def build_plan(paths: Paths, report: inventory.Report, run, comfy_models: Path | None, opener=downloads._open,
               python_exe: str = sys.executable) -> Plan:
    plan = Plan()
    env_py = paths.python / "env" / "Scripts" / "python.exe"
    audio_py = paths.python / "audio" / "Scripts" / "python.exe"

    # 1. Vyru's own environment, sharing the packages your Python already has
    if not env_py.exists():
        plan.steps.append(Step(f"Make Vyru's Python environment from your Python {'.'.join(map(str, report.chosen.version))}"
                               " (reuses the packages it already has)", "no download",
                               lambda: run([python_exe, "-m", "venv", "--system-site-packages", str(paths.python / "env")])))
    missing = report.missing("main")
    if missing:
        plan.steps.append(Step("Install the missing core packages: " + ", ".join(missing), "about 5–40 MB each",
                               lambda m=missing: run([str(env_py), "-m", "pip", "install", "--upgrade", *m]), "PyPI"))

    # 2. Audio environment
    audio_missing = report.missing("audio")
    if audio_missing:
        torch_ok = not any(n in ("torch", "torchaudio") for n in audio_missing)
        size = "about 0.3 GB" if torch_ok else "about 3 GB (PyTorch with CUDA is most of it)"

        def make_audio():
            if not audio_py.exists():
                if run([python_exe, "-m", "venv", "--system-site-packages", str(paths.python / "audio")]) != 0:
                    return 1
            return run([str(audio_py), "-m", "pip", "install", "chatterbox-tts", "faster-whisper",
                        "--extra-index-url", TORCH_INDEX], timeout=7200)
        plan.steps.append(Step("Audio environment: " + ", ".join(audio_missing), size, make_audio,
                               "PyPI and download.pytorch.org"))
    else:
        plan.notes.append("Audio: everything needed is already installed and will be reused.")

    # 3. Approved downloads for the parts being built now
    plan.notes.append("Item 10 (text reading) needs no download: its models come inside the RapidOCR package.")
    partial = paths.cache / "downloads"
    for item in downloads.CATALOG:
        if item.part != "now":
            continue
        if item.number == 4 and report.ffmpeg:
            plan.notes.append(f"Item 4 (ffmpeg) is already installed ({report.ffmpeg}) and will be reused.")
            continue
        if item.target == "comfy" and comfy_models is None:
            plan.notes.append(f"Item {item.number} ({item.name}) skipped: ComfyUI's models folder wasn't found.")
            continue
        try:
            downloads.resolve(item, paths.root, comfy_models, opener)
        except (OSError, LookupError, ValueError) as e:
            plan.notes.append(f"Item {item.number} ({item.name}) couldn't be looked up: {e}")
            continue
        todo = [s for s in item.specs if not (s.dest.exists() and (s.size is None or s.dest.stat().st_size == s.size))]
        if item.unzip == ("*",):
            todo = [s for s in todo if not downloads.unzipped(s)]
        elif item.unzip and any((s.dest.parent / m).exists() for s in item.specs for m in item.unzip):
            todo = []
        here = []
        for s in list(todo):   # the same file already somewhere else on this PC: reuse it, don't download again
            other = downloads.found_elsewhere(s, comfy_models if item.target == "comfy" else paths.root / "models")
            if other:
                todo.remove(s)
                here.append(f"{s.dest.name} (already at {other})")
        if here:
            plan.notes.append(f"Item {item.number} ({item.name}): already on this PC: " + "; ".join(here))
        if not todo:
            plan.notes.append(f"Item {item.number} ({item.name}) is already installed.")
            continue
        size = downloads.human(sum(s.size or 0 for s in todo))
        src = todo[0].url.split("/")[2]

        def fetch(specs=todo, it=item):
            for s in specs:
                downloads.download(s, partial, opener)
                if it.unzip:
                    downloads.keep_from_zip(s.dest, it.unzip, s.dest.parent)
            return 0
        plan.steps.append(Step(f"Item {item.number}: {item.name} ({item.licence})", size, fetch, src))
    return plan


def show(plan: Plan) -> str:
    lines = ["", "Still to install:"]
    if not plan.steps:
        lines.append("  nothing — everything needed now is already here")
    for i, s in enumerate(plan.steps, 1):
        lines.append(f"  {i}. {s.title} — {s.size}" + (f" — from {s.source}" if s.source else ""))
    for n in plan.notes:
        lines.append(f"  note: {n}")
    return "\n".join(lines) + "\n"


def run_plan(plan: Plan, log: list[str], say=print) -> bool:
    ok = True
    for i, s in enumerate(plan.steps, 1):
        say(f"[{i}/{len(plan.steps)}] {s.title} …")
        log.append(f"STEP {i}: {s.title}")
        try:
            code = s.action()
        except Exception as e:  # noqa: BLE001 — report and carry on with the other steps
            code = 1
            log.append(f"  failed: {type(e).__name__}: {e}")
        if code:
            ok = False
            say("     didn't finish — the log says why; the other steps carry on")
        else:
            say("     done")
    return ok


def main(argv: list[str] | None = None, ask=input, say=print, opener=downloads._open) -> int:
    argv = argv or []
    paths = Paths().ensure()
    log: list[str] = [time.strftime("Vyru setup — %Y-%m-%d %H:%M")]
    run = Runner(log)
    report = inventory.check(extra_pythons=comfy_python_guesses(),
                             env_python=str(paths.python / "env" / "Scripts" / "python.exe"),
                             audio_python=str(paths.python / "audio" / "Scripts" / "python.exe"))
    text = inventory.plain(report)
    say(text)
    log.append(text)
    if report.chosen is None:
        say("No Python 3.12 or newer was found (ComfyUI's own isn't used). Vyru needs its own private Python: "
            "install Python 3.12 or newer from python.org, then run Setup again.")
        _write_log(paths, log)
        return 2
    settings = Settings(paths.settings_file)
    comfy_models = Path(settings.get("comfy_models_dir")) if settings.get("comfy_models_dir") else comfy_models_default()
    if comfy_models and not settings.get("comfy_models_dir"):
        settings.update({"comfy_models_dir": str(comfy_models),
                         "comfy_output_dir": str(comfy_models.parent / "output")})
    plan = build_plan(paths, report, run, comfy_models, opener, python_exe=report.chosen.path)
    say(show(plan))
    log.append(show(plan))
    if "--check-only" in argv or not plan.steps:
        _write_log(paths, log)
        return 0
    if "--yes" in argv:  # started by the build helper: the list is already approved
        answer = "y"
    else:
        answer = ask("Install all of this now? Type Y and press Enter (anything else stops): ").strip().lower()
    if answer != "y":
        say("Nothing was installed.")
        log.append("You chose not to install.")
        _write_log(paths, log)
        return 0
    ok = run_plan(plan, log, say)
    path = _write_log(paths, log)
    say(("All done." if ok else "Finished with problems.") + f" The log is in {path}")
    return 0 if ok else 1


def _write_log(paths: Paths, log: list[str]) -> Path:
    paths.logs.mkdir(parents=True, exist_ok=True)
    path = paths.logs / time.strftime("setup-%Y%m%d-%H%M%S.txt")
    path.write_text("\n".join(log) + "\n", encoding="utf-8")
    return path


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
