"""Watchdog: spots stuck steps, programs going down and out-of-memory errors,
and explains each in plain words with a fix button where a fix exists."""
from __future__ import annotations

import re
import time
from dataclasses import dataclass

from ..clients.http import ServiceDown, ServiceError

OOM = re.compile(r"out of memory|outofmemory|cuda error: out of memory|allocation on device|"
                 r"not enough memory|cublas_status_alloc_failed", re.I)


@dataclass(frozen=True)
class Problem:
    code: str
    plain: str            # shown to the user
    fix: str | None = None  # id of a fix action, if one exists
    retry_lighter: bool = False


FIXES = {
    "open_comfy": "Open Comfy Desktop",
    "start_ollama": "Start Ollama",
    "open_sketchup": "Open SketchUp",
    "lighter_settings": "Try lighter settings",
    "free_space": "Open Cleanup",
    "open_models": "Open Models",
}


class PlainError(Exception):
    """A failure Vyru can explain in plain words itself ("Write a premise first"). The message must never
    hold prompts or story text."""

    def __init__(self, plain: str, code: str = "plain", fix: str | None = None):
        super().__init__(plain)
        self.plain, self.code, self.fix = plain, code, fix


def explain(error: BaseException) -> Problem:
    """Turn any failure into a plain message. Never includes prompts or story text."""
    if isinstance(error, PlainError):
        return Problem(error.code, error.plain, error.fix)
    if type(error).__name__ == "DoesNotFit":
        return Problem("card_busy", "The graphics card doesn't have enough free memory for this job right now "
                       "(another program is using it).", "close_other")
    if type(error).__name__ == "HandoverFailed":
        return Problem("handover_failed", getattr(error, "plain", str(error)), "open_comfy")
    if isinstance(error, ServiceDown):
        if error.service == "ComfyUI":
            return Problem("comfy_down", "ComfyUI isn't answering (Comfy Desktop is closed or still starting) — open "
                           "it, then press Try again.", "open_comfy")
        if error.service == "Ollama":
            return Problem("ollama_down", "Ollama isn't answering — start it, then press Retry.", "start_ollama")
        if error.service == "SketchUp":
            return Problem("sketchup_down", "SketchUp isn't open, or the Vyru add-on isn't running in it.",
                           "open_sketchup")
        return Problem("service_down", f"{error.service} isn't answering.")
    text = f"{type(error).__name__}: {error} {getattr(error, 'body', '')}"
    if OOM.search(text):
        return Problem("out_of_memory", "The graphics card ran out of memory for this job (it may be busy with "
                       "another program).",
                       "lighter_settings", retry_lighter=True)
    if isinstance(error, TimeoutError):
        return Problem("timeout", "This step took far longer than expected and was stopped.", "lighter_settings",
                       retry_lighter=True)
    if isinstance(error, ServiceError) and error.service == "Ollama":
        return Problem("gemma_error", "Gemma couldn't answer: she usually can't load when the graphics card is full.",
                       "retry")
    if isinstance(error, ServiceError):
        return Problem("service_error", f"{error.service} reported an error while working on this step.")
    if type(error).__name__ == "MissingNodes":
        return Problem("missing_nodes", "ComfyUI is missing a node this step needs (" + ", ".join(error.nodes[:3])
                       + "). Updating ComfyUI usually adds it; System → Models can do that after your approval.",
                       "open_models")
    if type(error).__name__ == "MissingModels":
        return Problem("missing_model", "A model this step needs isn't installed (" + ", ".join(error.files[:3])
                       + "). System → Models can fetch it after your approval.", "open_models")
    if isinstance(error, FileNotFoundError):
        return Problem("missing_file", "A file this step needs isn't installed yet, such as a workflow or a model. "
                       "System → Models can fetch it after your approval.", "open_models")
    if isinstance(error, OSError) and getattr(error, "errno", None) == 28:
        return Problem("disk_full", "The drive is full. Free some space, then press Retry.", "free_space")
    return Problem("unexpected", "Something unexpected went wrong in this step. The technical log has the details.")


class Watchdog:
    def __init__(self, stall_seconds: float = 300, clock=time.monotonic):
        self.stall_seconds = stall_seconds
        self.clock = clock
        self._last: dict[str, float] = {}

    def progress(self, key: str) -> None:
        self._last[key] = self.clock()

    def done(self, key: str) -> None:
        self._last.pop(key, None)

    def stalled(self, stall_seconds: float | None = None) -> list[str]:
        limit = stall_seconds or self.stall_seconds
        now = self.clock()
        return [k for k, t in self._last.items() if now - t > limit]
