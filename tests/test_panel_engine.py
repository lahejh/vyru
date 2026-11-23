"""Model cards and picking, the character prompt rules, and the webtoon panel engine (Anima + Nova, 22 Nov 2026)."""
import json
import tempfile
import unittest
from pathlib import Path

from PIL import Image

from app import modelcards
from app.graphs import NOVA_CKPT, anima_layout, nova_repaint
from app.story import tags
from app.server import route

from .helpers import AppTestCase
from .test_story import StoryTestCase


def install(app, *card_ids):
    """Empty made-up files with the cards' names in a made-up ComfyUI models folder."""
    d = Path(tempfile.mkdtemp(prefix="vyru-models-"))
    for cid in card_ids:
        for f in modelcards.card(cid).files:
            (d / "diffusion_models").mkdir(exist_ok=True)
            (d / "diffusion_models" / f).write_bytes(b"made-up")
    app.settings.set("comfy_models_dir", str(d))
    app.apply_settings()
    return d


class ModelCardTests(AppTestCase):
    def test_rules_pick_the_chain_for_webtoon_panels_and_say_why(self):
        """Anima + Nova for anime panels when both are installed; MOSS when they aren't; the reason is given"""
        install(self.app, "moss")
        got = modelcards.choose(self.app, "panel", "manhwa")
        self.assertEqual(got["id"], "moss")
        install(self.app, "moss", "anima", "nova")
        got = modelcards.choose(self.app, "panel", "manhwa")
        self.assertEqual(got["id"], "anima_nova")
        self.assertIn("Anima", got["why"])
        self.assertEqual([o["id"] for o in got["options"]], ["anima_nova", "nova", "moss"])

    def test_your_pick_then_the_locked_series_look_win_over_the_rules(self):
        """Your own pick first, then the look locked for the series"""
        install(self.app, "moss", "anima", "nova")
        self.assertEqual(modelcards.choose(self.app, "panel", "manhwa", wanted="moss")["why"], "You picked it.")
        got = modelcards.choose(self.app, "panel", "manhwa", locked="nova")
        self.assertEqual((got["id"], got["why"]), ("nova", "Locked for this series in its look test."))

    def test_a_downloaded_model_is_offered_only_after_its_quick_test(self):
        """Z-Image installed but not tested: not offered; after a passed test it is, and a look-test pick wins"""
        install(self.app, "moss", "zimage")
        self.assertEqual([o["id"] for o in modelcards.choose(self.app, "picture", "realistic")["options"]], ["moss"])
        modelcards.record_test(self.app, "zimage", True, 9.5, "made-up portrait looked right")
        self.assertIn("zimage", [o["id"] for o in modelcards.choose(self.app, "picture", "realistic")["options"]])
        self.app.settings.set("look_picks", {"picture:realistic": "zimage"})
        got = modelcards.choose(self.app, "picture", "realistic")
        self.assertEqual(got["id"], "zimage")
        self.assertIn("look test", got["why"])

    def test_gemma_chooses_only_between_level_models_from_their_cards(self):
        """Realistic pictures before a look test: Gemma picks among the level ones; an invented id is ignored"""
        install(self.app, "moss", "zimage", "klein4b")
        for cid in ("zimage", "klein4b"):
            modelcards.record_test(self.app, cid, True)
        asked = []

        def gemma(system, prompt):
            asked.append(json.loads(prompt))
            return {"pick": "zimage", "why": "Made-up: the request is a photo of a person."}
        got = modelcards.choose(self.app, "picture", "realistic", text="a made-up photo", gemma=gemma)
        self.assertEqual((got["id"], got["why"]), ("zimage", "Made-up: the request is a photo of a person."))
        self.assertEqual(len(asked[0]["cards"]), 3)
        got = modelcards.choose(self.app, "picture", "realistic", gemma=lambda s, p: {"pick": "dall-e"})
        self.assertEqual(got["id"], "moss")   # the rule's pick stands

    def test_nothing_fits_suggests_a_model_with_its_size(self):
        """No lip-sync model: no pick, and a suggestion with its size and licence (download only with your OK)"""
        install(self.app, "moss")
        got = modelcards.choose(self.app, "lipsync")
        self.assertIsNone(got["id"])
        self.assertEqual(got["suggest"]["id"], "ltx23")
        self.assertGreater(got["suggest"]["size_gb"], 1)

    def test_new_model_files_are_listed_with_comfyuis_example_workflow(self):
        """A model file no card knows is listed, with the saved ComfyUI example workflow that uses it"""
        d = install(self.app, "moss")
        (d / "diffusion_models" / "made_up_model_v1.safetensors").write_bytes(b"x")
        (self.app.paths.logs / "comfy-templates").mkdir(parents=True, exist_ok=True)
        (self.app.paths.logs / "comfy-templates" / "image_made_up.json").write_text(
            '{"nodes": [{"widgets_values": ["made_up_model_v1.safetensors"]}]}', encoding="utf-8")
        new = modelcards.new_models(self.app)
        self.assertEqual([(n["file"], n["template"]) for n in new], [("made_up_model_v1.safetensors", "image_made_up")])

    def test_models_screen_shows_every_card(self):
        """Models and updates lists every card with installed, ready and what it is good at"""
        install(self.app, "moss", "anima", "nova")
        rows = {r["id"]: r for r in route(self.app, "GET", "/api/models", {}, {})["cards"]}
        self.assertTrue(rows["anima_nova"]["ready"])
        self.assertFalse(rows["zimage"]["installed"])
        self.assertTrue(rows["zimage"]["can_download"])


