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


class EditTests(AppTestCase):
    def run_job(self, block, params):
        jid = self.app.jobs.create("made-up edit", [{"name": "edit", "block": block, "params": {**params, "poll": 0.02}}],
                                   "standard")
        self.app.runner.run_next()
        job = self.app.jobs.get(jid)
        self.assertEqual(job["state"], "done", job["error_plain"])
        return job["steps"][0]["result"]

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

    def test_box_helpers(self):
        """Boxes in fractions or pixels, clipped; a tiny box is refused in plain words"""
        self.assertEqual(media.box_pixels([0.1, 0.2, 0.5, 0.6], (1000, 500)), (100, 100, 500, 300))
        self.assertEqual(media.box_pixels([900, 10, 1200, 300], (1000, 500)), (900, 10, 1000, 300))
        from app.engine.watchdog import PlainError
        with self.assertRaises(PlainError):
            media.box_pixels([0.5, 0.5, 0.501, 0.501], (1000, 1000))
