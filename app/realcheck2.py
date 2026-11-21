"""Real checks for the parts built after writing and comics: characters, edits,
video, audio and timeline, 3D design and materials, models and cleanup.

Made-up material only. Every file a check makes is copied into the log folder
(logs\\partscheck-<time>) for Claude to look at, and the made-up library items
and projects are tagged "realcheck" so they can be cleared afterwards.

Run from the build helper with inbox\\realcheck-mode.json:
    {"mode": "parts", "parts": ["characters", "edits"]}
"""
from __future__ import annotations

import json
import shutil
import time
from pathlib import Path

from .core import VyruApp
from .realcheck import TempLog

ALL_PARTS = ("characters", "edits", "video", "audio", "timeline", "design3d", "materials", "models")

MADE_UP_CHARACTER = ("a made-up courier in her late twenties named Rhea Voss: short silver bob haircut, dark brown "
                     "skin, a thin scar through her left eyebrow, wearing a mustard-yellow raincoat over a grey hoodie")


class Check:
    def __init__(self, app: VyruApp, out: Path, say=print):
        self.app, self.out, self.say = app, out, say
        self.report: dict = {"checks": [], "notes": [], "files": {}}
        self.lines: list[str] = []
        self.made: dict = {}

    def record(self, name, ok, detail=""):
        self.report["checks"].append({"name": name, "ok": bool(ok), "detail": detail})
        self.lines.append(f"{'PASS' if ok else 'FAIL'}  {name}" + (f" — {detail}" if detail else ""))
        self.say(self.lines[-1])

    def note(self, name, detail):
        self.report["notes"].append({"name": name, "detail": detail})
        self.lines.append(f"INFO  {name} — {detail}")
        self.say(self.lines[-1])

    def job(self, title, block, params, weight="standard", project=None):
        jid = self.app.jobs.create(title, [{"name": title, "block": block, "params": params}], weight,
                                   project_id=project, start_now=True)
        t0 = time.time()
        self.app.runner.run_job(self.app.jobs.get(jid))
        job = self.app.jobs.get(jid)
        secs = round(time.time() - t0)
        res = (job["steps"][0].get("result") or {}) if job["steps"] else {}
        if job["state"] != "done":
            self.note(f"{title} stopped", f"{job['state']}: {job.get('error_plain') or job.get('error_code')}")
        for iid in res.get("items") or []:
            try:
                self.app.library.retag(iid, add=["realcheck"])
            except Exception:  # noqa: BLE001
                pass
        return job, res, secs

    def keep(self, name: str, files) -> list[str]:
        kept = []
        for k, f in enumerate(files or []):
            src = Path(f)
            if src.is_file():
                dest = self.out / f"{name}-{k}{src.suffix}"
                shutil.copy(src, dest)
                kept.append(dest.name)
        self.report["files"][name] = kept
        return kept


# ------------------------------------------------------------------ characters and edits

def check_characters(c: Check) -> None:
    job, res, secs = c.job("Real check: new character", "character.create",
                           {"description": MADE_UP_CHARACTER, "style": "manhwa", "fixed_traits": "scar through the left eyebrow"})
    cid = res.get("character")
    c.record("Character card and four sheet options", job["state"] == "done" and len(res.get("files", [])) == 4,
             f"{secs} s, {len(res.get('files', []))} options")
    if not cid:
        return
    item = c.app.library.get(cid)
    c.app.library.retag(cid, add=["realcheck"])
    c.note("Gemma's card", json.dumps(item["data"].get("card", {}), ensure_ascii=False)[:400])
    c.keep("sheet-options", res.get("files"))
    job, res, secs = c.job("Real check: finish the character", "character.finish", {"character": cid, "option": 1})
    item = c.app.library.get(cid)
    c.record("Picked sheet kept and expression sheet drawn from it (MOSS image edit)",
             job["state"] == "done" and item["data"].get("state") == "ready",
             f"{secs} s; check: {json.dumps(item['data'].get('expression_checks'))[:200]}")
    c.keep("character", res.get("files"))
    c.made["character"] = cid
    job, res, secs = c.job("Real check: scene with the character", "image.draw",
                           {"prompt": "Rhea Voss cycling through a made-up harbour market in light rain, three-quarter view",
                            "style": "manhwa", "shape": "landscape", "characters": [cid], "people": 1})
    checks = (res.get("checks") or [{}])[0]
    c.record("Scene drawn from the reference sheet", job["state"] == "done",
             f"{secs} s; {checks.get('tries')} tries; scores {json.dumps(checks.get('scores', {}))[:300]}")
    c.keep("scene-with-character", res.get("files"))
    c.made["scene"] = (res.get("items") or [None])[0]
    job, res, secs = c.job("Real check: LoRA package", "lora.package", {"character": cid}, "light")
    c.record("LoRA training package made (captions without the fixed trait)", job["state"] == "done",
             f"{res.get('trigger')}; notes: {'; '.join(res.get('notes') or [])[:200]}")
    # style kit from made-up frames: two painted pictures drawn first
    frames = []
    for k, scene in enumerate(("a made-up lighthouse on a cliff at dusk", "a made-up fishing boat in a calm bay")):
        job, res, _ = c.job(f"Real check: style frame {k + 1}", "image.draw", {"prompt": scene, "style": "painted", "checks": []})
        frames += res.get("files", [])
    job, res, _ = c.job("Real check: style kit", "style.from_frames", {"frames": frames, "name": "Real check painted",
                                                                        "family": "painted"}, "light")
    kit = res.get("style_kit")
    c.record("Style kit saved from frames", bool(kit), f"palette {c.app.library.get(kit)['data'].get('palette') if kit else '-'}")
    if kit:
        c.app.library.retag(kit, add=["realcheck"])
        job, res, secs = c.job("Real check: scene in the style kit", "image.draw",
                               {"prompt": "a made-up harbour market at night", "style": "painted", "style_kit": kit})
        c.record("Scene drawn with the style kit as reference", job["state"] == "done", f"{secs} s")
        c.keep("style-kit-frames", frames)
        c.keep("scene-in-style-kit", res.get("files"))


