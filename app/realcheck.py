"""Real check on the graphics card, with made-up material only. Run during the build
(RealCheck.bat), while you're not gaming. It writes everything to
logs\\realcheck-<time>\\ for Claude to look at: a plain report, the card
temperature every two seconds, and every picture made.

What it checks: ComfyUI and Ollama answer and have the nodes Vyru uses; Gemma
turns made-up words into a plan and frees the card; the handover leaves the
card to ComfyUI; a MOSS picture draws; a longer job (six pictures) logs how hot
the card runs; Pause everything interrupts a picture and the job finishes
after Resume; upscale and background removal work if their models are in.
"""
from __future__ import annotations

import sys as _sys

for _stream in (_sys.stdout, _sys.stderr):  # a Windows console without UTF-8 must never crash a run
    try:
        _stream.reconfigure(errors="replace")
    except (AttributeError, ValueError):
        pass

import csv
import json
import shutil
import threading
import time
from pathlib import Path

from .core import VyruApp

PAUSE_AFTER, PAUSED_FOR = 6.0, 4.0  # seconds into a picture before Pause everything, and how long it stays paused

MADE_UP = [
    "a made-up fox detective in a long coat, standing in a rainy neon alley at night",
    "a made-up lighthouse keeper, an old woman with silver braids, reading by lantern light",
    "a made-up robot gardener watering glowing flowers on a rooftop at dawn",
    "a made-up knight in pale blue armour resting under a cherry tree",
    "a made-up street market of floating lanterns above a canal",
    "a made-up young adult courier on a bicycle racing down a hill in a coastal town",
]


