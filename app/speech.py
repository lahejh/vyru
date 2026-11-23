"""The microphone (decided 23 Nov 2026): talk instead of typing in Vyru's prompt bars, heard on this PC only.

The speech model is the one already used for subtitles (faster-whisper large-v3-turbo in models\\speech). It runs on
the processor, never the graphics card, in Vyru's audio environment; one listener stays loaded while you use the
microphone and closes after ten quiet minutes. When the model isn't there, the page shows its files, size and source
and nothing is downloaded until you press Download.
"""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

MODEL = "whisper-large-v3-turbo"
FILES = [("model.bin", "1.6 GB"), ("config.json", "2 KB"), ("preprocessor_config.json", "1 KB"), ("tokenizer.json", "2.5 MB"),
         ("vocabulary.json", "1 MB")]
SIZE = "1.6 GB"
SOURCE = "Hugging Face: mobiuslabsgmbh/faster-whisper-large-v3-turbo (MIT licence)"
IDLE_S = 600
NO_WINDOW = 0x08000000 if sys.platform == "win32" else 0


def model_dir(app) -> Path:
    return app.paths.models / "speech" / MODEL


def status(app) -> dict:
    d = model_dir(app)
    ready = (d / "model.bin").is_file() and (d / "config.json").is_file()
    free = shutil.disk_usage(app.paths.root).free
    return {"ready": ready, "files": [{"name": n, "size": s} for n, s in FILES], "size": SIZE, "source": SOURCE,
            "free": f"{free / 1e9:.0f} GB"}


class Listener:
    """One audio-environment process with the model loaded on the processor."""

    def __init__(self, app):
        self.app = app
        self.proc: subprocess.Popen | None = None
        self.lock = threading.Lock()
        self.last = 0.0

    def _start(self) -> None:
        from .audio_blocks import audio_command
        cmd = audio_command(self.app) + ["--speech", str(model_dir(self.app))]
        self.proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                     text=True, encoding="utf-8", creationflags=NO_WINDOW)
        first = json.loads(self.proc.stdout.readline() or "{}")
        if not first.get("ready"):
            self.stop()
            raise RuntimeError("the speech model didn't load")
        threading.Thread(target=self._idle, daemon=True).start()

    def _idle(self) -> None:
        while self.proc and self.proc.poll() is None:
            time.sleep(30)
            if time.time() - self.last > IDLE_S:
                self.stop()

    def stop(self) -> None:
        p, self.proc = self.proc, None
        if p and p.poll() is None:
            try:
                p.stdin.close()
                p.terminate()
            except OSError:
                pass

    def text(self, wav: Path, language: str = "") -> str:
        with self.lock:
            self.last = time.time()
            if not self.proc or self.proc.poll() is not None:
                self._start()
            self.proc.stdin.write(json.dumps({"audio": str(wav), "language": language}) + "\n")
            self.proc.stdin.flush()
            answer = json.loads(self.proc.stdout.readline() or "{}")
            self.last = time.time()
        if not answer.get("ok"):
            raise RuntimeError(answer.get("error") or "no answer")
        return answer.get("text", "")


def hear(app, raw: bytes) -> dict:
    from .media import run_ffmpeg
    if not status(app)["ready"]:
        raise ValueError("The speech model isn't on this PC yet. Press the microphone again to see what it needs.")
    if not raw or len(raw) > 30 * 1024 * 1024:
        raise ValueError("Nothing was heard. Try again.")
    work = app.paths.cache / "speech"
    work.mkdir(parents=True, exist_ok=True)
    src, wav = work / f"{int(time.time() * 1000)}.webm", work / f"{int(time.time() * 1000)}.wav"
    src.write_bytes(raw)
    try:
        run_ffmpeg(app, ["-i", str(src), "-ac", "1", "-ar", "16000", "-sample_fmt", "s16", str(wav)], timeout=120)
        if not hasattr(app, "listener"):
            app.listener = Listener(app)
        text = app.listener.text(wav)
    finally:
        src.unlink(missing_ok=True)
        wav.unlink(missing_ok=True)
    app.log.write("speech_heard", chars=len(text))   # how much, never what
    return {"text": text}


def download_job(app, approved: bool) -> dict:
    if not approved:
        raise ValueError("Downloads need your yes.")
    jid = app.jobs.create("Download the speech model", [{"name": "Download", "block": "models.download",
                          "params": {"id": "speech", "approved": True}}], "light", start_now=True)
    app.runner.publish_job(jid)
    return {"job": jid}
