"""Interface — local page, API, live updates and privacy."""
import http.client
import json
import time
import unittest

from app.config import Settings, SettingsError
from app.logs import TechLog, clean
from app.paths import Paths
from app.server import serve
from tests.helpers import REPO, AppTestCase
from tests.test_guide import scripted_gemma


class ServerTests(AppTestCase):
    ollama_responder = staticmethod(scripted_gemma)

    def setUp(self):
        super().setUp()
        self.httpd = serve(self.app, port=0)
        self.port = self.httpd.server_address[1]

    def tearDown(self):
        self.httpd.shutdown()
        self.httpd.server_close()
        super().tearDown()

    def req(self, method, path, body=None, headers=None, host=None):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        h = {"Host": host or f"127.0.0.1:{self.port}"}
        if method == "POST":
            h["X-Vyru"] = "1"
            h["Content-Type"] = "application/json"
        h.update(headers or {})
        c.request(method, path, body=json.dumps(body) if body is not None else None, headers=h)
        r = c.getresponse()
        data = r.read()
        c.close()
        return r.status, r.getheader("Cache-Control"), data

    def test_cards_show_a_made_up_example_until_you_have_your_own(self):
        """Made-up example pictures are drawn once for the cards; your newest result with a template replaces it"""
        import io
        from PIL import Image as _Image
        buf = io.BytesIO()
        _Image.new("RGB", (64, 48), (200, 90, 40)).save(buf, "PNG")
        self.comfy.image_bytes = buf.getvalue()
        self.assertEqual(self.req("GET", "/api/templates/poster/example")[0], 404)
        jid = self.app.jobs.create("examples", [{"name": "e", "block": "templates.examples",
                                                 "params": {"only": ["poster", "variations"], "poll": 0.02}}], "heavy",
                                   start_now=True)
        self.app.runner.run_next()
        job = self.app.jobs.get(jid)
        self.assertEqual(job["state"], "done", job["error_plain"])
        self.assertEqual(job["steps"][0]["result"]["made"], ["poster", "variations"])
        status, headers, body = self.req("GET", "/api/templates/poster/example")
        self.assertEqual(status, 200)
        self.assertTrue(body[:3] == b"\xff\xd8\xff")   # a JPEG
        self.assertEqual(self.app.library.search(), [])  # nothing added to your library

    def test_only_listens_on_this_pc(self):
        """The page answers on 127.0.0.1 only"""
        self.assertEqual(self.httpd.server_address[0], "127.0.0.1")

    def test_refuses_other_sites(self):
        """Requests from other sites are refused (wrong host, other origin, cross-site, missing header)"""
        self.assertEqual(self.req("GET", "/api/status", host="evil.example")[0], 403)
        self.assertEqual(self.req("GET", "/api/status", headers={"Origin": "https://evil.example"})[0], 403)
        self.assertEqual(self.req("GET", "/api/status", headers={"Sec-Fetch-Site": "cross-site"})[0], 403)
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        c.request("POST", "/api/pause-all", body="{}", headers={"Host": f"127.0.0.1:{self.port}"})
        self.assertEqual(c.getresponse().status, 403)  # no X-Vyru header: refused
        c.close()

    def test_browser_told_not_to_cache(self):
        """Every answer tells the browser not to keep a copy"""
        self.assertEqual(self.req("GET", "/api/status")[1], "no-store")

    def test_status_and_templates(self):
        """Status shows the card and queue; templates are listed"""
        status, _, data = self.req("GET", "/api/status")
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(data)["gpu"]["profile"], "12gb")
        templates = json.loads(self.req("GET", "/api/templates")[2])
        self.assertTrue(any(t["id"] == "webtoon_chapter" for t in templates))

    def test_guide_flow_from_words_to_job(self):
        """Words → plan (a cheap choice like the style is the usual one, shown as a chip; you can change it) → yes →
        a job in the queue"""
        plan = json.loads(self.req("POST", "/api/guide/plan", {"text": "a made-up fox in the snow"})[2])
        self.assertTrue(plan["ready"])
        plan = json.loads(self.req("POST", "/api/guide/answer", {"plan": plan["id"], "key": "style",
                                                                 "you_choose": True})[2])
        self.assertTrue(plan["ready"])
        job = json.loads(self.req("POST", "/api/guide/approve", {"plan": plan["id"]})[2])
        self.assertIn("job", job)
        self.assertEqual(json.loads(self.req("GET", f"/api/jobs/{job['job']}")[2])["template_id"],
                         "scene_from_description")

    def test_actions_and_undo(self):
        """Actions run through the fixed list and can be undone"""
        self.assertEqual(self.req("POST", "/api/action", {"action": "set_theme", "params": {"value": "light"}})[0], 200)
        self.assertEqual(self.app.settings.get("theme"), "light")
        self.req("POST", "/api/undo", {})
        self.assertEqual(self.app.settings.get("theme"), "dark")
        self.assertEqual(self.req("POST", "/api/action", {"action": "rm_rf", "params": {}})[0], 400)

    def test_games_list_and_your_choices(self):
        """System lists what is on the card and why; marking a program changes the verdict and the pause"""
        self.smi.play(4, "C+G", r"D:\Made Up\madeup.exe", 900)
        self.smi.processes.append((5, "C+G", r"D:\Tools\renderer.exe", 400))
        self.app.runner.tick(force=True)
        self.app.runner.tick(force=True)   # seen being played twice in a row
        got = json.loads(self.req("GET", "/api/games")[2])
        self.assertEqual(got["seen_games"], ["madeup.exe"])
        rows = {r["name"]: r for r in got["programs"]}
        self.assertTrue(rows["madeup.exe"]["counts"])
        self.assertFalse(rows["renderer.exe"]["counts"])
        got = json.loads(self.req("POST", "/api/games", {"name": "madeup.exe", "counts": False})[2])
        self.assertFalse({r["name"]: r for r in got["programs"]}["madeup.exe"]["counts"])
        self.assertNotIn("game", self.app.runner.pause_reasons)
        got = json.loads(self.req("POST", "/api/games", {"name": "D:\\Tools\\renderer.exe", "counts": True})[2])
        self.assertEqual(got["my_games"], ["renderer.exe"])
        self.assertIn("game", self.app.runner.pause_reasons)
        got = json.loads(self.req("POST", "/api/games", {"name": "renderer.exe", "counts": None, "pause": "off"})[2])
        self.assertEqual((got["my_games"], got["pause"]), ([], "off"))
        self.assertEqual(self.req("POST", "/api/games", {"name": "rm -rf /;", "counts": True})[0], 400)

    def test_static_files_cannot_escape(self):
        """The page can't be tricked into serving files outside its folder"""
        self.assertEqual(self.req("GET", "/../data/vyru.db")[0], 404)
        self.assertEqual(self.req("GET", "/%2e%2e/app/core.py")[0], 404)

    def test_live_updates(self):
        """Live updates stream to the page over one open connection"""
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        c.request("GET", "/api/events", headers={"Host": f"127.0.0.1:{self.port}"})
        r = c.getresponse()
        self.assertEqual(r.getheader("Content-Type"), "text/event-stream")
        self.app.events.publish("test", {"n": 1})
        deadline = time.time() + 3
        buf = b""
        while b'"test"' not in buf and time.time() < deadline:
            buf += r.fp.readline()
        self.assertIn(b'"test"', buf)
        c.close()

    def test_video_item_actions(self):
        """A clip in the library can be carried on, smoothed, made again and put on a timeline"""
        from app.standins import sample_video
        from PIL import Image
        still = self.root / "made_up_still.png"
        Image.new("RGB", (64, 48), (40, 90, 160)).save(still)
        clip = self.root / "made_up.mp4"
        clip.write_bytes(sample_video())
        vid = self.app.library.add("result", "Made-up clip", files={"video": [str(clip)], "image": [str(still)]},
                                   recipe={"workflow": "minimax_i2v", "first_frame": str(still),
                                           "asked": {"image": str(still), "motion": "made-up kite"}})
        pic = self.app.library.add("result", "Made-up still", files={"image": [str(still)]})
        blocks = []
        for path, body in ((f"/api/library/{vid}/carry_on", {"motion": "the made-up kite lifts away"}),
                           (f"/api/library/{vid}/smooth", {}), (f"/api/library/{vid}/again", {}),
                           (f"/api/library/{pic}/animate", {"motion": "made-up lanterns sway"})):
            code, _, raw = self.req("POST", path, body)
            res = json.loads(raw)
            self.assertEqual(code, 200, res)
            steps = self.app.jobs.get(res["job"])["steps"]
            blocks.append(steps[0]["block"])
            if path.endswith("carry_on"):   # Gemma reads the box first; the people come from the video itself
                self.assertEqual(steps[0]["params"]["motion"], "the made-up kite lifts away")
                self.assertEqual(steps[0]["params"]["seconds"], 5.0)
                self.assertIsNone(steps[0]["params"]["start_at"])
        self.assertEqual(blocks, ["video.extend", "video.smooth", "video.animate", "video.animate"])
        self.assertEqual(self.req("POST", f"/api/library/{vid}/variations", {})[0], 409)
        self.assertEqual(self.req("POST", f"/api/library/{pic}/smooth", {})[0], 409)
        t = json.loads(self.req("POST", "/api/timelines", {"name": "Made-up", "shape": "landscape"})[2])
        code = self.req("POST", f"/api/timelines/{t['id']}/add", {"item": vid})[0]
        self.assertEqual(code, 200)
        self.assertEqual(self.req("GET", f"/api/library/{vid}/file/video/0", headers={"Range": "bytes=0-99"})[0], 206)