class TagRuleTests(unittest.TestCase):
    """Tags come from Gemma's reading of the card (saved on it as 'read'); no word lists (23 Nov 2026)."""
    MIRA = {"name": "Mira", "appearance": "a 46-year-old woman, short silver hair with teal tips, green eyes, wearing a dark green coat",
            "read": {"gender": "f", "age": 46, "hair": ["silver hair", "short hair", "two-tone hair", "gradient hair", "teal hair"],
                     "eyes": "green eyes", "outfit": [{"garment": "coat", "colour": "dark green"}], "face": []}}
    TARO = {"name": "Taro", "appearance": "a 52-year-old man, bald on the crown of his head, wearing a navy jacket",
            "read": {"gender": "m", "age": 52, "hair": ["bald", "bald crown"], "bald_top": True,
                     "outfit": [{"garment": "jacket", "colour": "navy"}]}}

    def test_the_reading_becomes_weighted_tags_and_only_measured_drift_goes_negative(self):
        t, n = tags.character_tags(self.MIRA)
        self.assertIn("(dark green coat:1.3)", t)
        self.assertEqual(n, [])
        pos, neg = tags.panel_tags({"shot": "medium"}, [{**self.MIRA, "avoid": "teal coat"}])
        self.assertIn("teal coat", neg)

    def test_tinted_hair_ends_and_age_rules(self):
        """Over 40: the age; adult woman: mature female. No built-in content negatives (the user's decision)"""
        t, n = tags.character_tags(self.MIRA)
        for want in ("two-tone hair", "gradient hair", "teal hair", "mature female", "40s"):
            self.assertIn(want, t)
        for gone in ("young", "child", "petite"):
            self.assertNotIn(gone, n)

    def test_a_child_on_the_card_brings_the_safe_rating_and_no_sexual_content(self):
        kid = {"name": "Made-up Pip", "appearance": "a 10-year-old boy with short brown hair"}
        pos, neg = tags.panel_tags({"shot": "medium"}, [kid])
        self.assertIn("general", pos)
        self.assertIn("nsfw", neg)
        pos, neg = tags.panel_tags({"shot": "medium"}, [self.MIRA])
        self.assertNotIn("nsfw", neg)
        self.assertNotIn("general", pos.split(", "))
        self.assertIn("safe", tags.anima_sentences("Pip waves.", [kid]))
        self.assertNotIn("safe", tags.anima_sentences("Mira waves.", [self.MIRA]))
        self.assertEqual(tags.style_weight([self.MIRA]), 0.5)

    def test_bald_crown_in_both_prompts_and_back_views_hide_the_face(self):
        t, _ = tags.character_tags(self.TARO, back_view=True)
        self.assertIn("bald crown", t)
        self.assertIn("face not visible", t)
        self.assertNotIn("green eyes", tags.character_tags(dict(self.MIRA), back_view=True)[0])
        s = tags.anima_sentences("Taro waits.", [self.TARO], {"placement": {"Taro": {"facing": "away"}}})
        self.assertIn("bald on top of the head", s)
        self.assertIn("face not visible", s)

    def test_panel_tags_count_people_and_name_the_shot(self):
        pos, neg = tags.panel_tags({"shot": "wide", "setting": "a made-up harbour"}, [self.MIRA, self.TARO])
        self.assertIn("1girl, 1boy, wide shot", pos)
        pos, neg = tags.panel_tags({"shot": "wide", "setting": "a made-up harbour"}, [])
        self.assertIn("no humans", pos)


