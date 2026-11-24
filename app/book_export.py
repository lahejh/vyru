"""Export a book's text as a Word file or a PDF (decided 23 Nov 2026: in this build).

Word goes through python-docx (already on the PC). The PDF is written by Vyru itself, with one of the PC's own
TrueType fonts embedded, so any language's letters work and the text can be selected and searched; no new package is
needed. Files go into the book's project folder (exports) and are never deleted by Vyru.
"""
from __future__ import annotations

import os
import re
import struct
import time
import zlib
from pathlib import Path

FONTS_WINDOWS = ("georgia.ttf", "cambria.ttc", "times.ttf", "arial.ttf", "segoeui.ttf")
FONTS_OTHER = ("/usr/share/fonts/truetype/dejavu/DejaVuSerif.ttf", "/usr/share/fonts/truetype/liberation/LiberationSerif-Regular.ttf",
               "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf")


def _chapters(store, a=None, b=None) -> list[tuple[int, str, str]]:
    out = []
    for n in store.chapter_numbers():
        if (a and n < int(a)) or (b and n > int(b)):
            continue
        text = store.chapter_text(n)
        ch = store.chapter(n) or {}
        title = ch.get("title") or f"Chapter {n}"
        body = re.sub(r"^#.*\n+", "", text or "").strip()
        out.append((n, title, body))
    return out


def export(app, pid: str, store, fmt: str = "word", a=None, b=None) -> Path:
    row = app.db.one("SELECT name, folder FROM projects WHERE id=?", (pid,))
    chapters = _chapters(store, a, b)
    if not chapters:
        raise ValueError("There are no chapters to export yet.")
    folder = app.paths.projects / row["folder"] / "exports"
    folder.mkdir(parents=True, exist_ok=True)
    safe = re.sub(r'[\\/:*?"<>|]+', " ", row["name"]).strip()[:60] or "Book"
    span = f" (chapters {chapters[0][0]}–{chapters[-1][0]})" if (a or b) else ""
    if fmt == "pdf":
        out = folder / f"{safe}{span}.pdf"
        write_pdf(out, row["name"], chapters, store.story().get("language", ""))
    else:
        out = folder / f"{safe}{span}.docx"
        write_docx(out, row["name"], chapters)
    app.log.write("book_exported", format=fmt, chapters=len(chapters))
    return out


def write_docx(out: Path, title: str, chapters) -> Path:
    from docx import Document
    from docx.enum.text import WD_BREAK
    from docx.shared import Pt
    doc = Document()
    doc.styles["Normal"].font.size = Pt(11.5)
    doc.add_heading(title, level=0)
    for k, (n, name, body) in enumerate(chapters):
        if k:
            doc.add_paragraph().add_run().add_break(WD_BREAK.PAGE)
        doc.add_heading(name if name.lower().startswith("chapter") else f"Chapter {n}: {name}", level=1)
        for para in re.split(r"\n\s*\n", body):
            para = para.strip()
            if not para:
                continue
            if para in ("* * *", "***"):
                doc.add_paragraph("* * *").alignment = 1
            else:
                doc.add_paragraph(re.sub(r"\s*\n\s*", " ", para))
    doc.save(str(out))
    return out


# ------------------------------------------------------------------ a small PDF writer with an embedded TrueType font

def _is_file(p: Path) -> bool:
    try:
        return p.is_file()
    except OSError:   # a folder this program may not look into: not there for it
        return False


def find_font() -> Path:
    win = Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts"
    for name in FONTS_WINDOWS:
        if _is_file(win / name) and name.endswith(".ttf"):
            return win / name
    for p in FONTS_OTHER:
        if _is_file(Path(p)):
            return Path(p)
    here = Path(__file__).resolve().parent.parent / "fonts"
    for p in sorted(here.glob("*.ttf")):
        return p
    raise ValueError("No font was found on this PC to write the PDF with.")


