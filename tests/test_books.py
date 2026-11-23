"""Books: a new book, The plan and its three questions, writing rules with switches, Story notes with a chapter
slider, states that carry into panels and end, an import with a chapter list to fix first, reading in chunks,
characters part by part with Suggest, changing a scene, Word and PDF export, rewinding with the name typed. Made-up
books only."""
from __future__ import annotations

import json
import time
import unittest
from pathlib import Path

from app.server import route
from tests.helpers import AppTestCase


def get(app, path, **q):
    return route(app, "GET", "/api/" + path, {k: [str(v)] for k, v in q.items()}, {})


def post(app, path, body=None):
    return route(app, "POST", "/api/" + path, {}, body or {})


def gemma(body):
    """A stand-in Gemma for the Books calls."""
    system = body.get("system") or ""
    if "make up a character" in system:
        ask = json.loads(body["prompt"])
        return json.dumps({k: f"made-up {k}" for k in ask["fill"]})
    if "Check a character's parts" in system:
        parts = json.loads(body["prompt"])["parts"]
        parts["age"] = "a 30-year-old" if parts.get("age") == "made-up age" else parts.get("age")
        return json.dumps(parts)
    if "plan a story" in system:
        return json.dumps({"world": "A made-up harbour town.", "tone": "warm", "pov": "third person, close on Mira",
                           "tense": "past", "chapters": [f"Made-up beat {k}" for k in range(1, 11)]})
    return "Mira rewrote the made-up scene, calmer now."


