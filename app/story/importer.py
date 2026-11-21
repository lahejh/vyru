"""Importing a novel you already have: Word (.docx), text (.txt, .md) or PDF.

The file is read, split into chapters at its chapter headings (Word heading styles, or lines such as
"Chapter 12", "CHAPTER XII", "Chapter Twelve: The Gate", "Prologue", "Epilogue", "第12章", "12화",
"# 12"), and saved as chapters of the project. A book with no headings at all is cut into parts of
about the chapter length you set, at paragraph ends. Then Gemma builds the story memory once, chapter
by chapter, and the characters it finds wait for you to confirm (keep, merge or remove).
"""
from __future__ import annotations

import re
from pathlib import Path

ROMAN = re.compile(r"^(?=[MDCLXVI])M{0,3}(CM|CD|D?C{0,3})(XC|XL|L?X{0,3})(IX|IV|V?I{0,3})$", re.I)
NUMBER_WORDS = ("one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen "
                "seventeen eighteen nineteen twenty thirty forty fifty sixty seventy eighty ninety hundred").split()
HEADING = re.compile(
    r"^\s*(?:#{1,3}\s*)?(?:"
    r"(?:chapter|chap\.?|ch\.|episode|part)\s+(?P<num>\d+|[ivxlcdm]+|[a-z]+(?:[\s-][a-z]+)?)\b"
    r"|(?P<special>prologue|epilogue|interlude|afterword|side story)\b"
    r"|第\s*(?P<cjk>[\d一二三四五六七八九十百千零]+)\s*[章话話回]"
    r"|(?P<ko>\d+)\s*[화장]"
    r"|(?P<bare>\d{1,4})\s*$"
    r")\s*(?:[:.\-–—]\s*(?P<title>.{0,120}))?\s*$", re.I)


class ImportProblem(ValueError):
    pass


def read_file(path: Path) -> list[tuple[str, str]]:
    """The book as (style, text) paragraphs. style is "heading" for Word headings, else ""."""
    path = Path(path)
    ext = path.suffix.lower()
    if ext == ".docx":
        try:
            import docx
        except ImportError:
            raise ImportProblem("Reading Word files needs python-docx, which isn't installed.") from None
        doc = docx.Document(str(path))
        out = []
        for p in doc.paragraphs:
            style = (p.style.name or "").lower() if p.style is not None else ""
            out.append(("heading" if style.startswith(("heading", "title")) else "", p.text))
        return out
    if ext == ".pdf":
        try:
            from pypdf import PdfReader
        except ImportError:
            raise ImportProblem("Reading PDF files needs pypdf, which isn't installed.") from None
        reader = PdfReader(str(path))
        text = "\n".join((page.extract_text() or "") for page in reader.pages)
        if len(text.split()) < 50 and len(reader.pages) > 2:
            raise ImportProblem("This PDF has no readable text (it may be scanned pages). Export it as Word or text "
                                "from the program you wrote it in.")
        return _paragraphs(_unwrap_pdf(text))
    if ext in (".txt", ".md", ".text", ""):
        raw = path.read_bytes()
        for enc in ("utf-8-sig", "utf-16"):
            try:
                text = raw.decode(enc)
                if enc == "utf-16" and not raw[:2] in (b"\xff\xfe", b"\xfe\xff"):
                    raise UnicodeDecodeError(enc, b"", 0, 1, "no BOM")
                break
            except UnicodeDecodeError:
                continue
        else:
            text = raw.decode("cp1252", errors="replace")
        return _paragraphs(text)
    raise ImportProblem("Vyru can import Word (.docx), text (.txt) or PDF files. Save the novel in one of those.")


def _paragraphs(text: str) -> list[tuple[str, str]]:
    return [("", line) for line in text.replace("\r\n", "\n").replace("\r", "\n").split("\n")]