class PanelGraphTests(unittest.TestCase):
    def test_nova_repaint_takes_the_layout_then_four_style_panels_averaged(self):
        """Inputs in order (layout, style 1-4); IP-Adapter 'style transfer precise', averaged; brightness 1.08"""
        g = nova_repaint(style_refs=4, hires=1.5)
        loads = [k for k, n in g.items() if n["class_type"] in ("LoadImage", "LoadImageMask")]
        self.assertEqual([g[k]["_meta"]["title"] for k in loads],
                         ["Layout", "Style reference 1", "Style reference 2", "Style reference 3", "Style reference 4"])
        ip = next(n for n in g.values() if n["class_type"] == "IPAdapterAdvanced")
        self.assertEqual((ip["inputs"]["weight_type"], ip["inputs"]["combine_embeds"]), ("style transfer precise", "average"))
        self.assertEqual(sum(1 for n in g.values() if n["class_type"] == "ImageBatch"), 3)
        self.assertEqual(sum(1 for n in g.values() if n["class_type"] == "KSampler"), 2)   # repaint + hires
        self.assertEqual(next(n for n in g.values() if n["class_type"] == "AdjustBrightness")["inputs"]["factor"], 1.08)
        rep = next(n for n in g.values() if n["_meta"]["title"] == "Repaint")["inputs"]
        self.assertEqual((rep["steps"], rep["cfg"], rep["sampler_name"], rep["denoise"]), (28, 5.5, "euler_ancestral", 0.6))
        self.assertEqual(next(n for n in g.values() if n["class_type"] == "CheckpointLoaderSimple")["inputs"]["ckpt_name"],
                         NOVA_CKPT)

    def test_fight_repaint_has_pose_and_mask(self):
        """A two-person fight: pose (ControlNet 0.9, ends at 0.8) and a mask so only one side is repainted"""
        g = nova_repaint(style_refs=1, pose=True, mask=True, denoise=0.9, style=0.4)
        cn = next(n for n in g.values() if n["class_type"] == "ControlNetApplyAdvanced")["inputs"]
        self.assertEqual((cn["strength"], cn["end_percent"]), (0.9, 0.8))
        self.assertTrue(any(n["class_type"] == "SetLatentNoiseMask" for n in g.values()))
        loads = [n["_meta"]["title"] for n in g.values() if n["class_type"] in ("LoadImage", "LoadImageMask")]
        self.assertEqual(loads, ["Layout", "Repaint here", "Pose", "Style reference 1"])

    def test_anima_layout_uses_the_turbo_settings(self):
        """Anima: shift 3, euler/simple, 10 steps, CFG 1; from a sketch at denoise 0.8"""
        g = anima_layout()
        k = next(n for n in g.values() if n["class_type"] == "KSampler")["inputs"]
        self.assertEqual((k["steps"], k["cfg"], k["sampler_name"], k["scheduler"]), (10, 1.0, "euler", "simple"))
        self.assertEqual(next(n for n in g.values() if n["class_type"] == "ModelSamplingAuraFlow")["inputs"]["shift"], 3.0)
        g = anima_layout(from_sketch=True)
        self.assertEqual(next(n for n in g.values() if n["class_type"] == "KSampler")["inputs"]["denoise"], 0.8)