class TempLog(threading.Thread):
    def __init__(self, app: VyruApp, path: Path, every: float = 2.0):
        super().__init__(daemon=True)
        self.app, self.path, self.every = app, path, every
        self.stop_flag = threading.Event()
        self.rows: list[tuple] = []
        self.phase = "start"

    def run(self):
        t0 = time.monotonic()
        while not self.stop_flag.is_set():
            r = self.app.monitor.read()
            self.rows.append((round(time.monotonic() - t0, 1), self.phase, r.temp_c, r.used_mb, r.util_pct,
                              self.app.gpu.holder or ""))
            self.stop_flag.wait(self.every)
        with open(self.path, "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(["seconds", "phase", "temp_c", "used_mb", "util_pct", "holder"])
            w.writerows(self.rows)


def run(out_dir: Path | None = None, say=print, ask=input, app: VyruApp | None = None) -> int:
    app = app or VyruApp()
    stamp = time.strftime("%Y%m%d-%H%M")
    out = out_dir or app.paths.logs / f"realcheck-{stamp}"
    out.mkdir(parents=True, exist_ok=True)
    report: dict = {"started": time.strftime("%Y-%m-%d %H:%M"), "checks": []}
    lines = [f"Vyru real check — {report['started']} (made-up material only)", ""]

    def record(name, ok, detail="", **data):
        report["checks"].append({"name": name, "ok": ok, "detail": detail, **data})
        lines.append(f"{'PASS' if ok else 'FAIL'}  {name}" + (f" — {detail}" if detail else ""))
        say(lines[-1])

    app.runner.tick(force=True)
    if "game" in app.runner.pause_reasons:
        say("A game is running. Close it first; the real check needs the card to itself.")
        return 2
    reading = app.monitor.read()
    say(f"Card: {reading.name or 'not found'}, {reading.temp_c} °C now. This uses the card for about 15 minutes.")
    if ask("Press Enter to start (or type n to cancel): ").strip().lower() == "n":
        return 0
    temps = TempLog(app, out / "temperature.csv")
    temps.start()
    try:
        _checks(app, out, record, temps)
    finally:
        temps.stop_flag.set()
        temps.join(10)
        app.gpu.release_all()
    t = [row[2] for row in temps.rows if row[2] is not None]
    if t:
        report["temperature"] = {"peak_c": max(t), "avg_c": round(sum(t) / len(t), 1), "samples": len(t)}
        app.thermal.samples = [(0, c) for c in t]
        report["temperature"]["suggested"] = app.thermal.suggest_from_session()
        lines += ["", f"Card temperature: peak {max(t)} °C, average {report['temperature']['avg_c']} °C over "
                      f"{len(t)} readings. Suggested pause points: {report['temperature']['suggested']}"]
    lines += ["", f"Pictures and logs: {out}"]
    (out / "report.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
    (out / "report.json").write_text(json.dumps(report, indent=1, default=str), encoding="utf-8")
    failed = sum(not c["ok"] for c in report["checks"])
    say(f"\nDone: {len(report['checks']) - failed} passed, {failed} failed. Report: {out / 'report.txt'}")
    return 1 if failed else 0


def _job(app, title, steps, weight="standard"):
    jid = app.jobs.create(title, steps, weight, start_now=True)
    app.runner.run_job(app.jobs.get(jid))
    return app.jobs.get(jid)


def _copy_results(job, out: Path, prefix: str) -> list[str]:
    names = []
    for s in job["steps"]:
        for i, f in enumerate((s.get("result") or {}).get("files") or []):
            dest = out / f"{prefix}-{s['idx']}-{i}{Path(f).suffix}"
            shutil.copy(f, dest)
            names.append(dest.name)
    return names


def _checks(app: VyruApp, out: Path, record, temps: TempLog) -> None:
    services = app.services()
    record("Ollama answers", services["ollama"])
    record("ComfyUI answers", services["comfyui"], "" if services["comfyui"] else "open Comfy Desktop and run again")
    if not services["comfyui"]:
        return
    nodes = app.comfy_nodes() or set()
    used = set()
    for wf in app.paths.workflows.glob("*.json"):
        if wf.name.startswith("test_"):
            continue
        used |= {n["class_type"] for n in json.loads(wf.read_text(encoding="utf-8")).values()}
    missing = sorted(used - nodes)
    record("ComfyUI has every node Vyru's workflows use", not missing, ", ".join(missing))
    info = {}
    for name in sorted(used & nodes):
        try:
            info[name] = (app.comfy.get(f"/object_info/{name}") or {}).get(name, {}).get("input", {})
        except Exception:  # noqa: BLE001
            pass
    (out / "node-inputs.json").write_text(json.dumps(info, indent=1), encoding="utf-8")

    if services["ollama"]:
        temps.phase = "gemma"
        t0 = time.time()
        try:
            plan = app.guide.plan(MADE_UP[0] + ", manhwa style")
            ok = not isinstance(plan, dict)
            detail = (f"template {plan.template.id}, {len(plan.questions)} questions, "
                      f"{round(time.time() - t0)} s") if ok else f"asked to pick: {plan}"
            record("Gemma turns made-up words into a plan", ok, detail,
                   plan=plan.to_dict() if ok else plan, model=app.guide_model())
        except Exception as e:  # noqa: BLE001
            record("Gemma turns made-up words into a plan", False, f"{type(e).__name__}: {e}")
        record("Gemma freed the card after replying", app.ollama.loaded() == [], str(app.ollama.loaded()))

    temps.phase = "handover"
    try:
        app.gpu.acquire("comfyui")
        record("Handover: Ollama empty before ComfyUI draws", app.ollama.loaded() == [] if services["ollama"] else True)
    except Exception as e:  # noqa: BLE001
        record("Handover: Ollama empty before ComfyUI draws", False, str(e))

    temps.phase = "one picture"
    t0 = time.time()
    job = _job(app, "Real check: one picture", [{"name": "draw", "block": "image.draw", "params": {
        "prompt": MADE_UP[0], "style": "manhwa", "shape": "square", "people": 1, "adults": True}}])
    record("A MOSS picture draws", job["state"] == "done", job["error_plain"] or f"{round(time.time() - t0)} s",
           files=_copy_results(job, out, "picture"))

    temps.phase = "six pictures"
    t0 = time.time()
    job = _job(app, "Real check: longer job", [{"name": f"draw {i}", "block": "image.draw", "params": {
        "prompt": p, "style": style, "shape": "portrait"}} for i, (p, style) in
        enumerate(zip(MADE_UP, ["manhwa", "anime", "realistic", "cartoon", "painted", "manhwa"]))], "heavy")
    record("Longer job (six portrait pictures, five styles)", job["state"] == "done",
           job["error_plain"] or f"{round(time.time() - t0)} s", files=_copy_results(job, out, "styles"))

    temps.phase = "pause test"
    jid = app.jobs.create("Real check: pause", [{"name": "draw", "block": "image.draw", "params": {
        "prompt": MADE_UP[2], "style": "cartoon", "poll": 0.5}}], "standard", start_now=True)
    worker = threading.Thread(target=lambda: app.runner.run_job(app.jobs.get(jid)))
    worker.start()
    time.sleep(PAUSE_AFTER)
    app.runner.pause_all()
    time.sleep(PAUSED_FOR)
    paused_free = app.gpu.holder is None
    app.runner.resume_all()
    worker.join(600)
    job = app.jobs.get(jid)
    record("Pause everything frees the card mid-picture; the job finishes after Resume",
           paused_free and job["state"] == "done", f"card freed: {paused_free}, job: {job['state']}",
           files=_copy_results(job, out, "after-pause"))

    temps.phase = "edits"
    for block, label in (("edit.upscale", "Upscale"), ("edit.remove_background", "Background removal")):
        made = report_files(out)
        src = out / made[0] if made else None
        job = _job(app, f"Real check: {label}", [{"name": label, "block": block, "params": {
            "images": [str(src)] if src else [], "style": "manhwa"}}])
        files = _copy_results(job, out, block)
        ok, detail = job["state"] == "done", job["error_plain"] or ""
        if ok and block == "edit.remove_background" and files:
            ok, detail = cutout_looks_right(out / files[0])
        record(label, ok, detail, files=files)


def cutout_looks_right(path: Path) -> tuple[bool, str]:
    """The subject (middle) must stay solid and the edges turn see-through, not the other way round."""
    try:
        from PIL import Image
        with Image.open(path) as im:
            if im.mode != "RGBA":
                return False, f"no transparency ({im.mode})"
            a = im.getchannel("A")
            w, h = a.size
            mid = a.crop((w // 3, h // 3, 2 * w // 3, 2 * h // 3))
            edge = a.crop((0, 0, w, max(h // 12, 1)))
            m = sum(mid.getdata()) / (mid.width * mid.height)
            e = sum(edge.getdata()) / (edge.width * edge.height)
        return m > e + 60, f"alpha middle {m:.0f}, top edge {e:.0f}"
    except Exception as ex:  # noqa: BLE001
        return False, f"couldn't read the cut-out: {ex}"


def report_files(out: Path) -> list[str]:
    return sorted(p.name for p in out.glob("picture-*.png"))[:1]


def node_info(app: VyruApp | None = None) -> int:
    """Save ComfyUI's full node descriptions (inputs and outputs) for Claude to read. Read-only."""
    app = app or VyruApp()
    out = app.paths.logs / "comfy-object-info.json"
    out.write_text(json.dumps(app.comfy.get("/object_info", timeout=300), indent=0), encoding="utf-8")
    print(f"Saved {out}")
    return 0


def heat(n: int = 20, app: VyruApp | None = None, say=print) -> int:
    """n made-up portrait pictures in a row, temperature every two seconds, to set the pause points."""
    app = app or VyruApp()
    app.runner.tick(force=True)
    if "game" in app.runner.pause_reasons:
        say("A game is running; the heat check waits for another time.")
        return 2
    out = app.paths.logs / time.strftime("heatcheck-%Y%m%d-%H%M")
    out.mkdir(parents=True, exist_ok=True)
    temps = TempLog(app, out / "temperature.csv")
    temps.phase = "heat"
    temps.start()
    t0 = time.time()
    try:
        job = _job(app, "Heat check", [{"name": f"draw {i}", "block": "image.draw", "params": {
            "prompt": MADE_UP[i % len(MADE_UP)], "style": "manhwa", "shape": "portrait"}} for i in range(n)], "heavy")
    finally:
        temps.stop_flag.set()
        temps.join(10)
        app.gpu.release_all()
    t = [r[2] for r in temps.rows if r[2] is not None]
    app.thermal.samples = [(0, c) for c in t]
    summary = {"pictures": n, "state": job["state"], "seconds": round(time.time() - t0),
               "peak_c": max(t) if t else None, "avg_c": round(sum(t) / len(t), 1) if t else None,
               "suggested": app.thermal.suggest_from_session(), "heat_pauses": len(app.thermal.state.pauses)}
    (out / "summary.json").write_text(json.dumps(summary, indent=1), encoding="utf-8")
    say(json.dumps(summary))
    return 0 if job["state"] == "done" else 1


def queued_mode(paths) -> dict | None:
    """A build-helper started before an update only knows 'realcheck'; Claude leaves a small note
    (inbox\realcheck-mode.json: node-info or heat) to pick which of Vyru's own checks it runs."""
    note = paths.root / "inbox" / "realcheck-mode.json"
    if not note.exists():
        return None
    try:
        data = json.loads(note.read_text(encoding="utf-8"))
    finally:
        note.unlink()
    return data if isinstance(data, dict) and data.get("mode") in ("node-info", "heat") else None


if __name__ == "__main__":
    import sys
    from .paths import Paths
    mode = queued_mode(Paths())
    if mode and mode["mode"] == "node-info":
        raise SystemExit(node_info())
    if mode and mode["mode"] == "heat":
        raise SystemExit(heat(max(1, min(int(mode.get("n", 20)), 60))))
    if "--node-info" in sys.argv:
        raise SystemExit(node_info())
    if "--heat" in sys.argv:
        raise SystemExit(heat(int(sys.argv[sys.argv.index("--heat") + 1])))
    raise SystemExit(run(ask=(lambda _: "") if "--yes" in sys.argv else input))
