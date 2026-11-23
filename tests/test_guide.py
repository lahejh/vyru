"""Gemma guide — asks instead of guessing, fixed action list, templates."""
import json
import unittest

from app.blocks import REGISTRY
from app.guide.actions import Action, ActionList, BadParams, InventedAction
from app.guide.gemma import parse_json
from app.guide.planner import (YOU_CHOOSE, PlanNotReady, answer, build_plan, check_value, confirm_guess, parse_size,
                               pick_template)
from app.guide.templates import TemplateError, load_templates, parse_template
from tests.helpers import REPO, AppTestCase

TEMPLATES = load_templates(REPO / "templates", REGISTRY)


class NoSilentGuessTests(unittest.TestCase):
    def setUp(self):
        self.t = TEMPLATES["scene_from_description"]

    def test_only_what_you_said_is_filled(self):
        """Gemma may fill in only what you actually said; the rest becomes questions"""
        text = "a made-up fox reading in a library, manhwa style"
        plan = build_plan(self.t, text, {"filled": {
            "scene": {"value": "a fox reading", "quote": "a made-up fox reading in a library"},
            "style": {"value": "manhwa", "quote": "manhwa style"}}})
        self.assertEqual(plan.values["scene"].source, "stated")
        self.assertEqual(plan.values["scene"].value, "a made-up fox reading in a library")  # your words, not Gemma's
        self.assertEqual(plan.values["style"].value, "manhwa")
        self.assertEqual(plan.audit(), [])

    def test_invented_value_becomes_gemmas_guess(self):
        """A value without your words behind it shows as Gemma's guess and is asked"""
        plan = build_plan(self.t, "a made-up fox", {"filled": {
            "scene": {"value": "a made-up fox", "quote": "a made-up fox"},
            "style": {"value": "anime", "quote": "anime"}}})
        self.assertEqual(plan.values["style"].source, "guess")
        self.assertFalse(plan.values["style"].confirmed)
        self.assertEqual(plan.values["style"].to_dict()["label"], "Gemma's guess")
        self.assertIn("style", plan.open_keys())
        self.assertFalse(plan.ready)

    def test_every_gap_is_asked_or_shown_whatever_gemma_does(self):
        """Even if Gemma returns nothing or rubbish, nothing is guessed silently (audit stays empty): what has no usual
        value is asked; a cheap choice gets its usual value, shown as a chip you can change (Home review, 23 Nov 2026)"""
        for proposal in (None, {}, {"filled": "nonsense"}, {"filled": {"made_up_key": {"value": 1, "quote": "x"}}}):
            plan = build_plan(self.t, "something", proposal)
            self.assertEqual(plan.audit(), [])
            self.assertIn("scene", plan.open_keys())
            self.assertEqual(plan.values["style"].source, "default")
        self.assertEqual(plan.dropped, ["made_up_key"])
        self.assertIn("style", build_plan(self.t, "something", None, question_level="more").open_keys())

    def test_nothing_starts_until_you_say_yes(self):
        """Nothing starts until every need is settled and you say yes"""
        plan = build_plan(self.t, "x", None)
        with self.assertRaises(PlanNotReady):
            plan.approve()
        with self.assertRaises(PlanNotReady):
            plan.steps()
        answer(plan, "scene", "a made-up lighthouse")
        answer(plan, "style", "painted")
        self.assertTrue(plan.ready)
        plan.approve()
        self.assertEqual(plan.steps()[0]["params"]["prompt"], "a made-up lighthouse")

    def test_you_choose_lets_gemma_decide(self):
        """'You choose' lets Gemma decide that part, using its suggestion"""
        plan = build_plan(self.t, "x", {"suggestions": {"style": "cartoon"}}, question_level="more")
        q = next(q for q in plan.questions if q.key == "style")
        self.assertEqual(q.guess, "cartoon")
        self.assertTrue(q.to_dict()["you_choose"])
        answer(plan, "style", YOU_CHOOSE)
        self.assertEqual(plan.values["style"].value, "cartoon")
        self.assertEqual(plan.values["style"].source, "you_choose")

    def test_confirming_a_guess(self):
        """You can accept Gemma's guess as it is"""
        plan = build_plan(self.t, "fox", {"filled": {"style": {"value": "anime", "quote": "nope"}}})
        confirm_guess(plan, "style")
        self.assertEqual(plan.values["style"].source, "answered")

    def test_changing_an_answer_needs_a_fresh_yes(self):
        """Changing any answer after approval needs a fresh yes"""
        plan = build_plan(self.t, "x", None)
        answer(plan, "scene", "a")
        answer(plan, "style", "anime")
        plan.approve()
        answer(plan, "style", "painted")
        self.assertFalse(plan.approved)

    def test_choices_must_be_real_options(self):
        """An answer must be one of the picture choices"""
        plan = build_plan(self.t, "x", None)
        with self.assertRaises(ValueError):
            answer(plan, "style", "vaporwave")

    def test_fewer_questions_uses_defaults_but_never_for_costly(self):
        """'Fewer questions' uses shown defaults, but never for costly things like real sizes"""
        plan = build_plan(self.t, "x", None, question_level="fewer")
        self.assertNotIn("shape", plan.open_keys())
        self.assertEqual(plan.values["shape"].source, "default")
        furniture = build_plan(TEMPLATES["furniture_piece"], "a made-up desk", None, question_level="fewer")
        self.assertTrue({"width", "depth", "height"} <= furniture.open_keys())


