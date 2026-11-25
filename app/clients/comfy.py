"""ComfyUI: queue workflows (API format), follow progress, fetch results, free memory.

Also reads any workflow saved in API format — prompt, negative prompt, seed,
size, image inputs and outputs — so new models plug in as new options.
"""
from __future__ import annotations

import copy
import time
import uuid
from pathlib import Path
from dataclasses import dataclass, field
from urllib.parse import urlencode

from .http import JsonClient, ServiceDown, ServiceError

TEXT_NODES = {"CLIPTextEncode", "CLIPTextEncodeSDXL", "CLIPTextEncodeFlux", "TextEncodeQwenImageEdit"}
SAMPLER_NODES = {"KSampler", "KSamplerAdvanced", "SamplerCustom", "SamplerCustomAdvanced"}
LATENT_NODES = {"EmptyLatentImage", "EmptySD3LatentImage", "EmptyHunyuanLatentVideo", "EmptyFlux2LatentImage"}
IMAGE_INPUT_NODES = {"LoadImage", "LoadImageMask"}
OUTPUT_NODES = {"SaveImage", "PreviewImage", "SaveAnimatedWEBP", "SaveVideo", "VHS_VideoCombine",
                "SaveAudio", "SaveAudioMP3", "SaveAudioOpus", "SaveWEBM", "SaveGLB"}
SEED_KEYS = ("seed", "noise_seed")
TEXT_KEYS = ("text", "prompt", "text_g", "text_l", "positive", "string", "value", "user_prompt", "clip_l", "t5xxl")
PROMPT_MARK, NEGATIVE_MARK = "%%PROMPT%%", "%%NEGATIVE%%"  # placeholders, as in Manhwa Studio 1.0