class TrueType:
    """Just enough of a TrueType font for a PDF: letters to glyphs (cmap 4 and 12), widths, a few metrics."""

    def __init__(self, path: Path):
        self.data = Path(path).read_bytes()
        d = self.data
        n = struct.unpack(">H", d[4:6])[0]
        self.tables = {}
        for i in range(n):
            tag, _, off, length = struct.unpack(">4sIII", d[12 + 16 * i: 28 + 16 * i])
            self.tables[tag.decode("latin-1")] = (off, length)
        head = self.tables["head"][0]
        self.upem = struct.unpack(">H", d[head + 18: head + 20])[0]
        self.bbox = struct.unpack(">hhhh", d[head + 36: head + 44])
        hhea = self.tables["hhea"][0]
        self.ascent, self.descent = struct.unpack(">hh", d[hhea + 4: hhea + 8])
        n_hmetrics = struct.unpack(">H", d[hhea + 34: hhea + 36])[0]
        hmtx = self.tables["hmtx"][0]
        self.adv = [struct.unpack(">H", d[hmtx + 4 * i: hmtx + 4 * i + 2])[0] for i in range(n_hmetrics)]
        self.cmap = self._cmap()

    def _cmap(self) -> dict[int, int]:
        d = self.data
        base = self.tables["cmap"][0]
        n = struct.unpack(">H", d[base + 2: base + 4])[0]
        best = None
        for i in range(n):
            pid, eid, off = struct.unpack(">HHI", d[base + 4 + 8 * i: base + 12 + 8 * i])
            fmt = struct.unpack(">H", d[base + off: base + off + 2])[0]
            if fmt == 12 and (pid, eid) in ((3, 10), (0, 4), (0, 6)):
                best = (12, base + off)
                break
            if fmt == 4 and (pid, eid) in ((3, 1), (0, 3)) and not best:
                best = (4, base + off)
        out: dict[int, int] = {}
        if not best:
            return out
        fmt, at = best
        if fmt == 12:
            groups = struct.unpack(">I", d[at + 12: at + 16])[0]
            for g in range(groups):
                start, end, gid = struct.unpack(">III", d[at + 16 + 12 * g: at + 28 + 12 * g])
                for c in range(start, min(end, start + 70000) + 1):
                    out[c] = gid + c - start
            return out
        seg = struct.unpack(">H", d[at + 6: at + 8])[0] // 2
        ends = struct.unpack(f">{seg}H", d[at + 14: at + 14 + 2 * seg])
        starts = struct.unpack(f">{seg}H", d[at + 16 + 2 * seg: at + 16 + 4 * seg])
        deltas = struct.unpack(f">{seg}h", d[at + 16 + 4 * seg: at + 16 + 6 * seg])
        ro_at = at + 16 + 6 * seg
        offsets = struct.unpack(f">{seg}H", d[ro_at: ro_at + 2 * seg])
        for k in range(seg):
            for c in range(starts[k], ends[k] + 1):
                if c == 0xFFFF:
                    continue
                if offsets[k] == 0:
                    gid = (c + deltas[k]) & 0xFFFF
                else:
                    p = ro_at + 2 * k + offsets[k] + 2 * (c - starts[k])
                    gid = struct.unpack(">H", d[p: p + 2])[0]
                    if gid:
                        gid = (gid + deltas[k]) & 0xFFFF
                out[c] = gid
        return out

    def width(self, gid: int) -> int:
        a = self.adv[gid] if gid < len(self.adv) else self.adv[-1]
        return round(a * 1000 / self.upem)

    def text_width(self, text: str, size: float) -> float:
        return sum(self.width(self.cmap.get(ord(ch), 0)) for ch in text) * size / 1000


def _wrap(font: TrueType, text: str, size: float, width: float) -> list[str]:
    lines, cur = [], ""
    for word in text.split():
        trial = f"{cur} {word}".strip()
        if cur and font.text_width(trial, size) > width:
            lines.append(cur)
            cur = word
        else:
            cur = trial
    if cur:
        lines.append(cur)
    return lines