class SizeTests(unittest.TestCase):
    def setUp(self):
        self.t = TEMPLATES["furniture_piece"]

    def test_size_without_unit_is_asked(self):
        """A 3D size given without a unit is asked about before anything is built"""
        text = "a made-up desk 120 wide, 60 cm deep and 75 cm tall"
        plan = build_plan(self.t, text, {"filled": {
            "what": {"value": "desk", "quote": "a made-up desk"},
            "width": {"value": "120", "quote": "120 wide"},
            "depth": {"value": "60 cm", "quote": "60 cm deep"},
            "height": {"value": "75 cm", "quote": "75 cm tall"}}})
        self.assertEqual(plan.values["depth"].value, "60 cm")
        q = next(q for q in plan.questions if q.key == "width")
        self.assertEqual(q.reason, "needs_unit")
        with self.assertRaises(ValueError):
            answer(plan, "width", "120")
        with self.assertRaises(ValueError):
            answer(plan, "width", YOU_CHOOSE)  # Gemma may never pick the unit of a real size
        answer(plan, "width", "120 cm")
        self.assertTrue(plan.ready)

    def test_size_gemma_changed_is_not_trusted(self):
        """If Gemma's number differs from yours, it's only a guess"""
        plan = build_plan(self.t, "desk 120 cm wide", {"filled": {"width": {"value": "100 cm", "quote": "120 cm"}}})
        self.assertEqual(plan.values["width"].source, "guess")

    def test_parse_size(self):
        """Sizes are read with their units: mm, cm, m, inches, feet"""
        self.assertEqual(parse_size("0.8 m"), (0.8, "m"))
        self.assertEqual(parse_size("30in"), (30.0, "in"))
        self.assertEqual(parse_size("120"), (120.0, None))


class RangeAndNumberTests(unittest.TestCase):
    def setUp(self):
        self.need = {n.key: n for n in TEMPLATES["write_chapters"].needs}

    def test_ranges_read_the_way_people_and_gemma_write_them(self):
        """Word ranges are read with words after them, thousands separators, 'to' or 'between ... and'"""
        u = "write 3 chapters of my story, about 2,000 to 2,500 words each"
        for value in ("2000-2500", "2000 to 2500 words", "2,000-2,500", "between 2000 and 2500", [2000, 2500],
                      {"min": 2500, "max": 2000}):
            self.assertEqual(check_value(self.need["words"], value, "about 2,000 to 2,500 words each", u),
                             ("2000-2500", None), value)

    def test_range_not_in_your_words_is_only_a_guess(self):
        """A range Gemma made up (not in your words) is never taken as stated"""
        u = "write 3 chapters, long ones"
        self.assertEqual(check_value(self.need["words"], "2000-2500", "long ones", u)[1], "unsupported")
        self.assertEqual(check_value(self.need["words"], "long", "long ones", u)[1], "invalid")

    def test_answers_are_tidied(self):
        """Your answers to a range or a number are read the same forgiving way"""
        plan = build_plan(TEMPLATES["write_chapters"], "write some chapters", {"filled": {}})
        answer(plan, "words", "2,000 to 2,500 words")
        answer(plan, "count", "three")
        self.assertEqual((plan.values["words"].value, plan.values["count"].value), ("2000-2500", 3))
        with self.assertRaises(ValueError):
            answer(plan, "words", "long ones")

    def test_bare_number_quote(self):
        """Gemma quoting just "3" counts only when 3 is in your words exactly once"""
        self.assertEqual(check_value(self.need["count"], 3, "3", "write 3 chapters"), (3, None))
        self.assertEqual(check_value(self.need["count"], 3, "3", "write 3 chapters for part 3")[1], "unsupported")
        self.assertEqual(check_value(self.need["count"], 4, "4", "write 3 chapters")[1], "unsupported")

    def test_numbers_written_as_words(self):
        """'three chapters' counts as you saying 3; a different number is not"""
        u = "write three chapters"
        self.assertEqual(check_value(self.need["count"], 3, "three chapters", u), (3, None))
        self.assertEqual(check_value(self.need["count"], 4, "three chapters", u)[1], "unsupported")


class TemplatePickTests(unittest.TestCase):
    def test_invented_template_falls_back_to_closest(self):
        """If Gemma names a template that doesn't exist, Vyru offers the closest few"""
        tid, close = pick_template("make a webtoon chapter", "comic_maker_9000", TEMPLATES)
        self.assertIsNone(tid)
        self.assertEqual(close[0], "webtoon_chapter")
        self.assertEqual(pick_template("x", "fix_a_spot", TEMPLATES)[0], "fix_a_spot")


