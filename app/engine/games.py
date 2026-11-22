"""Pause for games.

Vyru reads the process list from nvidia-smi. A process counts as a game if
its path is inside a known game folder (Steam, Epic, GOG, Riot, Xbox, EA,
Ubisoft, Blizzard, Rockstar) or its name is on your own game list. Vyru's own
helpers, the programs it drives and the game launchers themselves (Steam,
Battle.net, Epic, Riot Client, EA app, Ubisoft Connect, ...) are never counted:
a launcher left open in the tray must not keep Vyru paused.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

GAME_FOLDERS = [
    r"\steamapps\common", r"\epic games", r"\gog galaxy\games", r"\gog games", r"\riot games",
    r"\xboxgames", r"\ea games", r"\electronic arts", r"\ubisoft game launcher\games",
    r"\blizzard", r"\rockstar games",
]
# the launchers live next to their games; they stay open in the tray after the game closes
LAUNCHER_FOLDERS = [
    r"\battle.net", r"\epic games\launcher", r"\epic online services", r"\riot games\riot client",
    r"\electronic arts\ea desktop", r"\rockstar games\launcher", r"\rockstar games\social club",
    r"\ubisoft game launcher\upc", r"\gog galaxy\galaxyclient",
]
LAUNCHERS = {
    "steam.exe", "steamwebhelper.exe", "steamservice.exe", "battle.net.exe", "battle.net helper.exe",
    "epicgameslauncher.exe", "epicwebhelper.exe", "galaxyclient.exe", "galaxyclient helper.exe",
    "riotclientservices.exe", "riotclientux.exe", "riotclientuxrender.exe", "eadesktop.exe",
    "eabackgroundservice.exe", "origin.exe", "originwebhelperservice.exe", "upc.exe", "ubisoftconnect.exe",
    "uplaywebcore.exe", "rockstarservice.exe", "socialclubhelper.exe", "xboxpcapp.exe", "gamebar.exe",
    "gamebarftserver.exe",
}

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
    """Your own choices come first: a program you marked as a game always counts, one you marked as not a
    game never does. Then Vyru's rules: its own helpers and the launchers never count, a program inside a
    game folder does."""
    def __init__(self, extra_games: list[str] | None = None, own_pids: set[int] | None = None,
                 not_games: list[str] | None = None):
        self.extra = {g.lower() for g in (extra_games or [])}
        self.not_games = {g.lower() for g in (not_games or [])}
        self.own_pids = own_pids or set()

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
        path = p.path.lower().replace("/", "\\")
        if p.name in LAUNCHERS or any(folder in path for folder in LAUNCHER_FOLDERS):
            return False, "a game launcher (it stays open after the game closes)"
        if any(folder in path for folder in GAME_FOLDERS):
            return True, "it is in a game folder"
        return False, "not in a game folder"

    def is_game(self, p: GpuProcess) -> bool:
        return self.verdict(p)[0]

    def games(self, procs: list[GpuProcess]) -> list[GpuProcess]:
        return [p for p in procs if self.is_game(p)]
