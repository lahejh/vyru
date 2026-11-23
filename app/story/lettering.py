"""Lettering: speech bubbles, thoughts, shouts, inner monologue, threats, captions, system windows and sound
effects for webtoon strips (your earlier pipeline's rules, 22 Nov 2026).

Bubbles sit in the white space above their panel (vertical-scroll style), never over the art, on the side where
the speaker stands (Gemma's look at the drawn panel first, else the storyboard's placement), with the tail pointing
down at the speaker. Latin text is set in capitals, about 3 % of the strip's width: Comic Neue Bold for words,
Bangers for sound effects (both free, in C:\\Vyru\\fonts); Korean and Chinese/Japanese use the PC's own fonts.
Spacing follows the strip's width W: about 0.55 W between panels (up to 1.3 W when bubbles sit there), 2.5 W at a
scene change; the gutter is white for the present and black for flashbacks.
"""
from __future__ import annotations

import os
import re
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

FONT_SIZE = 24          # about 3 % of the 800 px strip
PAD_X, PAD_Y, LINE_GAP = 26, 18, 6
MAX_TEXT_W = 330
MARGIN = 36
TAIL = 34
GAP_W, GAP_MAX_W, SCENE_GAP_W = 0.55, 1.3, 2.5   # between panels, with bubbles at most, at a scene change
INK = (20, 20, 20)
NARRATION_FILL = (246, 240, 226)
SYSTEM_FILL, SYSTEM_EDGE, SYSTEM_INK = (14, 30, 58), (110, 190, 255), (225, 242, 255)
KINDS = ("speech", "thought", "shout", "monologue", "threat", "narration", "caption", "system", "sfx")

