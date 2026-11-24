"""Pictures, sound and video files: finding them, cutting and pasting areas,
reading frames and lengths. ffmpeg comes from Vyru's tools folder or PATH."""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path

from PIL import Image, ImageFilter

from .engine.watchdog import PlainError

NO_WINDOW = 0x08000000 if sys.platform == "win32" else 0
IMAGE_EXT = {".png", ".jpg", ".jpeg", ".webp", ".bmp"}
VIDEO_EXT = {".mp4", ".mov", ".webm", ".mkv"}
AUDIO_EXT = {".wav", ".flac", ".mp3", ".ogg", ".opus", ".m4a"}


# ------------------------------------------------------------------ finding files

def resolve_file(app, value, kinds=("image",)) -> Path:
    """A path, a library item id (its first file of the wanted kind) or an upload name, as a real file."""
    if isinstance(value, dict):
        value = value.get("path") or value.get("id") or ""
    value = str(value or "").strip()
    if not value:
        raise PlainError("No file was given.", "no_file")
    p = Path(value)
    if p.is_file():
        return p
    item = app.library.get(value) if len(value) <= 40 else None
    if item:
        for role in kinds:
            for f in item["files"].get(role, []):
                if Path(f).is_file():
                    return Path(f)
        for files in item["files"].values():
            for f in files:
                if Path(f).is_file():
                    return Path(f)
    up = app.paths.data / "uploads" / p.name
    if up.is_file():
        return up
    raise PlainError("I can't find that file any more. Pick it again.", "file_missing")


def resolve_image(app, value) -> Path:
    return resolve_file(app, value, ("image", "sheet", "reference"))


# ------------------------------------------------------------------ areas of a picture

def box_pixels(box, size: tuple[int, int]) -> tuple[int, int, int, int]:
    """A box as fractions (0..1) or pixels -> pixels, clipped to the picture, at least 8 px."""
    w, h = size
    x0, y0, x1, y1 = [float(v) for v in box]
    if max(x0, y0, x1, y1) <= 1.0:
        x0, x1, y0, y1 = x0 * w, x1 * w, y0 * h, y1 * h
    x0, x1 = sorted((max(0, min(w, x0)), max(0, min(w, x1))))
    y0, y1 = sorted((max(0, min(h, y0)), max(0, min(h, y1))))
    if x1 - x0 < 8 or y1 - y0 < 8:
        raise PlainError("The marked area is too small. Mark a bigger area.", "box_small")
    return int(x0), int(y0), int(x1), int(y1)


