"""The measuring models behind the quality checks.

Small ONNX models in models\\checks\\, loaded on first use and let go after each
job step. They run on the processor by default, so the card stays with ComfyUI
between a drawing and its redraw (no handover, no reloading MOSS); the setting
"Checks run on" can move them to the card through DirectML instead.

Nothing here goes online: text reading uses the models that come inside the
RapidOCR package, and every other model is an approved download (items 6–11).
"""
from __future__ import annotations

import gc
import threading
import time
from pathlib import Path

# name -> (folder under models\checks, file, approval-list item)
FILES = {
    "face_detect": ("face", "det_10g.onnx", 6),
    "face_embed": ("face", "w600k_r50.onnx", 6),
    "ccip_feat": ("ccip", "model_feat.onnx", 7),
    "ccip_metrics": ("ccip", "model_metrics.onnx", 7),
    "person": ("person", "model.onnx", 8),
    "prompt_image": ("prompt", "vision_model_fp16.onnx", 9),
    "prompt_text": ("prompt", "text_model_fp16.onnx", 9),
    "objects": ("dfine", "model.onnx", 11),
    "things": ("gdino", "model.onnx", 27),   # any kind of thing, named in words (Grounding DINO tiny)
}
PROMPT_TOKENIZER = ("prompt", "tokenizer.json")


class ModelMissing(RuntimeError):
    def __init__(self, name: str):
        folder, file, item = FILES.get(name, ("?", name, 0))
        super().__init__(f"{file} isn't installed (item {item} on the approval list)")
        self.name, self.item = name, item


class ModelStore:
    def __init__(self, folder: Path, device: str = "cpu", threads: int | None = None):
        self.folder = Path(folder)
        self.device = device
        self.threads = threads
        self._sessions: dict = {}
        self._ocr = None
        self._tokenizer = None
        self._lock = threading.RLock()
        self.cache: dict = {}            # reference features, kept until release()
        self.load_seconds: dict[str, float] = {}

    # ------------------------------------------------------------ what's here
    def path(self, name: str) -> Path:
        folder, file, _ = FILES[name]
        return self.folder / folder / file

    def has(self, *names: str) -> bool:
        return all(self.path(n).is_file() for n in names)

    def has_ocr(self) -> bool:
        try:
            import rapidocr  # noqa: F401
            return True
        except ImportError:
            return False

    def has_tokenizer(self) -> bool:
        return (self.folder / PROMPT_TOKENIZER[0] / PROMPT_TOKENIZER[1]).is_file()

    def status(self) -> dict[str, str]:
        """Plain status per check model, for the System screen and the real check."""
        out = {n: ("installed" if self.has(n) else f"missing (item {FILES[n][2]})") for n in FILES}
        out["text_reading"] = "installed (inside RapidOCR)" if self.has_ocr() else "missing (RapidOCR package)"
        return out

    # ------------------------------------------------------------ loading
    def providers(self) -> list[str]:
        import onnxruntime as ort
        if self.device == "gpu" and "DmlExecutionProvider" in ort.get_available_providers():
            return ["DmlExecutionProvider", "CPUExecutionProvider"]
        return ["CPUExecutionProvider"]

    def session(self, name: str):
        with self._lock:
            if name not in self._sessions:
                p = self.path(name)
                if not p.is_file():
                    raise ModelMissing(name)
                import onnxruntime as ort
                opts = ort.SessionOptions()
                opts.log_severity_level = 4  # errors come back as exceptions; no console noise
                if self.threads:
                    opts.intra_op_num_threads = self.threads
                providers = self.providers()
                if providers[0] == "DmlExecutionProvider":  # DirectML needs these two off
                    opts.enable_mem_pattern = False
                    opts.execution_mode = ort.ExecutionMode.ORT_SEQUENTIAL
                t0 = time.perf_counter()
                # Some ONNX Runtime versions trip over their own most aggressive fusions on fp16 models
                # (1.24 on SigLIP 2's text model); a gentler optimisation level gives the same results.
                levels = (ort.GraphOptimizationLevel.ORT_ENABLE_ALL, ort.GraphOptimizationLevel.ORT_ENABLE_EXTENDED,
                          ort.GraphOptimizationLevel.ORT_ENABLE_BASIC)
                for i, level in enumerate(levels):
                    opts.graph_optimization_level = level
                    try:
                        self._sessions[name] = ort.InferenceSession(str(p), opts, providers=providers)
                        break
                    except Exception:  # noqa: BLE001 — onnxruntime raises its own Fail type
                        if i == len(levels) - 1:
                            raise
                self.load_seconds[name] = round(time.perf_counter() - t0, 2)
            return self._sessions[name]

    def gdino_tokenizer(self):
        with self._lock:
            if getattr(self, "_gdino_tok", None) is None:
                path = self.folder / "gdino" / "tokenizer.json"
                if not path.is_file():
                    raise ModelMissing("things")
                from tokenizers import Tokenizer
                self._gdino_tok = Tokenizer.from_file(str(path))
            return self._gdino_tok

    def tokenizer(self):
        with self._lock:
            if self._tokenizer is None:
                path = self.folder / PROMPT_TOKENIZER[0] / PROMPT_TOKENIZER[1]
                if not path.is_file():
                    raise ModelMissing("prompt_text")
                from tokenizers import Tokenizer
                tok = Tokenizer.from_file(str(path))
                tok.enable_truncation(64)
                tok.enable_padding(length=64, pad_id=tok.token_to_id("<pad>") or 0, pad_token="<pad>")
                self._tokenizer = tok
            return self._tokenizer

    def ocr(self):
        with self._lock:
            if self._ocr is None:
                from rapidocr import RapidOCR
                t0 = time.perf_counter()
                self._ocr = RapidOCR(params={"Global.use_cls": False, "Global.log_level": "error",
                                             "Global.text_score": 0.3})
                self.load_seconds["text_reading"] = round(time.perf_counter() - t0, 2)
            return self._ocr

    def release(self) -> None:
        """Let every model go (called after each job step), so nothing stays in memory."""
        with self._lock:
            self._sessions.clear()
            self._ocr = None
            self._gdino_tok = None
            self._tokenizer = None
            self.cache.clear()
        gc.collect()
