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
import os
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
    app = app or sandbox_app('realcheck')
    app.sketchup_off = True   # made-up designs never go into a SketchUp you have open
    stamp = time.strftime("%Y%m%d-%H%M")
    out = out_dir or app.paths.logs / f"realcheck-{stamp}"
    out.mkdir(parents=True, exist_ok=True)
    report: dict = {"started": time.strftime("%Y-%m-%d %H:%M"), "checks": []}
    lines = [f"Vyru real check — {report['started']} (made-up material only)", ""]

    def record(name, ok, detail="", **data):
        report["checks"].append({"name": name, "ok": ok, "detail": detail, **data})
        lines.append(f"{'PASS' if ok else 'FAIL'}  {name}" + (f" — {detail}" if detail else ""))
        say(lines[-1])

    if gaming(app):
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

    temps.phase = "stop test"
    jid = app.jobs.create("Real check: stop", [{"name": "draw", "block": "image.draw", "params": {
        "prompt": MADE_UP[3], "style": "painted", "poll": 0.5, "checks": []}}], "standard", start_now=True)
    worker = threading.Thread(target=lambda: app.runner.run_job(app.jobs.get(jid)))
    worker.start()
    time.sleep(PAUSE_AFTER)
    app.runner.stop_job(jid)
    worker.join(120)
    job = app.jobs.get(jid)
    idle = False
    for _ in range(20):   # ComfyUI's own queue must be empty too: the picture was really cancelled
        q = app.comfy.queue_state()
        if not q.get("queue_running") and not q.get("queue_pending"):
            idle = True
            break
        time.sleep(1)
    files = [f for s in job["steps"] for f in ((s.get("result") or {}).get("files") or [])]
    record("Stop mid-picture ends the job and cancels the picture in ComfyUI",
           job["state"] == "stopped" and idle and not files,
           f"job: {job['state']}, ComfyUI idle: {idle}, pictures kept: {len(files)}")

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
            import numpy as np
            m, e = float(np.asarray(mid).mean()), float(np.asarray(edge).mean())
        return m > e + 60, f"alpha middle {m:.0f}, top edge {e:.0f}"
    except Exception as ex:  # noqa: BLE001
        return False, f"couldn't read the cut-out: {ex}"


def report_files(out: Path) -> list[str]:
    return sorted(p.name for p in out.glob("picture-*.png"))[:1]


def node_info(app: VyruApp | None = None) -> int:
    """Save ComfyUI's full node descriptions (inputs and outputs) for Claude to read. Read-only."""
    app = app or sandbox_app('realcheck')
    out = app.paths.logs / "comfy-object-info.json"
    out.write_text(json.dumps(app.comfy.get("/object_info", timeout=300), indent=0), encoding="utf-8")
    print(f"Saved {out}")
    return 0


def heat(n: int = 20, app: VyruApp | None = None, say=print) -> int:
    """n made-up portrait pictures in a row, temperature every two seconds, to set the pause points."""
    app = app or sandbox_app('realcheck')
    app.runner.tick(force=True)
    if gaming(app):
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


QUALITY_PEOPLE = {
    "ilsa": "a made-up woman in her thirties named Ilsa, short copper hair, green eyes, a small scar over her left "
            "eyebrow, navy flight jacket",
    "orin": "a made-up old bald man with a long grey beard, round glasses and a brown cardigan",
    "tavi": "a made-up young adult man named Tavi, spiky teal hair, golden eyes, red scarf, black jacket",
    "suri": "a made-up young adult woman with long pink hair in a white summer dress",
}


QUALITY_PARTS = ("good", "neon", "characters", "loop")


def _two_close_ups(sheet: str, app: VyruApp, out: Path):
    """The two biggest faces on a character sheet, each cut out with room around it: the same face drawn
    twice in one picture, for testing that the face check accepts the same person."""
    from PIL import Image
    from .checks import measures as cm
    img = cm.load_rgb(sheet)
    if not app.check_models.has("face_detect") or not cm.measurable(img):
        return None
    faces = sorted(cm.faces(img, app.check_models), key=lambda f: f["box"][2] - f["box"][0], reverse=True)[:2]
    if len(faces) < 2:
        return None
    paths = []
    for i, f in enumerate(faces):
        x0, y0, x1, y1 = f["box"]
        w, h = x1 - x0, y1 - y0
        cut = img.crop((max(0, x0 - w), max(0, y0 - h), min(img.width, x1 + w), min(img.height, y1 + h)))
        cut = cut.resize((cut.width * 2, cut.height * 2), Image.LANCZOS)
        path = out / f"sheet-ilsa-closeup-{i + 1}.png"
        cut.save(path)
        paths.append(str(path))
    return paths


