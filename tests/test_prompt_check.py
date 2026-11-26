"""The prompt check (agreed 26 Nov 2026), from what the card test showed: every job's chain can be read end to end;
two people in one panel are repainted one side at a time with only their own words (the sailor's cap landed on
Mira); a panel's things and actions reach the repaint (a brass lantern became a cup); plain words in the shot list
(a red kite became the bird); a fairer story check (a pier on a quay was flagged); a video as long as asked (10 s
became 12.2 s). Made-up material only."""
from __future__ import annotations

import json
from pathlib import Path
from unittest import mock

from PIL import Image

from app.server import route
from tests.helpers import AppTestCase
from tests.test_templates_e2e import made_up_gemma, png


def post(app, path, body=None):
    return route(app, "POST", "/api/" + path, {}, body or {})


MIRA = {"name": "Mira", "read": {"outfit": [{"garment": "raincoat", "colour": "yellow"}, {"garment": "jeans", "colour": "dark"}],
                                 "hair": ["short teal hair"]}}
OREN = {"name": "Oren", "read": {"outfit": [{"garment": "wool cap", "colour": "navy"}, {"garment": "sweater", "colour": "navy"}],
                                 "hair": ["white hair"]}}


class TwoPeopleTests(AppTestCase):
    def test_each_side_is_repainted_with_only_its_own_words(self):
        from app.story import engine
        self.comfy.image_bytes = png((832, 640))
        f = self.root / "made-up-panel.png"
        f.write_bytes(png((832, 640)))
        p = {"cards": [MIRA, OREN], "panel": {"characters": ["Mira", "Oren"], "setting": "Made-up quay",
                                               "placement": {"Mira": {"position": "right"}, "Oren": {"position": "left"}}},
             "tags": "masterpiece, short teal hair, wool cap", "negative": "worst quality", "style": 1.0}
        boxes = [{"box": (40, 60, 360, 620)}, {"box": (450, 50, 800, 630)}]
        sent = []
        ctx = mock.Mock()
        ctx.app = self.app
        with mock.patch("app.checks.measures.people_drawn", return_value=boxes), \
                mock.patch("app.blocks.run_comfy", side_effect=lambda c, g, **kw: (sent.append(kw), ([str(f)], {}))[1]):
            got, sides = engine.repaint_sides(ctx, [str(f)], p, [], 41, self.root / "work")
        self.assertEqual([s["name"] for s in sides], ["Oren", "Mira"], "left to right as the plan places them")
        mira = next(k for k, s in zip(sent, sides) if s["name"] == "Mira")
        self.assertIn("navy wool cap", mira["negative"])
        self.assertNotIn("wool cap", mira["prompt"])
        oren = next(k for k, s in zip(sent, sides) if s["name"] == "Oren")
        self.assertIn("yellow raincoat", oren["negative"])

    def test_with_one_or_three_people_found_the_panel_stays_as_drawn(self):
        from app.story import engine
        f = self.root / "made-up-panel.png"
        f.write_bytes(png((640, 640)))
        p = {"cards": [MIRA, OREN], "panel": {}, "tags": "x", "negative": "y", "style": 1.0}
        ctx = mock.Mock()
        ctx.app = self.app
        with mock.patch("app.checks.measures.people_drawn", return_value=[{"box": (0, 0, 10, 10)}]):
            got, sides = engine.repaint_sides(ctx, [str(f)], p, [], 41, self.root / "work")
        self.assertEqual((got, sides), ([str(f)], []))


class PromptWordsTests(AppTestCase):
    def test_a_panels_things_and_actions_reach_the_repaint(self):
        from app.story.tags import panel_tags
        pos, _ = panel_tags({"shot": "medium", "setting": "Made-up quay", "read": {"things": ["brass lantern"],
                                                                                    "doing": ["reaching out"]}}, [])
        self.assertIn("(brass lantern:1.2)", pos)
        self.assertIn("(reaching out:1.2)", pos)

    def test_the_panel_reading_asks_for_things_in_plain_words(self):
        from app.story.reader import PANEL_SYSTEM
        self.assertIn("things", PANEL_SYSTEM)
        self.assertIn("can't be read two ways", PANEL_SYSTEM)

    def test_the_shot_list_names_things_plainly(self):
        src = (Path(__file__).resolve().parents[1] / "app" / "video_blocks.py").read_text(encoding="utf-8")
        self.assertIn("a red toy kite on a string, not a red kite", src)
        self.assertIn("no new characters or animals", src)

    def test_the_story_check_leaves_fitting_background_alone(self):
        from app.story.prompts import check_messages
        text = json.dumps(check_messages({"setting": "quay", "action": "made-up"}, []))
        self.assertIn("a pier on a quay", text)
        self.assertIn("one person's hat on another", text)


