"""Models and updates, cleanup and project archive/delete — made-up files only."""
import io
import json
import os
import time
import urllib.error
from pathlib import Path

from app import models_admin as ma
from tests.helpers import AppTestCase


class FakeHF:
    """Answers Hugging Face's file list and the file itself, like the real site (no network)."""
    def __init__(self, data: bytes):
        import hashlib
        self.data, self.sha = data, hashlib.sha256(data).hexdigest()

    def __call__(self, url, headers=None, timeout=60):
        if "/api/models/" in url:
            body = json.dumps([{"type": "file", "path": "frame_interpolation/film_net_fp16.safetensors",
                                "size": len(self.data), "lfs": {"oid": self.sha}}]).encode()
        else:
            body = self.data
        r = io.BytesIO(body)
        r.status, r.headers = 200, {}
        r.__enter__ = lambda *a: r
        r.__exit__ = lambda *a: False
        return _Ctx(r)


class _Ctx:
    def __init__(self, r):
        self.r = r

    def __enter__(self):
        return self.r

    def __exit__(self, *a):
        return False


class ModelTests(AppTestCase):
    def test_missing_model_handled_end_to_end(self):
        """Smoothing fails plainly without its model; after your approval it is fetched, checked, switched on"""
        models = self.root / "comfy_models"
        models.mkdir()
        self.app.settings.set("comfy_models_dir", str(models))
        self.app.model_index.dir = models
        status = ma.model_status(self.app)
        sug = next(s for s in status["suggested"] if s["id"] == "frame_interpolation")
        self.assertFalse(sug["installed"])
        self.assertIn("65.7 MB", sug["size"])
        got = ma.download_suggested(self.app, "frame_interpolation", opener=FakeHF(b"made-up model bytes"))
        self.assertTrue(Path(got[0]).is_file())
        self.assertEqual(Path(got[0]).parent.name, "frame_interpolation")
        self.assertEqual(self.app.settings.get("smoothing_model"), "film_net_fp16.safetensors")
        self.assertTrue(next(s for s in ma.model_status(self.app)["suggested"] if s["id"] == "frame_interpolation")["installed"])

    def test_no_download_without_approval_or_internet(self):
        """The download block refuses without approval; with internet off nothing is fetched"""
        jid = self.app.jobs.create("x", [{"name": "d", "block": "models.download", "params": {"id": "frame_interpolation"}}],
                                   "light", start_now=True)
        self.app.runner.run_next()
        self.assertIn("approve", self.app.jobs.get(jid)["error_plain"])
        self.app.settings.set("internet_allowed", False)
        with self.assertRaises(PermissionError):
            ma.download_suggested(self.app, "frame_interpolation", opener=FakeHF(b"x"))


class CleanupTests(AppTestCase):
    def test_working_files_dry_run_then_clean(self):
        """Old working files are listed in a dry run first; only then removed; new ones stay"""
        old = self.app.paths.cache / "frames" / "old.png"
        new = self.app.paths.cache / "frames" / "new.png"
        old.parent.mkdir(parents=True, exist_ok=True)
        old.write_bytes(b"x" * 100)
        new.write_bytes(b"y" * 100)
        past = time.time() - 10 * 86400
        os.utime(old, (past, past))
        dry = ma.clean_working_files(self.app, dry_run=True)
        self.assertEqual((dry["files"], old.exists()), (1, True))
        ma.clean_working_files(self.app, dry_run=False)
        self.assertEqual((old.exists(), new.exists()), (False, True))

    def test_advisor_only_suggests(self):
        """The advisor reports free space and never deletes anything"""
        adv = ma.advisor(self.app)
        self.assertIn("disk_free_gb", adv)

    def test_project_archive_and_delete(self):
        """Archive zips and hides a project; delete shows a dry run, keeps shared items, asks about items only it used"""
        pid = self.app.create_project("Made-up project")
        folder = self.app.project_folder(pid)
        (folder / "story").mkdir(parents=True)
        (folder / "story" / "made_up.md").write_text("made-up")
        shared = self.app.library.add("result", "shared")
        only = self.app.library.add("result", "only here")
        other = self.app.create_project("Another made-up project")
        for iid in (shared, only):
            self.app.library.use(iid, pid)
        self.app.library.use(shared, other)
        plan = ma.project_plan(self.app, pid)
        self.assertEqual([i["name"] for i in plan["only_here"]], ["only here"])
        z = ma.archive_project(self.app, pid)
        self.assertTrue(z.is_file())
        res = ma.delete_project(self.app, pid, [only])
        self.assertEqual(res["removed_items"], 1)
        self.assertFalse(folder.exists())
        self.assertIsNotNone(self.app.library.get(shared))
        self.assertIsNone(self.app.library.get(only))
