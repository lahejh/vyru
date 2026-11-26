"""Wires every part together. One VyruApp per running Vyru."""
from __future__ import annotations

import datetime as dt
import os
import secrets
import time
from pathlib import Path

from . import VERSION, docsgen
from .blocks import REGISTRY
from .clients.comfy import ComfyClient
from .clients.http import ServiceDown, ServiceError
from .clients.ollama import OllamaClient
from .config import Settings
from .db import Database
from .engine.games import GameWatch
from .engine.gpu import GpuMonitor, GpuScheduler
from .engine.jobs import JobStore, Runner
from .engine.thermal import TemperatureWatch
from .events import EventBus
from .guide.actions import Action, ActionList
from .guide.gemma import Guide
from .guide.templates import load_templates
from .history import History
from .library import Library
from .logs import TechLog
from .paths import Paths


class VyruApp:
    def __init__(self, root=None, *, smi_runner=None, ollama_url: str | None = None, comfy_url: str | None = None,
                 clock=dt.datetime.now, runner_poll: float = 0.5, confirm_timeout: float = 30):
        self.paths = (root if isinstance(root, Paths) else Paths(root)).ensure()
        self.settings = Settings(self.paths.settings_file)
        self.log = TechLog(self.paths.logs)
        self.events = EventBus()
        self.db = Database(self.paths.database)
        self.ollama = OllamaClient(ollama_url or self.settings.get("ollama_url"))
        self.comfy = ComfyClient(comfy_url or self.settings.get("comfy_url"))
        self.ollama.make_room = self._room_for_gemma
        self.monitor = GpuMonitor(smi_runner) if smi_runner else GpuMonitor()
        self.gpu = GpuScheduler(self.monitor, self.ollama, self.comfy, self.log, self.events, confirm_timeout)
        s = self.settings
        self.thermal = TemperatureWatch(s.get("temp_pause_c"), s.get("temp_resume_c"), s.get("temp_sustain_s"))
        self.games = GameWatch(s.get("game_list"), own_pids={os.getpid()}, not_games=s.get("not_games"),
                               seen=s.get("seen_games"), remember=self._remember_game)
        self.jobs = JobStore(self.db)
        self.blocks = REGISTRY
        self.templates = load_templates(self.paths.templates, self.blocks)
        self.history = History(self.db)
        self.library = Library(self.db, self.paths.library)
        self.library.on_change = self._library_changed
        from .projects import migrate
        migrate(self)   # once: projects are folders, items know their project (23 Nov 2026)
        self.actions = self._build_actions()
        docsgen.generate(self.paths.docs, self.blocks, self.templates, self.actions)
        self.docs = docsgen.DocsIndex(self.paths.docs)
        self._guide_model: str | None = None
        self._comfy_folders: dict | None = None
        self._comfy_nodes: set[str] | None = None
        from .modelcheck import ModelIndex
        self.model_index = ModelIndex(s.get("comfy_models_dir") or None)
        from .checks import Marks, ModelStore
        self.check_models = ModelStore(self.paths.models / "checks", device=s.get("check_device"))
        self.check_marks = Marks(self.paths.data / "check_marks.json")
        from .checks import marks as _marks
        from .checks import measures as _measures
        # a style that isn't one of Vyru's own is placed by what its words mean (only when the text model is there)
        _marks.style_meaning(lambda words: _measures.style_kind_of(words, self.check_models)
                             if self.check_models.has("prompt_text") else "other")
        self.guide = Guide(self.ollama, self.guide_model, self.templates, self.actions, self.docs, self.log, s)
        self.runner = Runner(self, self.jobs, self.blocks, self.gpu, self.monitor, self.thermal, self.games, s,
                             self.log, self.events, clock=clock, poll=runner_poll)
        self.plans: dict = {}
        self.session_token = secrets.token_urlsafe(16)
        self.started = time.time()
        self.log.write("start", version=VERSION)
        try:   # the free starter materials, once they are downloaded (asked for 22 Nov 2026)
            from .materials import import_starter
            added = import_starter(self)
            if added:
                self.log.write("materials_imported", count=len(added))
        except Exception as e:   # never stops Vyru from starting
            self.log.write("materials_import_failed", error=type(e).__name__)

    # ------------------------------------------------------------ helpers used by blocks
    def _library_changed(self, what: str) -> None:
        """One "library" event for a burst of changes (a bulk delete is one event, not 145), naming the kinds."""
        import threading
        lock = self.__dict__.setdefault("_lib_lock", threading.Lock())
        with lock:
            self.__dict__.setdefault("_lib_what", set()).add(what)
            if self.__dict__.get("_lib_timer"):
                return

            def send():
                with lock:
                    self._lib_timer, changes = None, sorted(self._lib_what)
                    self._lib_what = set()
                self.events.publish("library", {"changes": changes})
            self._lib_timer = threading.Timer(0.25, send)
            self._lib_timer.daemon = True
            self._lib_timer.start()

    def _room_for_gemma(self) -> bool:
        """Gemma couldn't load: free ComfyUI's models from the card, unless a job is using ComfyUI right now."""
        try:
            if self.db.one("SELECT id FROM jobs WHERE state='running'"):
                return False
            self.comfy.free()
            time.sleep(2)
            self.log.write("room_for_gemma", freed="comfyui")
            return True
        except Exception:  # noqa: BLE001 - ComfyUI closed or busy: nothing to free
            return False

    def guide_model(self) -> str:
        if self._guide_model is None:
            self._guide_model = self.ollama.pick_guide_model(self.settings.get("guide_model"))
            if not self._guide_model:
                raise ServiceDown("Ollama", self.ollama.base, "no model")
        return self._guide_model

    def output_folder(self, job: dict) -> Path:
        """A job's files go into its project's folder; with no project open, into My stuff."""
        from .library import MY_STUFF
        from .projects import ensure_my_stuff
        pid = job.get("project_id") or ensure_my_stuff(self) or MY_STUFF
        row = self.db.one("SELECT folder FROM projects WHERE id=?", (pid,))
        if row:
            return self.paths.projects / row["folder"] / "results"
        return self.paths.library / "results" / dt.date.today().isoformat()

    def delete_comfy_copy(self, f: dict) -> bool:
        """Delete ComfyUI's own copy of a result once Vyru has saved it (as 1.0 did): output or temp."""
        kind = f.get("type", "output")
        folder = self.settings.get("comfy_output_dir") if kind == "output" else None
        if not folder:
            if self._comfy_folders is None:
                self._comfy_folders = self.comfy.folders()
            folder = self._comfy_folders.get(kind)
        if not folder:
            return False
        path = Path(folder) / f.get("subfolder", "") / f["filename"]
        try:
            if path.resolve().is_relative_to(Path(folder).resolve()) and path.is_file():
                path.unlink()
                return True
        except OSError:
            pass
        return False

    def check(self, path, request) -> dict:
        """Run the quality checks on one picture (measuring models on the processor by default)."""
        from .checks import check_image
        return check_image(path, request, self.check_models, self.check_marks)

    def is_busy(self, words: str, style: str | None = None) -> bool:
        """Do the words ask for a place with other people around? (from their meaning, with the check models)"""
        try:
            from .checks.run import is_busy
            return is_busy(words, self.check_models, self.check_marks.get("count", style))
        except Exception:  # noqa: BLE001 - no measuring model: a plain scene
            return False

    def comfy_nodes(self) -> set[str] | None:
        """ComfyUI's node list, read once per session (None if ComfyUI isn't answering yet)."""
        if self._comfy_nodes is None:
            try:
                self._comfy_nodes = self.comfy.node_types()
            except (ServiceDown, ServiceError):
                return None
        return self._comfy_nodes

    def create_project(self, name: str) -> str:
        pid = secrets.token_hex(6)
        folder = secrets.token_hex(8)  # random folder names: nothing about the story shows on disk
        (self.paths.projects / folder).mkdir(parents=True)
        self.db.execute("INSERT INTO projects(id, name, folder, created) VALUES (?,?,?,?)",
                        (pid, name, folder, time.time()))
        return pid

    def project_folder(self, pid: str) -> Path | None:
        row = self.db.one("SELECT folder FROM projects WHERE id=?", (pid,)) if pid else None
        return self.paths.projects / row["folder"] if row else None

    def story(self, pid: str):
        """The story of a project (premise, cast, memory, chapters, storyboards)."""
        from .story.store import StoryStore
        folder = self.project_folder(pid)
        if folder is None:
            raise KeyError(pid)
        return StoryStore(folder / "story")

    def _remember_game(self, name: str) -> None:
        """A program Vyru saw being played counts as a game from then on (you can mark it otherwise)."""
        seen = [g for g in self.settings.get("seen_games") if g.lower() != name]
        self.settings.set("seen_games", seen + [name])
        self.log.write("game_spotted", name=name)

    def apply_settings(self) -> None:
        s = self.settings
        self.thermal.configure(s.get("temp_pause_c"), s.get("temp_resume_c"), s.get("temp_sustain_s"))
        self.games.extra = {g.lower() for g in s.get("game_list")}
        self.games.not_games = {g.lower() for g in s.get("not_games")}
        self.games.seen = {g.lower() for g in s.get("seen_games")}
        self.runner.watchdog.stall_seconds = s.get("stall_seconds")
        from .modelcheck import ModelIndex
        self.model_index = ModelIndex(s.get("comfy_models_dir") or None)
        self._comfy_nodes = None
        self.check_models.release()
        self.check_models.device = s.get("check_device")

    def services(self) -> dict:
        def up(client):
            try:
                client.ping()
                return True
            except (ServiceDown, ServiceError):
                return False
        return {"ollama": up(self.ollama), "comfyui": up(self.comfy)}

    def status(self) -> dict:
        from .cardinfo import card
        c = card(self)   # kept a few seconds: a busy card made nvidia-smi slow and pages waited on it
        r = self.monitor.last or self.monitor.read()
        counts = {}
        for row in self.db.query("SELECT state, COUNT(*) n FROM jobs GROUP BY state"):
            counts[row["state"]] = row["n"]
        return {"version": VERSION, "gpu": {"name": r.name, "temp_c": r.temp_c, "used_mb": r.used_mb,
                                            "total_mb": r.total_mb, "profile": r.profile, "holder": self.gpu.holder},
                "card": c,
                "paused": sorted(self.runner.pause_reasons), "jobs": counts, "thermal": self.thermal.summary(),
                "mode": self.settings.get("mode"), "theme": self.settings.get("theme"),
                "overnight": [self.settings.get("overnight_start"), self.settings.get("overnight_end")],
                "game_pause": self.settings.get("game_pause"), "game_resume": self.settings.get("game_resume"),
                "games": list(getattr(self.runner, "game_names", [])),
                "finished_today": self.db.one("SELECT COUNT(*) n FROM jobs WHERE state='done' AND updated > ?",
                                              (time.time() - 86400,))["n"]}

    # ------------------------------------------------------------ the fixed action list
    def _build_actions(self) -> ActionList:
        al = ActionList()
        s = self.settings

        def setter(key):
            def handler(value):
                s.set(key, value)
                self.apply_settings()
                self.events.publish("settings", {key: value})
                return {key: value}
            return handler

        def undo_setter(key):
            return lambda params: {"action": f"set_{key}", "params": {"value": s.get(key)}}

        al.add(Action("set_theme", "Switch between dark and light.", {"value": "choice"}, setter("theme"),
                      undo_setter("theme"), choices={"value": ("dark", "light")}))
        al.add(Action("set_mode", "Switch between simple and advanced mode.", {"value": "choice"}, setter("mode"),
                      undo_setter("mode"), choices={"value": ("simple", "advanced")}))
        al.add(Action("set_question_level", "Ask fewer or more questions before starting.", {"value": "choice"},
                      setter("question_level"), undo_setter("question_level"),
                      choices={"value": ("fewer", "normal", "more")}))
        al.add(Action("pause_everything", "Pause every job and free the card.", {}, lambda: self.runner.pause_all()))
        al.add(Action("resume_everything", "Carry on after a pause.", {}, lambda: self.runner.resume_all()))
        al.add(Action("start_job", "Start or retry a job.", {"job": "id"}, lambda job: self.runner.start_job(job)))
        al.add(Action("pause_job", "Pause one job at its next safe point.", {"job": "id"},
                      lambda job: self.runner.pause_job(job)))
        al.add(Action("stop_job", "Stop one job.", {"job": "id"}, lambda job: self.runner.stop_job(job), confirm=True))
        al.add(Action("lock_item", "Lock a library item so it can't be changed by accident.", {"item": "id"},
                      lambda item: self.library.lock(item, True),
                      lambda p: {"action": "unlock_item", "params": {"item": p["item"]}}))
        al.add(Action("unlock_item", "Unlock a library item.", {"item": "id"},
                      lambda item: self.library.lock(item, False),
                      lambda p: {"action": "lock_item", "params": {"item": p["item"]}}))
        al.add(Action("favourite_item", "Mark a library item as a favourite.", {"item": "id", "on": "yesno"},
                      lambda item, on: self.library.favourite(item, on),
                      lambda p: {"action": "favourite_item", "params": {"item": p["item"], "on": not p["on"]}}))
        return al

    def close(self) -> None:
        self.runner.shutdown()
        self.log.write("stop")
        self.db.close()