class ComfyClient(JsonClient):
    service = "ComfyUI"

    def __init__(self, base_url: str, timeout: float = 30, patience: float = 150):
        super().__init__(base_url, timeout)
        self.patience = patience   # how long a silent ComfyUI is waited for while it works
        self.client_id = uuid.uuid4().hex
        self.current: str | None = None  # prompt running now, so Stop can also take it off the queue

    def ping(self):
        return self.get("/system_stats")

    def node_types(self) -> set[str]:
        return set((self.get("/object_info", timeout=120) or {}).keys())

    def queue(self, graph: dict) -> str:
        resp = self.post("/prompt", {"prompt": graph, "client_id": self.client_id})
        if resp.get("node_errors"):
            raise ServiceError(self.service, 400, "node_errors")
        self.current = resp["prompt_id"]
        return resp["prompt_id"]

    def history(self, prompt_id: str) -> dict | None:
        return (self.get(f"/history/{prompt_id}") or {}).get(prompt_id)

    def queue_state(self) -> dict:
        return self.get("/queue") or {}

    def interrupt(self) -> None:
        """Stop Vyru's own prompt only: take it off the queue if it is waiting, stop it if it is running. Another
        Vyru (a real check's test copy, or yours while a check runs) shares ComfyUI, and its prompt is left alone."""
        if not self.current:
            return
        try:
            self.post("/queue", {"delete": [self.current]})
        except ServiceError:
            pass
        self.post("/interrupt", {"prompt_id": self.current})

    def folders(self) -> dict:
        """Where ComfyUI keeps its output and temp copies, worked out from how it was started
        (Comfy Desktop starts it with a relative main.py) — the 1.0 logic."""
        import os
        out = temp = None
        try:
            argv = (self.ping().get("system", {}) or {}).get("argv", []) or []
        except Exception:  # noqa: BLE001
            argv = []

        def arg(name):
            for i, a in enumerate(argv):
                if a == name and i + 1 < len(argv):
                    return argv[i + 1]
                if a.startswith(name + "="):
                    return a.split("=", 1)[1]
            return None
        base = arg("--base-directory")
        if base:
            out, temp = os.path.join(base, "output"), os.path.join(base, "temp")
        out = arg("--output-directory") or out
        if arg("--temp-directory"):
            temp = os.path.join(arg("--temp-directory"), "temp")
        if not base and argv and str(argv[0]).endswith("main.py"):
            root = argv[0] if os.path.isabs(argv[0]) else os.path.join(
                os.environ.get("LOCALAPPDATA", ""), "Comfy-Desktop", "ComfyUI-Installs", "ComfyUI", "ComfyUI", "main.py")
            root = os.path.dirname(root)
            if os.path.isdir(root):
                out = out or os.path.join(root, "output")
                temp = temp or os.path.join(root, "temp")
        return {"output": out, "temp": temp}

    def wait(self, prompt_id: str, timeout: float = 3600, poll: float = 1.0, on_progress=None,
             safe_point=None) -> dict:
        """Poll until the prompt finishes. safe_point() is called between polls so a
        pause or stop can happen while ComfyUI works."""
        deadline = time.monotonic() + timeout
        silent_since = None
        while time.monotonic() < deadline:
            try:
                h = self.history(prompt_id)
                silent_since = None
            except ServiceDown:
                # ComfyUI can stop answering for a while when Windows is short of memory (loading a big model):
                # ride that out for a couple of minutes before calling it closed
                silent_since = silent_since or time.monotonic()
                if time.monotonic() - silent_since > self.patience:
                    raise
                if safe_point:
                    safe_point()
                time.sleep(max(poll, 2.0))
                continue
            if h:
                status = h.get("status", {})
                if status.get("status_str") == "error":
                    self.current = None
                    raise ServiceError(self.service, 500, _error_text(status))
                if status.get("completed", True):
                    self.current = None
                    return h
            if on_progress:
                try:
                    running = self.queue_state().get("queue_running", [])
                except ServiceDown:
                    running = []
                on_progress(any(r[1] == prompt_id for r in running if len(r) > 1))
            if safe_point:
                safe_point()
            time.sleep(poll)
        raise TimeoutError("ComfyUI took too long")

    def outputs(self, history: dict) -> list[dict]:
        files = []
        for node_out in history.get("outputs", {}).values():
            for key in ("images", "gifs", "videos", "audio", "files"):
                for f in node_out.get(key, []) or []:
                    # a loader's preview of what was put in (type "input") is not a result: a real check got
                    # the uploaded clip back as the "smoothed" one
                    if isinstance(f, dict) and "filename" in f and f.get("type") != "input":
                        files.append({"kind": key, **f})
        return files

    def view(self, filename: str, subfolder: str = "", type: str = "output") -> bytes:
        q = urlencode({"filename": filename, "subfolder": subfolder, "type": type})
        return self.get(f"/view?{q}", raw=True, timeout=300)

    def upload_image(self, data: bytes, name: str) -> str:
        boundary = uuid.uuid4().hex
        body = (
            f"--{boundary}\r\nContent-Disposition: form-data; name=\"image\"; filename=\"{name}\"\r\n"
            f"Content-Type: application/octet-stream\r\n\r\n"
        ).encode() + data + (
            f"\r\n--{boundary}\r\nContent-Disposition: form-data; name=\"overwrite\"\r\n\r\ntrue\r\n--{boundary}--\r\n"
        ).encode()
        resp = self._request("POST", "/upload/image", data=body,
                             headers={"Content-Type": f"multipart/form-data; boundary={boundary}"})
        return resp["name"]

    def upload_file(self, path, name: str) -> str:
        """upload_image straight from a file, a megabyte at a time: a 500 MB video isn't read into memory first
        (code review, 24 Nov 2026)."""
        boundary = uuid.uuid4().hex
        head = (f"--{boundary}\r\nContent-Disposition: form-data; name=\"image\"; filename=\"{name}\"\r\n"
                f"Content-Type: application/octet-stream\r\n\r\n").encode()
        tail = f"\r\n--{boundary}\r\nContent-Disposition: form-data; name=\"overwrite\"\r\n\r\ntrue\r\n--{boundary}--\r\n".encode()
        size = len(head) + Path(path).stat().st_size + len(tail)

        def parts():
            yield head
            with open(path, "rb") as f:
                for chunk in iter(lambda: f.read(1 << 20), b""):
                    yield chunk
            yield tail
        resp = self._request("POST", "/upload/image", data=parts(),
                             headers={"Content-Type": f"multipart/form-data; boundary={boundary}", "Content-Length": str(size)})
        return resp["name"]

    def free(self) -> None:
        """Ask ComfyUI to unload its models and free card memory (before Gemma or Blender)."""
        self.post("/free", {"unload_models": True, "free_memory": True})


