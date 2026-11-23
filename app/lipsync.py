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
            # a mouth is small: a box over most of the character is not it (a real check: Grounding DINO's best
            # "mouth" on a cartoon fox was the whole fox, so a talking clip measured as hardly moving)
            W, H = img.size
            got = [g for g in m.find_things(img, ["mouth"], store, box_threshold=0.2)
                   if g["box"][2] - g["box"][0] <= 0.35 * W and g["box"][3] - g["box"][1] <= 0.25 * H]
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


def _shift(ref, img) -> tuple[int, int]:
    """How far img has moved against ref (whole pixels, phase correlation): the head's own movement."""
    import numpy as np
    a, b = ref - ref.mean(), img - img.mean()
    r = np.fft.fft2(a) * np.conj(np.fft.fft2(b))
    r /= np.abs(r) + 1e-9
    c = np.abs(np.fft.ifft2(r))
    dy, dx = np.unravel_index(int(c.argmax()), c.shape)
    h, w = c.shape
    return (-(dx - w if dx > w // 2 else dx), -(dy - h if dy > h // 2 else dy))


def mouth_motion(app, clip: Path) -> dict:
    """Does the mouth really move? Each frame is lined up with the first by the face around the mouth (so a
    swaying head doesn't count), then the mouth's change from frame to frame is set against the face just above
    it. A real check: an LTX-2.3 clip moved the head but kept the mouth shut; the mouth-shapes clip moved it."""
    from PIL import Image
    import numpy as np
    from . import media
    work = Path(app.paths.cache) / "lipsync" / f"motion_{int(time.time() * 1000)}"
    work.mkdir(parents=True, exist_ok=True)
    try:
        media.run_ffmpeg(app, ["-ss", "0.5", "-i", str(clip), "-vf", "fps=12", str(work / "%04d.png")])
        frames = sorted(work.glob("*.png"))
        if len(frames) < 6:
            return {"moves": None, "why": "too short to tell"}
        found, r = None, 0
        for r in sorted({0, *(len(frames) * k // 5 for k in range(1, 5))}):   # a shut mouth is harder to find
            first = Image.open(frames[r]).convert("RGB")
            found = find_mouth(app, first)
            if found:
                break
        if not found:
            return {"moves": None, "why": "no mouth found"}
        W, H = first.size
        x0, y0, x1, y1 = mouth_box(found, first.size, grow=0.3)
        w, h = x1 - x0, y1 - y0
        fx0, fy0, fx1, fy1 = max(0, x0 - w), max(0, y0 - 3 * h), min(W, x1 + w), min(H, y1 + h)   # the face around it
        grey = [np.asarray(Image.open(f).convert("L"), float) for f in frames]
        ref = grey[r][fy0:fy1, fx0:fx1]
        mouth, face = [], []
        for g in grey:
            dx, dy = _shift(ref, g[fy0:fy1, fx0:fx1])
            dx, dy = int(np.clip(dx, -x0, W - x1)), int(np.clip(dy, -max(0, y0 - 2 * h), H - y1))
            mouth.append(g[y0 + dy:y1 + dy, x0 + dx:x1 + dx])
            face.append(g[max(0, y0 - 2 * h) + dy:max(1, y0 - h // 2) + dy, x0 + dx:x1 + dx])
        dm = float(np.abs(np.diff(np.stack(mouth), axis=0)).mean())
        du = float(np.abs(np.diff(np.stack(face), axis=0)).mean()) if face[0].size else 0.0
        # measured on the real clips of 23 Nov (with the real Grounding DINO): a talking LTX clip 26.8 against 6.2
        # (its head moves a lot), a frozen one 0.5 against 2.6, a mouth-shapes clip 31 against 0
        return {"moves": dm >= 1.5 and dm >= 1.3 * du, "mouth": round(dm, 2), "face": round(du, 2),
                "box": [x0, y0, x1, y1]}
    finally:
        shutil.rmtree(work, ignore_errors=True)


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
    end = max([c["end"] for c in cues] + [0.5, float(media.probe(app, audio).get("duration") or 0)])   # as long as the voice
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
