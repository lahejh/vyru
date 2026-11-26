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

# Approved 22 Nov 2026 (the 30-item build): materials, lettering fonts, two realistic models, lip sync, counting.
MATERIALS = ("Wood097", "Wood099", "Marble012", "Travertine009", "Concrete034", "Plaster001", "Bricks105", "Tiles141",
             "Terrazzo013", "Metal049A", "Fabric086", "Leather037", "Carpet016", "Wicker010A")
CATALOG += [
    Item(19, "Materials starter set (ambientCG)", "vyru", "materials/starter", "CC0",
         files=tuple(f"https://ambientcg.com/get?file={m}_2K-JPG.zip" for m in MATERIALS), unzip=("*",)),
    Item(20, "Lettering fonts", "vyru", "fonts", "SIL Open Font License",
         files=("https://raw.githubusercontent.com/google/fonts/main/ofl/comicneue/ComicNeue-Bold.ttf",
                "https://raw.githubusercontent.com/google/fonts/main/ofl/bangers/Bangers-Regular.ttf")),
    Item(21, "Z-Image Turbo (realistic)", "comfy", "", "Apache 2.0", repo="Comfy-Org/z_image_turbo",
         files=("split_files/diffusion_models/z_image_turbo_int8_convrot.safetensors",
                "split_files/text_encoders/qwen_3_4b.safetensors", "split_files/vae/ae.safetensors")),
    Item(22, "FLUX.2 klein 4B (realistic)", "comfy", "diffusion_models", "Apache 2.0",
         repo="black-forest-labs/FLUX.2-klein-4b-fp8", files=("flux-2-klein-4b-fp8.safetensors",)),
    Item(23, "FLUX.2 VAE", "comfy", "", "Apache 2.0", repo="Comfy-Org/flux2-dev",
         files=("split_files/vae/flux2-vae.safetensors",)),
    Item(24, "LTX-2.3 talking (lip sync)", "comfy", "", "LTX-2 Community licence", repo="unsloth/LTX-2.3-GGUF",
         files=("distilled/ltx-2.3-22b-distilled-Q4_K_S.gguf",
                "text_encoders/ltx-2.3-22b-distilled_embeddings_connectors.safetensors",
                "vae/ltx-2.3-22b-distilled_video_vae.safetensors", "vae/ltx-2.3-22b-distilled_audio_vae.safetensors")),
    Item(25, "LTX-2.3 text reader (Gemma 3 12B)", "comfy", "text_encoders", "Gemma terms",
         repo="unsloth/gemma-3-12b-it-qat-GGUF", files=("gemma-3-12b-it-qat-Q4_K_M.gguf",)),
    Item(26, "Rhubarb Lip Sync (mouth shapes)", "vyru", "tools/rhubarb", "MIT",
         files=("https://github.com/DanielSWolf/rhubarb-lip-sync/releases/download/v1.14.0/Rhubarb-Lip-Sync-1.14.0-Windows.zip",),
         unzip=("*",)),
    Item(27, "Counting any kind of thing (Grounding DINO tiny)", "vyru", "models/checks/gdino", "Apache 2.0",
         repo="onnx-community/grounding-dino-tiny-ONNX",
         files=("onnx/model.onnx", "tokenizer.json", "config.json", "preprocessor_config.json")),
]
# Approved 24 Nov 2026 (the user, by voice): Wan 2.2 TI2V 5B beside MiniMax H3, to compare and choose.
CATALOG += [
    Item(28, "Wan 2.2 TI2V 5B (video)", "comfy", "", "Apache 2.0", repo="Comfy-Org/Wan_2.2_ComfyUI_Repackaged",
         files=("split_files/diffusion_models/wan2.2_ti2v_5B_fp16.safetensors", "split_files/vae/wan2.2_vae.safetensors")),
    Item(29, "Wan text reader (umT5 XXL, fp8)", "comfy", "", "Apache 2.0", repo="Comfy-Org/Wan_2.1_ComfyUI_repackaged",
         files=("split_files/text_encoders/umt5_xxl_fp8_e4m3fn_scaled.safetensors",)),
]
# Approved 25 Nov 2026 (the user): MiniMax H3's reference-to-video model, for the characters build's tests (up to 9
# reference pictures and 3 reference videos). The same repo and licence as the installed H3; its text reader and VAEs
# are already here. ComfyUI's R2V example runs it without the turbo LoRA (20 steps), so the LoRA isn't fetched.
CATALOG += [
    Item(30, "MiniMax H3 reference to video (ref2va)", "comfy", "", "MiniMax H3 community licence",
         repo="Comfy-Org/MiniMax-H3", files=("diffusion_models/minimax_h3_ref2va_pruned_int8_convrot.safetensors",)),
]
# Approved 26 Nov 2026 (the user): LightX2V's official 8-step speed-up LoRA for ref2va (keep faces), ComfyUI layout,
# 20 steps down to 8. Same MiniMax H3 community licence. The 4-step one was skipped (reported artifacts in fight scenes).
CATALOG += [
    Item(31, "MiniMax H3 keep-faces speed-up (ref2va turbo LoRA, 8 steps)", "comfy", "loras",
         "MiniMax H3 community licence", repo="lightx2v/Minimax-h3-Turbo",
         files=("minimax_h3_ref2v_turbo_8step_v1.1_768p_comfyui_bf16.safetensors",)),
]
# where a repo's own folders map onto ComfyUI's (files kept in ComfyUI's folder of that name)
COMFY_FOLDERS = {"split_files/diffusion_models": "diffusion_models", "split_files/text_encoders": "text_encoders",
                 "split_files/vae": "vae", "distilled": "unet", "text_encoders": "text_encoders", "vae": "vae"}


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
            if item.target == "comfy" and not item.folder:  # keep ComfyUI's own folders
                parent = entry["path"].rsplit("/", 1)[0] if "/" in entry["path"] else ""
                sub = Path(base) / COMFY_FOLDERS.get(parent, parent) if parent else Path(base)
            url = f"https://huggingface.co/{item.repo}/resolve/main/{urllib.parse.quote(entry['path'])}"
            item.specs.append(FileSpec(url, sub / entry["path"].rsplit("/", 1)[-1], entry.get("size"), sha))
    else:
        for url in item.files:
            name = url.rsplit("=", 1)[-1] if "?file=" in url else url.rsplit("/", 1)[-1]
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


def unzipped(spec: FileSpec) -> bool:
    """A zip that is kept whole ('*') counts as installed once its own folder has files."""
    folder = spec.dest.parent / spec.dest.stem
    return folder.is_dir() and any(folder.iterdir())


def found_elsewhere(spec: FileSpec, search: Path | None) -> Path | None:
    """The same file (same name and size) already somewhere under ComfyUI's models folder (or Vyru's own)."""
    if not search or not Path(search).is_dir():
        return None
    for p in Path(search).rglob(spec.dest.name):
        if p.is_file() and (spec.size is None or p.stat().st_size == spec.size):
            return p
    return None


def keep_from_zip(zip_path: Path, members: tuple, dest: Path) -> list[Path]:
    """Take only the named files out of a downloaded zip (for example ffmpeg.exe), then delete the zip.
    members ('*',) keeps everything, in a folder named after the zip."""
    import shutil
    import zipfile
    out = []
    whole = members == ("*",)
    if whole:
        dest = dest / zip_path.stem
        dest.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(zip_path) as z:
        for info in z.infolist():
            name = info.filename.rsplit("/", 1)[-1]
            if info.is_dir() or (members and not whole and name not in members):
                continue
            target = dest / (info.filename if whole else name)
            target.parent.mkdir(parents=True, exist_ok=True)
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
