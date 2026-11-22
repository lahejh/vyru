"""Pause for games.

Vyru reads the programs on the graphics card from nvidia-smi. A program counts as a game when Vyru sees it
being played: it is the program in front, full screen (or borderless full screen) and drawing hard on the
card, or in front in a window and drawing very hard. That is seen twice in a row before it counts, and from
then on the program is remembered as a game, so it keeps Vyru paused while you alt-tab out of it. No list of
game folders or launchers: a launcher left open in the tray is neither in front nor drawing, so it never
counts. Your own choices come first (marked as a game / not a game), and Vyru's own helpers and the normal
Windows programs it knows never count.
"""
from __future__ import annotations

import re
import sys
from dataclasses import dataclass

NEVER_GAMES = {
    "ollama.exe", "ollama_llama_server.exe", "ollama app.exe", "python.exe", "pythonw.exe",
    "comfyui.exe", "comfy desktop.exe", "blender.exe", "sketchup.exe", "explorer.exe", "dwm.exe",
    "msedge.exe", "msedgewebview2.exe", "chrome.exe", "firefox.exe", "searchhost.exe",
    "textinputhost.exe", "shellexperiencehost.exe", "startmenuexperiencehost.exe",
    "nvidia overlay.exe", "nvcontainer.exe", "docker desktop.exe", "com.docker.backend.exe",
    "vmmem", "vmmemwsl", "claude.exe", "discord.exe",
}
FULL_SCREEN_SM = 25   # % of the card's drawing units used by the program in front, full screen
WINDOWED_SM = 60      # … and in a window (a game played windowed draws as hard as a full-screen one)
SEEN_TIMES = 2        # readings in a row before a program counts (a loading screen blip doesn't)


@dataclass(frozen=True)
class GpuProcess:
    pid: int
    kind: str      # C, G or C+G
    path: str
    memory_mb: int | None = None

    @property
    def name(self) -> str:
        return re.split(r"[\\/]", self.path)[-1].lower()


@dataclass(frozen=True)
class Foreground:
    pid: int
    full_screen: bool


_ROW = re.compile(r"^\|\s+(\d+)\s+(\S+)\s+(\S+)\s+(\d+)\s+(C\+G|C|G)\s+(.+?)\s+(\d+MiB|N/A)\s+\|\s*$")
_PMON = re.compile(r"^\s*(\d+)\s+(\d+)\s+(C\+G|C|G|-)\s+(\d+|-)\s")


def parse_process_table(text: str) -> list[GpuProcess]:
    """Parse the Processes table at the bottom of plain `nvidia-smi` output."""
    procs = []
    for line in text.splitlines():
        m = _ROW.match(line.rstrip())
        if not m:
            continue
        mem = m.group(7)
        procs.append(GpuProcess(
            pid=int(m.group(4)), kind=m.group(5), path=m.group(6).strip(),
            memory_mb=int(mem[:-3]) if mem.endswith("MiB") else None,
        ))
    return procs


def parse_pmon(text: str) -> dict[int, int]:
    """`nvidia-smi pmon -c 1 -s u`: how much of the card's drawing units (sm %) each program uses."""
    out: dict[int, int] = {}
    for line in text.splitlines():
        if line.lstrip().startswith("#"):
            continue
        m = _PMON.match(line)
        if m and m.group(4) != "-":
            out[int(m.group(2))] = max(out.get(int(m.group(2)), 0), int(m.group(4)))
    return out


