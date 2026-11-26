"""The five problems the user found trying the UI build (26 Nov 2026), each with a test that fails on the code before
the fix. Made-up books, characters and videos only.

1. A deleted character stayed on Home: the library now tells the open pages about every change.
2. A 10 s video failed twice with "Gemma's answer couldn't be read": the shot list is bounded, a cut-off answer keeps
   its finished shots or is asked again shorter, and a failure is one continuous shot instead of a failed job. The
   characters picked under Who reach the job.
3. "Chapters to write" went past the plan: writing stops at the plan's end; the next chapters are planned for you to
   look at (keep, change a line, plan again) before any is written.
4/5. The webtoon page waited on a look test it could never finish: the usual look is used straight away, a look
   test's sheets have "Use this look", its place comes from the chapters, each main character gets a sheet first,
   panels are checked against the sheets and one taught face is used per panel."""
from __future__ import annotations

import json
import time
from pathlib import Path

from app.server import ApiError, route
from tests.helpers import AppTestCase
from tests.test_templates_e2e import made_up_gemma, png


def get(app, path, **q):
    return route(app, "GET", "/api/" + path, {k: [str(v)] for k, v in q.items()}, {})


def post(app, path, body=None):
    return route(app, "POST", "/api/" + path, {}, body or {})


def is_shot_list(body) -> bool:
    fmt = body.get("format")
    return isinstance(fmt, dict) and set(fmt.get("properties", {})) == {"shots"}


class LibraryTellsThePages(AppTestCase):
    def test_a_delete_is_one_library_event(self):
        q = self.app.events.subscribe()
        ids = [self.app.library.add("character", f"Made-up {k}", data={"card": {"name": f"Made-up {k}"}}) for k in range(5)]
        time.sleep(0.5)
        while not q.empty():
            q.get_nowait()
        post(self.app, "library/delete", {"ids": ids})
        time.sleep(0.6)
        events = []
        while not q.empty():
            events.append(q.get_nowait())
        lib = [e for e in events if e["type"] == "library"]
        self.assertEqual(len(lib), 1, "a burst of deletes is one event")
        self.assertIn("remove", lib[0]["data"]["changes"])

    def test_home_drops_its_copy_of_the_lists_on_a_change(self):
        js = (Path(__file__).resolve().parents[1] / "web" / "js" / "core.js").read_text(encoding="utf-8")
        self.assertIn('ev.type === "library"', js)
        self.assertIn("state.sharedCache = null", js)
        home = (Path(__file__).resolve().parents[1] / "web" / "js" / "home.js").read_text(encoding="utf-8")
        self.assertIn("onLibraryChanged = () =>", home)