class PanelEngineTests(StoryTestCase):
    def test_chapter_drawn_in_stages_two_versions_each_with_picks_sheets_and_reader_page(self):
        """With Anima and Nova installed: every layout first, then the card is freed, then every repaint; two
        versions per panel (seeds 41 and 42), none overwritten; picks file, contact sheets, reader page"""
        from app.story import engine
        install(self.app, "moss", "anima", "nova")
        self.write_one()
        self.store.update_story({"lengths": {"panels": "3-4"}})
        frees = self.comfy.free_calls
        job = self.run_job(route(self.app, "POST", f"/api/projects/{self.pid}/chapters/1/webtoon", {},
                                 {"style": "manhwa"})["job"])
        drawn = next(st for st in job["steps"] if st["block"] == "comic.draw_panels")
        self.assertEqual(drawn["result"]["model"], "Anima layout + Nova repaint")
        sb = self.store.storyboard(1)
        n = len(sb["panels"])
        kinds = ["layout" if any(x["class_type"] == "UNETLoader" for x in g.values()) else "repaint"
                 for g in self.comfy.prompts.values()]
        self.assertEqual(kinds[:2 * n], ["layout"] * (2 * n))
        self.assertEqual(kinds[2 * n:4 * n], ["repaint"] * (2 * n))
        self.assertGreater(self.comfy.free_calls, frees)
        for p in sb["panels"]:
            self.assertEqual([v["seed"] for v in p["versions"]][:2], [41, 42])
        files = [v["file"] for p in sb["panels"] for v in p["versions"]]
        self.assertEqual(len(files), len(set(files)))
        folder = Path(self.store.root).parent
        picks = json.loads((folder / "panels" / "chapter-0001" / "picks.json").read_text(encoding="utf-8"))
        self.assertEqual(len(picks["picks"]), n)
        engine.pick(self.store, folder, 1, 0, 1)
        picks = json.loads((folder / "panels" / "chapter-0001" / "picks.json").read_text(encoding="utf-8"))
        self.assertEqual((picks["picks"][0]["version"], picks["picks"][0]["picked_by_you"]), (2, True))
        sheets = engine.contact_sheets(self.store, folder, 1)
        self.assertTrue(sheets and sheets[0].is_file())
        export = job["steps"][-1]["result"]
        page = Path(export["reader_page"])
        self.assertIn("max-width:390px", page.read_text(encoding="utf-8"))
        self.assertIn("parts/001.jpg", page.read_text(encoding="utf-8"))
        with Image.open(export["phone"]) as im:
            self.assertEqual(im.width, 390)
        view = route(self.app, "GET", f"/api/projects/{self.pid}/chapters/1/webtoon", {}, {})
        self.assertEqual(view["reader_page"], str(page))
        self.assertEqual(len(view["review"][0]["versions"]), 2)
        route(self.app, "POST", f"/api/projects/{self.pid}/chapters/1/pick", {}, {"panel": 1, "version": 1})
        self.assertTrue(self.store.storyboard(1)["panels"][1]["picked"])
        self.assertTrue(route(self.app, "GET", f"/api/projects/{self.pid}/chapters/1/sheets", {}, {})["sheets"])
        # the chapter review's buttons: draw another version of one panel, letter the chapter with your picks
        again = route(self.app, "POST", f"/api/projects/{self.pid}/chapters/1/redraw", {}, {"panel": 1})
        step = self.app.jobs.get(again["job"])["steps"][0]
        self.assertEqual((step["block"], step["params"]["only"]), ("comic.draw_panels", [1]))
        letter = route(self.app, "POST", f"/api/projects/{self.pid}/chapters/1/letter", {}, {})
        self.assertEqual(self.app.jobs.get(letter["job"])["steps"][0]["block"], "export.webtoon")
        tagged = [g for g in self.comfy.prompts.values() if any(x["class_type"] == "CheckpointLoaderSimple"
                                                                 for x in g.values())]
        text = json.dumps(tagged[0])
        self.assertIn("1girl", text)
        self.assertIn("(blue coat:1.3)", text)

    def test_a_redo_adds_a_version_with_the_next_seed(self):
        """Redrawing a panel keeps its versions and adds one with seed 43"""
        install(self.app, "moss", "anima", "nova")
        self.write_one()
        self.store.update_story({"lengths": {"panels": "3-4"}})
        self.run_job(route(self.app, "POST", f"/api/projects/{self.pid}/chapters/1/webtoon", {}, {"style": "manhwa"})["job"])
        before = len(self.store.storyboard(1)["panels"][0]["versions"])
        self.run_job(self.app.jobs.create("Redo", [{"name": "Draw", "block": "comic.draw_panels",
                                                    "params": {"project": self.pid, "chapter": 1, "only": [0]}}],
                                          "heavy", project_id=self.pid))
        p = self.store.storyboard(1)["panels"][0]
        self.assertEqual(len(p["versions"]), before + 1)
        self.assertGreaterEqual(p["versions"][-1]["seed"], 43)


