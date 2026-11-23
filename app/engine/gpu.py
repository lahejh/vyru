"""GPU monitor and scheduler: one card, one holder at a time.

Holders: Gemma (Ollama), ComfyUI, Blender, and Vyru's own helpers (audio
models, measuring tools). Before anyone draws, the others are freed and that
is confirmed — the handover proven in Manhwa Studio 1.0.
"""
from __future__ import annotations

import shutil
import subprocess
import threading
import time
from dataclasses import dataclass

from ..clients.http import ServiceDown, ServiceError
from .games import Foreground, GpuProcess, parse_pmon, parse_process_table, windows_foreground

HOLDERS = ("gemma", "comfyui", "blender", "audio", "checks", "training")


@dataclass
class GpuReading:
    name: str = ""
    temp_c: float | None = None
    total_mb: int = 0
    used_mb: int = 0
    util_pct: int | None = None

    @property
    def free_mb(self) -> int:
        return max(self.total_mb - self.used_mb, 0)

    @property
    def profile(self) -> str:
        if self.total_mb >= 15000:
            return "16gb"
        if self.total_mb >= 11000:
            return "12gb"
        return "small" if self.total_mb else "unknown"


def _run_smi(args: list[str]) -> str:
    exe = shutil.which("nvidia-smi")
    if not exe:
        raise FileNotFoundError("nvidia-smi")
    flags = 0x08000000 if hasattr(subprocess, "CREATE_NO_WINDOW") else 0  # no black window on Windows
    return subprocess.run([exe, *args], capture_output=True, text=True, timeout=15, creationflags=flags).stdout


class GpuMonitor:
    """Reads the card through nvidia-smi (comes with the NVIDIA driver). The runner
    is swappable so tests use a stand-in."""

    def __init__(self, runner=_run_smi, foreground=None):
        self.runner = runner
        self.last: GpuReading | None = None   # the latest reading (the card's overall use)
        # the program in front (Windows); stand-ins answer for it in tests
        self._foreground = foreground or getattr(runner, "foreground_window", None) or windows_foreground

    def foreground(self) -> Foreground | None:
        return self._foreground()

    def usage(self) -> dict[int, int]:
        """How hard each program draws on the card right now (sm %), from nvidia-smi pmon."""
        try:
            return parse_pmon(self.runner(["pmon", "-c", "1", "-s", "u"]))
        except (OSError, subprocess.SubprocessError):
            return {}

    def read(self) -> GpuReading:
        try:
            out = self.runner(["--query-gpu=name,temperature.gpu,memory.total,memory.used,utilization.gpu",
                               "--format=csv,noheader,nounits"])
        except (OSError, subprocess.SubprocessError):
            return GpuReading()
        line = (out.strip().splitlines() or [""])[0]
        parts = [p.strip() for p in line.split(",")]
        if len(parts) < 5:
            return GpuReading()

        def num(s):
            try:
                return float(s)
            except ValueError:
                return None
        self.last = GpuReading(name=parts[0], temp_c=num(parts[1]), total_mb=int(num(parts[2]) or 0),
                               used_mb=int(num(parts[3]) or 0), util_pct=int(num(parts[4]) or 0))
        return self.last

    def processes(self) -> list[GpuProcess]:
        try:
            return parse_process_table(self.runner([]))
        except (OSError, subprocess.SubprocessError):
            return []


class DoesNotFit(RuntimeError):
    def __init__(self, need_mb: int, free_mb: int):
        super().__init__(f"needs about {need_mb} MB of card memory, {free_mb} MB free")
        self.need_mb, self.free_mb = need_mb, free_mb


class HandoverFailed(RuntimeError):
    def __init__(self, message: str, plain: str = ""):
        super().__init__(message)
        self.plain = plain or message


class GpuScheduler:
    def __init__(self, monitor: GpuMonitor, ollama=None, comfy=None, log=None, events=None,
                 confirm_timeout: float = 30):
        self.monitor, self.ollama, self.comfy = monitor, ollama, comfy
        self.log, self.events = log, events
        self.confirm_timeout = confirm_timeout
        self.holder: str | None = None
        self._lock = threading.RLock()
        self.handovers: list[tuple[str | None, str | None]] = []  # for tests and the log

    # -- freeing each kind of holder
    def _free_ollama(self) -> None:
        if not self.ollama:
            return
        try:
            if not self.ollama.unload_all(confirm_timeout=self.confirm_timeout):
                raise HandoverFailed("Ollama still has a model loaded")
        except ServiceDown:
            pass  # not running means nothing is loaded

    def _free_comfy(self, confirm: bool = False) -> None:
        """Ask ComfyUI to free its models. With confirm (before Gemma loads), a ComfyUI that doesn't
        answer while the card is still mostly full is waited for, so Gemma never loads on top of it."""
        if not self.comfy:
            return
        deadline = time.monotonic() + (self.confirm_timeout * 3 if confirm else 0)
        while True:
            try:
                self.comfy.free()
                return
            except ServiceError:
                return
            except ServiceDown:
                reading = self.monitor.read()
                full = reading.total_mb and reading.used_mb > reading.total_mb * 0.5
                if not confirm or not full:
                    return  # not running, or nothing big left on the card
                if time.monotonic() > deadline:
                    raise HandoverFailed("ComfyUI not answering and still holding the card",
                                         "ComfyUI stopped answering while it still holds the card, so Gemma "
                                         "can't start. Close and reopen Comfy Desktop, then press Retry.")
                if self.log:
                    self.log.write("waiting_for_comfy", used_mb=reading.used_mb)
                time.sleep(3)

    def acquire(self, holder: str, need_mb: int = 0) -> None:
        """Hand the card to holder: free everyone else first, then check the job fits."""
        if holder not in HOLDERS:
            raise ValueError(holder)
        with self._lock:
            previous = self.holder
            if holder != "gemma":
                self._free_ollama()   # ComfyUI, Blender and helpers: Gemma out first, confirmed
            if holder != "comfyui":
                self._free_comfy(confirm=holder == "gemma")   # Gemma, Blender and helpers: ComfyUI frees its models
            # Blender and Vyru's helpers run as separate processes that exit after each job
            self.holder = holder
            self.handovers.append((previous, holder))
            if self.log:
                self.log.write("gpu_handover", previous=previous or "none", holder=holder)
            self._publish()
            if need_mb:
                reading = self.monitor.read()
                if reading.total_mb and reading.free_mb < need_mb:
                    raise DoesNotFit(need_mb, reading.free_mb)

    def release_all(self) -> None:
        """Queue empty, paused for a game, or stopping: free everything."""
        with self._lock:
            self._free_ollama()
            self._free_comfy()
            previous, self.holder = self.holder, None
            if previous:
                self.handovers.append((previous, None))
                if self.log:
                    self.log.write("gpu_released", previous=previous)
            self._publish()

    def _publish(self) -> None:
        if self.events:
            self.events.publish("gpu_holder", {"holder": self.holder})


def wait_until(predicate, timeout: float, poll: float = 0.2) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(poll)
    return predicate()
