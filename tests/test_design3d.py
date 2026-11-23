import unittest
"""3D design and materials — made-up designs only, with stand-ins for Gemma, Blender and SketchUp."""
import io
import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image

from app import design3d as d3
from app import materials as mt
from app.standins import FakeSketchUp
from tests.helpers import AppTestCase

SIDE_TABLE = {"kind": "side table", "parts": [
    {"name": "top", "shape": "box", "size_mm": [500, 400, 30], "position_mm": [0, 0, 520], "material": "oak"},
    {"name": "left leg", "shape": "box", "size_mm": [40, 40, 520], "position_mm": [0, 0, 0], "material": "oak"},
    {"name": "right leg", "shape": "box", "size_mm": [40, 40, 520], "position_mm": [460, 360, 0], "material": "oak"},
    {"name": "drawer handle", "shape": "cylinder", "size_mm": [60, 10, 10], "position_mm": [220, -10, 480], "material": "brass"}],
    "materials": [{"name": "oak", "color": [0.6, 0.45, 0.3], "finish": "satin"},
                  {"name": "brass", "color": [0.8, 0.65, 0.3], "finish": "polished", "metal": True}]}


def gemma_3d(body):
    text = json.dumps(body.get("messages") or "")
    if "You change one part of a 3D design" in text:
        return json.dumps({"part": "drawer handle", "change": "size", "size_mm": [60, 15, 15]})
    return json.dumps(SIDE_TABLE)


class SpecTests(AppTestCase):
    def test_overall_size_always_wins(self):
        """Gemma's numbers are scaled so the design is exactly the size you confirmed"""
        spec = d3.clean_spec(SIDE_TABLE, {"width": 600, "depth": 400, "height": 550})
        self.assertEqual(d3.overall(spec), [600.0, 400.0, 550.0])

    def test_edit_changes_only_one_part(self):
        """'5 mm thicker' changes that part only, growing around its centre"""
        spec = d3.clean_spec(SIDE_TABLE, None)
        new, what = d3.apply_edit(spec, {"part": "handle", "change": "size", "size_mm": [60, 15, 15]})
        changed = [p["name"] for p, q in zip(spec["parts"], new["parts"]) if p != q]
        self.assertEqual(changed, ["drawer handle"])
        self.assertIn("60 × 10 × 10 mm → 60 × 15 × 15 mm", what)

    def test_unknown_part_is_named(self):
        """Asking about a part that isn't there lists the parts that are"""
        from app.engine.watchdog import PlainError
        with self.assertRaises(PlainError) as e:
            d3.apply_edit(d3.clean_spec(SIDE_TABLE, None), {"part": "lid", "change": "remove"})
        self.assertIn("top", e.exception.plain)

    def test_sizes_need_units(self):
        """Sizes are read with their units"""
        self.assertEqual(d3.to_mm("75 cm"), 750.0)
        self.assertEqual(d3.to_mm("1,2 m"), 1200.0)


