"""Runs inside Vyru's audio environment (python\\audio: torch, Chatterbox, faster-whisper),
started by Vyru for one job and closed afterwards, so the card is free again.

    python audio_worker.py <job.json>

The job file says what to do; the result is written to job["result_file"]:
  {"task": "voice", "text": ..., "language": "en", "sample": <wav or "">, "model_dir": ..., "out": <wav>}
  {"task": "voice_lines", "lines": [{"text": ..., "out": <wav>}, ...], the rest as for "voice"} — every line of one
      request with the voice model loaded once (it was loaded again for each line, code review of 24 Nov 2026)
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


def words_of(text: str) -> list[str]:
    """Words to compare what was said with what was written: lower case, no punctuation, British and
    American spellings made the same ("harbour" = "harbor")."""
    out = []
    for w in re.findall(r"[^\W_]+", text.lower()):
        w = re.sub(r"our(s?)$", r"or\1", w)
        w = re.sub(r"is(e|ed|es|ing)$", r"iz\1", w)
        out.append(w)
    return out


def match_speech(text: str, heard: list[tuple[str, float, float]]) -> tuple[float, float | None]:
    """How much of the line was heard (0..1), and where the last word of the line ends in the audio, so
    anything the voice model babbles after the line can be cut off."""
    import difflib
    want = words_of(text)
    got, ends = [], []
    for w, _start, end in heard:
        for piece in words_of(w):
            got.append(piece)
            ends.append(end)
    if not want:
        return 1.0, None
    sm = difflib.SequenceMatcher(a=want, b=got, autojunk=False)
    blocks = [b for b in sm.get_matching_blocks() if b.size]
    matched = sum(b.size for b in blocks)
    near = sum(1 for a in want if a not in got and any(difflib.SequenceMatcher(a=a, b=g).ratio() >= 0.8 for g in got))
    score = min(1.0, (matched + 0.5 * near) / len(want))
    last = blocks[-1] if blocks else None
    end = ends[last.b + last.size - 1] if last and last.a + last.size >= len(want) - 1 else None
    return round(score, 3), end


def _heard(whisper, wav, sr: int, language: str) -> list[tuple[str, float, float]]:
    import torchaudio
    mono = wav.mean(dim=0) if wav.dim() == 2 else wav
    arr = torchaudio.functional.resample(mono, sr, 16000).numpy().astype("float32")
    segs, _ = whisper.transcribe(arr, language=language or None, word_timestamps=True, vad_filter=False,
                                 condition_on_previous_text=False)
    return [(w.word, w.start, w.end) for seg in segs for w in (seg.words or [])]


def _load_whisper(model_dir: str | None):
    if not model_dir or not os.path.isdir(model_dir):
        return None
    _cuda_libraries_from_torch()
    try:
        from faster_whisper import WhisperModel
        try:
            return WhisperModel(model_dir, device="cuda", compute_type="float16")
        except Exception:  # noqa: BLE001
            return WhisperModel(model_dir, device="cpu", compute_type="int8")
    except Exception:  # noqa: BLE001 — speech can still be made without the listening check
        return None


def voice(job: dict) -> dict:
    """Each sentence is spoken, then listened to with faster-whisper: babble after the sentence is cut off,
    and a sentence that wasn't said right is spoken again (up to twice; the best take is kept)."""
    import torch
    device = "cuda" if torch.cuda.is_available() else "cpu"
    model = load_multilingual(job["model_dir"], device)
    whisper = _load_whisper(job.get("check_model_dir"))
    return _speak(model, whisper, job["text"], job["out"], job, device)


def voice_lines(job: dict) -> dict:
    """Every line of one request, the models loaded once; one wav per line."""
    import torch
    device = "cuda" if torch.cuda.is_available() else "cpu"
    model = load_multilingual(job["model_dir"], device)
    whisper = _load_whisper(job.get("check_model_dir"))
    results = [_speak(model, whisper, ln["text"], ln["out"], job, device) for ln in job["lines"]]
    return {"ok": True, "results": results, "device": device, "listened": bool(whisper)}


