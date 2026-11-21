"""What this PC already has — checked before anything is downloaded.

Read-only: lists the installed Pythons and their packages, PyTorch with CUDA,
ffmpeg and the NVIDIA driver, compares them with what Vyru needs, and says
what is still missing. It never installs, updates or deletes anything.
ComfyUI's own Python is listed but never chosen for Vyru, so ComfyUI can't
be broken by Vyru's packages.

    python -m app.inventory
"""
from __future__ import annotations

import json
import re
import subprocess
import sys
from dataclasses import dataclass, field

NEEDS_MAIN = {"pillow": "10.0", "numpy": "1.26", "opencv-python-headless": "4.8", "onnxruntime-directml": "1.18",
              "rapidocr": "2.0", "tokenizers": "0.15", "pypdf": "4.0", "python-docx": "1.1"}
NEEDS_AUDIO = {"torch": "2.4", "torchaudio": "2.4", "chatterbox-tts": "0.1.4", "faster-whisper": "1.0"}
ALTERNATIVES = {  # an installed alternative counts as having it
    "opencv-python-headless": ("opencv-python", "opencv-contrib-python", "opencv-contrib-python-headless"),
    "onnxruntime-directml": ("onnxruntime-gpu",),
}
MIN_PYTHON = (3, 12)
NEWEST_TESTED = (3, 13)  # newer ones work if every wheel exists; checked when installing
NO_WINDOW = 0x08000000 if sys.platform == "win32" else 0

_PROBE = "import sys,json;print(json.dumps({'v':list(sys.version_info[:3]),'venv':sys.prefix!=sys.base_prefix}))"
_TORCH = ("import json,torch;print(json.dumps({'v':torch.__version__,'cuda':torch.cuda.is_available(),"
          "'cuda_v':torch.version.cuda}))")


def run(cmd: list[str], timeout: float = 120) -> tuple[int, str]:
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, creationflags=NO_WINDOW)
        return p.returncode, p.stdout
    except (OSError, subprocess.SubprocessError):
        return -1, ""


def version_tuple(text: str | None) -> tuple[int, ...]:
    return tuple(int(n) for n in re.findall(r"\d+", text or "")[:3])