class DesignBlockTests(AppTestCase):
    ollama_responder = staticmethod(gemma_3d)

    def setUp(self):
        super().setUp()
        self.app.blender_command = [sys.executable, str(Path(__file__).resolve().parents[1] / "app" / "standins" / "blender.py")]
        self.su = FakeSketchUp("21.0")
        self.app.settings.set("sketchup_port", self.su.port)

    def tearDown(self):
        self.su.close()
        super().tearDown()

    def run_job(self, block, params, weight="standard"):
        jid = self.app.jobs.create("made-up 3D", [{"name": "s", "block": block, "params": {**params, "poll": 0.02}}], weight,
                                   start_now=True)
        self.app.runner.run_next()
        job = self.app.jobs.get(jid)
        self.assertEqual(job["state"], "done", job["error_plain"])
        return job["steps"][0]["result"]

    def test_build_edit_undo(self):
        """Built from confirmed sizes in SketchUp and Blender; one part edited with before/after; undo restores it"""
        res = self.run_job("design3d.build", {"what": "a made-up side table", "width": "60 cm", "depth": "40 cm",
                                              "height": "55 cm"})
        did = res["design"]
        self.assertEqual(res["overall_mm"], [600.0, 400.0, 550.0])
        self.assertEqual(sorted(self.su.parts), ["drawer handle", "left leg", "right leg", "top"])
        item = self.app.library.get(did)
        self.assertEqual(item["data"]["built_in"], "SketchUp and Blender")
        self.assertTrue(item["files"]["guide"])   # depth and outline for drawing it in a style
        old = next(p for p in item["data"]["spec"]["parts"] if p["name"] == "drawer handle")["size_mm"]
        res = self.run_job("design3d.edit", {"design": did, "change": "make the handle 5 mm thicker"})
        self.assertIn("drawer handle", res["change"])
        self.assertTrue(Path(res["before"]).is_file())
        item = self.app.library.get(did)
        handle = next(p for p in item["data"]["spec"]["parts"] if p["name"] == "drawer handle")
        want = [round(v + 5, 2) for v in old[1:]]           # 5 mm added to both thin sides of the handle, exactly
        self.assertEqual(handle["size_mm"][1:], want)
        self.assertEqual(self.su.parts["drawer handle"]["size_mm"][1:], want)
        self.run_job("design3d.edit", {"design": did, "undo": True})
        handle = next(p for p in self.app.library.get(did)["data"]["spec"]["parts"] if p["name"] == "drawer handle")
        self.assertEqual(handle["size_mm"], old)

    def test_no_sizes_no_build(self):
        """Nothing is built until the sizes are confirmed"""
        jid = self.app.jobs.create("made-up", [{"name": "s", "block": "design3d.build", "params": {"what": "a made-up shelf"}}],
                                   "standard", start_now=True)
        self.app.runner.run_next()
        job = self.app.jobs.get(jid)
        self.assertEqual(job["state"], "failed")
        self.assertIn("Confirm the width", job["error_plain"])

    def test_turntable_and_styled(self):
        """A turntable video from Blender's frames, and the design drawn in a style from its render"""
        did = self.run_job("design3d.build", {"what": "a made-up stool", "width": "40 cm", "depth": "40 cm", "height": "45 cm"})["design"]
        res = self.run_job("design3d.render", {"design": did, "kind": "turntable", "seconds": 2}, "heavy")
        self.assertTrue(res["files"][0].endswith(".mp4"))
        res = self.run_job("design3d.styled", {"design": did, "style": "painted"})
        graph = list(self.comfy.prompts.values())[-1]
        enc = next(n for n in graph.values() if n["class_type"] == "TextEncodeMOSSImageEdit")
        self.assertIn("Keep exactly the same object", enc["inputs"]["prompt"])
        # with the depth-control LoRA installed, the depth guide drives the drawing instead
        from unittest import mock
        with mock.patch.object(self.app.model_index, "has", return_value=True):
            self.run_job("design3d.styled", {"design": did, "style": "anime"})
        graph = list(self.comfy.prompts.values())[-1]
        self.assertIn("MOSSImageControl", {n["class_type"] for n in graph.values()})
        self.assertIn("anime", next(n for n in graph.values() if n.get("_meta", {}).get("title") == "Prompt")["inputs"]["text"].lower())

    def test_blender_failure_is_plain(self):
        """A failure inside Blender comes back in plain words"""
        broken = {"kind": "x", "parts": [{"name": "BREAK", "shape": "box", "size_mm": [10, 10, 10], "position_mm": [0, 0, 0]}]}
        self.ollama.responder = lambda body: json.dumps(broken)
        jid = self.app.jobs.create("made-up", [{"name": "s", "block": "design3d.build", "params": {
            "what": "made-up", "width": "1 cm", "depth": "1 cm", "height": "1 cm"}}], "standard", start_now=True)
        self.app.runner.run_next()
        self.assertIn("Blender couldn't", self.app.jobs.get(jid)["error_plain"])


