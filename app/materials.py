"""Materials from a photo of any surface: straightened, shadows and lighting
evened out, made to tile without seams, surface maps worked out (normal and
roughness), at the real-world size you confirm, with a finish (matte, satin,
honed or polished) that sets how it reflects light in renders."""
from __future__ import annotations

from pathlib import Path

from .db import loads

import cv2
import numpy as np
from PIL import Image

FINISHES = {"matte": 0.85, "satin": 0.45, "honed": 0.3, "polished": 0.06}


def _read(path: Path) -> np.ndarray:
    img = cv2.imdecode(np.fromfile(str(path), dtype=np.uint8), cv2.IMREAD_COLOR)
    if img is None:
        raise ValueError("not a picture")
    return img


def _write(path: Path, img: np.ndarray) -> Path:
    ok, buf = cv2.imencode(".png", img)
    buf.tofile(str(path))
    return path


def straighten(img: np.ndarray, corners=None, aspect: float = 1.0, side: int = 1024) -> np.ndarray:
    """Four corners (fractions, clockwise from top-left) -> a flat, square-on picture; without corners the
    middle square of the photo is used."""
    h, w = img.shape[:2]
    out_w, out_h = (side, int(side / aspect)) if aspect >= 1 else (int(side * aspect), side)
    if corners and len(corners) == 4:
        src = np.float32([[float(x) * w, float(y) * h] for x, y in corners])
        dst = np.float32([[0, 0], [out_w, 0], [out_w, out_h], [0, out_h]])
        return cv2.warpPerspective(img, cv2.getPerspectiveTransform(src, dst), (out_w, out_h), flags=cv2.INTER_LANCZOS4)
    s = min(w, h)
    crop = img[(h - s) // 2:(h - s) // 2 + s, (w - s) // 2:(w - s) // 2 + s]
    return cv2.resize(crop, (out_w, out_h), interpolation=cv2.INTER_AREA)


def even_light(img: np.ndarray) -> np.ndarray:
    """Divide out large, soft changes of brightness (shadows, a lamp's falloff), keep colour and detail."""
    f = img.astype(np.float32) + 1.0
    lum = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY).astype(np.float32) + 1.0
    sigma = max(img.shape[:2]) / 8
    low = cv2.GaussianBlur(lum, (0, 0), sigma)
    out = f * (low.mean() / low)[..., None]
    return np.clip(out, 0, 255).astype(np.uint8)


def seamless(img: np.ndarray) -> np.ndarray:
    """Blend the picture with itself shifted by half, weighted so every edge meets its opposite edge."""
    h, w = img.shape[:2]
    shifted = np.roll(np.roll(img, h // 2, axis=0), w // 2, axis=1).astype(np.float32)
    wy = 1 - np.abs(np.linspace(-1, 1, h, dtype=np.float32))
    wx = 1 - np.abs(np.linspace(-1, 1, w, dtype=np.float32))
    weight = np.clip(np.outer(wy, wx) * 2.0, 0, 1)[..., None]
    return np.clip(img.astype(np.float32) * weight + shifted * (1 - weight), 0, 255).astype(np.uint8)


def normal_map(img: np.ndarray, strength: float = 2.0) -> np.ndarray:
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY).astype(np.float32) / 255.0
    height = cv2.GaussianBlur(gray, (0, 0), 1.2)
    # gradients that wrap around the edges (np.roll), so the normal map tiles like the colour map
    dx = (np.roll(height, -1, axis=1) - np.roll(height, 1, axis=1)) * 2.0
    dy = (np.roll(height, -1, axis=0) - np.roll(height, 1, axis=0)) * 2.0
    n = np.dstack([-dx * strength, -dy * strength, np.ones_like(height)])
    n /= np.linalg.norm(n, axis=2, keepdims=True)
    rgb = ((n + 1) * 127.5).astype(np.uint8)
    return rgb[..., ::-1]   # stored as BGR for OpenCV: normal maps read as RGB (x, y, z)


def roughness_map(img: np.ndarray, finish: str) -> np.ndarray:
    base = FINISHES.get(finish, 0.45)
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY).astype(np.float32) / 255.0
    local = cv2.GaussianBlur(np.abs(gray - cv2.GaussianBlur(gray, (0, 0), 4)), (0, 0), 2)
    rough = np.clip(base + (local - local.mean()) * 1.5, 0.02, 1.0)
    return (rough * 255).astype(np.uint8)


