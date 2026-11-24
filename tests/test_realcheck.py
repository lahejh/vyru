"""Real check — the GPU session script, rehearsed against the stand-ins."""
import json
import unittest

from app import realcheck
from tests.helpers import AppTestCase
from tests.test_guide import scripted_gemma


class RealCheckRehearsal(AppTestCase):
    ollama_responder = staticmethod(scripted_gemma)

    def test_rehearsal_writes_report_temperatures_and_pictures(self):
        """The real check runs end to end on stand-ins and leaves a report, temperatures and pictures"""
        self.comfy.run_seconds = 0.2
        realcheck.PAUSE_AFTER, realcheck.PAUSED_FOR = 0.1, 1.2
        out = self.root / "logs" / "realcheck-test"
        code = realcheck.run(out, say=lambda *_: None, ask=lambda _: "", app=self.app)
        report = json.loads((out / "report.json").read_text())
        names = {c["name"]: c["ok"] for c in report["checks"]}
        self.assertTrue(names["A MOSS picture draws"], report)
        self.assertTrue(names["Gemma freed the card after replying"])
        self.assertTrue((out / "temperature.csv").exists())
        self.assertTrue(list(out.glob("picture-*.png")))
        self.assertIn(code, (0, 1))

    def test_refuses_while_gaming(self):
        """The real check won't start while a game is running"""
        self.smi.play(7, "C+G", r"D:\MadeUp\madeup.exe", 3000)
        self.assertEqual(realcheck.run(self.root / "x", say=lambda *_: None, ask=lambda _: "", app=self.app), 2)


class QualityCheckRehearsal(AppTestCase):
    def test_quality_rehearsal_runs_end_to_end(self):
        """The quality checks' real check runs end to end on stand-ins and saves its pictures and report"""
        code = realcheck.quality(app=self.app, say=lambda *_: None)
        [out] = list(self.app.paths.logs.glob("qualitycheck-*"))
        report = json.loads((out / "report.json").read_text())
        names = [c["name"] for c in report["checks"]]
        self.assertIn("ComfyUI answers", names)
        self.assertIn("Checked drawing (loop-neon)", names)
        self.assertTrue(list(out.glob("sheet-*.png")))
        self.assertIn(code, (0, 1))  # stand-in pictures are 1 px, so most checks are skipped there


class WritingCheckRehearsal(AppTestCase):
    from tests.story_gemma import scripted_writer
    ollama_responder = staticmethod(scripted_writer)

    def test_writing_rehearsal_runs_end_to_end(self):
        """The writing real check runs end to end on stand-ins: a chapter, its webtoon, an imported novel"""
        code = realcheck.writing(app=self.app, say=lambda *_: None)
        [out] = list(self.app.paths.logs.glob("writingcheck-*"))
        report = json.loads((out / "report.json").read_text())
        names = {c["name"]: c["ok"] for c in report["checks"]}
        self.assertTrue(names["One made-up chapter written with its checked memory"], report)
        self.assertTrue(names["Webtoon chapter end to end"], report)
        self.assertTrue(names["Made-up novel imported into two chapters"], report)
        self.assertTrue((out / "story-written" / "chapters" / "0001.md").exists())
        self.assertTrue(list((out / "slices").glob("*.jpg")))
        self.assertIn(code, (0, 1))


class GuideComparisonRehearsal(AppTestCase):
    ollama_responder = staticmethod(scripted_gemma)

    def test_guide_models_compared_on_the_same_requests(self):
        """Every local model that fits the card plans the same made-up requests; the report says how each did"""
        self.assertEqual(realcheck.compare_guides(app=self.app, say=lambda *_: None), 0)
        [out] = list(self.app.paths.logs.glob("guidecheck-*"))
        [row] = json.loads((out / "report.json").read_text())
        self.assertEqual(row["model"], "gemma-test:latest")
        self.assertEqual(len(row["tasks"]), len(realcheck.GUIDE_TASKS))
        self.assertTrue(row["tasks"][0]["template_ok"])


