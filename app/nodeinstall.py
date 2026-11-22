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
    """One call; the answer as JSON when it is JSON, else as text. (ok, answer)"""
    try:
        if method == "GET":
            raw = comfy.get(path, timeout=60, raw=True)
        else:
            raw = comfy.post(path, body if body is not None else {}, timeout=120, raw=True)
        text = (raw or b"").decode("utf-8", "replace")
        try:
            out = json.loads(text) if text.strip() else None
        except ValueError:
            out = text.strip()
        say(f"  {method} {path} -> {json.dumps(out)[:300] if out is not None else 'ok'}")
        return True, out
    except Exception as e:  # noqa: BLE001 - each answer is reported, the next way is tried
        say(f"  {method} {path} -> {type(e).__name__}: {str(e)[:120]} {str(getattr(e, 'body', ''))[:200]}")
        return False, None


def _wait_queue(comfy, status: str, wait: float, say, restart: str | None = None) -> None:
    t0, last, nudged = time.time(), None, False
    while time.time() - t0 < wait:
        time.sleep(5)
        ok, st = _try(comfy, "GET", status, say=lambda *_: None)
        line = json.dumps(st)[:300] if ok else "no answer"
        if line != last:
            say(f"  status after {round(time.time() - t0)} s: {line}")
            last = line
        if ok and isinstance(st, dict) and not st.get("is_processing") and not st.get("in_progress_count") \
                and not st.get("pending_count"):
            return
        if restart and not nudged and ok and isinstance(st, dict) and st.get("pending_count") and \
                not st.get("is_processing") and time.time() - t0 > 30:
            _try(comfy, "POST", restart, {}, say=say)   # waiting but not started: start the queue again
            nudged = True


def _idle(comfy) -> bool:
    """ComfyUI is drawing nothing and has nothing waiting (a restart now harms no one's picture)."""
    try:
        q = comfy.get("/queue", timeout=30) or {}
        return not q.get("queue_running") and not q.get("queue_pending")
    except Exception:  # noqa: BLE001
        return False


def _wait_back(comfy, say) -> None:
    time.sleep(20)
    t0 = time.time()
    while time.time() - t0 < 600:
        try:
            comfy.get("/system_stats", timeout=10)
            say(f"  ComfyUI is back after {round(time.time() - t0) + 20} s")
            return
        except Exception:  # noqa: BLE001 - still restarting
            time.sleep(5)


def install(comfy, node_id: str = "comfyui-gguf", say=print, reboot: bool = True, wait: float = 420) -> int:
    if node_id not in APPROVED:
        say(f"{node_id} isn't on the approved list; nothing installed.")
        return 2
    spec = APPROVED[node_id]
    have = comfy.node_types()
    if all(n in have for n in spec["nodes"]):
        say(f"{node_id} is already installed (its nodes answer).")
        return 0
    say(f"Installing {node_id} ({spec['repo']}) through ComfyUI Manager …")
    v4, _ = _try(comfy, "GET", "/v2/manager/version", say=say)
    reboot_path = None
    if v4:   # Manager 4 (built into ComfyUI): a task queue
        status, history = "/v2/manager/queue/status?client_id=vyru", "/v2/manager/queue/history?client_id=vyru"
        reboot_path = ("POST", "/v2/manager/reboot")
        done = False
        # the registry's released version first; if the registry can't give it, the maker's own latest code
        for version in ("latest", "nightly"):
            stamp = int(time.time())
            task = {"ui_id": f"vyru-{node_id}-{version}-{stamp}", "client_id": "vyru", "kind": "install",
                    "params": {"id": node_id, "version": version, "selected_version": version, "mode": "remote",
                               "channel": "default", "repository": spec["repo"]}}
            ok, _ = _try(comfy, "POST", "/v2/manager/queue/task", task, say=say)
            if not ok:
                continue
            _try(comfy, "POST", "/v2/manager/queue/start", {}, say=say)
            _wait_queue(comfy, status, wait, say, restart="/v2/manager/queue/start")
            ok, h = _try(comfy, "GET", history, say=say)
            item = ((h or {}).get("history") or {}).get(task["ui_id"]) if isinstance(h, dict) else None
            say(f"  {version}: {json.dumps(item)[:600] if item else 'not in the history'}")
            if item and (item.get("status") or {}).get("status_str") == "success":
                done = True
                break
        if not done:
            say("ComfyUI Manager couldn't install it (see its answers above); ComfyUI was not restarted.")
            return 1
    else:    # Manager 3: its own install queue
        ok, _ = _try(comfy, "GET", "/manager/version", say=say)
        if not ok:
            say("ComfyUI Manager doesn't answer (is ComfyUI started with --enable-manager?).")
            return 1
        ok, _ = _try(comfy, "POST", "/manager/queue/install", {**task_v3(node_id, spec)}, say=say)
        if not ok:
            return 1
        _try(comfy, "GET", "/manager/queue/start", say=say)
        _wait_queue(comfy, "/manager/queue/status", wait, say)
        reboot_path = ("GET", "/manager/reboot")
    if reboot:
        if _idle(comfy):
            say("Restarting ComfyUI so the new nodes load …")
            _try(comfy, reboot_path[0], reboot_path[1], {} if reboot_path[0] == "POST" else None, say=say)
            _wait_back(comfy, say)
        else:
            say("ComfyUI is busy drawing: restart it yourself when it's done (the new nodes load then).")
    have = comfy.node_types()
    found = [n for n in spec["nodes"] if n in have]
    say(f"Nodes now answering: {found or 'none'}")
    return 0 if len(found) == len(spec["nodes"]) else 1


def task_v3(node_id: str, spec: dict) -> dict:
    return {"id": node_id, "version": "latest", "selected_version": "latest", "mode": "remote", "channel": "default",
            "ui_id": f"vyru-{node_id}", "repository": spec["repo"], "files": [spec["repo"]],
            "reference": spec["repo"], "install_type": "git-clone"}


def node_details(comfy, names: list[str]) -> dict:
    """ComfyUI's description of a few nodes (inputs, choices of files), for Claude to read."""
    info = comfy.get("/object_info", timeout=300) or {}
    return {k: v for k, v in info.items() if any(n.lower() in k.lower() for n in names)}