class MaterialTests(AppTestCase):
    def photo(self) -> Path:
        rng = np.random.default_rng(7)
        base = (rng.random((600, 800, 3)) * 60 + 120).astype(np.uint8)   # a made-up speckled surface
        ramp = np.linspace(0.6, 1.2, 800)[None, :, None]                   # with a lamp's falloff across it
        Image.fromarray(np.clip(base * ramp, 0, 255).astype(np.uint8)).save(self.root / "surface.png")
        return self.root / "surface.png"

    def test_photo_becomes_a_seamless_material(self):
        """Lighting evened out, edges that tile, normal and roughness maps, real size and finish kept"""
        jid = self.app.jobs.create("made-up material", [{"name": "s", "block": "material.from_photo", "params": {
            "photo": str(self.photo()), "size": "60 cm", "finish": "honed", "name": "Made-up stone"}}], "standard",
            start_now=True)
        self.app.runner.run_next()
        job = self.app.jobs.get(jid)
        self.assertEqual(job["state"], "done", job["error_plain"])
        res = job["steps"][0]["result"]
        before, after = res["seams"]
        self.assertLess(after, before / 2)
        item = self.app.library.get(res["material"])
        self.assertEqual((item["data"]["size_mm"], item["data"]["finish"]), (600.0, "honed"))
        for role in ("albedo", "normal", "roughness", "image", "source"):
            self.assertTrue(Path(item["files"][role][0]).is_file(), role)
        albedo = np.asarray(Image.open(item["files"]["albedo"][0]).convert("L"), dtype=np.float32)
        left, right = albedo[:, :200].mean(), albedo[:, -200:].mean()
        self.assertLess(abs(left - right), 12)   # the lamp's falloff is gone

    def test_straighten_with_corners(self):
        """Four corners give a square-on picture of the given shape"""
        img = np.zeros((400, 400, 3), np.uint8)
        out = mt.straighten(img, [[0.1, 0.1], [0.9, 0.1], [0.9, 0.9], [0.1, 0.9]], aspect=2.0, side=512)
        self.assertEqual(out.shape[:2], (256, 512))


class QuickEditTests(unittest.TestCase):
    SPEC = {"parts": [
        {"name": "top", "shape": "box", "size_mm": [450, 350, 18], "position_mm": [0, 0, 532], "material": "oak"},
        {"name": "drawer front", "shape": "box", "size_mm": [430, 18, 150], "position_mm": [10, 0, 360], "material": "oak"},
        {"name": "knob", "shape": "sphere", "size_mm": [40, 40, 40], "position_mm": [205, -40, 415], "material": "brass"},
        {"name": "left front leg", "shape": "cylinder", "size_mm": [40, 40, 532], "position_mm": [0, 0, 0], "material": "oak"}]}

    def test_simple_size_changes_are_exact(self):
        """'10 mm wider' and friends are worked out by Vyru itself; round parts stay round"""
        from app import design3d as d
        self.assertEqual(d.quick_edit(self.SPEC, "make the knob 10 mm wider")["size_mm"], [50, 50, 50])
        self.assertEqual(d.quick_edit(self.SPEC, "the top 2 cm thicker")["size_mm"], [450, 350, 38])
        self.assertEqual(d.quick_edit(self.SPEC, "left front leg 5 mm wider")["size_mm"], [45, 45, 532])
        self.assertIsNone(d.quick_edit(self.SPEC, "make it look friendlier"))
        with self.assertRaises(Exception):
            d.quick_edit(self.SPEC, "the top 5 cm thinner")

    def test_short_sizes_from_gemma_are_completed(self):
        """A sphere given one number, a cylinder given two, still change correctly"""
        from app import design3d as d
        new, _ = d.apply_edit(self.SPEC, {"part": "knob", "change": "size", "size_mm": [60]})
        self.assertEqual(next(p for p in new["parts"] if p["name"] == "knob")["size_mm"], [60, 60, 60])


GEMMA_TABLE = {"kind": "bedside table", "parts": [   # a real first draft from Gemma, kept as made-up test material
    {"name": "top", "shape": "box", "size_mm": [450, 350, 50], "position_mm": [0, 0, 500], "material": "oak"},
    {"name": "drawer_body", "shape": "box", "size_mm": [430, 330, 150], "position_mm": [10, 10, 200], "material": "oak"},
    {"name": "drawer_front", "shape": "box", "size_mm": [430, 330, 150], "position_mm": [0, 0, 200], "material": "oak"},
    {"name": "knob", "shape": "sphere", "size_mm": [40, 40, 40], "position_mm": [200, 150, 250], "material": "Brass"},
    {"name": "bottom_base", "shape": "box", "size_mm": [450, 350, 20], "position_mm": [0, 0, 0], "material": "oak"},
    {"name": "leg_front_left", "shape": "cylinder", "size_mm": [30, 30, 180], "position_mm": [10, 10, 20], "material": "oak"},
    {"name": "leg_front_right", "shape": "cylinder", "size_mm": [30, 30, 180], "position_mm": [410, 10, 20], "material": "oak"},
    {"name": "leg_back_left", "shape": "cylinder", "size_mm": [30, 30, 180], "position_mm": [10, 320, 20], "material": "oak"},
    {"name": "leg_back_right", "shape": "cylinder", "size_mm": [30, 30, 180], "position_mm": [410, 320, 20], "material": "oak"}],
    "materials": [{"name": "oak", "color": [0.8, 0.6, 0.4]}, {"name": "Brass", "color": [0.8, 0.7, 0.2], "metal": False}]}


