"""Lettering: speech bubbles, thoughts, shouts, narration boxes and sound effects for webtoon strips.

Bubbles sit in the white space above their panel (vertical-scroll style), never over the art, on the
side where the speaker stands in the panel (Gemma's look at the drawn panel first, else the storyboard's
placement), with the tail pointing down at the speaker. The gap above a panel grows to fit its bubbles.
The font follows the text: Malgun Gothic for Korean, Microsoft YaHei for Chinese and Japanese, Segoe UI
otherwise (the PC's own fonts; nothing is downloaded).
"""
from __future__ import annotations

import os
import re
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

FONT_SIZE = 27
PAD_X, PAD_Y, LINE_GAP = 26, 18, 6
MAX_TEXT_W = 330
MARGIN = 36
TAIL = 34
BASE_GAP = 200        # 1.0's gap between panels
INK = (20, 20, 20)
NARRATION_FILL = (246, 240, 226)

_WIN_FONTS = Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts"
FONT_CHOICES = {
    "hangul": ["malgunbd.ttf", "malgun.ttf"],
    "cjk": ["msyhbd.ttc", "msyh.ttc", "YuGothB.ttc", "meiryob.ttc"],
    "latin": ["seguisb.ttf", "segoeui.ttf", "arialbd.ttf", "arial.ttf"],
    "latin_bold": ["segoeuib.ttf", "arialbd.ttf", "seguisb.ttf"],
}
FALLBACKS = {  # for the self-check on other systems
    "hangul": ["/usr/share/fonts/truetype/nanum/NanumGothicBold.ttf", "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc"],
    "cjk": ["/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc", "/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc"],
    "latin": ["/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf"],
    "latin_bold": ["/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"],
}
_cache: dict = {}


def script_of(text: str) -> str:
    if re.search(r"[\uac00-\ud7af\u1100-\u11ff]", text):
        return "hangul"
    if re.search(r"[\u3040-\u30ff\u4e00-\u9fff]", text):
        return "cjk"
    return "latin"


def font(kind: str, size: int):
    key = (kind, size)
    if key not in _cache:
        found = None
        for name in FONT_CHOICES[kind]:
            if (_WIN_FONTS / name).is_file():
                found = str(_WIN_FONTS / name)
                break
        if not found:
            found = next((p for p in FALLBACKS[kind] if Path(p).is_file()), None)
        try:
            _cache[key] = ImageFont.truetype(found, size) if found else ImageFont.load_default(size=size)
        except (OSError, TypeError):
            _cache[key] = ImageFont.load_default()
    return _cache[key]


def wrap(text: str, f, max_w: int) -> list[str]:
    if script_of(text) != "latin" and " " not in text.strip():
        words, joiner = list(text.strip()), ""   # Chinese and Japanese wrap between characters
    else:
        words, joiner = text.split(), " "
    lines, cur = [], ""
    for w in words:
        trial = (cur + joiner + w) if cur else w
        if f.getlength(trial) <= max_w or not cur:
            cur = trial
        else:
            lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines


def measure(entry: dict) -> dict:
    """Size of one bubble before it's placed."""
    kind = entry.get("type", "speech")
    text = entry["text"].strip()
    if kind == "shout":
        text = text.upper() if script_of(text) == "latin" else text
    fkind = "latin_bold" if kind in ("shout", "sfx") and script_of(text) == "latin" else script_of(text)
    size = {"sfx": FONT_SIZE + 14, "shout": FONT_SIZE + 3, "narration": FONT_SIZE - 2}.get(kind, FONT_SIZE)
    f = font(fkind, size)
    lines = wrap(text, f, MAX_TEXT_W if kind != "narration" else MAX_TEXT_W + 120)
    line_h = int(size * 1.18) + LINE_GAP
    tw = max((f.getlength(line) for line in lines), default=0)
    th = line_h * len(lines) - LINE_GAP
    if kind in ("speech", "thought", "shout"):   # an ellipse needs room around the text block's corners
        w, h = int(tw * 1.2 + 2 * PAD_X + (16 if kind == "shout" else 0)), int(th * 1.3 + 2 * PAD_Y)
    else:
        w, h = int(tw + 2 * PAD_X), int(th + 2 * PAD_Y)
    return {**entry, "text": text, "lines": lines, "font": f, "line_h": line_h, "w": w, "h": h, "kind": kind}


def side_for(entry: dict, panel: dict, speakers_seen: list[str]) -> str:
    """left, center or right: from Gemma's look at the drawn panel, else the storyboard, else alternate."""
    if entry.get("type") in ("narration",):
        return "left"
    spk = entry.get("speaker") or ""
    look = panel.get("speaker_side")
    first_speaker = next((d.get("speaker") for d in panel.get("dialogue", [])
                          if d.get("type") in ("speech", "shout", "thought") and d.get("speaker")), "")
    if look in ("left", "center", "right") and spk and spk == first_speaker:
        return look
    pos = ((panel.get("placement") or {}).get(spk) or {}).get("position")
    if pos in ("left", "center", "right"):
        return pos
    if spk and spk not in speakers_seen:
        speakers_seen.append(spk)
    return "left" if (speakers_seen.index(spk) if spk in speakers_seen else 0) % 2 == 0 else "right"


