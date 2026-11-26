"""Ollama (Gemma). Keep Alive is 0 so Gemma frees the GPU after each reply, except inside `held()`: the calls of
one request share one load and Gemma is let go at its end (code review, 24 Nov 2026: Home, edits and Books' Suggest
loaded Gemma twice for one request)."""
from __future__ import annotations

import threading
import time
from contextlib import contextmanager

from .http import JsonClient, ServiceError


class OllamaClient(JsonClient):
    """Lessons kept from Manhwa Studio 1.0: thinking is switched off so it can't eat the answer's room
    (dropped if this Ollama doesn't know the switch), and a roomy context window."""
    service = "Ollama"

    def __init__(self, base_url: str, timeout: float = 30, num_ctx: int = 16384):
        super().__init__(base_url, timeout)
        self.num_ctx = num_ctx
        self.send_think = True
        # asked when Gemma can't load (Ollama answers 500, usually because ComfyUI's models still fill the card);
        # returns True when it made room, and the call is tried once more (a real check, 24 Nov 2026)
        self.make_room = None
        self._held = threading.local()   # per thread: a job and a page request never keep each other's Gemma

    @contextmanager
    def held(self):
        """The calls inside (this thread only) keep the model loaded between them; it's let go at the end, also
        after an error. Handing the card to ComfyUI or Blender lets Gemma go anyway (engine.gpu)."""
        depth = getattr(self._held, "depth", 0)
        if not depth:
            self._held.models = set()
        self._held.depth = depth + 1
        try:
            yield self
        finally:
            self._held.depth = depth
            if not depth:
                for name in self._held.models:
                    try:
                        self.unload(name)
                    except Exception:  # noqa: BLE001 - Ollama gone: nothing is loaded anyway
                        pass

    def _keep_alive(self, model: str):
        if getattr(self._held, "depth", 0):
            self._held.models.add(model)
            return "10m"
        return 0

    def _post_model(self, path: str, body: dict, timeout: float):
        body.setdefault("options", {}).setdefault("num_ctx", self.num_ctx)
        if self.send_think:
            body["think"] = False
        try:
            return self.post(path, body, timeout=timeout)
        except ServiceError as e:
            if e.status >= 500 and callable(self.make_room) and self.make_room():
                return self.post(path, body, timeout=timeout)
            if not (self.send_think and e.status == 400 and "think" in e.body.lower()):
                raise
            self.send_think = False
            body.pop("think", None)
            return self.post(path, body, timeout=timeout)

    def ping(self):
        return self.get("/api/version")

    def models(self) -> list[str]:
        return [m["name"] for m in (self.get("/api/tags") or {}).get("models", [])]

    def loaded(self) -> list[str]:
        return [m["name"] for m in (self.get("/api/ps") or {}).get("models", [])]

    def generate(self, model: str, prompt: str, system: str | None = None, json_format=False,
                 images: list[str] | None = None, options: dict | None = None, timeout: float = 600) -> str:
        """json_format: True for any JSON, or a JSON schema (dict) the answer must follow."""
        body = {"model": model, "prompt": prompt, "stream": False, "keep_alive": self._keep_alive(model)}
        if system:
            body["system"] = system
        if json_format:
            body["format"] = json_format if isinstance(json_format, dict) else "json"
        if images:
            body["images"] = images  # base64 strings
        if options:
            body["options"] = dict(options)
        resp = self._post_model("/api/generate", body, timeout)
        self._remember(resp)
        return resp.get("response") or resp.get("thinking") or ""

    def chat(self, model: str, messages: list[dict], json_format=False, timeout: float = 600,
             options: dict | None = None) -> str:
        """messages may carry "images" (base64) on a user message, for a model that can see pictures."""
        body = {"model": model, "messages": messages, "stream": False, "keep_alive": self._keep_alive(model)}
        if json_format:
            body["format"] = json_format if isinstance(json_format, dict) else "json"
        if options:
            body["options"] = dict(options)
        resp = self._post_model("/api/chat", body, timeout)
        self._remember(resp)
        msg = resp.get("message", {})
        return msg.get("content") or msg.get("thinking") or ""

    def _remember(self, resp) -> None:
        """Why the last answer on this thread stopped: "length" means it ran into the word cap and was cut off."""
        self._held.last = {"done_reason": (resp or {}).get("done_reason"), "tokens": (resp or {}).get("eval_count")}

    def last_info(self) -> dict:
        return dict(getattr(self._held, "last", None) or {})

    def can_see(self, model: str) -> bool:
        """Whether this model can look at pictures (Ollama lists "vision" among its capabilities)."""
        try:
            info = self.post("/api/show", {"model": model}) or {}
        except ServiceError:
            return False
        caps = info.get("capabilities") or []
        return "vision" in caps or bool((info.get("projector_info") or {}))

    def unload(self, model: str) -> None:
        self.post("/api/generate", {"model": model, "keep_alive": 0})

    def unload_all(self, confirm_timeout: float = 30, poll: float = 0.5) -> bool:
        """Unload every model and confirm the list is empty (1.0's proven handover)."""
        for name in self.loaded():
            self.unload(name)
        deadline = time.monotonic() + confirm_timeout
        while time.monotonic() < deadline:
            if not self.loaded():
                return True
            time.sleep(poll)
        return False

    def pick_guide_model(self, preferred: str = "") -> str | None:
        names = self.models()
        if preferred and preferred in names:
            return preferred
        for n in names:
            if "gemma" in n.lower():
                return n
        return names[0] if names else None
