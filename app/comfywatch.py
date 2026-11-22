"""After ComfyUI updates itself: notice the new version, make one small made-up test picture, and write a short
report you can hand to Claude. Nothing is sent anywhere; the report is a file in logs\\.

Vyru remembers the ComfyUI version and its list of nodes (data\\comfy_seen.json). When the version (or the node
list) has changed, a light check job is queued for the next quiet moment: every node Vyru's pictures, panels,
videos and sounds use is looked for, and one small made-up picture is drawn and timed.
"""
from __future__ import annotations

import hashlib
import json
import time
from pathlib import Path

TEST_PROMPT = "a made-up red apple on a plain wooden table, soft daylight"


def vyru_nodes(paths) -> set[str]:
    """Every ComfyUI node type Vyru's own workflows and graphs use."""
    from . import graphs as g
    found: set[str] = set()
    for f in Path(paths.workflows).glob("*.json"):
        try:
            data = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        found |= {n["class_type"] for n in data.values() if isinstance(n, dict) and "class_type" in n}
    builders = [lambda: g.moss_edit(2), lambda: g.moss_edit_masked(separate_reference=True), g.moss_depth_control,
                g.minimax_i2v, g.sound_effect, lambda: g.frame_smoothing("rife.pth"), g.anima_layout,
                lambda: g.anima_layout(from_sketch=True),
                lambda: g.nova_repaint(style_refs=2, hires=1.5, pose=True, mask=True),
                lambda: g.nova_repaint(from_image=False, pose=True), g.zimage_txt2img, g.klein_txt2img]
    if hasattr(g, "ltx_lipsync"):
        builders.append(g.ltx_lipsync)
    for make in builders:
        try:
            found |= {n["class_type"] for n in make().values()}
        except Exception:  # noqa: BLE001 - a builder that needs more than its defaults is skipped
            continue
    return found


def _seen_file(paths) -> Path:
    return Path(paths.data) / "comfy_seen.json"


def read_now(comfy) -> dict:
    """ComfyUI's version (and Python/PyTorch) and a fingerprint of its node list."""
    stats = comfy.get("/system_stats") or {}
    system = stats.get("system") or {}
    nodes = sorted(comfy.node_types())
    return {"version": str(system.get("comfyui_version") or "unknown"), "python": str(system.get("python_version") or "")[:40],
            "pytorch": str(system.get("pytorch_version") or ""), "nodes": len(nodes),
            "fingerprint": hashlib.sha256("\n".join(nodes).encode()).hexdigest()[:16], "node_list": nodes,
            "seen": time.strftime("%Y-%m-%d %H:%M")}


def changed(app) -> dict | None:
    """The change since ComfyUI was last seen ({before, now}), or None. The first look only remembers."""
    try:
        now = read_now(app.comfy)
    except Exception:  # noqa: BLE001 - ComfyUI not answering: look again later
        return None
    f = _seen_file(app.paths)
    try:
        before = json.loads(f.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        before = None
    if before and before.get("version") == now["version"] and before.get("fingerprint") == now["fingerprint"]:
        return None
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps(now), encoding="utf-8")
    if not before:
        return None
    return {"before": before, "now": now}


def report(app, change: dict, test: dict) -> Path:
    """A short report in plain words (logs\\comfy-update-*.md)."""
    before, now = change["before"], change["now"]
    used = vyru_nodes(app.paths)
    have = set(now["node_list"])
    missing = sorted(used - have)
    gone = sorted(set(before.get("node_list") or []) - have)
    lines = [f"# ComfyUI update check — {time.strftime('%Y-%m-%d %H:%M')}", "",
             f"- ComfyUI {before.get('version')} → {now['version']} (Python {now['python'].split(' ')[0]}, PyTorch {now['pytorch']})",
             f"- Nodes: {before.get('nodes')} → {now['nodes']}" + (f"; gone: {', '.join(gone[:20])}" if gone else ""),
             f"- Nodes Vyru uses: {len(used)}; " + (f"MISSING: {', '.join(missing)}" if missing else "all there"),
             f"- Small test picture (made-up apple): " + (f"drawn in {test['seconds']} s" if test.get("ok") else
                                                         f"FAILED — {test.get('error', '')[:300]}"),
             "", "Verdict: " + ("everything Vyru needs works." if test.get("ok") and not missing else
                                "something changed that Vyru needs; give this report to Claude."),
             "", "(Nothing was sent anywhere. Made-up test material only.)"]
    out = Path(app.paths.logs) / f"comfy-update-{time.strftime('%Y%m%d-%H%M')}.md"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return out


def latest_report(paths) -> dict | None:
    found = sorted(Path(paths.logs).glob("comfy-update-*.md"))
    if not found:
        return None
    text = found[-1].read_text(encoding="utf-8")
    return {"file": str(found[-1]), "ok": "everything Vyru needs works" in text,
            "made": found[-1].stat().st_mtime, "summary": next((l[2:] for l in text.splitlines() if l.startswith("- ComfyUI")), "")}
