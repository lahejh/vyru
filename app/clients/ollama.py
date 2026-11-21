"""Ollama (Gemma). Keep Alive is always 0 so Gemma frees the GPU after each reply."""
from __future__ import annotations

import time

from .http import JsonClient


class OllamaClient(JsonClient):
    service = "Ollama"

    def ping(self):
        return self.get("/api/version")

    def models(self) -> list[str]:
        return [m["name"] for m in (self.get("/api/tags") or {}).get("models", [])]

    def loaded(self) -> list[str]:
        return [m["name"] for m in (self.get("/api/ps") or {}).get("models", [])]

    def generate(self, model: str, prompt: str, system: str | None = None, json_format: bool = False,
                 images: list[str] | None = None, options: dict | None = None, timeout: float = 600) -> str:
        body = {"model": model, "prompt": prompt, "stream": False, "keep_alive": 0}
        if system:
            body["system"] = system
        if json_format:
            body["format"] = "json"
        if images:
            body["images"] = images  # base64 strings
        if options:
            body["options"] = options
        return self.post("/api/generate", body, timeout=timeout).get("response", "")

    def chat(self, model: str, messages: list[dict], json_format: bool = False, timeout: float = 600) -> str:
        body = {"model": model, "messages": messages, "stream": False, "keep_alive": 0}
        if json_format:
            body["format"] = "json"
        return self.post("/api/chat", body, timeout=timeout).get("message", {}).get("content", "")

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
