"""The one-off clean-up of test material: only what's listed and older than the cut-off. Made-up data only."""
from __future__ import annotations

import json
import time
import unittest

from app.tidy import tidy
from tests.helpers import AppTestCase


class Tidy(AppTestCase):

    def test_only_listed_old_things_go(self):
        lib = self.app.library
        old = lib.add("result", "made-up test picture", tags=["realcheck"])
        mine = lib.add("result", "made-up later picture")
        starter = lib.add("material", "Made-up oak", data={"asset": "Wood097"}, tags=["material", "starter"])
        lib.remove(starter)
        pid = self.app.create_project("Real check made-up harbour")
        keep_pid = self.app.create_project("My own")
        from app.timeline import Timeline
        t_old = Timeline.new(self.app, "made-up test timeline")
        cut = time.time() + 1
        time.sleep(1.1)
        late = lib.add("result", "made-up after the cut")
        t_new = Timeline.new(self.app, "made-up later timeline")
        out = tidy(self.app, [old, late], [pid, keep_pid], [t_old.data["id"], t_new.data["id"]], cut, say=lambda *_: None)
        self.assertEqual((out["items"], out["projects"], out["timelines"], out["materials_back"]), (1, 1, 1, 1))
        self.assertIsNone(lib.get(old))
        self.assertIsNotNone(lib.get(late))
        self.assertIsNotNone(lib.get(mine))
        self.assertIsNotNone(lib.get(starter))
        self.assertIsNone(self.app.project_folder(pid))
        self.assertIsNotNone(self.app.project_folder(keep_pid))
        self.assertTrue((self.app.paths.data / "deleted" / "timelines" / f"{t_old.data['id']}.json").exists())
        self.assertTrue((self.app.paths.data / "timelines" / f"{t_new.data['id']}.json").exists())

    def test_starter_material_in_recently_deleted_is_not_added_twice(self):
        from app.materials import import_starter
        base = self.app.paths.root / "materials" / "starter" / "Wood097_1K-JPG"
        base.mkdir(parents=True)
        from PIL import Image
        Image.new("RGB", (8, 8), (120, 90, 60)).save(base / "Wood097_1K-JPG_Color.jpg")
        first = import_starter(self.app)
        self.assertEqual(len(first), 1)
        self.app.library.remove(first[0])
        self.assertEqual(import_starter(self.app), [])


if __name__ == "__main__":
    unittest.main()
