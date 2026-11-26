"""The page in a real browser (headless Chrome, when this PC has it): every screen opens without a page error, the
main buttons answer, and nothing shows an error message. Made-up data only."""
from __future__ import annotations

import json
import os
import shutil
import threading
import unittest
from pathlib import Path

try:
    from playwright.sync_api import sync_playwright
except ImportError:   # the PC itself doesn't need a browser driver
    sync_playwright = None

from app.server import serve
from tests.helpers import AppTestCase, closed_port

CHROME = shutil.which("google-chrome") or shutil.which("chromium")
SHOTS = Path(os.environ.get("VYRU_SHOTS", "")) if os.environ.get("VYRU_SHOTS") else None


def plan_reply(body):
    """A stand-in Gemma: picks the picture template and fills the prompt from the words."""
    prompt = body.get("prompt", "")
    try:
        ask = json.loads(prompt)
    except ValueError:
        return json.dumps({"answer": "Made-up answer from the help pages.", "covered": True})
    if "templates" in ask:
        return json.dumps({"template": "scene_from_description"})
    if "needs" in ask:
        return json.dumps({"filled": {"prompt": {"value": ask.get("user", ""), "quote": ask.get("user", "")}}})
    if "question" in ask:
        return json.dumps({"answer": "Mark the spot on the picture and say what it should become.", "covered": True})
    return "{}"


