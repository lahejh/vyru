"""Who's in this video? (the characters build, agreed 25 Nov 2026)

Cards of the people found over the whole video (drawn videos: the cartoon characters), each with its clearest pictures,
kept with the video (the video item's data, "cast"). You can rename a card ("Mona"), say two cards are the same, move a
picture to another card, or say "Not this one"; a rebuilt list keeps what you said. Real people are private by default
(nothing about them leaves the video unless you save the card to the Library). Carrying on uses the names.
"""
from __future__ import annotations

import time
from pathlib import Path

import numpy as np

from . import video_people as vp
from .engine.watchdog import PlainError

CAST_VERSION = 1


def _video_of(item: dict) -> Path:
    files = (item.get("files") or {}).get("video") or []
    if not files:
        raise PlainError("There's no video here.", "no_video")
    return Path(files[0])


def build(app, item: dict) -> dict:
    """The cards, from the people of the whole video (made once and kept; what you changed is kept too)."""
    video = _video_of(item)
    old = (item.get("data") or {}).get("cast") or {}
    people = vp.people_of_video(app, video, None, None)
    drawn = people.get("family") != "realistic"
    cards = []
    for k, p in enumerate(people.get("people") or [], 1):
        cards.append({"id": f"c{k}", "name": p["name"], "auto_name": p["name"],
                      "kind": "character" if drawn else "person", "pictures": list(p.get("references") or []),
                      "sheet": p.get("sheet"), "vectors": p.get("vectors"), "seen": p.get("seen", 0),
                      "in_scene": bool(p.get("in_scene")), "private": not drawn})
    if not drawn:
        cards = [c for c in cards if not _animal_not_person(app, people, c)]
    cards += things(app, people)
    cards += named_things(app, people, old.get("named") or [])
    cast = {"version": CAST_VERSION, "video": str(video), "style": people.get("style"), "cards": cards,
            "renamed": old.get("renamed") or {}, "not_these": old.get("not_these") or [], "same": old.get("same") or [],
            "answered": old.get("answered") or {}, "looks": old.get("looks") or {}, "wearing": old.get("wearing") or {},
            "saved": old.get("saved") or {}, "named": old.get("named") or []}
    cast = _apply(cast)
    if not drawn:
        _looks_like(app, cast)
        _backs(app, people, cast, old.get("placed") or {})
    return cast


# a body without a face (a back view, the head cut off) goes on a card by the clothes (SigLIP 2 of the upper body
# against each person's own upper-body pictures from the video); Vyru asks only when it can't tell ("Mona or
# Person 2?"). Placed pictures are kept on the card and one goes to the reference model as a view from behind.
BACK_CLEAR = 0.04        # the best person this much ahead of the next one: placed without asking
BACK_ASK = 0.1           # under the person's own floor by up to this much: asked about; further under: someone else
BACK_MOST = 2            # back views kept on a card
ASK_MOST = 4             # questions at a time


def _backs(app, people: dict, cast: dict, placed: dict) -> None:
    from .checks import measures as m
    store = app.check_models
    cast["placed"] = dict(placed)
    cast["questions"] = []
    torsos = []
    for c in cast["cards"]:
        p = next((x for x in people.get("people") or [] if x["name"] == c["auto_name"]), None)
        look = (p or {}).get("look") or {}
        if c["kind"] == "person" and look.get("torso") and Path(look["torso"]).is_file():
            torsos.append((c, np.load(look["torso"]), float(look.get("torso_floor") or 0.85)))
    if not torsos or not people.get("folder") or not store.has("objects", "face_detect", "prompt_image"):
        return
    folder = Path(people["folder"]) / "backs"
    folder.mkdir(parents=True, exist_ok=True)
    by_auto = {c["auto_name"]: c for c in cast["cards"]}
    try:
        for t, f in people.get("frames") or []:
            if not Path(f).is_file():
                continue
            img = m.load_rgb(f)
            bodies = vp._main_boxes([d["box"] for d in m.objects(img, store, 0.5) if d["label"] == "person"], img.height)
            centres = [((x["box"][0] + x["box"][2]) / 2, (x["box"][1] + x["box"][3]) / 2) for x in m.faces(img, store, conf=0.3)]
            for n, (x0, y0, x1, y1) in enumerate(bodies):
                top = y0 + 0.45 * (y1 - y0)
                if any(x0 <= cx <= x1 and y0 - 0.05 * (y1 - y0) <= cy <= top for cx, cy in centres):
                    continue   # the face shows: the person's own card has it
                crop = m.crop(img, [x0, y0, x1, y0 + 0.55 * (y1 - y0)], pad=0)
                v = m.image_vectors([crop], store)[0]
                scores = sorted(((float((tv @ v).max()), floor, c) for c, tv, floor in torsos), key=lambda x: -x[0])
                best, floor, who = scores[0]
                second = scores[1][0] if len(scores) > 1 else -1.0
                key = f"back_{float(t):.2f}_{n}.png"
                path = folder / key
                if key in cast["placed"]:   # you said who it is
                    target = by_auto.get(cast["placed"][key])
                    if target:
                        if not path.is_file():
                            m.crop(img, [x0, y0, x1, y1], pad=0.03).save(path)
                        _add_back(target, str(path))
                    continue
                if best < floor - BACK_ASK:
                    continue   # someone else, or not a person we know
                m.crop(img, [x0, y0, x1, y1], pad=0.03).save(path)
                if best >= floor and best - second >= BACK_CLEAR:
                    _add_back(who, str(path))
                elif len(cast["questions"]) < ASK_MOST:
                    cast["questions"].append({"id": key, "picture": str(path),
                                              "choices": [c["id"] for _, _, c in scores[:2]]})
    except Exception as e:  # noqa: BLE001 - no detectors: the cards stay as they are
        app.log.write("cast_backs_failed", error=type(e).__name__)


