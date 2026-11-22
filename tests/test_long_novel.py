"""A novel-length made-up book (150 chapters, about 375,000 words): imported, searched in full, and earlier
passages found for continuity. Made-up text only, generated here."""
import random
import tempfile
import time
import unittest
from pathlib import Path

from app.story import importer
from app.story.search import BookIndex, earlier_passages
from app.story.store import StoryStore

NAMES = ["Mira Holt", "Oro Dane", "Tamsin Vey", "Kell Arbor", "Ysolde Marr", "Pell Quint"]
PLACES = ["the made-up harbour", "the salt market", "the lighthouse stair", "the reed marsh", "the iron bridge",
          "the old customs house", "the north pier", "the lantern guild"]
VERBS = ["walked along", "argued about", "remembered", "searched", "waited near", "hurried past", "studied", "mended"]
THINGS = ["a coil of rope", "the tide tables", "a sealed letter", "a broken oar", "the harbour bell", "a ledger",
          "a basket of eels", "the night watch roster"]


def made_up_novel(path: Path, chapters: int = 150, words_per_chapter: int = 2500, seed: int = 5) -> dict:
    rnd = random.Random(seed)
    planted = {}
    with open(path, "w", encoding="utf-8") as f:
        for n in range(1, chapters + 1):
            f.write(f"Chapter {n}: The {rnd.choice(['Tide', 'Bell', 'Marsh', 'Pier', 'Ledger'])} of Day {n}\n\n")
            words = 0
            para = []
            while words < words_per_chapter:
                s = (f"{rnd.choice(NAMES)} {rnd.choice(VERBS)} {rnd.choice(THINGS)} by {rnd.choice(PLACES)} "
                     f"while the {rnd.choice(['gulls', 'bells', 'boats', 'clouds'])} {rnd.choice(['circled', 'rang', 'drifted', 'gathered'])}.")
                para.append(s)
                words += len(s.split())
                if len(para) == 6:
                    f.write(" ".join(para) + "\n\n")
                    para = []
            if n == 3:
                f.write("Tamsin found the brass lantern with a cracked green lens under the customs house floor.\n\n")
                planted["lantern"] = 3
            if n == 97:
                f.write("Kell Arbor swore on the drowned ledger that the bridge toll was never paid.\n\n")
                planted["toll"] = 97
            if para:
                f.write(" ".join(para) + "\n\n")
    return planted


class LongNovelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dir = Path(tempfile.mkdtemp())
        cls.book = cls.dir / "made_up_novel.txt"
        cls.planted = made_up_novel(cls.book)
        cls.store = StoryStore(cls.dir / "story")
        t0 = time.time()
        cls.numbers = importer.import_into(cls.store, cls.book)
        cls.import_s = time.time() - t0
        t0 = time.time()
        cls.indexed = BookIndex(cls.store).refresh()
        cls.index_s = time.time() - t0

    def test_the_whole_book_is_imported_as_chapters(self):
        self.assertEqual(len(self.numbers), 150)
        total = sum(self.store.chapter(n)["words"] for n in self.numbers)
        self.assertGreater(total, 350_000)
        self.assertEqual(self.indexed, 150)
        self.assertLess(self.import_s + self.index_s, 120)

    def test_finds_one_sentence_in_the_whole_book_quickly(self):
        idx = BookIndex(self.store)
        t0 = time.time()
        hits = idx.search('"cracked green lens"')
        self.assertLess(time.time() - t0, 2.0)
        self.assertEqual(hits[0]["chapter"], self.planted["lantern"])
        self.assertIn("[cracked green lens]", hits[0]["snippet"])
        hits = idx.search("drowned ledger toll")
        self.assertEqual(hits[0]["chapter"], self.planted["toll"])
        self.assertEqual(idx.search("nothing like this appears anywhere"), [])

    def test_only_changed_chapters_are_indexed_again(self):
        idx = BookIndex(self.store)
        text = self.store.chapter_text(77)
        self.store.save_chapter_text(77, text + "\nPell Quint hid the silver compass in the reed marsh.\n")
        self.assertEqual(idx.refresh(), 1)
        self.assertEqual(idx.search("silver compass")[0]["chapter"], 77)

    def test_earlier_passages_for_a_late_chapter(self):
        past = earlier_passages(self.store, 140, ["Tamsin Vey"], "Tamsin returns to the customs house with the Lantern")
        self.assertTrue(past)
        chapters = [int(line.split(")")[0].split()[-1]) for line in past.splitlines()]
        self.assertTrue(all(c < 135 for c in chapters), chapters)   # only long-past chapters
        self.assertLessEqual(len(past.split()), 470)
        self.assertEqual(earlier_passages(self.store, 4, ["Tamsin Vey"], "x"), "")   # early on: memory holds it all
