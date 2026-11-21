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


if __name__ == "__main__":
    unittest.main()