def layout(panel: dict, width: int) -> tuple[list[dict], int]:
    """Bubbles for one panel, placed in the gap above it. Returns (bubbles, height the gap needs)."""
    seen: list[str] = []
    bubbles, y = [], MARGIN
    for entry in panel.get("dialogue", []) or []:
        if not (entry.get("text") or "").strip():
            continue
        b = measure(entry)
        side = side_for(entry, panel, seen)
        x = {"left": MARGIN, "right": width - MARGIN - b["w"], "center": (width - b["w"]) // 2}[side]
        speaking_here = not entry.get("speaker") or entry.get("speaker") in (panel.get("characters") or
                                                                            list((panel.get("placement") or {})))
        b.update({"x": max(MARGIN // 2, x), "y": y, "side": side, "tail": speaking_here})
        if speaking_here:         # only the lowest bubble on a side points at the speaker; tails never cross
            for earlier in bubbles:
                if earlier["side"] == side:
                    earlier["tail"] = False
        # a voice from outside the panel gets no tail: it mustn't point at someone else
        bubbles.append(b)
        y += b["h"] + 22
    need = y + (TAIL if bubbles else 0) + 10
    return bubbles, need


def draw_bubble(d: ImageDraw.ImageDraw, b: dict, tail_to_y: int, width: int) -> None:
    import math
    x0, y0, x1, y1 = b["x"], b["y"], b["x"] + b["w"], b["y"] + b["h"]
    kind = b["kind"]
    cx = {"left": x0 + b["w"] * 0.3, "right": x1 - b["w"] * 0.3, "center": (x0 + x1) / 2}[b["side"]]
    tip = (cx + {"left": -18, "right": 18, "center": 0}[b["side"]], tail_to_y) if b.get("tail", True) else None
    if kind == "narration":
        d.rectangle((x0, y0, x1, y1), fill=NARRATION_FILL, outline=INK, width=2)
    elif kind == "thought":
        d.ellipse((x0, y0, x1, y1), fill="white", outline=INK, width=3)
        if tip:
            for i, r in enumerate((10, 7, 5)):
                t = (i + 1) / 4
                px, py = cx + (tip[0] - cx) * t, y1 + (tip[1] - y1) * t
                d.ellipse((px - r, py - r, px + r, py + r), fill="white", outline=INK, width=2)
    elif kind == "shout":
        n, pts = 22, []
        for i in range(n * 2):
            a = math.pi * i / n
            r = 1.0 if i % 2 == 0 else 0.88
            pts.append(((x0 + x1) / 2 + math.cos(a) * (b["w"] / 2 + 16) * r,
                        (y0 + y1) / 2 + math.sin(a) * (b["h"] / 2 + 14) * r))
        if tip:
            d.polygon([(cx - 14, y1 - 4), tip, (cx + 14, y1 - 4)], fill="white", outline=INK)
        d.polygon(pts, fill="white", outline=INK, width=4)
    elif kind != "sfx":   # speech
        if tip:
            d.polygon([(cx - 16, y1 - 8), tip, (cx + 16, y1 - 8)], fill="white", outline=INK, width=3)
        d.ellipse((x0, y0, x1, y1), fill="white", outline=INK, width=3)
        if tip:   # the tail joins the bubble without a line across it
            d.polygon([(cx - 13, y1 - 10), (tip[0], tip[1] - 6), (cx + 13, y1 - 10)], fill="white")
    ty = y0 + (b["h"] - (b["line_h"] * len(b["lines"]) - LINE_GAP)) / 2
    for line in b["lines"]:
        lw = b["font"].getlength(line)
        tx = x0 + (b["w"] - lw) / 2 if kind != "narration" else x0 + PAD_X
        if kind == "sfx":
            d.text((tx, ty), line, font=b["font"], fill=INK, stroke_width=5, stroke_fill="white")
        else:
            d.text((tx, ty), line, font=b["font"], fill=INK)
        ty += b["line_h"]


def lettered_strip(panels: list[dict], width: int = 800, background=(255, 255, 255)) -> Image.Image:
    """panels: [{"file": path, "dialogue": [...], "placement": {...}, "speaker_side": ...}] in reading order."""
    scaled = []
    for p in panels:
        with Image.open(p["file"]) as im:
            im = im.convert("RGB")
            h = round(im.height * width / im.width)
            scaled.append(im.resize((width, h), Image.LANCZOS))
    plans = [layout(p, width) for p in panels]
    gaps = [max(BASE_GAP if i else 0, need) if bubbles else (BASE_GAP if i else 0)
            for i, (bubbles, need) in enumerate(plans)]
    total = sum(gaps) + sum(im.height for im in scaled) + 60
    strip = Image.new("RGB", (width, total), background)
    d = ImageDraw.Draw(strip)
    y = 0
    for im, (bubbles, need), gap in zip(scaled, plans, gaps):
        top = y + gap
        for b in bubbles:
            b = dict(b, y=y + b["y"] + max(0, gap - need))   # bubbles sit just above their panel
            draw_bubble(d, b, top + 18, width)
        strip.paste(im, (0, top))
        y = top + im.height
    return strip
