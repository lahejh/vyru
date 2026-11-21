"""Real check — the GPU session script, rehearsed against the stand-ins."""
import json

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
        self.smi.processes.append((7, "C+G", r"C:\XboxGames\MadeUp\madeup.exe", 3000))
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