def windows_foreground() -> Foreground | None:
    """The program in front and whether its window covers its whole screen (Windows only)."""
    if sys.platform != "win32":
        return None
    try:
        import ctypes
        from ctypes import wintypes
        user32 = ctypes.windll.user32
        try:
            user32.SetProcessDPIAware()   # true pixel sizes, so a full-screen window measures full screen
        except (AttributeError, OSError):
            pass
        hwnd = user32.GetForegroundWindow()
        if not hwnd:
            return None
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        rect = wintypes.RECT()
        user32.GetWindowRect(hwnd, ctypes.byref(rect))

        class MONITORINFO(ctypes.Structure):
            _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", wintypes.RECT), ("rcWork", wintypes.RECT),
                        ("dwFlags", wintypes.DWORD)]
        info = MONITORINFO()
        info.cbSize = ctypes.sizeof(MONITORINFO)
        user32.GetMonitorInfoW(user32.MonitorFromWindow(hwnd, 2), ctypes.byref(info))
        mon = info.rcMonitor
        covers = (rect.left <= mon.left and rect.top <= mon.top and rect.right >= mon.right and rect.bottom >= mon.bottom)
        # Windows' own word: a full-screen Direct3D program (3) or a full-screen program (2) is running
        state = ctypes.c_int(0)
        try:
            ctypes.windll.shell32.SHQueryUserNotificationState(ctypes.byref(state))
        except (AttributeError, OSError):
            pass
        return Foreground(pid=int(pid.value), full_screen=bool(covers or state.value in (2, 3)))
    except Exception:  # noqa: BLE001 - no window information: nothing is spotted
        return None


class GameWatch:
    """Your own choices come first: a program you marked as a game always counts, one you marked as not a
    game never does. Then: Vyru itself and its helpers never count; a program Vyru has seen being played
    counts."""
    def __init__(self, extra_games: list[str] | None = None, own_pids: set[int] | None = None,
                 not_games: list[str] | None = None, seen: list[str] | None = None, remember=None):
        self.extra = {g.lower() for g in (extra_games or [])}
        self.not_games = {g.lower() for g in (not_games or [])}
        self.seen = {g.lower() for g in (seen or [])}
        self.own_pids = own_pids or set()
        self.remember = remember          # remember(name): keeps a program seen being played (settings)
        self._streak: dict[str, int] = {}
        self.last_look: dict = {}

    def verdict(self, p: GpuProcess) -> tuple[bool, str]:
        """Whether the program counts as a game, and why, in plain words."""
        if p.pid in self.own_pids:
            return False, "Vyru itself"
        if p.name in self.not_games:
            return False, "you marked it as not a game"
        if p.name in self.extra:
            return True, "you marked it as a game"
        if p.name in NEVER_GAMES:
            return False, "a program Vyru uses or a normal Windows program"
        if p.name in self.seen:
            return True, "Vyru saw it being played (in front and drawing hard on the card)"
        return False, "not seen being played"

    def is_game(self, p: GpuProcess) -> bool:
        return self.verdict(p)[0]

    def look(self, procs: list[GpuProcess], monitor=None) -> None:
        """Watches the program in front: drawing hard on the card, full screen (or very hard in a window), twice
        in a row, makes it a game from then on."""
        front = monitor.foreground() if monitor is not None and hasattr(monitor, "foreground") else None
        self.last_look = {"front": None}
        if front is None:
            self._streak.clear()
            return
        p = next((p for p in procs if p.pid == front.pid), None)
        if p is None or self.verdict(p)[1] not in ("not seen being played",):
            self._streak.clear()
            self.last_look = {"front": p.name if p else None, "full_screen": front.full_screen}
            return
        need = FULL_SCREEN_SM if front.full_screen else WINDOWED_SM
        util = getattr(getattr(monitor, "last", None), "util_pct", None)
        if util is not None and util < need:   # the whole card isn't that busy: no need to ask each program
            self._streak.clear()
            self.last_look = {"front": p.name, "full_screen": front.full_screen, "card": util, "playing": False}
            return
        sm = (monitor.usage() or {}).get(p.pid, 0)
        hard = sm >= need
        self.last_look = {"front": p.name, "full_screen": front.full_screen, "sm": sm, "playing": hard}
        self._streak = {p.name: self._streak.get(p.name, 0) + 1} if hard else {}
        if self._streak.get(p.name, 0) >= SEEN_TIMES:
            self.seen.add(p.name)
            self._streak.clear()
            if self.remember:
                self.remember(p.name)

    def games(self, procs: list[GpuProcess], monitor=None) -> list[GpuProcess]:
        self.look(procs, monitor)
        return [p for p in procs if self.is_game(p)]