def norm_name(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


@dataclass
class PythonInfo:
    path: str
    version: tuple = ()
    is_venv: bool = False
    packages: dict | None = None      # None = pip missing
    torch: dict | None = None

    @property
    def is_comfy(self) -> bool:
        return "comfy" in self.path.lower()

    @property
    def usable_for_vyru(self) -> bool:
        return not self.is_comfy and self.version[:2] >= MIN_PYTHON


@dataclass
class Report:
    pythons: list[PythonInfo] = field(default_factory=list)
    chosen: PythonInfo | None = None
    main: list[tuple] = field(default_factory=list)     # (package, need, have, status)
    audio: list[tuple] = field(default_factory=list)
    ffmpeg: str | None = None
    driver: str | None = None
    envs: list = field(default_factory=list)   # Vyru's own environments, if made

    def missing(self, group: str) -> list[str]:
        return [name for name, _, _, status in getattr(self, group) if status != "have"]


def find_pythons(runner=run, extra: tuple = ()) -> list[str]:
    paths: list[str] = []
    code, out = runner(["py", "-0p"])
    if code == 0:
        for line in out.splitlines():
            m = re.search(r"([A-Za-z]:\\.*?pythonw?\.exe)\s*$", line.strip(), re.I)
            if m:
                paths.append(m.group(1))
    code, out = runner(["where", "python"] if sys.platform == "win32" else ["which", "-a", "python3"])
    if code == 0:
        paths += [ln.strip() for ln in out.splitlines() if ln.strip()]
    paths += list(extra)
    seen, unique = set(), []
    for p in paths:
        key = p.lower()
        if key in seen or "windowsapps" in key:  # the Microsoft Store stub isn't a real Python
            continue
        seen.add(key)
        unique.append(p)
    return unique


def probe(path: str, runner=run) -> PythonInfo | None:
    code, out = runner([path, "-c", _PROBE])
    if code != 0:
        return None
    try:
        data = json.loads(out.strip().splitlines()[-1])
    except (json.JSONDecodeError, IndexError):
        return None
    info = PythonInfo(path, tuple(data["v"]), bool(data["venv"]))
    code, out = runner([path, "-m", "pip", "list", "--format=json", "--disable-pip-version-check"])
    if code == 0:
        try:
            info.packages = {norm_name(p["name"]): p["version"] for p in json.loads(out)}
        except (json.JSONDecodeError, KeyError, TypeError):
            info.packages = None
    if info.packages and "torch" in info.packages:
        code, out = runner([path, "-c", _TORCH], )
        if code == 0:
            try:
                info.torch = json.loads(out.strip().splitlines()[-1])
            except (json.JSONDecodeError, IndexError):
                pass
    return info


def compare(have: dict | None, needs: dict) -> list[tuple]:
    rows = []
    have = have or {}
    for name, minimum in needs.items():
        found = have.get(name)
        if found is None:
            for alt in ALTERNATIVES.get(name, ()):
                if alt in have:
                    found = have[alt]
                    break
        if found is None:
            rows.append((name, minimum, None, "missing"))
        elif version_tuple(found) < version_tuple(minimum):
            rows.append((name, minimum, found, "too old"))
        else:
            rows.append((name, minimum, found, "have"))
    return rows


def choose(pythons: list[PythonInfo]) -> PythonInfo | None:
    """The best Python for Vyru: not ComfyUI's, 3.12 or newer, tested versions first, a real install
    rather than another program's environment (so its packages can be shared), most packages."""
    usable = [p for p in pythons if p.usable_for_vyru]
    if not usable:
        return None

    def score(p: PythonInfo):
        tested = p.version[:2] <= NEWEST_TESTED
        have = sum(s == "have" for *_, s in compare(p.packages, {**NEEDS_MAIN, **NEEDS_AUDIO}))
        return (tested, not p.is_venv, p.packages is not None, have, p.version)
    return max(usable, key=score)


def check(runner=run, extra_pythons: tuple = (), env_python: str | None = None,
          audio_python: str | None = None) -> Report:
    """env_python / audio_python: Vyru's own environments, once made. Their packages are what Vyru
    actually uses, so once they exist they are what's compared (not the Python they were made from)."""
    import os
    report = Report()
    for path in find_pythons(runner, extra_pythons):
        info = probe(path, runner)
        if info:
            report.pythons.append(info)
    report.chosen = choose(report.pythons)
    pk = report.chosen.packages if report.chosen else None
    main_env = probe(env_python, runner) if env_python and os.path.exists(env_python) else None
    audio_env = probe(audio_python, runner) if audio_python and os.path.exists(audio_python) else None
    report.envs = [e for e in (main_env, audio_env) if e]
    report.main = compare(main_env.packages if main_env else pk, NEEDS_MAIN)
    audio_from = audio_env or report.chosen
    report.audio = compare(audio_from.packages if audio_from else None, NEEDS_AUDIO)
    if audio_from and audio_from.torch and not audio_from.torch.get("cuda"):
        report.audio = [(n, m, h, "no CUDA" if n == "torch" else s) for n, m, h, s in report.audio]
    code, out = runner(["ffmpeg", "-version"])
    if code == 0 and out:
        report.ffmpeg = (re.search(r"ffmpeg version (\S+)", out) or [None, "found"])[1]
    code, out = runner(["nvidia-smi", "--query-gpu=driver_version", "--format=csv,noheader"])
    if code == 0 and out.strip():
        report.driver = out.strip().splitlines()[0]
    return report


def plain(report: Report) -> str:
    lines = ["What this PC already has", ""]
    lines.append("Pythons found:")
    if not report.pythons:
        lines.append("  none — Vyru's private Python (item 1) is needed")
    for p in report.pythons:
        tag = " (ComfyUI's own — never changed)" if p.is_comfy else (" ← Vyru would use this" if p is report.chosen else "")
        pip = "" if p.packages is not None else ", no pip"
        lines.append(f"  {'.'.join(map(str, p.version))} at {p.path}{pip}{tag}")
    for e in report.envs:
        lines.append(f"  {'.'.join(map(str, e.version))} at {e.path} (Vyru's own environment)")
    for title, rows in (("Core packages (item 3):", report.main), ("Audio environment (item 5):", report.audio)):
        lines += ["", title]
        for name, need, have, status in rows:
            lines.append(f"  {status:<8} {name} (needs {need}+{', has ' + have if have else ''})")
    lines += ["", f"ffmpeg (item 4): {report.ffmpeg or 'not found'}", f"NVIDIA driver: {report.driver or 'not found'}"]
    still = report.missing("main") + report.missing("audio")
    lines += ["", "Still to download: " + (", ".join(still) if still else "nothing from items 3 and 5")]
    return "\n".join(lines) + "\n"


def main() -> int:
    print(plain(check()))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