def _unwrap_pdf(text: str) -> str:
    """PDF text breaks lines inside paragraphs; join them back, keep blank lines and short heading lines."""
    out = []
    for line in text.splitlines():
        s = line.strip()
        if out and out[-1] and s and not HEADING.match(s) and not HEADING.match(out[-1]) \
                and not re.search(r"[.!?…\"”’)]$", out[-1]):
            out[-1] = out[-1] + (" " if not out[-1].endswith("-") else "") + s
        else:
            out.append(s)
    return "\n".join(out)


def _is_heading(style: str, text: str) -> re.Match | None:
    s = text.strip()
    if not s or len(s) > 140:
        return None
    m = HEADING.match(s)
    if m and m.group("num"):
        num = m.group("num").lower()
        if not (num.isdigit() or ROMAN.match(num) or all(w in NUMBER_WORDS for w in re.split(r"[\s-]", num))):
            return None
    if m and m.group("bare") and style != "heading":
        return None  # a bare number counts only as a Word heading (too easy to confuse with text otherwise)
    if m:
        return m
    if style == "heading":
        return re.match(r"^(?P<title>.+)$", s)
    return None


def split_chapters(paras: list[tuple[str, str]], fallback_words: int = 3000) -> list[dict]:
    """[{"title": ..., "text": ...}] in book order."""
    chapters: list[dict] = []
    front: list[str] = []
    current = None
    for style, text in paras:
        m = _is_heading(style, text)
        if m:
            if current is not None:
                chapters.append(current)
            title = (m.groupdict().get("title") or "").strip() if m.groupdict() else ""
            special = (m.groupdict().get("special") or "") if m.groupdict() else ""
            current = {"title": title or special.title() or "", "heading": text.strip(), "lines": []}
            continue
        if current is None:
            front.append(text)
        else:
            current["lines"].append(text)
    if current is not None:
        chapters.append(current)
    out = []
    for c in chapters:
        body = _tidy("\n".join(c["lines"]))
        if len(body.split()) >= 30:
            out.append({"title": c["title"], "text": body})
        elif out:  # a heading with almost nothing under it (a part title): joined to what follows
            continue
    front_text = _tidy("\n".join(front))
    if out and len(front_text.split()) >= 200:  # a long opening before the first heading is a chapter of its own
        out.insert(0, {"title": "Opening", "text": front_text})
    if not out:
        out = _cut_by_length(_tidy("\n".join(t for _, t in paras)), fallback_words)
    return out


def _tidy(text: str) -> str:
    text = re.sub(r"[ \t]+\n", "\n", text)
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def _cut_by_length(text: str, target: int) -> list[dict]:
    paras = [p for p in re.split(r"\n\s*\n|\n", text) if p.strip()]
    parts, cur, n = [], [], 0
    for p in paras:
        cur.append(p)
        n += len(p.split())
        if n >= target:
            parts.append("\n\n".join(cur))
            cur, n = [], 0
    if cur:
        if parts and n < target * 0.3:
            parts[-1] += "\n\n" + "\n\n".join(cur)
        else:
            parts.append("\n\n".join(cur))
    return [{"title": "", "text": t} for t in parts if t.strip()]


def import_into(store, path: Path, fallback_words: int = 3000) -> list[int]:
    """Read a novel and add its chapters after the project's last chapter. Returns the new chapter numbers."""
    chapters = split_chapters(read_file(path), fallback_words)
    if not chapters:
        raise ImportProblem("No text was found in that file.")
    start = (max(store.chapter_numbers()) + 1) if store.chapter_numbers() else 1
    numbers = []
    for i, c in enumerate(chapters):
        n = start + i
        title = c["title"] or f"Chapter {n}"
        store.save_chapter_text(n, f"# Chapter {n}: {title}\n\n{c['text']}\n")
        store.save_chapter(n, {"number": n, "title": title, "source": "imported", "written": True,
                               "memory_done": False, "words": len(c["text"].split()), "plan": None, "scenes_text": []})
        numbers.append(n)
    return numbers