class PrivacyTests(unittest.TestCase):
    def test_logs_never_hold_story_text(self):
        """Logs keep codes and counts but never story text or prompts"""
        log = TechLog(None)
        story = "a made-up princess walks into the dark forest"
        e = log.write("job_failed", prompt=story, code="comfy_down", n=3)
        self.assertEqual(e["prompt"], f"<text:{len(story)}>")
        self.assertEqual(e["code"], "comfy_down")
        self.assertEqual(clean({"nested": ["two words"]}), {"nested": ["<text:9>"]})

    def test_deletes_only_inside_vyru(self):
        """Vyru recognises what is inside its own folder before deleting anything"""
        p = Paths("/tmp/vyru-root-x")
        self.assertTrue(p.inside("/tmp/vyru-root-x/cache/a.png"))
        self.assertFalse(p.inside("/tmp/elsewhere/a.png"))


class SettingsTests(unittest.TestCase):
    def test_defaults_and_validation(self):
        """Settings have safe defaults and refuse bad values with plain messages"""
        s = Settings(None)
        self.assertEqual((s["temp_pause_c"], s["temp_resume_c"], s["overnight_start"]), (85, 75, "01:00"))
        for key, value in (("temp_pause_c", 95), ("theme", "neon"), ("overnight_end", "7am"),
                           ("temp_resume_c", 90), ("internet_allowed", "yes")):
            with self.assertRaises(SettingsError):
                s.set(key, value)

    def test_saved_and_reloaded(self):
        """Settings are saved to the Vyru folder and come back after a restart"""
        import tempfile
        from pathlib import Path
        path = Path(tempfile.mkdtemp()) / "settings.json"
        Settings(path).set("question_level", "fewer")
        self.assertEqual(Settings(path)["question_level"], "fewer")