def crop_area(src: Path, box, out: Path, margin: float = 0.35, min_side: int = 512) -> dict:
    """Cut the marked area plus some surroundings (so the edit fits in), at least min_side pixels."""
    img = Image.open(src).convert("RGB")
    x0, y0, x1, y1 = box_pixels(box, img.size)
    bw, bh = x1 - x0, y1 - y0
    mx, my = int(bw * margin) + 16, int(bh * margin) + 16
    side_w, side_h = max(bw + 2 * mx, min(min_side, img.width)), max(bh + 2 * my, min(min_side, img.height))
    cx, cy = (x0 + x1) // 2, (y0 + y1) // 2
    cx0 = max(0, min(img.width - side_w, cx - side_w // 2))
    cy0 = max(0, min(img.height - side_h, cy - side_h // 2))
    crop = (cx0, cy0, min(img.width, cx0 + side_w), min(img.height, cy0 + side_h))
    img.crop(crop).save(out)
    return {"crop": crop, "box": (x0, y0, x1, y1), "size": img.size}


def paste_area(src: Path, patch: Path, info: dict, out: Path, feather: int = 24) -> Path:
    """Put the edited area back. Only the marked box (softened at its edge) changes; the rest stays."""
    base = Image.open(src).convert("RGB")
    cx0, cy0, cx1, cy1 = info["crop"]
    edited = Image.open(patch).convert("RGB").resize((cx1 - cx0, cy1 - cy0), Image.LANCZOS)
    x0, y0, x1, y1 = info["box"]
    mask = Image.new("L", edited.size, 0)
    inner = Image.new("L", (x1 - x0, y1 - y0), 255)
    mask.paste(inner, (x0 - cx0, y0 - cy0))
    if feather:
        mask = mask.filter(ImageFilter.GaussianBlur(feather / 2))
    region = base.crop((cx0, cy0, cx1, cy1))
    region.paste(edited, (0, 0), mask)
    base.paste(region, (cx0, cy0))
    base.save(out)
    return out


def to_multiple(src: Path, out: Path, megapixels: float = 1.0, step: int = 16) -> tuple[Path, tuple[int, int]]:
    """A copy about this many megapixels with both sides a multiple of step (what MOSS's latents need)."""
    with Image.open(src) as im:
        im = im.convert("RGB")
        w, h = fit_size(im.width, im.height, megapixels, step)
        im.resize((w, h), Image.LANCZOS).save(out)
    return out, (w, h)


def mask_picture(size: tuple[int, int], boxes: list[tuple[int, int, int, int]], out: Path, grow: int = 0) -> Path:
    """White where the edit may change the picture, black elsewhere."""
    mask = Image.new("RGB", size, (0, 0, 0))
    from PIL import ImageDraw
    d = ImageDraw.Draw(mask)
    for x0, y0, x1, y1 in boxes:
        d.rectangle((max(0, x0 - grow), max(0, y0 - grow), min(size[0], x1 + grow), min(size[1], y1 + grow)),
                    fill=(255, 255, 255))
    mask.save(out)
    return out


def edge_fill(src: Path, out: Path, left=0, top=0, right=0, bottom=0, blur: float = 24) -> Path:
    """A bigger canvas whose new border carries the picture's edge colours on, blurred (a better start for
    the model than a flat grey border)."""
    import numpy as np
    img = Image.open(src).convert("RGB")
    a = np.asarray(img)
    a = np.pad(a, ((int(top), int(bottom)), (int(left), int(right)), (0, 0)), mode="edge")
    canvas = Image.fromarray(a)
    blurred = canvas.filter(ImageFilter.GaussianBlur(blur))
    blurred.paste(img, (int(left), int(top)))
    blurred.save(out)
    return out


def region_map(src: Path, out: Path, regions: int = 12, megapixels: float = 1.0) -> Path:
    """The picture as flat regions (one colour each, the colours only name the regions), sized to about one
    megapixel with sides a multiple of 16: the layout guide for redrawing a picture in a very different style."""
    import numpy as np
    img = Image.open(src).convert("RGB")
    scale = (megapixels * 1e6 / (img.width * img.height)) ** 0.5
    w, h = max(16, int(img.width * scale) // 16 * 16), max(16, int(img.height * scale) // 16 * 16)
    # worked out on a quarter-size copy, so the regions come out as whole shapes, not specks
    tiny = img.resize((max(4, w // 4), max(4, h // 4)), Image.LANCZOS).filter(ImageFilter.GaussianBlur(1.5))
    flat = tiny.quantize(colors=regions, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE)
    flat = flat.filter(ImageFilter.ModeFilter(5))   # small specks join their surrounding region
    flat = flat.resize((w, h), Image.NEAREST).filter(ImageFilter.ModeFilter(7))
    a = np.asarray(flat)
    rng = np.random.default_rng(7)   # far-apart colours, so neighbouring regions never look alike
    palette = rng.integers(40, 255, size=(regions + 1, 3), dtype=np.uint8)
    Image.fromarray(palette[np.clip(a, 0, regions)]).save(out)
    return out


def pad_canvas(src: Path, out: Path, left=0, top=0, right=0, bottom=0, fill=(128, 128, 128)) -> Path:
    """A bigger canvas with the picture in place; the new border is plain grey for the edit to fill."""
    img = Image.open(src).convert("RGB")
    canvas = Image.new("RGB", (img.width + int(left) + int(right), img.height + int(top) + int(bottom)), fill)
    canvas.paste(img, (int(left), int(top)))
    canvas.save(out)
    return out


def image_size(path: Path) -> tuple[int, int]:
    with Image.open(path) as im:
        return im.size


def fit_size(w: int, h: int, megapixels: float, step: int = 32) -> tuple[int, int]:
    """Keep the shape, scale to about this many megapixels, both sides a multiple of step."""
    scale = (megapixels * 1_000_000 / max(w * h, 1)) ** 0.5
    return max(step, round(w * scale / step) * step), max(step, round(h * scale / step) * step)


# ------------------------------------------------------------------ ffmpeg

def ffmpeg_exe(app=None, name: str = "ffmpeg") -> str:
    if app is not None:
        own = app.paths.tools / "ffmpeg" / (name + (".exe" if sys.platform == "win32" else ""))
        if own.is_file():
            return str(own)
    found = shutil.which(name)
    if not found:
        raise PlainError(f"{name} isn't installed, so sound and video can't be put together.", "no_ffmpeg")
    return found


def run_ffmpeg(app, args: list[str], timeout: float = 3600) -> None:
    cmd = [ffmpeg_exe(app), "-hide_banner", "-loglevel", "error", "-y", *args]
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, creationflags=NO_WINDOW)
    if proc.returncode != 0:
        raise PlainError("ffmpeg couldn't make the file.", "ffmpeg_failed", fix=proc.stderr[-400:])


def probe(app, path: Path) -> dict:
    """Length (s), size, frames per second and whether there is sound."""
    cmd = [ffmpeg_exe(app, "ffprobe"), "-v", "error", "-show_entries",
           "format=duration:stream=codec_type,width,height,r_frame_rate", "-of", "json", str(path)]
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=120, creationflags=NO_WINDOW)
    if proc.returncode != 0:
        raise PlainError("That file can't be read as sound or video.", "probe_failed")
    data = json.loads(proc.stdout or "{}")
    out = {"duration": float((data.get("format") or {}).get("duration") or 0), "audio": False, "video": False}
    for s in data.get("streams", []):
        if s.get("codec_type") == "audio":
            out["audio"] = True
        if s.get("codec_type") == "video" and not out["video"]:
            out["video"] = True
            out["width"], out["height"] = s.get("width"), s.get("height")
            num, _, den = str(s.get("r_frame_rate", "0/1")).partition("/")
            out["fps"] = round(float(num) / float(den or 1), 3) if float(den or 1) else 0
    return out


def last_frame(app, video: Path, out: Path) -> Path:
    """The final frame of a clip, as a picture (to carry a video on from where it stops)."""
    run_ffmpeg(app, ["-sseof", "-0.25", "-i", str(video), "-update", "1", "-frames:v", "1", str(out)])
    if not out.is_file():
        run_ffmpeg(app, ["-i", str(video), "-vf", "reverse", "-frames:v", "1", str(out)])
    return out


def sample_frames(app, video: Path, folder: Path, n: int = 5) -> list[Path]:
    """n frames spread over the clip (for the face check and the preview strip)."""
    folder.mkdir(parents=True, exist_ok=True)
    dur = probe(app, video)["duration"] or 1.0
    frames = []
    for i in range(n):
        t = dur * (i + 0.5) / n
        f = folder / f"frame_{i:02d}.png"
        run_ffmpeg(app, ["-ss", f"{t:.3f}", "-i", str(video), "-frames:v", "1", str(f)])
        if f.is_file():
            frames.append(f)
    return frames


def poster(app, video: Path, out: Path, at: float = 0.0) -> Path:
    """One frame of a clip as a picture (the library thumbnail)."""
    run_ffmpeg(app, ["-ss", f"{at:.3f}", "-i", str(video), "-frames:v", "1", str(out)])
    return out


def fit_filter(width: int, height: int, fit: str = "bars") -> str:
    """'bars' fits the whole picture inside the frame with black bars; 'fill' fills the frame and crops the
    sides (or top and bottom) evenly."""
    if fit == "fill":
        return (f"scale={width}:{height}:force_original_aspect_ratio=increase,"
                f"crop={width}:{height}:(iw-{width})/2:(ih-{height})/2")
    return f"scale={width}:{height}:force_original_aspect_ratio=decrease,pad={width}:{height}:(ow-iw)/2:(oh-ih)/2"


def normalise_clip(app, src: Path, out: Path, width: int, height: int, fps: int = 24, fit: str = "bars",
                   length: float | None = None) -> Path:
    """Same size, frame rate and sound format for every clip, so clips join without glitches.
    Clips without sound get silence; pictures are fitted inside the frame (black bars, or filled and cropped).
    length: only the first so many seconds (a video carried on from a point before its end)."""
    info = probe(app, src)
    vf = f"{fit_filter(width, height, fit)},setsar=1,fps={fps},format=yuv420p"
    args = (["-t", f"{length:.3f}"] if length else []) + ["-i", str(src)]
    if not info["audio"]:
        args += ["-f", "lavfi", "-i", "anullsrc=channel_layout=stereo:sample_rate=48000"]
    args += ["-vf", vf, "-map", "0:v:0", "-map", "0:a:0" if info["audio"] else "1:a:0",
             "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-c:a", "aac", "-ar", "48000", "-ac", "2",
             "-shortest", str(out)]
    run_ffmpeg(app, args)
    return out


def join_clips(app, clips: list[Path], out: Path, work: Path, width: int | None = None, height: int | None = None,
               lengths: list | None = None) -> Path:
    """Clips one after another in one file (size taken from the first clip unless given). lengths: how much of
    each clip to use from its start (None for all of it)."""
    if not clips:
        raise PlainError("There are no clips to join.", "no_clips")
    work.mkdir(parents=True, exist_ok=True)
    if not (width and height):
        first = probe(app, clips[0])
        width, height = int(first.get("width") or 832) // 2 * 2, int(first.get("height") or 480) // 2 * 2
    lengths = list(lengths or []) + [None] * len(clips)
    parts = [normalise_clip(app, c, work / f"part_{k:03d}.mp4", width, height, length=lengths[k]) for k, c in enumerate(clips)]
    listing = work / "clips.txt"
    listing.write_text("".join(f"file '{p.as_posix()}'\n" for p in parts), encoding="utf-8")
    run_ffmpeg(app, ["-f", "concat", "-safe", "0", "-i", str(listing), "-c", "copy", str(out)])
    return out


_MAJOR: dict[str, int] = {}


def ffmpeg_major(app=None) -> int:
    """ffmpeg's major version (a long filter graph is passed from a file differently from 7 on)."""
    import re
    exe = ffmpeg_exe(app)
    if exe not in _MAJOR:
        try:
            out = subprocess.run([exe, "-version"], capture_output=True, text=True, timeout=30,
                                 creationflags=NO_WINDOW).stdout
            m = re.search(r"ffmpeg version n?(\d+)", out)
            _MAJOR[exe] = int(m.group(1)) if m else 7
        except (OSError, subprocess.SubprocessError):
            _MAJOR[exe] = 7
    return _MAJOR[exe]


def filter_script_args(app, path: Path) -> list[str]:
    return ["-/filter_complex", str(path)] if ffmpeg_major(app) >= 7 else ["-filter_complex_script", str(path)]


def has_audio(app, path: Path) -> bool:
    try:
        return bool(probe(app, path).get("audio"))
    except PlainError:
        return False


def replace_audio(app, video: Path, audio: Path | None, out: Path) -> Path:
    """The same picture with another sound under it (None: no sound)."""
    if audio is None:
        run_ffmpeg(app, ["-i", str(video), "-map", "0:v:0", "-c:v", "copy", "-an", str(out)])
    else:
        run_ffmpeg(app, ["-i", str(video), "-i", str(audio), "-map", "0:v:0", "-map", "1:a:0", "-c:v", "copy",
                         "-c:a", "aac", "-ar", "48000", "-ac", "2", "-shortest", str(out)])
    return out

