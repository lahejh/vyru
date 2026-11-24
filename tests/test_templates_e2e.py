"""Every template runs end to end against the stand-ins (made-up values for every need)."""
import io
import json
import sys
from pathlib import Path

from PIL import Image

from app.guide.templates import fill_params
from app.standins import sample_video, sample_wav
from tests import story_gemma
from tests.helpers import AppTestCase

NO_GPU_STANDIN: set = set()


def made_up_gemma(body):
    fmt = body.get("format")
    props = set((fmt or {}).get("properties", {})) if isinstance(fmt, dict) else set()
    text = json.dumps(body.get("messages") or body.get("prompt") or "")
    if "character cards" in text:
        return json.dumps({"name": "Tavi", "look": "a slim made-up courier with teal hair", "fixed_traits": ["teal hair"],
                           "outfit": "a black jacket"})
    if props == {"panels"} and "comic strip" in text:
        return json.dumps({"panels": [{"scene": f"made-up panel {k}", "words": f"Tavi: line {k}"} for k in range(4)]})
    if props == {"shots"}:
        return json.dumps({"shots": [{"start": "new", "scene": "a made-up kite", "motion": "it flies", "seconds": 4},
                                     {"start": "continue", "motion": "it loops", "seconds": 4}]})
    if "You describe physical objects" in text:
        from tests.test_design3d import SIDE_TABLE
        return json.dumps(SIDE_TABLE)
    return story_gemma.scripted_writer(body)


def png(size=(1024, 1024), colour=(120, 90, 200)) -> bytes:
    buf = io.BytesIO()
    im = Image.new("RGB", size, colour)
    im.paste((240, 220, 40), (size[0] // 3, size[1] // 3, size[0] // 2, size[1] // 2))
    im.save(buf, "PNG")
    return buf.getvalue()


class EveryTemplateTests(AppTestCase):
    ollama_responder = staticmethod(made_up_gemma)

    def setUp(self):
        super().setUp()
        self.comfy.image_bytes = png()
        self.app.audio_command = [sys.executable, str(Path(__file__).resolve().parents[1] / "app" / "standins" / "audio_worker.py")]
        self.app.blender_command = [sys.executable, str(Path(__file__).resolve().parents[1] / "app" / "standins" / "blender.py")]
        self.pid = self.app.create_project("Made-up harbour")
        store = self.app.story(self.pid)
        store.update_story({"premise": "A made-up girl finds a made-up lantern.", "lengths": {"chapter_words": "300-400",
                                                                                              "panels": "3-4"}})
        store.upsert_character({"name": "Mira", "description": "made-up heroine"})
        # chapter 1 written, storyboarded and drawn, so chapter templates have something to work on
        for block in ("writing.write", "writing.storyboard", "comic.draw_panels"):
            self.run_steps([{"name": block, "block": block, "params": {"count": 1, "chapter": 1, "checks": [],
                                                                         "poll": 0.02}}])
        self.store = store
        self.picture = self.root / "made_up.png"
        self.picture.write_bytes(png())
        clip = self.root / "clip.mp4"
        clip.write_bytes(sample_video())
        self.video = self.app.library.add("result", "made-up clip", files={"video": [str(clip)]}, tags=["video"])
        cid = self.app.library.add("character", "Tavi", data={"card": {"name": "Tavi", "look": "made-up", "fixed_traits": []},
                                                              "state": "ready", "style": "manhwa"})
        sheet = self.root / "sheet.png"
        sheet.write_bytes(png((1216, 832)))
        self.app.library.set_files(cid, "sheet", [str(sheet)])
        self.app.library.set_files(cid, "image", [str(sheet)])
        self.character = cid
        sample = self.root / "voice.wav"
        sample.write_bytes(sample_wav(10.0, 24000))
        self.voice = self.app.library.add("voice", "Made-up narrator", data={"language": "en"})
        self.app.library.set_files(self.voice, "sample", [str(sample)])
        from tests.test_design3d import SIDE_TABLE
        self.design = self.app.library.add("place", "made-up table", data={"spec": SIDE_TABLE}, tags=["design"])
        self.novel = self.root / "novel.txt"
        self.novel.write_text("Chapter 1\n\n" + "Made-up Mira found a made-up lantern. " * 80 + "\n\nChapter 2\n\n"
                              + "Made-up Mira carried it home. " * 80, encoding="utf-8")

    def run_steps(self, steps, weight="heavy"):
        jid = self.app.jobs.create("made-up", steps, weight, project_id=self.pid, start_now=True)
        self.app.runner.run_next()
        return self.app.jobs.get(jid)

    def value(self, need):
        k, kind = need.key, need.kind
        if need.choices:
            return need.choices[0].value
        if kind == "image":
            return str(self.picture)
        if kind == "item":
            return {"character": self.character, "voice": self.voice, "place": self.design,
                    "material": ""}.get(need.item_kind.split("|")[0], self.video)   # several kinds: the first
        if kind == "file":
            return str(self.novel)
        if kind == "size":
            return "80 cm"
        if kind == "range":
            return "300-400"
        if kind == "number":
            return 1 if k in ("chapter", "count") else 4
        if k == "script":
            return "INT. MADE-UP HARBOUR - NIGHT\nMira holds the made-up lantern. " * 8
        if k in ("sounds",):
            return "a made-up door creak\na made-up gull"
        if k == "text" or k == "lines":
            return "Made-up line one.\nMade-up line two."
        return "a made-up " + k

    def test_every_template_runs(self):
        """Each launch template, filled with made-up values, runs to the end on the stand-ins"""
        failures = []
        for tid, t in sorted(self.app.templates.items()):
            if tid in NO_GPU_STANDIN:
                continue
            values = {n.key: self.value(n) for n in t.needs}
            steps = [{"name": s["name"], "block": s["block"], "params": {**fill_params(s.get("params", {}), values),
                                                                         "poll": 0.02, "checks": []}}
                     for s in t.steps]
            job = self.run_steps(steps, t.weight)
            if job["state"] != "done":
                where = [ln for f in self.app.paths.logs.glob("vyru-*.log") for ln in f.read_text(encoding="utf-8").splitlines()
                         if '"job_failed"' in ln and job["id"] in ln]
                failures.append(f"{tid}: {job['state']} — {job.get('error_plain') or job.get('error_code')} {where[-1:] }")
        self.assertEqual(failures, [])