def quality(app: VyruApp | None = None, say=print, parts=QUALITY_PARTS) -> int:
    """The quality checks' real check: good made-up pictures should pass, prepared bad ones must be caught,
    and a failing picture must be redrawn. Every picture and every score is saved for Claude to look at.
    parts picks which sections run (good and bad pictures, provoked letters, characters, the redraw loop)."""
    from PIL import Image, ImageDraw, ImageFilter, ImageFont
    from .checks import Request
    app = app or sandbox_app('realcheck')
    app.runner.tick(force=True)
    if gaming(app):
        say("A game is running; the quality check waits for another time.")
        return 2
    out = app.paths.logs / time.strftime("qualitycheck-%Y%m%d-%H%M")
    out.mkdir(parents=True, exist_ok=True)
    lines = [f"Vyru quality-check real check — {time.strftime('%Y-%m-%d %H:%M')} (made-up material only)", ""]
    report: dict = {"checks": [], "pictures": {}}

    def record(name, ok, detail="", **data):
        report["checks"].append({"name": name, "ok": ok, "detail": detail, **data})
        lines.append(f"{'PASS' if ok else 'FAIL'}  {name}" + (f" — {detail}" if detail else ""))
        say(lines[-1])

    def note(name, detail):
        report.setdefault("notes", []).append({"name": name, "detail": detail})
        lines.append(f"INFO  {name} — {detail}")
        say(lines[-1])

    def keep(job, name) -> str | None:
        files = [f for s in job["steps"] for f in ((s.get("result") or {}).get("files") or [])]
        if not files:
            return None
        dest = out / f"{name}{Path(files[0]).suffix}"
        shutil.copy(files[0], dest)
        return str(dest)

    def draw(name, prompt, style, checks=None, **extra) -> str | None:
        params = {"prompt": prompt, "style": style, "shape": extra.pop("shape", "portrait"), **extra}
        if checks is not None:
            params["checks"] = checks
        job = _job(app, f"Quality check: {name}", [{"name": name, "block": "image.draw", "params": params}])
        if job["state"] != "done":
            record(f"Draw {name}", False, job["error_plain"] or job["state"])
            return None
        return keep(job, name)

    def measure(label, path, req: Request, expect_ok: bool | None, expect_fail: str | None = None):
        rep = app.check(path, req)
        report["pictures"][label] = {"file": Path(path).name, "report": rep}
        scores = {r["check"]: r.get("score") for r in rep["results"]}
        if expect_fail:
            ok = expect_fail in rep["failed"]
        else:
            ok = rep["ok"] == expect_ok
        why = "; ".join(r["why"] for r in rep["results"] if r["ok"] is False) or "all passed"
        record(label, ok, f"{why} | scores {json.dumps(scores, default=str)}")
        return rep

    temps = TempLog(app, out / "temperature.csv")
    temps.start()
    t_start = time.time()
    try:
        services = app.services()
        record("ComfyUI answers", services["comfyui"], "" if services["comfyui"] else "open Comfy Desktop and run again")
        if not services["comfyui"]:
            return 1
        status = app.check_models.status()
        missing = {k: v for k, v in status.items() if not v.startswith("installed")}
        record("Every check model is installed", not missing, json.dumps(missing) if missing else "")
        for name in ("face_detect", "face_embed", "ccip_feat", "ccip_metrics", "person", "objects", "prompt_image",
                     "prompt_text"):
            try:
                app.check_models.session(name)
            except Exception as e:  # noqa: BLE001
                record(f"Model loads: {name}", False, f"{type(e).__name__}: {e}")
        app.check_models.ocr()
        record("Check models load", True, json.dumps(app.check_models.load_seconds))

        # good made-up pictures (drawn without checks), then checked: they should pass
        temps.phase = "good pictures"
        good = {
            "good-manhwa": ("a made-up young adult courier on a bicycle racing down a hill in a coastal town", "manhwa"),
            "good-anime": ("a made-up lighthouse keeper, an old woman with silver braids, reading by lantern light",
                           "anime"),
            "good-realistic": ("a made-up chef in a white apron tasting soup in a small kitchen", "realistic"),
        }
        made = {}
        for name, (prompt, style) in (good if "good" in parts else {}).items():
            path = draw(name, prompt, style, checks=[], people=1, adults=True)
            if path:
                made[name] = (path, prompt, style)
                measure(f"Good picture passes ({name})", path, Request(subject=prompt, style=style, people=1), True)

        # prepared bad pictures: each must be caught by its check
        temps.phase = "bad pictures"
        if "good-anime" in made:
            path, prompt, style = made["good-anime"]
            soft = out / "bad-blurred.png"
            Image.open(path).filter(ImageFilter.GaussianBlur(3)).save(soft)
            measure("Blurred copy caught", soft, Request(subject=prompt, style=style, people=1), False, "blur")
            measure("Wrong words caught", path, Request(subject="a made-up bowl of fruit on a kitchen table",
                                                         style=style), False, "prompt_match")
            measure("Too many people asked for caught", path, Request(subject=prompt, style=style, people=3), False,
                    "count")
            measure("No people asked for caught", path, Request(subject=prompt, style=style, people=0), False, "count")
        if "good-realistic" in made:
            path, prompt, style = made["good-realistic"]
            lettered = out / "bad-letters.png"
            im = Image.open(path).convert("RGB")
            if im.width < 400:  # stand-in pictures in the rehearsal are tiny
                im = im.resize((832, 1216))
            d = ImageDraw.Draw(im)
            try:
                font = ImageFont.truetype("arialbd.ttf", 70)
            except OSError:
                font = ImageFont.load_default(size=70)
            d.rectangle((60, 80, im.width - 60, 190), fill=(250, 250, 245))
            d.text((80, 95), "MADE UP 42", fill=(20, 20, 20), font=font)
            im.save(lettered)
            measure("Pasted letters caught", lettered, Request(subject=prompt, style=style), False, "stray_text")
        temps.phase = "provoked letters"
        job = None if "neon" not in parts else _job(app, "Quality check: neon letters", [{"name": "neon", "block": "comfy.workflow", "params": {
            "workflow": "moss_txt2img", "prompt": "a made-up night shopping street with many big glowing neon shop "
            "signs and banners full of lettering, manhwa style", "shape": "portrait", "checks": []}}])
        neon = keep(job, "provoked-neon") if job and job["state"] == "done" else None
        if neon:
            rep = app.check(neon, Request(subject="a made-up night shopping street with glowing neon signs",
                                          style="manhwa", checks=["stray_text"]))
            report["pictures"]["provoked-neon"] = {"file": Path(neon).name, "report": rep}
            record("Letters MOSS was asked to draw are found", not rep["ok"],
                   "; ".join(r["why"] for r in rep["results"]) or "no letters found")

        # character match: a sheet, the same person in a scene, and someone else
        for fam, style, same, other in (("realistic", "realistic", "ilsa", "orin"), ("drawn", "manhwa", "tavi", "suri"))[
                :2 if "characters" in parts else 0]:
            temps.phase = f"character match {fam}"
            sheet = draw(f"sheet-{same}", QUALITY_PEOPLE[same], style, kind="sheet")
            scene = draw(f"scene-{same}", QUALITY_PEOPLE[same] + ", standing on a quiet harbour pier at sunset",
                         style, checks=[], people=1, adults=True)
            stranger = draw(f"scene-{other}", QUALITY_PEOPLE[other] + ", standing on a quiet harbour pier at sunset",
                            style, checks=[], people=1, adults=True)
            if sheet and scene and stranger:
                chars = [{"name": same.capitalize(), "references": [sheet]}]
                if fam == "realistic":
                    # prompt words alone don't keep a realistic face; reference drawing comes with the
                    # character part. The same face drawn twice on the sheet (two close-ups) must pass.
                    rep = app.check(scene, Request(style=style, characters=chars, checks=["character_match"]))
                    report["pictures"]["prompt-only-scene"] = {"file": Path(scene).name, "report": rep}
                    note("Realistic face from prompt words only (no reference drawing yet)",
                         json.dumps({r["check"]: r.get("score") for r in rep["results"]}))
                    pair = _two_close_ups(sheet, app, out)
                    if pair:
                        ref, test = pair
                        measure(f"Same face passes ({style}, two close-ups of one sheet)", test,
                                Request(style=style, characters=[{"name": "Ilsa", "references": [ref]}],
                                        checks=["character_match"]), True)
                else:
                    measure(f"Same character passes ({style})", scene,
                            Request(style=style, characters=chars, checks=["character_match"]), True)
                measure(f"Someone else caught ({style})", stranger,
                        Request(style=style, characters=chars, checks=["character_match"]), False, "character_match")

        # the whole loop: draw with every check on; a failure must be redrawn
        temps.phase = "redraw loop"
        for name, prompt, style in (
                ("loop-neon", "a made-up fox detective in a long coat, standing in a rainy neon alley at night", "manhwa"),
                ("loop-bakery", "a made-up baker standing in front of her small bakery under a big painted shop sign, "
                 "with chalkboard menus in the window", "manhwa"),
                ("loop-square", "a made-up street violinist playing in a sunny, busy town square", "realistic"))[
                :3 if "loop" in parts else 0]:
            jid = app.jobs.create(f"Quality check: {name}", [{"name": name, "block": "image.draw", "params": {
                "prompt": prompt, "style": style, "shape": "portrait", "people": 1, "adults": True}}], "standard",
                start_now=True)
            app.runner.run_job(app.jobs.get(jid))
            job = app.jobs.get(jid)
            res = (job["steps"][0].get("result") or {})
            summary = (res.get("checks") or [{}])[0]
            kept = keep(job, name)
            report["pictures"][name] = {"file": Path(kept).name if kept else None, "summary": summary}
            ok = job["state"] == "done" and bool(summary)
            record(f"Checked drawing ({name})", ok, f"{summary.get('tries')} tries; final: "
                   f"{'passed' if summary.get('ok') else 'review tray — ' + '; '.join(summary.get('why', []))}")
    finally:
        temps.stop_flag.set()
        temps.join(10)
        app.check_models.release()
        app.gpu.release_all()
    times: dict = {}
    for p in report["pictures"].values():
        for r in (p.get("report") or {}).get("results", []):
            times.setdefault(r["check"], []).append(r.get("seconds", 0))
    report["seconds_per_check"] = {k: round(sum(v) / len(v), 2) for k, v in times.items()}
    report["parts"] = list(parts)
    lines += ["", f"Average seconds per check: {report['seconds_per_check']}",
              f"Whole run: {round((time.time() - t_start) / 60, 1)} minutes", f"Pictures and logs: {out}"]
    (out / "report.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
    (out / "report.json").write_text(json.dumps(report, indent=1, default=str), encoding="utf-8")
    failed = sum(not c["ok"] for c in report["checks"])
    say(f"\nDone: {len(report['checks']) - failed} passed, {failed} failed. Report: {out / 'report.txt'}")
    return 1 if failed else 0


MADE_UP_NOVEL = """The Salt Lantern (a made-up test novel)

Chapter 1: The Salt Market

Ilya Venn had sold salt at the made-up market of Brinemouth for six years, and in six years nobody had ever paid her in starlight. The old man did. He set a small glass jar on her counter, and inside it a pale light turned slowly, like a fish deciding where to swim.

"For one sack," he said. His name, he told her, was Teodor, and he had walked from the cliffs that morning. His boots were white with dried sea foam.

Ilya laughed, then stopped, because the light in the jar had turned to look at her. She gave him the sack. When he was gone she found a folded map under the jar, marked with a single word: Ferry.

She closed the stall early. Her brother Pell would scold her for it, but Pell had never been handed a jar of light. She tucked it inside her coat, where it was warm as a cup of tea, and went looking for the night ferry.

Chapter 2: Night Ferry

The made-up ferry left Brinemouth at midnight, and its captain was a tall woman called Mara Quill who wore a red scarf and never smiled. She looked at the map, then at Ilya, then at the glow under Ilya's coat.

"Teodor sent you," Mara said. It was not a question. "Then you'd better sit near the lamp. The fog out there eats people who carry light."

The ferry slid into the fog. Ilya sat by the lamp, the jar warm against her ribs, and listened to the water. Halfway across, something knocked against the hull three times, slow and polite, like a guest at a door.

Mara drew a short sword from under the wheel. "Don't answer it," she said. "Whatever it asks you, don't answer."

The knocking came again. Then a voice, very close to Ilya's ear, said her name.
"""


def writing(app: VyruApp | None = None, say=print, parts=("write", "webtoon", "import")) -> int:
    """Writing and comics on the real Gemma and MOSS, made-up material only: one short chapter written with
    its checked memory, that chapter made into a lettered webtoon, and a short made-up novel imported.
    Every file it makes is copied into the log folder for Claude to read and look at."""
    from .story.store import StoryStore
    app = app or sandbox_app('realcheck')
    app.runner.tick(force=True)
    if gaming(app):
        say("A game is running; the writing check waits for another time.")
        return 2
    out = app.paths.logs / time.strftime("writingcheck-%Y%m%d-%H%M")
    out.mkdir(parents=True, exist_ok=True)
    report: dict = {"checks": [], "notes": []}
    lines = [f"Vyru writing and comics real check — {time.strftime('%Y-%m-%d %H:%M')} (made-up material only)", ""]

    def record(name, ok, detail=""):
        report["checks"].append({"name": name, "ok": ok, "detail": detail})
        lines.append(f"{'PASS' if ok else 'FAIL'}  {name}" + (f" — {detail}" if detail else ""))
        say(lines[-1])

    def note(name, detail):
        report["notes"].append({"name": name, "detail": detail})
        lines.append(f"INFO  {name} — {detail}")
        say(lines[-1])

    def run(title, steps, pid, weight="heavy"):
        jid = app.jobs.create(title, steps, weight, project_id=pid, start_now=True)
        t0 = time.time()
        app.runner.run_job(app.jobs.get(jid))
        job = app.jobs.get(jid)
        return job, round(time.time() - t0)

    def copy_story(store: StoryStore, dest: Path):
        dest.mkdir(parents=True, exist_ok=True)
        for f in store.root.rglob("*"):
            if f.is_file() and f.suffix in (".json", ".md", ".txt") and "snapshots" not in f.parts:
                target = dest / f.relative_to(store.root)
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy(f, target)

    temps = TempLog(app, out / "temperature.csv")
    temps.start()
    t_all = time.time()
    try:
        services = app.services()
        record("Ollama answers", services["ollama"])
        record("ComfyUI answers", services["comfyui"])
        if not services["ollama"]:
            return 1
        model = app.guide_model()
        note("Guide model can look at pictures (for Gemma's story check)", str(app.ollama.can_see(model)))
        if "write" in parts or "webtoon" in parts:
            temps.phase = "write"
            pid = app.create_project("Real check: made-up harbour story")
            store = app.story(pid)
            store.update_story({"premise": "A made-up lighthouse keeper's apprentice, Nell Arden (19 is too young: she "
                                "is 23), discovers that the made-up lighthouse of Gullrock signals to ships that "
                                "sank a hundred years ago, and that one of them is still trying to come home.",
                                "writing_rules": "Third person, past tense. Short, vivid sentences. Some humour.",
                                "language": "English", "lengths": {"chapter_words": "700-900", "panels": "8-10"},
                                "style": "manhwa"})
            store.upsert_character({"name": "Nell Arden", "description": "the made-up apprentice keeper, 23, brave "
                                    "and nosy", "origin": "you", "match_name": False})
            store.upsert_character({"name": "Bram Holt", "description": "the made-up old keeper, 60, grumpy, kind "
                                    "underneath", "origin": "you", "match_name": False})
            job, secs = run("Real check: write one chapter", [{"name": "Write", "block": "writing.write",
                                                                "params": {"count": 1}}], pid)
            ok = job["state"] == "done"
            st = store.status(1) if ok else {}
            record("One made-up chapter written with its checked memory", ok and st.get("memory", False),
                   f"{secs} s, {st.get('words')} words in {st.get('scenes_total')} scenes" if ok else job["error_plain"])
            if ok:
                lo, hi = store.lengths()["chapter_words"]
                record("Chapter length inside the range", lo * 0.8 <= st["words"] <= hi * 1.25,
                       f"{st['words']} words for {lo}-{hi}")
                mem = store.memory()
                record("Story memory has a summary, threads and the cast's state",
                       bool(mem["summaries"].get("1")) and any(c.get("state") for c in store.cast()),
                       f"{len(mem['threads'])} threads, {len(store.cast())} characters")
            if ok and "webtoon" in parts:
                temps.phase = "webtoon"
                steps = [{"name": "Plan the shots", "block": "writing.storyboard", "params": {"chapter": 1}},
                         {"name": "Draw the panels", "block": "comic.draw_panels", "params": {"chapter": 1}},
                         {"name": "Gemma's story check", "block": "check.story", "params": {"chapter": 1}},
                         {"name": "Letter and slice", "block": "export.webtoon", "params": {"chapter": 1}}]
                job, secs = run("Real check: webtoon chapter", steps, pid)
                ok = job["state"] == "done"
                res = [s.get("result") or {} for s in job["steps"]]
                record("Webtoon chapter end to end", ok, f"{secs} s" if ok else job["error_plain"])
                if res and res[0]:
                    lo, hi = store.lengths()["panels"]
                    record("Panels inside the range", lo * 0.75 <= res[0].get("panels", 0) <= hi * 1.3,
                           f"{res[0].get('panels')} panels for {lo}-{hi}")
                if len(res) > 1 and res[1]:
                    note("Panels drawn", f"{len(res[1].get('files', []))} drawn, {len(res[1].get('review', []))} "
                                         "in the review tray")
                if len(res) > 2 and res[2]:
                    note("Gemma's story check", json.dumps(res[2]))
                if len(res) > 3 and res[3].get("files"):
                    pics = out / "slices"
                    pics.mkdir(exist_ok=True)
                    for f in res[3]["files"]:
                        shutil.copy(f, pics / Path(f).name)
                    record("Lettered 800×1280 slices made", True, f"{len(res[3]['files'])} slices")
                panels_dir = out / "panels"
                panels_dir.mkdir(exist_ok=True)
                sb = store.storyboard(1) or {}
                folder = app.project_folder(pid)
                for i, p in enumerate(sb.get("panels", [])):
                    for k, v in enumerate(p.get("versions", [])):
                        src = folder / v["file"]
                        if src.exists():
                            shutil.copy(src, panels_dir / f"p{i + 1:02d}-v{k + 1}{src.suffix}")
            copy_story(store, out / "story-written")
            app.db.execute("UPDATE projects SET archived=1 WHERE id=?", (pid,))  # test projects stay out of your list
        if "import" in parts:
            temps.phase = "import"
            pid = app.create_project("Real check: made-up imported novel")
            store = app.story(pid)
            novel = store.root / "imports" / "made-up-novel.txt"
            novel.parent.mkdir(parents=True, exist_ok=True)
            novel.write_text(MADE_UP_NOVEL, encoding="utf-8")
            job, secs = run("Real check: import a made-up novel", [
                {"name": "Split", "block": "writing.import_novel", "params": {"file": str(novel)}},
                {"name": "Memory", "block": "gemma.story_memory", "params": {}}], pid)
            ok = job["state"] == "done"
            res = [s.get("result") or {} for s in job["steps"]]
            record("Made-up novel imported into two chapters", ok and res[0].get("count") == 2,
                   f"{secs} s" if ok else job["error_plain"])
            names = sorted(c["name"] for c in store.cast())
            found = [n for n in ("Ilya", "Teodor", "Mara", "Pell") if any(n in x for x in names)]
            record("Characters found for you to confirm", len(found) >= 3 and all(not c.get("confirmed", True)
                   for c in store.cast()), f"{names}")
            record("Premise and story guide written from the novel",
                   bool(store.story()["premise"]) and bool(store.story()["guide"]["world"]))
            copy_story(store, out / "story-imported")
            app.db.execute("UPDATE projects SET archived=1 WHERE id=?", (pid,))
    finally:
        temps.stop_flag.set()
        temps.join(10)
        app.check_models.release()
        app.gpu.release_all()
    lines += ["", f"Whole run: {round((time.time() - t_all) / 60, 1)} minutes", f"Files: {out}"]
    (out / "report.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
    (out / "report.json").write_text(json.dumps(report, indent=1, default=str), encoding="utf-8")
    failed = sum(not c["ok"] for c in report["checks"])
    say(f"\nDone: {len(report['checks']) - failed} passed, {failed} failed. Report: {out / 'report.txt'}")
    return 1 if failed else 0


GUIDE_TASKS = [
    ("a made-up fox detective in a rainy neon alley, manhwa style, as a tall picture",
     "scene_from_description", {"style": "manhwa", "shape": "portrait"}),
    ("write 3 chapters of my story, about 2000 to 2500 words each", "write_chapters", {"count": 3, "words": "2000-2500"}),
    ("turn chapter 2 into a webtoon in anime style", "webtoon_chapter", {"chapter": 2, "style": "anime"}),
    ("help me with a scene where two made-up rivals argue on a rooftop", "help_with_scene", {}),
    ("make a 10 second video of a made-up paper boat drifting down a rainy street, painted style",
     "video_from_description", {"seconds": 10, "style": "painted"}),
    ("design a made-up side table 50 cm wide, 40 cm deep and 60 cm tall", "furniture_piece",
     {"width": "50 cm", "depth": "40 cm", "height": "60 cm"}),
]


def compare_guides(app: VyruApp | None = None, say=print, max_models: int = 4, only_guide: bool = False) -> int:
    """The same made-up requests planned by each local model that fits the card: right template, the right
    values taken from the words, nothing guessed silently, how long it took. Nothing is downloaded."""
    app = app or sandbox_app('realcheck')
    out = app.paths.logs / time.strftime("guidecheck-%Y%m%d-%H%M")
    out.mkdir(parents=True, exist_ok=True)
    tags = (app.ollama.get("/api/tags") or {}).get("models", [])
    models = [m for m in tags if "embed" not in m["name"].lower() and (m.get("size") or 0) < 13 * 1024 ** 3][:max_models]
    if only_guide:   # just the guide Vyru uses, for a quick check of new templates
        models = [m for m in tags if m["name"] == app.guide_model] or models[:1]
    lines = [f"Vyru guide-model comparison — {time.strftime('%Y-%m-%d %H:%M')} (made-up requests only)", "",
             f"Local models found: {', '.join(m['name'] for m in tags) or 'none'}", ""]
    results = []
    for m in models:
        name = m["name"]
        app._guide_model = name
        row = {"model": name, "size_gb": round((m.get("size") or 0) / 1024 ** 3, 1), "tasks": []}
        for text, want_t, want_vals in GUIDE_TASKS:
            t0 = time.time()
            try:
                plan = app.guide.plan(text)
                got_t = plan.template.id if not isinstance(plan, dict) else None
                vals = {k: v.value for k, v in plan.values.items() if v.confirmed} if got_t else {}
                right = [k for k, v in want_vals.items() if str(vals.get(k)) == str(v)]
                silent = [k for k, v in plan.values.items() if v.confirmed and v.source == "guess"] if got_t else []
                missed = {k: {"got": plan.values[k].value if k in plan.values else None,
                              "source": plan.values[k].source if k in plan.values else None,
                              "quote": getattr(plan.values.get(k), "quote", None)}
                          for k in want_vals if k not in right} if got_t else {}
                row["tasks"].append({"request": text, "template_ok": got_t == want_t, "template": got_t,
                                     "values_right": f"{len(right)}/{len(want_vals)}", "missed": missed,
                                     "asked": [q.key for q in plan.questions] if got_t else [],
                                     "silent_guesses": silent,
                                     "questions": len(plan.questions) if got_t else None,
                                     "seconds": round(time.time() - t0, 1)})
            except Exception as e:  # noqa: BLE001
                row["tasks"].append({"request": text, "error": f"{type(e).__name__}: {e}"[:200],
                                     "seconds": round(time.time() - t0, 1)})
        ok = sum(1 for t in row["tasks"] if t.get("template_ok"))
        row["score"] = f"{ok}/{len(GUIDE_TASKS)} templates"
        results.append(row)
        lines.append(f"{name} ({row['size_gb']} GB): {row['score']}, "
                     f"{round(sum(t['seconds'] for t in row['tasks']) / len(row['tasks']), 1)} s a plan")
        for t in row["tasks"]:
            lines.append(f"   {t.get('template', '-')!s:24} values {t.get('values_right', '-')}, "
                         f"{t.get('questions', '-')} questions, {t['seconds']} s" + (f" — {t['error']}" if t.get("error") else ""))
        say(lines[-len(row["tasks"]) - 1])
    app._guide_model = None
    app.ollama.unload_all()
    (out / "report.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
    (out / "report.json").write_text(json.dumps(results, indent=1), encoding="utf-8")
    say("\n".join(lines))
    return 0 if results else 1


def sandbox_app(name: str = "servecheck") -> VyruApp:
    """Vyru with its real code, models, settings and connections, but a separate test copy (in logs\\) for
    projects, library and history, so a real check never shows in or touches your own lists. Every real check runs
    in one (23 Nov 2026); it is wiped when the check ends (VYRU_KEEP_SANDBOX=1 keeps it for a look until the next
    check), and older ones are wiped when a new one starts."""
    import atexit
    import shutil
    from .paths import Paths, SandboxPaths
    real = Paths()
    for old in real.logs.glob("*-20*"):
        if old.is_dir() and (old / ".vyru-sandbox").is_file():
            shutil.rmtree(old, ignore_errors=True)
    box = real.logs / f"{name}-{time.strftime('%Y%m%d-%H%M%S')}"
    paths = SandboxPaths(box, real.root)
    paths.data.mkdir(parents=True, exist_ok=True)
    (box / ".vyru-sandbox").write_text("a test copy of Vyru for a real check; wiped afterwards", encoding="utf-8")
    keep = os.environ.get("VYRU_KEEP_SANDBOX") == "1"
    if real.settings_file.exists() and not paths.settings_file.exists():
        shutil.copyfile(real.settings_file, paths.settings_file)
    app = VyruApp(paths)

    def wipe():
        try:
            app.close()   # the database is let go first, so Windows lets the folder be deleted
        except Exception:  # noqa: BLE001
            pass
        shutil.rmtree(box, ignore_errors=True)
    if not keep:
        atexit.register(wipe)
    return app


def _seed_made_up(app, say=print) -> None:
    r"""Made-up things to click through: a project with a made-up picture and the made-up cafe clip of two made-up
    people from the last carry-on test (logs\small-tests-*\carry_upload.mp4), if there is one."""
    from PIL import Image, ImageDraw
    pid = app.create_project("Made-up seaside")
    folder = app.paths.data / "made_up"   # inside the test copy, wiped with it
    folder.mkdir(parents=True, exist_ok=True)
    pic = folder / "made_up_pier.png"
    im = Image.new("RGB", (1216, 832), (90, 140, 200))
    d = ImageDraw.Draw(im)
    d.rectangle((0, 560, 1216, 832), fill=(200, 180, 120))
    d.rectangle((520, 300, 640, 600), fill=(120, 70, 40))
    im.save(pic)
    app.library.add("result", "Made-up pier", files={"image": [str(pic)]}, project_id=pid, recipe={"uploaded": pic.name}, tags=["uploaded"])
    from .paths import Paths
    clips = sorted(Paths().logs.glob("small-tests-*/carry_upload.mp4"))
    if clips:
        import shutil
        dest = folder / "made_up_cafe_pair.mp4"
        shutil.copyfile(clips[-1], dest)
        app.library.add("result", "Made-up cafe pair", files={"video": [str(dest)]}, project_id=pid,
                        recipe={"uploaded": dest.name}, tags=["uploaded", "video"])
    say(f"Made-up project ready: a picture{' and the made-up cafe clip' if clips else ''}.")


def serve_for(minutes: float = 20, app: VyruApp | None = None, say=print, sandbox: bool = True, seed: bool = False,
              port: int | None = None) -> int:
    """Vyru's real page on this PC for a while (no window), so Claude can click through it; stops early
    when inbox\\stop-serve exists. Unless told otherwise it runs on a made-up sandbox."""
    from .server import serve
    app = app or (sandbox_app() if sandbox else VyruApp())
    if sandbox and seed:
        _seed_made_up(app, say)
    try:
        httpd = serve(app, port=port or (8795 if sandbox else None))   # a sandbox never takes your Vyru's port
    except OSError:
        httpd = serve(app, port=8796)
    app.runner.start()
    stop = app.paths.root / "inbox" / "stop-serve"
    stop.unlink(missing_ok=True)
    say(f"Vyru's page is up at http://127.0.0.1:{httpd.server_address[1]}/ for {minutes} minutes"
        + (f" (sandbox: {app.paths.sandbox})." if hasattr(app.paths, "sandbox") else "."))
    end = time.monotonic() + minutes * 60
    try:
        while time.monotonic() < end and not stop.exists():
            time.sleep(2)
    finally:
        stop.unlink(missing_ok=True)
        httpd.shutdown()
        httpd.server_close()
        app.close()
    return 0


def gaming(app) -> bool:
    """Is a game being played? (looked at as often as it takes to spot one: twice in a row)"""
    from .engine.games import SEEN_TIMES
    for _ in range(SEEN_TIMES):
        app.runner.tick(force=True)
    return "game" in app.runner.pause_reasons


def games_now(monitor=None, settings=None, say=print) -> int:
    """Which programs on the card Vyru counts as games right now and why, and what it sees of the program in
    front (full screen? how hard it draws), to see what keeps it paused or why a game wasn't spotted."""
    from .config import Settings
    from .engine.games import GameWatch
    from .engine.gpu import GpuMonitor
    from .paths import Paths
    settings = settings or Settings(Paths().settings_file)
    monitor = monitor or GpuMonitor()
    watch = GameWatch(settings.get("game_list"), not_games=settings.get("not_games"), seen=settings.get("seen_games"))
    procs = monitor.processes()
    front = monitor.foreground()
    usage = monitor.usage()
    lines = [f"Programs using the card now: {len(procs)}",
             f"In front: pid {front.pid if front else '-'}, full screen: {front.full_screen if front else '-'}",
             f"Drawing (sm %) read for {len(usage)} programs"]
    for p in procs:
        counts, why = watch.verdict(p)
        lines.append(f"  {'GAME' if counts else '    '}  {p.name}  ({p.kind}, {p.memory_mb or '-'} MB, sm {usage.get(p.pid, '-')}%)"
                     f"{'  IN FRONT' if front and front.pid == p.pid else ''}  {why}")
    say("\n".join(lines))
    return 0


def comfy_templates(comfy=None, out=None, say=print,
                    want=("moss", "minimax", "audio", "sound", "edit", "inpaint", "outpaint", "video", "music")) -> int:
    """Save ComfyUI's own example workflows for the models on this PC (read-only), so Vyru's workflows follow
    the settings the model makers ship (sampler, steps, shift)."""
    from .clients.comfy import ComfyClient
    from .clients.http import ServiceDown, ServiceError
    from .config import Settings
    from .paths import Paths
    paths = Paths()
    comfy = comfy or ComfyClient(Settings(paths.settings_file).get("comfy_url"))
    out = Path(out or paths.logs / "comfy-templates")
    out.mkdir(parents=True, exist_ok=True)
    index = None
    for path in ("/templates/index.json", "/api/workflow_templates"):
        try:
            index = comfy.get(path, timeout=60)
            (out / ("index.json" if path.endswith(".json") else "workflow_templates.json")).write_text(
                json.dumps(index, indent=1), encoding="utf-8")
            break
        except (ServiceDown, ServiceError, ValueError):
            continue
    names: list[str] = []

    def walk(x):
        if isinstance(x, dict):
            if isinstance(x.get("name"), str):
                names.append(x["name"])
            for v in x.values():
                walk(v)
        elif isinstance(x, list):
            for v in x:
                walk(v)
    walk(index)
    picked = sorted({n for n in names if any(w in n.lower() for w in want)})
    saved = 0
    for n in picked:
        try:
            wf = comfy.get(f"/templates/{n}.json", timeout=60)
        except (ServiceDown, ServiceError, ValueError):
            continue
        (out / f"{n.replace('/', '_')}.json").write_text(json.dumps(wf, indent=1), encoding="utf-8")
        saved += 1
    say(f"Templates listed: {len(names)}; matching: {len(picked)}; saved: {saved} in {out}")
    return 0 if index is not None else 1


def marks_recheck(say=print) -> int:
    """Measures the calibration set again and says, per check, whether its pass mark still agrees with Claude's
    eye (after a model update, or to set a new check's mark)."""
    from .checks.calibrate import recheck
    from .checks.models import ModelStore
    from .config import Settings
    from .paths import Paths
    paths = Paths()
    store = ModelStore(paths.models / "checks", device=Settings(paths.settings_file).get("check_device"))
    found = recheck(paths.root, store, say=say)
    for kind, row in found.items():
        status = "PASS" if row["agree"] == row["total"] else "FAIL"
        say(f"{status}  {kind}: {row['agree']} of {row['total']} agree with Claude's eye; marks that separate them all: "
            f"{row['range']}; good {row.get('good')}, bad {row.get('bad')}")
    return 0 if found and all(r["agree"] == r["total"] for r in found.values()) else 1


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
    return data if isinstance(data, dict) and data.get("mode") in ("node-info", "heat", "quality", "writing", "guides", "serve", "parts",
                                                                 "tidy-tests", "aitoolkit-test", "design-files", "design-look") else None


if __name__ == "__main__":
    import sys
    from .instance import lock_for
    from .paths import Paths
    _note = Paths().ensure().root / "inbox" / "realcheck-mode.json"
    try:
        _peek = json.loads(_note.read_text(encoding="utf-8")) if _note.exists() else {}
    except ValueError:
        _peek = {}
    if isinstance(_peek, dict) and _peek.get("mode") in ("games", "comfy-templates", "sketchup", "marks", "node-install",
                                                        "node-install-direct", "node-details", "aitoolkit", "small-tests", "mpfb-info",
                                                        "find-programs", "serve-sandbox"):  # fine while Vyru is open
        _note.unlink()
        if _peek["mode"] == "serve-sandbox":   # a made-up test copy on its own port (8795), beside your open Vyru
            raise SystemExit(serve_for(float(_peek.get("minutes", 30)), sandbox=True, seed=_peek.get("seed", True) is not False))
        if _peek["mode"] == "find-programs":   # read-only: where Vyru would start ComfyUI and Ollama from
            from .api3 import _candidates
            for _name in ("comfyui", "ollama"):
                _found = [str(c) for c in _candidates(_name) if c.is_file()]
                print(f"{_name}: {_found[0] if _found else 'NOT FOUND'}" + (f"  (also {len(_found) - 1} more)" if len(_found) > 1 else ""))
            raise SystemExit(0)
        if _peek["mode"] == "mpfb-info":   # read-only: what MPFB offers inside Blender (no rendering)
            from .realcheck3 import mpfb_info
            raise SystemExit(mpfb_info())
        if _peek["mode"] == "small-tests":   # asked for while Vyru was open (23 Nov 2026); runs in a test copy
            from .realcheck3 import small_tests
            raise SystemExit(small_tests(parts=tuple(_peek.get("parts") or ("home", "books", "videos", "mic", "person"))))
        if _peek["mode"] == "aitoolkit":   # read-only: where AI Toolkit is on this PC
            from .aitoolkit_find import main as find_aitoolkit
            raise SystemExit(find_aitoolkit())
        if _peek["mode"] in ("node-install", "node-install-direct", "node-details"):
            from .clients.comfy import ComfyClient
            from .config import Settings
            from .nodeinstall import install as install_node, install_direct, node_details
            _paths = Paths().ensure()
            _comfy = ComfyClient(Settings(_paths.settings_file).get("comfy_url"))
            if _peek["mode"] == "node-install-direct":   # approved 23 Nov 2026 when Manager couldn't fetch it
                raise SystemExit(install_direct(_comfy, str(_peek.get("id") or "comfyui-gguf")))
            if _peek["mode"] == "node-install":   # only a node you approved (app/nodeinstall.py APPROVED)
                raise SystemExit(install_node(_comfy, str(_peek.get("id") or "comfyui-gguf"),
                                              reboot=_peek.get("reboot", True) is not False))
            _out = _paths.logs / "comfy-node-details.json"
            _out.write_text(json.dumps(node_details(_comfy, [str(n) for n in _peek.get("names") or []]), indent=1),
                            encoding="utf-8")
            print(f"Saved {_out}")
            raise SystemExit(0)
        if _peek["mode"] == "sketchup":   # the add-on into every SketchUp, then a check (asked for by you)
            from .sketchup_check import check as sketchup_check
            raise SystemExit(sketchup_check(build_in_open=_peek.get("build_in_open") is True,
                                            clear_vyru_parts=_peek.get("clear_vyru_parts") is True))
        if _peek["mode"] == "marks":
            raise SystemExit(marks_recheck())
        if _peek["mode"] == "games":
            raise SystemExit(games_now())
        want = _peek.get("want")
        raise SystemExit(comfy_templates(want=tuple(str(w) for w in want)) if isinstance(want, list) and want
                         else comfy_templates())
    _lock = lock_for(Paths().ensure())
    if not _lock.acquire():  # a check and an open Vyru must not share the queue
        print("Vyru is open. Close Vyru (its window and the black window behind it), then run this check again.")
        raise SystemExit(3)
    mode = queued_mode(Paths())
    if mode and mode["mode"] == "node-info":
        raise SystemExit(node_info())
    if mode and mode["mode"] == "tidy-tests":   # Claude's test material out of your lists (approved 23 Nov 2026)
        from .tidy import main as tidy_tests
        raise SystemExit(tidy_tests(mode))
    if mode and mode["mode"] == "heat":
        raise SystemExit(heat(max(1, min(int(mode.get("n", 20)), 60))))
    if mode and mode["mode"] == "aitoolkit-test":   # the 12 GB training test on made-up faces (approved build list)
        from .aitoolkit import quick_test
        raise SystemExit(quick_test())
    if mode and mode["mode"] == "design-look":   # the 3D review's designs built the new way, on the card
        from .realcheck3 import design_look
        raise SystemExit(design_look())
    if mode and mode["mode"] == "design-files":   # 3D exports (Blender STL, .blend) on a made-up design, in a test copy
        from .realcheck3 import design_files
        raise SystemExit(design_files())
    if mode and mode["mode"] == "parts":
        from .realcheck2 import ALL_PARTS, run as run_parts
        raise SystemExit(run_parts(tuple(mode.get("parts") or ALL_PARTS)))
    if mode and mode["mode"] == "guides":
        raise SystemExit(compare_guides(only_guide=bool(mode.get("only_guide"))))
    if mode and mode["mode"] == "serve":
        raise SystemExit(serve_for(float(mode.get("minutes", 20)), sandbox=mode.get("sandbox", True) is not False))
    if mode and mode["mode"] == "writing":
        raise SystemExit(writing(parts=tuple(mode.get("parts") or ("write", "webtoon", "import"))))
    if "--writing" in sys.argv:
        raise SystemExit(writing())
    if (mode and mode["mode"] == "quality") or "--quality" in sys.argv:
        raise SystemExit(quality(parts=tuple(mode.get("parts") or QUALITY_PARTS) if mode else QUALITY_PARTS))
    if "--node-info" in sys.argv:
        raise SystemExit(node_info())
    if "--heat" in sys.argv:
        raise SystemExit(heat(int(sys.argv[sys.argv.index("--heat") + 1])))
    raise SystemExit(run(ask=(lambda _: "") if "--yes" in sys.argv else input))
