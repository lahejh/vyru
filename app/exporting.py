"""Export presets. Webtoon slices follow Manhwa Studio 1.0: an 800 px wide strip,
200 px between panels, cut into 800×1280 pieces for upload. A storyboarded chapter gets its
speech bubbles lettered in (story/lettering.py)."""
from __future__ import annotations

from pathlib import Path


def webtoon_slices(panels: list[str], folder: Path, width: int = 800, height: int = 1280, gap: int = 200,
                   background=(255, 255, 255), quality: int = 92) -> list[Path]:
    from PIL import Image  # Pillow is part of Vyru's environment
    scaled = []
    for p in panels:
        with Image.open(p) as im:
            im = im.convert("RGB")
            h = round(im.height * width / im.width)
            scaled.append(im.resize((width, h), Image.LANCZOS))
    total = sum(im.height for im in scaled) + gap * max(len(scaled) - 1, 0)
    strip = Image.new("RGB", (width, total), background)
    y = 0
    for im in scaled:
        strip.paste(im, (0, y))
        y += im.height + gap
    return save_slices(strip, folder, height, quality, background)


def save_slices(strip, folder: Path, height: int = 1280, quality: int = 92, background=(255, 255, 255)) -> list[Path]:
    """Cut a finished strip into pieces of the platform's height (800×1280 by default)."""
    from PIL import Image
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    width, total = strip.size
    files = []
    for i, top in enumerate(range(0, total, height), 1):
        piece = Image.new("RGB", (width, height), background)
        piece.paste(strip.crop((0, top, width, min(top + height, total))), (0, 0))
        path = folder / f"{i:03d}.jpg"
        piece.save(path, "JPEG", quality=quality, optimize=True)
        files.append(path)
    return files