def check_edits(c: Check) -> None:
    base = c.made.get("scene")
    if not base:
        job, res, _ = c.job("Real check: picture to edit", "image.draw",
                            {"prompt": "a made-up woman with a silver bob in a yellow raincoat standing on a pier",
                             "style": "manhwa", "shape": "landscape"})
        base = (res.get("items") or [None])[0]
    if not base:
        c.record("A picture to edit", False)
        return
    for title, block, params in (
            ("Fix a spot", "edit.fix_spot", {"change": "put a made-up red umbrella here", "box": [0.62, 0.1, 0.95, 0.55]}),
            ("Extend wider", "edit.extend", {"direction": "wider", "amount": "0.5"}),
            ("Restyle as anime", "edit.restyle", {"style": "anime"}),
            ("Swap outfit", "edit.outfit_swap", {"outfit": "a made-up dark green wool coat"})):
        job, res, secs = c.job(f"Real check: {title.lower()}", block, {"image": base, **params})
        checks = (res.get("checks") or [{}])[0] if res.get("checks") else {}
        c.record(title, job["state"] == "done", f"{secs} s; checks {json.dumps(checks)[:160]}")
        c.keep(title.lower().replace(" ", "-"), res.get("files"))
    c.keep("edit-source", c.app.library.get(base)["files"].get("image", []))


CHECKS = {"characters": check_characters, "edits": check_edits}


def run(parts=ALL_PARTS, app: VyruApp | None = None, say=print) -> int:
    app = app or VyruApp()
    app.runner.tick(force=True)
    if "game" in app.runner.pause_reasons:
        say("A game is running; the check waits for another time.")
        return 2
    out = app.paths.logs / time.strftime("partscheck-%Y%m%d-%H%M")
    out.mkdir(parents=True, exist_ok=True)
    c = Check(app, out, say)
    c.lines += [f"Vyru parts real check — {time.strftime('%Y-%m-%d %H:%M')} (made-up material only)", ""]
    temps = TempLog(app, out / "temperature.csv")
    temps.start()
    t0 = time.time()
    try:
        services = app.services()
        c.record("Ollama answers", services["ollama"])
        c.record("ComfyUI answers", services["comfyui"])
        for part in parts:
            fn = CHECKS.get(part)
            if not fn:
                c.note(part, "no real check for this part yet")
                continue
            temps.phase = part
            try:
                fn(c)
            except Exception as e:  # noqa: BLE001 — one broken part must not hide the others
                c.record(f"{part}: ran to the end", False, f"{type(e).__name__}: {str(e)[:300]}")
    finally:
        temps.stop_flag.set()
        temps.join(10)
        app.check_models.release()
        app.gpu.release_all()
    t = [r[2] for r in temps.rows if r[2] is not None]
    c.lines += ["", f"Card temperature: peak {max(t) if t else '-'} °C, average {round(sum(t) / len(t), 1) if t else '-'} °C",
                f"Whole run: {round((time.time() - t0) / 60, 1)} minutes", f"Files: {out}"]
    passed = sum(1 for x in c.report["checks"] if x["ok"])
    failed = len(c.report["checks"]) - passed
    c.lines.append(f"Done: {passed} passed, {failed} failed.")
    (out / "report.txt").write_text("\n".join(c.lines) + "\n", encoding="utf-8")
    (out / "report.json").write_text(json.dumps(c.report, indent=1, ensure_ascii=False), encoding="utf-8")
    say("\n".join(c.lines[-4:]))
    return 0 if failed == 0 else 1