def _add_back(card: dict, path: str) -> None:
    backs = card.setdefault("backs", [])
    if path not in backs and len(backs) < BACK_MOST:
        backs.append(path)
        card["pictures"].append(path)


# what kind of thing, never which: Grounding DINO finds any animal or creature by these words; you (or Gemma, when
# carrying on) name it ("the dog", "the green dragon")
THING_WORDS = ("animal", "creature")
THING_SAME = 0.85        # two crops this alike (SigLIP 2) are the same animal or creature
THING_LEAST = 0.15       # a thing smaller than this share of the picture's height is background


THING_FRAMES = 6         # pictures looked through for things (Grounding DINO took about 10 s a word a picture on PC
                         # one's processor in a click-through of 25 Nov 2026: 12 pictures × 2 words kept the dialog 4 min)
NAMED_LEAST = 0.05       # a thing you named may be small (a glass, a ring)


def without_animal_faces(app, people: dict) -> dict:
    """The people of a video minus faces that are an animal's (a carry-on of the made-up beagle was "unsure" because
    the dog's face counted as a person whose face it couldn't see)."""
    if people.get("family") != "realistic":
        return people
    keep = [p for p in people.get("people") or [] if not _animal_not_person(app, people, {"auto_name": p["name"]})]
    return people if len(keep) == len(people.get("people") or []) else {**people, "people": keep}


def _animal_not_person(app, people: dict, card: dict) -> bool:
    """A face card whose whole-body picture shows an animal and no person (the face model read a beagle's face as a
    person in run 160). False when it can't be measured."""
    from .checks import measures as m
    p = next((x for x in people.get("people") or [] if x["name"] == card["auto_name"]), None)
    body = next((r for r in (p or {}).get("references") or [] if Path(r).name.endswith("_body.png")), None)
    if not body or not Path(body).is_file() or not app.check_models.has("objects"):
        return False
    try:
        labels = [d["label"] for d in m.objects(m.load_rgb(body), app.check_models, 0.4)]
    except Exception:  # noqa: BLE001
        return False
    return "person" not in labels and any(x in ANIMAL_KINDS for x in labels)


def _person_boxes(img, store) -> list:
    """Where the people are in a picture (the object detector: fast, on the processor). [] without it."""
    from .checks import measures as m
    try:
        return [d["box"] for d in m.objects(img, store, 0.4) if d["label"] == "person"]
    except Exception:  # noqa: BLE001
        return []


def _inside(a, b) -> float:
    """How much of box a lies inside box b (0-1)."""
    ix = max(0.0, min(a[2], b[2]) - max(a[0], b[0]))
    iy = max(0.0, min(a[3], b[3]) - max(a[1], b[1]))
    area = max(1e-6, (a[2] - a[0]) * (a[3] - a[1]))
    return ix * iy / area


def _find_groups(app, people: dict, phrases, least: float = THING_LEAST, skip_people: bool = False) -> tuple[list, np.ndarray, list[list[int]]]:
    """Everything the words find in the video's clear pictures (Grounding DINO, big enough to matter), grouped by how
    alike the crops look (SigLIP 2). ([], [], []) without the measuring models."""
    from .checks import measures as m
    store = app.check_models
    frames = [Path(f) for _, f in people.get("frames") or [] if Path(f).is_file()]
    if not frames or not people.get("folder"):
        return [], np.zeros((0, 1)), []
    frames = [frames[round(k * (len(frames) - 1) / max(1, THING_FRAMES - 1))]
              for k in range(THING_FRAMES)] if len(frames) > THING_FRAMES else frames
    found = []
    try:
        for f in dict.fromkeys(frames):
            img = m.load_rgb(f)
            if not vp.is_clear(vp.frame_stats(img), people.get("typical")):
                continue   # a black or faded picture (a click-through found "a glass of water" filling a black one)
            people_boxes = _person_boxes(img, store) if skip_people else []
            for hit in m.find_things(img, list(phrases), store, box_threshold=0.35):
                x0, y0, x1, y1 = hit["box"]
                if y1 - y0 < least * img.height or (x1 - x0) * (y1 - y0) > 0.9 * img.width * img.height:
                    continue
                if any(_inside(hit["box"], b) > 0.6 for b in people_boxes):
                    continue   # a person, already on a person card
                found.append({"crop": m.crop(img, hit["box"]), "score": hit["score"], "label": hit["label"]})
        if not found:
            return [], np.zeros((0, 1)), []
        vecs = m.image_vectors([x["crop"] for x in found], store)
    except Exception as e:  # noqa: BLE001 - no measuring models (or a bad picture): only the people get cards
        app.log.write("cast_things_failed", error=type(e).__name__)
        return [], np.zeros((0, 1)), []
    groups: list[list[int]] = []
    for i, v in enumerate(vecs):
        best = max(((g, float(np.mean([vecs[j] @ v for j in g]))) for g in groups), key=lambda x: x[1], default=None)
        if best and best[1] >= THING_SAME:
            best[0].append(i)
        else:
            groups.append([i])
    return found, vecs, groups


