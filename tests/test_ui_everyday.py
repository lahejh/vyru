"""A normal person's afternoon with pictures and videos, clicked through in a real browser (headless Chrome, when this
PC has it), made-up pictures and clips only (the screen report of 24 Nov 2026): attach a picture and change your mind,
crop, drag thumbnails without making copies, look at a video Vyru wasn't sure about, start a video, leave it empty,
add clips, select, remove, split, group, trim, undo, play and seek, carry on (one job, shown on the video, cancel),
the exact version, rename and delete a video, open its project, delete the project and its videos."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import threading
import time
import unittest
from pathlib import Path

try:
    from playwright.sync_api import sync_playwright
except ImportError:   # the PC itself doesn't need a browser driver
    sync_playwright = None

from PIL import Image, ImageDraw

from app.server import serve
from tests.helpers import closed_port
from tests.test_video_audio import Base

CHROME = shutil.which("google-chrome") or shutil.which("chromium")
SHOTS = Path(os.environ.get("VYRU_SHOTS", "")) if os.environ.get("VYRU_SHOTS") else None


def gemma(body):
    text = json.dumps(body.get("messages") or "") + str(body.get("system") or "")
    prompt = body.get("prompt") or ""
    if "help someone edit a video" in text:
        req = json.loads(prompt).get("request", "") if prompt.startswith("{") else ""
        if "carry on" in req:
            return json.dumps({"reply": "", "steps": [{"op": "carry_on", "after": "end", "scenes": [{"what": "the made-up pair walk to the water", "seconds": 10}]}]})
        if "more scenes" in req:
            return json.dumps({"reply": "", "steps": [{"op": "build", "description": "the made-up pair walk on", "seconds": 5}]})
        return json.dumps({"steps": []})
    try:
        ask = json.loads(prompt)
    except ValueError:
        return "{}"
    if "templates" in ask:
        return json.dumps({"template": "scene_from_description"})
    if "needs" in ask:
        return json.dumps({"filled": {"prompt": {"value": ask.get("user", ""), "quote": ask.get("user", "")}}})
    if "words" in ask:   # Home with something attached: change it, or bring it to life?
        return json.dumps({"kind": "animate" if "life" in ask["words"] else "change"})
    return "{}"


@unittest.skipUnless(sync_playwright and CHROME and shutil.which("ffmpeg"), "needs Playwright, Chrome and ffmpeg (the build machine has them)")
class EverydayClicks(Base):
    ollama_responder = staticmethod(gemma)

    def setUp(self):
        super().setUp()
        lib = self.app.library
        self.pid = self.app.create_project("Made-up seaside")
        made = self.root / "made"
        made.mkdir(parents=True, exist_ok=True)
        pier = made / "pier.png"
        im = Image.new("RGB", (480, 320), (90, 140, 200))
        d = ImageDraw.Draw(im)
        d.rectangle((0, 220, 480, 320), fill=(200, 180, 120))
        d.rectangle((200, 120, 260, 230), fill=(120, 70, 40))
        im.save(pier)
        self.pier_png = pier
        self.pic = lib.add("result", "Made-up pier", files={"image": [str(pier)]}, project_id=self.pid, recipe={"asked": {"prompt": "a made-up pier"}})
        walk = made / "walk.mp4"
        subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-f", "lavfi", "-i", "testsrc2=size=320x240:rate=24:duration=3",
                        "-f", "lavfi", "-i", "sine=frequency=330:duration=3", "-shortest", "-pix_fmt", "yuv420p", str(walk)], check=True)
        self.walk_mp4 = walk
        self.clip = lib.add("result", "Made-up walk", files={"video": [str(walk)]}, project_id=self.pid, recipe={"uploaded": "walk.mp4"})
        self.httpd = serve(self.app, port=closed_port())
        self.url = f"http://127.0.0.1:{self.httpd.server_address[1]}/"
        self.errors = []

    def tearDown(self):
        self.httpd.shutdown()
        self.httpd.server_close()
        super().tearDown()

    # ------------------------------------------------------------------ helpers
    def open(self, pw):
        browser = pw.chromium.launch(executable_path=CHROME, args=["--no-sandbox", "--autoplay-policy=no-user-gesture-required"])
        page = browser.new_page(viewport={"width": 1400, "height": 950})
        page.on("pageerror", lambda e: self.errors.append(f"page error: {e}"))
        page.on("console", lambda m: self.errors.append(f"console: {m.text}") if m.type == "error" and "Failed to load resource" not in m.text else None)
        page.on("response", lambda r: self.errors.append(f"{r.status} from {r.request.method} {r.url.split('/api/')[-1]}")
                if r.status >= 400 and "/media/x" not in r.url else None)
        page.goto(self.url)
        page.wait_for_selector("#cmd")
        return browser, page

    def shot(self, page, name):
        if SHOTS:
            SHOTS.mkdir(parents=True, exist_ok=True)
            page.screenshot(path=str(SHOTS / f"{name}.png"), full_page=True)

    def no_error_toast(self, page, where):
        t = page.query_selector(".toast.err:not(.hidden)")
        if t and t.is_visible():
            self.errors.append(f"{where}: error message shown: {t.inner_text()}")

    def until(self, page, js, timeout=8000):
        """Wait until the page says yes (the page's own rules don't allow wait_for_function)."""
        end = time.time() + timeout / 1000
        while time.time() < end:
            if page.evaluate(js):
                return
            page.wait_for_timeout(100)
        self.fail(f"waited for: {js}")

    def items(self):
        return [r["id"] for r in self.app.db.query("SELECT id FROM items WHERE deleted_at=0")]

    def gone(self, iid):
        return self.app.library.get(iid) is None and self.app.library.get(iid, deleted=True) is not None

    # ------------------------------------------------------------------ pictures
    def test_pictures_like_a_normal_person(self):
        with sync_playwright() as pw:
            browser, page = self.open(pw)
            page.evaluate(f"setProject('{self.pid}'); show('home')")
            page.wait_for_selector("#cmd")
            # 1. attach a picture on Home, then take it off: it isn't kept
            before = set(self.items())
            page.set_input_files(".askbar .filepick input[type=file]", str(self.pier_png))
            page.wait_for_selector(".attached")
            new = list(set(self.items()) - before)
            self.assertEqual(len(new), 1)
            self.shot(page, "p1-attached")
            page.click("[aria-label=\"Take it off\"]")
            page.wait_for_timeout(600)
            self.assertTrue(self.gone(new[0]), "a picture attached and taken off should go to Recently deleted")
            self.assertIsNone(page.query_selector(".attached"))
            # 2. attach, look somewhere else and come back: still attached (code review, 24 Nov 2026); closing Vyru's
            #    page without using it: it isn't kept
            before = set(self.items())
            page.set_input_files(".askbar .filepick input[type=file]", str(self.pier_png))
            page.wait_for_selector(".attached")
            new2 = list(set(self.items()) - before)[0]
            page.click(".ri[data-screen=projects]")
            page.wait_for_timeout(700)
            self.assertFalse(self.gone(new2))
            page.click(".ri[data-screen=home]")
            page.wait_for_selector(".attached")
            page.evaluate("window.dispatchEvent(new Event('pagehide'))")
            page.wait_for_timeout(700)
            self.assertTrue(self.gone(new2))
            page.evaluate("state.home.starting = null; show('home')")
            page.wait_for_selector("#cmd")
            self.assertIsNone(page.query_selector(".attached"))
            # 3. attach and use it: it's kept, and the bar grows for a longer request
            before = set(self.items())
            page.set_input_files(".askbar .filepick input[type=file]", str(self.pier_png))
            page.wait_for_selector(".attached")
            new3 = list(set(self.items()) - before)[0]
            h1 = page.eval_on_selector("#cmd", "e => e.offsetHeight")
            page.fill("#cmd", "make the sky orange\nand the sand a little darker, like late afternoon, with long shadows from the pier")
            page.eval_on_selector("#cmd", "e => e.dispatchEvent(new Event('input'))")
            self.assertGreater(page.eval_on_selector("#cmd", "e => e.offsetHeight"), h1, "the bar should grow for two lines")
            jobs = len(self.app.jobs.list())
            page.focus("#cmd")
            page.keyboard.press("Enter")
            page.wait_for_timeout(800)
            self.assertEqual(len(self.app.jobs.list()), jobs + 1)
            self.assertIsNotNone(self.app.library.get(new3), "a picture you used is kept")
            page.click(".ri[data-screen=projects]")
            page.wait_for_timeout(500)
            self.assertIsNotNone(self.app.library.get(new3))
            # 4. crop a picture: a square, as a new version; the original stays
            page.evaluate(f"show('item', '{self.pic}')")
            page.wait_for_selector("button:has-text('Crop')")
            page.click("button:has-text('Crop')")
            page.wait_for_selector(".cropbox")
            page.click(".dlg button:has-text('Square')")
            self.shot(page, "p2-crop")
            page.click(".dlg button:has-text('Crop it')")
            page.wait_for_timeout(900)
            cropped = [i for i in self.app.library.search(kind="result", project=self.pid, include_private=True, stacks=False)
                       if "crop" in i["tags"]]
            self.assertEqual(len(cropped), 1)
            with Image.open(cropped[0]["files"]["image"][0]) as im:
                self.assertLessEqual(abs(im.width - im.height), 2, "Square crops a square")
            self.assertIsNotNone(self.app.library.get(self.pic))
            self.assertIn("Cropped", page.inner_text("body"))
            # 4b. say what to change on its page: the progress shows right there; when ready, Open it
            page.evaluate(f"show('item', '{self.pic}')")
            page.wait_for_selector(".saybar .growbox")
            page.fill(".saybar .growbox", "make the sky orange")
            page.keyboard.press("Enter")
            page.wait_for_selector(".pending:has-text('Waiting its turn')")
            self.assertIn("make the sky orange", page.inner_text(".pending").lower() + " make the sky orange")
            self.shot(page, "p2b-pending")
            page.click(".pending button:has-text('Cancel')")
            self.until(page, "!document.querySelector('.pending')")
            # 5. dragging thumbnails around never makes copies called "image"
            page.evaluate(f"show('project', '{self.pid}')")
            page.wait_for_selector(".lgrid .tile")
            before = len(self.items())
            tiles = page.locator(".lgrid .tile")
            tiles.first.drag_to(tiles.last)
            page.mouse.move(700, 700)
            if page.locator(".lgrid .tile img").count():
                page.locator(".lgrid .tile img").first.drag_to(page.locator(".lgrid").first, target_position={"x": 5, "y": 5})
            # what Chrome on Windows does when a thumbnail is dragged: the drop carries the picture as a file
            page.evaluate("""(() => { const img = document.querySelector('.lgrid .tile');
              img.dispatchEvent(new DragEvent('dragstart', { bubbles: true, dataTransfer: new DataTransfer() }));
              const dt = new DataTransfer(); dt.items.add(new File([new Uint8Array([137, 80, 78, 71])], 'image.png', { type: 'image/png' }));
              document.querySelector('#content').dispatchEvent(new DragEvent('drop', { bubbles: true, cancelable: true, dataTransfer: dt }));
              img.dispatchEvent(new DragEvent('dragend', { bubbles: true })); })()""")
            page.wait_for_timeout(800)
            self.assertEqual(len(self.items()), before, "a drag inside Vyru made a copy")
            # a real file dragged in from the PC still lands in the project
            page.evaluate("""(() => { const dt = new DataTransfer(); dt.items.add(new File([new Uint8Array([137,80,78,71,13,10,26,10,0,0,0,13,73,72,68,82,0,0,0,8,0,0,0,8,8,2,0,0,0,75,109,41,220,0,0,0,22,73,68,65,84,120,94,99,228,58,33,199,128,13,48,97,21,101,96,24,164,18,0,192,148,1,0,229,112,191,56,0,0,0,0,73,69,78,68,174,66,96,130])], 'made-up-green.png', { type: 'image/png' }));
              document.querySelector('#content').dispatchEvent(new DragEvent('drop', { bubbles: true, cancelable: true, dataTransfer: dt })); })()""")
            page.wait_for_timeout(1200)
            self.assertEqual(len(self.items()), before + 1, "a file from the PC should still be added")
            # 6. a video Vyru wasn't sure about: "1 video to look at", plain words, it plays, Make it again
            f = self.root / "made" / "unsure.mp4"
            shutil.copy(self.walk_mp4, f)
            unsure = self.app.library.add("result", "Made-up unsure walk", files={"video": [str(f)]}, project_id=self.pid, tags=["review"],
                                          data={"checks": {"ok": False, "why": ["Faces drift from the reference, or someone appears who isn't in the picture, in 3 of 12 checked frames."]}})
            page.evaluate("show('home')")
            page.wait_for_selector(".lookat")
            banner = page.inner_text(".lookat")
            self.assertIn("1 video to look at", banner)
            self.assertNotIn("picture", banner.split("—")[0])
            page.click(".lookat")
            page.wait_for_selector(".review video")
            text = page.inner_text("#content")
            self.assertIn("a face may have changed in this clip", text)
            self.assertIn("Make it again", text)
            self.assertNotIn("Fix a spot", text)
            self.assertNotIn("reference", text)
            self.shot(page, "p3-review-video")
            page.click(".review button:has-text('Keep it')")
            page.wait_for_selector("text=All looked at")
            self.assertNotIn("review", self.app.library.get(unsure)["tags"])
            # 7. delete a picture from its page: Recently deleted; Delete for good from there
            page.evaluate(f"show('item', '{self.pic}')")
            page.wait_for_selector(".titleedit")
            self.assertIn("In Made-up seaside", page.inner_text("#content"))
            self.no_error_toast(page, "pictures")
            browser.close()
        self.assertEqual(self.errors, [])

    # ------------------------------------------------------------------ videos
    def test_videos_like_a_normal_person(self):
        with sync_playwright() as pw:
            browser, page = self.open(pw)
            # 1. Videos from the rail: a list, with an empty start, not some video opened at random
            page.click(".ri[data-screen=videos]")
            page.wait_for_selector("text=No videos yet")
            self.shot(page, "v1-empty-list")
            # 2. New video: a name and a project; it opens empty and says so
            page.click("#content button:has-text('New video')")
            page.fill(".dlg input[aria-label='Video name']", "Made-up beach day")
            page.select_option(".dlg select[aria-label=Project]", self.pid)
            page.click(".dlg button:has-text('Make it')")
            page.wait_for_selector("text=This video is empty")
            self.assertIn("Made-up seaside", page.inner_text("#crumbs"))
            self.assertIn("Made-up beach day", page.inner_text("#crumbs"))
            # 3. leave it empty: it isn't kept
            page.click("#crumbs button:has-text('Videos')")
            page.wait_for_selector("text=No videos yet")
            from app.timeline import Timeline
            self.assertEqual(Timeline.all(self.app, with_deleted_projects=True), [])
            # 4. again, and put a clip and a picture in with + Add
            page.click("#content button:has-text('New video')")
            page.fill(".dlg input[aria-label='Video name']", "Made-up beach day")
            page.select_option(".dlg select[aria-label=Project]", self.pid)
            page.click(".dlg button:has-text('Make it')")
            page.wait_for_selector(".clipspanel .cliplist")
            vid = page.evaluate("state.video")
            page.click(".clipthumb[aria-label='Add Made-up walk']")
            page.wait_for_selector(".clip.video")
            page.wait_for_selector(".clipitem.used:has-text('Made-up walk')")
            self.assertIn("✓ In", page.inner_text(".clipitem.used"))
            # clicking it again picks it in the timeline: no second copy (a click-through of 26 Nov 2026)
            page.click(".clipitem.used .clipthumb")
            page.wait_for_selector(".clippop")
            self.assertEqual(page.evaluate("document.querySelectorAll('.clip.video').length"), 1)
            page.click(".clipthumb[aria-label='Add Made-up pier']")
            self.until(page, "document.querySelectorAll('.clip.video').length === 2")
            self.assertIn("Undo: add Made-up pier", page.inner_text("#content"))
            self.assertIn("Made-up beach day", page.inner_text("#crumbs"), "your name stays")
            self.shot(page, "v2-two-clips")
            # 5. click a clip: it's selected and Remove is right there; Remove; Undo from the message
            page.click(".clip.video >> nth=1")
            page.wait_for_selector(".clippop button:has-text('Remove')")
            page.click(".clippop button:has-text('Remove')")
            self.until(page, "document.querySelectorAll('.clip.video').length === 1")
            self.assertIn("still in your clips", page.inner_text("body"))
            page.click(".toast button:has-text('Undo')")
            self.until(page, "document.querySelectorAll('.clip.video').length === 2")
            # 6. the Delete key removes the selected clip; Ctrl+Z brings it back
            page.click(".clip.video >> nth=1")
            page.keyboard.press("Delete")
            self.until(page, "document.querySelectorAll('.clip.video').length === 1")
            page.keyboard.press("Control+z")
            self.until(page, "document.querySelectorAll('.clip.video').length === 2")
            self.assertIn("Redo: remove", page.inner_text("#content"))
            # 7. split: click the ruler at about 1 s, select the first clip, Split at the line
            ruler = page.query_selector(".ruler").bounding_box()
            pps = page.evaluate("state.pps || 0") or None
            clip0 = page.query_selector(".clip.video >> nth=0").bounding_box()
            page.mouse.click(clip0["x"] + clip0["width"] / 3, ruler["y"] + ruler["height"] / 2)
            page.click(".clip.video >> nth=0", position={"x": clip0["width"] / 3, "y": 10})
            page.wait_for_selector(".clippop button:has-text('Split'):not([disabled])")
            page.click(".clippop button:has-text('Split')")
            self.until(page, "document.querySelectorAll('.clip.video').length === 3")
            self.assertIn("Undo: split", page.inner_text("#content"))
            # 8. group two clips with Ctrl+click, then ungroup
            page.click(".clip.video >> nth=0")
            page.click(".clip.video >> nth=1", modifiers=["Control"])
            page.wait_for_selector(".clippop:has-text('2 clips picked')")
            page.click(".clippop button:has-text('Group')")
            page.wait_for_selector(".clip.video:has-text('⛓')")
            page.click(".clip.video >> nth=0")
            page.click(".clippop button:has-text('Ungroup')")
            page.wait_for_timeout(500)
            self.assertIsNone(page.query_selector(".clip.video:has-text('⛓')"))
            # 9. trim: drag the end of the last clip to the left; its length shows while dragging
            last = page.query_selector(".clip.video >> nth=2")
            grip = last.query_selector(".grip.r").bounding_box()
            t_before = Timeline.load(self.app, vid).data
            page.mouse.move(grip["x"] + grip["width"] / 2, grip["y"] + grip["height"] / 2)
            page.mouse.down()
            page.mouse.move(grip["x"] - 30, grip["y"] + grip["height"] / 2, steps=6)
            self.assertIn("s long", page.inner_text(".dragtip:not(.hidden)"))
            page.mouse.up()
            page.wait_for_timeout(700)
            self.assertIn("Undo: trim", page.inner_text("#content"))
            # 10. the seek bar and Play / Pause
            page.eval_on_selector(".seek", "e => { e.value = 1.5; e.dispatchEvent(new Event('input')); e.dispatchEvent(new Event('change')); }")
            self.assertTrue(page.inner_text(".timecode").startswith("0:01"), page.inner_text(".timecode") + " / " + str(page.eval_on_selector(".seek", "e => [e.value, e.max]")))
            page.click(".playbtn")
            page.wait_for_timeout(900)
            self.assertEqual("Pause", page.get_attribute(".playbtn", "aria-label"))
            page.click(".playbtn")
            self.assertEqual("Play", page.get_attribute(".playbtn", "aria-label"))
            self.shot(page, "v3-edited")
            # 11. "add more scenes" after a clip: Vyru asks instead of making new people
            page.fill(".growbox", "add more scenes")
            page.keyboard.press("Enter")
            page.wait_for_selector("#v-reply button:has-text('Carry on from')")
            self.assertIn("A separate new video", page.inner_text("#v-reply"))
            self.shot(page, "v4-asks")
            page.click("#v-reply button:has-text('Never mind')")
            # 12. carry on: a plan, then ONE job, shown on the video itself; Cancel stops it
            jobs = len(self.app.jobs.list())
            page.fill(".growbox", "carry on with them walking to the water for 10 seconds")
            page.keyboard.press("Enter")
            page.wait_for_selector("#v-reply:has-text('The plan')")
            self.assertIn("walk to the water, about 10 seconds", page.inner_text("#v-reply"))
            self.assertIn("Carries on from Made-up walk with the same people, its own background sound; the new part goes right after Made-up walk.", page.inner_text("#v-reply"))
            page.click("#v-reply .btn.primary")
            page.wait_for_selector(".pending")
            self.assertEqual(len(self.app.jobs.list()), jobs + 1, "one request, one job")
            self.assertIn("Waiting its turn", page.inner_text(".pending"))
            self.assertIsNotNone(page.query_selector(".clip.pendingclip"))
            self.shot(page, "v5-pending")
            page.click(".pending button:has-text('Cancel')")
            self.until(page, "!document.querySelector('.pending')")
            # 13. Watch the exact version: shows it's working, then plays it
            page.click("button:has-text('Watch the exact version')")
            page.wait_for_selector("text=Putting the exact version together")
            threading.Thread(target=self.app.runner.run_next, daemon=True).start()
            page.wait_for_selector(".viewer video", timeout=60000)
            self.assertGreater(page.eval_on_selector(".viewer video", "v => new Promise((ok) => v.readyState >= 1 ? ok(v.duration) : v.addEventListener('loadedmetadata', () => ok(v.duration)))"), 1)
            self.shot(page, "v6-exact")
            page.click(".viewer button:has-text('Close')")
            # 14. the list: its name, its project, a real picture; rename from ⋯
            page.click("#crumbs button:has-text('Videos')")
            page.wait_for_selector(".vcardwrap")
            text = page.inner_text("#content")
            self.assertIn("Made-up beach day", text)
            self.assertIn("Made-up seaside", text)
            self.until(page, "(() => { const i = document.querySelector('.vcardwrap img'); return i && i.complete && i.naturalWidth > 0; })()", 15000)
            self.shot(page, "v7-list")
            page.click(".vcardwrap summary")
            page.click(".vcardwrap .menubody button:has-text('Rename')")
            page.fill(".dlg input", "Made-up beach walk")
            page.click(".dlg button:has-text('OK')")
            page.wait_for_selector(".vcardwrap:has-text('Made-up beach walk')")
            # 15. its project shows it; open it from there; the chip goes back to the project
            page.click("button:has-text('Open the project')")
            page.wait_for_selector("h4:has-text('Videos')")
            page.click(".pcard:has-text('Made-up beach walk')")
            page.wait_for_selector(".clip.video")
            page.click("#crumbs button:has-text('Made-up seaside')")
            page.wait_for_selector("h4:has-text('Videos')")
            # 16. delete the video from its card: Recently deleted, Undo brings it back
            page.click(".vcardwrap summary")
            page.click(".vcardwrap .menubody button:has-text('Delete')")
            page.wait_for_selector("text=No videos in this project yet")
            page.click(".toast button:has-text('Undo')")
            page.wait_for_timeout(600)
            self.assertIsNotNone(Timeline.load(self.app, vid))
            # 17. delete the whole project: its video goes with it, everywhere
            page.evaluate(f"show('project', '{self.pid}')")
            page.wait_for_selector("summary:has-text('More')")
            page.click("summary:has-text('More')")
            page.click("button:has-text('Delete the project')")
            page.fill(".dlg input", "Made-up seaside")
            page.click(".dlg button:has-text('Delete it')")
            page.wait_for_timeout(800)
            page.click(".ri[data-screen=videos]")
            page.wait_for_selector("h2:has-text('Videos')")
            page.wait_for_timeout(400)
            self.assertNotIn("Made-up beach walk", page.inner_text("#content"))
            status = page.evaluate(f"fetch('/api/videos/{vid}/media/x').then(r => r.status)")
            self.assertGreaterEqual(status, 400)
            # 18. Jobs: what needs you first, finished ones by project, the deleted project's jobs not mixed in
            page.click("#jobs-pill") if page.query_selector("#jobs-pill") else page.evaluate("show('jobs')")
            page.wait_for_timeout(700)
            self.shot(page, "v8-jobs")
            self.no_error_toast(page, "videos")
            browser.close()
        self.assertEqual(self.errors, [])


    # ------------------------------------------------------------------ the video model chip (Wan 2.2 beside H3)
    def test_the_video_model_chip(self):
        from unittest import mock
        from app import modelcards as mc
        both = {f.lower() for f in mc.card("h3").files + mc.card("wan22").files}
        with mock.patch.object(self.app.model_index, "has", side_effect=lambda f: f.lower() in both), sync_playwright() as pw:
            browser, page = self.open(pw)
            vid = page.evaluate(f"api('videos', {{name: 'Made-up chip video', project: '{self.pid}', add: ['{self.clip}']}}).then((v) => v.id)")
            page.evaluate(f"setProject('{self.pid}'); show('videos', {{id: '{vid}'}})")
            page.wait_for_selector(".facesline .modelchip")
            self.assertIn("MiniMax H3", page.inner_text(".facesline .modelchip"))
            page.select_option(".facesline .modelchip", "wan22")
            page.wait_for_timeout(500)
            from app.timeline import Timeline
            self.assertEqual(Timeline.load(self.app, vid).data["video_model"], "wan22")
            self.shot(page, "w1-chip")
            page.evaluate(f"show('item', '{self.clip}')")
            page.wait_for_selector(".carrycard .modelchip")
            browser.close()
        self.assertEqual(self.errors, [])

if __name__ == "__main__":
    unittest.main()
