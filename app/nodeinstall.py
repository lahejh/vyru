"""Installing one approved ComfyUI custom node through ComfyUI Manager (on this PC only), then restarting ComfyUI.

Approved by you on 22 Nov 2026: ComfyUI-GGUF (city96), so the lip-sync model (LTX-2.3, saved as GGUF files to
fit 12 GB) can load. Manager's web API differs between versions, so each known way is tried in turn and every
answer is written to the log for Claude to read. Nothing else is installed.
"""
from __future__ import annotations

import json
import time

APPROVED = {"comfyui-gguf": {"repo": "https://github.com/city96/ComfyUI-GGUF", "nodes": ("UnetLoaderGGUF", "DualCLIPLoaderGGUF")}}


def _try(comfy, method: str, path: str, body=None, say=print):
    try:
        if method == "GET":
            out = comfy.get(path, timeout=60)
        else:
            out = comfy.post(path, body if body is not None else {}, timeout=120)
        say(f"  {method} {path} -> {json.dumps(out)[:300] if out is not None else 'ok'}")
        return True, out
    except Exception as e:  # noqa: BLE001 - each answer is reported, the next way is tried
        say(f"  {method} {path} -> {type(e).__name__}: {str(e)[:200]}")
        return False, None


def install(comfy, node_id: str = "comfyui-gguf", say=print, reboot: bool = True, wait: float = 900) -> int:
    if node_id not in APPROVED:
        say(f"{node_id} isn't on the approved list; nothing installed.")
        return 2
    spec = APPROVED[node_id]
    have = comfy.node_types()
    if all(n in have for n in spec["nodes"]):
        say(f"{node_id} is already installed (its nodes answer).")
        return 0
    say(f"Installing {node_id} ({spec['repo']}) through ComfyUI Manager …")
    base = None
    for b in ("/v2/manager", "/api/v2/manager", "/manager", "/api/manager"):
        ok, _ = _try(comfy, "GET", f"{b}/version", say=say)
        if ok:
            base = b
            break
    target = {"id": node_id, "version": "latest", "selected_version": "latest", "mode": "remote", "channel": "default",
              "ui_id": f"vyru-{node_id}", "repository": spec["repo"], "files": [spec["repo"]], "reference": spec["repo"],
              "install_type": "git-clone", "skip_post_install": False}
    queued = False
    if base:
        ok, _ = _try(comfy, "POST", f"{base}/queue/install", target, say=say)
        if ok:
            queued = True
            _try(comfy, "GET", f"{base}/queue/start", say=say)
            t0 = time.time()
            while time.time() - t0 < wait:
                time.sleep(5)
                ok, st = _try(comfy, "GET", f"{base}/queue/status", say=lambda *_: None)
                if ok and isinstance(st, dict) and not st.get("is_processing") and (st.get("done_count") or 0) >= 1:
                    say(f"  queue finished: {json.dumps(st)[:300]}")
                    break
    if not queued:
        for path in ("/customnode/install", "/api/customnode/install"):
            ok, _ = _try(comfy, "POST", path, target, say=say)
            if ok:
                queued = True
                break
    if not queued:
        say("ComfyUI Manager didn't take the install request (see the answers above).")
        return 1
    if reboot:
        say("Restarting ComfyUI so the new nodes load …")
        for path in ([f"{base}/reboot"] if base else []) + ["/api/manager/reboot", "/manager/reboot"]:
            ok, _ = _try(comfy, "GET", path, say=say)
            if ok:
                break
        t0 = time.time()
        time.sleep(20)
        while time.time() - t0 < 600:
            try:
                comfy.get("/system_stats", timeout=10)
                break
            except Exception:  # noqa: BLE001 - still restarting
                time.sleep(5)
    have = comfy.node_types()
    found = [n for n in spec["nodes"] if n in have]
    say(f"Nodes now answering: {found or 'none'}")
    return 0 if len(found) == len(spec["nodes"]) else 1


def node_details(comfy, names: list[str]) -> dict:
    """ComfyUI's description of a few nodes (inputs, choices of files), for Claude to read."""
    info = comfy.get("/object_info", timeout=300) or {}
    return {k: v for k, v in info.items() if any(n.lower() in k.lower() for n in names)}