class ShotListTests(AppTestCase):
    """The shot list: bounded, kept when cut off, asked again shorter, never a failed job for a bad answer."""
    calls: list = []

    @staticmethod
    def responder(body):
        if is_shot_list(body):
            ShotListTests.calls.append(body)
            mode = ShotListTests.mode
            if mode == "cut_with_one":   # one shot finished, then cut off at the cap
                return ('{"shots": [{"start": "new", "scene": "a made-up red kite over a field", "motion": "the kite '
                        'rises", "camera": "still", "seconds": 5}, {"start": "continue", "motion": "the kite lo', "length")
            if mode == "cut_twice":
                return ('{"shots": [{"start": "new", "scene": "a made-up red kite ' + "and more " * 30, "length")
        return made_up_gemma(body)
    ollama_responder = responder
    mode = ""

    def setUp(self):
        super().setUp()
        ShotListTests.calls = []
        self.comfy.image_bytes = png()

    def run_long(self, seconds, **extra):
        jid = self.app.jobs.create("made-up video", [{"name": "Video", "block": "video.long", "params": {
            "description": "a made-up red kite rises over a field and loops in the wind", "seconds": seconds,
            "style": "cartoon", "checks": [], "poll": 0.02, **extra}}], "heavy", start_now=True)
        self.app.runner.run_next()
        return self.app.jobs.get(jid)

    def test_a_short_video_is_one_shot_without_asking_gemma(self):
        ShotListTests.mode = "cut_twice"
        job = self.run_long(6)
        self.assertEqual(job["state"], "done", job.get("error_plain"))
        self.assertEqual(ShotListTests.calls, [])
        shots = job["steps"][0]["result"]["shots"]
        self.assertEqual(len(shots), 1)

    def test_the_form_has_room_for_only_the_shots_the_length_needs(self):
        from app.video_blocks import shots_schema
        self.assertEqual(shots_schema(10)["properties"]["shots"]["maxItems"], 4)
        self.assertEqual(shots_schema(60)["properties"]["shots"]["maxItems"], 20)
        item = shots_schema(10)["properties"]["shots"]["items"]["properties"]
        self.assertTrue(item["scene"]["maxLength"] and item["motion"]["maxLength"])

    def test_a_cut_off_answer_keeps_its_finished_shots_and_the_length(self):
        ShotListTests.mode = "cut_with_one"
        job = self.run_long(10)
        self.assertEqual(job["state"], "done", job.get("error_plain"))
        self.assertEqual(len(ShotListTests.calls), 1, "the finished shot was kept: no second ask")
        shots = job["steps"][0]["result"]["shots"]
        self.assertEqual(shots[0]["scene"], "a made-up red kite over a field")
        self.assertAlmostEqual(sum(s["seconds"] for s in shots), 10, delta=1)
        self.assertLessEqual(ShotListTests.calls[0]["options"]["num_predict"], 1200)

    def test_cut_off_twice_asks_shorter_then_makes_one_continuous_shot(self):
        ShotListTests.mode = "cut_twice"
        job = self.run_long(10)
        self.assertEqual(job["state"], "done", job.get("error_plain"))
        self.assertEqual(len(ShotListTests.calls), 2)
        second = json.dumps(ShotListTests.calls[1]["messages"])
        self.assertIn("cut off", second)
        self.assertLessEqual(ShotListTests.calls[1]["options"]["temperature"], 0.2)
        res = job["steps"][0]["result"]
        self.assertIn("one continuous shot", res["note"])
        self.assertAlmostEqual(sum(s["seconds"] for s in res["shots"]), 10, delta=1)
        log = [e for e in self.app.log.recent if e["event"] == "gemma_call"]
        self.assertTrue(log and log[-1]["stop"] == "length", "why it stopped is in the log")

    def test_the_characters_picked_under_who_reach_the_video(self):
        cid = self.app.library.add("character", "Made-up Tavi", data={"card": {"name": "Made-up Tavi"}, "state": "ready"})
        plan = post(self.app, "guide/plan", {"text": "a made-up kite over a field", "template": "video_from_description",
                                             "chosen": ["with Made-up Tavi", "10 seconds long"]})
        values = {"description": "a made-up kite over a field", "style": "cartoon", "seconds": 10}
        for q in plan["questions"]:
            post(self.app, "guide/answer", {"plan": plan["id"], "key": q["key"], "value": values[q["key"]]})
        job = post(self.app, "guide/approve", {"plan": plan["id"], "who": ["Made-up Tavi", "Nobody made up"]})
        step = self.app.jobs.get(job["job"])["steps"][0]
        self.assertEqual(step["block"], "video.long")
        self.assertEqual(step["params"]["characters"], [cid])

    def test_a_failed_job_has_retry_on_its_message_and_on_home(self):
        root = Path(__file__).resolve().parents[1] / "web" / "js"
        core = (root / "core.js").read_text(encoding="utf-8")
        self.assertIn('label: "Retry", run: retryJob(j)', core)
        home = (root / "home.js").read_text(encoding="utf-8")
        self.assertIn("failed.map(failedTile)", home)


def book_gemma(body):
    system = body.get("system") or json.dumps(body.get("messages") or "")
    if "plan a story" in system:
        return json.dumps({"world": "A made-up harbour town.", "tone": "warm", "pov": "third person", "tense": "past",
                           "chapters": [f"Made-up beat {k}" for k in range(1, 11)]})
    return made_up_gemma(body)


