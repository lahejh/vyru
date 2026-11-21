"""ComfyUI: queue workflows (API format), follow progress, fetch results, free memory.

Also reads any workflow saved in API format — prompt, negative prompt, seed,
size, image inputs and outputs — so new models plug in as new options.
"""
from __future__ import annotations

import copy
import time
import uuid
from dataclasses import dataclass, field
from urllib.parse import urlencode

from .http import JsonClient, ServiceError

TEXT_NODES = {"CLIPTextEncode", "CLIPTextEncodeSDXL", "CLIPTextEncodeFlux", "TextEncodeQwenImageEdit"}
SAMPLER_NODES = {"KSampler", "KSamplerAdvanced", "SamplerCustom", "SamplerCustomAdvanced"}
LATENT_NODES = {"EmptyLatentImage", "EmptySD3LatentImage", "EmptyHunyuanLatentVideo", "EmptyFlux2LatentImage"}
IMAGE_INPUT_NODES = {"LoadImage", "LoadImageMask"}
OUTPUT_NODES = {"SaveImage", "PreviewImage", "SaveAnimatedWEBP", "SaveVideo", "VHS_VideoCombine",
                "SaveAudio", "SaveAudioMP3", "SaveAudioOpus", "SaveWEBM", "SaveGLB"}
SEED_KEYS = ("seed", "noise_seed")


class ComfyClient(JsonClient):
    service = "ComfyUI"

    def __init__(self, base_url: str, timeout: float = 30):
        super().__init__(base_url, timeout)
        self.client_id = uuid.uuid4().hex

    def ping(self):
        return self.get("/system_stats")

    def node_types(self) -> set[str]:
        return set((self.get("/object_info", timeout=120) or {}).keys())

    def queue(self, graph: dict) -> str:
        resp = self.post("/prompt", {"prompt": graph, "client_id": self.client_id})
        if resp.get("node_errors"):
            raise ServiceError(self.service, 400, "node_errors")
        return resp["prompt_id"]

    def history(self, prompt_id: str) -> dict | None:
        return (self.get(f"/history/{prompt_id}") or {}).get(prompt_id)

    def queue_state(self) -> dict:
        return self.get("/queue") or {}

    def interrupt(self) -> None:
        self.post("/interrupt", {})

    def wait(self, prompt_id: str, timeout: float = 3600, poll: float = 1.0, on_progress=None,
             safe_point=None) -> dict:
        """Poll until the prompt finishes. safe_point() is called between polls so a
        pause or stop can happen while ComfyUI works."""
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            h = self.history(prompt_id)
            if h:
                status = h.get("status", {})
                if status.get("status_str") == "error":
                    raise ServiceError(self.service, 500, _error_text(status))
                if status.get("completed", True):
                    return h
            if on_progress:
                running = self.queue_state().get("queue_running", [])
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
                    if isinstance(f, dict) and "filename" in f:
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

    def free(self) -> None:
        """Ask ComfyUI to unload its models and free card memory (before Gemma or Blender)."""
        self.post("/free", {"unload_models": True, "free_memory": True})


def _error_text(status: dict) -> str:
    for msg in status.get("messages", []):
        if msg and msg[0] == "execution_error":
            d = msg[1] if len(msg) > 1 else {}
            return f"{d.get('exception_type', 'Error')}: {d.get('exception_message', '')}"[:500]
    return "error"


# ---------------------------------------------------------------- workflows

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

    @property
    def usable(self) -> bool:
        return bool(self.outputs)


def _link_source(value):
    return value[0] if isinstance(value, list) and len(value) == 2 and isinstance(value[0], str) else None


def _trace_text(graph: dict, node_id: str, seen=None) -> list[str]:
    """Follow conditioning links back to the text nodes that feed them."""
    seen = seen or set()
    if node_id in seen or node_id not in graph:
        return []
    seen.add(node_id)
    node = graph[node_id]
    if node.get("class_type") in TEXT_NODES:
        return [node_id]
    found = []
    for v in node.get("inputs", {}).values():
        src = _link_source(v)
        if src:
            found += _trace_text(graph, src, seen)
    return found


def read_workflow(graph: dict) -> WorkflowInfo:
    if not isinstance(graph, dict) or not all(isinstance(n, dict) and "class_type" in n for n in graph.values()):
        raise ValueError("Not a ComfyUI workflow in API format (save it with 'Export (API)').")
    info = WorkflowInfo()
    for nid, node in graph.items():
        ct = node["class_type"]
        inputs = node.get("inputs", {})
        info.node_types.add(ct)
        if ct in SAMPLER_NODES or "positive" in inputs:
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
    # text nodes not reached through a sampler: treat the first as positive
    if not info.positive:
        info.positive = [nid for nid, n in graph.items() if n["class_type"] in TEXT_NODES][:1]
    return info


def fill_workflow(graph: dict, info: WorkflowInfo | None = None, *, prompt: str | None = None,
                  negative: str | None = None, seed: int | None = None, width: int | None = None,
                  height: int | None = None, images: list[str] | None = None) -> dict:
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
    if images:
        for nid, name in zip(info.image_inputs, images):
            g[nid]["inputs"]["image"] = name
    return g


def _set_text(node: dict, text: str) -> None:
    inputs = node["inputs"]
    for key in ("text", "prompt", "text_g", "text_l", "clip_l", "t5xxl"):
        if key in inputs and not _link_source(inputs[key]):
            inputs[key] = text
