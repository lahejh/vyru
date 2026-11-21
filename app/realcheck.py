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
    app = app or VyruApp()
    app.runner.tick(force=True)
    if "game" in app.runner.pause_reasons:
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
    return data if isinstance(data, dict) and data.get("mode") in ("node-info", "heat", "quality") else None


if __name__ == "__main__":
    import sys
    from .paths import Paths
    mode = queued_mode(Paths())
    if mode and mode["mode"] == "node-info":
        raise SystemExit(node_info())
    if mode and mode["mode"] == "heat":
        raise SystemExit(heat(max(1, min(int(mode.get("n", 20)), 60))))
    if (mode and mode["mode"] == "quality") or "--quality" in sys.argv:
        raise SystemExit(quality(parts=tuple(mode.get("parts") or QUALITY_PARTS) if mode else QUALITY_PARTS))
    if "--node-info" in sys.argv:
        raise SystemExit(node_info())
    if "--heat" in sys.argv:
        raise SystemExit(heat(int(sys.argv[sys.argv.index("--heat") + 1])))
    raise SystemExit(run(ask=(lambda _: "") if "--yes" in sys.argv else input))