class DocsTests(AppTestCase):
    def test_generated_docs_match_the_code(self):
        """The lists of blocks, templates, settings and actions are rebuilt from the code"""
        gen = self.root / "docs" / "generated"
        for name in ("blocks.md", "templates.md", "settings.md", "actions.md"):
            self.assertTrue((gen / name).exists(), name)
        self.assertIn("Webtoon chapter", (gen / "templates.md").read_text())
        self.assertIn("temp_pause_c", (gen / "settings.md").read_text())

    def test_gemma_gets_only_relevant_sections(self):
        """Gemma is given only the few doc sections that match a question"""
        found = self.app.docs.relevant("how hot can the card get before pausing", k=2)
        self.assertLessEqual(len(found), 2)
        self.assertTrue(found)


if __name__ == "__main__":
    unittest.main()


class PageRulesTests(unittest.TestCase):
    def test_page_uses_no_inline_styles(self):
        """The page sets no inline style attributes (its own safety rules would block them); classes only"""
        import re
        js = "\n".join(f.read_text(encoding="utf-8") for f in sorted((REPO / "web" / "js").glob("*.js")))
        self.assertEqual(re.findall(r"\bstyle:\s*[\"']", js), [])
        self.assertNotIn('setAttribute("style"', js)


class LibraryDeleteTests(AppTestCase):
    def test_delete_many_undo_and_files_freed_after_a_week(self):
        """Select all and delete: locked items stay; Undo brings them back; a week later their files are freed"""
        import time as _t
        from unittest import mock
        made = []
        for k in range(3):
            f = self.app.paths.library / "results" / f"made-up-{k}.png"
            f.write_bytes(b"x" * 100)
            made.append((self.app.library.add("result", f"Made-up {k}", files={"image": [str(f)]}), f))
        self.app.library.lock(made[2][0])
        from app.server import route
        r = route(self.app, "POST", "/api/library/delete", {}, {"ids": [m[0] for m in made]})
        self.assertEqual((len(r["deleted"]), r["locked"]), (2, 1))
        self.assertIsNone(self.app.library.get(made[0][0]))
        route(self.app, "POST", "/api/library/restore", {}, {"ids": [made[0][0]]})
        self.assertIsNotNone(self.app.library.get(made[0][0]))
        self.assertTrue(made[1][1].exists())                       # files stay for Undo
        with mock.patch("time.time", return_value=_t.time() + 8 * 86400):
            freed = self.app.library.purge(self.app.paths.root)
        self.assertEqual(freed, {"items": 1, "files": 1})
        self.assertFalse(made[1][1].exists())
        self.assertTrue(made[0][1].exists() and made[2][1].exists())