_WIN_FONTS = Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts"
_VYRU_FONTS = Path(__file__).resolve().parents[2] / "fonts"
FONT_CHOICES = {
    "comic": ["ComicNeue-Bold.ttf"], "bangers": ["Bangers-Regular.ttf"],
    "hangul": ["malgunbd.ttf", "malgun.ttf"],
    "cjk": ["msyhbd.ttc", "msyh.ttc", "YuGothB.ttc", "meiryob.ttc"],
    "latin": ["seguisb.ttf", "segoeui.ttf", "arialbd.ttf", "arial.ttf"],
    "latin_bold": ["segoeuib.ttf", "arialbd.ttf", "seguisb.ttf"],
}
FALLBACKS = {  # for the self-check on other systems
    "comic": ["/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"], "bangers": ["/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"],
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
            for folder in (_VYRU_FONTS, _WIN_FONTS):
                if (folder / name).is_file():
                    found = str(folder / name)
                    break
            if found:
                break
        if not found and kind in ("comic", "bangers"):   # before the fonts are downloaded
            return font("latin_bold", size)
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
    kind = kind if kind in KINDS else "speech"
    text = entry["text"].strip()
    latin = script_of(text) == "latin"
    if latin:
        text = text.upper()   # webtoon lettering is all capitals
    fkind = ("bangers" if kind == "sfx" else "comic") if latin else script_of(text)
    size = {"sfx": FONT_SIZE + 18, "shout": FONT_SIZE + 4, "threat": FONT_SIZE + 2, "narration": FONT_SIZE - 2,
            "caption": FONT_SIZE - 2, "system": FONT_SIZE - 2}.get(kind, FONT_SIZE)
    f = font(fkind, size)
    boxed = kind in ("narration", "caption", "system")
    lines = wrap(text, f, MAX_TEXT_W if not boxed else MAX_TEXT_W + 120)
    line_h = int(size * 1.18) + LINE_GAP
    tw = max((f.getlength(line) for line in lines), default=0)
    th = line_h * len(lines) - LINE_GAP
    if kind in ("speech", "thought", "shout", "monologue", "threat"):   # rounded shapes need room at the corners
        extra = {"shout": 16, "thought": 24, "monologue": 12}.get(kind, 0)
        w, h = int(tw * 1.2 + 2 * PAD_X + extra), int(th * 1.3 + 2 * PAD_Y + extra // 2)
    elif kind == "system":
        w, h = int(tw + 2 * PAD_X + 16), int(th + 2 * PAD_Y + 26)   # room for the window's title bar
    else:
        w, h = int(tw + 2 * PAD_X), int(th + 2 * PAD_Y)
    return {**entry, "text": text, "lines": lines, "font": f, "line_h": line_h, "w": w, "h": h, "kind": kind}


def side_for(entry: dict, panel: dict, speakers_seen: list[str]) -> str:
    """left, center or right: from Gemma's look at the drawn panel, else the storyboard, else alternate."""
    if entry.get("type") in ("narration", "caption"):
        return "left"
    if entry.get("type") == "system":
        return "center"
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
        moved = (panel.get("bubble_moves") or {}).get(str(len(bubbles)))   # you dragged it (in 800-wide pixels)
        if moved:
            b["x"] = int(min(max(0, b["x"] + moved[0] * width / 800), width - b["w"]))
            b["y"] = int(max(0, b["y"] + moved[1] * width / 800))
        if speaking_here:         # only the lowest bubble on a side points at the speaker; tails never cross
            for earlier in bubbles:
                if earlier["side"] == side:
                    earlier["tail"] = False
        # a voice from outside the panel gets no tail: it mustn't point at someone else
        bubbles.append(b)
        y += b["h"] + 22
    need = y + (TAIL if bubbles else 0) + 10
    return bubbles, need


def _cloud(cx, cy, rx, ry, bumps=12):
    import math
    out = []
    for i in range(bumps):
        a = 2 * math.pi * i / bumps
        r = min(rx, ry) * 0.36
        out.append((cx + math.cos(a) * (rx - r * 0.6), cy + math.sin(a) * (ry - r * 0.6), r))
    return out


def draw_bubble(d: ImageDraw.ImageDraw, b: dict, tail_to_y: int, width: int) -> None:
    import math
    x0, y0, x1, y1 = b["x"], b["y"], b["x"] + b["w"], b["y"] + b["h"]
    kind = b["kind"]
    cx = {"left": x0 + b["w"] * 0.3, "right": x1 - b["w"] * 0.3, "center": (x0 + x1) / 2}[b["side"]]
    tip = (cx + {"left": -18, "right": 18, "center": 0}[b["side"]], tail_to_y) if b.get("tail", True) else None
    ink = INK
    if kind in ("narration", "caption"):
        d.rectangle((x0, y0, x1, y1), fill=NARRATION_FILL, outline=INK, width=2)
    elif kind == "system":   # a game-style system window
        d.rounded_rectangle((x0, y0, x1, y1), radius=8, fill=SYSTEM_FILL, outline=SYSTEM_EDGE, width=3)
        d.line((x0 + 10, y0 + 18, x1 - 10, y0 + 18), fill=SYSTEM_EDGE, width=2)
        ink = SYSTEM_INK
    elif kind == "thought":   # a cloud, with a trail of small puffs
        ccx, ccy = (x0 + x1) / 2, (y0 + y1) / 2
        puffs = _cloud(ccx, ccy, b["w"] / 2, b["h"] / 2)
        for px, py, r in puffs:
            d.ellipse((px - r, py - r, px + r, py + r), fill="white", outline=INK, width=3)
        for px, py, r in puffs:
            d.ellipse((px - r + 3, py - r + 3, px + r - 3, py + r - 3), fill="white")
        d.ellipse((x0 + b["w"] * 0.12, y0 + b["h"] * 0.12, x1 - b["w"] * 0.12, y1 - b["h"] * 0.12), fill="white")
        if tip:
            for i, r in enumerate((10, 7, 5)):
                t = (i + 1) / 4
                px, py = cx + (tip[0] - cx) * t, y1 + (tip[1] - y1) * t
                d.ellipse((px - r, py - r, px + r, py + r), fill="white", outline=INK, width=2)
    elif kind == "monologue":   # inner monologue: a soft, fuzzy edge, no tail
        for k, grey in ((10, 236), (6, 214), (3, 190)):
            d.ellipse((x0 - k, y0 - k, x1 + k, y1 + k), fill=(grey, grey, grey))
        d.ellipse((x0, y0, x1, y1), fill="white")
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
    elif kind == "threat":   # black bubble, white letters
        if tip:
            d.polygon([(cx - 16, y1 - 8), tip, (cx + 16, y1 - 8)], fill=INK)
        d.ellipse((x0, y0, x1, y1), fill=INK, outline=INK, width=3)
        ink = (250, 250, 250)
    elif kind != "sfx":   # speech
        if tip:
            d.polygon([(cx - 16, y1 - 8), tip, (cx + 16, y1 - 8)], fill="white", outline=INK, width=3)
        d.ellipse((x0, y0, x1, y1), fill="white", outline=INK, width=3)
        if tip:   # the tail joins the bubble without a line across it
            d.polygon([(cx - 13, y1 - 10), (tip[0], tip[1] - 6), (cx + 13, y1 - 10)], fill="white")
    ty = y0 + (b["h"] - (b["line_h"] * len(b["lines"]) - LINE_GAP)) / 2 + (8 if kind == "system" else 0)
    for line in b["lines"]:
        lw = b["font"].getlength(line)
        tx = x0 + (b["w"] - lw) / 2 if kind not in ("narration", "caption") else x0 + PAD_X
        if kind == "sfx":
            d.text((tx, ty), line, font=b["font"], fill=INK, stroke_width=5, stroke_fill="white")
        else:
            d.text((tx, ty), line, font=b["font"], fill=ink)
        ty += b["line_h"]


def gaps_for(panels: list[dict], plans: list, width: int) -> list[int]:
    """The space above each panel: 0.55 W, more for its bubbles (up to 1.3 W), 2.5 W at a scene change."""
    out = []
    for i, (p, (bubbles, need)) in enumerate(zip(panels, plans)):
        if i == 0:
            out.append(need if bubbles else 0)
            continue
        base = int((SCENE_GAP_W if p.get("scene_change") else GAP_W) * width)
        before = panels[i - 1].get("space_after")   # pacing by spacing (the storyboard says where the scroll pauses)
        if before == "long":
            base = max(base, int(1.6 * width))
        elif before == "none" and not p.get("scene_change"):
            base = int(0.25 * width)
        out.append(max(base, min(need, int(max(GAP_MAX_W * width, base)))) if bubbles else base)
        if bubbles and need > out[-1]:
            out[-1] = need   # never cut a bubble off
    return out


def lettered_strip(panels: list[dict], width: int = 800, background=(255, 255, 255)) -> Image.Image:
    """panels: [{"file": path, "dialogue": [...], "placement": {...}, "speaker_side": ..., "scene_change": bool,
    "flashback": bool}] in reading order. A flashback panel's gutter is black."""
    scaled = []
    for p in panels:
        with Image.open(p["file"]) as im:
            im = im.convert("RGB")
            h = round(im.height * width / im.width)
            scaled.append(im.resize((width, h), Image.LANCZOS))
    plans = [layout(p, width) for p in panels]
    gaps = gaps_for(panels, plans, width)
    total = sum(gaps) + sum(im.height for im in scaled) + int(GAP_W * width)
    strip = Image.new("RGB", (width, total), background)
    d = ImageDraw.Draw(strip)
    y = 0
    for k, (p, im, (bubbles, need), gap) in enumerate(zip(panels, scaled, plans, gaps)):
        top = y + gap
        if p.get("flashback"):   # black gutter around a flashback (from the gap above to the gap below)
            below = gaps[k + 1] if k + 1 < len(gaps) else int(GAP_W * width)
            d.rectangle((0, y, width, top + im.height + below), fill=(0, 0, 0))
        for b in bubbles:
            b = dict(b, y=y + b["y"] + max(0, gap - need))   # bubbles sit just above their panel
            draw_bubble(d, b, top + 18, width)
        strip.paste(im, (0, top))
        y = top + im.height
    return strip
