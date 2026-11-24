"""Quality checks — blur, stray text, count, prompt match, character match, redraws and the review tray.

Every picture here is made up and drawn by the test itself (shapes and test words); the
model tests run only once the check models are installed (Setup fetches them)."""
from __future__ import annotations

import json
import random
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

from app.checks import Marks, ModelStore, Request, check_image, family, fixes_for, plain
from app.checks import measures as m
from app.checks.run import stray_letters
from app.server import route
from tests.helpers import REPO, AppTestCase

try:
    import cv2  # noqa: F401
    HAVE_CV2 = True
except ImportError:
    HAVE_CV2 = False
try:
    import rapidocr  # noqa: F401
    HAVE_OCR = True
except ImportError:
    HAVE_OCR = False

INSTALLED = REPO / "models" / "checks"


def made_up_picture(path: Path, words: str | None = None, size=(640, 640), seed=7) -> Path:
    """Coloured shapes on a light background; optionally a line of test words in big letters."""
    rnd = random.Random(seed)
    im = Image.new("RGB", size, (236, 232, 220))
    d = ImageDraw.Draw(im)
    for _ in range(14):
        x, y = rnd.randrange(size[0]), rnd.randrange(size[1])
        r = rnd.randrange(20, 90)
        colour = tuple(rnd.randrange(30, 220) for _ in range(3))
        (d.ellipse if rnd.random() < 0.5 else d.rectangle)((x - r, y - r, x + r, y + r), fill=colour, outline=(20, 20, 20), width=3)
    if words:
        try:
            from PIL import ImageFont
            font = ImageFont.load_default(size=64)
        except TypeError:  # an old Pillow without sized default fonts
            raise unittest.SkipTest("this Pillow can't draw big test letters")
        d.rectangle((30, size[1] // 2 - 50, size[0] - 30, size[1] // 2 + 50), fill=(250, 250, 250))
        d.text((50, size[1] // 2 - 40), words, fill=(10, 10, 10), font=font)
    im.save(path)
    return path


def report(*failed, sim=0.2):
    results = [{"check": c, "ok": False, "why": f"made-up {c} problem", "score": 1} for c in failed]
    results.append({"check": "prompt_match", "ok": True, "why": "", "score": sim})
    return {"ok": not failed, "failed": list(failed), "results": results, "seconds": 0.01, "style_family": "drawn",
            "marks": "built-in"}


class FakeStore:
    """Says every model is installed; the measurements themselves are patched in each test."""
    cache: dict

    def __init__(self):
        self.cache = {}

    def has(self, *names):
        return True

    def has_ocr(self):
        return True


# ------------------------------------------------------------------ the checks one by one

class CheckRuleTests(unittest.TestCase):
    def setUp(self):
        import tempfile
        self.dir = Path(tempfile.mkdtemp(prefix="vyru-checks-"))
        self.marks = Marks()

    def tearDown(self):
        import shutil
        shutil.rmtree(self.dir, ignore_errors=True)

    @unittest.skipUnless(HAVE_CV2, "OpenCV isn't installed in this Python")
    def test_blur_catches_a_soft_picture(self):
        """Blur: a crisp made-up picture passes; the same picture softened fails, with the score in the reason"""
        sharp = made_up_picture(self.dir / "sharp.png")
        soft = self.dir / "soft.png"
        Image.open(sharp).filter(ImageFilter.GaussianBlur(3)).save(soft)
        req = Request(subject="shapes", checks=["blur"])
        self.assertTrue(check_image(sharp, req, ModelStore(self.dir), self.marks)["ok"])
        rep = check_image(soft, req, ModelStore(self.dir), self.marks)
        self.assertEqual(rep["failed"], ["blur"])
        self.assertIn("blurry", plain(rep)[0])

    def test_stray_text_rules(self):
        """Stray text: lines of letters count; single shapes that look like one letter, tiny specks,
        words you asked for and speech-bubble areas don't"""
        mark = self.marks.get("stray_text", "manhwa")
        found = [
            {"box": [100, 100, 130, 220], "text": "ok", "score": 0.59},       # a tall neon sign: counts
            {"box": [300, 300, 480, 340], "text": "OPEN", "score": 0.9},      # a word: counts unless asked for
            {"box": [600, 700, 785, 938], "text": "米", "score": 0.98},        # a shield emblem: one shape, ignored
            {"box": [10, 10, 14, 20], "text": "ab", "score": 0.9},            # a speck: ignored
            {"box": [500, 50, 620, 80], "text": "zz", "score": 0.1},          # the reader isn't sure: ignored
        ]
        stray = stray_letters(found, (1024, 1024), mark)
        self.assertEqual([s["text"] for s in stray], ["ok", "OPEN"])
        self.assertEqual([s["text"] for s in stray_letters(found, (1024, 1024), mark, allowed=["open"])], ["ok"])
        self.assertEqual(stray_letters(found, (1024, 1024), mark, areas=[[0, 0, 1024, 1024]]), [])

    def test_letters_on_a_thing_you_asked_for_are_not_stray(self):
        """'a made-up bakery with a shop sign': letters on the sign are part of what was asked for; the same
        letters elsewhere still count (the sign is found by the words, no list of things that carry letters)"""
        from app.checks.run import on_asked_things
        mark = self.marks.get("stray_text", "manhwa")
        stray = [{"box": [300, 300, 480, 340], "text": "BREAD", "score": 0.9},
                 {"box": [700, 800, 900, 840], "text": "LOREM", "score": 0.9}]
        img = Image.new("RGB", (1024, 1024), "white")
        sign = [{"label": "shop sign", "score": 0.6, "box": [280, 280, 500, 360]}]
        with mock.patch.object(m, "find_things", return_value=sign) as finder:
            left = on_asked_things(stray, img, Request(subject="a made-up bakery with a shop sign"), FakeStore(), mark)
        self.assertEqual([s["text"] for s in left], ["LOREM"])
        self.assertIn("shop sign", finder.call_args[0][1])

    @unittest.skipUnless(HAVE_OCR and HAVE_CV2, "the text reader isn't installed in this Python")
    def test_stray_text_reader_finds_drawn_letters(self):
        """Stray text with the real reader: drawn test words are found; a picture without words passes;
        words you asked for in quotes are allowed"""
        with_words = made_up_picture(self.dir / "words.png", "MADE UP SIGN")
        without = made_up_picture(self.dir / "plain.png")
        store = ModelStore(self.dir)
        req = Request(subject="shapes", checks=["stray_text"])
        self.assertEqual(check_image(with_words, req, store, self.marks)["failed"], ["stray_text"])
        self.assertTrue(check_image(without, req, store, self.marks)["ok"])
        asked = Request.from_params({"prompt": 'a sign that says "MADE UP SIGN"', "checks": ["stray_text"]})
        self.assertTrue(check_image(with_words, asked, store, self.marks)["ok"])

    def test_count_rules(self):
        """Count: extra people fail; too few fail where detectors are reliable but not for simplified cartoons;
        objects are counted by name (cats, sofa) and unknown things are said, not guessed"""
        img = Image.new("RGB", (800, 1000), "white")
        path = self.dir / "p.png"
        img.save(path)
        person = lambda y: {"label": "person", "score": 0.9, "box": [10, y, 200, y + 400]}  # noqa: E731
        cat = {"label": "cat", "score": 0.8, "box": [300, 600, 500, 800]}
        with mock.patch.object(m, "objects", return_value=[person(0), person(500), cat]), \
                mock.patch.object(m, "people_drawn", return_value=[]):
            rep = check_image(path, Request(people=1, style="realistic", checks=["count"]), FakeStore(), self.marks)
            self.assertEqual(rep["failed"], ["count"])
            self.assertIn("2 people found, 1 asked for", plain(rep)[0])
            rep = check_image(path, Request(people=3, style="cartoon", checks=["count"]), FakeStore(), self.marks)
            self.assertTrue(rep["ok"])
            rep = check_image(path, Request(people=3, style="manhwa", checks=["count"]), FakeStore(), self.marks)
            self.assertFalse(rep["ok"])
            dragon = {"label": "dragon", "score": 0.5, "box": [0, 0, 100, 100]}
            with mock.patch.object(m, "find_things", return_value=[dragon, dragon]) as finder:
                rep = check_image(path, Request(objects={"cats": 2, "dragons": 1}, checks=["count"]), FakeStore(), self.marks)
            self.assertIn("1 cats found, 2 asked for", plain(rep)[0])
            self.assertIn("2 dragons found, 1 asked for", plain(rep)[0])   # beyond COCO's 80 kinds, by its words
            self.assertEqual(finder.call_args[0][1], ["dragon"])
        self.assertEqual(m.coco_label("sofa"), "couch")
        self.assertIsNone(m.coco_label("dragon"))

    def test_busy_places_count_the_main_people(self):
        """'One person on a busy platform': background people are wanted, so only too few people fail. Whether a
        place is busy comes from what the words mean (no list of words): here a made-up meaning score."""
        from app import prompts
        img = Image.new("RGB", (800, 1000), "white")
        path = self.dir / "busy.png"
        img.save(path)
        person = lambda y: {"label": "person", "score": 0.9, "box": [10, y, 200, y + 400]}  # noqa: E731
        busy = "a made-up musician playing guitar in the school cafeteria at lunchtime"
        meaning = lambda words, store: 0.09 if "cafeteria" in words else -0.01  # noqa: E731
        with mock.patch.object(m, "objects", return_value=[person(0), person(500), person(300)]), \
                mock.patch.object(m, "people_drawn", return_value=[]), mock.patch.object(m, "busy_score", side_effect=meaning):
            rep = check_image(path, Request(subject=busy, people=1, style="realistic", checks=["count"]), FakeStore(), self.marks)
            self.assertTrue(rep["ok"], plain(rep))
            rep = check_image(path, Request(subject=busy, people=4, style="realistic", checks=["count"]), FakeStore(), self.marks)
            self.assertFalse(rep["ok"])
            quiet = "a made-up musician on a rooftop"
            rep = check_image(path, Request(subject=quiet, people=1, style="realistic", checks=["count"]), FakeStore(), self.marks)
            self.assertFalse(rep["ok"])   # three people where one was asked for, in a quiet place
        text = prompts.scene_prompt(busy, "anime", 1, busy=True)
        self.assertIn("One main person in front", text)
        self.assertNotIn("Only one person in the picture", text)
        self.assertIn("Only one person", prompts.scene_prompt("a made-up musician on a quiet rooftop", "anime", 1))

    def test_busy_score_reads_meaning(self):
        """The busy score compares the words with two busy and two quiet sentences (made-up text vectors here)"""
        import numpy as np
        def vectors(texts, store):
            out = []
            for t in texts:
                crowd = any(w in t for w in ("busy", "crowd", "cafeteria")) and "nobody" not in t and "no other" not in t
                v = np.array([1.0, 0.2]) if crowd else np.array([0.2, 1.0])
                out.append(v / np.linalg.norm(v))
            return np.array(out)
        with mock.patch.object(m, "text_vectors", side_effect=vectors):
            self.assertGreater(m.busy_score("a cafeteria at lunchtime", FakeStore()), 0.04)
            self.assertLess(m.busy_score("a quiet rooftop", FakeStore()), 0.04)

    def test_prompt_and_character_rules(self):
        """Prompt match and character match compare with their marks and say by how much a picture missed"""
        path = self.dir / "p.png"
        Image.new("RGB", (512, 512), "white").save(path)
        v = np.ones(4) / 2
        with mock.patch.object(m, "text_vectors", return_value=np.array([v])), \
                mock.patch.object(m, "image_vector", return_value=v * 0.05):
            rep = check_image(path, Request(subject="a made-up kite", checks=["prompt_match"]), FakeStore(), self.marks)
        self.assertEqual(rep["failed"], ["prompt_match"])
        self.assertIn("needs 0.09", plain(rep)[0])
        refs = [{"name": "Made-up Mira", "references": [str(path)]}]
        with mock.patch.object(m, "people_drawn", return_value=[{"box": [0, 0, 100, 300], "score": 0.9}]), \
                mock.patch.object(m, "character_vectors", side_effect=lambda crops, store: np.zeros((len(crops), 3))), \
                mock.patch.object(m, "character_differences", side_effect=[np.array([[0, 0.05], [0.05, 0]]),
                                                                           np.array([[0, 0.4], [0.4, 0]])]):
            ok = check_image(path, Request(style="anime", characters=refs, checks=["character_match"]), FakeStore(), self.marks)
            store = FakeStore()
            bad = check_image(path, Request(style="anime", characters=refs, checks=["character_match"]), store, self.marks)
        self.assertTrue(ok["ok"])
        self.assertIn("Made-up Mira doesn't look like the reference sheet", plain(bad)[0])

    def test_small_faces_are_not_compared(self):
        """Realistic character match skips faces too small to compare (a full-body view) instead of failing them"""
        path = self.dir / "p.png"
        Image.new("RGB", (832, 1216), "white").save(path)
        refs = [{"name": "Made-up Ilsa", "references": [str(path)]}]
        small = [{"box": [100, 100, 160, 180], "score": 0.9, "kps": [[0, 0]] * 5}]
        with mock.patch.object(m, "faces", return_value=small):
            rep = check_image(path, Request(style="realistic", characters=refs, checks=["character_match"]),
                              FakeStore(), self.marks)
        self.assertTrue(rep["ok"])
        self.assertIn("too small", rep["results"][0]["why"])

    def test_missing_models_and_tiny_pictures_skip_never_fail(self):
        """A check whose model isn't installed, or a picture too small to measure, is skipped with a reason — never failed"""
        tiny = self.dir / "tiny.png"
        Image.new("RGB", (8, 8)).save(tiny)
        rep = check_image(tiny, Request(subject="x", people=1), ModelStore(self.dir), self.marks)
        self.assertTrue(rep["ok"])
        self.assertTrue(all(r["ok"] is None and "too small" in r["why"] for r in rep["results"]))
        big = self.dir / "big.png"
        Image.new("RGB", (300, 300), "grey").save(big)
        rep = check_image(big, Request(subject="x", people=1, checks=["count", "prompt_match"]), ModelStore(self.dir), self.marks)
        self.assertTrue(rep["ok"])
        self.assertTrue(all(r["ok"] is None for r in rep["results"]), rep)

    def test_marks_per_style_and_tuned_file(self):
        """Pass marks differ for realistic and drawn styles; a tuned marks file replaces only what it names"""
        self.assertEqual(family("Realistic"), "realistic")
        self.assertEqual(family("manhwa"), "drawn")
        self.assertFalse(Marks().get("count", "cartoon")["fail_too_few"])
        tuned = self.dir / "check_marks.json"
        tuned.write_text(json.dumps({"prompt_match": {"drawn": {"min_similarity": 0.12}}}))
        marks = Marks(tuned)
        self.assertEqual(marks.get("prompt_match", "anime")["min_similarity"], 0.12)
        self.assertEqual(marks.get("prompt_match", "realistic")["min_similarity"], 0.09)
        tuned.write_text("{broken")
        self.assertEqual(Marks(tuned).source, "built-in")

    def test_request_from_step_params(self):
        """What the checks compare with comes from the step: quoted words may appear; characters need a sheet"""
        r = Request.from_params({"prompt": 'a made-up shop with a sign saying "Kiri Tea"', "style": "anime", "people": 2,
                                 "characters": ["Mira", {"name": "Tov", "references": ["sheet.png"]}], "checks": ["count"]})
        self.assertEqual(r.allowed_text, ["Kiri Tea"])
        self.assertEqual([c["name"] for c in r.characters], ["Tov"])
        self.assertEqual((r.people, r.checks), (2, ["count"]))

    def test_redraw_words_aim_at_what_failed(self):
        """Each redraw's words aim at what failed in the try before (no repeats); a too-few count asks for everyone
        to show"""
        req = Request(people=2)
        f1 = fixes_for(report("stray_text"), req)
        f2 = fixes_for(report("stray_text", "blur"), req, f1)
        self.assertEqual(f2["reasons"], ["stray_text", "blur"])
        self.assertEqual(len(f2["negative"]), 2)
        f3 = fixes_for(report("blur"), req, f2)   # the writing is gone now: its words go too, they don't pile up
        self.assertEqual(f3["reasons"], ["stray_text", "blur"])
        self.assertEqual(f3["negative"], fixes_for(report("blur"), req)["negative"])
        few = {"ok": False, "failed": ["count"], "results": [{"check": "count", "ok": False, "score": {"people": 1}}]}
        self.assertIn("All 2 people", fixes_for(few, req)["prompt"][0])


# ------------------------------------------------------------------ redraws, review tray, templates

class RedrawTests(AppTestCase):
    def scripted(self, *reports):
        calls = []
        queue = list(reports)

        def fake_check(path, request):
            calls.append((path, request))
            return json.loads(json.dumps(queue.pop(0) if len(queue) > 1 else queue[0]))
        self.app.check = fake_check
        return calls

    def draw(self, **params):
        jid = self.app.jobs.create("made-up picture", [{"name": "draw", "block": "image.draw", "params": {
            "prompt": "a made-up paper kite over a field", "style": "manhwa", "people": 0, "poll": 0.02, **params}}],
            "standard")
        self.app.runner.run_next()
        return self.app.jobs.get(jid)

    def test_failed_picture_is_redrawn_until_it_passes(self):
        """A picture that fails is redrawn with a new seed and words aimed at the failure; drafts are deleted"""
        calls = self.scripted(report("stray_text"), report("count"), report())
        job = self.draw()
        self.assertEqual(job["state"], "done", job["error_plain"])
        self.assertEqual(len(calls), 3)
        prompts = [g["18:4"]["inputs"]["text"] for g in self.comfy.prompts.values()]
        self.assertEqual(len(prompts), 3)
        self.assertNotIn("blank, without any writing", prompts[0])
        self.assertIn("blank, without any writing", prompts[1])
        seeds = {json.dumps(g, sort_keys=True).count("seed") and str(g) for g in self.comfy.prompts.values()}
        self.assertEqual(len(seeds), 3)
        result = job["steps"][0]["result"]
        [kept] = result["files"]
        self.assertTrue(Path(kept).exists())
        self.assertEqual(sum(1 for c in calls if Path(c[0]).exists()), 1)  # the two failed tries are gone
        item = self.app.library.get(result["items"][0])
        self.assertNotIn("review", item["tags"])
        self.assertEqual(item["recipe"]["tries"], 3)
        log = "".join(p.read_text(encoding="utf-8") for p in self.app.paths.logs.glob("vyru-*.log"))
        self.assertIn('"because": "stray_text"', log)
        self.assertNotIn("kite", log)  # your words never reach the technical log

    def test_still_failing_after_redraws_goes_to_review_tray(self):
        """After the allowed redraws the best try is kept and waits in the review tray with its reasons;
        you can accept it, redo it, or reject an accepted picture"""
        self.app.settings.set("max_redraws", 1)
        self.scripted(report("stray_text", "blur"), report("blur"))
        job = self.draw()
        self.assertEqual(job["state"], "done")
        self.assertEqual(len(self.comfy.prompts), 2)
        [iid] = job["steps"][0]["result"]["review"]
        tray = route(self.app, "GET", "/api/review", {}, {})
        self.assertEqual([t["id"] for t in tray], [iid])
        self.assertEqual(tray[0]["why"], ["made-up blur problem"])  # the better try (one problem) was kept
        img = route(self.app, "GET", f"/api/library/{iid}/image", {}, {})
        self.assertTrue(img.path.exists())
        route(self.app, "POST", f"/api/review/{iid}/accept", {}, {})
        self.assertEqual(route(self.app, "GET", "/api/review", {}, {}), [])
        route(self.app, "POST", f"/api/library/{iid}/reject", {}, {})
        self.assertIn("You rejected it.", route(self.app, "GET", "/api/review", {}, {})[0]["why"])
        redo = route(self.app, "POST", f"/api/review/{iid}/redo", {}, {})
        again = self.app.jobs.get(redo["job"])
        self.assertEqual(again["steps"][0]["block"], "image.draw")
        self.assertEqual(again["steps"][0]["params"]["prompt"], "a made-up paper kite over a field")
        self.assertEqual(route(self.app, "GET", "/api/review", {}, {}), [])

    def test_checks_can_be_switched_off_per_step(self):
        """A step with "checks": [] (an export, a quick sketch) is drawn once and never checked"""
        calls = self.scripted(report("blur"))
        job = self.draw(checks=[])
        self.assertEqual(job["state"], "done")
        self.assertEqual(calls, [])
        self.assertEqual(len(self.comfy.prompts), 1)

    def test_check_block_sends_failures_to_review(self):
        """The Quality check block checks earlier pictures, passes them all on, and puts failures in the tray"""
        self.scripted(report(), report("count"))
        a, b = self.root / "a.png", self.root / "b.png"
        Image.new("RGB", (100, 100)).save(a)
        Image.new("RGB", (100, 100)).save(b)
        jid = self.app.jobs.create("made-up check", [{"name": "check", "block": "check.image", "params": {
            "images": [str(a), str(b)], "people": 1}}], "light")
        self.app.runner.run_next()
        res = self.app.jobs.get(jid)["steps"][0]["result"]
        self.assertEqual(res["files"], [str(a), str(b)])
        self.assertEqual(len(res["review"]), 1)
        self.assertEqual(self.app.library.get(res["review"][0])["files"]["image"], [str(b)])

    def test_template_checks_reach_the_drawing_step(self):
        """A template's checks list is handed to its drawing step; the scene template draws with style words"""
        from app.guide.planner import answer, build_plan
        plan = build_plan(self.app.templates["scene_from_description"], "made-up words", None)
        answer(plan, "scene", "a made-up kite")
        answer(plan, "style", "painted")
        plan.approve()
        [step] = plan.steps()
        self.assertEqual(step["block"], "image.draw")
        self.assertEqual(step["params"]["checks"], ["prompt_match", "stray_text", "count", "blur"])
        self.assertEqual(step["params"]["style"], "painted")

    def test_image_endpoint_stays_inside_vyru(self):
        """The page can show library pictures, but never a file outside the Vyru folder"""
        outside = Path(__import__("tempfile").mkdtemp()) / "x.png"
        Image.new("RGB", (10, 10)).save(outside)
        iid = self.app.library.add("result", "made-up", files={"image": [str(outside)]})
        reply = route(self.app, "GET", f"/api/library/{iid}/image", {}, {})
        self.assertFalse(self.app.paths.inside(reply.path))


# ------------------------------------------------------------------ the real models, once installed

@unittest.skipUnless((INSTALLED / "prompt" / "vision_model_fp16.onnx").is_file(), "check models not installed yet")
class InstalledModelTests(unittest.TestCase):
    """Runs only on a PC where Setup has fetched the check models (items 6–11)."""

    @classmethod
    def setUpClass(cls):
        import tempfile
        cls.dir = Path(tempfile.mkdtemp(prefix="vyru-models-"))
        cls.store = ModelStore(INSTALLED)
        cls.pic = Image.open(made_up_picture(cls.dir / "shapes.png")).convert("RGB")

    @classmethod
    def tearDownClass(cls):
        cls.store.release()

    def test_prompt_model_tells_matching_words_apart(self):
        """Prompt match model: shapes match "coloured circles and squares" better than "a crowded street at night\""""
        sims = m.text_vectors(["coloured circles and squares", "a crowded city street at night"], self.store) \
            @ m.image_vector(self.pic, self.store)
        self.assertGreater(sims[0], sims[1])

    def test_detectors_find_nobody_in_shapes(self):
        """People and object detectors, face detector: nobody in a picture of shapes"""
        self.assertEqual([o for o in m.objects(self.pic, self.store, 0.5) if o["label"] == "person"], [])
        self.assertEqual(m.people_drawn(self.pic, self.store, 0.327), [])
        self.assertEqual(m.faces(self.pic, self.store), [])

    def test_character_model_sees_the_same_picture_as_the_same(self):
        """Character match model: a picture compared with itself has almost no difference"""
        v = m.character_vectors([self.pic, self.pic], self.store)
        self.assertLess(float(m.character_differences(v, self.store)[0, 1]), 0.05)


class RepeatCheckTests(unittest.TestCase):
    """The repeat check finds the things the picture's own words name (no list of kinds of things) and compares a
    thing in the new part with the one such thing in the original. Here a made-up "thing finder" finds red
    boxes ('red chair') and a made-up "picture model" sees colours."""

    @staticmethod
    def colour_vector(img, store):
        import numpy as np
        v = np.asarray(img.convert("RGB"), float).reshape(-1, 3).mean(0) + 1.0
        v = v - v.mean() * 0.9   # colour, not brightness
        return v / (np.linalg.norm(v) + 1e-9)

    @staticmethod
    def red_things(img, phrases, store, box_threshold=0.35, text_threshold=0.25):
        import numpy as np
        if "red chair" not in phrases:
            return []
        a = np.asarray(img.convert("RGB"), int)
        red = (a[..., 0] > 150) & (a[..., 1] < 80)
        cols = np.where(red.any(0))[0]
        out, run = [], []
        for x in cols:
            if run and x != run[-1] + 1:
                out.append(run)
                run = []
            run.append(x)
        if run:
            out.append(run)
        found = []
        for r in out:
            rows = np.where(red[:, r[0]:r[-1] + 1].any(1))[0]
            found.append({"label": "red chair", "score": 0.6, "box": [float(r[0]), float(rows[0]), float(r[-1] + 1), float(rows[-1] + 1)]})
        return found

    def picture(self, new_has_red: bool, original_reds: int, red_by_join: bool = False, big_red: bool = False):
        from PIL import ImageDraw
        img = Image.new("RGB", (1000, 500), (200, 200, 200))   # the original is the right 60 % (x 400-1000)
        d = ImageDraw.Draw(img)
        for x in {1: [760], 3: [440, 640, 850]}.get(original_reds, []):
            d.rectangle((x, 180, x + 110, 300), fill=(200, 30, 30))
        if red_by_join:   # a red thing cut by the join, completed on the new side
            d.rectangle((330, 180, 470, 300), fill=(200, 30, 30))
        if big_red:       # a red floor across the whole original, carried on into the new part
            d.rectangle((0, 420, 1000, 500), fill=(200, 30, 30))
        if new_has_red:
            d.rectangle((60, 180, 170, 300), fill=(200, 30, 30))
        return img

    def check(self, img, things=("red chair",)):
        from app.checks.marks import Marks
        from app.checks.run import Request, check_repeats
        with mock.patch.object(m, "find_things", side_effect=self.red_things), \
                mock.patch.object(m, "image_vector", side_effect=self.colour_vector):
            return check_repeats(img, Request(keep_box=(0.4, 0, 1, 1), things=list(things)), FakeStore(),
                                 Marks().get("repeats", "painted"))

    def test_a_copy_of_a_one_of_a_kind_thing_fails(self):
        """A red chair that appears once in the original, copied into the new part: fails, and says where"""
        res = self.check(self.picture(new_has_red=True, original_reds=1))
        self.assertFalse(res["ok"], res)
        self.assertIn("red chair", res["why"])
        self.assertLess(res["found"][0]["where"][0][2], 400)   # the copy is in the new part

    def test_a_plain_extension_passes(self):
        """New part with only the background: passes"""
        self.assertTrue(self.check(self.picture(new_has_red=False, original_reds=1))["ok"])

    def test_a_thing_the_original_already_repeats_may_come_back(self):
        """The original already has three red chairs in a row: one more in the new part is fine"""
        self.assertTrue(self.check(self.picture(new_has_red=True, original_reds=3))["ok"])

    def test_a_thing_cut_by_the_join_may_be_completed(self):
        """A red chair on both sides of the join (completed, not copied): passes"""
        self.assertTrue(self.check(self.picture(new_has_red=False, original_reds=0, red_by_join=True))["ok"])

    def test_a_part_of_the_place_carries_on(self):
        """Something as wide as the place (a floor, mountains) carries on into the new part: passes"""
        self.assertTrue(self.check(self.picture(new_has_red=False, original_reds=0, big_red=True))["ok"])

    def test_skipped_when_the_words_name_nothing(self):
        res = self.check(self.picture(new_has_red=True, original_reds=1), things=())
        self.assertIsNone(res["ok"], res)   # skipped: says why, fails nothing

    def test_things_come_from_the_pictures_own_words(self):
        from app.checks.run import things_in
        self.assertEqual(things_in("a made-up cosy reading room with a green armchair, a standing lamp and a bookshelf, "
                                   "no people"), ["reading room", "green armchair", "standing lamp", "bookshelf"])


class PlaceKeptTests(unittest.TestCase):
    def test_a_restyle_in_a_different_place_fails_even_with_a_similar_layout(self):
        """Same layout but the place around the people changed (a train turned into a street): the check fails"""
        import numpy as np
        from app.checks.marks import Marks
        from app.checks.run import Request, check_layout_kept
        d = Path(tempfile.mkdtemp())
        src = d / "made_up.png"
        base = Image.new("RGB", (400, 300), (90, 120, 160))
        base.paste((230, 200, 60), (150, 80, 260, 280))    # a made-up figure in the middle
        base.paste((30, 40, 50), (0, 0, 400, 50))
        base.save(src)
        img = base.copy()
        mark = Marks().get("layout_kept", "realistic")
        a, b = np.array([1.0, 0.0]), np.array([0.75, (1 - 0.75 ** 2) ** 0.5])
        with mock.patch.object(m, "image_vector", side_effect=[a, b]):
            res = check_layout_kept(img, Request(source=str(src)), FakeStore(), mark)
        self.assertFalse(res["ok"])
        self.assertIn("place changed", res["why"])
        with mock.patch.object(m, "image_vector", side_effect=[a, a]):
            self.assertTrue(check_layout_kept(img, Request(source=str(src)), FakeStore(), mark)["ok"])


class StyleKindTests(unittest.TestCase):
    """Vyru's own styles are known by name; any other style is placed by what its words mean (no list of names)"""

    def tearDown(self):
        from app.checks import marks
        marks.style_meaning(None)

    def test_own_styles_and_measured_ones(self):
        from app.checks import marks
        from app import modelcards
        self.assertEqual(marks.family("manhwa"), "drawn")
        self.assertEqual(marks.family("realistic"), "realistic")
        self.assertEqual(modelcards.family("manhwa"), "anime")
        self.assertEqual(marks.family("cinematic film still"), "drawn")   # nothing to measure with yet
        asked = []
        def meaning(words):
            asked.append(words)
            return "realistic" if "film" in words else "painted"
        marks.style_meaning(meaning)
        self.assertEqual(marks.family("Cinematic film still"), "realistic")
        self.assertEqual(modelcards.family("gouache"), "painted")
        self.assertEqual(marks.family("gouache"), "drawn")
        marks.family("cinematic film still")
        self.assertEqual(asked, ["cinematic film still", "gouache"])   # each style measured once

    def test_style_kind_of_uses_one_sentence_per_kind(self):
        import numpy as np
        def vectors(texts, store):
            out = []
            for t in texts:
                v = np.array([1.0 if ("photo" in t) else 0.1, 1.0 if "anime" in t else 0.1, 0.1, 0.1])
                out.append(v / np.linalg.norm(v))
            return np.array(out)
        with mock.patch.object(m, "text_vectors", side_effect=vectors):
            self.assertEqual(m.style_kind_of("a 35mm photo", FakeStore()), "realistic")
            self.assertEqual(m.style_kind_of("90s anime screencap", FakeStore()), "anime")


class FaceLikenessTests(unittest.TestCase):
    def test_a_face_and_its_mirror_together(self):
        """The face vector is the face and its mirror image together (a steadier likeness)"""
        import numpy as np
        seen = []

        class Sess:
            def get_inputs(self):
                return [type("I", (), {"name": "input.1"})()]

            def run(self, _, feeds):
                x = feeds["input.1"]
                seen.append(x.shape)
                return [np.array([[x[0, 0, 0, :5].mean(), x[0, 0, 0, -5:].mean(), 1.0]])]

        class Store:
            def session(self, name):
                return Sess()
        img = Image.new("RGB", (200, 200), "white")
        img.paste((0, 0, 0), (0, 0, 60, 200))   # a dark left side
        kps = [[70, 80], [130, 80], [100, 110], [75, 140], [125, 140]]
        v = m.face_vector(img, kps, Store())
        self.assertEqual(seen, [(1, 3, 112, 112), (1, 3, 112, 112)])
        self.assertAlmostEqual(float(np.linalg.norm(v)), 1.0, places=5)
        self.assertAlmostEqual(float(v[0]), float(v[1]), places=5)   # mirrored halves even out
