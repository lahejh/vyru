"""Approved downloads: fetched with resume, checked against a checksum, then
moved into place. Nothing here runs unless the setup step or the Models
screen calls it after your approval.

Sizes and checksums for Hugging Face files are read from Hugging Face's own
file list right before downloading, so what you approve is exact.
"""
from __future__ import annotations

import hashlib
import json
import os
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path

CHUNK = 1 << 20
USER_AGENT = "Vyru-setup"


@dataclass
class FileSpec:
    url: str
    dest: Path
    size: int | None = None
    sha256: str | None = None


@dataclass
class Item:
    number: int            # the number on the approval list
    name: str
    target: str            # "vyru" (inside C:\Vyru) or "comfy" (ComfyUI's models folder)
    folder: str            # sub-folder under the target
    licence: str
    repo: str = ""         # Hugging Face repo, files picked by file name
    files: tuple = ()      # file names (Hugging Face) or full URLs
    unzip: tuple = ()      # for zips: names of the members to keep (empty = keep all)
    part: str = "now"      # "now" or the build part that fetches it later
    specs: list[FileSpec] = field(default_factory=list)


CATALOG = [
    Item(4, "ffmpeg", "vyru", "tools/ffmpeg", "GPL",
         files=("https://www.gyan.dev/ffmpeg/builds/ffmpeg-release-essentials.zip",),
         unzip=("ffmpeg.exe", "ffprobe.exe")),
    Item(6, "Face match (realistic)", "vyru", "models/checks/face", "InsightFace: non-commercial research use",
         files=("https://github.com/deepinsight/insightface/releases/download/v0.7/buffalo_l.zip",),
         unzip=("det_10g.onnx", "w600k_r50.onnx")),
    Item(7, "Anime character match", "vyru", "models/checks/ccip", "MIT", repo="deepghs/ccip_onnx",
         files=("ccip-caformer-24-randaug-pruned/model_feat.onnx", "ccip-caformer-24-randaug-pruned/model_metrics.onnx",
                "ccip-caformer-24-randaug-pruned/metrics.json")),
    Item(8, "Anime person detector", "vyru", "models/checks/person", "MIT", repo="deepghs/anime_person_detection",
         files=("person_detect_v1.1_n/model.onnx", "person_detect_v1.1_n/threshold.json")),
    Item(9, "Prompt match (SigLIP 2 base, fp16)", "vyru", "models/checks/prompt", "Apache 2.0",
         repo="onnx-community/siglip2-base-patch16-224-ONNX",
         files=("onnx/vision_model_fp16.onnx", "onnx/text_model_fp16.onnx", "tokenizer.json", "preprocessor_config.json",
                "config.json")),
    Item(11, "People and object count", "vyru", "models/checks/dfine", "Apache 2.0",
         repo="onnx-community/dfine_m_coco-ONNX", files=("onnx/model.onnx", "config.json", "preprocessor_config.json")),
    Item(12, "Upscalers", "comfy", "upscale_models", "BSD-3",
         files=("https://github.com/xinntao/Real-ESRGAN/releases/download/v0.1.0/RealESRGAN_x4plus.pth",
                "https://github.com/xinntao/Real-ESRGAN/releases/download/v0.2.2.4/RealESRGAN_x4plus_anime_6B.pth")),
    Item(13, "Background removal", "comfy", "background_removal", "MIT", repo="Comfy-Org/BiRefNet",
         files=("background_removal/birefnet.safetensors",)),
    Item(14, "Character voices", "vyru", "models/voices/chatterbox", "MIT", repo="ResembleAI/chatterbox",
         files=("t3_mtl23ls_v3.safetensors", "s3gen_v3.safetensors", "ve.safetensors", "mtl_tokenizer.json",
                "grapheme_mtl_merged_expanded_v1.json", "Cangjie5_TC.json", "conds.pt", "tokenizer.json")),
    Item(15, "Speech model", "vyru", "models/speech/whisper-large-v3-turbo", "MIT",
         repo="mobiuslabsgmbh/faster-whisper-large-v3-turbo",
         files=("model.bin", "config.json", "preprocessor_config.json", "tokenizer.json", "vocabulary.json")),
    Item(17, "Sound effects", "comfy", "", "Stability AI Community (free for private use)",
         repo="Comfy-Org/stable-audio-3",
         files=("stable_audio_3_small_sfx.safetensors", "t5gemma_b_b_ul2.safetensors")),
]
# Item 10 (text reading, PP-OCR) needs no download: its models come inside the RapidOCR package (item 3).
# Item 18 (materials) is picked and fetched when its part is built; its exact files are shown then.


def _open(url: str, headers: dict | None = None, timeout: float = 60):
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, **(headers or {})})
    return urllib.request.urlopen(req, timeout=timeout)


def hf_tree(repo: str, opener=_open) -> list[dict]:
    """Hugging Face's own list of a repo's files, with exact sizes and (for big files) sha256."""
    url = f"https://huggingface.co/api/models/{repo}/tree/main?recursive=true"
    with opener(url) as r:
        return json.loads(r.read())