class TemplateFileTests(unittest.TestCase):
    def test_every_template_is_valid(self):
        """Every template has a needs list with questions, known blocks and known checks"""
        self.assertGreaterEqual(len(TEMPLATES), 9)
        for t in TEMPLATES.values():
            self.assertTrue(t.needs and t.steps, t.id)
            self.assertTrue(all(n.question for n in t.needs), t.id)

    def test_every_group_has_a_template(self):
        """Comics, characters, images, edits, video, audio, writing, 3D and export each have a template"""
        groups = {t.group for t in TEMPLATES.values()}
        self.assertTrue({"Comics", "Characters", "Images", "Edits", "Video", "Audio", "Writing", "3D design",
                         "Export"} <= groups)

    def test_broken_templates_are_refused(self):
        """A template using an unknown block, kind or placeholder is refused"""
        base = json.loads((REPO / "templates" / "scene_from_description.json").read_text())
        for change in ({"steps": [{"name": "x", "block": "no.such", "params": {}}]},
                       {"needs": [{"key": "a", "label": "A", "kind": "colour", "question": "?"}]},
                       {"steps": [{"name": "x", "block": "comfy.workflow", "params": {"prompt": "{nope}"}}]},
                       {"checks": ["vibes"]}):
            with self.assertRaises(TemplateError):
                parse_template({**base, **change}, blocks=REGISTRY)


class ActionListTests(unittest.TestCase):
    def setUp(self):
        self.al = ActionList()
        self.calls = []
        self.al.add(Action("set_music_volume", "Change music volume.", {"level": "number"},
                           lambda level: self.calls.append(level)))
        self.al.add(Action("delete_project", "Delete a project.", {"project": "id"}, lambda project: None,
                           confirm=True))

    def test_invented_action_caught_never_run(self):
        """An invented tool name (Gemma's known quirk) is caught and never run"""
        with self.assertRaises(InventedAction) as cm:
            self.al.run({"action": "generate_image", "params": {}})
        self.assertEqual(self.calls, [])
        with self.assertRaises(InventedAction) as cm:
            self.al.run({"action": "music_volume_down"})
        self.assertIn("set_music_volume", cm.exception.close)

    def test_bad_settings_refused(self):
        """Wrong or extra settings on a real action are refused"""
        for call in ({"action": "set_music_volume", "params": {"level": "loud"}},
                     {"action": "set_music_volume", "params": {"level": 3, "x": 1}},
                     {"action": "set_music_volume", "params": {}}):
            with self.assertRaises(BadParams):
                self.al.run(call)

    def test_costly_actions_ask_first(self):
        """Actions like deleting ask for a yes before they run"""
        self.assertTrue(self.al.run({"action": "delete_project", "params": {"project": "p1"}})["needs_confirm"])


class JsonTests(unittest.TestCase):
    def test_reads_json_wrapped_in_prose(self):
        """Gemma's JSON is read even when wrapped in words or code fences"""
        self.assertEqual(parse_json('Sure!\n```json\n{"a": 1}\n```'), {"a": 1})
        self.assertIsNone(parse_json("no json here"))


def scripted_gemma(body):
    """A stand-in Gemma: picks the scene template and fills in only the fox."""
    data = json.loads(body["prompt"])
    if "templates" in data:
        return json.dumps({"template": "scene_from_description"})
    if "suggest_for" in data:
        return json.dumps({"value": "75 cm" if data["suggest_for"]["unit_needed"] else "painted"})
    if "actions" in data:
        return json.dumps({"action": "make_it_pop", "params": {}})  # invented on purpose
    return json.dumps({"filled": {"scene": {"value": "fox", "quote": "a made-up fox"}},
                       "suggestions": {"style": "painted"}})


class GuideEndToEndTests(AppTestCase):
    ollama_responder = staticmethod(scripted_gemma)

    def test_words_to_plan_with_questions(self):
        """Your words become a plan; what you didn't say comes back as questions"""
        plan = self.app.guide.plan("a made-up fox in the snow")
        self.assertEqual(plan.template.id, "scene_from_description")
        self.assertEqual(plan.values["scene"].value, "a made-up fox")
        self.assertEqual(plan.values["style"].source, "default")   # a cheap choice: the usual, shown as a chip
        self.assertEqual(self.ollama.still_loaded(), [])  # Gemma freed the card

    def test_you_choose_asks_gemma_when_it_has_no_suggestion(self):
        """'You choose' with no suggestion yet asks Gemma for one, sizes with their unit"""
        plan = self.app.guide.plan("a made-up fox in the snow")
        plan.suggestions.clear()
        plan.suggestions["style"] = self.app.guide.suggest(plan, "style")
        answer(plan, "style", YOU_CHOOSE)
        self.assertEqual(plan.values["style"].value, "painted")

    def test_invented_action_retried_then_offers_choices(self):
        """An invented action is retried once, then Vyru offers real actions instead"""
        out = self.app.guide.action("make it pop")
        self.assertTrue(out["unclear"])
        self.assertTrue(self.app.log.find("guide_invented_action"))


if __name__ == "__main__":
    unittest.main()