def tiled_preview(albedo: np.ndarray, n: int = 3, side: int = 768) -> np.ndarray:
    tile = cv2.resize(albedo, (side // n, side // n), interpolation=cv2.INTER_AREA)
    return np.tile(tile, (n, n, 1))


def seam_error(img: np.ndarray) -> float:
    """How much opposite edges differ, compared with how much neighbouring rows and columns differ inside the
    picture: about 1.0 means the seam is as invisible as any other line of the texture."""
    f = img.astype(np.float32)
    edge = (np.abs(f[0] - f[-1]).mean() + np.abs(f[:, 0] - f[:, -1]).mean()) / 2
    inside = (np.abs(np.diff(f, axis=0)).mean() + np.abs(np.diff(f, axis=1)).mean()) / 2 + 1e-6
    return float(edge / inside)


def from_photo(src: Path, out_dir: Path, finish: str = "satin", corners=None, aspect: float = 1.0) -> dict:
    out_dir.mkdir(parents=True, exist_ok=True)
    flat = straighten(_read(src), corners, aspect)
    albedo = seamless(even_light(flat))
    files = {"albedo": _write(out_dir / "albedo.png", albedo),
             "normal": _write(out_dir / "normal.png", normal_map(albedo)),
             "roughness": _write(out_dir / "roughness.png", roughness_map(albedo, finish)),
             "image": _write(out_dir / "preview.png", tiled_preview(albedo))}
    return {"files": {k: str(v) for k, v in files.items()}, "seam_before": round(seam_error(flat), 2),
            "seam_after": round(seam_error(albedo), 2), "size_px": list(albedo.shape[1::-1])}


def average_colour(path: Path) -> list[float]:
    with Image.open(path) as im:
        r, g, b = im.convert("RGB").resize((1, 1), Image.BOX).getpixel((0, 0))
    return [round(r / 255, 3), round(g / 255, 3), round(b / 255, 3)]


# ------------------------------------------------------------------ the free starter set (ambientCG, CC0)
STARTER = {   # asset id -> (name, finish, real size of one tile in mm, a guess you can change)
    "Wood097": ("Wood, smooth", "satin", 1000), "Wood099": ("Wood, patterned", "satin", 1000),
    "Marble012": ("Marble", "polished", 1000), "Travertine009": ("Travertine", "honed", 1000),
    "Concrete034": ("Concrete", "matte", 2000), "Plaster001": ("Plaster", "matte", 2000),
    "Bricks105": ("Bricks", "matte", 1500), "Tiles141": ("Tiles", "polished", 1000),
    "Terrazzo013": ("Terrazzo", "honed", 1000), "Metal049A": ("Metal, clean silver", "satin", 1000),
    "Fabric086": ("Fabric", "matte", 500), "Leather037": ("Leather", "satin", 500),
    "Carpet016": ("Carpet, beige wool", "matte", 1000), "Wicker010A": ("Wicker", "matte", 500),
}
ROLES = {"Color": "albedo", "NormalGL": "normal", "Roughness": "roughness", "Metalness": "metalness",
         "AmbientOcclusion": "occlusion", "Displacement": "height"}


def import_starter(app) -> list[str]:
    """Adds the downloaded starter materials (C:\\Vyru\\materials\\starter) to the library once each."""
    base = Path(app.paths.root) / "materials" / "starter"
    if not base.is_dir():
        return []
    # every starter material ever added counts, also one in Recently deleted or deleted for good: a material you
    # took out never comes back by itself when Vyru starts
    have = {(loads(r["data"], {}) or {}).get("asset") for r in app.db.query(
        "SELECT data FROM items WHERE kind='material' AND tags LIKE '%\"starter\"%'")}
    have |= set(app.settings.get("starter_removed") or [])
    added = []
    for folder in sorted(base.iterdir()):
        asset = folder.name.split("_")[0]
        if not folder.is_dir() or asset in have or asset not in STARTER:
            continue
        files = {}
        for f in folder.rglob("*.jpg"):
            for key, role in ROLES.items():
                if f.stem.endswith("_" + key):
                    files[role] = [str(f)]
        if "albedo" not in files:
            continue
        name, finish, size_mm = STARTER[asset]
        mid = app.library.add("material", name, data={"size_mm": size_mm, "size_guess": True, "finish": finish,
                                                      "source": "ambientCG (CC0)", "asset": asset,
                                                      "colour": average_colour(Path(files["albedo"][0]))},
                              tags=["material", "starter", finish])
        for role, fs in {**files, "image": files["albedo"]}.items():
            app.library.set_files(mid, role, fs)
        added.append(mid)
    return added
