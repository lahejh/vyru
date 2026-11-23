"""The 3D page's API: sizes asked (never guessed), the view's parts and size line, exports into the project folder,
changes read back from SketchUp, people needing MPFB shown first. Made-up designs, stand-ins only."""
from __future__ import annotations

import copy
import json
import sys
from pathlib import Path

from app import design3d as d3
from app import layout3d as L
from app.server import route
from app.standins import FakeSketchUp
from tests.helpers import AppTestCase


def get(app, path, **q):
    return route(app, "GET", "/api/" + path, {k: [str(v)] for k, v in q.items()}, {})


def post(app, path, body=None):
    return route(app, "POST", "/api/" + path, {}, body or {})


class DesignApi(AppTestCase):
    def setUp(self):
        super().setUp()
        self.app.blender_command = [sys.executable, str(Path(__file__).resolve().parents[1] / "app" / "standins" / "blender.py")]
        self.su = FakeSketchUp("25.0")
        self.app.settings.set("sketchup_port", self.su.port)
        self.pid = post(self.app, "projects", {"name": "Made-up flat"})["id"]
        spec = L.build_spec(copy.deepcopy(next(e["answer"] for e in L.EXAMPLES if e["answer"]["kind"] == "side table")),
                            {"width": 500, "depth": 400, "height": 550})
        f = self.root / "made" / "t.png"
        f.parent.mkdir(parents=True, exist_ok=True)
        from PIL import Image
        Image.new("RGB", (32, 32)).save(f)
        self.did = self.app.library.add("place", "Made-up side table", data={"spec": spec, "history": [], "what": "a side table"},
                                        files={"image": [str(f)]}, tags=["design", "3d"], project_id=self.pid)

    def tearDown(self):
        self.su.close()
        super().tearDown()

    def run_jobs(self):
        while self.app.runner.run_next():
            pass

    def test_a_size_is_asked_never_guessed(self):
        self.assertTrue(post(self.app, "designs", {"what": "a made-up bench"})["ask_size"])
        self.assertIn("job", post(self.app, "designs", {"what": "a made-up bench, 120 x 40 x 45 cm", "project": self.pid}))

    def test_the_view_has_the_size_line_and_every_part(self):
        v = get(self.app, f"designs/{self.did}")
        self.assertEqual(v["size_line"], "50 × 40 × 55 cm")
        self.assertEqual(len(v["parts"]), 6)
        self.assertIn("cm", v["parts"][0]["size_line"])
        self.assertEqual([x["name"] for x in get(self.app, "designs", project=self.pid)["designs"]], ["Made-up side table"])

    def test_exports_land_in_the_project_folder(self):
        for kind, ext in (("stl", ".stl"), ("blender", ".blend"), ("sketchup", ".skp")):
            post(self.app, f"designs/{self.did}/export", {"kind": kind})
            self.run_jobs()
            ex = get(self.app, f"designs/{self.did}")["exports"][kind]
            self.assertTrue(ex["name"].endswith(ext), ex)
            self.assertTrue(Path(ex["path"]).is_file())
            self.assertEqual(Path(ex["path"]).parent.name, "exports")

    def test_changes_made_in_sketchup_come_back_as_one_step(self):
        spec = self.app.library.get(self.did)["data"]["spec"]
        self.su.handle("build", {"name": "Made-up side table", "parts": copy.deepcopy(spec["parts"]), "materials": []})
        self.su.parts["shelf"]["position_mm"][2] += 100   # moved up in SketchUp
        self.su.parts["top"]["material"] = "Made-up walnut"
        post(self.app, f"designs/{self.did}/from-sketchup")
        self.run_jobs()
        item = self.app.library.get(self.did)
        new = {p["name"]: p for p in item["data"]["spec"]["parts"]}
        old = {p["name"]: p for p in spec["parts"]}
        self.assertAlmostEqual(new["shelf"]["position_mm"][2], old["shelf"]["position_mm"][2] + 100, 1)
        self.assertEqual(new["top"]["material"], "Made-up walnut")
        self.assertIn("From SketchUp", item["data"]["last_change"])
        self.assertEqual(len(item["data"]["history"]), 1)

    def test_people_need_mpfb_shown_first(self):
        m = get(self.app, "designs/mpfb")
        self.assertEqual((m["file"], m["size"], m["installed"]), ("mpfb-2.0.16.zip", "42.9 MB", False))
        self.assertIn("needs", post(self.app, "designs/person", {"what": "a made-up tall woman"}))
