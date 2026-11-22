"""Characters, style kits and LoRA — made-up characters only."""
import io
import json
import zipfile
from pathlib import Path

from PIL import Image

from app import characters as ch
from app import lora as lo
from tests.helpers import AppTestCase


def made_up_gemma(body):
    """Stand-in Gemma: answers a character card for the made-up Tavi."""
    text = json.dumps(body.get("messages") or body.get("prompt"))
    if "character cards" in text:
        return json.dumps({"name": "Tavi", "look": "a slim young man with messy teal hair and amber eyes",
                           "fixed_traits": ["teal hair"], "outfit": "a black jacket and a red scarf", "age": "20s"})
    return json.dumps({})


def png(w=1024, h=1024, colour=(200, 120, 60)) -> bytes:
    buf = io.BytesIO()
    im = Image.new("RGB", (w, h), colour)
    for x in range(0, w, 64):   # some detail, so pictures differ and aren't flat
        im.paste((x % 255, 80, 160), (x, 0, x + 8, h))
    im.save(buf, "PNG")
    return buf.getvalue()


def steps(*pairs):
    return [{"name": n, "block": b, "params": p} for n, b, p in pairs]


class CharacterFlowTests(AppTestCase):
    ollama_responder = staticmethod(made_up_gemma)

    def run_job(self, *pairs):
        jid = self.app.jobs.create("made-up", steps(*pairs), "standard")
        self.app.runner.run_next()
        job = self.app.jobs.get(jid)
        self.assertEqual(job["state"], "done", job["error_plain"])
        return job

    def make_character(self):
        self.comfy.image_bytes = png(1216, 832)
        job = self.run_job(("new", "character.create", {"description": "a made-up courier with teal hair",
                                                         "style": "manhwa", "fixed_traits": "teal hair",
                                                         "checks": [], "poll": 0.02}))
        return job["steps"][0]["result"]["character"]

    def test_card_and_four_sheet_options_wait_for_your_pick(self):
        """Gemma drafts the card, four sheet options are drawn and the character waits for your pick"""
        cid = self.make_character()
        item = self.app.library.get(cid)
        self.assertEqual(item["name"], "Tavi")
        self.assertEqual(item["data"]["state"], "choose_sheet")
        self.assertEqual(len(item["files"]["option"]), 4)
        self.assertIn("teal hair", item["data"]["card"]["fixed_traits"])
        self.assertEqual(self.ollama.still_loaded(), [])   # Gemma freed the card before drawing

    def test_finishing_makes_sheet_and_expressions_from_the_pick(self):
        """The picked option becomes the sheet; the expression sheet is drawn FROM it with MOSS image edit"""
        cid = self.make_character()
        self.run_job(("finish", "character.finish", {"character": cid, "option": 2, "checks": [], "poll": 0.02}))
        item = self.app.library.get(cid)
        self.assertEqual(item["data"]["state"], "ready")
        self.assertTrue(Path(item["files"]["sheet"][0]).is_file())
        self.assertTrue(Path(item["files"]["reference"][0]).is_file())
        graph = list(self.comfy.prompts.values())[-1]
        edit = [n for n in graph.values() if n["class_type"] == "TextEncodeMOSSImageEdit"]
        self.assertTrue(edit and "expression" in edit[0]["inputs"]["prompt"])
        self.assertIn("images.image_0", edit[0]["inputs"])

    def test_drawing_with_a_character_uses_its_sheet(self):
        """A picture with a library character is drawn from its reference sheet, and checked against it"""
        cid = self.make_character()
        self.run_job(("finish", "character.finish", {"character": cid, "option": 1, "checks": [], "poll": 0.02}))
        job = self.run_job(("draw", "image.draw", {"prompt": "Tavi waiting at a made-up bus stop", "style": "manhwa",
                                                   "characters": [cid], "checks": [], "poll": 0.02}))
        graph = list(self.comfy.prompts.values())[-1]
        enc = next(n for n in graph.values() if n["class_type"] == "TextEncodeMOSSImageEdit"
                   and "Picture 1" in n["inputs"]["prompt"])
        self.assertIn("teal hair", enc["inputs"]["prompt"])
        loads = [n for n in graph.values() if n["class_type"] == "LoadImage"]
        self.assertEqual(len(loads), 1)   # one picture per character: its sheet
        [iid] = job["steps"][0]["result"]["items"]
        self.assertEqual(self.app.library.get(iid)["recipe"]["workflow"], "moss_reference")

    def test_style_kit_from_your_frames(self):
        """A handful of frames become a style kit with its palette, used as a reference when drawing"""
        frames = []
        for k in range(3):
            f = self.root / f"frame{k}.png"
            f.write_bytes(png(800, 600, (40 * k, 100, 200)))
            frames.append(str(f))
        job = self.run_job(("kit", "style.from_frames", {"frames": frames, "name": "Made-up ink", "family": "manhwa"}))
        sid = job["steps"][0]["result"]["style_kit"]
        kit = self.app.library.get(sid)
        self.assertEqual(len(kit["files"]["sample"]), 3)
        self.assertTrue(kit["data"]["palette"][0].startswith("#"))
        self.run_job(("draw", "image.draw", {"prompt": "a made-up lighthouse", "style": "manhwa", "style_kit": sid,
                                             "checks": [], "poll": 0.02}))
        graph = list(self.comfy.prompts.values())[-1]
        enc = next(n for n in graph.values() if n["class_type"] == "TextEncodeMOSSImageEdit"
                   and "art style" in n["inputs"]["prompt"])
        self.assertIn("do not copy its content", enc["inputs"]["prompt"])

    def test_lora_package_for_a_finished_character(self):
        """The training package holds the pictures, captions without the fixed traits, and both configs"""
        cid = self.make_character()
        self.run_job(("finish", "character.finish", {"character": cid, "option": 1, "checks": [], "poll": 0.02}))
        job = self.run_job(("pack", "lora.package", {"character": cid}))
        zip_path = Path(job["steps"][0]["result"]["files"][0])
        with zipfile.ZipFile(zip_path) as z:
            names = z.namelist()
            captions = [z.read(n).decode() for n in names if n.endswith(".txt")]
            manifest = json.loads(z.read("manifest.json"))
            config = json.loads(z.read("config.json"))
        self.assertIn("config_test.json", names)
        self.assertTrue(captions and all(c.startswith(manifest["trigger"]) for c in captions))
        self.assertFalse(any("teal hair" in c for c in captions))   # learned as fixed, not written
        style = self.app.library.get(cid)["data"].get("style")
        self.assertEqual(manifest["family"], "nova" if style in ("anime", "manhwa") else "moss")   # its own family
        proc = config["config"]["process"][0]
        self.assertEqual(proc["train"]["noise_scheduler"], "ddpm" if manifest["family"] == "nova" else "flowmatch")
        self.assertEqual((proc["network"]["linear"], proc["network"]["linear_alpha"], proc["save"]["save_every"]), (32, 32, 250))
        self.assertEqual((manifest["settings"]["rank"], manifest["settings"]["steps"], manifest["settings"]["save_every"]),
                         (32, 1250, 250))
        self.assertEqual(len(manifest["hard_prompts"]), 8)

    def test_lora_test_grid(self):
        """The test grid draws the same prompts at three strengths with the LoRA in the graph"""
        self.comfy.image_bytes = png(768, 768)
        job = self.run_job(("grid", "lora.test_grid", {"lora": "Vyru\\made_up.safetensors", "trigger": "tv_vyru",
                                                       "poll": 0.02}))
        res = job["steps"][0]["result"]
        self.assertEqual(len(res["cells"]), 9)
        with Image.open(res["files"][0]) as grid:
            self.assertEqual(grid.size, (768, 768))
        graph = list(self.comfy.prompts.values())[-1]
        self.assertEqual(graph["lora"]["inputs"]["strength_model"], 1.0)
        self.assertEqual(graph["18:24"]["inputs"]["on_false"], ["lora", 0])