def _thing_card(people: dict, found: list, vecs, g: list[int], cid: str, stem: str, kind: str, name: str) -> dict:
    folder = Path(people["folder"]) / "things"
    folder.mkdir(parents=True, exist_ok=True)
    pics = []
    for n, i in enumerate(sorted(g, key=lambda i: -found[i]["score"])[:4]):
        path = folder / f"{stem}_{n}.png"
        found[i]["crop"].save(path)
        pics.append(str(path))
    np.save(folder / f"{stem}.npy", np.stack([vecs[i] for i in g]).astype(np.float32))
    return {"id": cid, "name": name, "auto_name": name, "kind": kind, "pictures": pics, "sheet": pics[0],
            "vectors": str(folder / f"{stem}.npy"), "seen": len(g), "in_scene": True, "private": False}


def things(app, people: dict) -> list[dict]:
    """Cards for the animals and creatures over the video: found by kind in the video's pictures, grouped by how
    alike they look, a card for each one seen at least twice. [] without the measuring models."""
    words = THING_WORDS if people.get("family") != "realistic" else ("animal",)   # creatures are drawn
    found, vecs, groups = _find_groups(app, people, words, skip_people=True)
    out = []
    for g in [g for g in groups if len(g) >= 2]:
        k = len(out) + 1
        kind = max(THING_WORDS, key=lambda w: sum(1 for i in g if found[i]["label"] == w))
        out.append(_thing_card(people, found, vecs, g, f"a{k}", f"{kind}_{k}", kind, f"{kind.capitalize()} {k}"))
        what = what_is_it(app, out[-1]["pictures"])   # Gemma's word for it ("dog"): the card's name until you rename it
        if what:
            out[-1]["what"] = what
    return out


def named_things(app, people: dict, words: list[str]) -> list[dict]:
    """Cards for things you named ("the red umbrella"): objects get a card only when you ask for them by name."""
    import re
    out = []
    for w in words:
        found, vecs, groups = _find_groups(app, people, [w], least=NAMED_LEAST)
        groups = sorted(groups, key=len, reverse=True)
        slug = "_".join(re.findall(r"[a-z0-9]+", w.lower()))[:30] or "thing"
        for n, g in enumerate(groups[:3], 1):
            name = w[:1].upper() + w[1:] + (f" {n}" if len(groups) > 1 else "")
            card = _thing_card(people, found, vecs, g, f"t{len(out) + 1}", f"named_{slug}_{n}", "thing", name)
            out.append({**card, "find": w, "what": w})
    return out


WHAT_SYSTEM = """What kind of animal or creature is in these pictures? Give the everyday word for its kind, the way
someone would talk about it ("dog", "cat", "horse", "dragon"), and separately its main colours. No name, no breed.
Reply with JSON only: {"kind": "...", "colours": "..."}"""
ANIMAL_KINDS = ("bird", "cat", "dog", "horse", "sheep", "cow", "elephant", "bear", "zebra", "giraffe")   # COCO's animals


def what_is_it(app, pictures: list) -> str | None:
    """Gemma's everyday word for an animal or creature from its pictures, or None (Gemma can't see, or isn't there)."""
    import re
    from .guide.gemma import parse_json
    try:
        model = app.guide_model()
        if not app.ollama.can_see(model):
            return None
        raw = app.ollama.generate(model, "What is it?", system=WHAT_SYSTEM, json_format=True,
                                  images=[vp._b64(Path(p)) for p in pictures[:2]])
        got = parse_json(raw) or {}
        what = str(got.get("kind") or got.get("what") or "").lower()   # the kind ("dog"), never only its colours
    except Exception as e:  # noqa: BLE001 - it keeps its number ("Animal 1")
        app.log.write("cast_what_failed", error=type(e).__name__)
        return None
    return " ".join(re.findall(r"[a-z]+", what)[:2]) or None