class PlanFirstTests(AppTestCase):
    ollama_responder = staticmethod(book_gemma)

    def setUp(self):
        super().setUp()
        self.pid = post(self.app, "books", {"title": "Made-up Lantern", "about": "A made-up lantern keeper."})["id"]
        self.store = self.app.story(self.pid)

    def beats(self, upto):
        def fn(m):
            m["outline"]["beats"] = {str(k): f"Made-up beat {k}" for k in range(1, upto + 1)}
            return m
        self.store.update_memory(fn)

    def written(self, upto):
        for n in range(1, upto + 1):
            self.store.save_chapter(n, {"number": n, "title": f"Chapter {n}", "written": True, "memory_done": True})

    def test_writing_stops_at_the_end_of_the_plan(self):
        self.beats(10)
        self.written(8)
        self.assertEqual(get(self.app, f"books/{self.pid}")["planned_left"], 2)
        job = post(self.app, f"books/{self.pid}/write", {"count": 7})
        self.assertIn("Write 2 chapters", self.app.jobs.get(job["job"])["title"])
        self.written(10)
        with self.assertRaises(ApiError) as e:
            post(self.app, f"books/{self.pid}/write", {"count": 1})
        self.assertIn("Plan the next chapters first", e.exception.plain)

    def test_the_next_chapters_are_planned_for_you_to_look_at_first(self):
        self.beats(10)
        self.written(10)
        job = post(self.app, f"books/{self.pid}/plan-next", {"count": 10})
        self.assertIn("Plan chapters 11–20", self.app.jobs.get(job["job"])["title"])
        self.app.runner.run_next()
        self.assertEqual(self.app.jobs.get(job["job"])["state"], "done", self.app.jobs.get(job["job"]).get("error_plain"))
        book = get(self.app, f"books/{self.pid}")
        self.assertTrue(book["to_check"] and book["to_check"][0] == 11)
        with self.assertRaises(ApiError) as e:   # nothing is written until you keep them
            post(self.app, f"books/{self.pid}/write", {"count": 1})
        self.assertIn("first", e.exception.plain)
        post(self.app, f"books/{self.pid}/plan-next/keep", {"beats": {"11": "Made-up: the lantern goes out"}})
        mem = self.store.memory()["outline"]
        self.assertEqual(mem["beats"]["11"], "Made-up: the lantern goes out")
        self.assertEqual(mem["to_check"], [])
        self.assertTrue(post(self.app, f"books/{self.pid}/write", {"count": 1})["job"])

    def test_plan_them_again_drops_gemmas_lines_and_plans_again(self):
        self.beats(10)
        self.written(10)
        post(self.app, f"books/{self.pid}/plan-next", {"count": 5})
        self.app.runner.run_next()
        first = dict(self.store.memory()["outline"]["beats"])
        again = post(self.app, f"books/{self.pid}/plan-next/again", {})
        self.assertIn("Plan chapters 11–", self.app.jobs.get(again["job"])["title"])
        self.assertNotIn("11", self.store.memory()["outline"]["beats"])
        self.assertTrue(first.get("11"))

    def test_the_page_caps_the_box_at_the_plan(self):
        js = (Path(__file__).resolve().parents[1] / "web" / "js" / "books.js").read_text(encoding="utf-8")
        self.assertIn("max: Math.max(1, left)", js)
        self.assertIn("Plan the next 10 chapters", js)
        self.assertIn("Keep these chapters", js)