def resolve(item: Item, root: Path, comfy_models: Path | None, opener=_open) -> Item:
    """Fill item.specs with exact URLs, destinations, sizes and checksums."""
    base = (root if item.target == "vyru" else comfy_models)
    if base is None:
        raise ValueError("ComfyUI's models folder isn't set (System → Settings)")
    folder = Path(base) / item.folder
    item.specs = []
    if item.repo:
        tree = {e["path"]: e for e in hf_tree(item.repo, opener) if e.get("type") == "file"}
        by_name = {}
        for path, e in tree.items():
            by_name.setdefault(path.rsplit("/", 1)[-1], []).append(e)
        for wanted in item.files:
            entry = tree.get(wanted) or (by_name.get(wanted, [None])[0] if len(by_name.get(wanted, [])) == 1 else None)
            if entry is None:
                raise LookupError(f"{item.name}: {wanted} isn't in {item.repo} any more — the list needs a fresh look")
            sha = (entry.get("lfs") or {}).get("oid")
            sub = folder
            if item.target == "comfy" and not item.folder:  # sound effects: keep ComfyUI's own folders
                sub = Path(base) / entry["path"].rsplit("/", 1)[0] if "/" in entry["path"] else Path(base)
            url = f"https://huggingface.co/{item.repo}/resolve/main/{urllib.parse.quote(entry['path'])}"
            item.specs.append(FileSpec(url, sub / entry["path"].rsplit("/", 1)[-1], entry.get("size"), sha))
    else:
        for url in item.files:
            name = url.rsplit("/", 1)[-1]
            sha = None
            if "gyan.dev" in url:  # gyan publishes a checksum file next to each build
                try:
                    with opener(url + ".sha256") as r:
                        sha = r.read().decode().split()[0].strip().lower()
                except OSError:
                    sha = None
            size = None
            try:
                with opener(url, {"Range": "bytes=0-0"}) as r:
                    cr = r.headers.get("Content-Range", "")
                    size = int(cr.rsplit("/", 1)[1]) if "/" in cr else int(r.headers.get("Content-Length") or 0) or None
            except (OSError, ValueError):
                pass
            item.specs.append(FileSpec(url, folder / name, size, sha))
    return item


class ChecksumMismatch(IOError):
    pass


def download(spec: FileSpec, partial_dir: Path, opener=_open, progress=None) -> Path:
    """Download one file with resume; verify; move into place. Returns the final path."""
    spec.dest.parent.mkdir(parents=True, exist_ok=True)
    if spec.dest.exists() and (spec.size is None or spec.dest.stat().st_size == spec.size):
        if spec.sha256 is None or sha256_of(spec.dest) == spec.sha256:
            return spec.dest  # already installed
    partial_dir.mkdir(parents=True, exist_ok=True)
    part = partial_dir / (hashlib.sha1(spec.url.encode()).hexdigest()[:16] + ".part")
    have = part.stat().st_size if part.exists() else 0
    headers = {"Range": f"bytes={have}-"} if have else {}
    with opener(spec.url, headers, timeout=120) as r:
        if have and getattr(r, "status", 200) != 206:
            have = 0  # the server ignored the resume request: start over
        mode = "ab" if have else "wb"
        with open(part, mode) as out:
            done = have
            while True:
                chunk = r.read(CHUNK)
                if not chunk:
                    break
                out.write(chunk)
                done += len(chunk)
                if progress:
                    progress(done, spec.size)
    if spec.size is not None and part.stat().st_size != spec.size:
        raise IOError(f"{spec.dest.name}: got {part.stat().st_size} bytes, expected {spec.size}")
    if spec.sha256 and sha256_of(part) != spec.sha256:
        part.unlink()
        raise ChecksumMismatch(f"{spec.dest.name} didn't match its checksum and was thrown away")
    os.replace(part, spec.dest)
    return spec.dest


def sha256_of(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(CHUNK), b""):
            h.update(chunk)
    return h.hexdigest()


def keep_from_zip(zip_path: Path, members: tuple, dest: Path) -> list[Path]:
    """Take only the named files out of a downloaded zip (for example ffmpeg.exe), then delete the zip."""
    import shutil
    import zipfile
    out = []
    with zipfile.ZipFile(zip_path) as z:
        for info in z.infolist():
            name = info.filename.rsplit("/", 1)[-1]
            if info.is_dir() or (members and name not in members):
                continue
            target = dest / name
            with z.open(info) as src, open(target, "wb") as f:
                shutil.copyfileobj(src, f)
            out.append(target)
    zip_path.unlink()
    return out


def total_size(items: list[Item]) -> int:
    return sum(s.size or 0 for i in items for s in i.specs)


def human(n: int | None) -> str:
    if not n:
        return "size unknown"
    for unit in ("bytes", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{n:.0f} {unit}" if unit in ("bytes", "KB") else f"{n:.1f} {unit}"
        n /= 1024
    return str(n)
