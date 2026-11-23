"""Build helper — only Vyru's own checks can be asked for."""
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

from app.buildhelper import ALLOWED, read_request, serve
from app.paths import Paths


class BuildHelperTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        self.paths = Paths(self.root)
        (self.root / "inbox").mkdir()

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def test_only_known_checks_run(self):
        """Only Vyru's own checks can be asked for; anything else is ignored"""
        ok = self.root / "inbox" / "a1.request"
        ok.write_text(json.dumps({"run": "selfcheck"}))
        self.assertEqual(read_request(ok)[0], "selfcheck")
        for bad in ({"run": "cmd /c del"}, {"run": ["selfcheck"]}, ["selfcheck"], {"cmd": "selfcheck"}):
            p = self.root / "inbox" / "b.request"
            p.write_text(json.dumps(bad))
            self.assertIsNone(read_request(p))
        self.assertEqual(set(ALLOWED), {"selfcheck", "realcheck", "check-installed", "setup", "node-info", "heatcheck",
                                        "qualitycheck", "writingcheck"})

    def test_runs_request_and_reports_done(self):
        """A request runs once, its output goes to a log, and a done file reports the result"""
        (self.root / "inbox" / "r1.request").write_text(json.dumps({"run": "selfcheck"}))
        (self.root / "inbox" / "evil.request").write_text(json.dumps({"run": "format"}))
        fake = self.root / "fake.py"
        fake.write_text("print('made-up check ran')")
        import app.buildhelper as bh
        old = dict(bh.ALLOWED)
        bh.ALLOWED["selfcheck"] = [str(fake)]
        try:
            serve(self.paths, once=True, python=sys.executable, say=lambda *_: None)
        finally:
            bh.ALLOWED.clear()
            bh.ALLOWED.update(old)
        done = json.loads((self.root / "inbox" / "r1.done").read_text())
        self.assertEqual(done["exit"], 0)
        self.assertIn("made-up check ran", (self.root / "logs" / "helper-r1.txt").read_text())
        self.assertTrue((self.root / "inbox" / "evil.ignored").exists())


    def test_a_real_check_waits_while_vyru_is_open(self):
        """A real check that finds Vyru open (exit 3) stays in the inbox and is tried again later"""
        (self.root / "inbox" / "r2.request").write_text(json.dumps({"run": "realcheck"}))
        fake = self.root / "fake3.py"
        fake.write_text("print('Vyru is open.'); raise SystemExit(3)")
        import app.buildhelper as bh
        old = dict(bh.ALLOWED)
        bh.ALLOWED["realcheck"] = [str(fake)]
        try:
            serve(self.paths, once=True, python=sys.executable, say=lambda *_: None)
        finally:
            bh.ALLOWED.clear()
            bh.ALLOWED.update(old)
        self.assertTrue((self.root / "inbox" / "r2.request").exists())
        self.assertFalse((self.root / "inbox" / "r2.done").exists())

    def test_old_check_runs_and_logs_are_tidied(self):
        """Each kind of check keeps only its newest run; helper logs keep five; your own files are never touched"""
        import os
        import time
        from app.housekeeping import prune
        logs = self.root / "logs"
        logs.mkdir(exist_ok=True)
        for k, name in enumerate(["partscheck-20261120-1000", "partscheck-20261121-1000", "partscheck-20261122-1000"]):
            (logs / name).mkdir()
            (logs / name / "made-up.png").write_bytes(b"x")
            os.utime(logs / name, (time.time() - 1000 + k, time.time() - 1000 + k))
        for k in range(8):
            f = logs / f"helper-{k:02d}-selfcheck.txt"
            f.write_text("made-up")
            os.utime(f, (time.time() - 500 + k, time.time() - 500 + k))
        (logs / "comfy-templates").mkdir()
        (self.root / "calibration").mkdir()
        got = prune(self.paths)
        self.assertEqual(sorted(p.name for p in logs.glob("partscheck-*")), ["partscheck-20261122-1000"])
        self.assertEqual(len(list(logs.glob("helper-*"))), 5)
        self.assertTrue((logs / "comfy-templates").is_dir() and (self.root / "calibration").is_dir())
        self.assertEqual(got["folders"], 2)


if __name__ == "__main__":
    unittest.main()