def write_pdf(out: Path, title: str, chapters, language: str = "") -> Path:
    """A5-ish pages (A4 here), 11.5 pt text, chapter titles at 18 pt, each chapter on a new page."""
    font = TrueType(find_font())
    W, H, M = 595.0, 842.0, 64.0
    size, lead, tsize = 11.5, 16.0, 18.0
    used: set[int] = set()
    pages: list[list[tuple[float, float, float, str]]] = []
    page: list = []
    y = H - M

    def new_page():
        nonlocal page, y
        if page:
            pages.append(page)
        page, y = [], H - M

    def line(text, sz, x=M):
        nonlocal y
        if y - sz < M:
            new_page()
        y -= sz * 1.4 if sz > size else lead
        page.append((x, y, sz, text))
        used.update(font.cmap.get(ord(c), 0) for c in text)
    # title page
    y = H * 0.62
    tw = font.text_width(title, 28)
    page.append(((W - tw) / 2, y, 28.0, title))
    used.update(font.cmap.get(ord(c), 0) for c in title)
    for n, name, body in chapters:
        new_page()
        heading = name if name.lower().startswith("chapter") else f"Chapter {n}: {name}"
        for ln in _wrap(font, heading, tsize, W - 2 * M):
            line(ln, tsize)
        y -= lead
        for para in re.split(r"\n\s*\n", body):
            para = re.sub(r"\s*\n\s*", " ", para.strip())
            if not para:
                continue
            if para in ("* * *", "***"):
                line("* * *", size, (W - font.text_width("* * *", size)) / 2)
                y -= lead / 2
                continue
            for ln in _wrap(font, para, size, W - 2 * M):
                line(ln, size)
            y -= lead * 0.45
    if page:
        pages.append(page)

    objs: list[bytes] = []

    def add(b: bytes) -> int:
        objs.append(b)
        return len(objs)
    ff = zlib.compress(font.data)
    file_id = add(b"<< /Length %d /Filter /FlateDecode /Length1 %d >>\nstream\n" % (len(ff), len(font.data)) + ff + b"\nendstream")
    x0, y0, x1, y1 = (round(v * 1000 / font.upem) for v in font.bbox)
    desc = add(("<< /Type /FontDescriptor /FontName /VyruBookFont /Flags 32 /FontBBox [%d %d %d %d] /ItalicAngle 0 "
                "/Ascent %d /Descent %d /CapHeight %d /StemV 80 /FontFile2 %d 0 R >>" % (
                    x0, y0, x1, y1, round(font.ascent * 1000 / font.upem), round(font.descent * 1000 / font.upem),
                    round(font.ascent * 700 / font.upem), file_id)).encode())
    widths = " ".join(f"{g} [{font.width(g)}]" for g in sorted(used))
    cid = add(("<< /Type /Font /Subtype /CIDFontType2 /BaseFont /VyruBookFont /CIDSystemInfo << /Registry (Adobe) "
               "/Ordering (Identity) /Supplement 0 >> /FontDescriptor %d 0 R /DW 500 /W [%s] /CIDToGIDMap /Identity >>"
               % (desc, widths)).encode())
    rev = {}
    for ch_code, g in font.cmap.items():
        if g in used and g not in rev:
            rev[g] = ch_code
    bf = "\n".join(f"<{g:04X}> <{(''.join(f'{u:04X}' for u in _utf16(rev[g])))}>" for g in sorted(rev))
    cmap = ("/CIDInit /ProcSet findresource begin 12 dict begin begincmap /CIDSystemInfo << /Registry (Adobe) /Ordering "
            "(UCS) /Supplement 0 >> def /CMapName /Adobe-Identity-UCS def /CMapType 2 def 1 begincodespacerange <0000> "
            f"<FFFF> endcodespacerange {len(rev)} beginbfchar\n{bf}\nendbfchar endcmap CMapName currentdict /CMap "
            "defineresource pop end end").encode()
    tounicode = add(b"<< /Length %d >>\nstream\n" % len(cmap) + cmap + b"\nendstream")
    font_id = add(("<< /Type /Font /Subtype /Type0 /BaseFont /VyruBookFont /Encoding /Identity-H /DescendantFonts [%d 0 R] "
                   "/ToUnicode %d 0 R >>" % (cid, tounicode)).encode())
    pages_id_placeholder = len(objs) + 1 + 2 * len(pages)
    kids = []
    for pg in pages:
        ops = ["BT"]
        for x, yy, sz, text in pg:
            hexs = "".join(f"{font.cmap.get(ord(c), 0):04X}" for c in text)
            ops.append(f"/F1 {sz:.1f} Tf 1 0 0 1 {x:.2f} {yy:.2f} Tm <{hexs}> Tj")
        ops.append("ET")
        stream = zlib.compress("\n".join(ops).encode())
        content = add(b"<< /Length %d /Filter /FlateDecode >>\nstream\n" % len(stream) + stream + b"\nendstream")
        kids.append(add(("<< /Type /Page /Parent %d 0 R /MediaBox [0 0 %d %d] /Resources << /Font << /F1 %d 0 R >> >> "
                         "/Contents %d 0 R >>" % (pages_id_placeholder, W, H, font_id, content)).encode()))
    pages_id = add(("<< /Type /Pages /Kids [%s] /Count %d >>" % (" ".join(f"{k} 0 R" for k in kids), len(kids))).encode())
    assert pages_id == pages_id_placeholder
    info = add(("<< /Title <%s> /Producer (Vyru) /CreationDate (D:%s) >>" % (
        "FEFF" + "".join(f"{u:04X}" for ch in title for u in _utf16(ord(ch))), time.strftime("%Y%m%d%H%M%S"))).encode())
    catalog = add(("<< /Type /Catalog /Pages %d 0 R%s >>" % (pages_id, f" /Lang ({language[:2].lower()})" if language else "")).encode())
    buf = bytearray(b"%PDF-1.7\n%\xe2\xe3\xcf\xd3\n")
    offsets = []
    for i, o in enumerate(objs, 1):
        offsets.append(len(buf))
        buf += f"{i} 0 obj\n".encode() + o + b"\nendobj\n"
    xref = len(buf)
    buf += f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode()
    buf += b"".join(f"{o:010d} 00000 n \n".encode() for o in offsets)
    buf += f"trailer\n<< /Size {len(objs) + 1} /Root {catalog} 0 R /Info {info} 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    out.write_bytes(bytes(buf))
    return out


def _utf16(code: int) -> list[int]:
    if code < 0x10000:
        return [code]
    code -= 0x10000
    return [0xD800 + (code >> 10), 0xDC00 + (code & 0x3FF)]
