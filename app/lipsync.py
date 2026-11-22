"""Lip sync: a talking clip from one picture and a voice, mouth in time with the words.

Two ways, both on this PC:
- LTX-2.3 (image + voice → video): the whole character moves and talks. Needs the LTX-2.3 files (approved and
  downloaded 22 Nov 2026) and the ComfyUI-GGUF nodes; heavy on 12 GB.
- Mouth shapes (the backup, for cartoon shots): Rhubarb Lip Sync hears which mouth shape each moment of the
  voice needs (the nine classic cartoon shapes); MOSS draws the character's mouth in each shape once (only the
  mouth may change); the clip is the picture with the right mouth for every frame. Light, and exactly in time.
"""
from __future__ import annotations

import json
import shutil
import subprocess
import time
from pathlib import Path

from .engine.watchdog import PlainError

# the nine mouth shapes Rhubarb uses (Preston Blair's), in words MOSS understands
MOUTHS = {
    "A": "lips pressed together, mouth closed (as for M, B and P)",
    "B": "mouth slightly open, teeth almost together (as for K, S and T)",
    "C": "mouth open, as when saying 'eh'",
    "D": "mouth wide open, as when saying 'ah'",
    "E": "lips rounded and slightly open, as when saying 'oh'",
    "F": "lips puckered into a small round shape, as when saying 'oo' or 'w'",
    "G": "upper teeth resting on the lower lip, as when saying 'f' or 'v'",
    "H": "mouth open with the tongue raised behind the upper teeth, as when saying 'l'",
    "X": "mouth closed and relaxed, at rest",
}
FPS = 24


def rhubarb_exe(paths) -> Path | None:
    base = Path(paths.tools) / "rhubarb"
    for name in ("rhubarb.exe", "rhubarb"):
        found = sorted(base.rglob(name)) if base.is_dir() else []
        if found:
            return found[0]
    return None


def mouth_cues(app, audio: Path, text: str = "", runner=subprocess.run) -> list[dict]:
    """[{start, end, value}] mouth shapes for the voice, from Rhubarb (the words help it when given)."""
    exe = rhubarb_exe(app.paths)
    if not exe:
        raise PlainError("Rhubarb Lip Sync isn't installed (Models and updates → item 26).", "no_rhubarb")
    from . import media
    work = Path(app.paths.cache) / "lipsync" / f"{int(time.time() * 1000)}"
    work.mkdir(parents=True, exist_ok=True)
    wav = work / "voice.wav"
    media.run_ffmpeg(app, ["-i", str(audio), "-ac", "1", "-ar", "16000", str(wav)])
    out = work / "cues.json"
    args = [str(exe), "-f", "json", "-o", str(out), "--machineReadable"]
    if text.strip():
        (work / "words.txt").write_text(text, encoding="utf-8")
        args += ["--dialogFile", str(work / "words.txt")]
    flags = 0x08000000 if hasattr(subprocess, "CREATE_NO_WINDOW") else 0
    runner(args + [str(wav)], capture_output=True, timeout=600, creationflags=flags)
    try:
        cues = json.loads(out.read_text(encoding="utf-8"))["mouthCues"]
    except (OSError, ValueError, KeyError):
        raise PlainError("Rhubarb couldn't hear the voice.", "rhubarb_failed") from None
    finally:
        shutil.rmtree(work, ignore_errors=True)
    return [{"start": float(c["start"]), "end": float(c["end"]), "value": str(c["value"])} for c in cues]


def find_mouth(app, img) -> tuple[int, int, int, int] | None:
    """The mouth's box (pixels): found by its word (Grounding DINO), else from the face's mouth corners."""
    from .checks import measures as m
    store = app.check_models
    try:
        if store.has("things"):
            got = m.find_things(img, ["mouth"], store, box_threshold=0.25)
            if got:
                x0, y0, x1, y1 = got[0]["box"]
                return int(x0), int(y0), int(x1), int(y1)
        if store.has("face_detect"):
            faces = m.faces(img, store)
            if faces:
                f = max(faces, key=lambda f: f["box"][2] - f["box"][0])
                (lx, ly), (rx, ry) = f["kps"][3], f["kps"][4]
                w = rx - lx
                return int(lx - 0.3 * w), int(min(ly, ry) - 0.45 * w), int(rx + 0.3 * w), int(max(ly, ry) + 0.55 * w)
    except Exception:  # noqa: BLE001 - not found: the caller says so
        return None
    return None


def mouth_box(box, size, grow: float = 0.6) -> tuple[int, int, int, int]:
    """The mouth box grown (room for an open jaw) and kept inside the picture."""
    x0, y0, x1, y1 = box
    w, h = x1 - x0, y1 - y0
    return (max(0, int(x0 - grow * w / 2)), max(0, int(y0 - grow * h / 3)),
            min(size[0], int(x1 + grow * w / 2)), min(size[1], int(y1 + grow * h)))


def compose(still: Path, mouths: dict[str, Path], box, cues: list[dict], audio: Path, out: Path, app,
            fps: int = FPS) -> Path:
    """The clip: the picture with the mouth for every frame (soft edges), and the voice."""
    from PIL import Image, ImageFilter
    from . import media
    base = Image.open(still).convert("RGB")
    x0, y0, x1, y1 = box
    feather = Image.new("L", (x1 - x0, y1 - y0), 0)
    inner = Image.new("L", (max(1, x1 - x0 - 8), max(1, y1 - y0 - 8)), 255)
    feather.paste(inner, (4, 4))
    feather = feather.filter(ImageFilter.GaussianBlur(3))
    crops = {k: Image.open(p).convert("RGB").resize(base.size).crop(box) for k, p in mouths.items()}
    end = max([c["end"] for c in cues] + [0.5])
    work = Path(app.paths.cache) / "lipsync" / f"frames_{int(time.time() * 1000)}"
    work.mkdir(parents=True, exist_ok=True)
    try:
        last = None
        for i in range(int(end * fps) + 1):
            t = i / fps
            shape = next((c["value"] for c in cues if c["start"] <= t < c["end"]), "X")
            shape = shape if shape in crops else ("A" if shape == "X" and "A" in crops else next(iter(crops)))
            if shape != last:
                frame = base.copy()
                frame.paste(crops[shape], (x0, y0), feather)
                last = shape
            frame.save(work / f"{i:05d}.png")
        out.parent.mkdir(parents=True, exist_ok=True)
        media.run_ffmpeg(app, ["-framerate", str(fps), "-i", str(work / "%05d.png"), "-i", str(audio),
                               "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(out)])
    finally:
        shutil.rmtree(work, ignore_errors=True)
    return out


def shapes_used(cues: list[dict]) -> list[str]:
    seen = []
    for c in cues:
        if c["value"] not in seen:
            seen.append(c["value"])
    return seen