class ServeRehearsal(AppTestCase):
    def test_page_served_for_a_while_and_stopped_by_a_note(self):
        """The live-page mode serves Vyru's real page and stops when the stop note appears"""
        import threading
        import urllib.request
        self.app.settings.set("port", 18790)
        t = threading.Thread(target=realcheck.serve_for, kwargs={"minutes": 1, "app": self.app, "say": lambda *_: None, "port": 18790})
        t.start()
        page = b""
        for _ in range(50):
            try:
                page = urllib.request.urlopen("http://127.0.0.1:18790/", timeout=2).read()
                break
            except OSError:
                import time
                time.sleep(0.1)
        (self.app.paths.root / "inbox").mkdir(exist_ok=True)
        (self.app.paths.root / "inbox" / "stop-serve").write_text("")
        t.join(15)
        self.assertIn(b"Vyru", page)
        self.assertFalse(t.is_alive())

    def tearDown(self):
        try:
            super().tearDown()
        except Exception:  # noqa: BLE001 — serve_for already closed the app
            pass


class SandboxTests(unittest.TestCase):
    def test_sandbox_keeps_real_code_and_settings_but_its_own_projects(self):
        """The live-page test runs on a made-up sandbox: real code and settings, your own work never shown"""
        import shutil
        from app.core import VyruApp
        from app.paths import Paths, SandboxPaths
        from app.standins import FakeComfy, FakeOllama, FakeSmi
        from tests.helpers import temp_root
        root = temp_root()
        real = Paths(root).ensure()
        real.settings_file.write_text('{"temp_pause_c": 77}', encoding="utf-8")
        (real.projects / "your-own-project").mkdir()
        ollama, comfy = FakeOllama(), FakeComfy()
        try:
            import os
            os.environ["VYRU_ROOT"] = str(root)
            try:
                app = realcheck.sandbox_app("unittest")
            finally:
                del os.environ["VYRU_ROOT"]
            app.close()
            box = app.paths.sandbox
            self.assertIsInstance(app.paths, SandboxPaths)
            self.assertEqual(app.paths.templates, real.templates)
            self.assertTrue(str(box).startswith(str(real.logs)))
            self.assertEqual(app.settings.get("temp_pause_c"), 77)
            self.assertEqual(app.paths.database.parent, box / "data")
            self.assertFalse((box / "projects" / "your-own-project").exists())
            self.assertFalse(real.database.exists())
            app2 = VyruApp(SandboxPaths(box, root), smi_runner=FakeSmi(), ollama_url=ollama.url, comfy_url=comfy.url)
            folder = app2.project_folder(app2.create_project("Made-up harbour story"))
            app2.close()
            self.assertTrue(str(folder).startswith(str(box)))
            self.assertEqual([p.name for p in real.projects.iterdir()], ["your-own-project"])
        finally:
            ollama.close()
            comfy.close()
            shutil.rmtree(root, ignore_errors=True)


class GamesNowTests(unittest.TestCase):
    def test_lists_what_counts_as_a_game_and_why(self):
        """The games look-up names each program on the card, why it counts (or doesn't), and what it sees of the
        program in front"""
        from app.config import Settings
        from app.engine.gpu import GpuMonitor
        from app.standins import FakeSmi
        smi = FakeSmi()
        smi.processes = [(1, "C+G", r"D:\Made Up\madeup.exe", 900), (2, "C+G", r"C:\Windows\explorer.exe", 50),
                         (3, "C+G", r"D:\Games\mine.exe", 400)]
        smi.front, smi.usage = (1, True), {1: 88}
        s = Settings(None)
        s.set("game_list", ["mine.exe"])
        s.set("seen_games", ["madeup.exe"])
        out = []
        realcheck.games_now(GpuMonitor(smi), s, out.append)
        text = out[0]
        self.assertIn("In front: pid 1, full screen: True", text)
        self.assertIn("GAME  madeup.exe", text)
        self.assertIn("sm 88%", text)
        self.assertIn("saw it being played", text)
        self.assertIn("normal Windows program", text)
        self.assertIn("GAME  mine.exe", text)
        self.assertIn("you marked it as a game", text)


