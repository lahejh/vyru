"""Edits with MOSS image edit: fix a spot, extend, restyle, outfit swap — made-up pictures only."""
import io
from pathlib import Path

from PIL import Image

from app import media
from tests.helpers import AppTestCase


def picture(path: Path, size=(800, 600), colour=(30, 90, 160)) -> Path:
    im = Image.new("RGB", size, colour)
    im.paste((220, 200, 40), (300, 200, 500, 400))   # a made-up yellow block in the middle
    im.save(path)
    return path


def png_bytes(size, colour) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", size, colour).save(buf, "PNG")
    return buf.getvalue()


class EditBase(AppTestCase):
    def run_job(self, block, params):
        jid = self.app.jobs.create("made-up edit", [{"name": "edit", "block": block, "params": {**params, "poll": 0.02}}],
                                   "standard")
        self.app.runner.run_next()
        job = self.app.jobs.get(jid)
        self.assertEqual(job["state"], "done", job["error_plain"])
        return job["steps"][0]["result"]


def read_looks(body):
    """A stand-in Gemma that reads a card's skin words (as the real one does), and says nothing otherwise."""
    import json
    text = json.dumps(body.get("messages") or body.get("prompt") or "")
    if "Read a character" in text and "dark brown skin" in text:
        return json.dumps({"skin": "dark brown skin", "skin_tone": "dark"})
    return "{}"


