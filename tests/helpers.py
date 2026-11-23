"""Shared test setup: a throwaway Vyru folder wired to stand-ins. Made-up data only."""
from __future__ import annotations

import datetime as dt
import shutil
import tempfile
import unittest
from pathlib import Path

from app.core import VyruApp
from app.standins import FakeComfy, FakeOllama, FakeSmi

REPO = Path(__file__).resolve().parent.parent


def temp_root() -> Path:
    root = Path(tempfile.mkdtemp(prefix="vyru-test-"))
    for name in ("templates", "workflows", "web"):
        src = REPO / name
        if src.exists():
            shutil.copytree(src, root / name, ignore=shutil.ignore_patterns("examples"))   # not this PC's example pictures
    (root / "docs").mkdir(exist_ok=True)
    for doc in (REPO / "docs").glob("*.md"):
        shutil.copy(doc, root / "docs" / doc.name)
    return root


class Clock:
    """A clock tests can move by hand."""

    def __init__(self, start: dt.datetime | None = None):
        self.now = start or dt.datetime(2026, 11, 21, 14, 0)

    def __call__(self):
        return self.now


def closed_port() -> int:
    import socket
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


class AppTestCase(unittest.TestCase):
    """Each test gets its own Vyru folder, nvidia-smi, Ollama and ComfyUI stand-ins."""
    ollama_responder = None
    unload_delay = 0.0

    def setUp(self):
        self.root = temp_root()
        self.smi = FakeSmi()
        self.ollama = FakeOllama(responder=self.ollama_responder, unload_delay=self.unload_delay)
        self.comfy = FakeComfy()
        self.clock = Clock()
        self.app = VyruApp(self.root, smi_runner=self.smi, ollama_url=self.ollama.url, comfy_url=self.comfy.url,
                           clock=self.clock, runner_poll=0.01, confirm_timeout=2)
        # never the SketchUp that may be open on this PC: a port nothing listens on (tests that want SketchUp
        # start the stand-in and set its port). The self-check on PC one once built made-up parts into an open model.
        self.app.settings.set("sketchup_port", closed_port())
        self.app.comfy_poll = 0.05   # the stand-in ComfyUI answers at once
        self.app.runner.wait_service_s = self.app.runner.wait_card_s = 0.3   # waiting for a closed program: briefly

    def tearDown(self):
        self.app.close()
        self.ollama.close()
        self.comfy.close()
        shutil.rmtree(self.root, ignore_errors=True)
