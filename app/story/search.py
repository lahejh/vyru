"""Full-text search through a long novel (hundreds of chapters), on this PC.

Each project keeps a small search index next to its story (story\\search.db, SQLite FTS5): every paragraph of
every chapter, with its chapter number. Changed chapters are indexed again before each search, so the index is
never out of date. It is used two ways: you search the book ("where did the lantern first appear?"), and
Gemma gets a few short earlier passages that matter for the chapter it writes, from chapters long past what its
story memory still holds in detail.
"""
from __future__ import annotations

import hashlib
import re
import sqlite3
from pathlib import Path

WORD = re.compile(r"[\w'’-]+", re.UNICODE)


class BookIndex:
    def __init__(self, store):
        self.store = store
        self.file = Path(store.root) / "search.db"

    def _db(self) -> sqlite3.Connection:
        db = sqlite3.connect(self.file)
        db.execute("CREATE VIRTUAL TABLE IF NOT EXISTS paras USING fts5(text, chapter UNINDEXED, para UNINDEXED, "
                   "tokenize='unicode61 remove_diacritics 2')")
        db.execute("CREATE TABLE IF NOT EXISTS seen(chapter INTEGER PRIMARY KEY, digest TEXT)")
        return db

    def refresh(self) -> int:
        """Indexes chapters that are new or changed since last time; returns how many were (re)indexed."""
        db = self._db()
        try:
            seen = dict(db.execute("SELECT chapter, digest FROM seen").fetchall())
            nums = self.store.chapter_numbers()
            done = 0
            for n in nums:
                text = self.store.chapter_text(n)
                digest = hashlib.sha1(text.encode("utf-8")).hexdigest()
                if seen.get(n) == digest:
                    continue
                db.execute("DELETE FROM paras WHERE chapter = ?", (n,))
                paras = [p.strip() for p in re.split(r"\n\s*\n", text) if p.strip() and not p.strip().startswith("# ")]
                db.executemany("INSERT INTO paras(text, chapter, para) VALUES (?,?,?)",
                               [(p, n, k) for k, p in enumerate(paras)])
                db.execute("INSERT OR REPLACE INTO seen(chapter, digest) VALUES (?,?)", (n, digest))
                done += 1
            for n in set(seen) - set(nums):   # a chapter that was removed
                db.execute("DELETE FROM paras WHERE chapter = ?", (n,))
                db.execute("DELETE FROM seen WHERE chapter = ?", (n,))
            db.commit()
            return done
        finally:
            db.close()

    @staticmethod
    def _query(text: str, any_word: bool = False) -> str:
        """Plain words -> an FTS query: "quoted phrases" stay phrases, other words must all appear (or any)."""
        phrases = re.findall(r'"([^"]+)"', text)
        rest = re.sub(r'"[^"]*"', " ", text)
        terms = [f'"{p.strip()}"' for p in phrases if p.strip()]
        terms += [f'"{w}"*' if len(w) > 3 else f'"{w}"' for w in WORD.findall(rest)]
        return (" OR " if any_word else " AND ").join(terms)

    def search(self, text: str, limit: int = 20, before: int | None = None, any_word: bool = False) -> list[dict]:
        """[{chapter, para, snippet, text}] best first. before: only chapters before this one."""
        q = self._query(text, any_word)
        if not q:
            return []
        self.refresh()
        db = self._db()
        try:
            where = "paras MATCH ?" + (" AND chapter < ?" if before else "")
            args = [q] + ([before] if before else []) + [limit]
            rows = db.execute(f"SELECT chapter, para, snippet(paras, 0, '[', ']', '…', 18), text FROM paras WHERE {where} "
                              "ORDER BY bm25(paras) LIMIT ?", args).fetchall()
        except sqlite3.OperationalError:
            return []
        finally:
            db.close()
        return [{"chapter": int(c), "para": int(p), "snippet": s, "text": t} for c, p, s, t in rows]


def earlier_passages(store, n: int, names: list[str], beat: str, recent: int = 5, limit: int = 3,
                     max_words: int = 450) -> str:
    """A few short passages from chapters long before n (older than the last few, which the memory holds in
    detail) about the people and things in this chapter's beat, for continuity in a long novel."""
    if n <= recent + 1:
        return ""
    idx = BookIndex(store)
    picked, used = [], 0
    keys = [f'"{x}"' for x in names if x] + [w for w in WORD.findall(beat or "") if len(w) > 5 and w[0].isupper()]
    seen = set()
    for key in keys[:8]:
        for hit in idx.search(key, limit=2, before=n - recent):
            if (hit["chapter"], hit["para"]) in seen:
                continue
            seen.add((hit["chapter"], hit["para"]))
            words = hit["text"].split()
            text = " ".join(words[:150]) + (" …" if len(words) > 150 else "")
            if used + min(len(words), 150) > max_words:
                break
            picked.append(f"(Chapter {hit['chapter']}) {text}")
            used += min(len(words), 150)
            break
        if len(picked) >= limit:
            break
    return "\n".join(picked)
