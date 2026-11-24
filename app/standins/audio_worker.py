"""Stand-in for Vyru's audio environment: answers like audio_worker.py without torch or models."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from app.standins import sample_wav  # noqa: E402


def main(path):
    job = json.loads(Path(path).read_text(encoding="utf-8"))
    if job.get("text") == "FAIL":
        result = {"ok": False, "error": "RuntimeError: made-up failure"}
    elif job["task"] == "speech_spans":   # made-up: speech in the first half of whatever it's given
        import wave
        with wave.open(job["audio"], "rb") as w:
            secs = w.getnframes() / float(w.getframerate())
        result = {"ok": True, "spans": [[0.0, round(secs / 2, 3)]], "seconds": round(secs, 3)}
    elif job["task"] == "voice_lines":
        results = []
        for ln in job["lines"]:
            Path(ln["out"]).write_bytes(sample_wav(1.0 + len(ln["text"]) / 40, 24000))
            results.append({"ok": True, "file": ln["out"], "seconds": 1.0, "device": "standin",
                            "checks": [{"sentence": ln["text"][:120], "match": 1.0, "heard": ln["text"][:160],
                                        "cut_s": 0.0, "tries": 1}]})
        result = {"ok": True, "results": results, "device": "standin", "listened": bool(job.get("check_model_dir")),
                  "workers": 1}
        if any(ln["text"] == "FAIL" for ln in job["lines"]):
            result = {"ok": False, "error": "RuntimeError: made-up failure"}
    elif job["task"] == "voice":
        Path(job["out"]).write_bytes(sample_wav(1.0 + len(job["text"]) / 40, 24000))
        result = {"ok": True, "file": job["out"], "seconds": 1.0, "device": "standin", "sample": job.get("sample", ""),
                  "listened": bool(job.get("check_model_dir")),
                  "checks": [{"sentence": job["text"][:120], "match": 1.0, "heard": job["text"][:160], "cut_s": 0.0,
                              "tries": 1}]}
    else:
        result = {"ok": True, "language": "en", "segments": [{"start": 0.0, "end": 0.8, "text": "Welcome to the made-up harbor."},
                                                             {"start": 0.9, "end": 1.6, "text": "Spoken here."}]}
    Path(job["result_file"]).write_text(json.dumps(result), encoding="utf-8")


if __name__ == "__main__":
    main(sys.argv[1])
