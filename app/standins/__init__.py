"""Stand-ins for the outside programs, so most tests run without the GPU:
nvidia-smi, Ollama, ComfyUI, SketchUp (the add-on's socket), Blender and
AI Toolkit. They behave like the real ones for the parts Vyru uses."""
from __future__ import annotations

import json
import re
import threading
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

PNG_1PX = bytes.fromhex(
    "89504e470d0a1a0a0000000d4948445200000001000000010806000000"
    "1f15c4890000000d49444154789c6360f8cfc0f01f0005000201e2a95b3a0000000049454e44ae426082")


def sample_wav(seconds: float = 1.0, rate: int = 16000, freq: float = 440.0) -> bytes:
    """A short real sound (a tone), so ffmpeg and the timeline can work on stand-in audio."""
    import io
    import math
    import struct
    import wave
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(b"".join(struct.pack("<h", int(8000 * math.sin(2 * math.pi * freq * i / rate)))
                               for i in range(int(seconds * rate))))
    return buf.getvalue()


_VIDEO: bytes | None = None


_VIDEOS: dict = {}


def sample_video(fps: int = 24) -> bytes:
    """A real one-second clip with sound (made once with ffmpeg; empty bytes if ffmpeg isn't there)."""
    global _VIDEO
    if fps not in _VIDEOS:
        import shutil
        import subprocess
        import tempfile
        from pathlib import Path
        exe = shutil.which("ffmpeg")
        _VIDEOS[fps] = b""
        if exe:
            with tempfile.TemporaryDirectory() as tmp:
                out = Path(tmp) / "clip.mp4"
                subprocess.run([exe, "-hide_banner", "-loglevel", "error", "-y", "-f", "lavfi", "-i",
                                f"testsrc=size=128x96:rate={fps}:duration=1", "-f", "lavfi", "-i",
                                "sine=frequency=440:duration=1", "-c:v", "libx264", "-pix_fmt", "yuv420p",
                                "-c:a", "aac", "-shortest", str(out)], capture_output=True, timeout=60)
                if out.is_file():
                    _VIDEOS[fps] = out.read_bytes()
    _VIDEO = _VIDEOS[24] if 24 in _VIDEOS else _VIDEO
    return _VIDEOS[fps]


# ------------------------------------------------------------------ nvidia-smi

class FakeSmi:
    """Callable that answers like nvidia-smi."""

    def __init__(self, name="NVIDIA GeForce RTX 4070 Ti", temp=55, total=12282, used=900):
        self.name, self.temp, self.total, self.used = name, temp, total, used
        self.processes: list[tuple[int, str, str, int]] = []  # (pid, kind, path, MiB)
        self.usage: dict[int, int] = {}                        # pid -> sm % (pmon)
        self.front: tuple[int, bool] | None = None             # (pid, full screen) of the program in front
        self.calls = 0
        self.broken = False

    def play(self, pid: int, kind: str, path: str, mem: int = 3000, full_screen: bool = True, sm: int = 85):
        """A made-up game being played: on the card, in front, drawing hard."""
        self.processes.append((pid, kind, path, mem))
        self.front, self.usage[pid] = (pid, full_screen), sm

    def quit_games(self):
        self.processes.clear()
        self.front, self.usage = None, {}

    def foreground_window(self):
        from app.engine.games import Foreground
        return Foreground(*self.front) if self.front else None

    def __call__(self, args):
        self.calls += 1
        if self.broken:
            raise FileNotFoundError("nvidia-smi")
        if args and args[0].startswith("--query-gpu"):
            return f"{self.name}, {self.temp}, {self.total}, {self.used}, {max([40] + list(self.usage.values()))}\n"
        if args and args[0] == "pmon":
            rows = "\n".join(f"    0      {pid:>6}   {kind:>4}    {self.usage.get(pid, 0):>3}     5      -      -      -      -    "
                             f"{path.split(chr(92))[-1][:20]}" for pid, kind, path, _ in self.processes)
            return ("# gpu         pid   type     sm    mem    enc    dec    jpg    ofa    command\n"
                    "# Idx           #    C/G      %      %      %      %      %      %    name\n" + rows + "\n")
        rows = "\n".join(
            f"|    0   N/A  N/A    {pid:>6}    {kind:<4}  {path:<44}  {mem}MiB |"
            for pid, kind, path, mem in self.processes)
        return ("+---------------------------------------------------------------------+\n"
                "| Processes:                                                          |\n"
                "|  GPU   GI   CI        PID   Type   Process name            GPU Memory |\n"
                "|=====================================================================|\n"
                f"{rows}\n"
                "+---------------------------------------------------------------------+\n")


