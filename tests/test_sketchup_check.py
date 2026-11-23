"""Installing the SketchUp add-on and checking it — made-up folders and a stand-in SketchUp only."""
import shutil
import tempfile
import unittest
from pathlib import Path

from app import sketchup_check as sc
from app.clients.sketchup import SketchUpClient
from app.standins import FakeSketchUp


class SketchUpCheckTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="vyru-su-"))
        self.appdata = self.root / "AppData"
        progs = self.root / "Program Files"
        for year in (2016, 2021, 2023):
            d = progs / "SketchUp" / f"SketchUp {year}"
            if year == 2023:   # newer versions keep the program one folder deeper
                d = d / "SketchUp"
            d.mkdir(parents=True)
            (d / "SketchUp.exe").write_bytes(b"made-up")
        (self.appdata / "SketchUp" / "SketchUp 2021" / "SketchUp" / "Plugins").mkdir(parents=True)
        self.roots = [str(progs)]
        self.su = FakeSketchUp("23.1")
        self.out = []

    def tearDown(self):
        self.su.server.shutdown()
        shutil.rmtree(self.root, ignore_errors=True)

    def run_check(self, **kw):
        return sc.check(say=self.out.append, appdata=str(self.appdata), roots=self.roots, port=self.su.port,
                        client_factory=lambda p: SketchUpClient(p, timeout=5), wait=3, **kw)

    def test_installs_everywhere_and_checks_in_a_sketchup_it_starts(self):
        """2017 and later get the add-on (even a version never opened); the newest is started, used and closed"""
        started, killed = [], []

        class Proc:
            def kill(self):
                killed.append(True)
        code = self.run_check(pids=lambda: [], launch=lambda exe: started.append(exe) or Proc())
        text = "\n".join(self.out)
        self.assertEqual(code, 0, text)
        for year in (2021, 2023):
            self.assertTrue((self.appdata / "SketchUp" / f"SketchUp {year}" / "SketchUp" / "Plugins" / "vyru_addon.rb").is_file())
        self.assertFalse((self.appdata / "SketchUp" / "SketchUp 2016").exists())
        self.assertIn("SketchUp 2023", started[0])
        self.assertEqual(killed, [True])
        self.assertIn("cut-off cone", text)
        self.assertEqual(self.su.parts, {})            # undone: nothing left behind

    def test_an_open_sketchup_is_never_touched(self):
        """With SketchUp already open, it only gets a hello; nothing is built in your model and nothing is started"""
        started = []
        code = self.run_check(pids=lambda: [4242], launch=lambda exe: started.append(exe))
        self.assertEqual(code, 0, "\n".join(self.out))
        self.assertEqual(started, [])
        self.assertTrue(any("not touched" in x for x in self.out))
        self.assertEqual(self.su.parts, {})

    def test_building_in_the_open_sketchup_only_when_asked_and_undone(self):
        """With your OK (a new empty model open), the made-up design is built in it and undone again"""
        code = self.run_check(pids=lambda: [4242], launch=lambda exe: None, build_in_open=True)
        text = "\n".join(self.out)
        self.assertEqual(code, 0, text)
        self.assertIn("Built a made-up design", text)
        self.assertEqual(self.su.parts, {})

    def test_parts_vyru_made_are_listed_and_only_those_are_taken_out_when_asked(self):
        """An open SketchUp: Vyru's parts are listed (only looking); with your OK only they are taken out"""
        SketchUpClient(self.su.port).call("build", parts=[{"name": "made-up top", "shape": "box", "size_mm": [10, 10, 10],
                                                            "position_mm": [0, 0, 0]}])
        self.run_check(pids=lambda: [4242], launch=lambda exe: None)
        self.assertTrue(any("Parts made by Vyru in the open model: 1" in x for x in self.out))
        self.assertEqual(list(self.su.parts), ["made-up top"])
        code = self.run_check(pids=lambda: [4242], launch=lambda exe: None, clear_vyru_parts=True)
        self.assertEqual(code, 0)
        self.assertEqual(self.su.parts, {})

    def test_clearing_parts_never_starts_sketchup(self):
        started = []
        code = self.run_check(pids=lambda: [], launch=lambda exe: started.append(exe), clear_vyru_parts=True)
        self.assertEqual(code, 1)
        self.assertEqual(started, [])