class SpecCheckTests(unittest.TestCase):
    def test_problems_a_person_would_see(self):
        """A floating top, a knob hidden inside the drawer and two parts in one place are all found"""
        from app import design3d as d
        spec = d.clean_spec(GEMMA_TABLE, {"width": 450, "depth": 350, "height": 550})
        found = " | ".join(d.problems(spec))
        self.assertIn("'top' floats 150 mm", found)
        self.assertIn("'knob' is hidden inside 'drawer front'", found)
        self.assertIn("'drawer body' and 'drawer front' fill the same space", found)
        self.assertTrue(next(m for m in spec["materials"] if m["name"] == "Brass")["metal"])

    def test_settle_as_last_resort(self):
        """Settling lowers the top onto the drawer and puts the knob on the front; sizes are put back after"""
        from app import design3d as d
        sizes = {"width": 450, "depth": 350, "height": 550}
        spec, done = d.settle(d.clean_spec(GEMMA_TABLE, sizes))
        spec = d.clean_spec(spec, sizes)
        left = d.problems(spec)
        self.assertFalse([x for x in left if "floats" in x or "hidden" in x], left)
        self.assertEqual(d.overall(spec), [450, 350, 550])
        parts = {p["name"]: p for p in spec["parts"]}
        self.assertLess(parts["knob"]["position_mm"][1], parts["drawer front"]["position_mm"][1])

    def test_build_asks_gemma_to_fix_what_was_found(self):
        """The build shows Gemma the problems once and keeps the corrected version"""
        from app import design3d as d
        good = json.loads(json.dumps(GEMMA_TABLE))
        good["parts"][0]["position_mm"] = [0, 0, 350]
        good["parts"][2]["size_mm"] = [430, 18, 150]
        good["parts"][2]["position_mm"] = [10, -8, 200]
        good["parts"][3]["position_mm"] = [205, -48, 255]
        spec = d.clean_spec(good, {"width": 450, "depth": 350, "height": 400})
        self.assertEqual(d.problems(spec), [])
        msgs = d.fix_messages(d.spec_messages("table", {}), GEMMA_TABLE, ["'top' floats 150 mm above what is below it"])
        self.assertIn("floats", msgs[-1]["content"])


class FrontPartTests(unittest.TestCase):
    def test_knob_behind_the_front_is_found_and_moved(self):
        """A knob placed inside the cabinet, behind its front, is reported and settled onto the front"""
        from app import design3d as d
        spec = {"parts": [
            {"name": "left side", "shape": "box", "size_mm": [18, 350, 550], "position_mm": [0, 0, 0], "material": "oak"},
            {"name": "right side", "shape": "box", "size_mm": [18, 350, 550], "position_mm": [432, 0, 0], "material": "oak"},
            {"name": "bottom", "shape": "box", "size_mm": [414, 350, 18], "position_mm": [18, 0, 0], "material": "oak"},
            {"name": "drawer front", "shape": "box", "size_mm": [414, 18, 150], "position_mm": [18, 0, 380], "material": "oak"},
            {"name": "knob", "shape": "sphere", "size_mm": [30, 30, 30], "position_mm": [210, 18, 440], "material": "brass"}],
            "materials": []}
        self.assertIn("'knob' sits behind the front", " ".join(d.problems(spec)))
        fixed, done = d.settle(spec)
        knob = next(p for p in fixed["parts"] if p["name"] == "knob")
        self.assertEqual(knob["position_mm"][1], -30)
        self.assertEqual(d.problems(fixed), [])


    def test_knob_set_into_the_front_is_fine(self):
        """A knob half set into a thin drawer front, sticking out in front, is not a problem"""
        from app import design3d as d
        spec = {"parts": [
            {"name": "bottom", "shape": "box", "size_mm": [450, 350, 18], "position_mm": [0, 0, 0], "material": "oak"},
            {"name": "drawer front", "shape": "box", "size_mm": [450, 18, 150], "position_mm": [0, 0, 18], "material": "oak"},
            {"name": "knob", "shape": "sphere", "size_mm": [30, 30, 30], "position_mm": [210, -15, 80], "material": "brass"}],
            "materials": []}
        self.assertEqual(d.problems(spec), [])


