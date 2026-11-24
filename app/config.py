"""Settings with safe defaults. Stored as JSON in data/settings.json.

Every setting has a default, a type and a plain description; the
description also feeds the generated settings page in docs/.
"""
from __future__ import annotations

import json
import os
import tempfile
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class Setting:
    key: str
    default: Any
    help: str
    choices: tuple = ()
    minimum: float | None = None
    maximum: float | None = None

    @property
    def label(self) -> str:
        return LABELS.get(self.key, self.key.replace("_", " ").capitalize())


LABELS = {
    "ollama_url": "Gemma's address (Ollama)", "comfy_url": "Picture and video maker's address (ComfyUI)", "comfy_output_dir": "Picture maker's output folder",
    "comfy_models_dir": "Picture maker's models folder", "blender_exe": "Blender program", "sketchup_port": "SketchUp add-on port",
    "guide_model": "Model that guides you", "port": "Vyru page port", "temp_pause_c": "Pause at (°C)",
    "temp_resume_c": "Carry on under (°C)", "temp_sustain_s": "Hot for (seconds)", "game_resume": "After a game",
    "game_list": "My games", "not_games": "Not games", "seen_games": "Games Vyru has seen", "game_pause": "Pause for games", "overnight_start": "Overnight from", "overnight_end": "Overnight until",
    "stall_seconds": "Stuck after (seconds)", "question_level": "Questions before starting",
    "max_redraws": "Automatic redraws", "check_device": "Quality checks run on", "look_picks": "Look-test picks",
    "low_space_gb": "Low-space warning (GB)", "budget_total_gb": "Total budget (GB)",
    "backups": "Backups", "backup_limit_gb": "Backup size limit (GB)", "backup_folder": "Backup folder",
    "budget_project_gb": "Budget per project (GB)", "update_check": "Update check", "internet_allowed": "Internet use",
    "mode": "Mode", "theme": "Theme", "text_size": "Text size", "aitoolkit_dir": "AI Toolkit folder",
    "aitoolkit_python": "AI Toolkit's Python", "storyboard_previews": "Storyboard previews",
    "video_redraws": "Automatic video remakes", "video_quality": "Video quality", "smoothing_model": "Smoother video",
    "audio_python": "Voices and sounds: Python", "comfy_exe": "ComfyUI program", "carry_on_sound": "Sound of carried-on parts", "video_model": "Usual video model", "voice_language": "Voice language", "music_duck_db": "Music under voices (dB)",
}


SETTINGS: list[Setting] = [
    # connections (this PC only)
    Setting("ollama_url", "http://127.0.0.1:11434", "Where Gemma (through Ollama) answers on this PC."),
    Setting("comfy_url", "http://127.0.0.1:8188", "Where the part of Vyru that makes pictures and videos (Comfy Desktop) answers on this PC."),
    Setting("comfy_output_dir", "", "ComfyUI's output folder; Vyru deletes ComfyUI's own copies after saving."),
    Setting("comfy_models_dir", "", "ComfyUI's models folder, used to check and install models."),
    Setting("comfy_exe", "", "ComfyUI's program or its shortcut, when Vyru can't find it to start it by itself."),
    Setting("blender_exe", "", "Path to blender.exe, run in the background without its window."),
    Setting("sketchup_port", 8791, "Port the Vyru add-on inside SketchUp listens on (this PC only).", minimum=1024, maximum=65535),
    Setting("guide_model", "", "Local model that guides you. Empty means the Gemma model Ollama has."),
    Setting("port", 8790, "Port of Vyru's page on this PC.", minimum=1024, maximum=65535),
    # engine room
    Setting("temp_pause_c", 85, "Pause at the next safe point if the graphics card stays this hot (°C) for the time below.", minimum=60, maximum=89),
    Setting("temp_resume_c", 75, "Carry on once the graphics card is back under this temperature (°C).", minimum=50, maximum=85),
    Setting("temp_sustain_s", 60, "How long (seconds) the graphics card must stay hot before Vyru pauses; shorter spikes are ignored.", minimum=10, maximum=600),
    Setting("game_pause", "auto", "Automatic: when a game starts, Vyru stops at the next safe point and frees the graphics "
            "card. Off: only Pause everything pauses (a game and a big job may then fight over the card's memory).",
            choices=("auto", "off")),
    Setting("game_resume", "auto", "After a game closes: carry on by itself, or ask first.", choices=("auto", "ask")),
    Setting("game_list", [], "Extra program names you count as games (for example mygame.exe)."),
    Setting("not_games", [], "Program names that never count as games, even when Vyru sees them played."),
    Setting("seen_games", [], "Programs Vyru saw being played (in front and drawing hard); they count as games."),
    Setting("overnight_start", "01:00", "Start of the window for heavy jobs you queue for the night."),
    Setting("overnight_end", "07:00", "End of the overnight window; Vyru stops there and writes a morning summary."),
    Setting("stall_seconds", 300, "A step that shows no progress for this long counts as stuck.", minimum=30, maximum=7200),
    # guide
    Setting("question_level", "normal", "How many questions Gemma asks before starting.", choices=("fewer", "normal", "more")),
    Setting("max_redraws", 3, "Automatic redraws of a picture that fails the checks, before it waits for you.", minimum=0, maximum=10),
    Setting("look_picks", {}, "The model you picked in a look test, per kind of picture (for example the realistic "
            "look test); Vyru then uses it for that kind of picture until you change it."),
    Setting("check_device", "cpu", "Where the quality checks run: the processor keeps the graphics card free for making "
            "pictures between redraws; the graphics card is faster but shares its memory with them.", choices=("cpu", "gpu")),
    # video and audio
    Setting("video_model", "h3", "Your usual video model: MiniMax H3 (with its own sound) or Wan 2.2 (sharper, no sound "
            "of its own). Each video keeps the model it was started with.", choices=("h3", "wan22")),
    Setting("carry_on_sound", "original", "What a carried-on part sounds like: your video's own background sound "
            "(speech left out), the video model's own sound, or silence.", choices=("original", "model", "none")),
    Setting("video_redraws", 1, "Times a clip is made again when its faces drift from the reference (video is slow on this graphics card).", minimum=0, maximum=3),
    Setting("video_quality", "normal", "Video size: draft (fast), normal or high (slow on this graphics card).", choices=("draft", "normal", "high")),
    Setting("smoothing_model", "", "Adds in-between frames for smoother video (get it under Models)."),
    Setting("audio_python", "", "Python of Vyru's audio environment (python\\audio); empty means the usual place."),
    Setting("voice_language", "en", "Language voices speak when a voice has none of its own."),
    Setting("music_duck_db", -14, "How far music dips under voices in a video (dB).", minimum=-40, maximum=0),
    Setting("starter_removed", [], "Starter materials you deleted for good; they are not added again."),
    # storage
    Setting("low_space_gb", 50, "Warn when free space on the drive drops below this (GB).", minimum=1, maximum=2000),
    Setting("budget_total_gb", 0, "Storage budget for all of Vyru in GB (0 = no limit).", minimum=0),
    Setting("budget_project_gb", 0, "Storage budget per project in GB (0 = no limit).", minimum=0),
    # backups of what can't be made again (see app/backup.py)
    Setting("backups", "daily", "Back up your projects, library and settings once a day, on this PC.", choices=("daily", "off")),
    Setting("backup_limit_gb", 20, "The most space backups may use (GB); the oldest go first, the newest always stays.",
            minimum=1, maximum=2000),
    Setting("backup_folder", "", "Where backups go. Empty: a second fixed drive with room, else C:\\Vyru\\backups\\store."),
    # updates and internet
    Setting("update_check", "weekly", "How often Vyru looks for updates and useful new models.", choices=("off", "daily", "weekly", "monthly")),
    Setting("internet_allowed", True, "Allow approved downloads and the update check. Off means Vyru never goes online."),
    # interface
    Setting("mode", "simple", "Simple mode (template forms) or advanced mode (every setting).", choices=("simple", "advanced")),
    Setting("theme", "dark", "Colour theme.", choices=("dark", "light")),
    Setting("text_size", "normal", "How big the words on Vyru's page are.", choices=("normal", "large", "larger")),
    Setting("aitoolkit_dir", "", "AI Toolkit's folder on this PC (found by itself when empty)."),
    Setting("aitoolkit_python", "", "AI Toolkit's own Python (found by itself when empty)."),
    Setting("storyboard_previews", True, "Rough sketches before full renders (can be switched off per project)."),
]