# checking an animal or creature in a carry-on (25 Nov 2026). Measured on a made-up beagle and green dragon: the same
# one in its own video 0.98-0.996 alike (whole body, SigLIP 2), carried on and turning around 0.88-0.995 (median
# 0.96-0.98); a lookalike of the same kind 0.95-0.98, so this can't tell a lookalike (head crops didn't either: the
# beagle's head 0.968 for both, and "dragon head" found the whole dragon). What it can tell: the animal is gone, or
# turned into something else. Identity comes from the reference model drawing him from his own pictures.
THING_DRIFT = 0.1       # a piece's middle likeness this far under the card's own: it changed into something else
THING_GONE = 0.5        # not found in more than half of a piece's frames: it went missing


def _thing_vectors(card: dict):
    v = card.get("vectors")
    return np.load(v) if v and Path(v).is_file() else None


def own_likeness(vectors) -> float | None:
    """How alike a card's own pictures are (each one's closest other one, the middle value)."""
    if vectors is None or len(vectors) < 2:
        return None
    S = vectors @ vectors.T
    np.fill_diagonal(S, -1.0)
    return float(np.median(S.max(axis=1)))


def thing_likeness(app, picture, cards: list[dict]) -> dict:
    """{card name: how alike the closest animal or creature of its kind in the picture is, or None}. Each one found
    goes to one card at most (the most alike first), so two dogs aren't both "seen" in one."""
    from .checks import measures as m
    store = app.check_models
    img = m.load_rgb(picture)
    out = {c["name"]: None for c in cards}
    for kind in dict.fromkeys(c.get("find") or c["kind"] for c in cards):   # "animal", or a thing's own words
        mine = [(c, _thing_vectors(c)) for c in cards if (c.get("find") or c["kind"]) == kind]
        mine = [(c, v) for c, v in mine if v is not None]
        hits = [h for h in m.find_things(img, [kind], store, box_threshold=0.35)
                if h["box"][3] - h["box"][1] >= THING_LEAST * img.height]
        if not mine or not hits:
            continue
        vecs = m.image_vectors([m.crop(img, h["box"]) for h in hits], store)
        pairs = sorted(((float((v @ vecs[i]).max()), c["name"], i) for c, v in mine for i in range(len(hits))), reverse=True)
        used = set()
        for like, name, i in pairs:
            if out[name] is None and i not in used:
                out[name] = round(like, 3)
                used.add(i)
    return out


def things_in(app, picture, cards: list[dict]) -> list[str]:
    """The cards' animals and creatures that are in a picture (found by kind, and looking like their card)."""
    try:
        got = thing_likeness(app, picture, cards)
    except Exception as e:  # noqa: BLE001 - no measuring models: none can be told apart, so none are left out
        app.log.write("things_in_failed", error=type(e).__name__)
        return [c["name"] for c in cards]
    out = []
    for c in cards:
        own = own_likeness(_thing_vectors(c))
        if got.get(c["name"]) is not None and (own is None or got[c["name"]] >= own - THING_DRIFT):
            out.append(c["name"])
    return out


def things_named(cards: list[dict], words: str) -> list[str]:
    """The cards a request names ("Rex comes back", or the animal's own word once it has one: "the dog")."""
    import re
    said = (words or "").lower()
    out = []
    for c in cards:
        names = [c["name"]] + ([c["what"], c["what"].split()[-1]] if c.get("what") else [])   # "the dragon" too
        if any(n and re.search(r"\b" + re.escape(n.lower()) + r"\b", said) for n in names):
            out.append(c["name"])
    return out


def check_things(app, frames: list, cards: list[dict]) -> dict:
    """A piece's frames against the animals and creatures that should be in it: one that's gone in most frames, or
    looks like something else, fails the piece."""
    rows = [thing_likeness(app, f, cards) for f in frames]
    why, gone, changed, measures = [], [], [], {}
    for c in cards:
        own = own_likeness(_thing_vectors(c))
        seen = [r[c["name"]] for r in rows if r.get(c["name"]) is not None]
        mid = float(np.median(seen)) if seen else None
        measures[c["name"]] = {"seen": len(seen), "own": None if own is None else round(own, 3),
                               "middle": None if mid is None else round(mid, 3)}
        if len(seen) < (1 - THING_GONE) * len(frames):
            gone.append(c["name"])
            why.append(f"{c['name']} is missing in {len(frames) - len(seen)} of {len(frames)} frames.")
        elif own is not None and mid is not None and mid < own - THING_DRIFT:
            changed.append(c["name"])
            why.append(f"{c['name']} looks like something else ({mid:.2f} against {own:.2f} in your video).")
    return {"ok": not why, "why": why, "gone": gone, "changed": changed, "measures": measures}


LOOKS_LIKE = 0.5   # a face this alike (the face model's own scale: the same person 0.6-0.9 in the real checks)