class EditTests(EditBase):
    ollama_responder = staticmethod(read_looks)

    def test_fix_spot_changes_only_the_marked_area(self):
        """Only the marked box changes; pixels far from it are exactly the same as before"""
        src = picture(self.root / "made_up.png")
        self.comfy.image_bytes = png_bytes((512, 512), (255, 0, 0))     # the edit comes back red
        res = self.run_job("edit.fix_spot", {"image": str(src), "change": "make the block red", "box": [0.4, 0.4, 0.6, 0.6],
                                             "checks": []})
        out = Image.open(res["files"][0]).convert("RGB")
        self.assertEqual(out.size, (800, 600))
        self.assertEqual(out.getpixel((400, 300)), (255, 0, 0))          # inside the box: edited
        self.assertEqual(out.getpixel((20, 20)), (30, 90, 160))          # far away: untouched
        graph = list(self.comfy.prompts.values())[-1]
        enc = next(n for n in graph.values() if n["class_type"] == "TextEncodeMOSSImageEdit")
        self.assertIn("keep everything else in the picture exactly the same", enc["inputs"]["prompt"])
        item = self.app.library.get(res["items"][0])
        self.assertIn("fix_spot", item["tags"])
        self.assertTrue(item["name"].startswith("Fixed: make the block red"))

    def test_extend_keeps_the_original_pixels(self):
        """Extending wider adds a border on both sides; the original part is pixel-exact"""
        src = picture(self.root / "made_up.png")
        self.comfy.image_bytes = png_bytes((64, 64), (0, 255, 0))
        res = self.run_job("edit.extend", {"image": str(src), "direction": "wider", "amount": "0.5", "checks": []})
        out = Image.open(res["files"][0]).convert("RGB")
        self.assertEqual(out.size, (800 + 400, 600))
        self.assertEqual(out.getpixel((600, 300)), (220, 200, 40))       # original yellow block, moved by 200
        self.assertEqual(out.getpixel((10, 300)), (0, 255, 0))           # new border: filled by the edit
        graph = list(self.comfy.prompts.values())[-1]
        enc = next(n for n in graph.values() if n["class_type"] == "TextEncodeMOSSImageEdit")
        self.assertEqual(enc["inputs"]["images.image_0"], ["22", 0])     # the instruction sees the original, not the blur
        self.assertEqual(len(self.comfy.uploads), 3)                      # canvas, mask, original
        self.assertIn("left and right edges", enc["inputs"]["prompt"])

    def test_restyle_keeps_library_characters(self):
        """A picture drawn with a library character is restyled with that character's own words and skin tone kept"""
        src = picture(self.root / "made_up.png")
        sheet = picture(self.root / "made_up_sheet.png")
        cid = self.app.library.add("character", "Made-up Rhea", files={"sheet": [str(sheet)]},
                                   data={"state": "ready", "card": {"name": "Made-up Rhea", "look": "dark brown skin, silver bob"}})
        iid = self.app.library.add("result", "made-up scene", files={"image": [str(src)]},
                                   recipe={"asked": {"characters": [cid]}})
        self.run_job("edit.restyle", {"image": iid, "style": "anime", "checks": []})
        graph = list(self.comfy.prompts.values())[-1]
        enc = [n for n in graph.values() if n["class_type"] == "TextEncodeMOSSImageEdit"]
        self.assertIn("dark brown skin", enc[0]["inputs"]["prompt"])
        self.assertNotIn("images.image_1", enc[0]["inputs"])           # sheets aren't pasted into the scene
        self.assertIn("pale skin", enc[1]["inputs"]["prompt"])          # the skin tone is guarded

    def test_restyle_and_outfit_swap_instructions(self):
        """Restyle names the style's words; outfit swap keeps face, hair and background"""
        src = picture(self.root / "made_up.png")
        self.run_job("edit.restyle", {"image": str(src), "style": "painted", "checks": []})
        enc = next(n for n in list(self.comfy.prompts.values())[-1].values() if n["class_type"] == "TextEncodeMOSSImageEdit")
        self.assertIn("change only the drawing style", enc["inputs"]["prompt"])
        self.run_job("edit.outfit_swap", {"image": str(src), "outfit": "a made-up green raincoat", "checks": []})
        enc = next(n for n in list(self.comfy.prompts.values())[-1].values() if n["class_type"] == "TextEncodeMOSSImageEdit")
        self.assertIn("green raincoat", enc["inputs"]["prompt"])
        self.assertIn("Keep the face, skin tone, hair", enc["inputs"]["prompt"])

    def test_edit_works_on_a_library_picture(self):
        """A picture can be given by its library id, as the picker does"""
        src = picture(self.root / "made_up.png")
        iid = self.app.library.add("result", "made-up", files={"image": [str(src)]})
        res = self.run_job("edit.restyle", {"image": iid, "style": "anime", "checks": []})
        self.assertTrue(Path(res["files"][0]).is_file())

    def test_outfit_swap_measures_likeness_in_the_pictures_own_style(self):
        """An outfit swap on a photo-like picture compares faces with the face model, not the drawn-character one"""
        from unittest import mock
        from app.checks import run as checks_run
        src = picture(self.root / "made_up.png")
        iid = self.app.library.add("result", "made-up photo", files={"image": [str(src)]}, recipe={"asked": {"style": "realistic"}})
        seen = []
        real = checks_run.Request.__init__

        def spy(req, *a, **k):
            real(req, *a, **k)
            seen.append(req.style)
        with mock.patch.object(checks_run.Request, "__init__", spy):
            self.run_job("edit.outfit_swap", {"image": iid, "outfit": "a made-up green raincoat"})
        self.assertIn("realistic", seen)

    def test_box_helpers(self):
        """Boxes in fractions or pixels, clipped; a tiny box is refused in plain words"""
        self.assertEqual(media.box_pixels([0.1, 0.2, 0.5, 0.6], (1000, 500)), (100, 100, 500, 300))
        self.assertEqual(media.box_pixels([900, 10, 1200, 300], (1000, 500)), (900, 10, 1000, 300))
        from app.engine.watchdog import PlainError
        with self.assertRaises(PlainError):
            media.box_pixels([0.5, 0.5, 0.501, 0.501], (1000, 1000))