class DepthControlTests(unittest.TestCase):
    def test_depth_control_graph_follows_comfys_example(self):
        """With the depth-control LoRA installed, a design is drawn from its depth guide (ER-SDE, map released at 60 %)"""
        from app.graphs import moss_depth_control, MOSS_CONTROL_LORA
        g = moss_depth_control()
        kinds = {n["class_type"] for n in g.values()}
        self.assertTrue({"MOSSImageControl", "SamplerCustom", "SamplerER_SDE", "ModelSamplingAuraFlow"} <= kinds)
        ctl = next(n for n in g.values() if n["class_type"] == "MOSSImageControl")
        self.assertEqual((ctl["inputs"]["end_percent"], ctl["inputs"]["depth_map"]), (0.6, ["20", 0]))
        self.assertEqual(next(n for n in g.values() if n["class_type"] == "LoraLoaderModelOnly")["inputs"]["lora_name"], MOSS_CONTROL_LORA)


class WiderCheckDesignTests(unittest.TestCase):
    """Made-up designs shaped like what the wider real checks found (22 Nov 2026)."""

    def test_a_turned_back_panel_is_put_straight(self):
        """A bookshelf's back panel given its real size and a needless quarter turn is built straight"""
        from app import design3d as d
        raw = {"parts": [
            {"name": "left side", "shape": "box", "size_mm": [18, 300, 1800], "position_mm": [0, 0, 0]},
            {"name": "right side", "shape": "box", "size_mm": [18, 300, 1800], "position_mm": [782, 0, 0]},
            {"name": "back panel", "shape": "box", "size_mm": [764, 18, 1800], "position_mm": [18, 282, 0],
             "rotation_deg": [0, 90, 0]},
            {"name": "top", "shape": "box", "size_mm": [764, 300, 18], "position_mm": [18, 0, 1782]}]}
        spec = d.clean_spec(raw, {"width": 800, "depth": 300, "height": 1800})
        back = next(p for p in spec["parts"] if p["name"] == "back panel")
        self.assertNotIn("rotation_deg", back)
        self.assertEqual(back["size_mm"], [764.0, 18.0, 1800.0])
        self.assertEqual(d.overall(spec), [800.0, 300.0, 1800.0])

    def test_a_quarter_turn_becomes_a_plain_box(self):
        """A board with a quarter turn becomes a plain box of the same sides (Blender gets no turn to misread)"""
        from app import design3d as d
        raw = {"parts": [
            {"name": "base", "shape": "box", "size_mm": [600, 300, 20], "position_mm": [0, 0, 0]},
            {"name": "post", "shape": "box", "size_mm": [40, 40, 800], "position_mm": [280, 130, 20]},
            {"name": "sign", "shape": "box", "size_mm": [400, 20, 600], "position_mm": [100, 140, 100],
             "rotation_deg": [0, 0, 0]},
            {"name": "board", "shape": "box", "size_mm": [20, 300, 500], "position_mm": [290, 0, 300],
             "rotation_deg": [0, 0, 90]}]}
        spec = d.clean_spec(raw, None)
        board = next(p for p in spec["parts"] if p["name"] == "board")
        self.assertNotIn("rotation_deg", board)
        self.assertEqual(sorted(board["size_mm"]), [20.0, 300.0, 500.0])

    def test_a_handle_hanging_beside_a_round_mug_is_found_and_moved_onto_it(self):
        """By their boxes the handle touches the mug; by their real shapes it hangs in the air beside it"""
        from app import design3d as d
        spec = {"parts": [
            {"name": "mug body", "shape": "cylinder", "size_mm": [90, 90, 100], "position_mm": [0, 0, 0], "round": True},
            {"name": "handle", "shape": "cylinder", "size_mm": [22, 22, 50], "position_mm": [84, 0, 25]}]}
        found = d.problems(spec)
        self.assertTrue(any("'handle'" in f for f in found), found)   # it hangs in the air
        settled, done = d.settle(spec)
        self.assertEqual(d.problems(settled), [])
        self.assertTrue(any("onto 'mug body'" in x for x in done), done)

    def test_round_parts_stay_round_unless_they_set_the_overall_size(self):
        """A knob squeezed by the overall size is made round again; a mug body that sets the size is reported"""
        from app import design3d as d
        raw = {"parts": [
            {"name": "cabinet", "shape": "box", "size_mm": [400, 300, 500], "position_mm": [0, 10, 0]},
            {"name": "knob", "shape": "cylinder", "size_mm": [30, 30, 30], "position_mm": [185, -20, 400]}]}
        spec = d.clean_spec(raw, {"width": 500, "depth": 300, "height": 500})
        knob = next(p for p in spec["parts"] if p["name"] == "knob")
        self.assertEqual(knob["size_mm"][0], knob["size_mm"][1])
        self.assertEqual(d.overall(spec), [500.0, 300.0, 500.0])
        mug = {"parts": [
            {"name": "mug body", "shape": "cylinder", "size_mm": [90, 90, 100], "position_mm": [0, 25, 0]},
            {"name": "handle", "shape": "box", "size_mm": [20, 25, 50], "position_mm": [80, 0, 25]}]}
        spec = d.clean_spec(mug, {"width": 120, "depth": 90, "height": 100})
        self.assertTrue(any("mug body" in f and "round" in f for f in d.problems(spec)))
        self.assertEqual(d.overall(spec), [120.0, 90.0, 100.0])   # your size still wins

    def test_part_named_by_one_of_its_words_and_exact_sizes(self):
        """'the top' is the top panel, 'the body' the mug body; '1 cm thicker' is worked out exactly"""
        from app import design3d as d
        shelf = {"parts": [{"name": n, "shape": "box", "size_mm": [764, 300, 18], "position_mm": [0, 0, 0]}
                           for n in ("top panel", "bottom panel", "shelf 1", "shelf 2")]}
        self.assertEqual(d.quick_edit(shelf, "make the top 1 cm thicker")["size_mm"], [764, 300, 28.0])
        self.assertIsNone(d.find_part(shelf, "make the shelf wider"))       # two shelves: Gemma is asked
        self.assertEqual(d.quick_edit(shelf, "make it 5 mm thicker", "shelf 2")["part"], "shelf 2")
        lamp = {"parts": [{"name": "pole", "shape": "cylinder", "size_mm": [20, 20, 420], "position_mm": [0, 0, 0]}]}
        self.assertEqual(d.quick_edit(lamp, "make the pole 4 mm thicker")["size_mm"], [24.0, 24.0, 420])

    def test_cone_keeps_its_top_width(self):
        """A lampshade is a cut-off cone: its top width is kept for Blender"""
        from app import design3d as d
        spec = d.clean_spec({"parts": [{"name": "shade", "shape": "cone", "size_mm": [220, 220, 160],
                                        "position_mm": [0, 0, 0], "top_mm": 120}]}, None)
        self.assertEqual(spec["parts"][0]["top_mm"], 120.0)


