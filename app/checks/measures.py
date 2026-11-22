"""Measurements behind each quality check. Each function takes a picture
(a PIL image in RGB) and returns plain numbers or boxes; the pass marks and
the decisions live in run.py.

Pre- and post-processing follow each model's own published code:
  face (InsightFace SCRFD + ArcFace), anime person detection and CCIP (deepghs
  imgutils), objects (D-FINE, RT-DETR style), prompt match (SigLIP 2).
"""
from __future__ import annotations

import re

import numpy as np
from PIL import Image

MIN_SIDE = 64   # smaller pictures (thumbnails, stand-in test pictures) can't be measured


def load_rgb(path) -> Image.Image:
    with Image.open(path) as im:
        im.load()
        if im.mode in ("RGBA", "LA") or (im.mode == "P" and "transparency" in im.info):
            im = im.convert("RGBA")
            bg = Image.new("RGBA", im.size, (255, 255, 255, 255))
            return Image.alpha_composite(bg, im).convert("RGB")
        return im.convert("RGB")


def measurable(img: Image.Image) -> bool:
    return min(img.size) >= MIN_SIDE


# ---------------------------------------------------------------- blur (no model)

def blur_effect(img: Image.Image, h: int = 11) -> float:
    """The "blur effect" (Crete et al. 2007): how much of the picture's fine detail survives a
    deliberate re-blur. 0 is crisp, 1 completely soft; it hardly depends on what is drawn."""
    import cv2
    g = img.convert("L")
    scale = 1024 / max(g.size)
    if scale < 1:
        g = g.resize((max(1, round(g.width * scale)), max(1, round(g.height * scale))), Image.BILINEAR)
    a = np.asarray(g, dtype=np.float64) / 255.0
    worst = 0.0
    for axis, ksize in ((0, (1, h)), (1, (h, 1))):
        b = cv2.blur(a, ksize)
        d_f = np.abs(np.diff(a, axis=axis))[2:-2, 2:-2]
        d_b = np.abs(np.diff(b, axis=axis))[2:-2, 2:-2]
        s_f = d_f.sum()
        if s_f <= 0:
            return 1.0  # a flat picture has no detail at all
        s_v = np.maximum(0, d_f - d_b).sum()
        worst = max(worst, (s_f - s_v) / s_f)
    return float(worst)


