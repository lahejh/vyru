"""Blender and AI Toolkit, run as background processes with no windows.

Blender: `blender -b --factory-startup -P <script> -- <job.json>`; the script
writes its result to the JSON path given in the job.
AI Toolkit (on HBL): runs its trainer with a config file, hidden; Vyru reads
the step counter from its output to show progress, and closes it when done.
"""
from __future__ import annotations

import json
import re
import subprocess
import sys
import tempfile
import threading
from pathlib import Path

NO_WINDOW = 0x08000000 if sys.platform == "win32" else 0  # CREATE_NO_WINDOW


class BackgroundError(RuntimeError):
    pass


class BlenderClient:
    service = "Blender"

    def __init__(self, exe: str | list[str]):
        self.cmd = [exe] if isinstance(exe, str) else list(exe)  # a list lets tests run a stand-in script

    def run(self, script: Path, job: dict, timeout: float = 3600, factory: bool = True) -> dict:
        with tempfile.TemporaryDirectory(prefix="vyru-blender-") as tmp:
            job_file, result_file = Path(tmp) / "job.json", Path(tmp) / "result.json"
            job_file.write_text(json.dumps({**job, "result_file": str(result_file)}), encoding="utf-8")
            # factory settings keep the user's own Blender setup out of builds; add-ons (MPFB) need the user's settings
            proc = subprocess.run([*self.cmd, "-b", *(["--factory-startup"] if factory else []), "-P", str(script), "--", str(job_file)],
                                  capture_output=True, text=True, timeout=timeout, creationflags=NO_WINDOW)
            if not result_file.exists():
                raise BackgroundError(f"Blender stopped without a result (exit {proc.returncode})")
            return json.loads(result_file.read_text(encoding="utf-8"))


_STEP = re.compile(r"(\d+)\s*/\s*(\d+)")


class TrainerRun:
    """One hidden AI Toolkit run. progress is 0..1; stop() ends it cleanly."""

    def __init__(self, cmd: list[str], cwd: str | None = None):
        self.proc = subprocess.Popen(cmd, cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                                     creationflags=NO_WINDOW, bufsize=1)
        self.progress = 0.0
        self.lines: list[str] = []
        self._reader = threading.Thread(target=self._read, daemon=True)
        self._reader.start()

    def _read(self) -> None:
        for line in self.proc.stdout:
            self.lines.append(line.rstrip())
            del self.lines[:-200]
            m = _STEP.search(line)
            if m and int(m.group(2)) > 0:
                self.progress = min(int(m.group(1)) / int(m.group(2)), 1.0)

    def wait(self, timeout: float | None = None) -> int:
        code = self.proc.wait(timeout)
        self._reader.join(5)
        return code

    def stop(self) -> None:
        if self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(10)
            except subprocess.TimeoutExpired:
                self.proc.kill()


def ai_toolkit_command(python_exe: str, toolkit_dir: str, config_file: str) -> list[str]:
    """AI Toolkit's own trainer, started without its web page."""
    return [python_exe, str(Path(toolkit_dir) / "run.py"), str(config_file)]