class LayoutKeptTests(EditBase):
    def test_layout_similarity_tells_a_new_place_from_a_new_style(self):
        """A restyle that keeps the scene scores high; a different place scores low"""
        from PIL import ImageFilter, ImageOps
        from app.checks.run import layout_similarity
        src = picture(self.root / "made_up.png")
        im = Image.open(src)
        restyled = ImageOps.posterize(im.filter(ImageFilter.SMOOTH_MORE), 3).convert("RGB")
        other = Image.new("RGB", im.size, (200, 180, 90))
        other.paste((20, 20, 30), (0, 350, 800, 600))   # a made-up different place: a dark floor, nothing in the middle
        self.assertGreater(layout_similarity(im, restyled), 0.9)
        self.assertLess(layout_similarity(im, other), 0.48)

    def test_restyle_that_moves_the_scene_is_redrawn(self):
        """When an outfit swap comes back in a different place, it is redrawn with words to keep the place"""
        src = picture(self.root / "made_up.png")
        self.comfy.image_bytes = png_bytes((800, 600), (240, 240, 240))   # a blank picture: the layout is gone
        res = self.run_job("edit.outfit_swap", {"image": str(src), "outfit": "a made-up green raincoat"})
        prompts = [next(n for n in g.values() if n["class_type"] == "TextEncodeMOSSImageEdit")["inputs"]["prompt"]
                   for g in self.comfy.prompts.values()]
        self.assertGreater(len(prompts), 1)
        self.assertIn("same place, background", prompts[-1])
        self.assertIn("layout", " ".join(res.get("notes") or [] + [str(res)]))


class SceneAwareEditTests(EditBase):
    def test_extend_and_restyle_know_the_scene_and_that_nobody_is_in_it(self):
        """A picture drawn with nobody in it is extended and restyled with its own words and 'add no people'"""
        src = picture(self.root / "made_up.png")
        iid = self.app.library.add("result", "made-up lake", files={"image": [str(src)]},
                                   recipe={"asked": {"prompt": "a made-up mountain lake with a jetty", "people": 0, "style": "cartoon"}})
        self.run_job("edit.extend", {"image": iid, "direction": "right", "amount": "0.5", "checks": []})
        enc = [n for n in list(self.comfy.prompts.values())[-1].values() if n["class_type"] == "TextEncodeMOSSImageEdit"]
        self.assertIn("of a made-up mountain lake with a jetty", enc[0]["inputs"]["prompt"])
        self.assertIn("add no people", enc[0]["inputs"]["prompt"])
        self.assertIn("crowd", enc[1]["inputs"]["prompt"])
        self.run_job("edit.restyle", {"image": iid, "style": "anime", "checks": []})
        enc = [n for n in list(self.comfy.prompts.values())[-1].values() if n["class_type"] == "TextEncodeMOSSImageEdit"]
        self.assertIn("time of day", enc[0]["inputs"]["prompt"])
        self.assertIn("add no people", enc[0]["inputs"]["prompt"])
        self.assertNotIn("expressive eyes", enc[0]["inputs"]["prompt"])

    def test_join_score_finds_a_new_place_beside_the_original(self):
        """An extension that carries the scene on joins well; one that starts a different scene doesn't"""
        import numpy as np
        from app.checks.run import join_scores
        rows = np.linspace(40, 220, 400)[:, None]
        stripes = (np.sin(np.arange(400) / 9.0)[:, None] * 30)
        scene = np.clip(rows + stripes, 0, 255).repeat(600, 1)            # 400 high, 600 wide
        good = Image.fromarray(scene.astype("uint8")).convert("RGB")
        bad_arr = scene.copy()
        bad_arr[:, 400:] = np.clip(255 - rows * 0.8 + np.cos(np.arange(400) / 4.0)[:, None] * 50, 0, 255)
        bad = Image.fromarray(bad_arr.astype("uint8")).convert("RGB")
        box = (0, 0, 400 / 600, 1)
        from app.checks.marks import Marks
        from app.checks.run import Request, check_seam
        self.assertGreater(join_scores(good, box)["right"][0], 0.9)
        carry, line = join_scores(bad, box)["right"]
        self.assertLess(carry, 0.8)
        self.assertGreater(line, 3.5)
        mark = Marks().get("seam", "cartoon")
        self.assertTrue(check_seam(good, Request(keep_box=box), None, mark)["ok"])
        self.assertFalse(check_seam(bad, Request(keep_box=box), None, mark)["ok"])


