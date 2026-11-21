"""Runs inside Vyru's audio environment (python\\audio: torch, Chatterbox, faster-whisper),
started by Vyru for one job and closed afterwards, so the card is free again.

    python audio_worker.py <job.json>

The job file says what to do; the result is written to job["result_file"]:
  {"task": "voice", "text": ..., "language": "en", "sample": <wav or "">, "model_dir": ..., "out": <wav>}
  {"task": "transcribe", "audio": <file>, "model_dir": ..., "language": "" (auto)}
Only this PC's files are read and written; nothing goes online (models load from their folders).
"""
from __future__ import annotations

import json
import os
import re
import sys
import traceback

os.environ.setdefault("HF_HUB_OFFLINE", "1")
os.environ.setdefault("TRANSFORMERS_OFFLINE", "1")


def sentences(text: str, limit: int = 280) -> list[str]:
    parts, out = re.split(r"(?<=[.!?…])\s+", text.strip()), []
    for p in parts:
        while len(p) > limit:
            cut = p.rfind(",", 0, limit)
            cut = cut if cut > 40 else limit
            out.append(p[:cut + 1].strip())
            p = p[cut + 1:]
        if p.strip():
            out.append(p.strip())
    return out


def load_multilingual(ckpt_dir: str, device: str):
    """Chatterbox Multilingual from its folder. The installed package (0.1.7) names the files of the V2
    release; the V3 release (what Vyru installs) ships them as safetensors under new names, so both are
    looked for here and loaded into the same model."""
    from pathlib import Path

    import torch
    from safetensors.torch import load_file
    from chatterbox import mtl_tts as m
    d = Path(ckpt_dir)

    def state(*names):
        for n in names:
            f = d / n
            if f.is_file():
                return load_file(str(f)) if f.suffix == ".safetensors" else torch.load(f, map_location="cpu", weights_only=True)
        raise FileNotFoundError(" or ".join(names))
    ve = m.VoiceEncoder()
    ve.load_state_dict(state("ve.pt", "ve.safetensors"))
    ve.to(device).eval()
    t3 = m.T3(m.T3Config.multilingual())
    t3_state = state("t3_mtl23ls_v3.safetensors", "t3_mtl23ls_v2.safetensors")
    if "model" in t3_state:
        t3_state = t3_state["model"][0]
    t3.load_state_dict(t3_state)
    t3.to(device).eval()
    s3 = m.S3Gen()
    res = s3.load_state_dict(state("s3gen.pt", "s3gen_v3.safetensors", "s3gen.safetensors"), strict=False)
    computed = {"tokenizer._mel_filters", "tokenizer.window"}   # buffers the model computes itself
    if set(res.missing_keys) - computed or res.unexpected_keys:
        raise RuntimeError(f"S3Gen weights don't fit: missing {list(set(res.missing_keys) - computed)[:5]}, "
                           f"unexpected {list(res.unexpected_keys)[:5]}")
    s3.to(device).eval()
    tok = d / "grapheme_mtl_merged_expanded_v1.json"
    tokenizer = m.MTLTokenizer(str(tok))
    conds = m.Conditionals.load(d / "conds.pt", map_location="cpu").to(device) if (d / "conds.pt").is_file() else None
    return m.ChatterboxMultilingualTTS(t3, s3, ve, tokenizer, device, conds=conds)


def voice(job: dict) -> dict:
    import torch
    import torchaudio
    device = "cuda" if torch.cuda.is_available() else "cpu"
    model = load_multilingual(job["model_dir"], device)
    pieces = []
    gap = torch.zeros(1, int(model.sr * 0.25))
    for k, s in enumerate(sentences(job["text"])):
        kw = {"language_id": job.get("language") or "en", "exaggeration": float(job.get("exaggeration", 0.5)),
              "cfg_weight": float(job.get("cfg_weight", 0.5))}
        if job.get("sample"):
            kw["audio_prompt_path"] = job["sample"]
        wav = model.generate(s, **kw).detach().cpu()
        if wav.dim() == 1:
            wav = wav.unsqueeze(0)
        pieces += ([gap] if k else []) + [wav]
    audio = torch.cat(pieces, dim=1)
    torchaudio.save(job["out"], audio, model.sr)
    return {"ok": True, "file": job["out"], "seconds": round(audio.shape[1] / model.sr, 2), "device": device}


def read_wav16k(path: str):
    """The 16 kHz mono wav Vyru made with ffmpeg, as the float array faster-whisper takes. Reading it here
    keeps faster-whisper away from its own PyAV decoding, which breaks with newer PyAV versions."""
    import wave

    import numpy as np
    with wave.open(path, "rb") as w:
        if w.getsampwidth() != 2 or w.getnchannels() != 1 or w.getframerate() != 16000:
            raise ValueError("expected 16 kHz mono 16-bit audio")
        data = w.readframes(w.getnframes())
    return np.frombuffer(data, dtype="<i2").astype(np.float32) / 32768.0


def _cuda_libraries_from_torch() -> None:
    """faster-whisper's engine looks for CUDA 12's cuBLAS and cuDNN 9 by name; the audio environment's torch
    already carries both, so they are found there instead of needing a separate CUDA install."""
    try:
        import torch
    except ImportError:
        return
    lib = os.path.join(os.path.dirname(torch.__file__), "lib")
    if os.path.isdir(lib):
        os.environ["PATH"] = lib + os.pathsep + os.environ.get("PATH", "")
        if hasattr(os, "add_dll_directory"):
            os.add_dll_directory(lib)


def transcribe(job: dict) -> dict:
    _cuda_libraries_from_torch()
    from faster_whisper import WhisperModel
    audio = read_wav16k(job["audio"])
    lang = job.get("language") or None
    for device, compute in (("cuda", "float16"), ("cpu", "int8")):   # the processor works too, slower
        try:
            model = WhisperModel(job["model_dir"], device=device, compute_type=compute)
            segs, info = model.transcribe(audio, vad_filter=True, language=lang)
            out = [{"start": round(s.start, 3), "end": round(s.end, 3), "text": s.text.strip()} for s in segs]
            return {"ok": True, "segments": out, "language": info.language, "device": device}
        except (RuntimeError, OSError, ValueError) as e:
            if device == "cpu":
                raise
            first_error = f"{type(e).__name__}: {str(e)[:200]}"
            del e
    raise RuntimeError(first_error)


TASKS = {"voice": voice, "transcribe": transcribe}


def main(path: str) -> int:
    with open(path, encoding="utf-8") as f:
        job = json.load(f)
    try:
        result = TASKS[job["task"]](job)
    except Exception as e:  # noqa: BLE001 — reported back to Vyru in plain form
        result = {"ok": False, "error": f"{type(e).__name__}: {str(e)[:400]}", "trace": traceback.format_exc()[-1500:]}
    with open(job["result_file"], "w", encoding="utf-8") as f:
        json.dump(result, f)
    return 0 if result.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1]))