class WebtoonStartTests(AppTestCase):
    ollama_responder = staticmethod(book_gemma)

    def setUp(self):
        super().setUp()
        self.pid = post(self.app, "books", {"title": "Made-up Harbour", "about": "A made-up girl finds a lantern."})["id"]
        self.store = self.app.story(self.pid)
        self.store.save_chapter(1, {"number": 1, "title": "Chapter 1", "written": True, "plan": {"scenes": [
            {"beat": "made-up", "location": "a made-up lighthouse stair", "characters": ["Mira", "Oren"]},
            {"beat": "made-up", "location": "a made-up quay", "characters": ["Mira"]},
            {"beat": "made-up", "location": "a made-up quay", "characters": ["Mira", "Oren"]}]}})
        self.mira = self.store.upsert_character({"name": "Mira", "appearance": "a made-up girl with short teal hair"})
        self.oren = self.store.upsert_character({"name": "Oren", "appearance": "a made-up old sailor"})

    def test_the_page_starts_with_the_usual_look_not_a_look_test(self):
        js = (Path(__file__).resolve().parents[1] / "web" / "js" / "books.js").read_text(encoding="utf-8")
        self.assertNotIn("First, pick the look", js)
        self.assertIn("Use this look", js)
        book = get(self.app, f"books/{self.pid}")
        self.assertFalse(book["look_locked"])
        self.assertIn("look_name", book)

    def test_use_this_look_locks_the_model_with_its_own_pictures(self):
        folder = Path(self.store.root).parent
        made = folder / "look-test" / "t"
        made.mkdir(parents=True)
        files = {}
        for name in ("Close-up", "Two people", "Empty place", "Coloured light", "Action"):
            f = made / f"{name}.png"
            f.write_bytes(png((64, 64)))
            files[name] = [str(f.relative_to(folder))]
        sheet = made / "anima_nova-sheet.jpg"
        sheet.write_bytes(png((64, 64)))
        self.store.update_story({"look_test": {"made": time.time(), "results": [
            {"id": "anima_nova", "name": "Anima layout + Nova repaint", "sheet": str(sheet.relative_to(folder)), "files": files}]}})
        book = get(self.app, f"books/{self.pid}")
        self.assertEqual(book["look_test"][0]["name"], "Anima layout + Nova repaint")
        self.assertTrue(get(self.app, f"books/{self.pid}/look-test/0").path.is_file())
        post(self.app, f"books/{self.pid}/look/use", {"k": 0})
        look = self.store.story()["look"]
        self.assertEqual((look["engine"], look["locked"], len(look["style_refs"])), ("anima_nova", True, 4))
        post(self.app, f"books/{self.pid}/look/usual", {})
        self.assertFalse(get(self.app, f"books/{self.pid}")["look_locked"])

    def test_the_look_test_takes_its_place_from_the_chapters_never_the_premise(self):
        from app.looktest import series_scenes
        scenes = series_scenes(self.store, "manhwa")
        words = json.dumps(scenes)
        self.assertIn("made-up lighthouse stair", words)
        self.assertNotIn("finds a lantern", words)

    def test_each_main_character_gets_a_sheet_first(self):
        need = get(self.app, f"books/{self.pid}/sheets", chapter=1)["characters"]
        self.assertEqual([(c["name"], c["state"]) for c in need], [("Mira", "none"), ("Oren", "none")])
        job = post(self.app, f"books/{self.pid}/cast/sheet", {"id": self.mira["id"]})
        step = self.app.jobs.get(job["job"])["steps"][0]
        self.assertEqual(step["block"], "character.create")
        self.assertIn("short teal hair", step["params"]["description"])
        self.comfy.image_bytes = png()
        step["params"]["checks"] = []
        self.app.runner.run_next()
        mira = next(c for c in self.store.cast() if c["id"] == self.mira["id"])
        self.assertTrue(mira["library_id"], "the book draws her from the sheet once picked")
        need = get(self.app, f"books/{self.pid}/sheets", chapter=1)["characters"]
        self.assertEqual(next(c["state"] for c in need if c["name"] == "Mira"), "choose")

    def test_panels_are_checked_against_sheets_and_use_one_taught_face(self):
        from app.story.engine import linked_characters, taught_face
        sheet = self.root / "made-up-sheet.png"
        sheet.write_bytes(png((64, 64)))
        cid = self.app.library.add("character", "Mira", data={"card": {"name": "Mira"}, "state": "ready",
                                                              "loras": {"nova": "Vyru\\made_up_mira.safetensors"},
                                                              "trigger": "mira_madeup"})
        self.app.library.set_files(cid, "sheet", [str(sheet)])
        cards = [{**self.mira, "library_id": cid}, self.oren]
        linked = linked_characters(self.app, cards)
        self.assertEqual([c["name"] for c in linked], ["Mira"])
        self.assertEqual(taught_face({"characters": ["Mira"]}, linked)["lora"], "Vyru\\made_up_mira.safetensors")
        self.assertIsNone(taught_face({"characters": ["Mira", "Oren"]}, linked), "one taught face acts on the whole picture")


class FaceSearchLogTests(AppTestCase):
    def test_a_background_failure_says_where(self):
        from unittest import mock
        from app import video_cast
        f = self.root / "made-up.mp4"
        f.write_bytes(b"x")
        iid = self.app.library.add("result", "made-up clip", files={"video": [str(f)]})
        self.app.check_models.has = lambda *a: True
        with mock.patch.object(video_cast, "get", side_effect=KeyError("made-up")):
            self.assertTrue(video_cast.find_soon(self.app, iid))
            time.sleep(0.5)
        e = next(x for x in self.app.log.recent if x["event"] == "cast_background_failed")
        self.assertEqual(e["error"], "KeyError")
        self.assertTrue(e["where"])


