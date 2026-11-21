"""Connections — SketchUp add-on, Blender and AI Toolkit stand-ins."""
import sys
import tempfile
import unittest
from pathlib import Path

from app.clients.background import BlenderClient, TrainerRun
from app.clients.http import ServiceDown
from app.clients.sketchup import SketchUpClient, SketchUpError, to_mm
from app.standins import FAKE_BLENDER, FAKE_TRAINER, FakeSketchUp


class SketchUpTests(unittest.TestCase):
    def setUp(self):
        self.su = FakeSketchUp(version="21.0")
        self.c = SketchUpClient(self.su.port, timeout=5)

    def tearDown(self):
        self.su.close()

    def test_sizes_travel_in_millimetres(self):
        """Confirmed sizes are turned into millimetres before they reach SketchUp"""
        self.assertEqual(to_mm("75 cm"), 750)
        self.assertEqual(to_mm("30 in"), 762)
        self.assertEqual(to_mm("1.2 m"), 1200)

    def test_build_edit_one_part_and_undo(self):
        """A made-up design is built with named parts; one part is edited and undone"""
        self.assertEqual(self.c.hello()["sketchup"], "21.0")
        self.c.call("build", parts=[{"name": "top", "size_mm": [1200, 600, 25]},
                                    {"name": "leg_1", "size_mm": [50, 50, 725]}])
        self.c.call("set_size", name="top", axis="z", mm=30)
        parts = self.c.call("list_parts")
        self.assertEqual(parts["top"]["size_mm"], [1200, 600, 30])
        self.assertEqual(parts["leg_1"]["size_mm"], [50, 50, 725])  # only the part asked for changed
        self.c.call("undo")
        self.assertEqual(self.c.call("list_parts")["top"]["size_mm"], [1200, 600, 25])

    def test_old_versions_refuse_what_they_cant_do(self):
        """Older SketchUp versions refuse features they don't have, with a plain reason"""
        with self.assertRaises(SketchUpError):
            self.c.call("export", path="x.glb", format="glb")

    def test_closed_sketchup(self):
        """If SketchUp or the add-on isn't running, Vyru says so"""
        self.su.close()
        with self.assertRaises(ServiceDown):
            SketchUpClient(self.su.port, timeout=1).hello()
        self.su = FakeSketchUp()


class BackgroundProgramTests(unittest.TestCase):
    def test_blender_runs_in_background_and_returns_result(self):
        """Blender runs in the background without its window and hands back its result"""
        tmp = Path(tempfile.mkdtemp())
        fake = tmp / "fake_blender.py"
        fake.write_text(FAKE_BLENDER)
        # the stand-in takes Blender's arguments; '-P script' is ignored and the job file read after '--'
        client = BlenderClient([sys.executable, str(fake)])
        result = client.run(tmp / "render.py", {"frames": 3})
        self.assertEqual(result["frames"], 3)

    def test_trainer_progress_and_stop(self):
        """AI Toolkit runs hidden; Vyru follows its progress and can stop it"""
        tmp = Path(tempfile.mkdtemp())
        fake = tmp / "fake_trainer.py"
        fake.write_text(FAKE_TRAINER)
        run = TrainerRun([sys.executable, str(fake), "5"])
        self.assertEqual(run.wait(20), 0)
        self.assertEqual(run.progress, 1.0)
        slow = TrainerRun([sys.executable, str(fake), "500"])
        slow.stop()
        self.assertIsNotNone(slow.proc.poll())


if __name__ == "__main__":
    unittest.main()