class PartsRehearsal(AppTestCase):
    """The parts real check, rehearsed against the stand-ins (made-up material only)."""
    @staticmethod
    def ollama_responder(body):
        from tests.test_characters import made_up_gemma
        return made_up_gemma(body)

    def test_characters_and_edits_rehearsal(self):
        """Every step of the characters and edits real check runs and is recorded"""
        from app import realcheck2
        import io
        import random
        from PIL import Image

        def varied():   # every picture, and every part of it, different (so sheet views aren't duplicates)
            im = Image.new("RGB", (1216, 832), (random.randint(0, 255), 120, 90))
            for _ in range(40):
                x, y = random.randint(0, 1150), random.randint(0, 780)
                im.paste((random.randint(0, 255), random.randint(0, 255), random.randint(0, 255)), (x, y, x + 60, y + 50))
            buf = io.BytesIO()
            im.save(buf, "PNG")
            return buf.getvalue()
        self.comfy.image_bytes = varied
        out = []
        code = realcheck2.run(("characters", "edits"), app=self.app, say=out.append)
        text = " | ".join(line for line in out if line.startswith(("FAIL", "INFO")) and "card" not in line)
        self.assertEqual(code, 0, text[:1500])
        report = sorted(self.app.paths.logs.glob("partscheck-*/report.json"))[-1]
        names = [c["name"] for c in json.loads(report.read_text())["checks"]]
        for want in ("Character card and four sheet options", "Scene drawn from the reference sheet; the character matches it", "Fix a spot",
                     "Extend wider", "Style kit saved from frames"):
            self.assertIn(want, names)


class MediaPartsRehearsal(AppTestCase):
    def test_video_audio_timeline_rehearsal(self):
        """Every step of the video, audio and timeline real check runs and is recorded"""
        import sys
        from pathlib import Path
        from app import realcheck2
        from tests.test_characters import png
        self.comfy.image_bytes = png(832, 480)
        self.app.audio_command = [sys.executable, str(Path(realcheck2.__file__).with_name("standins") / "audio_worker.py")]
        out = []
        code = realcheck2.run(("video", "audio", "timeline"), app=self.app, say=out.append)
        self.assertEqual(code, 0, " | ".join(x for x in out if x.startswith(("FAIL", "INFO")))[:1500])