def _looks_like(app, cast: dict) -> None:
    """A card that looks like someone saved in the Library from another video ("Looks like Mona?"): asked, never
    assumed. What you answered is kept."""
    saved = []
    for it in app.library.search(kind="character"):
        item = app.library.get(it["id"])
        vec = ((item or {}).get("data") or {}).get("vectors")
        if vec and Path(vec).is_file():
            saved.append((item["id"], item["name"], np.load(vec)))
    for c in cast["cards"]:
        if c["kind"] != "person" or c["auto_name"] in cast["answered"] or not c.get("vectors") or not Path(c["vectors"]).is_file():
            continue
        mine = np.load(c["vectors"])
        alike = [(iid, name, v) for iid, name, v in saved
                 if getattr(v, "ndim", 0) == 2 and mine.ndim == 2 and v.shape[1] == mine.shape[1]]
        try:
            best = max(((iid, name, float((mine @ v.T).max(axis=1).mean())) for iid, name, v in alike),
                       key=lambda x: x[2], default=None)
        except (ValueError, TypeError):   # never let a saved card break the list
            best = None
        if best and best[2] >= LOOKS_LIKE:
            c["looks_like"] = {"id": best[0], "name": best[1], "how": round(best[2], 2)}


def _apply(cast: dict) -> dict:
    """What you said, applied to freshly found cards: names, cards that are the same person, cards that aren't."""
    by_auto = {c["auto_name"]: c for c in cast["cards"]}
    for a, b in cast.get("same") or []:
        keep, gone = by_auto.get(a), by_auto.get(b)
        if keep and gone and keep is not gone:
            _merge(keep, gone)
            cast["cards"].remove(gone)
            by_auto[b] = keep
    cast["cards"] = [c for c in cast["cards"] if c["auto_name"] not in set(cast.get("not_these") or [])]
    whats = [c.get("what") for c in cast["cards"] if c.get("what")]
    count = {}
    for c in cast["cards"]:
        name = c["auto_name"]
        if c.get("what"):   # "Dog", or "Dog 1" and "Dog 2"
            count[c["what"]] = count.get(c["what"], 0) + 1
            name = c["what"].capitalize() + (f" {count[c['what']]}" if whats.count(c["what"]) > 1 else "")
        c["name"] = cast["renamed"].get(c["auto_name"], name)
        if (cast.get("looks") or {}).get(c["auto_name"]):
            c["looks"] = cast["looks"][c["auto_name"]]
            c["wearing"] = (cast.get("wearing") or {}).get(c["auto_name"])
    return cast


def _merge(keep: dict, gone: dict) -> None:
    keep["pictures"] = keep["pictures"] + [p for p in gone["pictures"] if p not in keep["pictures"]]
    keep["seen"] = keep.get("seen", 0) + gone.get("seen", 0)
    keep["in_scene"] = keep.get("in_scene") or gone.get("in_scene")
    try:   # their face measurements together, so the check knows both looks
        a, b = np.load(keep["vectors"]), np.load(gone["vectors"])
        out = Path(keep["vectors"]).with_name(Path(keep["vectors"]).stem + "_with_" + Path(gone["vectors"]).name)
        np.save(out, np.concatenate([a, b]))
        keep["vectors"] = str(out)
    except (OSError, ValueError, KeyError, TypeError):
        pass


_building: set[str] = set()
_build_lock = __import__("threading").Lock()


def ready(item: dict) -> dict | None:
    """The cards when they're made and current, else None."""
    cast = (item.get("data") or {}).get("cast")
    if cast and cast.get("version") == CAST_VERSION and cast.get("video") == str(_video_of(item)):
        return cast
    return None


def find_soon(app, iid: str) -> bool:
    """Find who's in a video in the background (the processor; one video at a time), so the faces strip is ready
    when you open it. False when it's already being found. Never while a test copy of Vyru holds the measuring models
    on the card: the measuring models run on the processor unless Settings says otherwise."""
    import threading
    if not app.check_models.has("face_detect"):
        return False   # no measuring models on this PC: the page says so when you open the cards
    with _build_lock:
        if iid in _building:
            return False
        _building.add(iid)

    def run():
        try:
            with _one_at_a_time:
                item = app.library.get(iid)
                if item and (item.get("files") or {}).get("video") and not ready(item):
                    get(app, item)
        except Exception as e:  # noqa: BLE001 - the page asks again and says why
            # where it broke (file and line, never what's in the video), so a failure can be found from the log
            # (26 Nov 2026: a KeyError left only its name)
            import traceback
            tb = traceback.extract_tb(e.__traceback__)
            where = [f"{Path(f.filename).name}:{f.lineno}" for f in tb[-3:]]
            app.log.write("cast_background_failed", error=type(e).__name__, where=where,
                          key=str(e)[:40] if isinstance(e, KeyError) else "")
        finally:
            with _build_lock:
                _building.discard(iid)
    threading.Thread(target=run, daemon=True, name=f"cast-{iid}").start()
    return True


