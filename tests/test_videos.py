"""Videos (was Timeline): videos in progress per project, the prompt bar (one undo step per request, a question
when it's vague, a scene plan for long jobs), redo, clips that move together, fades in words, a shorter version as
its own video, Save video asking before it replaces, a deleted clip leaving a named gap. Made-up clips only."""
from __future__ import annotations

import json
import shutil
import unittest
from pathlib import Path

from app.server import route
from tests.helpers import AppTestCase

HAS_FFMPEG = bool(shutil.which("ffmpeg"))


def get(app, path, **q):
    return route(app, "GET", "/api/" + path, {k: [str(v)] for k, v in q.items()}, {})


def post(app, path, body=None):
    return route(app, "POST", "/api/" + path, {}, body or {})


REPLIES = {}


def gemma(body):
    req = json.loads(body.get("prompt") or "{}").get("request", "") if (body.get("prompt") or "").startswith("{") else ""
    if "better" in req:
        return json.dumps({"reply": "", "question": {"text": "What should change?", "choices": ["Shorter", "Brighter"]}, "steps": []})
    if "carry on" in req:
        return json.dumps({"reply": "", "steps": [{"op": "carry_on", "after": "end", "scenes": ["she waves", "the boat leaves"]}]})
    if "fade" in req:
        return json.dumps({"reply": "Done.", "steps": [{"op": "fade", "clip": "all", "kind": "long"},
                                                        {"op": "title", "text": "Made-up harbour", "at": 0}]})
    return json.dumps({"steps": []})