# ------------------------------------------------------------------ HTTP base

class _Server:
    def __init__(self, handler_cls):
        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), handler_cls)
        self.httpd.daemon_threads = True
        self.httpd.owner = self
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.httpd.server_address[1]}"

    def close(self):
        self.httpd.shutdown()
        self.httpd.server_close()


class _Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    @property
    def owner(self):
        return self.server.owner

    def _json(self, data, status=200):
        body = json.dumps(data).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _raw(self, data: bytes, ctype="application/octet-stream"):
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _body(self):
        n = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(n) if n else b""
        if self.headers.get("Content-Type", "").startswith("application/json"):
            return json.loads(raw or b"{}")
        return raw


# ------------------------------------------------------------------ Ollama

class FakeOllama(_Server):
    """Answers /api/generate with whatever responder(body) returns. Models unload after each
    reply when keep_alive is 0, like the real one; unload_delay makes that slow on purpose."""

    def __init__(self, models=("gemma-test:latest",), responder=None, unload_delay: float = 0.0, vision: bool = False):
        self.models = list(models)
        self.vision = vision
        self.loaded: dict[str, float] = {}  # name -> time it may be gone
        self.responder = responder or (lambda body: "ok")
        self.unload_delay = unload_delay
        self.requests: list[dict] = []
        self.lock = threading.Lock()
        super().__init__(_OllamaHandler)

    def still_loaded(self) -> list[str]:
        now = time.monotonic()
        with self.lock:
            for name in [n for n, t in self.loaded.items() if t and t <= now]:
                del self.loaded[name]
            return list(self.loaded)

    def load(self, name: str):
        with self.lock:
            self.loaded[name] = 0  # stays until unloaded

    def _unload(self, name: str):
        with self.lock:
            if name in self.loaded:
                self.loaded[name] = time.monotonic() + self.unload_delay


class _OllamaHandler(_Handler):
    def do_GET(self):
        o = self.owner
        if self.path == "/api/version":
            return self._json({"version": "0.0-standin"})
        if self.path == "/api/tags":
            return self._json({"models": [{"name": m} for m in o.models]})
        if self.path == "/api/ps":
            return self._json({"models": [{"name": m} for m in o.still_loaded()]})
        self._json({"error": "not found"}, 404)

    def do_POST(self):
        o = self.owner
        body = self._body()
        o.requests.append(body)
        model = body.get("model")
        if model not in o.models:
            return self._json({"error": f"model '{model}' not found"}, 404)
        if self.path == "/api/show":
            return self._json({"capabilities": ["completion"] + (["vision"] if o.vision else [])})
        if self.path == "/api/generate" and not body.get("prompt") and body.get("keep_alive") == 0:
            o._unload(model)
            return self._json({"model": model, "response": "", "done": True, "done_reason": "unload"})
        if self.path in ("/api/generate", "/api/chat"):
            o.load(model)
            try:
                text = o.responder(body)
            except Exception as e:  # a broken script answers like a broken model would
                return self._json({"error": f"responder failed: {type(e).__name__}"}, 500)
            if body.get("keep_alive") == 0:
                o._unload(model)
            if self.path == "/api/chat":
                return self._json({"model": model, "message": {"role": "assistant", "content": text}, "done": True})
            return self._json({"model": model, "response": text, "done": True})
        self._json({"error": "not found"}, 404)


# ------------------------------------------------------------------ ComfyUI