class StoryCheckRedrawTests(AppTestCase):
    def test_gemmas_notes_come_from_the_checked_version_not_the_newest(self):
        """On the card (26 Nov 2026) the second flagged panel failed: its newest version had no notes yet."""
        from app.story.blocks import _fix_words
        self.assertEqual(_fix_words(None), "")
        self.assertIn("Leave out a dog; a cat", _fix_words({"extra": ["a dog", "a cat"], "problem": None}))
        src = (Path(__file__).resolve().parents[1] / "app" / "story" / "blocks.py").read_text(encoding="utf-8")
        self.assertNotIn('["versions"][-1]["story"]', src)


class ClickedLengthTests(AppTestCase):
    @staticmethod
    def responder(body):   # Gemma reads 8 s out of a 10 s click (what happened on the card)
        prompt = str(body.get("prompt") or "")
        if '"needs"' in prompt:
            return json.dumps({"template": "video_from_description", "filled": {
                "description": {"value": "a made-up kite", "quote": "a made-up kite"},
                "seconds": {"value": 8, "quote": "10 seconds long"}, "style": {"value": "cartoon", "quote": "cartoon"}}})
        return made_up_gemma(body)
    ollama_responder = responder

    def test_a_clicked_length_is_the_length_unless_the_words_say_one(self):
        plan = post(self.app, "guide/plan", {"text": "a made-up kite in cartoon style", "template": "video_from_description",
                                             "chosen": ["10 seconds long"]})
        self.assertEqual(plan["values"]["seconds"]["value"], 10)
        plan = post(self.app, "guide/plan", {"text": "a made-up kite, 20 seconds, cartoon style",
                                             "template": "video_from_description", "chosen": ["10 seconds long"]})
        self.assertNotEqual(plan["values"].get("seconds", {}).get("value"), 10)


class TwiceAndOwnLookTests(AppTestCase):
    """From the card test of 26 Nov 2026: with Mira picked under Who, the start picture showed her twice, realistic
    instead of her manhwa look, and passed."""

    def test_the_same_person_twice_fails_the_face_check(self):
        from unittest import mock
        import numpy as np
        from PIL import Image
        from app.checks import run as R
        a, b = np.array([1.0, 0.0]), np.array([0.0, 1.0])
        store = mock.Mock()
        store.has = lambda *k: True
        req = R.Request(subject="made-up", style="realistic", characters=[{"name": "Mira", "references": ["sheet.png"]}])
        img = Image.new("RGB", (64, 64))
        mark = {"min_face": 0.35, "min_face_px": 1}
        two = [{"kps": 1, "box": (0, 0, 200, 200)}, {"kps": 2, "box": (0, 0, 200, 200)}]
        with mock.patch.object(R.m, "faces", return_value=two), \
                mock.patch.object(R, "_big_faces", side_effect=lambda f, px: f), \
                mock.patch.object(R, "_reference_faces", return_value=[a]):
            with mock.patch.object(R.m, "face_vector", side_effect=[a, a]):
                res = R.check_character_match(img, req, store, mark)
            self.assertFalse(res["ok"])
            self.assertIn("Mira is in the picture twice", res["why"])
            with mock.patch.object(R.m, "face_vector", side_effect=[a, b]):   # Mira and someone else: fine
                self.assertTrue(R.check_character_match(img, req, store, mark)["ok"])

    def test_a_picked_characters_own_look_wins_over_gemmas_style(self):
        from app.guide.planner import Value
        cid = self.app.library.add("character", "Made-up Mira", data={"card": {"name": "Made-up Mira"}, "state": "ready",
                                                                       "style": "manhwa"})

        def approve(style_source):
            plan = post(self.app, "guide/plan", {"text": "a made-up quay at dusk", "template": "video_from_description",
                                                 "chosen": ["10 seconds long"]})
            p = self.app.plans[plan["id"]]
            p.values["description"] = Value("a made-up quay at dusk", "stated", True)
            p.values["style"] = Value("realistic" if style_source != "stated" else "painted", style_source, True)
            p.questions = []
            job = post(self.app, "guide/approve", {"plan": plan["id"], "who": ["Made-up Mira"]})
            return self.app.jobs.get(job["job"])["steps"][0]["params"]
        params = approve("you_choose")   # Gemma picked realistic
        self.assertEqual((params["characters"], params["style"]), ([cid], "manhwa"))
        self.assertEqual(approve("stated")["style"], "painted", "a style you said yourself stays yours")