class WiderChecksRehearsal(AppTestCase):
    """The wider real checks (several examples of each part), rehearsed on the stand-ins."""
    @staticmethod
    def ollama_responder(body):
        from tests.test_characters import made_up_gemma
        from tests.test_design3d import gemma_3d
        from tests.test_video_audio import shots_gemma
        text = json.dumps(body.get("messages") or body.get("prompt"))
        if "character cards" in text:
            return made_up_gemma(body)
        if "for a 3D program" in text or "change one part of a 3D design" in text:
            return gemma_3d(body)
        return shots_gemma(body)

    def setUp(self):
        super().setUp()
        import io
        import random
        import sys
        from pathlib import Path
        from PIL import Image
        from app import realcheck2

        def varied():
            im = Image.new("RGB", (832, 480), (random.randint(0, 255), 120, 90))
            for _ in range(40):
                x, y = random.randint(0, 770), random.randint(0, 430)
                im.paste((random.randint(0, 255), random.randint(0, 255), random.randint(0, 255)), (x, y, x + 60, y + 50))
            buf = io.BytesIO()
            im.save(buf, "PNG")
            return buf.getvalue()
        self.comfy.image_bytes = varied
        self.app.settings.set("internet_allowed", False)   # a rehearsal never downloads
        self.app.audio_command = [sys.executable, str(Path(realcheck2.__file__).with_name("standins") / "audio_worker.py")]
        self.app.blender_command = [sys.executable, str(Path(realcheck2.__file__).with_name("standins") / "blender.py")]

    def run_parts(self, parts):
        from unittest import mock
        from app import realcheck2, realcheck3
        from tests.helpers import temp_root
        from app.core import VyruApp
        boxes = []

        def sandbox(name="x"):
            boxes.append(VyruApp(temp_root(), smi_runner=self.smi, ollama_url=self.ollama.url, comfy_url=self.comfy.url))
            return boxes[-1]
        out = []
        with mock.patch("app.realcheck.sandbox_app", sandbox), mock.patch.object(realcheck3, "STANDIN", True):
            code = realcheck2.run(parts, app=self.app, say=out.append)
        for box in boxes:
            self.assertFalse(box.paths.root == self.app.paths.root and box is self.app)
        return code, out

    def test_characters_edits_videos_timeline(self):
        """Three characters with three scenes each, edits on four kinds of picture, seven videos and a full timeline"""
        code, out = self.run_parts(("characters_more", "edits_more", "video_more", "timeline_more"))
        fails = [x for x in out if x.startswith("FAIL")]
        # stand-in limits: no faces to compare, the long video's plan comes from a scripted Gemma
        self.assertEqual(fails, [], " | ".join(x for x in out if x.startswith(("FAIL", "INFO")))[:2500])
        passes = [x for x in out if x.startswith("PASS")]
        self.assertGreaterEqual(len(passes), 25)

    def test_build_of_22_nov_new_models_webtoon_and_series_look(self):
        """The 30-item build's real checks, rehearsed: quick tests of the new models, the realistic look test, a
        made-up chapter with every special panel drawn by the chain and lettered, and the series look test"""
        from tests.test_panel_engine import install
        install(self.app, "moss", "anima", "nova", "zimage", "klein4b")
        code, out = self.run_parts(("new_models", "webtoon", "series_look"))
        fails = [x for x in out if x.startswith("FAIL")]
        self.assertEqual(fails, [], " | ".join(x for x in out if x.startswith(("FAIL", "INFO")))[:2500])
        self.assertGreaterEqual(len([x for x in out if x.startswith("PASS")]), 7)

    def test_voices_designs_cleanup(self):
        """Longer and different voices, three 3D objects and cleanup in a sandbox"""
        code, out = self.run_parts(("voices_more", "design_more", "cleanup_more"))
        fails = [x for x in out if x.startswith("FAIL")]
        self.assertEqual(fails, [], " | ".join(x for x in out if x.startswith(("FAIL", "INFO")))[:2500])


class EarlierScenesTests(AppTestCase):
    def test_edits_can_reuse_scenes_of_the_made_up_characters(self):
        """Run on their own, the wider edit checks use scenes drawn earlier with the made-up characters"""
        from app.realcheck2 import Check
        from app.realcheck3 import _earlier_scenes
        from tests.test_characters import png
        pic = self.root / "made_up_scene.png"
        pic.write_bytes(png(64, 48))
        real = self.app.library.add("character", "Made-up Odile", data={"style": "realistic"}, tags=["realcheck"])
        anime = self.app.library.add("character", "Made-up Kenji", data={"style": "anime"}, tags=["realcheck"])
        a = self.app.library.add("result", "scene", files={"image": [str(pic)]}, recipe={"asked": {"prompt": "x", "characters": [anime]}})
        r = self.app.library.add("result", "scene", files={"image": [str(pic)]}, recipe={"asked": {"prompt": "x", "characters": [real]}})
        self.app.library.add("result", "clip", files={"image": [str(pic)], "video": [str(pic)]},
                             recipe={"asked": {"prompt": "x", "characters": [real]}})
        c = Check.__new__(Check)
        c.app = self.app
        self.assertEqual(_earlier_scenes(c), [r, a])
