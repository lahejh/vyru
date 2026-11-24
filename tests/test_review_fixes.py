"""The fixes from the code reviews of 24 Nov 2026, each with a test that fails on the code before it. Made-up
material only."""
from __future__ import annotations

import json
import threading
import time
import unittest
from unittest import mock

from app.engine.watchdog import PlainError
from app.timeline import Timeline
from tests.helpers import AppTestCase


class TimelineSaves(AppTestCase):
    """The top issue of the review: a job finishing while you edit could wipe out your edits."""

    def new(self):
        return Timeline.new(self.app, "Made-up video")

    def titles(self, tid):
        return [c["text"] for c in Timeline.load(self.app, tid).track("titles")["clips"]]

    def test_a_save_from_an_out_of_date_copy_is_refused_and_the_other_change_is_kept(self):
        tid = self.new().data["id"]
        mine, job = Timeline.load(self.app, tid), Timeline.load(self.app, tid)
        job.add_text("titles", "made-up title the job put in", 0, 2)
        with self.assertRaises(PlainError) as e:
            mine.add_text("titles", "made-up edit on an old copy", 3, 5)
        self.assertEqual(e.exception.code, "timeline_changed")
        self.assertEqual(self.titles(tid), ["made-up title the job put in"])

    def test_one_change_at_a_time(self):
        tid = self.new().data["id"]
        order = []

        def slow():
            with Timeline.change(self.app, tid) as t:
                order.append("slow in")
                time.sleep(0.3)
                t.add_text("titles", "made-up slow", 0, 1)
        th = threading.Thread(target=slow)
        th.start()
        time.sleep(0.05)
        with Timeline.change(self.app, tid) as t:   # waits for the slow one, then sees its change
            order.append("quick in")
            t.add_text("titles", "made-up quick", 2, 3)
        th.join()
        self.assertEqual(order, ["slow in", "quick in"])
        self.assertEqual(sorted(self.titles(tid)), ["made-up quick", "made-up slow"])

    def test_a_save_cut_off_halfway_leaves_the_old_file_whole(self):
        t = self.new()
        t.add_text("titles", "made-up kept title", 0, 2)
        before = t.path.read_text(encoding="utf-8")
        with mock.patch("app.timeline.os.replace", side_effect=OSError("made-up power cut")):
            with self.assertRaises(OSError):
                t.add_text("titles", "made-up lost title", 3, 4)
        self.assertEqual(t.path.read_text(encoding="utf-8"), before)
        self.assertEqual(json.loads(before)["tracks"][-1]["clips"][0]["text"], "made-up kept title")
        self.assertEqual(list(t.path.parent.glob("*.tmp")), [])

    def test_a_file_held_open_for_a_moment_is_saved_on_a_second_try(self):
        t = self.new()
        real, calls = __import__("os").replace, []

        def busy(a, b):
            calls.append(1)
            if len(calls) < 3:
                raise PermissionError("made-up: in use")
            return real(a, b)
        with mock.patch("app.timeline.os.replace", side_effect=busy):
            t.add_text("titles", "made-up title", 0, 2)
        self.assertEqual(self.titles(t.data["id"]), ["made-up title"])

    def test_a_job_finishing_while_gemma_reads_the_prompt_bar_keeps_both(self):
        """The real case: you ask for a title; while Gemma reads, a carry-on puts its clip in. Both stay."""
        from app.videos import route
        tid = self.new().data["id"]
        app = self.app

        def gemma(body):
            with Timeline.change(app, tid) as t:   # the job finishing meanwhile
                t.add_text("titles", "made-up title from a finished job", 0, 2)
            return json.dumps({"reply": "Done.", "steps": [{"op": "title", "text": "made-up title you asked for", "at": 4}]})
        self.ollama.responder = gemma
        route(self.app, "POST", ["videos", tid, "ask"], lambda k: None, {"text": "add a made-up title"})
        self.assertEqual(sorted(self.titles(tid)), ["made-up title from a finished job", "made-up title you asked for"])


if __name__ == "__main__":
    unittest.main()


class PackAway(AppTestCase):
    """A file another project still uses stays when a project is packed away, however its path was written."""

    def setUp(self):
        super().setUp()
        from PIL import Image
        from app.server import route
        self.post = lambda path, body=None: route(self.app, "POST", "/api/" + path, {}, body or {})
        self.pid = self.post("projects", {"name": "Made-up finished"})["id"]
        folder = self.app.project_folder(self.pid) / "results"
        folder.mkdir(parents=True, exist_ok=True)
        self.shared, self.own = folder / "made-up shared.png", folder / "made-up own.png"
        for f in (self.shared, self.own):
            Image.new("RGB", (32, 32), (10, 20, 30)).save(f)
        self.app.library.add("result", "made-up own", files={"image": [str(self.own)]}, project_id=self.pid)
        self.app.library.add("result", "made-up shared", files={"image": [str(self.shared)]}, project_id=self.pid)
        self.other = self.post("projects", {"name": "Made-up other"})["id"]

    def test_a_file_another_project_uses_stays_when_its_path_is_written_another_way(self):
        written_otherwise = str(self.shared.parent / ".." / "results" / self.shared.name)
        self.app.library.add("result", "made-up reuse", files={"image": [written_otherwise]}, project_id=self.other)
        self.post(f"projects/{self.pid}/pack")
        self.assertTrue(self.shared.exists())
        self.assertFalse(self.own.exists())

    def test_a_file_in_another_projects_video_stays(self):
        t = Timeline.new(self.app, "Made-up other video", project_id=self.other)
        t.add_clip("video", str(self.shared), 0, 2, record=False)
        self.post(f"projects/{self.pid}/pack")
        self.assertTrue(self.shared.exists())
        self.assertFalse(self.own.exists())