class SideHandleTests(unittest.TestCase):
    def test_a_mug_handle_on_the_side_is_not_moved_to_the_front(self):
        """A handle reaching out past the side (a mug's) isn't treated like a drawer handle"""
        from app import design3d as d
        spec = d.clean_spec({"parts": [
            {"name": "mug body", "shape": "cylinder", "size_mm": [90, 90, 100], "position_mm": [0, 0, 0]},
            {"name": "handle", "shape": "box", "size_mm": [30, 15, 60], "position_mm": [85, 37, 20]}]},
            {"width": 115, "depth": 90, "height": 100})
        self.assertEqual(d.problems(spec), [])
        settled, done = d.settle(spec)
        self.assertEqual(done, [])


class BackPanelTests(unittest.TestCase):
    def test_a_back_panel_at_the_front_is_found_and_moved_to_the_back(self):
        """An open bookshelf whose back panel Gemma put at the front gets it moved to the back"""
        from app import design3d as d
        spec = d.clean_spec({"parts": [
            {"name": "left side", "shape": "box", "size_mm": [18, 300, 1800], "position_mm": [0, 0, 0]},
            {"name": "right side", "shape": "box", "size_mm": [18, 300, 1800], "position_mm": [782, 0, 0]},
            {"name": "back panel", "shape": "box", "size_mm": [764, 18, 1800], "position_mm": [18, 0, 0]},
            {"name": "shelf", "shape": "box", "size_mm": [764, 300, 18], "position_mm": [18, 0, 900]}]},
            {"width": 800, "depth": 300, "height": 1800})
        self.assertTrue(any("back panel" in f and "front" in f for f in d.problems(spec)))
        settled, done = d.settle(spec)
        self.assertEqual(next(p for p in settled["parts"] if p["name"] == "back panel")["position_mm"][1], 282.0)
        self.assertEqual(d.problems(settled), [])


