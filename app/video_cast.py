"""Who's in this video? (the characters build, agreed 25 Nov 2026)

Cards of the people found over the whole video (drawn videos: the cartoon characters), each with its clearest pictures,
kept with the video (the video item's data, "cast"). You can rename a card ("Mona"), say two cards are the same, move a
picture to another card, or say "Not this one"; a rebuilt list keeps what you said. Real people are private by default
(nothing about them leaves the video unless you save the card to the Library). Carrying on uses the names.
"""
from __future__ import annotations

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
    cards += things(app, people)
    cast = {"version": CAST_VERSION, "video": str(video), "style": people.get("style"), "cards": cards,
            "renamed": old.get("renamed") or {}, "not_these": old.get("not_these") or [], "same": old.get("same") or [],
            "answered": old.get("answered") or {}, "looks": old.get("looks") or {}, "wearing": old.get("wearing") or {},
            "saved": old.get("saved") or {}}
    cast = _apply(cast)
    if not drawn:
        _looks_like(app, cast)
    return cast


# what kind of thing, never which: Grounding DINO finds any animal or creature by these words; you (or Gemma, when
# carrying on) name it ("the dog", "the green dragon")
THING_WORDS = ("animal", "creature")
THING_SAME = 0.85        # two crops this alike (SigLIP 2) are the same animal or creature
THING_LEAST = 0.15       # a thing smaller than this share of the picture's height is background


def things(app, people: dict) -> list[dict]:
    """Cards for the animals and creatures over the video: found by kind in the video's pictures, grouped by how
    alike they look, a card for each one seen at least twice. [] without the measuring models."""
    from .checks import measures as m
    store = app.check_models
    frames = [Path(f) for _, f in people.get("frames") or [] if Path(f).is_file()]
    if not frames or not people.get("folder"):
        return []
    found = []
    try:
        for f in frames:
            img = m.load_rgb(f)
            for hit in m.find_things(img, list(THING_WORDS), store, box_threshold=0.35):
                x0, y0, x1, y1 = hit["box"]
                if y1 - y0 < THING_LEAST * img.height:
                    continue
                found.append({"crop": m.crop(img, hit["box"]), "score": hit["score"], "label": hit["label"]})
        if not found:
            return []
        vecs = m.image_vectors([x["crop"] for x in found], store)
    except Exception as e:  # noqa: BLE001 - no measuring models (or a bad picture): only the people get cards
        app.log.write("cast_things_failed", error=type(e).__name__)
        return []
    groups: list[list[int]] = []
    for i, v in enumerate(vecs):
        best = max(((g, float(np.mean([vecs[j] @ v for j in g]))) for g in groups), key=lambda x: x[1], default=None)
        if best and best[1] >= THING_SAME:
            best[0].append(i)
        else:
            groups.append([i])
    out = []
    folder = Path(people["folder"]) / "things"
    folder.mkdir(parents=True, exist_ok=True)
    for g in [g for g in groups if len(g) >= 2]:
        k = len(out) + 1
        kind = max(THING_WORDS, key=lambda w: sum(1 for i in g if found[i]["label"] == w))
        pics = []
        for n, i in enumerate(sorted(g, key=lambda i: -found[i]["score"])[:4]):
            path = folder / f"{kind}_{k}_{n}.png"
            found[i]["crop"].save(path)
            pics.append(str(path))
        np.save(folder / f"{kind}_{k}.npy", np.stack([vecs[i] for i in g]).astype(np.float32))
        out.append({"id": f"a{k}", "name": f"{kind.capitalize()} {k}", "auto_name": f"{kind.capitalize()} {k}",
                    "kind": kind, "pictures": pics, "sheet": pics[0], "vectors": str(folder / f"{kind}_{k}.npy"),
                    "seen": len(g), "in_scene": True, "private": False})
    return out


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
        best = max(((iid, name, float((mine @ v.T).max(axis=1).mean())) for iid, name, v in saved),
                   key=lambda x: x[2], default=None)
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
    for c in cast["cards"]:
        c["name"] = cast["renamed"].get(c["auto_name"], c["auto_name"])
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
    """rename (id, name) · same (id, other: they're one person) · remove (id: "Not this one") · move (id, picture, to)."""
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
    elif op == "remove":
        card = _card(cast, str(body.get("id")))
        cast["not_these"].append(card["auto_name"])
        cast["cards"].remove(card)
    elif op == "move":
        src, dst = _card(cast, str(body.get("id"))), _card(cast, str(body.get("to")))
        pic = str(body.get("picture") or "")
        if pic not in src["pictures"] or src is dst:
            raise PlainError("That picture isn't on this card.", "no_picture")
        src["pictures"].remove(pic)
        dst["pictures"].append(pic)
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
    app.library.update(item["id"], data={"cast": cast})
    return cast


def labelled_people(people: dict, cast: dict | None) -> dict:
    """The people of a video with the names from its cards (carry-on uses them in the words), minus "Not this one"."""
    if not cast:
        return people
    names = {c.get("auto_name", c["name"]): c["name"] for c in cast.get("cards") or []}
    gone = set(cast.get("not_these") or [])
    out = dict(people)
    looks = {c.get("auto_name", c["name"]): (c.get("looks") or [None])[c["wearing"]]
             for c in cast.get("cards") or [] if c.get("wearing") is not None and c.get("looks")}
    out["people"] = [{**p, "label": names.get(p["name"], p["name"]), "new_look": looks.get(p["name"])}
                     for p in people.get("people") or [] if p["name"] not in gone]
    return out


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


def look_words(look: dict | None, n: int | None) -> str:
    """The words for a look in a clip's description (n: the look picture's number among the references)."""
    if not look:
        return ""
    if look["take"] == "body":
        return f"is now {look['words']}, keeping their own face and hair"
    if look["take"] == "typed":
        return f"takes this from <Picture {n}>: {look['words']}"
    return TAKES[look["take"]][1].format(n=n)