class SpecialPanelTests(StoryTestCase):
    def setUp(self):
        super().setUp()
        install(self.app, "moss", "anima", "nova")
        self.write_one()
        self.store.update_story({"lengths": {"panels": "3-4"}})
        self.run_job(route(self.app, "POST", f"/api/projects/{self.pid}/chapters/1/webtoon", {}, {"style": "manhwa"})["job"])

    def redraw(self, change):
        def fn(sb):
            sb["panels"][0].update(change)
            return sb
        self.store.update_storyboard(1, fn)
        before = len(self.comfy.prompts)
        self.run_job(self.app.jobs.create("Redo", [{"name": "Draw", "block": "comic.draw_panels",
                                                    "params": {"project": self.pid, "chapter": 1, "only": [0]}}],
                                          "heavy", project_id=self.pid))
        return list(self.comfy.prompts.values())[before:]

    def test_a_fight_is_posed_then_each_side_repainted_alone(self):
        """Stick figures (ControlNet 0.9 to 0.8), then two masked repaints at 0.9, each with one person's words"""
        cast = self.store.cast()
        cast.append({"name": "Oro", "appearance": "a 30-year-old man with a shaved head, wearing a grey vest"})
        self.store.write_json("cast.json", cast)
        graphs = self.redraw({"characters": ["Mira", "Oro"], "action": "Mira punches Oro, who blocks.",
                              "placement": {"Mira": {"position": "left"}, "Oro": {"position": "right"}}})
        first = graphs[0]
        cn = next(n for n in first.values() if n["class_type"] == "ControlNetApplyAdvanced")["inputs"]
        self.assertEqual((cn["strength"], cn["end_percent"]), (0.9, 0.8))
        masked = [g for g in graphs if any(n["class_type"] == "SetLatentNoiseMask" for n in g.values())]
        self.assertEqual(len(masked), 2)
        texts = [next(n for n in g.values() if n["_meta"]["title"] == "Positive")["inputs"]["text"] for g in masked]
        self.assertIn("red hair", texts[0])
        self.assertNotIn("red hair", texts[1])
        self.assertIn("1boy", texts[1])
        rep = next(n for n in masked[0].values() if n["_meta"]["title"] == "Repaint")["inputs"]
        self.assertEqual(rep["denoise"], 0.9)
        self.assertEqual(self.store.storyboard(1)["panels"][0]["versions"][-1]["kind"], "fight")

    def test_a_monster_is_drawn_from_words_with_a_big_hires_and_no_series_style(self):
        """A creature: no layout, no style adapter, hires 1.75x at 0.5, 'humanoid' in the negative"""
        cast = self.store.cast()
        cast.append({"name": "Grath", "appearance": "a made-up stone golem creature with four arms", "body": "four arms"})
        self.store.write_json("cast.json", cast)
        graphs = self.redraw({"characters": ["Grath"], "action": "Grath rises from the harbour."})
        g = graphs[0]
        self.assertFalse(any(n["class_type"] in ("IPAdapterAdvanced", "UNETLoader") for n in g.values()))
        scale = next(n for n in g.values() if n["class_type"] == "ImageScaleBy")["inputs"]["scale_by"]
        self.assertEqual(scale, 1.75)
        neg = next(n for n in g.values() if n["_meta"]["title"] == "Negative")["inputs"]["text"]
        self.assertIn("humanoid", neg)

    def test_exact_shapes_start_from_a_flat_sketch(self):
        """A panel with shapes: a flat sketch is drawn and Nova paints over it"""
        from app.story.engine import shapes_sketch
        img = shapes_sketch((400, 300), [{"shape": "arrow", "box": [0.1, 0.4, 0.9, 0.6], "color": "#aa2222"}])
        self.assertEqual(img.getpixel((200, 150)), (170, 34, 34))
        graphs = self.redraw({"shapes": [{"shape": "triangle", "box": [0.3, 0.2, 0.7, 0.8], "kind": "item"}],
                              "action": "A made-up arrowhead on a table."})
        g = graphs[0]
        self.assertEqual(next(n for n in g.values() if n["_meta"]["title"] == "Repaint")["inputs"]["denoise"], 0.5)
        self.assertTrue(any(n["class_type"] == "ImageScaleBy" for n in g.values()))


