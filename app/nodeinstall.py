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


# pinned to one exact version and checked file by file before it's put in place (code review, 24 Nov 2026: it took
# whatever "main" was that day). The checksum covers the files' paths and contents, not the zip around them, so it
# holds however GitHub packs the zip. Moving to a newer version is a choice: a new commit and checksum here.
ZIPS = {"comfyui-gguf": ("https://github.com/city96/ComfyUI-GGUF/archive/6ea2651e7df66d7585f6ffee804b20e92fb38b8a.zip",
                         "ComfyUI-GGUF", "253524784d571b44f93cfa4401fc29b132399172f4b83f32aaba03bc04ab094b")}


def files_checksum(root) -> str:
    """One checksum for a folder's files: each path and the SHA-256 of its contents, in order."""
    import hashlib
    from pathlib import Path
    root = Path(root)
    h = hashlib.sha256()
    for p in sorted(x for x in root.rglob("*") if x.is_file() and ".git" not in x.relative_to(root).parts):
        h.update(p.relative_to(root).as_posix().encode() + b"\0" + hashlib.sha256(p.read_bytes()).hexdigest().encode() + b"\n")
    return h.hexdigest()


def comfy_places(comfy) -> dict:
    """ComfyUI's own folder, its custom_nodes folder and its Python, read from what ComfyUI says about itself."""
    from pathlib import Path
    stats = comfy.get("/system_stats", timeout=30) or {}
    argv = [str(a) for a in ((stats.get("system") or {}).get("argv") or [])]
    base = None
    if "--base-directory" in argv and argv.index("--base-directory") + 1 < len(argv):
        base = Path(argv[argv.index("--base-directory") + 1])
    main = Path(argv[0]) if argv else None
    code = main.parent if main and main.name == "main.py" and main.is_absolute() else None
    listed = []   # ComfyUI's own list of its folders (absolute paths)
    for path in ("/internal/folder_paths", "/api/internal/folder_paths"):
        try:
            fp = comfy.get(path, timeout=30) or {}
            listed = [Path(x) for x in (fp.get("custom_nodes") or [[]])[0]] if isinstance((fp.get("custom_nodes") or [[]])[0], list) \
                else [Path(x) for x in (fp.get("custom_nodes") or [])]
            if listed:
                break
        except Exception:  # noqa: BLE001
            continue
    nodes = next((p for p in listed + ([base / "custom_nodes"] if base else []) + ([code / "custom_nodes"] if code else [])
                  if p.is_dir()), None)
    if nodes and not code:
        code = nodes.parent
    pythons = []
    for root in [b for b in (base, code, code.parent if code else None) if b]:
        pythons += [root / ".venv" / "Scripts" / "python.exe", root / "python_embeded" / "python.exe",
                    root / "venv" / "Scripts" / "python.exe"]
    python = next((p for p in pythons if p.is_file()), None)
    return {"argv": argv[:12], "base": str(base) if base else None, "code": str(code) if code else None,
            "custom_nodes": str(nodes) if nodes else None, "python": str(python) if python else None}


def _uv_exe() -> str | None:
    """Comfy Desktop's own uv (its venv may have no pip)."""
    import os
    from pathlib import Path
    local = Path(os.environ.get("LOCALAPPDATA", ""))
    for p in (local / "Programs" / "@comfyorgcomfyui-electron" / "resources" / "uv" / "win" / "uv.exe",
              local / "Programs" / "ComfyUI" / "resources" / "uv" / "win" / "uv.exe"):
        if p.is_file():
            return str(p)
    import shutil
    return shutil.which("uv")


def install_direct(comfy, node_id: str = "comfyui-gguf", say=print, opener=None, run=None) -> int:
    """The approved node put in place by Vyru itself (approved by you on 23 Nov 2026 after Manager couldn't fetch
    it): its code from the maker's GitHub into custom_nodes, its Python packages into ComfyUI's Python, then one
    restart of ComfyUI."""
    import io
    import shutil
    import subprocess
    import zipfile
    from pathlib import Path
    if node_id not in APPROVED or node_id not in ZIPS:
        say(f"{node_id} isn't on the approved list; nothing installed.")
        return 2
    spec = APPROVED[node_id]
    if all(n in comfy.node_types() for n in spec["nodes"]):
        say(f"{node_id} is already installed (its nodes answer).")
        return 0
    places = comfy_places(comfy)
    say(f"ComfyUI says: {json.dumps(places)[:600]}")
    if not places["custom_nodes"] or not places["python"]:
        say("Couldn't find ComfyUI's custom_nodes folder or its Python; nothing installed.")
        return 1
    url, folder, checksum = ZIPS[node_id]
    target = Path(places["custom_nodes"]) / folder
    if not target.exists():
        from .downloads import _open
        say(f"Downloading {url} …")
        with (opener or _open)(url, timeout=120) as r:
            data = r.read()
        say(f"  {len(data)} bytes")
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            top = z.namelist()[0].split("/")[0]
            tmp = Path(places["custom_nodes"]) / f".vyru-{folder}"
            shutil.rmtree(tmp, ignore_errors=True)
            z.extractall(tmp)
            got = files_checksum(tmp / top)
            if got != checksum:
                shutil.rmtree(tmp, ignore_errors=True)
                say(f"  The download isn't the approved version (checksum {got[:12]}…, expected {checksum[:12]}…); "
                    "nothing installed.")
                return 1
            (tmp / top).rename(target)
            shutil.rmtree(tmp, ignore_errors=True)
        say(f"  put in {target}")
    else:
        say(f"{target} is already there.")
    req = target / "requirements.txt"
    packages = [ln.strip() for ln in req.read_text(encoding="utf-8").splitlines()
                if ln.strip() and not ln.startswith("#")] if req.is_file() else []
    run = run or (lambda cmd: subprocess.run(cmd, capture_output=True, text=True, timeout=900,
                                             creationflags=0x08000000 if hasattr(subprocess, "CREATE_NO_WINDOW") else 0))
    if packages:
        say(f"Python packages: {packages}")
        res = run([places["python"], "-m", "pip", "install", *packages])
        say(f"  pip: exit {res.returncode} {(res.stdout or '')[-300:]} {(res.stderr or '')[-300:]}")
        if res.returncode != 0:
            uv = _uv_exe()
            if uv:
                res = run([uv, "pip", "install", "--python", places["python"], *packages])
                say(f"  uv: exit {res.returncode} {(res.stdout or '')[-300:]} {(res.stderr or '')[-300:]}")
        if res.returncode != 0:
            say("The Python packages couldn't be added; the node's folder stays, ComfyUI was not restarted.")
            return 1
    if _idle(comfy):
        say("Restarting ComfyUI so the new nodes load …")
        if not _try(comfy, "POST", "/v2/manager/reboot", {}, say=say)[0]:
            _try(comfy, "GET", "/manager/reboot", say=say)
        _wait_back(comfy, say)
    else:
        say("ComfyUI is busy drawing: restart it yourself when it's done (the new nodes load then).")
    found = [n for n in spec["nodes"] if n in comfy.node_types()]
    say(f"Nodes now answering: {found or 'none'}")
    return 0 if len(found) == len(spec["nodes"]) else 1
