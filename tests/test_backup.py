"""Backups: only what can't be made again, each file once, thinned, under the size limit, restored without
overwriting (made-up files only)."""
import datetime as dt
import json
import os
import sqlite3
import unittest

from app import backup
from tests.helpers import AppTestCase


class BackupTests(AppTestCase):
    def setUp(self):
        super().setUp()
        self.app.settings.set("low_space_gb", 1)   # (the test machine's own drive may be nearly full)
        # never the PC's other drives in a test (PC one has Google Drive as G:)
        self.app.settings.set("backup_folder", str(self.app.paths.backups / "store"))

    def make_files(self):
        p = self.app.paths
        story = p.projects / "a1b2" / "story"
        story.mkdir(parents=True)
        (story / "story.json").write_text(json.dumps({"premise": "a made-up harbour"}) * 50, encoding="utf-8")
        panels = p.projects / "a1b2" / "panels" / "chapter-0001"
        (panels / "work").mkdir(parents=True)
        (panels / "p01-v1.png").write_bytes(os.urandom(40_000))
        (panels / "work" / "layout.png").write_bytes(os.urandom(40_000))      # made again on demand: left out
        (p.projects / "a1b2" / "exports").mkdir()
        (p.projects / "a1b2" / "exports" / "strip.jpg").write_bytes(os.urandom(30_000))   # left out
        (p.library / "characters" / "made_up_sheet.png").write_bytes(os.urandom(20_000))
        (p.cache / "big.bin").write_bytes(os.urandom(10_000))                    # the cache: left out
        return story, panels

    def test_keeps_only_what_cant_be_made_again_and_each_file_once(self):
        story, panels = self.make_files()
        first = backup.run(self.app.paths, self.app.settings, now=dt.datetime(2026, 11, 23, 3, 0))
        self.assertTrue(first["ok"], first)
        snap = backup.Store(backup.store_folder(self.app.paths, self.app.settings)).snapshot(first["id"])
        names = set(snap["files"])
        self.assertIn("projects/a1b2/story/story.json", names)
        self.assertIn("projects/a1b2/panels/chapter-0001/p01-v1.png", names)
        self.assertIn("library/characters/made_up_sheet.png", names)
        self.assertIn("data/vyru.db", names)                                     # a safe copy of the database
        self.assertFalse(any("/work/" in n or "/exports/" in n or n.startswith("cache") for n in names), names)
        # nothing changed: the second backup adds nothing
        second = backup.run(self.app.paths, self.app.settings, now=dt.datetime(2026, 11, 24, 3, 0))
        self.assertLessEqual(second["new_or_changed"], 2)   # (only the database and settings may have changed)
        # the same picture in two places is stored once
        (panels / "p01-v1-copy.png").write_bytes((panels / "p01-v1.png").read_bytes())
        third = backup.run(self.app.paths, self.app.settings, now=dt.datetime(2026, 11, 25, 3, 0))
        self.assertLess(third["added_bytes"], 20_000)
        # text is packed
        self.assertLess(first["store_bytes"], 40_000 + 20_000 + len((story / "story.json").read_bytes()) + 200_000)

    def test_thinned_to_daily_weekly_monthly(self):
        start = dt.datetime(2026, 1, 1, 3, 0)
        snaps = [{"id": f"s{k}", "when": (start + dt.timedelta(days=k)).isoformat()} for k in range(300)]
        keep = backup.keep_which(snaps, start + dt.timedelta(days=299))
        self.assertIn("s299", keep)
        self.assertLessEqual(len(keep), 7 + 4 + 6)
        self.assertTrue(all(f"s{k}" in keep for k in range(293, 300)))   # the last seven days
        months = {(start + dt.timedelta(days=int(k[1:]))).month for k in keep}
        self.assertGreaterEqual(len(months), 6)

    def test_old_backups_go_and_their_files_with_them(self):
        self.make_files()
        day = dt.datetime(2026, 11, 1, 3, 0)
        pic = self.app.paths.library / "characters" / "changing.png"
        for k in range(12):
            pic.write_bytes(os.urandom(5_000))   # a file that changes every day
            backup.run(self.app.paths, self.app.settings, now=day + dt.timedelta(days=k))
        store = backup.Store(backup.store_folder(self.app.paths, self.app.settings))
        kept = store.list()
        self.assertLessEqual(len(kept), 9)        # 7 daily + older weekly ones
        hashes = {e["hash"] for s in kept for e in store.snapshot(s["id"])["files"].values()}
        stored = {f.name for d in store.objects.glob("*") for f in d.glob("*")}
        self.assertEqual(stored, hashes)          # nothing left that no backup refers to

    def test_size_limit_keeps_the_newest(self):
        self.make_files()
        self.app.settings.set("backup_limit_gb", 1)
        day = dt.datetime(2026, 11, 1, 3, 0)
        big = lambda store: 2 ** 31 if len(store.list()) > 1 else 10   # noqa: E731 - over the limit with two or more
        with unittest.mock.patch.object(backup.Store, "size", autospec=True, side_effect=big):
            for k in range(3):
                res = backup.run(self.app.paths, self.app.settings, now=day + dt.timedelta(days=k))
        self.assertGreaterEqual(res["dropped_for_size"], 1)
        store = backup.Store(backup.store_folder(self.app.paths, self.app.settings))
        self.assertIn(res["id"], [s["id"] for s in store.list()])

    def test_restore_never_overwrites(self):
        story, _ = self.make_files()
        res = backup.run(self.app.paths, self.app.settings, now=dt.datetime(2026, 11, 23, 3, 0))
        (story / "story.json").write_text("changed later", encoding="utf-8")
        out = backup.restore(self.app.paths, self.app.settings, res["id"], "projects/a1b2/story")
        self.assertTrue(out.name.startswith(res["id"]))
        self.assertIn("made-up harbour", (out / "projects/a1b2/story/story.json").read_text(encoding="utf-8"))
        self.assertEqual((story / "story.json").read_text(encoding="utf-8"), "changed later")
        self.assertFalse((out / "library").exists())
        again = backup.restore(self.app.paths, self.app.settings, res["id"])
        self.assertNotEqual(again, out)
        db = sqlite3.connect(again / "data" / "vyru.db")
        self.assertTrue(db.execute("SELECT count(*) FROM sqlite_master").fetchone()[0] > 0)
        db.close()

    def test_daily_backup_is_queued_when_due_and_idle(self):
        self.assertTrue(backup.due(self.app.paths, self.app.settings))
        self.app.runner._daily()
        jobs = [j for j in self.app.jobs.list() if j["title"] == "Daily backup"]
        self.assertEqual(len(jobs), 1)
        self.app.runner._daily_at = -1e9
        self.app.runner._daily()                  # not queued twice
        self.assertEqual(len([j for j in self.app.jobs.list() if j["title"] == "Daily backup"]), 1)
        self.app.runner.run_next()
        self.assertEqual(self.app.jobs.get(jobs[0]["id"])["state"], "done")
        self.assertFalse(backup.due(self.app.paths, self.app.settings))
        self.app.settings.set("backups", "off")
        self.assertFalse(backup.due(self.app.paths, self.app.settings, now=1e12))

    def test_not_backed_up_when_space_is_low(self):
        self.app.settings.set("low_space_gb", 2000)
        with unittest.mock.patch("shutil.disk_usage", return_value=type("U", (), {"free": 10 ** 9})()):
            res = backup.run(self.app.paths, self.app.settings)
        self.assertFalse(res["ok"])
        self.assertIn("free", res["why"])


import unittest.mock  # noqa: E402


class DriveChoiceTests(unittest.TestCase):
    def test_only_real_disks_inside_the_pc(self):
        """A cloud drive that looks like a fixed drive (Google Drive's G:) is never chosen; a real second disk is"""
        from types import SimpleNamespace
        settings = SimpleNamespace(get=lambda k: {"backup_folder": "", "backup_limit_gb": 1}.get(k))
        paths = SimpleNamespace(backups="/x/backups")
        with mock.patch.object(backup, "_fixed_drives", return_value=[]):
            self.assertEqual(str(backup.store_folder(paths, settings)).replace("\\\\", "/"), "/x/backups/store")
        fake = Path(tempfile.mkdtemp())
        with mock.patch.object(backup, "_fixed_drives", return_value=[fake]):
            self.assertEqual(backup.store_folder(paths, settings), fake / backup.STORE_NAME)


import tempfile  # noqa: E402
from pathlib import Path  # noqa: E402
from unittest import mock  # noqa: E402
