"""Projects are folders, the Shared area, Recently deleted, versions, built-ins, uploads in pieces. Made-up data."""
from __future__ import annotations

import time
import unittest
from pathlib import Path

from app import bin as recycle
from app import projects as P
from app.library import MY_STUFF
from app.server import route
from tests.helpers import AppTestCase


def get(app, path, **q):
    return route(app, "GET", "/api/" + path, {k: [str(v)] for k, v in q.items()}, {})


def post(app, path, body=None, raw=None, **q):
    return route(app, "POST", "/api/" + path, {k: [str(v)] for k, v in q.items()}, body or {}, raw)


class Projects(AppTestCase):
    def picture(self, name="made-up picture", project=None, **kw):
        f = self.root / "made" / f"{name.replace(' ', '_')}_{time.time_ns()}.png"
        f.parent.mkdir(parents=True, exist_ok=True)
        from PIL import Image
        Image.new("RGB", (16, 16), (200, 100, 50)).save(f)
        return self.app.library.add("result", name, files={"image": [str(f)]}, project_id=project, **kw)

    def test_my_stuff_is_there_and_things_land_in_it(self):
        cards = get(self.app, "projects")
        self.assertEqual([c["name"] for c in cards if c["my_stuff"]], ["My stuff"])
        iid = self.picture()
        self.assertEqual(self.app.library.get(iid)["project_id"], MY_STUFF)
        with self.assertRaises(Exception):
            post(self.app, f"projects/{MY_STUFF}/delete", {"name": "My stuff"})

    def test_a_job_lands_in_its_project_and_shared_kinds_stay_shared(self):
        pid = post(self.app, "projects", {"name": "Made-up harbour"})["id"]
        with self.app.library.landing(pid):
            pic = self.picture()
            char = self.app.library.add("character", "Made-up Mira")
        self.assertEqual(self.app.library.get(pic)["project_id"], pid)
        self.assertIsNone(self.app.library.get(char)["project_id"])
        self.assertIn(pid, self.app.library.get(char)["used_in"])
        card = get(self.app, f"projects/{pid}")
        self.assertEqual(card["items"], 1)
        self.assertEqual([t["name"] for t in card["shared_used"]], ["Made-up Mira"])
        shelves = {s["key"]: s for s in get(self.app, "shared")}
        self.assertEqual([t["name"] for t in shelves["characters"]["items"]], ["Made-up Mira"])

    def test_move_tag_and_versions(self):
        a = post(self.app, "projects", {"name": "Made-up A"})["id"]
        b = post(self.app, "projects", {"name": "Made-up B"})["id"]
        one = self.picture("made-up pier", a)
        two = self.app.library.add("result", "made-up pier again", project_id=a, stack_of=one)
        items = get(self.app, f"projects/{a}/items")
        self.assertEqual(len(items), 1, "two versions show as one tile")
        self.assertEqual(items[0]["id"], two)
        self.assertEqual(items[0]["versions"], 2)
        post(self.app, f"library/{one}/choose")
        self.assertEqual(get(self.app, f"projects/{a}/items")[0]["id"], one)
        self.app.library.add("result", "made-up pier third", project_id=a, stack_of=one)
        self.assertEqual(get(self.app, f"projects/{a}/items")[0]["id"], one, "your pick wins over the newest")
        r = post(self.app, "library/move", {"ids": [one], "project": b})
        self.assertEqual(r["moved"], [one])
        self.assertEqual(get(self.app, f"projects/{a}/items"), [])
        self.assertEqual(len(get(self.app, f"library/{one}/versions")), 3, "versions move together")
        post(self.app, "library/tag", {"ids": [one], "add": ["harbour"]})
        self.assertIn("harbour", self.app.library.get(one)["tags"])
        self.assertEqual([t["id"] for t in get(self.app, "search", q="harbour")], [one])

    def test_private_projects_stay_out_of_search_home_and_covers(self):
        pid = post(self.app, "projects", {"name": "Made-up family", "private": True})["id"]
        iid = self.picture("made-up birthday", pid)
        self.assertEqual(get(self.app, "search", q="birthday"), [])
        self.assertEqual([t["id"] for t in get(self.app, "search", q="birthday", private="1")], [iid])
        self.assertIsNone(get(self.app, f"projects/{pid}")["cover"])
        self.assertEqual(get(self.app, "home")["recent"], [])
        self.assertEqual([t["id"] for t in get(self.app, f"projects/{pid}/items")], [iid], "inside, all is shown")

    def test_search_by_your_words_who_and_date(self):
        iid = self.app.library.add("result", "Picture 1", recipe={"asked": {"prompt": "a rainy pier with a red umbrella",
                                                                              "characters": ["Mira"]}})
        self.assertEqual([t["id"] for t in get(self.app, "search", q="red umbrella")], [iid])
        self.assertEqual([t["id"] for t in get(self.app, "search", who="Mira")], [iid])
        today = time.strftime("%Y-%m-%d")
        self.assertEqual(len(get(self.app, "search", since=today)), 1)
        self.assertEqual(get(self.app, "search", until="2020-01-01"), [])

    def test_delete_a_project_by_its_name_then_bring_it_back(self):
        pid = post(self.app, "projects", {"name": "Made-up Lantern Book", "kind": "book"})["id"]
        iid = self.picture("made-up lantern", pid)
        with self.assertRaises(Exception):
            post(self.app, f"projects/{pid}/delete", {"name": "lantern"})
        r = post(self.app, f"projects/{pid}/delete", {"name": " made-up  lantern book "})
        self.assertEqual(r["items"], 1)
        self.assertNotIn(pid, [c["id"] for c in get(self.app, "projects")])
        rows = get(self.app, "bin")["rows"]
        self.assertEqual([(r["type"], r["name"]) for r in rows], [("project", "Made-up Lantern Book")])
        self.assertEqual(rows[0]["days_left"], 3.0)
        post(self.app, "bin/restore", {"rows": [{"type": "project", "id": pid}]})
        self.assertIn(pid, [c["id"] for c in get(self.app, "projects", kind="book")])
        self.assertIsNotNone(self.app.library.get(iid))

    def test_recently_deleted_keeps_three_days_then_frees_files(self):
        iid = self.picture()
        path = Path(self.app.library.get(iid)["files"]["image"][0])
        post(self.app, "library/delete", {"ids": [iid]})
        self.assertTrue(path.exists())
        self.assertEqual([r["id"] for r in get(self.app, "bin")["rows"]], [iid])
        self.app.db.execute("UPDATE items SET deleted_at=? WHERE id=?", (time.time() - 2.9 * 86400, iid))
        recycle.purge_all(self.app)
        self.assertTrue(path.exists())
        self.app.db.execute("UPDATE items SET deleted_at=? WHERE id=?", (time.time() - 3.1 * 86400, iid))
        recycle.purge_all(self.app)
        self.assertFalse(path.exists())
        self.assertEqual(get(self.app, "bin")["rows"], [])

    def test_shift_delete_skips_recently_deleted_and_empty_clears_it(self):
        a, b = self.picture("made-up a"), self.picture("made-up b")
        pa = Path(self.app.library.get(a)["files"]["image"][0])
        post(self.app, "library/delete", {"ids": [a], "for_good": True})
        self.assertFalse(pa.exists())
        post(self.app, "library/delete", {"ids": [b]})
        self.assertEqual(len(get(self.app, "bin")["rows"]), 1)
        post(self.app, "bin/empty")
        self.assertEqual(get(self.app, "bin")["rows"], [])

    def test_built_ins_are_skipped_by_select_all_and_asked_about_alone(self):
        oak = self.app.library.add("material", "Made-up oak", builtin=True)
        pic = self.picture()
        r = post(self.app, "library/delete", {"ids": [oak, pic], "select_all": True})
        self.assertEqual(r["deleted"], [pic])
        self.assertEqual(r["builtin"], 1)
        r = post(self.app, "library/delete", {"ids": [oak]})
        self.assertEqual(r["deleted"], [])
        self.assertEqual(r["builtin"][0]["name"], "Made-up oak")
        r = post(self.app, "library/delete", {"ids": [oak], "confirm_builtin": True})
        self.assertEqual(r["deleted"], [oak])

    def test_pack_away_frees_space_and_unpack_brings_it_back(self):
        pid = post(self.app, "projects", {"name": "Made-up finished"})["id"]
        folder = self.app.project_folder(pid)
        (folder / "results").mkdir(parents=True, exist_ok=True)
        f = folder / "results" / "made-up.png"
        from PIL import Image
        Image.new("RGB", (32, 32), (10, 20, 30)).save(f)
        iid = self.app.library.add("result", "made-up", files={"image": [str(f)]}, project_id=pid)
        r = post(self.app, f"projects/{pid}/pack")
        self.assertTrue(Path(r["file"]).is_file())
        self.assertFalse(f.exists())
        self.assertNotIn(pid, [c["id"] for c in get(self.app, "projects")])
        self.assertIn(pid, [c["id"] for c in get(self.app, "projects", packed="1")])
        post(self.app, f"projects/{pid}/unpack")
        self.assertTrue(f.exists())
        self.assertIsNotNone(self.app.library.get(iid))

    def test_upload_in_pieces_lands_in_the_project_with_its_date(self):
        pid = post(self.app, "projects", {"name": "Made-up uploads"})["id"]
        from io import BytesIO

        from PIL import Image
        im = Image.new("RGB", (64, 48), (1, 2, 3))
        exif = im.getexif()
        exif[306] = "2024:05:06 07:08:09"
        buf = BytesIO()
        im.save(buf, "JPEG", exif=exif)
        data = buf.getvalue()
        up = post(self.app, "uploads/start", {"name": "made up.jpg", "size": len(data), "project": pid, "batch": "b1"})
        half = len(data) // 2
        self.assertEqual(post(self.app, f"uploads/{up['upload']}/piece", raw=data[:half], offset=0)["received"], half)
        self.assertEqual(post(self.app, f"uploads/{up['upload']}/piece", raw=data[:half], offset=0)["received"], half,
                         "a piece sent twice is ignored")
        post(self.app, f"uploads/{up['upload']}/piece", raw=data[half:], offset=half)
        done = post(self.app, f"uploads/{up['upload']}/finish")
        item = self.app.library.get(done["item"])
        self.assertEqual(item["project_id"], pid)
        self.assertIn("uploaded", item["tags"])
        self.assertEqual(time.strftime("%Y-%m-%d", time.localtime(item["data"]["taken"])), "2024-05-06")
        self.assertEqual(item["data"]["batch"], "b1")
        with self.assertRaises(Exception):
            post(self.app, "uploads/start", {"name": "huge.mp4", "size": 600 * 1024 * 1024})

    def test_rewound_chapters_wait_in_recently_deleted(self):
        pid = post(self.app, "projects", {"name": "Made-up book", "kind": "book"})["id"]
        store = self.app.story(pid)
        for n in (1, 2, 3):
            store.save_chapter(n, {"title": f"Made-up {n}", "written": True})
            store.save_chapter_text(n, f"Made-up text {n}.")
            store.snapshot(n)
        store.rewind(1)
        self.assertEqual(store.chapter_numbers(), [1])
        rows = [r for r in get(self.app, "bin")["rows"] if r["type"] == "chapters"]
        self.assertEqual(rows[0]["name"], "Chapters 2–3 of Made-up book")
        post(self.app, "bin/restore", {"rows": [rows[0]]})
        self.assertEqual(store.chapter_numbers(), [1, 2, 3])
        self.assertEqual(store.chapter_text(3), "Made-up text 3.")

    def test_older_install_moves_items_into_their_projects_once(self):
        self.app.db.execute("DELETE FROM meta WHERE key='projects_v2'")
        pid = self.app.create_project("Made-up old")
        loose = self.app.library.add("result", "made-up loose")
        used = self.app.library.add("result", "made-up used")
        self.app.db.execute("UPDATE items SET project_id=NULL WHERE id IN (?,?)", (loose, used))
        self.app.library.use(used, pid)
        P.migrate(self.app)
        self.assertEqual(self.app.library.get(loose)["project_id"], MY_STUFF)
        self.assertEqual(self.app.library.get(used)["project_id"], pid)


if __name__ == "__main__":
    unittest.main()
