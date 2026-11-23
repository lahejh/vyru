"""A made-up 2,000-chapter book (asked for in the Books review, 23 Nov 2026), before a real book goes in: imported
through the chapter list, listed, searched, its notes read in chunks with a stand-in Gemma, and exported, all in
reasonable time. Made-up text only."""
from __future__ import annotations

import json
import random
import time
import unittest
from pathlib import Path

from app.server import route
from tests.helpers import AppTestCase

CHAPTERS = 2000
WORDS = ("lantern harbour tide rope gull keeper storm quay lamp oil glass wick night dawn boat net salt wind "
         "stair door bell chain anchor mist cliff rock shell wave sand pier mast sail coin map key").split()


def gemma(body):
    prompt = body.get("prompt") or ""
    if "TASK: Update the story memory" in json.dumps(body.get("messages") or []) or "Update the story memory" in prompt:
        return json.dumps({"summary": "Made-up summary.", "character_updates": [], "new_characters": [],
                           "threads_opened": [], "threads_resolved": [], "time": "evening", "weather": "fog", "knows": []})
    return json.dumps({"summary": "Made-up summary.", "character_updates": [], "new_characters": [], "threads_opened": [],
                       "threads_resolved": [], "time": "evening", "weather": "fog", "knows": []})


def post(app, path, body=None):
    return route(app, "POST", "/api/" + path, {}, body or {})


def get(app, path, **q):
    return route(app, "GET", "/api/" + path, {k: [str(v)] for k, v in q.items()}, {})


class TwoThousandChapters(AppTestCase):
    ollama_responder = staticmethod(gemma)

    def test_a_made_up_2000_chapter_book(self):
        rng = random.Random(7)
        lines = []
        for n in range(1, CHAPTERS + 1):
            body = " ".join(rng.choice(WORDS) for _ in range(380))
            if n == 1733:
                body += " The made-up violet lighthouse sang at midnight."
            lines.append(f"Chapter {n}\n\n{body}.")
        book = self.root / "made-up-2000.txt"
        book.write_text("\n\n".join(lines), encoding="utf-8")
        pid = post(self.app, "books", {"title": "Made-up Two Thousand", "about": "A made-up long book."})["id"]
        store = self.app.story(pid)

        t0 = time.time()
        rows = post(self.app, f"books/{pid}/import/split", {"path": str(book)})["chapters"]
        self.assertEqual(len(rows), CHAPTERS)
        r = post(self.app, f"books/{pid}/import/keep", {"chunk": 100, "overnight": True})
        split_s = time.time() - t0
        self.assertEqual(r["chapters"], CHAPTERS)
        self.assertEqual(r["chunks"], 20)
        self.assertLess(split_s, 90, f"splitting and keeping took {split_s:.0f} s")

        t0 = time.time()
        b = get(self.app, f"books/{pid}")
        list_s = time.time() - t0
        self.assertEqual(len(b["chapters"]), CHAPTERS)
        self.assertLess(list_s, 20, f"the chapter list took {list_s:.1f} s")

        from app.story.search import BookIndex
        t0 = time.time()
        hits = BookIndex(store).search('"violet lighthouse"', limit=5)
        search_s = time.time() - t0
        self.assertEqual(hits[0]["chapter"], 1733)
        self.assertLess(search_s, 120, f"indexing and searching took {search_s:.0f} s")

        # the first chunk read with a stand-in Gemma: early chapters are usable while the rest waits
        first = r["jobs"][0]
        self.app.runner.start_job(first)
        self.app.runner.start()
        end = time.time() + 240
        while time.time() < end and self.app.jobs.get(first)["state"] not in ("done", "failed"):
            time.sleep(0.2)
        self.assertEqual(self.app.jobs.get(first)["state"], "done", self.app.jobs.get(first).get("error_plain"))
        self.assertTrue((store.chapter(100) or {}).get("memory_done"))
        self.assertFalse((store.chapter(101) or {}).get("memory_done"))
        notes = get(self.app, f"books/{pid}/notes", upto=50)
        self.assertEqual(notes["upto"], 50)

        t0 = time.time()
        word = Path(post(self.app, f"books/{pid}/export", {"format": "word", "from": 1, "to": 200})["path"])
        pdf = Path(post(self.app, f"books/{pid}/export", {"format": "pdf"})["path"])
        export_s = time.time() - t0
        self.assertTrue(word.stat().st_size > 10_000)
        self.assertTrue(pdf.stat().st_size > 100_000)
        self.assertLess(export_s, 240, f"exports took {export_s:.0f} s")
        print(f"\n2,000 chapters: split+keep {split_s:.1f} s, list {list_s:.1f} s, search {search_s:.1f} s, "
              f"exports {export_s:.1f} s, PDF {pdf.stat().st_size // 1_000_000} MB")


if __name__ == "__main__":
    unittest.main()
