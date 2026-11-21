"""Library and characters — recipes, search, locking, packages, undo."""
import shutil
import tempfile
import unittest
from pathlib import Path

from app.db import Database
from app.history import History
from app.library import Library, Locked


class LibraryTests(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.db = Database(None)
        self.lib = Library(self.db, self.dir / "library")

    def tearDown(self):
        self.db.close()
        shutil.rmtree(self.dir, ignore_errors=True)

    def test_every_item_keeps_its_recipe(self):
        """Every item keeps prompt, seed, models and settings, so it can be made again"""
        recipe = {"prompt": "made-up knight", "seed": 123, "model": "MOSS", "loras": [], "workflow": "moss_txt2img"}
        iid = self.lib.add("result", "Knight 1", recipe=recipe)
        self.assertEqual(self.lib.make_again(iid), recipe)

    def test_search_by_text_kind_and_tag(self):
        """Items are found by text, kind, tag and favourites"""
        a = self.lib.add("character", "Made-up Captain Orla", tags=["pirate"], data={"notes": "bald, scar"})
        self.lib.add("material", "Oak planks", tags=["wood"])
        self.assertEqual([i["id"] for i in self.lib.search("orla")], [a])
        self.assertEqual([i["id"] for i in self.lib.search("scar")], [a])
        self.assertEqual(len(self.lib.search(kind="material")), 1)
        self.assertEqual(len(self.lib.search(tag="pirate")), 1)
        self.lib.favourite(a)
        self.assertEqual(len(self.lib.search(favourites=True)), 1)

    def test_locked_items_make_new_versions(self):
        """A locked character can't be changed by accident: changes make a new version"""
        a = self.lib.add("character", "Made-up Orla", data={"hair": "none"})
        self.lib.lock(a)
        b = self.lib.update(a, data={"hair": "red"})
        self.assertNotEqual(a, b)
        self.assertEqual(self.lib.get(a)["data"]["hair"], "none")
        self.assertEqual(self.lib.get(b)["version"], 2)
        self.assertEqual([v["id"] for v in self.lib.versions(b)], [b, a])
        with self.assertRaises(Locked):
            self.lib.remove(a)

    def test_shows_where_items_are_used(self):
        """Each item shows which projects use it; items used only by one project are found"""
        a = self.lib.add("character", "Orla")
        b = self.lib.add("character", "Bram")
        self.lib.use(a, "p1")
        self.lib.use(b, "p1")
        self.lib.use(b, "p2")
        self.assertEqual(self.lib.get(b)["used_in"], ["p1", "p2"])
        self.assertEqual(self.lib.only_used_in("p1"), [a])

    def test_package_round_trip_between_pcs(self):
        """Items move between PCs as a package file you export and import yourself"""
        img = self.dir / "sheet.png"
        img.write_bytes(b"made-up image")
        a = self.lib.add("character", "Orla", recipe={"seed": 1}, tags=["x"], files={"sheet": [str(img)]})
        pkg = self.lib.export_package([a], self.dir / "orla.vyrupkg")
        other_db = Database(None)
        other = Library(other_db, self.dir / "other")
        [b] = other.import_package(pkg)
        item = other.get(b)
        self.assertEqual(item["name"], "Orla")
        self.assertEqual(item["recipe"], {"seed": 1})
        self.assertEqual(Path(item["files"]["sheet"][0]).read_bytes(), b"made-up image")
        other_db.close()


class HistoryTests(unittest.TestCase):
    def test_undo_and_redo(self):
        """Undo returns the reversing action; redo brings it back"""
        h = History(Database(None))
        h.record("p1", "set_theme", {"value": "light"}, {"action": "set_theme", "params": {"value": "dark"}})
        self.assertEqual(h.undo("p1"), {"action": "set_theme", "params": {"value": "dark"}})
        self.assertIsNone(h.undo("p1"))
        self.assertEqual(h.redo("p1"), {"action": "set_theme", "params": {"value": "light"}})


if __name__ == "__main__":
    unittest.main()
