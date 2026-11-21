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


def voice(job: dict) -> dict:
    import torch
    import torchaudio
    from chatterbox.mtl_tts import ChatterboxMultilingualTTS
    device = "cuda" if torch.cuda.is_available() else "cpu"
    model = ChatterboxMultilingualTTS.from_local(job["model_dir"], device)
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


def transcribe(job: dict) -> dict:
    from faster_whisper import WhisperModel
    try:
        model = WhisperModel(job["model_dir"], device="cuda", compute_type="float16")
    except Exception:  # noqa: BLE001 — no CUDA: the processor works too, slower
        model = WhisperModel(job["model_dir"], device="cpu", compute_type="int8")
    segs, info = model.transcribe(job["audio"], vad_filter=True, language=job.get("language") or None)
    out = [{"start": round(s.start, 3), "end": round(s.end, 3), "text": s.text.strip()} for s in segs]
    return {"ok": True, "segments": out, "language": info.language}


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