class SimplerScreenTests(AppTestCase):
    """The simpler screens' actions: Use as reference, Upscale and Remove background on a picture, the chapter
    review (draw another version of one panel, letter the chapter) and opening only Vyru's own files"""
    ollama_responder = staticmethod(scripted_gemma)

    def test_use_as_reference_and_picture_actions(self):
        from app.server import route
        f = self.app.paths.library / "results" / "made-up-ref.png"
        f.write_bytes(b"x" * 100)
        ref = self.app.library.add("result", "Made-up reference", files={"image": [str(f)]})
        for verb, block in (("upscale", "edit.upscale"), ("cutout", "edit.remove_background")):
            r = route(self.app, "POST", f"/api/library/{ref}/{verb}", {}, {})
            step = self.app.jobs.get(r["job"])["steps"][0]
            self.assertEqual((step["block"], step["params"]["images"]), (block, [ref]))
        plan = route(self.app, "POST", "/api/guide/plan", {}, {"text": "a made-up fox in the snow", "template": "scene_from_description"})
        route(self.app, "POST", "/api/guide/answer", {}, {"plan": plan["id"], "key": "style", "you_choose": True})
        job = route(self.app, "POST", "/api/guide/approve", {}, {"plan": plan["id"], "reference": ref})
        draws = [s for s in self.app.jobs.get(job["job"])["steps"] if s["block"] == "image.draw"]
        self.assertTrue(draws and all(s["params"]["style_ref"] == ref for s in draws))

    def test_open_file_only_inside_vyru(self):
        """Opens only Vyru's own pages and pictures (and the self-check never opens a window on the desktop)"""
        from unittest import mock
        from app.server import ApiError, route
        outside = self.root.parent / "made-up-outside.html"
        outside.write_text("<p>made up</p>", encoding="utf-8")
        self.addCleanup(outside.unlink)
        page = self.app.paths.root / "made-up-reader.html"
        page.write_text("<p>made up</p>", encoding="utf-8")
        with mock.patch("app.server._show", return_value=True) as show:
            with self.assertRaises(ApiError):
                route(self.app, "POST", "/api/open-file", {}, {"path": str(outside)})
            self.assertTrue(route(self.app, "POST", "/api/open-file", {}, {"path": str(page)})["ok"])
        show.assert_called_once_with(page)
