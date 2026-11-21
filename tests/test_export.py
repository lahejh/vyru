"""Writing and comics — webtoon slices from finished panels."""
import shutil
import tempfile
import unittest
from pathlib import Path

try:
    from PIL import Image
except ImportError:  # the self-check on a machine without Pillow skips these
    Image = None

from app.exporting import webtoon_slices


@unittest.skipIf(Image is None, "Pillow isn't installed here")
class WebtoonTests(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def test_slices_are_800_by_1280(self):
        """Made-up panels become an 800 px strip cut into 800×1280 slices, with 1.0's 200 px gaps"""
        panels = []
        for i, (w, h, colour) in enumerate([(832, 1216, "red"), (1216, 832, "green"), (1024, 1024, "blue")]):
            p = self.dir / f"panel{i}.png"
            Image.new("RGB", (w, h), colour).save(p)
            panels.append(str(p))
        files = webtoon_slices(panels, self.dir / "out")
        heights = round(1216 * 800 / 832) + round(832 * 800 / 1216) + 800 + 2 * 200
        self.assertEqual(len(files), -(-heights // 1280))
        for f in files:
            with Image.open(f) as im:
                self.assertEqual(im.size, (800, 1280))
        with Image.open(files[0]) as first:
            r, g, b = first.getpixel((400, 10))
            self.assertGreater(r, 200)
            self.assertLess(g, 60)


if __name__ == "__main__":
    unittest.main()