class TrueScaleTests(unittest.TestCase):
    HALL = {"width_m": 20, "depth_m": 30, "height_m": 9, "things": [{"name": "throne", "x": 9, "z": 26, "w": 2, "d": 1.5, "h": 2.5}]}
    ROOM = {"width_m": 3.5, "depth_m": 4, "height_m": 2.6, "things": [{"name": "bed", "x": 0.2, "z": 2.5, "w": 1.6, "d": 1.4, "h": 0.5}]}
    CAST = [{"name": "Mira", "appearance": "a 24-year-old woman"}, {"name": "Oro", "appearance": "a tall 30-year-old man"}]

    def test_heights_come_from_the_card(self):
        """180 cm and 1.65 m on the card; 'tall' as Gemma read it; a child's age"""
        from app.story.scale import height_of
        self.assertAlmostEqual(height_of({"appearance": "a made-up man, 180 cm"}), 1.8)
        self.assertAlmostEqual(height_of({"appearance": "a woman, 1.65 m tall"}), 1.65)
        self.assertGreater(height_of({"appearance": "a tall man", "read": {"height_m": 1.85}}), height_of({"appearance": "a man"}))
        self.assertLess(height_of({"appearance": "an 8-year-old boy"}), 1.4)

    def test_a_big_hall_keeps_half_the_panel_above_the_heads(self):
        """Big place: the camera is found so the heads sit in the lower half, the throne in frame, nobody hidden"""
        from app.story import scale
        got = scale.frame(self.HALL, scale.people_for({"action": "Mira walks to Oro."}, self.CAST, self.HALL))
        self.assertEqual(got["problems"], [])
        self.assertTrue(all(b[1] >= 832 * 0.5 for b in got["boxes"].values()))
        self.assertIn("throne", got["things"])

    def test_a_small_room_is_framed_chest_up_with_both_people_in(self):
        """Small room: everyone fits across, the frame cuts at the chest"""
        from app.story import scale
        got = scale.frame(self.ROOM, scale.people_for({"action": "Mira talks to Oro."}, self.CAST, self.ROOM))
        self.assertEqual(got["problems"], [])
        for b in got["boxes"].values():
            self.assertGreaterEqual(b[0], -0.02 * 1216)
            self.assertLessEqual(b[2], 1.02 * 1216)
            self.assertGreater(b[3], 832)

    def test_a_person_drawn_elsewhere_is_a_miss(self):
        """Overlay check: a layout box with no drawn person near it is a miss"""
        from app.story.scale import misses
        boxes = {"Mira": (100, 300, 200, 700), "Oro": (800, 300, 900, 700)}
        self.assertEqual(misses([(110, 310, 205, 690)], boxes), ["Oro"])