class LoraLogicTests(AppTestCase):
    def test_trigger_and_captions(self):
        """Trigger words are rare tokens with the series tag; fixed traits and the face never reach a caption"""
        self.assertEqual(lo.trigger_word("Mira Vale"), "mrvl_vyru")
        self.assertEqual(lo.trigger_word("Mira Vale", "Harbour"), "mrvl_hrbr")
        self.assertEqual(lo.character_caption("t", {"outfit": "a red coat"}, "", "green eyes, smiling, on a pier"),
                         "t, wearing a red coat, smiling, on a pier")
        self.assertTrue(lo.passes({k: True for k, _ in lo.HARD_PROMPTS[:7]}))
        self.assertFalse(lo.passes({k: True for k, _ in lo.HARD_PROMPTS[:6]}))
        plan = lo.test_plan("t", "a made-up woman", 1250, 250)
        self.assertEqual(len(plan), 6 * 9)   # no LoRA + five saved versions, each: the sheet and eight hard prompts
        self.assertEqual(plan[0], {"version": None, "kind": "sheet", "seed": 21, "denoise": 0.8, "prompt": "t, a made-up woman"})
        card = {"outfit": "a grey coat, bald head", "fixed_traits": ["bald head"]}
        cap = lo.character_caption("mrvl_vyru", card, "side view")
        self.assertEqual(cap, "mrvl_vyru, side view, wearing a grey coat")

    def test_picks_usable_pictures_only(self):
        """Too-small pictures and exact duplicates are left out, with a note when too few remain"""
        a, b, small = self.root / "a.png", self.root / "b.png", self.root / "s.png"
        a.write_bytes(png())
        b.write_bytes(png())
        small.write_bytes(png(200, 200))
        kept, notes = lo.pick_images([str(a), str(b), str(small)], minimum=2)
        self.assertEqual(kept, [str(a)])
        self.assertTrue(any("too small" in n for n in notes) and any("at least" in n for n in notes))

    def test_try_again_changes_one_thing_and_stops_after_three(self):
        """Each try changes one diagnosed thing and says what; the fourth stops and explains"""
        history, settings = [], {}
        weak = {"likeness": 0.3, "follows_prompt": 0.8, "fixed_traits_ok": True}
        changes = []
        for _ in range(3):
            r = lo.diagnose(weak, history, settings)
            self.assertFalse(r["stop"])
            changes.append(r["change"])
            history.append({"change": r["change"]})
            settings = r["settings"]
        self.assertEqual(changes, ["pictures", "steps", "strength"])
        self.assertEqual((settings["steps"], settings["use_version"], settings["strength"]), (1250, 1250, 1.15))
        final = lo.diagnose(weak, history, settings)
        self.assertTrue(final["stop"])
        self.assertIn("stops here", final["why"])

    def test_try_again_reasons(self):
        """Over-done pictures lower the strength; a missing fixed trait fixes the captions first"""
        r = lo.diagnose({"likeness": 0.8, "follows_prompt": 0.3}, [], {})
        self.assertEqual((r["change"], r["settings"]["strength"]), ("strength", 0.75))
        r = lo.diagnose({"likeness": 0.8, "follows_prompt": 0.8, "fixed_traits_ok": False}, [], {})
        self.assertEqual(r["change"], "captions")
        self.assertTrue(lo.diagnose({"likeness": 0.9, "follows_prompt": 0.9}, [], {}).get("good"))

    def test_reference_plan_limits_and_words(self):
        """At most three pictures; each character gets its own sentence naming its picture"""
        chars = [{"name": n, "references": [f"/x/{n}.png"], "card": {}} for n in ("A", "B", "C", "D")]
        images, words = ch.reference_plan(chars, {"samples": ["/x/style.png"]})
        self.assertEqual(len(images), 3)
        self.assertIn("C must look exactly like the character in Picture 3", words)
        self.assertNotIn("art style", words)   # no room left for the style frame

    def test_realistic_faces_up_close_beside_the_sheet(self):
        """For realistic pictures a character's face up close goes after the sheets when there is room (an older
        face with glasses drifted from the whole sheet alone); the style frame keeps its place"""
        one = [{"name": "Oren", "references": ["/x/oren.png"], "card": {}}]
        images, words = ch.reference_plan(one, None, {"Oren": "/x/oren-face.png"})
        self.assertEqual(images, ["/x/oren.png", "/x/oren-face.png"])
        self.assertIn("Picture 2 shows Oren's face up close", words)
        images, words = ch.reference_plan(one, {"samples": ["/x/style.png"]}, {"Oren": "/x/oren-face.png"})
        self.assertEqual(images, ["/x/oren.png", "/x/oren-face.png", "/x/style.png"])
        two = one + [{"name": "Mae", "references": ["/x/mae.png"], "card": {}}]
        images, _ = ch.reference_plan(two, {"samples": ["/x/style.png"]}, {"Oren": "/x/oren-face.png"})
        self.assertEqual(images, ["/x/oren.png", "/x/mae.png", "/x/style.png"])   # no room for the close-up

    def test_face_closeup_is_cut_from_the_biggest_face(self):
        from unittest import mock
        from app.checks import measures as m
        sheet = self.app.paths.cache / "made_up_sheet.png"
        sheet.parent.mkdir(parents=True, exist_ok=True)
        Image.new("RGB", (1000, 600), "white").save(sheet)
        small = {"box": [100, 100, 140, 140], "kps": []}
        big = {"box": [600, 100, 760, 300], "kps": []}
        with mock.patch.object(self.app.check_models, "has", return_value=True), \
                mock.patch.object(m, "faces", return_value=[small, big]):
            out = ch.face_closeup(self.app, sheet)
        self.assertTrue(out and out.is_file())
        with Image.open(out) as im:
            self.assertGreater(im.width, 160)
            self.assertLess(im.width, 400)