_one_at_a_time = __import__("threading").Lock()


def peek(app, item: dict) -> dict:
    """The cards if they're made; otherwise they're found in the background and the page asks again."""
    cast = ready(item)
    if cast is not None:
        return cast
    if not find_soon(app, item["id"]) and item["id"] not in _building:
        return get(app, item)   # no background finding here (no models, or tests): found now
    return {"building": True, "cards": []}


def get(app, item: dict, rebuild: bool = False) -> dict:
    cast = (item.get("data") or {}).get("cast")
    if rebuild or not cast or cast.get("version") != CAST_VERSION or cast.get("video") != str(_video_of(item)):
        cast = build(app, item)
        app.library.update(item["id"], data={"cast": cast})
    return cast


def _card(cast: dict, cid: str) -> dict:
    card = next((c for c in cast["cards"] if c["id"] == cid), None)
    if not card:
        raise PlainError("That card isn't in this video's list any more. Reload the page.", "no_card")
    return card


def change(app, item: dict, body: dict) -> dict:
    """rename (id, name) · same (id, other: they're one person) · remove (id: "Not this one") · move (id, picture, to)
    · find (words: a thing you name) · save · looks_like · look / body / wear."""
    cast = get(app, item)
    op = str(body.get("op") or "")
    if op == "rename":
        name = " ".join(str(body.get("name") or "").split())[:40]
        if not name:
            raise PlainError("Type a name for the card.", "no_name")
        card = _card(cast, str(body.get("id")))
        if any(c is not card and c["name"].lower() == name.lower() for c in cast["cards"]):
            raise PlainError(f"Another card is already called {name}. If they're the same, say These two are the same.",
                             "name_taken")
        cast["renamed"][card["auto_name"]] = name
        card["name"] = name
    elif op == "same":
        keep, gone = _card(cast, str(body.get("id"))), _card(cast, str(body.get("other")))
        if keep is gone:
            raise PlainError("Pick two different cards.", "same_card")
        cast["same"].append([keep["auto_name"], gone["auto_name"]])
        _merge(keep, gone)
        cast["cards"].remove(gone)
    elif op == "this_is":   # "This is… Person 1": this card's pictures go to Person 1, who keeps the name
        gone, keep = _card(cast, str(body.get("id"))), _card(cast, str(body.get("to")))
        if keep is gone:
            raise PlainError("Pick another card.", "same_card")
        cast["same"].append([keep["auto_name"], gone["auto_name"]])
        _merge(keep, gone)
        cast["cards"].remove(gone)
        cast["said"] = f"{gone['name']}'s pictures are on {keep['name']} now."
    elif op == "add_picture":   # a picture of your own: a file, a pasted snip, or a frame of the video
        card = _card(cast, str(body.get("id")))
        cast["said"] = add_picture(app, item, card, body)
    elif op == "remove":
        card = _card(cast, str(body.get("id")))
        cast["not_these"].append(card["auto_name"])
        cast["cards"].remove(card)
    elif op == "find":   # an object gets a card only when you name it ("the red umbrella")
        words = " ".join(str(body.get("words") or "").split())[:60]
        words = words[4:] if words.lower().startswith("the ") else words
        if not words:
            raise PlainError("Type what to look for, for example the red umbrella.", "no_words")
        if words.lower() in [w.lower() for w in cast.get("named") or []]:
            raise PlainError(f"There's already a card for {words}.", "already_named")
        people = vp.people_of_video(app, _video_of(item), None, None)
        new = named_things(app, people, [words])
        if not new:
            raise PlainError(f"Vyru didn't find {words} in this video. Try other words for it.", "not_found")
        taken = {c["id"] for c in cast["cards"]}
        for c in new:
            c["id"] = next(f"t{n}" for n in range(1, 999) if f"t{n}" not in taken)
            taken.add(c["id"])
        cast.setdefault("named", []).append(words)
        cast["cards"] += new
    elif op == "answer":   # "Mona or Person 2?" for a picture Vyru couldn't place (a back view)
        q = next((x for x in cast.get("questions") or [] if x["id"] == str(body.get("q"))), None)
        if not q:
            raise PlainError("That question was already answered.", "no_question")
        cast["questions"].remove(q)
        who = str(body.get("id") or "")
        if who:
            card = _card(cast, who)
            cast.setdefault("placed", {})[q["id"]] = card["auto_name"]
            _add_back(card, q["picture"])
    elif op == "move":
        src, dst = _card(cast, str(body.get("id"))), _card(cast, str(body.get("to")))
        pic = str(body.get("picture") or "")
        if pic not in src["pictures"] or src is dst:
            raise PlainError("That picture isn't on this card.", "no_picture")
        src["pictures"].remove(pic)
        dst["pictures"].append(pic)
        cast["said"] = f"Moved to {dst['name']}."
    elif op == "save":   # Save to Library: a character to use again in other videos and pictures
        card = _card(cast, str(body.get("id")))
        cast["saved"] = {**(cast.get("saved") or {}), card["auto_name"]: save_card(app, item, card)}
    elif op == "looks_like":   # "Looks like Mona?" yes or no
        card = _card(cast, str(body.get("id")))
        guess = card.pop("looks_like", None)
        cast["answered"][card["auto_name"]] = bool(body.get("yes"))
        if guess and body.get("yes"):
            cast["renamed"][card["auto_name"]] = guess["name"]
            card["name"] = guess["name"]
            card["library"] = guess["id"]
    elif op in ("look", "body"):   # a look: from a picture you dropped on the card, or a change of body in words
        card = _card(cast, str(body.get("id")))
        look = new_look(app, card, op, body)
        card.setdefault("looks", []).append(look)
        card["wearing"] = len(card["looks"]) - 1
        cast.setdefault("looks", {})[card["auto_name"]] = card["looks"]
        cast.setdefault("wearing", {})[card["auto_name"]] = card["wearing"]
    elif op == "wear":   # which look the next carry-on uses (none: as in the video)
        card = _card(cast, str(body.get("id")))
        n = body.get("look")
        card["wearing"] = int(n) if n not in (None, "") and 0 <= int(n) < len(card.get("looks") or []) else None
        cast.setdefault("wearing", {})[card["auto_name"]] = card["wearing"]
    else:
        raise PlainError("Vyru doesn't know that change to the list.", "bad_op")
    said = cast.pop("said", "")
    app.library.update(item["id"], data={"cast": cast})
    return {**cast, "said": said} if said else cast