class Videos(AppTestCase):
    ollama_responder = staticmethod(gemma)

    def setUp(self):
        super().setUp()
        from PIL import Image
        self.pid = post(self.app, "projects", {"name": "Made-up trip"})["id"]
        self.pics = []
        for k in range(3):
            f = self.root / "made" / f"photo{k}.png"
            f.parent.mkdir(parents=True, exist_ok=True)
            Image.new("RGB", (64, 48), (40 * k, 90, 120)).save(f)
            self.pics.append(self.app.library.add("result", f"Made-up photo {k + 1}", files={"image": [str(f)]}, project_id=self.pid))

    def new(self):
        return post(self.app, "videos", {"name": "Made-up harbour", "project": self.pid, "add": self.pics})

    def test_videos_in_progress_belong_to_their_project(self):
        v = self.new()
        self.assertEqual(len(v["tracks"][0]["clips"]), 3)
        self.assertEqual([x["name"] for x in get(self.app, "videos", project=self.pid)["in_progress"]], ["Made-up harbour"])
        other = post(self.app, "projects", {"name": "Made-up other"})["id"]
        self.assertEqual(get(self.app, "videos", project=other)["in_progress"], [])

    def test_a_request_is_one_undo_step_and_redo_brings_it_back(self):
        v = self.new()
        r = post(self.app, f"videos/{v['id']}/ask", {"text": "fade everything slowly and add a title"})
        clips = r["tracks"][0]["clips"]
        self.assertTrue(all(c["fade_in"] == 1.2 for c in clips))
        self.assertEqual(r["tracks"][5]["clips"][0]["text"], "Made-up harbour")
        u = post(self.app, f"videos/{v['id']}/undo")
        self.assertTrue(all(c["fade_in"] == 0 for c in u["tracks"][0]["clips"]), "one undo takes the whole request back")
        self.assertEqual(u["tracks"][5]["clips"], [])
        self.assertTrue(u["can_redo"])
        rd = post(self.app, f"videos/{v['id']}/redo")
        self.assertEqual(rd["tracks"][5]["clips"][0]["text"], "Made-up harbour")

    def test_a_vague_request_gets_one_question_with_choices(self):
        v = self.new()
        r = post(self.app, f"videos/{v['id']}/ask", {"text": "make it better"})
        self.assertEqual(r["question"]["choices"], ["Shorter", "Brighter"])

    def test_long_jobs_show_a_scene_plan_first(self):
        v = self.new()
        r = post(self.app, f"videos/{v['id']}/ask", {"text": "carry on with her waving"})
        self.assertEqual([s["text"] for s in r["plan"]["scenes"]], ["she waves", "the boat leaves"])
        self.assertGreater(r["plan"]["estimate_s"], 0)

    def test_tied_clips_move_together_until_unlinked(self):
        v = self.new()
        a, b = v["tracks"][0]["clips"][0]["id"], v["tracks"][0]["clips"][1]["id"]
        post(self.app, f"videos/{v['id']}/tie", {"clips": [a, b]})
        r = post(self.app, f"videos/{v['id']}/move", {"clip": a, "start": 2})
        starts = {c["id"]: c["start"] for c in r["tracks"][0]["clips"]}
        self.assertEqual(starts[a], 2.0)
        self.assertEqual(starts[b], 6.0)
        self.assertEqual(len(next(iter(r["tied"].values()))), 2)
        post(self.app, f"videos/{v['id']}/untie", {"clip": a})
        r = post(self.app, f"videos/{v['id']}/move", {"clip": a, "start": 0})
        self.assertEqual({c["id"]: c["start"] for c in r["tracks"][0]["clips"]}[b], 6.0)

    def test_a_shorter_version_is_its_own_video_linked_back(self):
        v = self.new()
        s = post(self.app, f"videos/{v['id']}/shorter", {"seconds": 6})
        self.assertNotEqual(s["id"], v["id"])
        self.assertLessEqual(s["duration"], 6.2)
        self.assertEqual(s["shorter_of"], v["id"])
        listing = get(self.app, "videos", project=self.pid)["in_progress"]
        self.assertEqual(next(x for x in listing if x["id"] == s["id"])["shorter_of_name"], "Made-up harbour")
        self.assertEqual(get(self.app, f"videos/{v['id']}")["duration"], 12.0, "the original is untouched")

    def test_saving_the_same_shape_again_asks(self):
        v = self.new()
        first = post(self.app, f"videos/{v['id']}/save", {"shape": "vertical"})
        self.assertEqual(first["name"], "Made-up harbour, phone")
        from app.timeline import Timeline
        t = Timeline.load(self.app, v["id"])
        t.data["exports"] = {"vertical": self.pics[0]}
        t.save()
        again = post(self.app, f"videos/{v['id']}/save", {"shape": "vertical"})
        self.assertIn("Replace it, or keep both?", again["ask"])
        keep = post(self.app, f"videos/{v['id']}/save", {"shape": "vertical", "again": "keep"})
        self.assertIn("job", keep)

    def test_a_deleted_clip_leaves_a_named_gap(self):
        v = self.new()
        path = Path(self.app.library.get(self.pics[1])["files"]["image"][0])
        path.unlink()
        r = get(self.app, f"videos/{v['id']}")
        gaps = [c for c in r["tracks"][0]["clips"] if c["gap"]]
        self.assertEqual([c["name"] for c in gaps], ["Made-up photo 2"])

    def test_a_pasted_script_is_shown_back_as_names_and_lines(self):
        v = self.new()
        r = post(self.app, f"videos/{v['id']}/script", {"text": "MIRA: The lamp is out.\nTOMAS: Then we wait."})
        self.assertEqual(r["lines"], [{"who": "MIRA", "line": "The lamp is out."}, {"who": "TOMAS", "line": "Then we wait."}])

    def test_deleting_a_video_in_progress_goes_to_recently_deleted(self):
        v = self.new()
        post(self.app, f"videos/{v['id']}/delete")
        self.assertEqual(get(self.app, "videos", project=self.pid)["in_progress"], [])
        rows = [r for r in get(self.app, "bin")["rows"] if r["type"] == "video"]
        self.assertEqual(rows[0]["name"], "Made-up harbour")

    @unittest.skipUnless(HAS_FFMPEG, "needs ffmpeg")
    def test_a_camera_move_over_a_still_renders(self):
        v = self.new()
        c = v["tracks"][0]["clips"][0]["id"]
        post(self.app, f"videos/{v['id']}/camera", {"clip": c, "move": "in"})
        from app.timeline import Timeline
        t = Timeline.load(self.app, v["id"])
        out = self.root / "made" / "preview.mp4"
        t.render(out, preview=True)
        self.assertTrue(out.stat().st_size > 1000)


if __name__ == "__main__":
    unittest.main()
