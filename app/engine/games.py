"""Pause for games.

Vyru reads the process list from nvidia-smi. A process counts as a game if
its path is inside a known game folder (Steam, Epic, GOG, Riot, Xbox, EA,
Ubisoft, Battle.net) or its name is on your own game list. Vyru's own helpers
and the programs it drives are never counted.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

GAME_FOLDERS = [
    r"\steamapps\common", r"\epic games", r"\gog galaxy\games", r"\gog games", r"\riot games",
    r"\xboxgames", r"\ea games", r"\electronic arts", r"\ubisoft game launcher\games",
    r"\battle.net", r"\blizzard", r"\rockstar games", r"\program files\windowsapps",
]

NEVER_GAMES = {
    "ollama.exe", "ollama_llama_server.exe", "ollama app.exe", "python.exe", "pythonw.exe",
    "comfyui.exe", "comfy desktop.exe", "blender.exe", "sketchup.exe", "explorer.exe", "dwm.exe",
    "msedge.exe", "msedgewebview2.exe", "chrome.exe", "firefox.exe", "searchhost.exe",
    "textinputhost.exe", "shellexperiencehost.exe", "startmenuexperiencehost.exe",
    "nvidia overlay.exe", "nvcontainer.exe", "docker desktop.exe", "com.docker.backend.exe",
    "vmmem", "vmmemwsl", "claude.exe", "discord.exe",
}


@dataclass(frozen=True)
class GpuProcess:
    pid: int
    kind: str      # C, G or C+G
    path: str
    memory_mb: int | None = None

    @property
    def name(self) -> str:
        return re.split(r"[\\/]", self.path)[-1].lower()


_ROW = re.compile(r"^\|\s+(\d+)\s+(\S+)\s+(\S+)\s+(\d+)\s+(C\+G|C|G)\s+(.+?)\s+(\d+MiB|N/A)\s+\|\s*$")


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


class GameWatch:
    def __init__(self, extra_games: list[str] | None = None, own_pids: set[int] | None = None):
        self.extra = {g.lower() for g in (extra_games or [])}
        self.own_pids = own_pids or set()

    def is_game(self, p: GpuProcess) -> bool:
        if p.pid in self.own_pids or p.name in NEVER_GAMES:
            return False
        if p.name in self.extra:
            return True
        path = p.path.lower().replace("/", "\\")
        return any(folder in path for folder in GAME_FOLDERS)

    def games(self, procs: list[GpuProcess]) -> list[GpuProcess]:
        return [p for p in procs if self.is_game(p)]
