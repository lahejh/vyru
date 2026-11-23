"""Writing and comics — writing with story memory, lengths, novel import, storyboards, panels, story check, lettering.

Every story here is made up by the tests; Gemma is a stand-in that answers each task in the right shape."""
from __future__ import annotations

import base64
import json
import shutil
import tempfile
import unittest
from pathlib import Path

from PIL import Image

from app.server import route
from app.story import importer
from app.story.lettering import layout, lettered_strip, script_of
from app.story.panels import normalise_panels
from app.story.store import StoryStore, parse_range
from app.story.storyboard import share, split_parts
from tests import story_gemma
from tests.helpers import AppTestCase

PROSE = "Made-up Mira walked along the made-up harbour, thinking about the made-up lantern. "


def made_up_pdf(path: Path, lines: list[str]) -> Path:
    """A tiny text PDF built by hand (no PDF library needed)."""
    def esc(t):
        return t.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
    body = "BT /F1 11 Tf 14 TL 60 760 Td " + " ".join(f"({esc(t)}) Tj T*" for t in lines) + " ET"
    objs = ["<< /Type /Catalog /Pages 2 0 R >>", "<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
            "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
            f"<< /Length {len(body)} >>\nstream\n{body}\nendstream",
            "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    out, offsets = b"%PDF-1.4\n", []
    for i, o in enumerate(objs, 1):
        offsets.append(len(out))
        out += f"{i} 0 obj\n{o}\nendobj\n".encode("latin-1")
    xref = len(out)
    out += f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode()
    out += "".join(f"{o:010d} 00000 n \n" for o in offsets).encode()
    out += f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    path.write_bytes(out)
    return path


class StoryTestCase(AppTestCase):
    ollama_responder = staticmethod(story_gemma.scripted_writer)

    def setUp(self):
        super().setUp()
        story_gemma.CALLS.clear()
        story_gemma.NEXT_PANEL_PROBLEM.clear()
        self.pid = route(self.app, "POST", "/api/projects", {}, {"name": "Made-up harbour story"})["id"]
        self.store = self.app.story(self.pid)

    def run_job(self, jid):
        self.app.runner.run_job(self.app.jobs.get(jid))
        job = self.app.jobs.get(jid)
        self.assertEqual(job["state"], "done", job["error_plain"])
        return job

    def write_one(self, words="800-1000"):
        route(self.app, "POST", f"/api/projects/{self.pid}/story", {}, {"changes": {
            "premise": "A made-up girl finds a made-up lantern in a made-up harbour town.",
            "lengths": {"chapter_words": words}}})
        route(self.app, "POST", f"/api/projects/{self.pid}/cast", {}, {"op": "add", "name": "Mira",
                                                                       "description": "made-up heroine"})
        return self.run_job(route(self.app, "POST", f"/api/projects/{self.pid}/write", {}, {"count": 1})["job"])


class WritingTests(StoryTestCase):
    def test_chapter_written_scene_by_scene_with_checked_memory(self):
        """A chapter is planned, written scene by scene within the words range, and the story memory is updated
        and then checked against the chapter before it's kept; Gemma frees the card after every reply"""
        job = self.write_one()
        self.assertEqual(job["steps"][0]["result"]["chapters"], [1])
        ch = self.store.chapter(1)
        self.assertEqual(len(ch["plan"]["scenes"]), 2)  # ~900 words → two scenes
        self.assertTrue(ch["written"] and ch["memory_done"])
        self.assertTrue(self.store.chapter_text(1).startswith("# Chapter 1: The Made-up Harbour"))
        self.assertGreater(ch["words"], 600)
        calls = story_gemma.CALLS
        for task in ("guide", "character", "outline", "scene_plan", "prose", "memory", "memory_check"):
            self.assertIn(task, calls)
        self.assertLess(calls.index("memory"), calls.index("memory_check"))
        mem = self.store.memory()
        self.assertEqual(mem["summaries"]["1"], "Made-up summary of the chapter.")
        self.assertEqual(mem["threads"][0]["id"], "T1")
        oro = next(c for c in self.store.cast() if c["name"] == "Captain Oro")
        self.assertTrue(oro["confirmed"])  # found while writing: no need to confirm
        self.assertTrue(self.store.path("snapshots", "after_0001.json").exists())
        self.assertEqual(self.ollama.still_loaded(), [])
        log = "".join(p.read_text(encoding="utf-8") for p in self.app.paths.logs.glob("vyru-*.log"))
        self.assertNotIn("Made-up", log)  # no story text in the technical log
        self.assertNotIn("Mira", log)

    def test_repeated_sentence_pattern_is_polished(self):
        """A pattern Gemma overuses ("it didn't just X; it Y") is kept once; its repeats are rewritten"""
        from app.story.writer import Writer
        from tests.story_helpers import FakeGemma
        text = ("The light didn't just glow; it sang. Mira waited. The sea didn't just move; it breathed.\n\n"
                "The wind wasn't just cold; it bit.")
        w = Writer(self.store, FakeGemma({"rewrites": ["The sea breathed under the made-up moon.",
                                                       "The wind bit hard."]}))
        out = w.polish(text)
        self.assertIn("The light didn't just glow; it sang.", out)
        self.assertIn("The sea breathed under the made-up moon.", out)
        self.assertIn("The wind bit hard.", out)
        self.assertEqual(w.polish("No pattern here. None at all."), "No pattern here. None at all.")

    def test_known_but_cardless_name_gets_a_card(self):
        """Someone the memory updates but who has no card yet (an imported novel's hero) gets one"""
        from app.story.writer import Writer
        from tests.story_helpers import FakeGemma
        Writer(self.store, FakeGemma({})).apply_memory(1, {"summary": "x", "character_updates": [
            {"name": "Ilya Venn", "state": "sells salt"}, {"name": "the guards", "state": "asleep"}],
            "new_characters": []}, origin="import")
        [c] = self.store.cast()
        self.assertEqual((c["name"], c["state"], c["confirmed"]), ("Ilya Venn", "sells salt", False))

    def test_unfinished_chapter_carries_on_where_it_stopped(self):
        """A stopped chapter carries on at its first unwritten scene; written scenes aren't written again"""
        self.write_one()
        ch = self.store.chapter(1)
        ch.update({"written": False, "memory_done": False})
        ch["scenes_text"][1] = ""
        self.store.save_chapter(1, ch)
        story_gemma.CALLS.clear()
        self.run_job(route(self.app, "POST", f"/api/projects/{self.pid}/write", {}, {"count": 1})["job"])
        self.assertEqual(story_gemma.CALLS.count("prose"), 1)  # only scene 2 of chapter 1
        self.assertTrue(self.store.chapter(1)["written"])
        self.assertEqual(self.store.chapter_numbers(), [1])

    def test_lengths_apply_until_changed(self):
        """Words per chapter and panels per chapter are ranges: presets or your own, kept until you change them"""
        self.assertEqual(parse_range("40-60", [1, 1]), [40, 60])
        self.assertEqual(parse_range("between 3000 and 2500 words", [1, 1]), [2500, 3000])
        self.assertEqual(parse_range("", [40, 60]), [40, 60])
        s = self.store.update_story({"lengths": {"chapter_words": "long", "panels": "25-35"}})
        self.assertEqual(s["lengths"], {"chapter_words": [4000, 6000], "panels": [25, 35]})
        self.assertEqual(self.store.lengths()["panels"], [25, 35])
        from app.story.prompts import words_for
        self.assertEqual(words_for([4000, 6000]), (5000, 6))

    def test_older_chapters_condense_into_arcs(self):
        """Older chapter summaries are condensed into an arc so the memory stays small"""
        from app.story.writer import Gemma, Writer

        class Ctx:
            app = self.app
            job = {"id": "x"}

            def safe_point(self):
                pass

            def acquire_gpu(self, holder, need_mb=0):
                pass

            def progress(self, f):
                pass
        self.store.save_memory({**self.store.memory(), "summaries": {str(k): f"made-up {k}" for k in range(1, 16)}})
        Writer(self.store, Gemma(Ctx())).compress(15)
        self.assertEqual(self.store.memory()["arcs"], [{"from": 1, "to": 10, "summary": "Made-up arc summary."}])

    def test_scene_help_is_a_draft(self):
        """Help with a scene saves a draft and leaves the story and its memory alone"""
        self.write_one()
        before = json.dumps(self.store.memory(), sort_keys=True)
        job = self.run_job(route(self.app, "POST", f"/api/projects/{self.pid}/scene", {}, {
            "scene": "Made-up Mira argues with the captain"})["job"])
        draft = job["steps"][0]["result"]["draft"]
        text = route(self.app, "GET", f"/api/projects/{self.pid}/drafts/{draft}", {}, {})["text"]
        self.assertIn("Made-up Mira", text)
        self.assertEqual(json.dumps(self.store.memory(), sort_keys=True), before)

    def test_rewind_to_an_earlier_chapter(self):
        """Rewinding brings the memory and cast back to how they stood, and removes later chapters"""
        self.write_one()
        route(self.app, "POST", f"/api/projects/{self.pid}/rewind", {}, {"after": 0})
        self.assertEqual(self.store.chapter_numbers(), [])
        self.assertEqual(self.store.memory()["summaries"], {})
        self.assertNotIn("Captain Oro", [c["name"] for c in self.store.cast()])

    def test_no_project_says_so(self):
        """Writing without an open project says plainly what to do"""
        jid = self.app.jobs.create("x", [{"name": "w", "block": "writing.write", "params": {"count": 1}}], "heavy",
                                   start_now=True)
        self.app.runner.run_job(self.app.jobs.get(jid))
        self.assertIn("Open or make a project first", self.app.jobs.get(jid)["error_plain"])


class ImportTests(StoryTestCase):
    NOVEL = ("The Made-up Lantern\nby nobody in particular\n\n"
             "Prologue\n\n" + PROSE * 6 + "\n\n"
             "Chapter 1: The Harbour\n\n" + PROSE * 8 + "\n\nShe stopped.\n\n" + PROSE * 4 + "\n\n"
             "CHAPTER II\n\n" + PROSE * 9 + "\n\n"
             "Chapter Three - The Gate\n\n" + PROSE * 7 + "\n")

    def test_text_novel_split_at_headings(self):
        """A text novel is split at its headings (Prologue, Chapter 1, CHAPTER II, Chapter Three) with titles"""
        path = self.root / "made-up.txt"
        path.write_text(self.NOVEL, encoding="utf-8")
        chapters = importer.split_chapters(importer.read_file(path))
        self.assertEqual([c["title"] for c in chapters], ["Prologue", "The Harbour", "", "The Gate"])
        self.assertIn("She stopped.", chapters[1]["text"])

    def test_word_headings_and_pdf_text(self):
        """Word heading styles mark chapters; a text PDF is read and its broken lines joined back up"""
        import docx
        d = docx.Document()
        for title in ("The Made-up Shore", "The Made-up Storm"):
            d.add_heading(title, level=1)
            d.add_paragraph(PROSE * 5)
        d.save(self.root / "made-up.docx")
        chapters = importer.split_chapters(importer.read_file(self.root / "made-up.docx"))
        self.assertEqual([c["title"] for c in chapters], ["The Made-up Shore", "The Made-up Storm"])
        pdf = made_up_pdf(self.root / "made-up.pdf", ["Chapter 1", "Made-up Mira walked along the", "made-up harbour."]
                          + [PROSE[:60]] * 8 + ["Chapter 2", "The made-up lantern glowed."] + [PROSE[:60]] * 8)
        chapters = importer.split_chapters(importer.read_file(pdf))
        self.assertEqual(len(chapters), 2)
        self.assertIn("walked along the made-up harbour.", chapters[0]["text"])

    def test_no_headings_cut_by_length(self):
        """A book with no headings is cut into parts of about your chapter length, at paragraph ends"""
        text = "\n\n".join([PROSE * 10] * 12)
        parts = importer.split_chapters(importer._paragraphs(text), fallback_words=400)
        self.assertEqual(len(parts), 3)   # 12 paragraphs of ~130 words, about 400 words a chapter
        self.assertTrue(all(len(p["text"].split()) >= 400 for p in parts))

    def test_import_job_builds_memory_and_waits_for_you(self):
        """Uploading a novel imports its chapters, Gemma builds the memory once (checked), writes a premise if there
        was none, and the characters it found wait for you to confirm"""
        up = route(self.app, "POST", "/api/uploads", {}, {"name": "made-up novel.txt", "project": self.pid,
                                                          "data": base64.b64encode(self.NOVEL.encode()).decode()})
        self.assertTrue(self.app.paths.inside(up["path"]))
        job = self.run_job(route(self.app, "POST", f"/api/projects/{self.pid}/import", {}, {"path": up["path"]})["job"])
        self.assertEqual(job["steps"][0]["result"]["count"], 4)
        self.assertEqual(job["steps"][1]["result"]["characters_to_confirm"], 2)  # Captain Oro, and Mira from the updates
        story = route(self.app, "GET", f"/api/projects/{self.pid}/story", {}, {})
        self.assertEqual([c["source"] for c in story["chapters"]], ["imported"] * 4)
        self.assertTrue(all(c["memory"] for c in story["chapters"]))
        self.assertTrue(story["story"]["premise"].startswith("The story so far"))
        self.assertTrue(story["story"]["guide"]["world"])
        oro = next(c for c in story["cast"] if c["name"] == "Captain Oro")
        self.assertFalse(oro["confirmed"])
        self.assertEqual(story_gemma.CALLS.count("memory_check"), 4)
        route(self.app, "POST", f"/api/projects/{self.pid}/cast", {}, {"op": "confirm_all"})
        self.assertTrue(all(c["confirmed"] for c in self.store.cast()))

    def test_only_novel_files_are_taken(self):
        """Only Word, text and PDF files can be uploaded for import"""
        from app.server import ApiError
        with self.assertRaises(ApiError):
            route(self.app, "POST", "/api/uploads", {}, {"name": "x.exe", "data": "AA==", "project": self.pid})

    def test_merge_two_names_for_one_person(self):
        """Two names found for one person can be merged; the other name becomes an alias"""
        a = self.store.upsert_character({"name": "Kang Tae-hyun", "match_name": False})
        b = self.store.upsert_character({"name": "The Masked Swordsman", "appearance": "a made-up mask",
                                         "match_name": False})
        route(self.app, "POST", f"/api/projects/{self.pid}/cast", {}, {"op": "merge", "keep": a["id"], "other": b["id"]})
        [c] = self.store.cast()
        self.assertEqual(c["aliases"], "The Masked Swordsman")
        self.assertEqual(c["appearance"], "a made-up mask")


class ComicTests(StoryTestCase):
    def test_long_chapter_storyboarded_part_by_part(self):
        """A long chapter is storyboarded part by part; the parts share the panel range"""
        body = "\n\n* * *\n\n".join([(PROSE * 40).strip()] * 5)  # ~2,600 words in five scenes
        parts = split_parts(body, part_words=900)
        self.assertGreater(len(parts), 2)
        ranges = share(40, 60, [len(p.split()) for p in parts])
        self.assertAlmostEqual(sum(a for a, _ in ranges), 40, delta=len(parts))
        self.assertAlmostEqual(sum(b for _, b in ranges), 60, delta=len(parts))

    def test_panels_tidied_like_manhwa_studio(self):
        """At most three bubbles a panel (the rest become a follow-up close-up); long lines are split"""
        raw = [{"action": "Made-up talk.", "characters": ["Mira"], "dialogue": [
            {"speaker": "Mira", "type": "speech", "text": f"Made-up line {k}."} for k in range(5)]}]
        panels = normalise_panels(raw, [{"name": "Mira"}])
        self.assertEqual([len(p["dialogue"]) for p in panels], [3, 2])
        self.assertEqual(panels[1]["shot"], "close-up")

    def test_webtoon_chapter_end_to_end(self):
        """A chapter becomes a storyboard, checked panels, Gemma's story check (one flagged panel redrawn) and
        lettered 800×1280 slices"""
        self.ollama.vision = True
        self.write_one()
        story_gemma.NEXT_PANEL_PROBLEM.append({"has_text": True, "matches": True, "facing_ok": True,
                                               "single_image": True, "duplicate": False,
                                               "problem": "A made-up sign has letters.", "speaker_side": "left",
                                               "free_corner": "top-left"})
        self.store.update_story({"lengths": {"panels": "4-6"}})
        job = self.run_job(route(self.app, "POST", f"/api/projects/{self.pid}/chapters/1/webtoon", {},
                                 {"style": "manhwa"})["job"])
        sb = self.store.storyboard(1)
        self.assertTrue(4 <= len(sb["panels"]) <= 6)
        self.assertTrue(all(p.get("versions") for p in sb["panels"]))
        check = job["steps"][2]["result"]
        self.assertEqual((check["flagged"], check["redrawn"], check["review"]), (1, 1, []))
        first = sb["panels"][0]
        self.assertEqual(len(first["versions"]), 2)  # the flagged panel was redrawn once with Gemma's fix
        self.assertTrue(first["versions"][1]["auto"])
        self.assertIn("no writing", first["versions"][1]["note"])
        files = job["steps"][3]["result"]["files"]
        self.assertTrue(files)
        with Image.open(files[0]) as im:
            self.assertEqual(im.size, (800, 1280))
        self.assertTrue(sb.get("exported"))
        items = self.app.library.search(tag="panel")
        self.assertTrue(items and all(self.pid in i["used_in"] for i in items))
        prompts = [g["18:4"]["inputs"]["text"] for g in self.comfy.prompts.values()]
        self.assertTrue(any("Mira" in p and "Only one person" in p for p in prompts))
        status = route(self.app, "GET", f"/api/projects/{self.pid}/story", {}, {})["chapters"][0]
        self.assertEqual((status["drawn"], status["exported"]), (len(sb["panels"]), True))

    def test_story_check_needs_a_model_that_can_see(self):
        """Without a guide model that can see pictures, Gemma's story check is skipped with a plain note"""
        self.write_one()
        self.store.update_story({"lengths": {"panels": "3-4"}})
        job = self.run_job(route(self.app, "POST", f"/api/projects/{self.pid}/chapters/1/webtoon", {}, {})["job"])
        self.assertIn("can't look at pictures", job["steps"][2]["result"]["skipped"])

    def test_panel_in_review_is_redrawn_in_its_chapter(self):
        """Redo on a panel in the review tray redraws that panel in its chapter"""
        self.write_one()
        self.store.update_story({"lengths": {"panels": "3-4"}})
        self.run_job(route(self.app, "POST", f"/api/projects/{self.pid}/chapters/1/webtoon", {}, {})["job"])
        item = self.app.library.search(tag="panel")[-1]
        self.app.library.to_review(item["files"]["image"][0], {"ok": False, "why": ["made-up"], "tries": 4})
        res = route(self.app, "POST", f"/api/review/{item['id']}/redo", {}, {})
        job = self.run_job(res["job"])
        self.assertEqual(job["steps"][0]["block"], "comic.draw_panels")
        idx = item["recipe"]["panel"]["index"]
        self.assertEqual(len(self.store.storyboard(1)["panels"][idx]["versions"]), 2)


class LetteringTests(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def test_bubbles_sit_above_their_panel_on_the_speakers_side(self):
        """Bubbles go in the space above the panel, on the speaker's side; the gap grows to fit them; tails don't cross"""
        panel = {"dialogue": [{"speaker": "Mira", "type": "speech", "text": "Made-up words that run on for a while."},
                              {"speaker": "Oro", "type": "shout", "text": "Made-up!"},
                              {"speaker": "Mira", "type": "thought", "text": "Made-up thought."}],
                 "placement": {"Mira": {"position": "left"}, "Oro": {"position": "right"}}}
        bubbles, need = layout(panel, 800)
        self.assertEqual([b["side"] for b in bubbles], ["left", "right", "left"])
        self.assertEqual([b["tail"] for b in bubbles], [False, True, True])
        off = dict(panel, dialogue=[{"speaker": "Captain Oro", "type": "speech", "text": "Made-up voice off panel."}],
                   placement={"Mira": {"position": "left"}})
        self.assertFalse(layout(off, 800)[0][0]["tail"])   # a voice from outside the panel points at nobody
        self.assertGreater(need, sum(b["h"] for b in bubbles))
        p = self.dir / "p.png"
        Image.new("RGB", (832, 1216), (40, 90, 160)).save(p)
        strip = lettered_strip([{"file": str(p), **panel}, {"file": str(p), "dialogue": []}])
        self.assertEqual(strip.width, 800)
        self.assertEqual(strip.getpixel((400, 5)), (255, 255, 255))   # the bubbles are on white, not on the art
        self.assertEqual(script_of("바다"), "hangul")
        self.assertEqual(script_of("made-up"), "latin")

    def test_every_bubble_kind_is_drawn_in_capitals(self):
        """Speech, thought cloud, shout, inner monologue, black threat, caption box, system window and sound
        effects; Latin text in capitals"""
        from app.story.lettering import KINDS, draw_bubble, measure
        from PIL import ImageDraw
        img = Image.new("RGB", (800, 400), "white")
        d = ImageDraw.Draw(img)
        for kind in KINDS:
            b = measure({"type": kind, "text": "Made-up words", "speaker": "Mira"})
            self.assertEqual(b["text"], "MADE-UP WORDS")
            draw_bubble(d, dict(b, x=40, y=40, side="left", tail=True), 380, 800)
        threat = measure({"type": "threat", "text": "Made-up"})
        img2 = Image.new("RGB", (400, 300), "white")
        draw_bubble(ImageDraw.Draw(img2), dict(threat, x=20, y=20, side="left", tail=False), 280, 400)
        self.assertEqual(img2.getpixel((20 + threat["w"] // 2, 24)), (20, 20, 20))   # a black bubble
        self.assertEqual(measure({"type": "made-up kind", "text": "x"})["kind"], "speech")

    def test_spacing_follows_the_strip_width_and_flashbacks_get_a_black_gutter(self):
        """About 0.55 W between panels, 2.5 W at a scene change; a flashback panel sits on black"""
        from app.story.lettering import gaps_for
        p = self.dir / "p.png"
        Image.new("RGB", (800, 800), (40, 90, 160)).save(p)
        panels = [{"file": str(p), "dialogue": []}, {"file": str(p), "dialogue": []},
                  {"file": str(p), "dialogue": [], "scene_change": True}, {"file": str(p), "dialogue": [], "flashback": True}]
        gaps = gaps_for(panels, [layout(x, 800) for x in panels], 800)
        self.assertEqual(gaps, [0, 440, 2000, 440])
        strip = lettered_strip(panels)
        top_of_flashback = 800 * 3 + 440 + 2000
        self.assertEqual(strip.getpixel((5, top_of_flashback + 100)), (0, 0, 0))
        self.assertEqual(strip.getpixel((5, 800 + 100)), (255, 255, 255))

    def test_chapter_export_has_parts_one_whole_file_and_a_phone_copy(self):
        """Parts at quality 80, the whole strip as JPEG (PNG past 65,000 px) and a 390 px phone copy"""
        from app.exporting import save_chapter
        strip = Image.new("RGB", (800, 3000), "white")
        got = save_chapter(strip, self.dir / "out")
        self.assertEqual(len(got["parts"]), 3)
        self.assertEqual(got["whole"].suffix, ".jpg")
        with Image.open(got["phone"]) as im:
            self.assertEqual(im.width, 390)
        tall = Image.new("RGB", (8, 66000), "white")
        self.assertEqual(save_chapter(tall, self.dir / "tall")["whole"].suffix, ".png")


class CloseUpSkinTests(unittest.TestCase):
    def test_close_ups_keep_the_skin_tone_of_the_full_look(self):
        """A close-up's face words get the skin tone from the full look when they don't say it"""
        from app.story.panels import cast_for
        chars = [{"name": "Made-up Nell", "appearance": "A 23-year-old woman. She has warm, toasted-almond skin and "
                  "wavy mahogany hair.", "face": "A 23-year-old woman with wavy mahogany hair and amber eyes.",
                  "read": {"skin": "warm, toasted-almond skin"}}]   # (Gemma's reading of the card)
        cast = cast_for(chars, {"characters": ["Made-up Nell"]})
        self.assertTrue(cast[0][4].endswith("warm, toasted-almond skin."), cast[0][4])