def _error_text(status: dict) -> str:
    for msg in status.get("messages", []):
        if msg and msg[0] == "execution_error":
            d = msg[1] if len(msg) > 1 else {}
            return f"{d.get('node_type', '?')} — {d.get('exception_type', 'Error')}: {d.get('exception_message', '')}"[:500]
    return "error"


# ---------------------------------------------------------------- workflows

class WorkflowProblem(ValueError):
    pass


@dataclass
class WorkflowInfo:
    positive: list[str] = field(default_factory=list)   # node ids of positive text
    negative: list[str] = field(default_factory=list)
    seeds: list[tuple[str, str]] = field(default_factory=list)  # (node id, input key)
    size: list[str] = field(default_factory=list)       # latent node ids with width/height
    image_inputs: list[str] = field(default_factory=list)
    outputs: list[str] = field(default_factory=list)
    node_types: set[str] = field(default_factory=set)
    models: list[str] = field(default_factory=list)     # model file names the graph loads
    placeholders: bool = False                          # %%PROMPT%% / %%NEGATIVE%% marked by hand
    problems: list[str] = field(default_factory=list)   # plain notes, e.g. no seed found

    @property
    def usable(self) -> bool:
        return bool(self.outputs) and bool(self.positive)


def _link_source(value):
    return value[0] if isinstance(value, list) and len(value) == 2 and isinstance(value[0], str) else None


def _has_text(node: dict) -> bool:
    return node.get("class_type") in TEXT_NODES or any(
        k in TEXT_KEYS and isinstance(v, str) for k, v in node.get("inputs", {}).items())


def _trace_text(graph: dict, node_id: str, seen=None) -> list[str]:
    """Follow conditioning links back to the text nodes that feed them (breadth first, capped)."""
    seen = seen if seen is not None else set()
    queue, found = [node_id], []
    while queue and len(seen) < 60:
        nid = queue.pop(0)
        if nid in seen or nid not in graph:
            continue
        seen.add(nid)
        if _has_text(graph[nid]):
            found.append(nid)
            continue
        for v in graph[nid].get("inputs", {}).values():
            src = _link_source(v)
            if src:
                queue.append(src)
    return found