_BY_KEY = {s.key: s for s in SETTINGS}


class SettingsError(ValueError):
    pass


class Settings:
    def __init__(self, path: Path | None):
        self.path = Path(path) if path else None
        self._lock = threading.Lock()
        self._values: dict[str, Any] = {}
        if self.path and self.path.exists():
            try:
                self._values = json.loads(self.path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                # a damaged file falls back to defaults; the old one is kept aside
                self.path.replace(self.path.with_suffix(".damaged.json"))
                self._values = {}

    def get(self, key: str) -> Any:
        if key not in _BY_KEY:
            raise KeyError(key)
        return self._values.get(key, _BY_KEY[key].default)

    __getitem__ = get

    def all(self) -> dict[str, Any]:
        return {s.key: self.get(s.key) for s in SETTINGS}

    def set(self, key: str, value: Any) -> None:
        self.update({key: value})

    def update(self, changes: dict[str, Any]) -> None:
        with self._lock:
            new = dict(self._values)
            for key, value in changes.items():
                new[key] = self._check(key, value)
            merged = {s.key: new.get(s.key, s.default) for s in SETTINGS}
            if merged["temp_resume_c"] >= merged["temp_pause_c"]:
                raise SettingsError("The resume temperature must be lower than the pause temperature.")
            self._values = new
            self._save()

    def _check(self, key: str, value: Any) -> Any:
        if key not in _BY_KEY:
            raise SettingsError(f"Unknown setting: {key}")
        s = _BY_KEY[key]
        d = s.default
        if isinstance(d, bool):
            if not isinstance(value, bool):
                raise SettingsError(f"{key} must be on or off.")
        elif isinstance(d, int):
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                raise SettingsError(f"{key} must be a number.")
            value = int(value)
        elif isinstance(d, list):
            if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
                raise SettingsError(f"{key} must be a list of names.")
        elif isinstance(d, str):
            if not isinstance(value, str):
                raise SettingsError(f"{key} must be text.")
            if key in ("overnight_start", "overnight_end"):
                from .engine.window import parse_hhmm
                try:
                    parse_hhmm(value)
                except ValueError as e:
                    raise SettingsError(str(e)) from None
        if s.choices and value not in s.choices:
            raise SettingsError(f"{key} must be one of: {', '.join(s.choices)}.")
        if s.minimum is not None and value < s.minimum:
            raise SettingsError(f"{key} must be at least {s.minimum}.")
        if s.maximum is not None and value > s.maximum:
            raise SettingsError(f"{key} must be at most {s.maximum}.")
        return value

    def _save(self) -> None:
        if not self.path:
            return
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=self.path.parent, prefix=".settings-")
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(self._values, f, indent=2, ensure_ascii=False)
        os.replace(tmp, self.path)
