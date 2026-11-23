"""SketchUp, through the small Vyru add-on running inside it.

The add-on listens on 127.0.0.1 (default port 8791) and takes one JSON
command per line. All sizes travel in millimetres; the add-on checks which
SketchUp version it runs in and uses only what that version supports.
"""
from __future__ import annotations

import json
import socket
import uuid

from .http import ServiceDown

COMMANDS = ("hello", "build", "set_size", "list_parts", "apply_material", "export", "save_copy", "read_parts", "undo")
UNIT_MM = {"mm": 1.0, "cm": 10.0, "m": 1000.0, "in": 25.4, "ft": 304.8}


def to_mm(size: str) -> float:
    """'75 cm' -> 750.0. Sizes reach here already confirmed with their unit."""
    number, unit = str(size).split()
    return round(float(number) * UNIT_MM[unit], 3)


class SketchUpError(RuntimeError):
    pass


class SketchUpClient:
    service = "SketchUp"

    def __init__(self, port: int = 8791, timeout: float = 30):
        self.port, self.timeout = port, timeout

    def call(self, cmd: str, **args):
        if cmd not in COMMANDS:
            raise ValueError(f"unknown SketchUp command {cmd}")
        msg = {"id": uuid.uuid4().hex[:8], "cmd": cmd, "args": args}
        try:
            with socket.create_connection(("127.0.0.1", self.port), timeout=self.timeout) as s:
                s.sendall((json.dumps(msg) + "\n").encode())
                buf = b""
                while not buf.endswith(b"\n"):
                    chunk = s.recv(65536)
                    if not chunk:
                        break
                    buf += chunk
        except OSError:
            raise ServiceDown(self.service, f"127.0.0.1:{self.port}", "closed") from None
        reply = json.loads(buf.decode() or "{}")
        if not reply.get("ok"):
            raise SketchUpError(reply.get("error", "SketchUp refused the command"))
        return reply.get("result")

    def hello(self) -> dict:
        return self.call("hello")