@unittest.skipUnless(sync_playwright and CHROME, "needs Playwright and Chrome (the build machine has them)")
class PageSmoke(AppTestCase):
    ollama_responder = staticmethod(plan_reply)

    def setUp(self):
        super().setUp()
        from PIL import Image
        lib = self.app.library
        pid = self.app.create_project("Made-up harbour")
        f = self.root / "made" / "pier.png"
        f.parent.mkdir(parents=True, exist_ok=True)
        Image.new("RGB", (64, 64), (90, 120, 160)).save(f)
        self.pic = lib.add("result", "Made-up pier", files={"image": [str(f)]}, project_id=pid,
                           recipe={"asked": {"prompt": "a made-up pier at dusk"}})
        lib.add("result", "Made-up pier, again", files={"image": [str(f)]}, project_id=pid, stack_of=self.pic)
        lib.add("material", "Made-up oak", files={"image": [str(f)]}, builtin=True, tags=["material", "starter"])
        lib.add("character", "Made-up Mira", files={"sheet": [str(f)]}, data={"state": "ready", "card": {"look": "short silver hair"}})
        self.pid = pid
        import copy
        from app import layout3d as L
        spec = L.build_spec(copy.deepcopy(L.EXAMPLES[0]["answer"]), {"width": 120, "depth": 90, "height": 100})
        self.design = lib.add("place", "Made-up mug", data={"spec": spec, "history": [], "what": "a mug", "fixed": "The handle now touches the cup."},
                              files={"image": [str(f)]}, tags=["design", "3d"], project_id=pid)
        self.httpd = serve(self.app, port=closed_port())
        self.url = f"http://127.0.0.1:{self.httpd.server_address[1]}/"

    def tearDown(self):
        self.httpd.shutdown()
        self.httpd.server_close()
        super().tearDown()

    def test_every_screen_opens_without_errors(self):
        errors = []
        with sync_playwright() as pw:
            browser = pw.chromium.launch(executable_path=CHROME, args=["--no-sandbox"])
            page = browser.new_page(viewport={"width": 1400, "height": 900})
            page.on("pageerror", lambda e: errors.append(f"page error: {e}"))
            page.on("console", lambda m: errors.append(f"console: {m.text}") if m.type == "error" and "404" not in m.text else None)
            page.goto(self.url)
            page.wait_for_selector("#cmd")
            screens = ["home", "projects", "books", "videos", "design3d", "library", "settings", "help", "jobs", "starts", "bin",
                       "search"]
            for s in screens:
                page.evaluate(f"show('{s}')")
                page.wait_for_timeout(500)
                if SHOTS:
                    SHOTS.mkdir(parents=True, exist_ok=True)
                    page.screenshot(path=str(SHOTS / f"{s}.png"), full_page=True)
                toast = page.query_selector(".toast.err:not(.hidden)")
                if toast:
                    errors.append(f"{s}: error message shown: {toast.inner_text()}")
            # a project, a thing's page, a plan on Home
            page.evaluate(f"show('project', '{self.pid}')")
            page.wait_for_timeout(500)
            self.assertIn("Made-up pier", page.inner_text("#content"))
            self.assertIn("2 versions", page.inner_text("#content"))
            page.evaluate(f"show('item', '{self.pic}')")
            page.wait_for_timeout(600)
            self.assertIn("Say what to change", page.inner_html("#content"))
            if SHOTS:
                page.screenshot(path=str(SHOTS / "item.png"), full_page=True)
            # a video in progress: player, Save video, the + line, a clip's strip under the player
            vid = page.evaluate(f"api('videos', {{name: 'Made-up harbour film', project: '{self.pid}', add: ['{self.pic}', '{self.pic}']}}).then((v) => v.id)")
            page.evaluate(f"state.project = '{self.pid}'; show('videos', {{id: '{vid}'}})")
            page.wait_for_selector(".clip.video", timeout=5000)
            page.wait_for_selector(".clipspanel .cliplist", timeout=5000)
            text = page.inner_text("#content")
            for words in ("Save video", "+ Voice", "+ Music", "+ Sound", "+ Text", "Clips", "Speech text", "Watch the exact version"):
                self.assertIn(words, text)
            self.assertTrue(page.query_selector("button[aria-label=Play]"))
            self.assertIn("Made-up harbour film", page.inner_text("#crumbs"))   # where you are, with the video's name
            page.click(".clip.video >> nth=0")
            page.wait_for_selector(".clipstrip:not(.hidden)")
            self.assertIn("Fade in and out:", page.inner_text(".clipstrip"))
            self.assertIn("Move the camera", page.inner_text(".clipstrip"))
            if SHOTS:
                page.screenshot(path=str(SHOTS / "video-editor.png"), full_page=True)
            # a design: the 3D view, the size line, the three buttons, a part's exact numbers
            page.evaluate(f"state.project = '{self.pid}'; show('design3d', {{id: '{self.design}'}})")
            page.wait_for_selector(".v3dwrap", timeout=5000)
            text = page.inner_text("#content")
            for words in ("12 × 9 × 10 cm overall", "Turn it around", "Change it", "Export", "Gemma fixed"):
                self.assertIn(words, text)
            if page.query_selector("canvas.v3d"):
                page.mouse.move(*(lambda b: (b["x"] + b["width"] / 2, b["y"] + b["height"] / 2))(page.query_selector("canvas.v3d").bounding_box()))
                page.wait_for_timeout(300)
            if SHOTS:
                page.screenshot(path=str(SHOTS / "design.png"), full_page=True)
            page.click("text=Export")
            page.wait_for_selector("text=For 3D printing (STL)")
            if SHOTS:
                page.screenshot(path=str(SHOTS / "design-export.png"))
            page.keyboard.press("Escape")
            page.evaluate("show('home')")
            page.wait_for_selector("#cmd")
            page.fill("#cmd", "a made-up lighthouse at dusk")
            page.keyboard.press("Enter")
            page.wait_for_selector(".plan", timeout=8000)
            if SHOTS:
                page.screenshot(path=str(SHOTS / "home-plan.png"), full_page=True)
            self.assertIn("Start", page.inner_text("#plan-home"))
            page.fill("#cmd", "How do I fix part of a picture?")
            page.keyboard.press("Enter")
            page.wait_for_timeout(1200)
            self.assertIn("Mark the spot", page.inner_text("#plan-home"))
            browser.close()
        self.assertEqual(errors, [], "\n".join(errors))


if __name__ == "__main__":
    unittest.main()