def add_picture(app, item: dict, card: dict, body: dict) -> str:
    """Put a picture of your own on a card: an uploaded picture (a file or a pasted snip) or the video's frame at a
    time. A person's face is cut out and measured, so carry-ons and checks know this view too."""
    from PIL import Image
    from . import media
    from .checks import measures as m
    folder = Path(app.paths.cache) / "video_people" / "added"
    folder.mkdir(parents=True, exist_ok=True)
    stem = f"{item['id']}_{card['id']}_{int(time.time() * 1000)}"
    if body.get("item"):
        src = app.library.get(str(body["item"]))
        files = ((src or {}).get("files") or {}).get("image") or []
        if not files:
            raise PlainError("That picture isn't there any more. Add it again.", "no_picture")
        img = m.load_rgb(Path(files[0]))
    elif body.get("at") is not None:
        out = folder / f"{stem}_frame.png"
        media.poster(app, _video_of(item), out, at=max(0.0, float(body["at"])))
        img = m.load_rgb(out)
    else:
        raise PlainError("Choose a picture, paste one, or pick a moment of the video.", "no_picture")
    pic = img
    if card.get("kind") in ("person", "character"):
        try:
            faces = m.faces(img, app.check_models, conf=0.5)
        except Exception:  # noqa: BLE001 - no face model: the whole picture goes on the card
            faces = []
        if faces:
            # the face most like this card's own (a moment of the video often shows two people); else the biggest
            old = np.load(card["vectors"]) if card.get("vectors") and Path(card["vectors"]).is_file() else None
            f = max(faces, key=lambda x: (x["box"][2] - x["box"][0]) * (x["box"][3] - x["box"][1]))
            if old is not None and old.ndim == 2 and len(faces) > 1:
                try:
                    scored = [(float((old @ m.face_vector(img, x["kps"], app.check_models)).max()), x) for x in faces]
                    f = max(scored, key=lambda sx: sx[0])[1]
                except Exception:  # noqa: BLE001 - the biggest face then
                    pass
            pic = vp._face_crop(img, f["box"])
            try:
                vec = m.face_vector(img, f["kps"], app.check_models)
                rows = np.concatenate([old, vec[None]]) if old is not None and old.shape[1] == len(vec) else vec[None]
                out = folder / f"{stem}.npy"
                np.save(out, rows.astype(np.float32))
                card["vectors"] = str(out)
            except Exception:  # noqa: BLE001 - kept as a picture only
                pass
        elif card.get("kind") == "person":
            raise PlainError("Vyru can't see a face in that picture. Try one where the face shows.", "no_face")
    if max(pic.size) > 768:
        pic.thumbnail((768, 768), Image.LANCZOS)
    path = folder / f"{stem}.png"
    pic.save(path)
    card["pictures"] = [str(path)] + [p for p in card["pictures"] if p != str(path)]
    cast_added = card.setdefault("added", [])
    cast_added.append(str(path))
    return f"Added to {card['name']}."