class ExtendTriesTests(EditBase):
    def test_kept_extension_survives_when_tries_share_a_comfyui_name(self):
        """ComfyUI can give every try's picture the same name; the kept extension is still there afterwards"""
        from unittest import mock
        from app.checks import run as r
        src = picture(self.root / "made_up.png")
        calls = {"n": 0}

        def seam(img, req, store, mark):
            calls["n"] += 1
            return r._result("seam", calls["n"] > 1, "made-up")
        real_run = self.comfy._run

        def same_name(pid, graph):
            real_run(pid, graph)
            for out in self.comfy.history[pid]["outputs"].values():
                for f in out.get("images", []):
                    f["filename"] = "ComfyUI_temp_madeup_00001_.png"
        with mock.patch.dict(r.CHECKS, {"seam": seam}), mock.patch.object(self.comfy, "_run", same_name):
            res = self.run_job("edit.extend", {"image": str(src), "direction": "left", "amount": "0.4"})
        self.assertTrue(Path(res["files"][0]).is_file())
        self.assertEqual(res["checks"][0]["tries"], 2)


class EvenEdgesTests(EditBase):
    def test_a_brighter_new_part_is_evened_out_at_the_join(self):
        """A new part a little brighter than the original meets it without a line; the original's pixels stay"""
        import numpy as np
        from app.edit_blocks import _even_out_edges
        orig = np.tile(np.linspace(60, 160, 400)[None, :, None], (300, 1, 3))
        full = np.zeros((420, 400, 3))
        full[120:] = orig
        full[:120] = np.tile(np.linspace(60, 160, 400)[None, :, None], (120, 1, 3)) + 40   # brighter sky
        im = Image.fromarray(full.astype("uint8"))
        sides = {"left": 0, "right": 0, "top": 120, "bottom": 0}
        fixed = _even_out_edges(im, sides, 400, 300)
        a, b = np.asarray(im, float), np.asarray(fixed, float)
        self.assertTrue((a[120:] == b[120:]).all())                      # the original is untouched
        self.assertLess(abs(b[119] - b[120]).mean(), 3)                  # no step at the join
        self.assertGreater(abs(a[119] - a[120]).mean(), 30)


class RegionRedrawTests(EditBase):
    def test_a_restyle_that_moves_the_scene_is_drawn_again_from_a_region_map(self):
        """When the restyle moves the scene, the next try draws the picture from its words guided by a region map"""
        from unittest import mock
        from app.checks import run as r
        src = picture(self.root / "made_up.png")
        self.comfy.image_bytes = png_bytes((800, 600), (90, 120, 160))
        iid = self.app.library.add("result", "made-up scene", files={"image": [str(src)]},
                                   recipe={"asked": {"prompt": "a made-up runner in the rain", "style": "anime"}})
        calls = {"n": 0}

        def layout(img, req, store, mark):
            calls["n"] += 1
            return r._result("layout_kept", calls["n"] > 1, "made-up", score=0.2 if calls["n"] == 1 else 0.7)
        with mock.patch.dict(r.CHECKS, {"layout_kept": layout}), \
                mock.patch.object(self.app.model_index, "has", return_value=True):
            res = self.run_job("edit.restyle", {"image": iid, "style": "realistic"})
        graphs = list(self.comfy.prompts.values())
        self.assertFalse(any(n["class_type"] == "MOSSImageControl" for n in graphs[0].values()))   # first: the edit
        second = graphs[1]
        ctl = next(n for n in second.values() if n["class_type"] == "MOSSImageControl")
        self.assertIn("color_map", ctl["inputs"])
        text = next(n for n in second.values() if n["class_type"] == "CLIPTextEncode")["inputs"]["text"]
        self.assertIn("a made-up runner in the rain", text)
        self.assertNotIn("shallow depth of field", text)
        self.assertGreaterEqual(res["checks"][0]["tries"], 2)