class FakeComfy(_Server):
    def __init__(self, run_seconds: float = 0.05, node_types=None):
        self.run_seconds = run_seconds
        self.prompts: dict[str, dict] = {}
        self.history: dict[str, dict] = {}
        self.fail_next: list[str] = []      # error messages for the next prompts
        self.models_loaded = False
        self.free_calls = 0
        self.interrupts = 0
        self.uploads: dict[str, bytes] = {}
        self.image_bytes: bytes | None = None   # what every drawn picture looks like (1 px unless a test sets one)
        self.node_types = node_types or ["KSampler", "CLIPTextEncode", "EmptyLatentImage", "SaveImage", "PreviewImage",
                                         "LoadImage", "CheckpointLoaderSimple", "VAEDecode", "UNETLoader", "CLIPLoader",
                                         "VAELoader", "EmptyFlux2LatentImage", "SkipLayerGuidanceDiTSimple",
                                         "ComfySwitchNode", "UpscaleModelLoader", "ImageUpscaleWithModel",
                                         "LoadBackgroundRemovalModel", "RemoveBackground", "InvertMask",
                                         "JoinImageWithAlpha", "LoraLoaderModelOnly", "ImageScaleToTotalPixels",
                                         "GetImageSize", "TextEncodeMOSSImageEdit", "MiniMaxH3ImageToVideo",
                                         "RandomNoise", "BasicGuider", "KSamplerSelect", "BasicScheduler",
                                         "SamplerCustomAdvanced", "VAEDecodeAudio", "CreateVideo", "SaveVideo",
                                         "EmptyLatentAudio", "SaveAudio", "LoadVideo", "GetVideoComponents",
                                         "FrameInterpolationModelLoader", "FrameInterpolate",
                                         "ImageToMask", "VAEEncode", "SetLatentNoiseMask", "ModelSamplingAuraFlow",
                                         "TemporalScoreRescaling", "MOSSImageControl", "EmptyLatentImage", "SamplerER_SDE",
                                         "SamplerCustom", "CLIPSetLastLayer", "IPAdapterModelLoader", "CLIPVisionLoader",
                                         "IPAdapterAdvanced", "PrepImageForClipVision", "ImageBatch", "ControlNetLoader",
                                         "ControlNetApplyAdvanced", "LoadImageMask", "ImageScaleBy", "AdjustBrightness",
                                         "ConditioningZeroOut", "EmptySD3LatentImage", "CFGGuider", "Flux2Scheduler"]
        super().__init__(_ComfyHandler)

    def _run(self, pid: str, graph: dict):
        time.sleep(self.run_seconds)
        if self.fail_next:
            msg = self.fail_next.pop(0)
            self.history[pid] = {"status": {"status_str": "error", "completed": False, "messages": [
                ["execution_error", {"exception_type": "RuntimeError", "exception_message": msg}]]}, "outputs": {}}
            return
        self.models_loaded = True
        outputs = {}
        for nid, node in graph.items():
            if node["class_type"] in ("SaveImage", "PreviewImage"):
                outputs[nid] = {"images": [{"filename": f"vyru_{pid[:6]}_{nid}.png", "subfolder": "", "type": "output"}]}
            elif node["class_type"] == "SaveVideo":
                smooth = any(n["class_type"] == "FrameInterpolate" for n in graph.values())
                outputs[nid] = {"images": [{"filename": f"vyru_{'smooth_' if smooth else ''}{pid[:6]}_{nid}.mp4",
                                            "subfolder": "video", "type": "output"}], "animated": [True]}
            elif node["class_type"] == "LoadVideo":   # like ComfyUI: a preview of what was put in
                outputs[nid] = {"images": [{"filename": node["inputs"].get("file", "in.mp4"), "subfolder": "",
                                            "type": "input"}], "animated": [True]}
            elif node["class_type"] == "SaveAudio":
                outputs[nid] = {"audio": [{"filename": f"vyru_{pid[:6]}_{nid}.flac", "subfolder": "audio",
                                           "type": "output"}]}
        self.history[pid] = {"status": {"status_str": "success", "completed": True, "messages": []}, "outputs": outputs}


class _ComfyHandler(_Handler):
    def do_GET(self):
        c = self.owner
        url = urlparse(self.path)
        if url.path == "/system_stats":
            return self._json({"system": {"comfyui_version": getattr(c, "version", "standin"), "python_version": "3.12.9",
                                          "pytorch_version": "2.9.0+cu128"}, "devices": []})
        if url.path == "/object_info":
            return self._json({n: {} for n in c.node_types})
        if url.path.startswith("/history/"):
            pid = url.path.rsplit("/", 1)[1]
            return self._json({pid: c.history[pid]} if pid in c.history else {})
        if url.path == "/queue":
            running = [[0, pid] for pid in c.prompts if pid not in c.history]
            return self._json({"queue_running": running, "queue_pending": []})
        if url.path == "/view":
            name = parse_qs(url.query).get("filename", [""])[0]
            if name.endswith(".mp4"):
                return self._raw(sample_video(48 if "smooth" in name else 24), "video/mp4")
            if name.endswith((".flac", ".wav")):
                return self._raw(sample_wav(), "audio/wav")
            data = c.image_bytes() if callable(c.image_bytes) else c.image_bytes
            return self._raw(data or PNG_1PX, "image/png")
        self._json({"error": "not found"}, 404)

    def do_POST(self):
        c = self.owner
        url = urlparse(self.path)
        if url.path == "/prompt":
            body = self._body()
            graph = body.get("prompt", {})
            bad = [nid for nid, n in graph.items() if n.get("class_type") not in c.node_types]
            if bad:
                return self._json({"error": "invalid prompt", "node_errors": {nid: "unknown node" for nid in bad}}, 400)
            pid = uuid.uuid4().hex
            c.prompts[pid] = graph
            threading.Thread(target=c._run, args=(pid, graph), daemon=True).start()
            return self._json({"prompt_id": pid, "number": len(c.prompts), "node_errors": {}})
        if url.path == "/free":
            self._body()
            c.free_calls += 1
            c.models_loaded = False
            return self._json({})
        if url.path == "/interrupt":
            self._body()
            c.interrupts += 1
            return self._json({})
        if url.path == "/upload/image":
            raw = self._body()
            m = re.search(rb'filename="([^"]+)"', raw)
            name = m.group(1).decode() if m else "upload.png"
            c.uploads[name] = raw
            return self._json({"name": name, "subfolder": "", "type": "input"})
        self._json({"error": "not found"}, 404)