class TrueScalePanelTests(StoryTestCase):
    def test_a_wide_shot_in_a_place_with_sizes_starts_from_the_true_scale_sketch(self):
        """Confirmed place sizes: Anima starts from the sketch at 0.8, Nova keeps the pose map (0.7, ending 0.6)"""
        install(self.app, "moss", "anima", "nova")
        self.write_one()
        self.store.update_story({"lengths": {"panels": "3-4"}})
        route(self.app, "POST", f"/api/projects/{self.pid}/places", {}, {
            "name": "harbour", "width_m": 40, "depth_m": 60, "height_m": 12,
            "things": [{"name": "crane", "x": 30, "z": 40, "w": 4, "d": 4, "h": 12}]})
        self.run_job(route(self.app, "POST", f"/api/projects/{self.pid}/chapters/1/webtoon", {}, {"style": "manhwa"})["job"])

        def fn(sb):
            sb["panels"][0].update({"shot": "wide", "setting": "the made-up harbour at dusk", "characters": ["Mira"]})
            return sb
        self.store.update_storyboard(1, fn)
        before = len(self.comfy.prompts)
        self.run_job(self.app.jobs.create("Redo", [{"name": "Draw", "block": "comic.draw_panels",
                                                    "params": {"project": self.pid, "chapter": 1, "only": [0]}}],
                                          "heavy", project_id=self.pid))
        graphs = list(self.comfy.prompts.values())[before:]
        anima = graphs[0]
        self.assertTrue(any(n["_meta"]["title"] == "Sketch" for n in anima.values()))
        self.assertEqual(next(n for n in anima.values() if n["class_type"] == "KSampler")["inputs"]["denoise"], 0.8)
        cn = next(n for n in graphs[1].values() if n["class_type"] == "ControlNetApplyAdvanced")["inputs"]
        self.assertEqual((cn["strength"], cn["end_percent"]), (0.7, 0.6))
        v = self.store.storyboard(1)["panels"][0]["versions"][-1]
        self.assertTrue(self.app.library.get(v["item"])["recipe"].get("true_scale"))