class SketchUpSideTests(unittest.TestCase):
    def test_a_sketchup_problem_never_fails_the_design(self):
        """If SketchUp refuses the parts (one of the same name is already open there), Blender's design stands"""
        from tests.helpers import AppTestCase  # noqa: F401  (the base sets a closed SketchUp port)
        from app.design_blocks import _in_sketchup
        from app.clients.sketchup import SketchUpError

        class Refusing:
            def call(self, cmd, **args):
                raise SketchUpError("a part called top already exists")

        class Ctx:
            job = {"id": "made-up"}

            class app:
                class log:
                    @staticmethod
                    def write(*a, **k):
                        pass
        note = _in_sketchup(Ctx, Refusing(), "build", parts=[])
        self.assertIn("Built in Blender only", note)
        self.assertEqual(_in_sketchup(Ctx, None, "build"), "")


class CurvedShapeTests(unittest.TestCase):
    """Curved parts: turned on a lathe (vases, cups), and round bars bent into a ring, an arch or a C handle"""
    MUG = {"kind": "made-up mug", "parts": [
        {"name": "body", "shape": "turned", "size_mm": [90, 90, 100], "position_mm": [0, 0, 0],
         "profile_mm": [[80, 0], [88, 10], [90, 60], [92, 100]], "wall_mm": 5, "material": "glaze"},
        {"name": "handle", "shape": "handle", "size_mm": [35, 12, 70], "position_mm": [88, 39, 15], "bar_mm": 12,
         "material": "glaze"}], "materials": [{"name": "glaze", "color": [0.2, 0.4, 0.7]}]}

    def test_a_turned_part_keeps_its_outline_as_it_scales(self):
        spec = d3.clean_spec(self.MUG, {"width": 252, "depth": 184, "height": 200})   # twice the size
        body = spec["parts"][0]
        self.assertEqual(body["profile"][0], [round(80 / 92, 4), 0.0])
        self.assertTrue(all(abs(a - b) < 1 for a, b in zip(body["size_mm"], [184, 184, 200])), body["size_mm"])
        self.assertEqual(body["profile"][-1], [1.0, 1.0])
        g = d3.geometry(body)
        prof = g["profile_local_mm"]
        self.assertEqual(prof[0], [0.0, 0.0])                       # starts on the axis at the bottom
        self.assertAlmostEqual(max(r for r, _ in prof), min(body["size_mm"][:2]) / 2, places=1)
        self.assertAlmostEqual(max(z for _, z in prof), body["size_mm"][2], places=1)
        self.assertEqual(prof[-1], [0.0, body["wall_mm"]])          # hollow: ends on a floor one wall thick
        self.assertTrue(body.get("round"))

    def test_a_smooth_outline_through_the_given_widths(self):
        part = {"shape": "turned", "size_mm": [120, 120, 260], "profile": [[0.58, 0], [1, 0.31], [0.5, 0.77], [0.67, 1]]}
        prof = d3.geometry(part)["profile_local_mm"]
        self.assertGreater(len(prof), 30)
        self.assertLessEqual(max(r for r, _ in prof), 60.01)         # no bulge past the widest width

    def test_bent_bars_stay_inside_their_box(self):
        for shape in ("ring", "arch", "handle"):
            part = {"shape": shape, "size_mm": [60, 10, 80], "bar_mm": 10}
            g = d3.geometry(part)
            pts = np.array(g["path_local_mm"])
            r = g["bar_r_mm"]
            self.assertGreaterEqual(pts[:, 0].min() + (0 if shape == "handle" else -r), -0.01, shape)
            self.assertLessEqual(pts[:, 0].max() + r, 60.01, shape)
            self.assertLessEqual(pts[:, 2].max() + r, 80.01, shape)
            self.assertEqual(g["closed"], shape == "ring")
        handle = np.array(d3.geometry({"shape": "handle", "size_mm": [35, 12, 70], "bar_mm": 12})["path_local_mm"])
        self.assertAlmostEqual(handle[0][0], 0, places=3)            # joins the mug at x = 0, top and bottom
        self.assertAlmostEqual(handle[-1][0], 0, places=3)

    def test_real_check_findings(self):
        """From the real check on the PC: a mug handle set into the cup is not 'the same space'; a vase asked
        with a belly and a neck but drawn straight is a problem Gemma is asked to fix; a towel ring's bar is
        kept thin (Gemma asked for 65 mm on an 18 cm ring)"""
        mug = {"parts": [
            {"name": "cup body", "shape": "turned", "size_mm": [109.09, 85.0, 100.0], "position_mm": [0, 0, 0],
             "profile_mm": [[100, 0], [94.4, 11.1], [88.9, 22.2], [88.9, 77.8], [94.4, 88.9], [100, 100]], "wall_mm": 6},
            {"name": "handle", "shape": "handle", "size_mm": [36.36, 14.57, 66.67], "position_mm": [83.64, 66.79, 22.22],
             "bar_mm": 12}]}
        found = d3.problems(d3.clean_spec(mug, None))
        self.assertFalse(any("same space" in f for f in found), found)
        vase = {"parts": [{"name": "base", "shape": "turned", "size_mm": [140, 140, 300], "position_mm": [0, 0, 0],
                           "profile_mm": [[140, h] for h in range(0, 301, 20)], "wall_mm": 12}]}
        spec = d3.clean_spec(vase, None)
        found = d3.problems(spec, what="a made-up tall clay vase with a round belly, a narrow neck and a flared lip")
        self.assertTrue(any("straight all the way up" in f and "belly" in f for f in found), found)
        self.assertEqual(d3.problems(spec, what="a made-up straight tea cup"), [])     # straight is right here
        self.assertEqual(d3.problems(spec, what="a made-up round cup with a curved C-shaped handle"), [])   # the handle is curved
        # the second run: Gemma's handle stuck on the front of the cup, not its side; found, and settled to the middle
        front = {"parts": [{"name": "mug body", "shape": "cylinder", "size_mm": [80.9, 80.9, 100], "position_mm": [0, 4.08, 0]},
                           {"name": "handle", "shape": "handle", "size_mm": [42.67, 12.94, 66.67], "position_mm": [77.33, 0, 22.22],
                            "bar_mm": 12}]}
        spec = d3.clean_spec(front, None)
        self.assertTrue(any("in front of the middle" in f for f in d3.problems(spec)), d3.problems(spec))
        settled, done = d3.settle(spec)
        self.assertIn("centred 'handle' on 'mug body'", done)
        self.assertEqual(d3.problems(d3.clean_spec(settled, None)), [])
        ring = d3.clean_spec({"parts": [{"name": "towel ring", "shape": "ring", "size_mm": [180, 43.33, 188.57],
                                         "position_mm": [0, 0, 0], "bar_mm": 65}]}, None)
        self.assertEqual(ring["parts"][0]["bar_mm"], 30.0)

    def test_a_side_handle_touching_the_body_is_fine_and_one_in_the_air_is_not(self):
        spec = d3.clean_spec(self.MUG, None)
        self.assertEqual(d3.problems(spec), [])
        away = json.loads(json.dumps(self.MUG))
        away["parts"][1]["position_mm"] = [140, 39, 15]
        found = d3.problems(d3.clean_spec(away, None))
        self.assertTrue(any("'handle'" in f for f in found), found)   # it hangs in the air

    def test_builders_get_the_outline_and_an_old_addon_is_named(self):
        from app.design_blocks import _in_sketchup
        from app.clients.sketchup import SketchUpClient

        class Ctx:
            job = {"id": "made-up"}

            class app:
                class log:
                    @staticmethod
                    def write(*a, **k):
                        pass
        spec = d3.clean_spec(self.MUG, None)
        self.assertTrue(d3.for_builders(spec)["parts"][0]["profile_local_mm"])
        self.assertNotIn("profile_local_mm", spec["parts"][0])   # the saved spec stays plain
        for addon, says in (("1.1", True), ("1.2", False)):
            su = FakeSketchUp(addon=addon)
            try:
                note = _in_sketchup(Ctx, SketchUpClient(su.port, timeout=5), "build", name="mug", parts=spec["parts"],
                                    materials=[])
            finally:
                su.server.shutdown()
            self.assertEqual("curved parts show as boxes" in note, says, note)
            self.assertTrue(su.received[1]["path_local_mm"])

    def test_installed_addon_versions(self):
        import tempfile
        from app import sketchup_install as si
        root = Path(tempfile.mkdtemp())
        plugins = root / "SketchUp" / "SketchUp 2024" / "SketchUp" / "Plugins"
        plugins.mkdir(parents=True)
        (plugins / "vyru_addon.rb").write_text("ex.version = '1.1'\n", encoding="utf-8")
        [v] = si.plugin_folders(str(root))
        self.assertEqual((v["version"], v["update"]), ("1.1", True))
        si.install(str(plugins))
        [v] = si.plugin_folders(str(root))
        self.assertFalse(v["update"])
        self.assertTrue(si.draws_curves(v["version"]))