# ------------------------------------------------------------------ SketchUp add-on

class FakeSketchUp:
    """Speaks the add-on's protocol and keeps a simple model of named parts (sizes in mm)."""

    def __init__(self, version: str = "21.0", addon: str = "standin"):
        import socketserver
        self.version, self.addon = version, addon
        self.received: list[dict] = []   # the parts as the add-on got them
        self.parts: dict[str, dict] = {}
        self.undo_stack: list[dict] = []
        owner = self

        class H(socketserver.StreamRequestHandler):
            def handle(self):
                line = self.rfile.readline()
                msg = json.loads(line or b"{}")
                try:
                    result = owner.handle(msg.get("cmd"), msg.get("args") or {})
                    reply = {"id": msg.get("id"), "ok": True, "result": result}
                except Exception as e:  # noqa: BLE001
                    reply = {"id": msg.get("id"), "ok": False, "error": str(e)}
                self.wfile.write((json.dumps(reply) + "\n").encode())

        self.server = socketserver.ThreadingTCPServer(("127.0.0.1", 0), H)
        self.server.daemon_threads = True
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    @property
    def port(self) -> int:
        return self.server.server_address[1]

    def handle(self, cmd, args):
        import copy
        if cmd == "hello":
            return {"sketchup": self.version, "addon": self.addon}
        if cmd == "build":
            self.received = copy.deepcopy(args["parts"])
            self.undo_stack.append(copy.deepcopy(self.parts))
            if args.get("replace"):
                self.parts = {}
            for p in args["parts"]:
                if p["name"] in self.parts:
                    raise ValueError(f"a part called {p['name']} already exists")
                self.parts[p["name"]] = {"size_mm": list(p["size_mm"]), "material": p.get("material")}
            return {"parts": list(self.parts)}
        if cmd == "set_size":
            part = self.parts[args["name"]]
            self.undo_stack.append(copy.deepcopy(self.parts))
            part["size_mm"]["xyz".index(args["axis"])] = args["mm"]
            return part
        if cmd == "list_parts":
            return self.parts
        if cmd == "apply_material":
            self.undo_stack.append(copy.deepcopy(self.parts))
            self.parts[args["name"]]["material"] = args["material"]
            return self.parts[args["name"]]
        if cmd == "export":
            if args.get("format") == "glb" and float(self.version) < 23:
                raise ValueError("this SketchUp version can't export glb; use dae or obj")
            return {"path": args["path"]}
        if cmd == "undo":
            if self.undo_stack:
                self.parts = self.undo_stack.pop()
            return {"parts": list(self.parts)}
        raise ValueError(f"unknown command {cmd}")

    def close(self):
        self.server.shutdown()
        self.server.server_close()


# ------------------------------------------------------------------ Blender and AI Toolkit

FAKE_BLENDER = '''
import json, sys
args = sys.argv[sys.argv.index("--") + 1:]
job = json.load(open(args[0]))
out = {"ok": True, "frames": job.get("frames", 1), "outputs": ["render_0001.png"]}
json.dump(out, open(job["result_file"], "w"))
'''

FAKE_TRAINER = '''
import sys, time
steps = int(sys.argv[-1]) if sys.argv[-1].isdigit() else 5
for i in range(1, steps + 1):
    print(f"made-up lora: step {i}/{steps}", flush=True)
    time.sleep(0.02)
'''