class Books(AppTestCase):
    ollama_responder = staticmethod(gemma)

    def setUp(self):
        super().setUp()
        self.pid = post(self.app, "books", {"title": "Made-up Lantern", "about": "A made-up lantern keeper in a harbour."})["id"]
        self.store = self.app.story(self.pid)

    def wait(self, jid, limit=20):
        self.app.runner.start()
        end = time.time() + limit
        while time.time() < end:
            j = self.app.jobs.get(jid)
            if j["state"] in ("done", "failed"):
                return j
            time.sleep(0.05)
        self.fail("job didn't finish")

    def test_a_new_book_is_a_book_project_with_its_premise(self):
        books = get(self.app, "books")
        self.assertEqual([b["name"] for b in books], ["Made-up Lantern"])
        self.assertEqual(self.store.story()["premise"], "A made-up lantern keeper in a harbour.")
        b = get(self.app, f"books/{self.pid}")
        self.assertEqual([q["key"] for q in b["questions"]], ["ending", "change", "turn"])

    def test_gemma_writes_a_short_plan_and_the_answers_reach_the_writer(self):
        r = post(self.app, f"books/{self.pid}/plan")
        self.assertEqual(self.wait(r["job"])["state"], "done")
        s = self.store.story()
        self.assertEqual(s["guide"]["world"], "A made-up harbour town.")
        self.assertEqual(s["plan"]["tense"], "past")
        self.assertEqual(self.store.memory()["outline"]["beats"]["1"], "Made-up beat 1")
        post(self.app, f"books/{self.pid}/answers", {"ending": "She leaves the harbour", "change": "not sure yet", "turn": "The light fails"})
        from app.story import prompts as P
        pack = P.memory_pack(self.store.story(), [], self.store.memory(), upto=1)
        self.assertIn("The ending: She leaves the harbour", pack)
        self.assertNotIn("not sure yet", pack)

    def test_writing_rules_can_be_switched_off_and_own_lines_added(self):
        from app.story import prompts as P
        self.assertIn("never reuse a sentence pattern", P.writer_system(self.store.story()))
        r = post(self.app, f"books/{self.pid}/rules", {"off": ["variety"], "own": "No swearing."})
        self.assertFalse(next(x for x in r["built_in"] if x["id"] == "variety")["on"])
        system = P.writer_system(self.store.story())
        self.assertNotIn("never reuse a sentence pattern", system)
        self.assertIn("No swearing.", system)
        self.assertTrue(all(x["example"] for x in r["built_in"]), "every built-in rule has an example")

    def test_states_carry_into_panels_until_the_story_or_you_end_them_and_scars_stay(self):
        from app.story.panels import cast_for
        from app.story.writer import Writer
        self.store.upsert_character({"name": "Mira", "appearance": "a 30-year-old woman, short spiky silver hair"})
        w = Writer(self.store, None)
        w.apply_memory(1, {"summary": "Made-up.", "character_updates": [{"name": "Mira", "state": "cut on the arm",
                           "look_now": "a fresh bleeding cut on her left forearm", "lasting": ""}],
                           "time": "night", "weather": "rain", "knows": [{"who": "Mira", "what": "the lamp is cursed"}]})
        cast = cast_for(self.store.cast(), {"characters": ["Mira"]})
        self.assertIn("Right now: a fresh bleeding cut", cast[0][1])
        shower = cast_for(self.store.cast(), {"characters": ["Mira"], "looks": [{"name": "Mira", "now": "hair wet and flat"}]})
        self.assertIn("Right now: hair wet and flat", shower[0][1], "what the scene says wins")
        w.apply_memory(2, {"summary": "Made-up.", "character_updates": [{"name": "Mira", "state": "healed", "look_ends": True,
                                                                          "lasting": "a thin scar on her left forearm"}]})
        cast = cast_for(self.store.cast(), {"characters": ["Mira"]})
        self.assertNotIn("Right now", cast[0][1])
        self.assertIn("Always: a thin scar", cast[0][1])
        w.apply_memory(3, {"summary": "Made-up.", "character_updates": [{"name": "Mira", "look_now": "soaked to the skin"}]})
        mira = next(c for c in self.store.cast() if c["name"] == "Mira")
        post(self.app, f"books/{self.pid}/end-look", {"character": mira["id"]})
        self.assertNotIn("Right now", cast_for(self.store.cast(), {"characters": ["Mira"]})[0][1])
        notes = get(self.app, f"books/{self.pid}/notes")
        self.assertEqual(notes["so_far"]["timeline"][0]["weather"], "rain")
        self.assertEqual(notes["so_far"]["knows"][0]["what"], "the lamp is cursed")

    def test_story_notes_as_they_stood_after_an_earlier_chapter(self):
        from app.story.writer import Writer
        self.store.upsert_character({"name": "Mira", "appearance": "a 30-year-old woman"})
        w = Writer(self.store, None)
        for n, state in ((1, "at home"), (2, "at sea")):
            self.store.save_chapter(n, {"title": f"Made-up {n}", "written": True})
            self.store.save_chapter_text(n, f"# Chapter {n}\n\nMade-up text {n}.")
            w.apply_memory(n, {"summary": "Made-up.", "character_updates": [{"name": "Mira", "state": state}]})
            self.store.snapshot(n)
        self.assertEqual(get(self.app, f"books/{self.pid}/notes")["so_far"]["characters"][0]["state"], "at sea")
        self.assertEqual(get(self.app, f"books/{self.pid}/notes", upto=1)["so_far"]["characters"][0]["state"], "at home")

    def test_an_import_shows_a_chapter_list_to_fix_first_with_undo(self):
        book = self.root / "made-up.txt"
        text = "\n\n".join(f"Chapter {k}\n\n" + " ".join(["Made-up words of the lantern book."] * (80 if k != 3 else 2))
                           for k in range(1, 6))
        book.write_text(text, encoding="utf-8")
        rows = post(self.app, f"books/{self.pid}/import/split", {"path": str(book)})["chapters"]
        self.assertGreaterEqual(len(rows), 4)
        self.assertTrue(all(r["first"] for r in rows), "each shows its first line")
        n0 = len(rows)
        rows = post(self.app, f"books/{self.pid}/import/fix", {"op": "merge", "index": 1})["chapters"]
        self.assertEqual(len(rows), n0 - 1)
        rows = post(self.app, f"books/{self.pid}/import/fix", {"op": "undo"})["chapters"]
        self.assertEqual(len(rows), n0)
        post(self.app, f"books/{self.pid}/import/fix", {"op": "drop", "index": 0})
        r = post(self.app, f"books/{self.pid}/import/keep", {"chunk": 10})
        self.assertEqual(r["chapters"], n0 - 1)
        self.assertEqual(r["chunks"], 1)
        self.assertEqual(len(self.store.chapter_numbers()), n0 - 1)

    def test_long_books_are_read_in_chunks_each_its_own_job(self):
        for n in range(1, 251):
            self.store.save_chapter(n, {"title": f"Made-up {n}", "written": True, "memory_done": False})
        r = post(self.app, f"books/{self.pid}/read", {"chunk": 100})
        self.assertEqual(r["chunks"], 3)
        titles = [self.app.jobs.get(j)["title"] for j in r["jobs"]]
        self.assertEqual(titles, ["Read chapters 1–100", "Read chapters 101–200", "Read chapters 201–250"])
        self.assertEqual(self.app.jobs.get(r["jobs"][1])["state"], "waiting", "later chunks wait for the night")

    def test_characters_part_by_part_with_suggest_and_a_check(self):
        r = post(self.app, f"books/{self.pid}/cast/suggest", {"name": "Mira", "have": {"hair": "short silver"}, "parts": "rest"})
        self.assertNotIn("hair", r["parts"], "what you set stays yours")
        self.assertEqual(r["parts"]["age"], "a 30-year-old", "checked before you see it")
        c = post(self.app, f"books/{self.pid}/cast/save", {"name": "Mira", "parts": {**r["parts"], "hair": "short silver"},
                                                             "fixed_traits": "scar on the chin", "changes": "hair, clothes"})
        self.assertTrue(c["appearance"].startswith("a 30-year-old"))
        self.assertIn("short silver", c["appearance"])
        self.assertEqual(c["fixed_traits"], ["scar on the chin"])

    def test_change_this_scene_keeps_the_old_text_for_undo(self):
        self.store.save_chapter(1, {"title": "Made-up", "written": True, "memory_done": True})
        self.store.save_chapter_text(1, "# Chapter 1: Made-up\n\nMira lit the lamp.\n\n* * *\n\nThe made-up storm came.\n")
        ch = get(self.app, f"books/{self.pid}/chapters/1")
        self.assertEqual(len(ch["scenes"]), 2)
        r = post(self.app, f"books/{self.pid}/chapters/1/change", {"scene": 0, "change": "make her calmer"})
        self.assertEqual(self.wait(r["job"])["state"], "done")
        ch = get(self.app, f"books/{self.pid}/chapters/1")
        self.assertIn("calmer now", ch["text"])
        self.assertIn("The made-up storm came.", ch["text"], "the other scene stays")
        self.assertTrue(ch["changed_after_notes"])
        post(self.app, f"books/{self.pid}/chapters/1/undo")
        self.assertIn("Mira lit the lamp.", get(self.app, f"books/{self.pid}/chapters/1")["text"])

    def test_export_as_word_and_pdf(self):
        for n in (1, 2):
            self.store.save_chapter(n, {"title": f"Made-up {n}", "written": True})
            self.store.save_chapter_text(n, f"# Chapter {n}: Made-up {n}\n\nMira lit lamp number {n}. Ünïcödé café.\n\n* * *\n\nThe end of {n}.")
        word = Path(post(self.app, f"books/{self.pid}/export", {"format": "word"})["path"])
        from docx import Document
        doc = "\n".join(p.text for p in Document(str(word)).paragraphs)
        self.assertIn("Mira lit lamp number 2", doc)
        pdf = Path(post(self.app, f"books/{self.pid}/export", {"format": "pdf"})["path"])
        from pypdf import PdfReader
        reader = PdfReader(str(pdf))
        text = "\n".join(p.extract_text() for p in reader.pages)
        self.assertIn("Mira lit lamp number 1", text)
        self.assertIn("café", text)
        self.assertEqual(len(reader.pages), 3, "a title page and one page per chapter")

    def test_rewinding_needs_the_books_name_and_waits_in_recently_deleted(self):
        for n in (1, 2):
            self.store.save_chapter(n, {"title": f"Made-up {n}", "written": True})
            self.store.save_chapter_text(n, "Made-up.")
            self.store.snapshot(n)
        with self.assertRaises(Exception):
            post(self.app, f"books/{self.pid}/rewind", {"after": 1, "name": "lantern"})
        post(self.app, f"books/{self.pid}/rewind", {"after": 1, "name": "made-up lantern"})
        self.assertEqual(self.store.chapter_numbers(), [1])
        self.assertTrue(any(r["type"] == "chapters" for r in get(self.app, "bin")["rows"]))


if __name__ == "__main__":
    unittest.main()