def labelled_people(people: dict, cast: dict | None) -> dict:
    """The people of a video with the names from its cards (carry-on uses them in the words), minus "Not this one"."""
    if not cast:
        return people
    names = {c.get("auto_name", c["name"]): c["name"] for c in cast.get("cards") or []}
    gone = set(cast.get("not_these") or [])
    out = dict(people)
    looks = {c.get("auto_name", c["name"]): (c.get("looks") or [None])[c["wearing"]]
             for c in cast.get("cards") or [] if c.get("wearing") is not None and c.get("looks")}
    backs = {c.get("auto_name", c["name"]): c.get("backs") or [] for c in cast.get("cards") or []}
    out["people"] = [{**p, "label": names.get(p["name"], p["name"]), "new_look": looks.get(p["name"]),
                      "references": _with_back(p.get("references") or [], backs.get(p["name"]))}
                     for p in people.get("people") or [] if p["name"] not in gone]
    return out


def _with_back(refs: list, backs: list | None) -> list:
    """A view from behind as the third of a person's pictures for the reference model (it shows how they look from
    the back; the other two keep their face)."""
    backs = [b for b in backs or [] if Path(b).is_file() and b not in refs]
    return list(refs) if not backs else list(refs[:2]) + backs[:1] + list(refs[2:])


def save_card(app, item: dict, card: dict) -> str:
    """A card as a Library character: its pictures and face measurements copied next to the Library (the video's
    working folder can be cleaned up), in the video's project. Real people stay private (their own project only)."""
    import shutil
    import uuid
    folder = Path(getattr(app.paths, "library", app.paths.root / "library")) / "cards" / uuid.uuid4().hex[:10]
    folder.mkdir(parents=True, exist_ok=True)
    pics = []
    for n, p in enumerate(card["pictures"]):
        if Path(p).is_file():
            dest = folder / f"{n:02d}{Path(p).suffix or '.png'}"
            shutil.copyfile(p, dest)
            pics.append(str(dest))
    if not pics:
        raise PlainError("This card has no pictures left to save.", "no_pictures")
    data = {"card": {"name": card["name"]}, "state": "ready", "from_video": item["id"], "kind": card["kind"],
            "private": card.get("private", True)}
    if card.get("vectors") and Path(card["vectors"]).is_file():
        shutil.copyfile(card["vectors"], folder / "faces.npy")
        data["vectors"] = str(folder / "faces.npy")
    return app.library.add("character", card["name"], data=data, files={"image": pics[:1], "reference": pics},
                           tags=["from a video", card["kind"]], project_id=item.get("project_id"))


TAKES = {   # what a card takes from a picture you dropped on it (the user's choices of 25 Nov 2026)
    "clothes": ("only the clothes", "wears the clothes from <Picture {n}>, keeping their own face, hair and body"),
    "clothes_body": ("the clothes and body shape", "wears the clothes from <Picture {n}> and has the body shape of the "
                     "person there, keeping their own face and hair"),
    "all_but_face": ("everything except the face", "looks like <Picture {n}> in everything except the face, which stays "
                     "their own"),
}


def new_look(app, card: dict, op: str, body: dict) -> dict:
    words = " ".join(str(body.get("words") or "").split())[:200]
    if op == "body":   # "Change body": thinner, muscular, typed
        if not words:
            raise PlainError("Say how the body changes, for example thinner or more muscular.", "no_words")
        return {"name": f"{card['name']} – {words}", "take": "body", "words": words, "picture": None}
    take = str(body.get("take") or "clothes")
    pic_item = app.library.get(str(body.get("picture") or ""))
    pics = ((pic_item or {}).get("files") or {}).get("image") or []
    if not pics or not Path(pics[0]).is_file():
        raise PlainError("Drop a picture on the card first.", "no_picture")
    if take not in TAKES and not words:
        raise PlainError("Say what to take from the picture.", "no_words")
    label = words if take not in TAKES else (pic_item.get("name") or TAKES[take][0])
    return {"name": f"{card['name']} – {label}"[:80], "take": take if take in TAKES else "typed", "words": words,
            "picture": pics[0], "from": pic_item["id"]}


CHANGES = {   # the same, while it happens during a continuous shot (a carry-on picks up a new look)
    "clothes": "changes during this shot into the clothes from <Picture {n}>, keeping their own face, hair and body",
    "clothes_body": "changes during this shot into the clothes from <Picture {n}> and the body shape of the person "
                    "there, keeping their own face and hair",
    "all_but_face": "changes during this shot to look like <Picture {n}> in everything except the face, which stays "
                    "their own",
}


def look_words(look: dict | None, n: int | None, during: bool = False) -> str:
    """The words for a look in a clip's description (n: the look picture's number among the references). during: the
    look comes on during the shot (a carry-on of a continuous scene), not already there (after a cut, a new place)."""
    if not look:
        return ""
    if look["take"] == "body":
        return (f"changes during this shot to be {look['words']}" if during else f"is now {look['words']}") + \
            ", keeping their own face and hair"
    if look["take"] == "typed":
        return f"{'changes during this shot, taking' if during else 'takes'} this from <Picture {n}>: {look['words']}"
    return (CHANGES if during else {k: v[1] for k, v in TAKES.items()})[look["take"]].format(n=n)
