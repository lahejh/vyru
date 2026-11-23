"""3D layout: Gemma names parts and relations, Vyru does the numbers; Gemma checks the render with yes/no questions.
Made-up designs only, with stand-ins for Gemma, Blender and SketchUp."""
from __future__ import annotations

import copy
import json
import sys
from pathlib import Path

from app import design3d as d3
from app import layout3d as L
from app.standins import FakeSketchUp
from tests.helpers import AppTestCase


def example(kind):
    return copy.deepcopy(next(e["answer"] for e in L.EXAMPLES if e["answer"]["kind"] == kind))


class Layout(AppTestCase):
    def test_the_towel_ring_plate_is_on_the_wall_above_the_ring(self):
        spec = L.build_spec(example("towel ring"), {"width": 180, "depth": 60, "height": 220})
        parts = {p["name"]: p for p in spec["parts"]}
        self.assertEqual(d3.overall(spec), [180.0, 60.0, 220.0])
        plate, ring = parts["wall plate"], parts["ring"]
        self.assertGreater(plate["position_mm"][2], ring["position_mm"][2], "the plate is at the top, not the bottom")
        self.assertAlmostEqual(plate["position_mm"][1] + plate["size_mm"][1], 60.0, 0, "the plate is at the back, on the wall")
        self.assertEqual(d3.problems(spec), [])

    def test_a_mug_handle_touches_the_curved_cup_on_its_right_halfway_up(self):
        spec = L.build_spec(example("mug"), {"width": 120, "depth": 90, "height": 100})
        cup, handle = spec["parts"]
        self.assertGreater(handle["position_mm"][0], cup["position_mm"][0] + cup["size_mm"][0] / 2)
        self.assertTrue(d3.touches(cup, handle))
        self.assertEqual(d3.problems(spec), [])

    def test_table_legs_stand_under_the_corners_and_nothing_floats(self):
        spec = L.build_spec(example("side table"), {"width": 600, "depth": 400, "height": 550})
        self.assertEqual(d3.overall(spec), [600.0, 400.0, 550.0])
        top = next(p for p in spec["parts"] if p["name"] == "top")
        legs = [p for p in spec["parts"] if "leg" in p["name"]]
        self.assertEqual({p["position_mm"][2] for p in legs}, {0.0})
        self.assertTrue(all(abs(p["position_mm"][2] + p["size_mm"][2] - top["position_mm"][2]) < 1 for p in legs))
        self.assertEqual(d3.problems(spec), [])

    def test_a_round_part_can_lie_down(self):
        raw = {"kind": "towel bar", "parts": [
            {"name": "plate", "shape": "box", "size_mm": [40, 8, 40]},
            {"name": "bar", "shape": "cylinder", "axis": "left-right", "size_mm": [500, 20, 20]}],
            "relations": [{"part": "plate", "rel": "on_wall"}, {"part": "bar", "rel": "in_front_of", "to": "plate"}]}
        spec = L.build_spec(raw, None)
        bar = next(p for p in spec["parts"] if p["name"] == "bar")
        self.assertEqual(bar["size_mm"], [500.0, 20.0, 20.0])
        built = next(p for p in d3.for_builders(spec)["parts"] if p["name"] == "bar")
        self.assertEqual((built["size_mm"], built["rotation_deg"]), ([20.0, 20.0, 500.0], [0, 90, 0]))
        centre = lambda p: [p["position_mm"][i] + p["size_mm"][i] / 2 for i in range(3)]  # noqa: E731
        self.assertEqual(centre(bar), centre(built), "turned about its own centre")


LOOKS = {"n": 0}


def gemma(body):
    text = json.dumps(body.get("messages") or "")
    if "plain yes/no questions" in text:
        return json.dumps({"questions": ["Is the lip a thin flared edge at the top of the vase?"]})
    if "answer each question with yes or no" in text:
        LOOKS["n"] += 1
        return json.dumps({"answers": [{"answer": "no" if LOOKS["n"] == 1 else "yes", "why": "a wide flat disc on top"}]})
    if "is no (" in text:   # the fix after the look
        return json.dumps({"kind": "vase", "fixed": "The lip is now part of the vase's outline.", "parts": [
            {"name": "vase", "shape": "turned", "size_mm": [150, 150, 300], "wall_mm": 5,
             "profile_mm": [[90, 0], [150, 120], [70, 260], [95, 300]], "material": "clay"}],
            "relations": [{"part": "vase", "rel": "on_floor"}]})
    return json.dumps({"kind": "vase", "parts": [
        {"name": "vase", "shape": "turned", "size_mm": [150, 150, 280], "profile_mm": [[90, 0], [150, 120], [70, 280]], "material": "clay"},
        {"name": "lip", "shape": "cylinder", "size_mm": [150, 150, 20], "material": "clay"}],
        "relations": [{"part": "vase", "rel": "on_floor"}, {"part": "lip", "rel": "on_top_of", "to": "vase"}]})