class LookTestTests(StoryTestCase):
    def test_series_look_test_draws_six_moments_twice_per_model_and_locks_the_pick(self):
        """Each model draws the six moments with seeds 41 and 42 and gets a sheet; locking makes the series' panels
        use that model, with chosen test pictures as style references"""
        install(self.app, "moss", "anima", "nova")
        self.write_one()
        job = self.run_job(route(self.app, "POST", f"/api/projects/{self.pid}/look-test", {}, {"style": "manhwa"})["job"])
        res = job["steps"][0]["result"]
        self.assertEqual(res["models"], ["Anima layout + Nova repaint", "Nova Anime XL", "MOSS Image"])
        test = self.store.story()["look_test"]
        first = test["results"][0]
        self.assertEqual(len(first["files"]), 6)
        self.assertTrue(all(len(v) == 2 for v in first["files"].values()))
        refs = [first["files"]["Close-up"][0], first["files"]["Action"][1]]
        route(self.app, "POST", f"/api/projects/{self.pid}/look", {}, {"model": "nova", "style_refs": refs})
        look = self.store.story()["look"]
        self.assertEqual((look["engine"], look["locked"], len(look["style_refs"])), ("nova", True, 2))
        from app.story.engine import engine_for
        got = engine_for(self.app, self.store.story(), "manhwa")
        self.assertEqual((got["id"], got["why"]), ("nova", "Locked for this series in its look test."))

    def test_realistic_look_test_then_your_pick_is_used_for_realistic_pictures(self):
        """Z-Image and FLUX.2 klein (tested) draw six made-up scenes; your pick then draws realistic pictures and
        the result says which model and why"""
        install(self.app, "moss", "zimage", "klein4b")
        for cid in ("zimage", "klein4b"):
            modelcards.record_test(self.app, cid, True)
        job = self.run_job(route(self.app, "POST", "/api/models/look-test", {}, {})["job"])
        self.assertEqual(job["steps"][0]["result"]["models"], ["moss", "zimage", "klein4b"])
        route(self.app, "POST", "/api/models/look-pick", {}, {"model": "zimage"})
        jid = self.app.jobs.create("Draw", [{"name": "Draw", "block": "image.draw", "params": {
            "prompt": "a made-up fisherman mending a net", "style": "realistic", "checks": []}}], "standard")
        res = self.run_job(jid)["steps"][0]["result"]
        self.assertEqual(res["model"], "Z-Image Turbo")
        self.assertIn("look test", res["why"])
        last = list(self.comfy.prompts.values())[-1]
        self.assertTrue(any(n["class_type"] == "ModelSamplingAuraFlow" for n in last.values()))


if __name__ == "__main__":
    unittest.main()


class ContentRuleTests(unittest.TestCase):
    def test_no_built_in_rating_or_content_negatives(self):
        """The user's decision (23 Nov 2026): content comes from the scene's words; no built-in safe rating or
        nsfw/bodily-fluid negatives (the one rule kept is for characters under 18, tested with the age rules)"""
        from app.graphs import ANIMA_NEGATIVE, ANIMA_QUALITY, MOSS_EDIT_NEGATIVE, NOVA_NEGATIVE, NOVA_QUALITY
        from app.story.tags import panel_tags
        pos, neg = panel_tags({"shot": "close-up"}, [])
        for text in (pos, neg, ANIMA_NEGATIVE, ANIMA_QUALITY, NOVA_NEGATIVE, NOVA_QUALITY, MOSS_EDIT_NEGATIVE):
            for gone in ("nsfw", "explicit", "bodily fluids", "safe.", ", general", "liquid on face"):
                self.assertNotIn(gone, text)


class CloseUpColourTests(unittest.TestCase):
    def test_a_cream_shirt_stays_off_the_face(self):
        """A real check: '(cream shirt:1.3)' in a close-up put white drops on the face. Cream is said as beige in
        tags, and clothes in a close-up lose their extra weight"""
        from app.story.tags import panel_tags
        card = {"name": "Mira", "appearance": "a made-up 27-year-old woman with short silver hair, a dark green coat, "
                                              "a cream shirt and black trousers",
                "read": {"gender": "f", "age": 27, "outfit": [{"garment": "coat", "colour": "dark green"},
                                                               {"garment": "shirt", "colour": "cream"}, {"garment": "trousers", "colour": "black"}]}}
        close, _ = panel_tags({"shot": "close-up"}, [card])
        wide, _ = panel_tags({"shot": "full shot"}, [card])
        self.assertNotIn("cream", close + wide)
        self.assertIn("beige shirt", close)
        self.assertNotIn("(beige shirt:1.3)", close)
        self.assertIn("(beige shirt:1.3)", wide)
