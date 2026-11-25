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
    cast = {"version": CAST_VERSION, "video": str(video), "style": people.get("style"), "cards": cards,
            "renamed": old.get("renamed") or {}, "not_these": old.get("not_these") or [], "same": old.get("same") or [],
            "answered": old.get("answered") or {}}
    cast = _apply(cast)
    if not drawn:
        _looks_like(app, cast)
    return cast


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
        if c["auto_name"] in cast["answered"] or not c.get("vectors") or not Path(c["vectors"]).is_file():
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
    else:
        raise PlainError("Vyru doesn't know that change to the list.", "bad_op")
    app.library.update(item["id"], data={"cast": cast})
    return cast


def labelled_people(people: dict, cast: dict | None) -> dict:
    """The people of a video with the names from its cards (carry-on uses them in the words), minus "Not this one"."""
    if not cast:
        return people
    names = {c["auto_name"]: c["name"] for c in cast.get("cards") or []}
    gone = set(cast.get("not_these") or [])
    out = dict(people)
    out["people"] = [{**p, "label": names.get(p["name"], p["name"])} for p in people.get("people") or []
                     if p["name"] not in gone]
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