class RenderCheck(AppTestCase):
    ollama_responder = staticmethod(gemma)

    def setUp(self):
        super().setUp()
        LOOKS["n"] = 0
        self.app.blender_command = [sys.executable, str(Path(__file__).resolve().parents[1] / "app" / "standins" / "blender.py")]
        self.su = FakeSketchUp("21.0")
        self.app.settings.set("sketchup_port", self.su.port)

    def tearDown(self):
        self.su.close()
        super().tearDown()

    def test_gemma_looks_at_the_render_and_a_no_is_fixed(self):
        jid = self.app.jobs.create("made-up vase", [{"name": "s", "block": "design3d.build", "params": {
            "what": "a clay vase with a thin flared lip", "width": "15 cm", "depth": "15 cm", "height": "30 cm"}}],
            "standard", start_now=True)
        self.app.runner.run_next()
        job = self.app.jobs.get(jid)
        self.assertEqual(job["state"], "done", job["error_plain"])
        item = self.app.library.get(job["steps"][0]["result"]["design"])
        self.assertEqual([p["name"] for p in item["data"]["spec"]["parts"]], ["vase"])
        self.assertEqual(item["data"]["fixed"], "The lip is now part of the vase's outline.")
        self.assertTrue(all(a["ok"] for a in item["data"]["checked"]["looked"]))


def edit_gemma(body):
    text = json.dumps(body.get("messages") or "")
    if "You change one part" in text and "taller" in text:
        return json.dumps({"part": "front left leg", "change": "size", "size_mm": [35, 35, 600]})
    if "You change one part" in text:
        return json.dumps({"part": "all", "change": "material", "material": "Made-up oak"})
    return json.dumps(example("side table"))


class Edits(AppTestCase):
    ollama_responder = staticmethod(edit_gemma)

    def setUp(self):
        super().setUp()
        self.app.blender_command = [sys.executable, str(Path(__file__).resolve().parents[1] / "app" / "standins" / "blender.py")]
        self.su = FakeSketchUp("21.0")
        self.app.settings.set("sketchup_port", self.su.port)

    def tearDown(self):
        self.su.close()
        super().tearDown()

    def run_job(self, block, params):
        jid = self.app.jobs.create("made-up 3D", [{"name": "s", "block": block, "params": {**params, "poll": 0.02, "no_look": True}}],
                                   "standard", start_now=True)
        self.app.runner.run_next()
        job = self.app.jobs.get(jid)
        self.assertEqual(job["state"], "done", job["error_plain"])
        return job["steps"][0]["result"]

    def test_taller_legs_lift_the_top_and_make_it_oak_uses_the_material(self):
        did = self.run_job("design3d.build", {"what": "a made-up side table", "width": "50 cm", "depth": "40 cm", "height": "55 cm"})["design"]
        res = self.run_job("design3d.edit", {"design": did, "change": "make the legs 5 cm taller"})
        self.assertIn("4 parts", res["change"])
        spec = self.app.library.get(did)["data"]["spec"]
        self.assertEqual(d3.overall(spec)[2], 600.0, "the top went up with the legs")
        self.assertEqual(d3.problems(spec), [])
        self.app.library.add("material", "Made-up oak", files={"albedo": [str(self.root / "a.png")]}, data={"colour": [0.6, 0.4, 0.2]})
        self.run_job("design3d.edit", {"design": did, "change": "make it oak"})
        spec = self.app.library.get(did)["data"]["spec"]
        self.assertEqual({p["material"] for p in spec["parts"]}, {"Made-up oak"})
        self.assertTrue(next(m for m in spec["materials"] if m["name"] == "Made-up oak")["albedo"].endswith("a.png"))