def _speak(model, whisper, text: str, out: str, job: dict, device: str) -> dict:
    import torch
    import torchaudio
    lang = job.get("language") or "en"
    pieces, checks = [], []
    gap = torch.zeros(1, int(model.sr * 0.25))
    for k, s in enumerate(sentences(text)):
        kw = {"language_id": lang, "exaggeration": float(job.get("exaggeration", 0.5)),
              "cfg_weight": float(job.get("cfg_weight", 0.5))}
        if job.get("sample"):
            kw["audio_prompt_path"] = job["sample"]
        best = None
        for attempt in range(3 if whisper else 1):
            wav = model.generate(s, **kw).detach().cpu()
            if wav.dim() == 1:
                wav = wav.unsqueeze(0)
            if not whisper:
                best = (1.0, wav, None, 0.0)
                break
            heard = _heard(whisper, wav, model.sr, lang)
            score, end = match_speech(s, heard)
            cut = 0.0
            if end is not None and end + 0.25 < wav.shape[1] / model.sr:
                keep = int((end + 0.2) * model.sr)
                cut = round(wav.shape[1] / model.sr - keep / model.sr, 2)
                wav = wav[:, :keep]
            take = (score, wav, " ".join(w for w, _, _ in heard).strip(), cut)
            if best is None or score > best[0]:
                best = take
            if score >= 0.85:
                break
        score, wav, heard_text, cut = best
        checks.append({"sentence": s[:120], "match": score, "heard": (heard_text or "")[:160], "cut_s": cut,
                       "tries": attempt + 1})
        pieces += ([gap] if k else []) + [wav]
    audio = torch.cat(pieces, dim=1)
    torchaudio.save(out, audio, model.sr)
    return {"ok": True, "file": out, "seconds": round(audio.shape[1] / model.sr, 2), "device": device,
            "checks": checks, "listened": bool(whisper)}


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


def speech_spans(job: dict) -> dict:
    """Where people speak in a sound (faster-whisper's own voice finder, on the processor; no speech model needed).
    Carry-on uses the rest as the video's background sound."""
    from faster_whisper.vad import VadOptions, get_speech_timestamps
    audio = read_wav16k(job["audio"])
    opts = VadOptions(min_silence_duration_ms=300, speech_pad_ms=200)
    try:
        found = get_speech_timestamps(audio, opts)
    except TypeError:   # older faster-whisper: options as words
        found = get_speech_timestamps(audio, vad_options=opts)
    return {"ok": True, "spans": [[round(t["start"] / 16000, 3), round(t["end"] / 16000, 3)] for t in found],
            "seconds": round(len(audio) / 16000, 3)}


TASKS = {"voice": voice, "voice_lines": voice_lines, "transcribe": transcribe, "speech_spans": speech_spans}


def serve_speech(model_dir: str) -> int:
    """The microphone's listener: the speech model is loaded once on the processor (never the graphics card) and
    each line on stdin names a 16 kHz wav to turn into text. One JSON line answers each."""
    from faster_whisper import WhisperModel
    model = WhisperModel(model_dir, device="cpu", compute_type="int8")
    print(json.dumps({"ready": True}), flush=True)
    for line in sys.stdin:
        try:
            ask = json.loads(line)
            segs, info = model.transcribe(read_wav16k(ask["audio"]), vad_filter=True, language=ask.get("language") or None)
            print(json.dumps({"ok": True, "text": " ".join(s.text.strip() for s in segs).strip(),
                              "language": info.language}), flush=True)
        except Exception as e:  # noqa: BLE001
            print(json.dumps({"ok": False, "error": f"{type(e).__name__}: {str(e)[:200]}"}), flush=True)
    return 0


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
    if len(sys.argv) > 2 and sys.argv[1] == "--speech":
        raise SystemExit(serve_speech(sys.argv[2]))
    raise SystemExit(main(sys.argv[1]))