def read_workflow(graph: dict) -> WorkflowInfo:
    if isinstance(graph, dict) and "nodes" in graph and "links" in graph:
        raise WorkflowProblem("This is ComfyUI's normal workflow format. In ComfyUI use Workflow → Export (API) instead.")
    if not isinstance(graph, dict) or not graph or not all(isinstance(n, dict) and "class_type" in n
                                                           for n in graph.values()):
        raise WorkflowProblem("Not a ComfyUI workflow in API format (save it with Workflow → Export (API)).")
    info = WorkflowInfo()
    for nid, node in graph.items():  # hand-marked boxes win over guessing
        for k, v in node.get("inputs", {}).items():
            if isinstance(v, str) and PROMPT_MARK in v:
                info.positive, info.placeholders = [nid], True
            if isinstance(v, str) and NEGATIVE_MARK in v:
                info.negative, info.placeholders = [nid], True
    for nid, node in graph.items():
        ct = node["class_type"]
        inputs = node.get("inputs", {})
        info.node_types.add(ct)
        if not info.placeholders and (ct in SAMPLER_NODES or "positive" in inputs):
            if _link_source(inputs.get("positive")):
                info.positive += [n for n in _trace_text(graph, inputs["positive"][0]) if n not in info.positive]
            if _link_source(inputs.get("negative")):
                info.negative += [n for n in _trace_text(graph, inputs["negative"][0]) if n not in info.negative]
        for key in SEED_KEYS:
            if key in inputs and isinstance(inputs[key], int):
                info.seeds.append((nid, key))
        if ct in LATENT_NODES or ("width" in inputs and "height" in inputs and ct.startswith("Empty")):
            info.size.append(nid)
        if ct in IMAGE_INPUT_NODES:
            info.image_inputs.append(nid)
        if ct in OUTPUT_NODES or ct.startswith("Save"):
            info.outputs.append(nid)
        for key in ("ckpt_name", "unet_name", "clip_name", "clip_name1", "clip_name2", "vae_name", "lora_name",
                    "model_name", "control_net_name", "ipadapter_file"):
            if isinstance(inputs.get(key), str):
                info.models.append(inputs[key])
    info.negative = [n for n in info.negative if n not in info.positive]
    if not info.positive:  # last resort: a text box whose title doesn't say negative
        for nid, n in graph.items():
            title = ((n.get("_meta") or {}).get("title") or "").lower()
            if _has_text(n) and "neg" not in title:
                info.positive = [nid]
                break
    if not info.positive:
        info.problems.append("Couldn't find the prompt box. Type %%PROMPT%% into it in ComfyUI and export again.")
    if not info.seeds:
        info.problems.append("No seed found, so every redo would draw the same picture.")
    if not info.size:
        info.problems.append("No picture-size node found; pictures will be the workflow's own size.")
    if not info.outputs:
        info.problems.append("The workflow doesn't end in a Save or Preview node, so nothing would come back.")
    return info


def fill_workflow(graph: dict, info: WorkflowInfo | None = None, *, prompt: str | None = None,
                  negative: str | None = None, seed: int | None = None, width: int | None = None,
                  height: int | None = None, images: list[str] | None = None, preview: bool = True) -> dict:
    """Return a copy of the graph with the given values put in place."""
    g = copy.deepcopy(graph)
    info = info or read_workflow(g)
    if prompt is not None:
        for nid in info.positive:
            _set_text(g[nid], prompt)
    if negative is not None:
        for nid in info.negative:
            _set_text(g[nid], negative)
    if seed is not None:
        for nid, key in info.seeds:
            g[nid]["inputs"][key] = int(seed)
    for nid in info.size:
        if width:
            g[nid]["inputs"]["width"] = int(width)
        if height:
            g[nid]["inputs"]["height"] = int(height)
        if isinstance(g[nid]["inputs"].get("batch_size"), int):
            g[nid]["inputs"]["batch_size"] = 1
    if images:
        for nid, name in zip(info.image_inputs, images):
            g[nid]["inputs"]["image"] = name
    if preview:  # ComfyUI then keeps only a temp copy, which Vyru deletes after saving (as 1.0 did)
        for nid in info.outputs:
            if g[nid]["class_type"] == "SaveImage":
                g[nid] = {"class_type": "PreviewImage", "inputs": {"images": g[nid]["inputs"].get("images")},
                          "_meta": {"title": "Preview Image"}}
    return g


def _set_text(node: dict, text: str) -> None:
    inputs = node["inputs"]
    for mark in (PROMPT_MARK, NEGATIVE_MARK):
        for key, v in inputs.items():
            if isinstance(v, str) and mark in v:
                inputs[key] = v.replace(mark, text)
                return
    for key in TEXT_KEYS:
        if key in inputs and isinstance(inputs[key], str):
            inputs[key] = text