def sharpness(img: Image.Image, grid: int = 8, top: float = 0.9) -> float:
    """How sharp the sharpest parts of the picture are: the Laplacian's variance in
    each tile of an 8×8 grid, at the 90th percentile. A sharp subject on a soft
    background still passes; a picture that is soft everywhere doesn't."""
    import cv2
    g = img.convert("L")
    scale = 1024 / max(g.size)
    if scale < 1:
        g = g.resize((max(1, round(g.width * scale)), max(1, round(g.height * scale))), Image.BILINEAR)
    a = np.asarray(g, dtype=np.float32)
    lap = cv2.Laplacian(a, cv2.CV_32F, ksize=3)
    h, w = lap.shape
    th, tw = max(h // grid, 1), max(w // grid, 1)
    tiles = [lap[y:y + th, x:x + tw].var() for y in range(0, h - th + 1, th) for x in range(0, w - tw + 1, tw)]
    return float(np.percentile(tiles, top * 100)) if tiles else 0.0


# ---------------------------------------------------------------- text (RapidOCR, PP-OCR)

LETTER = re.compile(r"[^\W_]", re.UNICODE)   # any letter or digit, in any script


def read_text(img: Image.Image, store) -> list[dict]:
    """Every piece of text found: box (x0, y0, x1, y1), the letters read, and how sure."""
    out = store.ocr()(img)
    boxes = getattr(out, "boxes", None)
    if boxes is None or len(boxes) == 0:
        return []
    found = []
    for poly, txt, score in zip(boxes, out.txts, out.scores):
        poly = np.asarray(poly, dtype=np.float32)
        x0, y0 = poly.min(axis=0)
        x1, y1 = poly.max(axis=0)
        found.append({"box": [int(x0), int(y0), int(x1), int(y1)], "text": str(txt), "score": round(float(score), 3)})
    return found


# ---------------------------------------------------------------- boxes

def nms(boxes: np.ndarray, scores: np.ndarray, iou: float) -> list[int]:
    if len(boxes) == 0:
        return []
    x0, y0, x1, y1 = boxes.T
    areas = (x1 - x0) * (y1 - y0)
    order = scores.argsort()[::-1]
    keep = []
    while order.size:
        i = order[0]
        keep.append(int(i))
        xx0, yy0 = np.maximum(x0[i], x0[order[1:]]), np.maximum(y0[i], y0[order[1:]])
        xx1, yy1 = np.minimum(x1[i], x1[order[1:]]), np.minimum(y1[i], y1[order[1:]])
        inter = np.maximum(0, xx1 - xx0) * np.maximum(0, yy1 - yy0)
        ov = inter / (areas[i] + areas[order[1:]] - inter + 1e-9)
        order = order[1:][ov <= iou]
    return keep


# ---------------------------------------------------------------- people in drawn styles (deepghs, YOLOv8)

def people_drawn(img: Image.Image, store, conf: float, iou: float = 0.5, size: int = 640) -> list[dict]:
    """Drawn people (anime, manhwa, cartoon, painted). Stretched to 640×640 like the trainer's code."""
    sess = store.session("person")
    x = np.asarray(img.resize((size, size), Image.BILINEAR), dtype=np.float32).transpose(2, 0, 1)[None] / 255.0
    out = sess.run(None, {sess.get_inputs()[0].name: x})[0][0]      # (4 + classes, anchors)
    scores = out[4:].max(axis=0)
    keep = scores > conf
    if not keep.any():
        return []
    cx, cy, w, h = out[:4, keep]
    boxes = np.stack([cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2], axis=1)
    sc = scores[keep]
    sx, sy = img.width / size, img.height / size
    found = []
    for i in nms(boxes, sc, iou):
        b = boxes[i]
        found.append({"box": [int(max(0, b[0] * sx)), int(max(0, b[1] * sy)), int(min(img.width, b[2] * sx)),
                              int(min(img.height, b[3] * sy))], "score": round(float(sc[i]), 3)})
    return found


# ---------------------------------------------------------------- people and objects (D-FINE, COCO)

COCO = ('person', 'bicycle', 'car', 'motorcycle', 'airplane', 'bus', 'train', 'truck', 'boat',
        'traffic light', 'fire hydrant', 'stop sign', 'parking meter', 'bench', 'bird', 'cat', 'dog',
        'horse', 'sheep', 'cow', 'elephant', 'bear', 'zebra', 'giraffe', 'backpack', 'umbrella', 'handbag',
        'tie', 'suitcase', 'frisbee', 'skis', 'snowboard', 'sports ball', 'kite', 'baseball bat',
        'baseball glove', 'skateboard', 'surfboard', 'tennis racket', 'bottle', 'wine glass', 'cup', 'fork',
        'knife', 'spoon', 'bowl', 'banana', 'apple', 'sandwich', 'orange', 'broccoli', 'carrot', 'hot dog',
        'pizza', 'donut', 'cake', 'chair', 'couch', 'potted plant', 'bed', 'dining table', 'toilet', 'tv',
        'laptop', 'mouse', 'remote', 'keyboard', 'cell phone', 'microwave', 'oven', 'toaster', 'sink',
        'refrigerator', 'book', 'clock', 'vase', 'scissors', 'teddy bear', 'hair drier', 'toothbrush')
SYNONYMS = {"people": "person", "man": "person", "woman": "person", "men": "person", "women": "person",
            "persons": "person", "sofa": "couch", "motorbike": "motorcycle", "aeroplane": "airplane",
            "plane": "airplane", "television": "tv", "phone": "cell phone", "table": "dining table",
            "plant": "potted plant", "puppy": "dog", "kitten": "cat", "bike": "bicycle", "mug": "cup"}


def coco_label(word: str) -> str | None:
    w = word.strip().lower()
    w = SYNONYMS.get(w, w)
    if w in COCO:
        return w
    if w.endswith("s") and (SYNONYMS.get(w[:-1], w[:-1]) in COCO):
        return SYNONYMS.get(w[:-1], w[:-1])
    return None


def objects(img: Image.Image, store, conf: float, size: int = 640) -> list[dict]:
    """People and everyday objects (80 COCO kinds). Stretched to 640×640, scaled 0–1, no normalising."""
    sess = store.session("objects")
    x = np.asarray(img.resize((size, size), Image.BILINEAR), dtype=np.float32).transpose(2, 0, 1)[None] / 255.0
    logits, boxes = sess.run(None, {sess.get_inputs()[0].name: x})
    prob = 1 / (1 + np.exp(-logits[0]))                  # (queries, 80)
    labels, scores = prob.argmax(axis=1), prob.max(axis=1)
    found = []
    for q in np.where(scores > conf)[0]:
        cx, cy, w, h = boxes[0][q]
        found.append({"label": COCO[labels[q]], "score": round(float(scores[q]), 3),
                      "box": [int(max(0, (cx - w / 2) * img.width)), int(max(0, (cy - h / 2) * img.height)),
                              int(min(img.width, (cx + w / 2) * img.width)),
                              int(min(img.height, (cy + h / 2) * img.height))]})
    # the same thing found twice by two queries counts once
    out = []
    for label in {f["label"] for f in found}:
        group = [f for f in found if f["label"] == label]
        b = np.array([f["box"] for f in group], dtype=np.float32)
        s = np.array([f["score"] for f in group], dtype=np.float32)
        out += [group[i] for i in nms(b, s, 0.6)]
    return out


# ---------------------------------------------------------------- prompt match (SigLIP 2)

def image_vector(img: Image.Image, store) -> np.ndarray:
    sess = store.session("prompt_image")
    x = np.asarray(img.resize((224, 224), Image.BILINEAR), dtype=np.float32).transpose(2, 0, 1)[None]
    x = (x / 255.0 - 0.5) / 0.5
    out = dict(zip([o.name for o in sess.get_outputs()], sess.run(None, {"pixel_values": x})))
    v = out["pooler_output"][0]
    return v / (np.linalg.norm(v) + 1e-9)


def image_vectors(imgs: list, store, batch: int = 16) -> np.ndarray:
    """image_vector for many pictures at once (one row each)."""
    if not imgs:
        return np.zeros((0, 1), np.float32)
    sess = store.session("prompt_image")
    names = [o.name for o in sess.get_outputs()]
    rows = []
    for k in range(0, len(imgs), batch):
        part = imgs[k:k + batch]
        x = np.stack([np.asarray(i.convert("RGB").resize((224, 224), Image.BILINEAR), dtype=np.float32).transpose(2, 0, 1)
                      for i in part])
        x = (x / 255.0 - 0.5) / 0.5
        try:
            v = dict(zip(names, sess.run(None, {"pixel_values": x})))["pooler_output"]
        except Exception:   # a model saved for one picture at a time
            v = np.stack([dict(zip(names, sess.run(None, {"pixel_values": x[n:n + 1]})))["pooler_output"][0]
                          for n in range(len(part))])
        rows.append(v)
    v = np.concatenate(rows)
    return v / (np.linalg.norm(v, axis=1, keepdims=True) + 1e-9)


def text_vectors(texts: list[str], store) -> np.ndarray:
    sess = store.session("prompt_text")
    tok = store.tokenizer()
    ids = np.array([e.ids for e in tok.encode_batch([t.lower() for t in texts])], dtype=np.int64)
    out = dict(zip([o.name for o in sess.get_outputs()], sess.run(None, {"input_ids": ids})))
    v = out["pooler_output"]
    return v / (np.linalg.norm(v, axis=1, keepdims=True) + 1e-9)


# two sentences on each side, not a list of words: how much more the words read like a place with other people
# around than like a place with nobody else (SigLIP 2 text vectors). 32 made-up scenes of 22 Nov 2026: busy
# places +0.035..+0.152 (a market, a cafeteria, an airport, a stadium), quiet ones -0.042..+0.036.
BUSY = ("a busy place full of other people around", "many people in the background, a crowd")
QUIET = ("alone in a quiet place with nobody else around", "an empty place, no other people")


def busy_score(words: str, store) -> float:
    key = ("busy", "anchors")
    if key not in store.cache:
        store.cache[key] = text_vectors(list(BUSY + QUIET), store)
    anchors = store.cache[key]
    v = text_vectors([words], store)[0]
    s = anchors @ v
    return float(s[:len(BUSY)].mean() - s[len(BUSY):].mean())


# one sentence per kind of style, not a list of style names. 31 made-up style names of 22 Nov 2026: 28 placed
# as expected (a gouache illustration read as cartoon, ukiyo-e as anime, claymation as realistic)
STYLE_KINDS = {"realistic": "a photograph of real life, photorealistic",
               "anime": "an anime, manga or webtoon drawing with clean line art and cel shading",
               "painted": "a painting with visible brush strokes, oil paint or watercolour",
               "cartoon": "a simple cartoon with bold outlines and flat bright colours"}


def style_kind_of(words: str, store) -> str:
    key = ("style kinds", "anchors")
    if key not in store.cache:
        store.cache[key] = text_vectors(list(STYLE_KINDS.values()), store)
    s = store.cache[key] @ text_vectors([words], store)[0]
    return list(STYLE_KINDS)[int(s.argmax())]


# ---------------------------------------------------------------- faces (InsightFace buffalo_l)

ARCFACE_DST = np.array([[38.2946, 51.6963], [73.5318, 51.5014], [56.0252, 71.7366],
                        [41.5493, 92.3655], [70.7299, 92.2041]], dtype=np.float32)


def faces(img: Image.Image, store, conf: float = 0.5, size: int = 640) -> list[dict]:
    """Faces with their five landmarks (eyes, nose, mouth corners)."""
    sess = store.session("face_detect")
    w, h = img.size
    ratio = h / w
    nh, nw = (size, int(size / ratio)) if ratio > 1 else (int(size * ratio), size)
    scale = nh / h
    canvas = np.zeros((size, size, 3), dtype=np.float32)
    canvas[:nh, :nw] = np.asarray(img.resize((nw, nh), Image.BILINEAR), dtype=np.float32)
    x = ((canvas - 127.5) / 128.0).transpose(2, 0, 1)[None]
    outs = sess.run(None, {sess.get_inputs()[0].name: x})
    fmc, strides = 3, (8, 16, 32)
    all_scores, all_boxes, all_kps = [], [], []
    for i, stride in enumerate(strides):
        scores = outs[i].reshape(-1)
        bbox = outs[i + fmc].reshape(-1, 4) * stride
        kps = outs[i + fmc * 2].reshape(-1, 10) * stride
        fh, fw = size // stride, size // stride
        centers = np.stack(np.mgrid[:fh, :fw][::-1], axis=-1).astype(np.float32).reshape(-1, 2) * stride
        centers = np.repeat(centers, 2, axis=0)  # two anchors per place
        pos = np.where(scores >= conf)[0]
        c = centers[pos]
        b = np.stack([c[:, 0] - bbox[pos, 0], c[:, 1] - bbox[pos, 1], c[:, 0] + bbox[pos, 2], c[:, 1] + bbox[pos, 3]], 1)
        k = np.stack([c[:, j % 2] + kps[pos, j] for j in range(10)], 1).reshape(-1, 5, 2)
        all_scores.append(scores[pos])
        all_boxes.append(b)
        all_kps.append(k)
    scores = np.concatenate(all_scores)
    if not len(scores):
        return []
    boxes = np.concatenate(all_boxes) / scale
    kps = np.concatenate(all_kps) / scale
    return [{"box": [int(v) for v in boxes[i]], "score": round(float(scores[i]), 3), "kps": kps[i].tolist()}
            for i in nms(boxes, scores, 0.4)]


def _similarity(src: np.ndarray, dst: np.ndarray) -> np.ndarray:
    """Umeyama similarity transform (rotation, uniform scale, shift) mapping src points onto dst."""
    n = src.shape[0]
    mu_s, mu_d = src.mean(0), dst.mean(0)
    s0, d0 = src - mu_s, dst - mu_d
    cov = d0.T @ s0 / n
    u, sv, vt = np.linalg.svd(cov)
    d = np.ones(2)
    if np.linalg.det(cov) < 0:
        d[-1] = -1
    r = u @ np.diag(d) @ vt
    scale = (sv * d).sum() / (s0.var(0).sum())
    m = np.zeros((2, 3), dtype=np.float32)
    m[:, :2] = scale * r
    m[:, 2] = mu_d - scale * r @ mu_s
    return m


def face_vector(img: Image.Image, kps, store) -> np.ndarray:
    import cv2
    m = _similarity(np.asarray(kps, dtype=np.float32), ARCFACE_DST)
    crop = cv2.warpAffine(np.asarray(img), m, (112, 112), borderValue=0.0).astype(np.float32)
    # the face and its mirror image together: a steadier likeness (glasses and side light change one half of
    # an older face more than the other; real checks: an older face with glasses sat at 0.37-0.40 vs 0.35)
    x = np.concatenate([crop[None], crop[None, :, ::-1]]).astype(np.float32)
    x = ((x - 127.5) / 127.5).transpose(0, 3, 1, 2)
    sess = store.session("face_embed")
    name = sess.get_inputs()[0].name
    out = [sess.run(None, {name: x[i:i + 1]})[0][0] for i in range(2)]   # one at a time: some exports take batch 1
    v = out[0] / (np.linalg.norm(out[0]) + 1e-9) + out[1] / (np.linalg.norm(out[1]) + 1e-9)
    return v / (np.linalg.norm(v) + 1e-9)


# ---------------------------------------------------------------- drawn characters (CCIP)

CLIP_MEAN = np.array([0.48145466, 0.4578275, 0.40821073], dtype=np.float32)[:, None, None]
CLIP_STD = np.array([0.26862954, 0.26130258, 0.27577711], dtype=np.float32)[:, None, None]


def character_vectors(crops: list[Image.Image], store) -> np.ndarray:
    sess = store.session("ccip_feat")
    x = np.stack([((np.asarray(c.resize((384, 384), Image.BILINEAR), dtype=np.float32).transpose(2, 0, 1) / 255.0)
                   - CLIP_MEAN) / CLIP_STD for c in crops]).astype(np.float32)
    return sess.run(None, {"input": x})[0]


def character_differences(vectors: np.ndarray, store) -> np.ndarray:
    """Pairwise difference between characters: small means the same character."""
    sess = store.session("ccip_metrics")
    return sess.run(None, {"input": vectors.astype(np.float32)})[0]


def crop(img: Image.Image, box, pad: float = 0.05) -> Image.Image:
    x0, y0, x1, y1 = box
    px, py = (x1 - x0) * pad, (y1 - y0) * pad
    return img.crop((max(0, int(x0 - px)), max(0, int(y0 - py)), min(img.width, int(x1 + px)), min(img.height, int(y1 + py))))


# ---------------------------------------------------------------- any kind of thing, named in words (Grounding DINO)

def find_things(img: Image.Image, phrases: list[str], store, box_threshold: float = 0.35,
                text_threshold: float = 0.25) -> list[dict]:
    """Boxes of the things the words name, whatever they are (not only the 80 kinds the object detector knows):
    [{"label": phrase, "score", "box": [x0, y0, x1, y1] in pixels}]."""
    phrases = [p.strip().lower().rstrip(".") for p in phrases if p and p.strip()][:20]
    if not phrases:
        return []
    if len(phrases) > 1:
        # one phrase at a time: with several, the saved model scores the later ones far too low (measured:
        # a bookshelf 0.72 alone, 0.20 after "lamp ."), so each thing gets a pass of its own
        out = []
        for phrase in dict.fromkeys(phrases):
            out += find_things(img, [phrase], store, box_threshold, text_threshold)
        return sorted(out, key=lambda f: -f["score"])
    sess = store.session("things")
    tok = store.gdino_tokenizer()
    text = " . ".join(phrases) + " ."
    enc = tok.encode(text)
    ids = np.array([enc.ids[:256]], dtype=np.int64)
    # each phrase is scored by its last word (the thing itself: "lamp" in "table lamp", so a table doesn't
    # count as a table lamp - a real check found that), from the tokens inside that word's letters
    heads, at = [], 0
    for phrase in phrases:
        start = text.index(phrase, at)
        last = phrase.rsplit(" ", 1)[-1]
        h0 = start + len(phrase) - len(last)
        heads.append([k for k, (a, b) in enumerate(enc.offsets[:256]) if b > a and a >= h0 and b <= start + len(phrase)])
        at = start + len(phrase)
    W, H = img.size
    side = 800   # the model was saved for 800×800: the picture is fitted in and the rest masked out
    scale = side / max(W, H)
    w, h = max(1, int(round(W * scale))), max(1, int(round(H * scale)))
    x = np.zeros((side, side, 3), np.float32)
    x[:h, :w] = np.asarray(img.convert("RGB").resize((w, h), Image.BILINEAR), dtype=np.float32) / 255.0
    x = ((x - np.array([0.485, 0.456, 0.406], np.float32)) / np.array([0.229, 0.224, 0.225], np.float32))
    x = x.transpose(2, 0, 1)[None].astype(np.float32)
    mask = np.zeros((1, side, side), dtype=np.int64)
    mask[0, :h, :w] = 1
    feeds = {"pixel_values": x, "input_ids": ids, "attention_mask": np.ones_like(ids),
             "token_type_ids": np.zeros_like(ids), "pixel_mask": mask}
    names = {i.name for i in sess.get_inputs()}
    outs = dict(zip([o.name for o in sess.get_outputs()], sess.run(None, {k: v for k, v in feeds.items() if k in names})))
    logits, boxes = outs["logits"][0], outs["pred_boxes"][0]
    probs = 1 / (1 + np.exp(-logits))
    found = []
    for q in range(probs.shape[0]):
        best, label = 0.0, None
        for phrase, head in zip(phrases, heads):
            s_ = float(probs[q, head].max()) if head else 0.0
            if s_ > best:
                best, label = s_, phrase
        if label is None or best < max(box_threshold, text_threshold):
            continue
        cx, cy, bw, bh = boxes[q]
        found.append({"label": label, "score": round(best, 3),
                      "box": [float((cx - bw / 2) * W), float((cy - bh / 2) * H), float((cx + bw / 2) * W), float((cy + bh / 2) * H)]})
    out = []
    for label in {f["label"] for f in found}:
        group = [f for f in found if f["label"] == label]
        keep = nms(np.array([f["box"] for f in group]), np.array([f["score"] for f in group]), 0.5)
        kept = []
        for f in sorted((group[k] for k in keep), key=lambda f: -f["score"]):
            # a part of a thing found again inside it (a bookshelf's lower shelves) is the same thing
            if not any(_inside(f["box"], g["box"]) > 0.7 for g in kept):
                kept.append(f)
        out += kept
    return sorted(out, key=lambda f: -f["score"])


def _inside(a, b) -> float:
    """How much of box a lies inside box b (0-1)."""
    w = min(a[2], b[2]) - max(a[0], b[0])
    h = min(a[3], b[3]) - max(a[1], b[1])
    return max(0.0, w) * max(0.0, h) / max(1e-6, (a[2] - a[0]) * (a[3] - a[1]))