class LengthAndChainTests(AppTestCase):
    ollama_responder = staticmethod(made_up_gemma)

    def test_a_video_is_cut_to_the_length_asked_and_its_chain_reads_end_to_end(self):
        from app import media
        self.comfy.image_bytes = png()
        seen = {}
        real = media.join_clips

        def join(app, clips, out, work, width=None, height=None, lengths=None):
            seen["lengths"] = lengths
            return real(app, clips, out, work, width, height, lengths)
        with mock.patch.object(media, "join_clips", side_effect=join):
            jid = self.app.jobs.create("made-up video", [{"name": "Video", "block": "video.long", "params": {
                "description": "a made-up kite over a field", "seconds": 7, "style": "cartoon", "checks": [], "poll": 0.02}}],
                "heavy", start_now=True)
            self.app.runner.run_next()
        job = self.app.jobs.get(jid)
        self.assertEqual(job["state"], "done", job.get("error_plain"))
        self.assertAlmostEqual(sum(seen["lengths"]), 7, delta=0.01)
        from app.chain import job_chain
        text = job_chain(self.app, jid)
        self.assertIn("shots used", text)
        self.assertIn("prompt (", text)
        self.assertIn("motion prompt", text)


class PlaceAndCrowdTests(AppTestCase):
    def test_the_place_goes_in_words_the_model_knows(self):
        from app.story.tags import panel_tags
        from app.story.reader import PANEL_SYSTEM
        self.assertIn("place", PANEL_SYSTEM)
        pos, _ = panel_tags({"setting": "The Quay, Evening", "read": {"place": ["harbor", "stone pier", "dusk"]}}, [])
        self.assertIn("(harbor:1.1)", pos)
        self.assertIn("(stone pier:1.1)", pos)

    def test_a_crowd_panel_isnt_counted(self):
        src = (Path(__file__).resolve().parents[1] / "app" / "story" / "engine.py").read_text(encoding="utf-8")
        self.assertIn('people=None if (panel.get("read") or {}).get("crowd")', src)


class ShotListKnowsWhoTests(AppTestCase):
    asked = []

    @staticmethod
    def responder(body):
        fmt = body.get("format")
        if isinstance(fmt, dict) and set(fmt.get("properties", {})) == {"shots"}:
            ShotListKnowsWhoTests.asked.append(body)
        return made_up_gemma(body)
    ollama_responder = responder

    def test_the_shot_list_is_told_who_she_is(self):
        self.comfy.image_bytes = png()
        f = self.root / "made-up-sheet.png"
        f.write_bytes(png((64, 64)))
        cid = self.app.library.add("character", "Made-up Mira", data={"card": {"name": "Made-up Mira", "look": "short teal hair",
                                                                                "outfit": "a yellow raincoat and dark jeans"},
                                                                       "state": "ready", "style": "manhwa"})
        self.app.library.set_files(cid, "sheet", [str(f)])
        jid = self.app.jobs.create("made-up video", [{"name": "Video", "block": "video.long", "params": {
            "description": "she walks along the made-up quay holding a lantern", "seconds": 10, "style": "manhwa",
            "characters": [cid], "checks": [], "poll": 0.02}}], "heavy", start_now=True)
        self.app.runner.run_next()
        body = ShotListKnowsWhoTests.asked[-1]
        text = json.dumps(body["messages"], ensure_ascii=False)
        self.assertIn("Made-up Mira", text)
        self.assertIn("dark jeans", text)
        self.assertIn("never describe their clothes", text)


class LessonTests(AppTestCase):
    """Gemma's lesson (the doc of 26 Nov 2026) is in her instructions where she plans, storyboards and splits shots."""

    def test_the_lesson_reaches_the_storyboard_the_shot_list_and_the_planner(self):
        from app.guide.gemma import PLAN_SYSTEM
        from app.guide.lesson import EXAMPLES, HABITS, picture_lesson
        from app.story.prompts import script_messages
        self.assertEqual(len(EXAMPLES), 5)
        self.assertIn("never guess", HABITS)
        self.assertIn("red toy kite", picture_lesson())
        msgs = json.dumps(script_messages({"title": "x"}, [{"name": "Mira"}], 1, "t", "made-up text", 3, 4), ensure_ascii=False)
        self.assertIn("harbor, stone pier, dusk", msgs)
        self.assertIn("a crowd in dark coats", msgs)
        self.assertIn("latest", PLAN_SYSTEM)
        src = (Path(__file__).resolve().parents[1] / "app" / "video_blocks.py").read_text(encoding="utf-8")
        self.assertIn("examples_text()", src)
