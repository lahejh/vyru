"""Ollama (Gemma). Keep Alive is always 0 so Gemma frees the GPU after each reply."""
from __future__ import annotations

import time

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
        body = {"model": model, "prompt": prompt, "stream": False, "keep_alive": 0}
        if system:
            body["system"] = system
        if json_format:
            body["format"] = json_format if isinstance(json_format, dict) else "json"
        if images:
            body["images"] = images  # base64 strings
        if options:
            body["options"] = dict(options)
        resp = self._post_model("/api/generate", body, timeout)
        return resp.get("response") or resp.get("thinking") or ""

    def chat(self, model: str, messages: list[dict], json_format=False, timeout: float = 600,
             options: dict | None = None) -> str:
        """messages may carry "images" (base64) on a user message, for a model that can see pictures."""
        body = {"model": model, "messages": messages, "stream": False, "keep_alive": 0}
        if json_format:
            body["format"] = json_format if isinstance(json_format, dict) else "json"
        if options:
            body["options"] = dict(options)
        msg = self._post_model("/api/chat", body, timeout).get("message", {})
        return msg.get("content") or msg.get("thinking") or ""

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
