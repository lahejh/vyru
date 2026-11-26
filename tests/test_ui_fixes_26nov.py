"""The five problems of 26 Nov 2026, clicked through in a real browser like the user did (headless Chrome, when this PC
has it). Made-up characters, books and jobs only: delete a character and go back to Home; a failed job with Retry on
Home; the chapters box at the end of the plan; the webtoon page with the usual look and the characters' sheets."""
from __future__ import annotations

import os
import shutil
import time
import unittest
from pathlib import Path

try:
    from playwright.sync_api import sync_playwright
except ImportError:   # the PC itself doesn't need a browser driver
    sync_playwright = None

from PIL import Image

from app.server import route, serve
from tests.helpers import AppTestCase, closed_port
from tests.test_fixes_26nov import book_gemma

CHROME = shutil.which("google-chrome") or shutil.which("chromium")
SHOTS = Path(os.environ.get("VYRU_SHOTS", "")) if os.environ.get("VYRU_SHOTS") else None


def post(app, path, body=None):
    return route(app, "POST", "/api/" + path, {}, body or {})


@unittest.skipUnless(sync_playwright and CHROME, "needs Playwright and Chrome (the build machine has them)")
class FixesClicked(AppTestCase):
    ollama_responder = staticmethod(book_gemma)

    def setUp(self):
        super().setUp()
        self.httpd = serve(self.app, port=closed_port())
        self.url = f"http://127.0.0.1:{self.httpd.server_address[1]}/"
        self.errors = []

    def tearDown(self):
        self.httpd.shutdown()
        self.httpd.server_close()
        super().tearDown()

    def open(self, pw):
        browser = pw.chromium.launch(executable_path=CHROME, args=["--no-sandbox"])
        page = browser.new_page(viewport={"width": 1400, "height": 950})
        page.on("pageerror", lambda e: self.errors.append(f"page error: {e}"))
        page.goto(self.url)
        page.wait_for_selector("#cmd")
        return browser, page

    def shot(self, page, name):
        if SHOTS:
            SHOTS.mkdir(parents=True, exist_ok=True)
            page.screenshot(path=str(SHOTS / f"{name}.png"), full_page=True)

    def until(self, page, js, timeout=8000):
        end = time.time() + timeout / 1000
        while time.time() < end:
            if page.evaluate(js):
                return
            page.wait_for_timeout(100)
        self.fail(f"waited for: {js}")

    def character(self, name):
        f = self.root / f"{name}.png"
        Image.new("RGB", (64, 64), (200, 120, 90)).save(f)
        cid = self.app.library.add("character", name, data={"card": {"name": name}, "state": "ready"})
        self.app.library.set_files(cid, "sheet", [str(f)])
        self.app.library.set_files(cid, "image", [str(f)])
        return cid

    def test_a_deleted_character_leaves_home_at_once(self):
        self.character("Made-up Tavi")
        self.character("Made-up Rook")
        with sync_playwright() as pw:
            browser, page = self.open(pw)
            page.wait_for_selector(".facesrow .facebtn")
            self.assertIn("Made-up Tavi", page.inner_text(".facesrow"))
            page.click(".facebtn:has-text('Made-up Tavi')")
            page.click("button:has-text('Delete')")
            page.wait_for_timeout(400)
            page.click(".ri[data-screen=home]")
            page.wait_for_selector(".facesrow .facebtn")
            self.shot(page, "fix1-home-after-delete")
            self.assertNotIn("Made-up Tavi", page.inner_text(".facesrow"))
            self.assertIn("Made-up Rook", page.inner_text(".facesrow"))
            browser.close()
        self.assertEqual(self.errors, [])

    def test_a_failed_job_stays_on_home_with_retry(self):
        jid = self.app.jobs.create("Video from a description", [{"name": "Video", "block": "video.long", "params": {}}],
                                   "heavy", start_now=False)
        self.app.jobs.set(jid, state="failed", error_code="bad_json", error_plain="Gemma's answer got cut off, twice.")
        with sync_playwright() as pw:
            browser, page = self.open(pw)
            page.wait_for_selector(".bigtile.failed")
            self.shot(page, "fix2-failed-tile")
            page.click(".bigtile.failed button:has-text('Retry')")
            self.until(page, "true", 300)
            end = time.time() + 5
            while time.time() < end and self.app.jobs.get(jid)["state"] == "failed":
                time.sleep(0.1)
            self.assertNotEqual(self.app.jobs.get(jid)["state"], "failed", "Retry started it again")
            browser.close()
        self.assertEqual(self.errors, [])

    def book(self, written, planned=10):
        pid = post(self.app, "books", {"title": "Made-up Lantern", "about": "A made-up lantern keeper."})["id"]
        store = self.app.story(pid)

        def fn(m):
            m["outline"]["beats"] = {str(k): f"Made-up beat {k}" for k in range(1, planned + 1)}
            return m
        store.update_memory(fn)
        store.update_story({"plan": {"made": time.time(), "pov": "third person"}})
        for n in range(1, written + 1):
            store.save_chapter_text(n, f"# Chapter {n}\n\nMade-up Mira walks the made-up quay.\n")
            store.save_chapter(n, {"number": n, "title": f"Chapter {n}", "written": True, "memory_done": True,
                                   "plan": {"scenes": [{"beat": "made-up", "location": "a made-up quay", "characters": ["Mira"]},
                                                       {"beat": "made-up", "location": "a made-up quay", "characters": ["Mira"]}]}})
        store.upsert_character({"name": "Mira", "appearance": "a made-up girl with short teal hair"})
        return pid

    def test_the_chapters_box_stops_at_the_plan(self):
        pid = self.book(written=8)
        with sync_playwright() as pw:
            browser, page = self.open(pw)
            page.evaluate(f"show('book', {{ id: '{pid}', tab: 'chapters' }})")
            page.wait_for_selector("input[aria-label='How many chapters']")
            self.assertEqual(page.get_attribute("input[aria-label='How many chapters']", "max"), "2")
            page.fill("input[aria-label='How many chapters']", "13")
            page.dispatch_event("input[aria-label='How many chapters']", "input")
            self.assertEqual(page.input_value("input[aria-label='How many chapters']"), "2")
            self.shot(page, "fix3-box-at-plan")
            browser.close()
        pid2 = self.book(written=10)
        with sync_playwright() as pw:
            browser, page = self.open(pw)
            page.evaluate(f"show('book', {{ id: '{pid2}', tab: 'chapters' }})")
            page.wait_for_selector("button:has-text('Plan the next 10 chapters')")
            self.assertIsNone(page.query_selector("input[aria-label='How many chapters']"))
            self.shot(page, "fix3-plan-next")
            browser.close()
        self.assertEqual(self.errors, [])

    def test_the_webtoon_page_starts_with_the_usual_look_and_the_sheets(self):
        pid = self.book(written=1)
        with sync_playwright() as pw:
            browser, page = self.open(pw)
            page.evaluate(f"show('book', {{ id: '{pid}', tab: 'webtoon' }})")
            page.wait_for_selector(".lookbar")
            page.wait_for_selector("[aria-label='Plan and draw the panels'] button")
            text = page.inner_text("#content")
            self.assertNotIn("First, pick the look", text)
            self.assertIn("Look:", text)
            self.assertIn("First, a sheet for each main character", text)
            self.assertIn("Mira", text)
            self.assertTrue(page.is_disabled("[aria-label='Plan and draw the panels'] button >> nth=0"))
            self.shot(page, "fix4-webtoon-start")
            page.click("button:has-text('Go on with words only')")
            page.wait_for_selector("[aria-label='Plan and draw the panels'] button")
            page.wait_for_timeout(300)
            self.assertFalse(page.is_disabled("[aria-label='Plan and draw the panels'] button >> nth=0"))
            browser.close()
        self.assertEqual(self.errors, [])
