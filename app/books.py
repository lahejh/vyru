"""Books (decided 23 Nov 2026): writing has its own place. A book is a project of the kind "book".

Start with a title and what it's about; write with Gemma, write it yourself or import. Gemma writes a short plan
you check, with three light questions (each can be "not sure yet"). Story notes are one page: The plan and So far
(states, places, a timeline of time and weather, who knows what), with a chapter slider. A webtoon is only made
when you ask. Export the text as Word or PDF.
"""
from __future__ import annotations

import json
import re
import time
from pathlib import Path

from .blocks import register
from .engine.watchdog import PlainError

NOT_MINE = None
PARTS = ["age", "gender", "height", "body", "skin", "hair", "eyes", "face", "marks", "outfit"]
DEEP_PARTS = ["personality", "voice"]
PART_LABELS = {"age": "Age", "gender": "Man, woman or other", "height": "Height", "body": "Build", "skin": "Skin",
               "hair": "Hair", "eyes": "Eyes", "face": "Face", "marks": "Marks (scars, tattoos)", "outfit": "Usual clothes",
               "personality": "Personality", "voice": "How they speak"}
QUESTIONS = [("ending", "How might it end?"), ("change", "How does the main character change?"),
             ("turn", "What's the first big turn?")]


class Refused(Exception):
    def __init__(self, status: int, plain: str):
        super().__init__(plain)
        self.status, self.plain = status, plain


def _store(app, pid):
    try:
        return app.story(pid)
    except KeyError:
        raise Refused(404, "That book isn't there any more.") from None


def _next_chapter(store) -> int:
    nums = store.chapter_numbers()
    unfinished = next((n for n in nums if not (store.chapter(n) or {}).get("written")), None)
    return unfinished if unfinished is not None else (max(nums) + 1 if nums else 1)


def _planned_left(store) -> int:
    """How many chapters, from the next one to write, the plan holds in a row."""
    beats = store.memory()["outline"].get("beats", {})
    n, left = _next_chapter(store), 0
    while str(n + left) in beats:
        left += 1
    return left


def _next_unplanned(store) -> int:
    n = _next_chapter(store)
    beats = store.memory()["outline"].get("beats", {})
    while str(n) in beats:
        n += 1
    return n


def _to_check(store) -> list[int]:
    return [int(k) for k in store.memory()["outline"].get("to_check") or []]


def _span(nums: list[int]) -> str:
    return f"{nums[0]}–{nums[-1]}" if len(nums) > 1 else str(nums[0])


MAIN_ROLE = re.compile(r"\b(main|lead|protagonist|hero|heroine|antagonist|villain|love interest)\b", re.I)


def sheets_needed(app, store, n: int) -> list[dict]:
    """The chapter's main characters and how far their sheets are: none, drawing, choose (four options to pick from)
    or ready. Main: in two or more of the chapter's scenes, or a main role; with no scene plan, the first four."""
    from .story.panels import find_character
    cast = [c for c in store.cast() if c.get("name")]
    scenes = ((store.chapter(n) or {}).get("plan") or {}).get("scenes") or [] if n else []
    counts: dict[str, int] = {}
    for sc in scenes:
        for nm in {str(x) for x in (sc.get("characters") or [])}:
            c = find_character(cast, nm)
            if c:
                counts[c["id"]] = counts.get(c["id"], 0) + 1
    if scenes:
        main = [c for c in cast if counts.get(c["id"], 0) >= 2 or (counts.get(c["id"]) and MAIN_ROLE.search(c.get("role") or ""))]
    else:
        main = [c for c in cast if c.get("confirmed", True)][:4]
    out = []
    for c in sorted(main, key=lambda x: -counts.get(x["id"], 0))[:6]:
        item = app.library.get(c["library_id"]) if c.get("library_id") else None
        state = "none"
        if item and item["kind"] == "character":
            files = item.get("files") or {}
            state = "ready" if files.get("sheet") else (item["data"].get("state") or "drawing")
            state = {"choose_sheet": "choose"}.get(state, state if state in ("ready", "choose") else "drawing")
        out.append({"id": c["id"], "name": c["name"], "library_id": c.get("library_id") or "", "state": state})
    return out


def _look_view(app, store) -> dict:
    """The webtoon's look: the usual one (Anima + Nova for manhwa and anime) unless one was picked from a look test."""
    from .story.engine import engine_for
    s = store.story()
    style = s.get("style") or "manhwa"
    try:
        eng = engine_for(app, s, style)
    except Exception:  # noqa: BLE001 - no models listed yet: the page says the usual look
        eng = {}
    lt = s.get("look_test") or {}
    return {"look_locked": bool((s.get("look") or {}).get("locked")), "look_name": eng.get("name") or "",
            "look_test": [{"k": k, "id": r.get("id"), "name": r.get("name")} for k, r in enumerate(lt.get("results") or [])],
            "look_test_made": lt.get("made")}


def _job(app, pid, title, steps, weight, body, start_now=True):
    tonight = bool(body.get("overnight"))
    jid = app.jobs.create(title, steps, weight, project_id=pid, start_now=start_now and not tonight, overnight=tonight)
    app.runner.publish_job(jid)
    return {"job": jid, "tonight": tonight}


def route(app, method, parts, q, body, raw=None):
    if not parts or parts[0] != "books":
        return NOT_MINE
    try:
        if method == "GET":
            return _get(app, parts[1:], q)
        return _post(app, parts[1:], q, body)
    except Refused:
        raise
    except (KeyError, ValueError) as e:
        raise Refused(400, str(e) if str(e)[:1].isupper() else "That can't be done.") from None


# ------------------------------------------------------------------ GET

def _writing_now(app, pid) -> dict | None:
    """What Gemma is writing in this book right now (the live line under the chapter): its job, step and note."""
    row = app.db.one("SELECT id, title, progress FROM jobs WHERE project_id=? AND state='running' ORDER BY created LIMIT 1", (pid,))
    if not row:
        return None
    return {"job": row["id"], "title": row["title"], "progress": row["progress"] or 0, "note": app.runner.notes.get(row["id"], "")}


def _get(app, rest, q):
    from . import projects as P
    if not rest:
        return P.listing(app, kind="book")
    pid = rest[0]
    store = _store(app, pid)
    if len(rest) == 1:
        s = store.story()
        nums = store.chapter_numbers()
        statuses = [store.status(n) for n in nums]
        for st in statuses:
            ch = store.chapter(st["number"]) or {}
            st["changed_after_notes"] = bool(ch.get("changed_after_notes"))
            st["knows_flags"] = ch.get("knows_flags") or []
        return {"project": P.card(app, pid), "premise": s.get("premise", ""), "language": s.get("language", "English"),
                "lengths": s["lengths"], "plan": s.get("plan") or {}, "guide": s.get("guide") or {},
                "questions": [{"key": k, "text": t} for k, t in QUESTIONS], "style": s.get("style") or "",
                "look_locked": bool((s.get("look") or {}).get("locked")), "chapters": statuses, "cast": store.cast(),
                "outline": store.memory()["outline"], "import_pending": bool(_pending(store)),
                "rules": rules_view(s), "parts": [{"key": k, "label": PART_LABELS[k]} for k in PARTS],
                "deep_parts": [{"key": k, "label": PART_LABELS[k]} for k in DEEP_PARTS],
                "mode": s.get("mode") or "prose", "how": s.get("how") or "",
                "imported": any(st.get("source") == "imported" for st in statuses),
                "writing": _writing_now(app, pid), "planned_left": _planned_left(store), "to_check": _to_check(store),
                **_look_view(app, store)}
    if len(rest) == 3 and rest[1] == "look-test":   # one look test sheet, to compare by eye on the webtoon page
        from .server import FileReply
        results = (s := store.story()).get("look_test", {}).get("results") or []
        k = int(rest[2]) if rest[2].isdigit() else -1
        sheet = Path(store.root).parent / results[k]["sheet"] if 0 <= k < len(results) else None
        if not sheet or not sheet.is_file():
            raise Refused(404, "That look test sheet isn't there any more.")
        return FileReply(sheet)
    if rest[1:] == ["sheets"]:
        return {"characters": sheets_needed(app, store, int(q("chapter", "0") or 0))}
    if rest[1:] == ["notes"]:
        return notes(store, int(q("upto", "0") or 0))
    if len(rest) == 3 and rest[1] == "chapters":
        n = int(rest[2])
        ch = store.chapter(n)
        if ch is None:
            raise Refused(404, "No such chapter.")
        text = store.chapter_text(n)
        plan = [{"beat": str(x.get("beat") or ""), "location": str(x.get("location") or ""),
                 "characters": [str(c) for c in x.get("characters") or []][:6]} for x in (ch.get("plan") or {}).get("scenes") or []]
        return {"number": n, "title": ch.get("title", ""), "text": text, "scenes": scenes_of(ch, text),
                "changed_after_notes": bool(ch.get("changed_after_notes")), "can_undo": bool(ch.get("history")),
                "plan": plan, "scenes_done": len([x for x in ch.get("scenes_text") or [] if x]), "written": bool(ch.get("written")),
                "beat": store.memory()["outline"]["beats"].get(str(n), "")}
    if rest[1:] == ["import"]:
        return {"chapters": _pending(store) or []}
    if len(rest) == 5 and rest[1] == "panels" and rest[4] in ("preview", "bubbles"):   # one panel with its lettering
        return panel_preview(app, pid, store, int(rest[2]), int(rest[3]), rest[4])
    if len(rest) == 3 and rest[1] == "plan":   # a chapter's panel plan, skimmable
        sb = store.storyboard(int(rest[2])) or {}
        return {"panels": [{"index": k, "shot": p.get("shot", ""), "action": p.get("action", ""),
                            "dialogue": p.get("dialogue", []), "hook": bool(p.get("hook")), "cliffhanger": bool(p.get("cliffhanger")),
                            "space_after": p.get("space_after") or "short", "looks": p.get("looks") or [],
                            "bubble_moves": p.get("bubble_moves") or {},
                            "drawn": bool(p.get("versions"))} for k, p in enumerate(sb.get("panels") or [])]}
    return NOT_MINE


def panel_preview(app, pid, store, n: int, k: int, what: str):
    """One panel lettered as it will be read (its gap above with the bubbles), to drag the bubbles around."""
    from .story.lettering import GAP_W, draw_bubble, layout
    from PIL import Image, ImageDraw
    sb = store.storyboard(n) or {}
    panels = sb.get("panels") or []
    if not 0 <= k < len(panels) or not panels[k].get("versions"):
        raise Refused(404, "That panel isn't drawn yet.")
    p = panels[k]
    v = p["versions"][p.get("chosen", 0)]
    folder = app.project_folder(pid)
    width = 800
    entry = {"file": str(folder / v["file"]), "dialogue": p.get("dialogue", []), "characters": p.get("characters", []),
             "placement": p.get("placement", {}), "speaker_side": (v.get("story") or {}).get("speaker_side", ""),
             "bubble_moves": p.get("bubble_moves") or {}}
    bubbles, need = layout(entry, width)
    gap = max(need, int(GAP_W * width))
    if what == "bubbles":
        return {"width": width, "gap": gap,
                "bubbles": [{"index": i, "x": b["x"], "y": b["y"] + max(0, gap - need), "w": b["w"], "h": b["h"], "text": (p.get("dialogue") or [{}])[i].get("text", "")
                             if i < len(p.get("dialogue") or []) else ""} for i, b in enumerate(bubbles)]}
    with Image.open(entry["file"]) as im:
        im = im.convert("RGB")
        im = im.resize((width, round(im.height * width / im.width)))
    canvas = Image.new("RGB", (width, gap + im.height), (255, 255, 255))
    d = ImageDraw.Draw(canvas)
    for b in bubbles:
        draw_bubble(d, dict(b, y=b["y"] + max(0, gap - need)), gap + 18, width)
    canvas.paste(im, (0, gap))
    out = app.paths.cache / "previews" / f"panel-{pid}-{n}-{k}.png"
    out.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(out)
    from .server import FileReply
    return FileReply(out)


def scenes_of(ch: dict, text: str) -> list[str]:
    """The chapter in its scenes (a written chapter keeps them; an imported one is split at its scene breaks)."""
    body = re.sub(r"^#.*\n+", "", text or "").strip()
    parts = [p.strip() for p in re.split(r"\n\s*(?:\* \* \*|\*\*\*|#)\s*\n", body) if p.strip()]
    return parts or ([body] if body else [])


def notes(store, upto: int = 0) -> dict:
    """Story notes: The plan, and So far as it stood after chapter `upto` (0 = now)."""
    s = store.story()
    mem, cast = store.memory(), store.cast()
    nums = store.chapter_numbers()
    if upto and nums and upto < max(nums):
        snap = store.read_json(f"snapshots/after_{int(upto):04d}.json")
        if snap:
            mem, cast = snap["memory"], snap["cast"]
    at = upto or (max(nums) if nums else 10 ** 9)
    timeline = [{"chapter": int(k), **v} for k, v in sorted((mem.get("timeline") or {}).items(), key=lambda kv: int(kv[0]))
                if int(k) <= at]
    places = sorted({str(p) for p in (s.get("places") or {})})
    return {"upto": at, "chapters": nums,
            "plan": {**(s.get("guide") or {}), **(s.get("plan") or {}), "premise": s.get("premise", "")},
            "so_far": {"characters": [{"id": c["id"], "name": c["name"], "state": c.get("state", ""), "look_now": c.get("look_now", ""),
                                       "marks": c.get("marks") or [], "first": c.get("first_chapter")} for c in cast if c.get("name")],
                       "places": places, "timeline": timeline[-60:],
                       "knows": [k for k in mem.get("knows") or [] if int(k.get("since") or 0) <= at][-80:],
                       "threads": [t for t in mem.get("threads") or [] if not t.get("resolved")][-40:]}}


def rules_view(s: dict) -> dict:
    from .story.rules import RULES
    off = set(s.get("rules_off") or [])
    return {"built_in": [{"id": r["id"], "label": r["label"], "example": r["example"], "on": r["id"] not in off} for r in RULES],
            "own": s.get("writing_rules", "")}


# ------------------------------------------------------------------ POST

def _post(app, rest, q, body):
    from . import projects as P
    if not rest:   # a new book: a title and what it's about
        title = str(body.get("title") or "").strip()[:80]
        if not title:
            raise Refused(400, "Give the book a title.")
        pid = P.create(app, title, "book", bool(body.get("private")))
        how = str(body.get("how") or "")
        store = app.story(pid)
        store.update_story({"premise": str(body.get("about") or "").strip()[:4000],
                            "language": str(body.get("language") or "English")[:40],
                            "mode": "script" if how == "webtoon" else "prose", "how": how})
        for cid in [str(x) for x in body.get("characters") or []][:20]:   # step 1's characters, from the Library
            ch = app.library.get(cid)
            if ch and ch["kind"] == "character":
                card = (ch.get("data") or {}).get("card") or {}
                store.upsert_character({"name": ch["name"], "library_id": cid, "appearance": card.get("look", ""),
                                        "confirmed": True, "match_name": True})
        out = {"id": pid}
        # "Start the book" starts Gemma's plan right away (the UI check of 26 Nov 2026: it only made an empty book)
        if how in ("gemma", "webtoon") and store.story().get("premise", "").strip():
            out.update(_job(app, pid, "Gemma's plan for the book", [{"name": "Plan", "block": "writing.plan",
                                                                    "params": {}}], "light", {}))
        return out
    pid, op = rest[0], rest[1:]
    store = _store(app, pid)
    if op == ["story"]:
        allowed = {"premise", "language", "writing_rules", "lengths", "style"}
        return store.update_story({k: v for k, v in (body.get("changes") or {}).items() if k in allowed})
    if op == ["plan"]:   # Gemma writes a short plan you check
        return _job(app, pid, "Gemma's plan for the book", [{"name": "Plan", "block": "writing.plan", "params": {}}], "light", body)
    if op == ["answers"]:
        plan = dict(store.story().get("plan") or {})
        answers = dict(plan.get("answers") or {})
        for k, _ in QUESTIONS:
            if k in body:
                answers[k] = str(body[k] or "not sure yet").strip()[:800]
        plan["answers"] = answers
        for k in ("pov", "tense"):
            if k in body:
                plan[k] = str(body[k] or "").strip()[:80]
        if "hooks" in body:
            plan["hooks"] = bool(body["hooks"])
        store.update_story({"plan": plan})
        if "guide" in body:
            store.update_story({"guide": {k: str(v)[:3000] for k, v in (body.get("guide") or {}).items()}})
        return {"plan": plan}
    if op == ["write"]:
        # only what the plan holds, so Gemma never writes chapters you haven't seen planned (26 Nov 2026: the box went
        # past the plan's 10 and Gemma planned chapter 11 on her own)
        check = _to_check(store)
        if check:
            raise Refused(409, f"Look at Gemma's plan for chapters {_span(check)} first: keep it or plan again.")
        left = _planned_left(store)
        if not left:
            raise Refused(409, "The plan's chapters are all written. Plan the next chapters first.")
        count = max(1, min(int(body.get("count") or 1), left))
        return _job(app, pid, f"Write {count} chapter{'s' * (count > 1)}", [
            {"name": "Write", "block": "writing.write", "params": {"count": count, "note": str(body.get("note", ""))[:1000]}}],
            "heavy", body)
    if op == ["plan-next"]:
        if _to_check(store):
            raise Refused(409, "Gemma's last plan for the next chapters is waiting for you to look at it.")
        count = max(1, min(int(body.get("count") or 10), 20))
        start = _next_unplanned(store)
        return _job(app, pid, f"Plan chapters {start}–{start + count - 1}", [
            {"name": "Plan", "block": "writing.outline", "params": {"count": count, "note": str(body.get("note", ""))[:1000]}}],
            "light", body)
    if op == ["plan-next", "keep"]:   # you looked at it: kept, with any lines you changed
        check = _to_check(store)
        lines = {str(k): " ".join(str(v or "").split())[:600] for k, v in (body.get("beats") or {}).items()}

        def keep(m):
            for k in check:
                if lines.get(str(k)):
                    m["outline"]["beats"][str(k)] = lines[str(k)]
            m["outline"]["to_check"] = []
            return m
        store.update_memory(keep)
        return {"kept": check}
    if op == ["plan-next", "again"]:  # plan them again: Gemma's lines go, and a new plan starts
        check = _to_check(store)

        def drop(m):
            for k in check:
                m["outline"]["beats"].pop(str(k), None)
            m["outline"]["to_check"] = []
            return m
        store.update_memory(drop)
        count = max(1, min(int(body.get("count") or len(check) or 10), 20))
        start = _next_unplanned(store)
        return _job(app, pid, f"Plan chapters {start}–{start + count - 1}", [
            {"name": "Plan", "block": "writing.outline", "params": {"count": count, "note": str(body.get("note", ""))[:1000]}}],
            "light", body)
    if op == ["look", "use"]:   # "Use this look" under a look test sheet: that model, its own pictures as the style
        from .looktest import lock_series_look
        results = (store.story().get("look_test") or {}).get("results") or []
        k = int(body.get("k", -1))
        if not 0 <= k < len(results):
            raise Refused(404, "That look test isn't there any more.")
        r = results[k]
        folder = Path(store.root).parent
        refs = [str(folder / files[0]) for files in (r.get("files") or {}).values() if files and (folder / files[0]).is_file()][:4]
        return {"look": lock_series_look(store, r["id"], refs)}
    if op == ["look", "usual"]:   # back to the usual look
        store.update_story({"look": {}})
        return {"ok": True}
    if op == ["cast", "sheet"]:   # a sheet for a book character: four options to pick from, linked to the book
        c = next((x for x in store.cast() if x["id"] == str(body.get("id") or "")), None)
        if not c:
            raise Refused(404, "That character isn't in the book any more.")
        words = ". ".join(x for x in (c.get("appearance"), c.get("face"), c.get("description")) if (x or "").strip())
        if not words.strip():
            raise Refused(409, f"Say how {c['name']} looks first (Characters, then Look).")
        return _job(app, pid, f"Sheet for {c['name']}", [{"name": "Draw the sheet options", "block": "character.create", "params": {
            "description": words[:1500], "name": c["name"], "style": store.story().get("style") or "manhwa",
            "link": {"book": pid, "cast": c["id"]}}}], "standard", body)
    if op == ["stop-after"]:
        store.update_story({"stop_after_chapter": True})
        return {"ok": True}
    if op == ["mine"]:   # write it myself: a new chapter with your own text
        n = (max(store.chapter_numbers()) + 1) if store.chapter_numbers() else 1
        title = str(body.get("title") or f"Chapter {n}").strip()[:120]
        text = str(body.get("text") or "").strip()
        store.save_chapter_text(n, f"# Chapter {n}: {title}\n\n{text}\n")
        store.save_chapter(n, {"number": n, "title": title, "source": "mine", "written": True, "memory_done": False,
                               "words": len(text.split()), "plan": None, "scenes_text": []})
        return {"chapter": n}
    if len(op) == 3 and op[0] == "chapters":
        n = int(op[1])
        if op[2] == "save":   # your own edits to a chapter's text
            ch = store.chapter(n) or {}
            ch.setdefault("history", []).append(store.chapter_text(n))
            ch["history"] = ch["history"][-10:]
            text = str(body.get("text") or "")
            store.save_chapter_text(n, text if text.lstrip().startswith("#") else f"# Chapter {n}: {ch.get('title', '')}\n\n{text}\n")
            ch["changed_after_notes"], ch["words"] = True, len(text.split())
            store.save_chapter(n, ch)
            return {"ok": True}
        if op[2] == "change":   # "Change this scene" (or a passage you selected)
            change = str(body.get("change") or "").strip()[:1000]
            if not change:
                raise Refused(400, "Say what should change.")
            return _job(app, pid, f"Chapter {n}: change a scene", [{"name": "Change the scene", "block": "writing.change_scene",
                        "params": {"chapter": n, "scene": body.get("scene"), "passage": str(body.get("passage") or "")[:6000],
                                   "change": change}}], "light", body)
        if op[2] == "undo":
            ch = store.chapter(n) or {}
            if not ch.get("history"):
                raise Refused(409, "Nothing to undo.")
            store.save_chapter_text(n, ch["history"].pop())
            store.save_chapter(n, ch)
            return {"ok": True}
        if op[2] == "notes":   # bring the story notes up to date with a changed chapter
            ch = store.chapter(n) or {}
            ch["memory_done"], ch["changed_after_notes"] = False, False
            store.save_chapter(n, ch)
            return _job(app, pid, f"Chapter {n}: update the story notes", [{"name": "Story notes", "block": "gemma.story_memory",
                        "params": {"from": n, "to": n}}], "standard", body)
        if op[2] == "storyboard":   # the panel plan first, to skim before drawing
            return _job(app, pid, f"Chapter {n}: panel plan", [{"name": "Plan the panels", "block": "writing.storyboard",
                        "params": {"chapter": n, "style": store.story().get("style") or "manhwa", "redo": bool(body.get("redo"))}}],
                        "light", body)
    if op == ["notes"]:   # The plan's own fields, edited on the Story notes page
        changes = body.get("plan") or {}
        guide = {k: str(changes[k])[:3000] for k in ("world", "power_system", "tone", "rules") if k in changes}
        if guide:
            store.update_story({"guide": guide})
        plan = dict(store.story().get("plan") or {})
        for k in ("pov", "tense"):
            if k in changes:
                plan[k] = str(changes[k])[:80]
        if "hooks" in changes:
            plan["hooks"] = bool(changes["hooks"])
        store.update_story({"plan": plan})
        if "premise" in changes:
            store.update_story({"premise": str(changes["premise"])[:4000]})
        return notes(store)
    if op == ["end-look"]:   # "End this now"
        with store.lock:
            cast = store.cast()
            for c in cast:
                if c["id"] == body.get("character"):
                    c["look_now"] = ""
            store.save_cast(cast)
        return {"ok": True}
    if op == ["rules"]:
        from .story.rules import BY_ID
        changes = {}
        if "off" in body:
            changes["rules_off"] = [r for r in body.get("off") or [] if r in BY_ID]
        if "own" in body:
            changes["writing_rules"] = str(body.get("own") or "")[:4000]
        store.update_story(changes)
        return rules_view(store.story())
    if op == ["import", "split"]:
        return {"chapters": split_for_checking(app, store, str(body.get("path") or ""))}
    if op == ["import", "fix"]:
        return {"chapters": fix_pending(store, body)}
    if op == ["import", "keep"]:
        return keep_pending(app, pid, store, body)
    if op == ["read"]:   # build the story notes in chunks (100 chapters each), overnight if long
        return read_in_chunks(app, pid, store, int(body.get("chunk") or 100), bool(body.get("overnight")))
    if op == ["cast", "suggest"]:
        return suggest_parts(app, store, body)
    if op == ["cast", "save"]:
        return save_parts(store, body)
    if op == ["export"]:
        from .book_export import export
        return {"path": str(export(app, pid, store, str(body.get("format") or "word"), body.get("from"), body.get("to")))}
    if op == ["rewind"]:
        row = app.db.one("SELECT name FROM projects WHERE id=?", (pid,))
        if " ".join(str(body.get("name") or "").split()).casefold() != " ".join(row["name"].split()).casefold():
            raise Refused(400, f"Type the book's name exactly ({row['name']}) to go back.")
        store.rewind(int(body.get("after", 0)))
        return {"ok": True}
    if len(op) == 3 and op[0] == "panels" and op[2] == "bubble":   # you dragged a speech bubble
        n = int(op[1])

        def fn(sb):
            p = sb["panels"][int(body.get("panel", -1))]
            moves = dict(p.get("bubble_moves") or {})
            moves[str(int(body.get("bubble", 0)))] = [int(body.get("dx", 0)), int(body.get("dy", 0))]
            p["bubble_moves"] = moves
            return sb
        store.update_storyboard(n, fn)
        return {"ok": True}
    if len(op) == 3 and op[0] == "panels" and op[2] == "text":   # change a line in a bubble
        n = int(op[1])

        def fn2(sb):
            p = sb["panels"][int(body.get("panel", -1))]
            k = int(body.get("line", 0))
            if 0 <= k < len(p.get("dialogue") or []):
                p["dialogue"][k]["text"] = str(body.get("text") or "")[:300]
            return sb
        store.update_storyboard(n, fn2)
        return {"ok": True}
    return NOT_MINE


# ------------------------------------------------------------------ import: a chapter list to fix first

def _pending(store) -> list[dict] | None:
    return store.read_json("import_pending.json", None)


def _summary_rows(chapters: list[dict]) -> list[dict]:
    words = [len(c["text"].split()) for c in chapters]
    mid = sorted(words)[len(words) // 2] if words else 0
    rows = []
    for k, c in enumerate(chapters):
        first = next((ln.strip() for ln in c["text"].splitlines() if ln.strip()), "")
        odd = words[k] < max(150, mid * 0.15) or (mid and words[k] > mid * 4)
        rows.append({"index": k, "title": c.get("title") or "", "first": first[:160], "words": words[k],
                     "looks_wrong": bool(odd), "keep": c.get("keep", True)})
    return rows


def split_for_checking(app, store, path: str) -> list[dict]:
    from .story.importer import ImportProblem, read_file, split_chapters
    p = Path(path)
    if not p.is_file() or not app.paths.inside(p):
        raise Refused(400, "Upload the book's file first.")
    lo, hi = store.lengths()["chapter_words"]
    try:
        chapters = split_chapters(read_file(p), fallback_words=round((lo + hi) / 2))
    except ImportProblem as e:
        raise Refused(400, str(e)) from None
    if not chapters:
        raise Refused(400, "No text was found in that file.")
    store.write_json("import_pending.json", chapters)
    store.write_json("import_undo.json", [])
    return _summary_rows(chapters)


def fix_pending(store, body: dict) -> list[dict]:
    """merge (with the one before), drop / keep (not a chapter), rename, split (at a paragraph), undo."""
    chapters = _pending(store)
    if chapters is None:
        raise Refused(409, "There's no import waiting.")
    undo = store.read_json("import_undo.json", []) or []
    op = body.get("op")
    if op == "undo":
        if not undo:
            raise Refused(409, "Nothing to undo.")
        chapters = undo.pop()
    else:
        undo.append(json.loads(json.dumps(chapters)))
        k = int(body.get("index", -1))
        if not 0 <= k < len(chapters):
            raise Refused(400, "No such chapter.")
        if op == "merge" and k > 0:
            chapters[k - 1]["text"] += "\n\n" + chapters[k]["text"]
            del chapters[k]
        elif op in ("drop", "keep"):
            chapters[k]["keep"] = op == "keep"
        elif op == "rename":
            chapters[k]["title"] = str(body.get("title") or "").strip()[:120]
        elif op == "split":
            paras = [x for x in re.split(r"\n\s*\n", chapters[k]["text"]) if x.strip()]
            at = max(1, min(int(body.get("at") or len(paras) // 2), len(paras) - 1))
            chapters[k:k + 1] = [{"title": chapters[k].get("title", ""), "text": "\n\n".join(paras[:at])},
                                 {"title": "", "text": "\n\n".join(paras[at:])}]
    store.write_json("import_pending.json", chapters)
    store.write_json("import_undo.json", undo[-30:])
    return _summary_rows(chapters)


def keep_pending(app, pid, store, body: dict) -> dict:
    chapters = [c for c in (_pending(store) or []) if c.get("keep", True)]
    if not chapters:
        raise Refused(409, "There's nothing to keep.")
    start = (max(store.chapter_numbers()) + 1) if store.chapter_numbers() else 1
    for i, c in enumerate(chapters):
        n = start + i
        title = c.get("title") or f"Chapter {n}"
        store.save_chapter_text(n, f"# Chapter {n}: {title}\n\n{c['text']}\n")
        store.save_chapter(n, {"number": n, "title": title, "source": "imported", "written": True, "memory_done": False,
                               "words": len(c["text"].split()), "plan": None, "scenes_text": []})
    store.path("import_pending.json").unlink(missing_ok=True)
    store.path("import_undo.json").unlink(missing_ok=True)
    app.log.write("novel_imported", chapters=len(chapters))
    out = {"chapters": len(chapters), "from": start, "to": start + len(chapters) - 1}
    if body.get("read", True):
        out.update(read_in_chunks(app, pid, store, int(body.get("chunk") or 100), bool(body.get("overnight"))))
    return out


def read_in_chunks(app, pid, store, chunk: int = 100, overnight: bool = False) -> dict:
    """The story notes are built chunk by chunk (each its own job, so the first chapters are ready early)."""
    todo = [n for n in store.chapter_numbers() if not (store.chapter(n) or {}).get("memory_done")]
    if not todo:
        return {"jobs": []}
    chunk = max(10, min(chunk, 500))
    jobs = []
    for k in range(0, len(todo), chunk):
        part = todo[k:k + chunk]
        jid = app.jobs.create(f"Read chapters {part[0]}–{part[-1]}", [{"name": "Story notes", "block": "gemma.story_memory",
                              "params": {"from": part[0], "to": part[-1]}}], "heavy", project_id=pid,
                              start_now=not overnight and k == 0, overnight=overnight or k > 0)
        app.runner.publish_job(jid)
        jobs.append(jid)
    return {"jobs": jobs, "chunks": len(jobs)}


# ------------------------------------------------------------------ characters: a box per part, with Suggest

SUGGEST_SYSTEM = """You help someone make up a character for their story. Fill ONLY the parts asked for, so they fit
the parts already set and the story's world. Keep each part short and visual (a few words). Adults can look
youthful or petite; never make someone a child unless their age says so. Reply with JSON only: {"<part>": "<value>"}."""
CHECK_SYSTEM = """Check a character's parts against each other and the story's world: is anything impossible or
contradictory (an age that doesn't fit the description, a body or species that clashes with the rest, a world where
it can't exist)? Fix only what doesn't fit, keeping the rest exactly. Reply with JSON only: the full set of parts."""


def suggest_parts(app, store, body: dict) -> dict:
    from .guide.gemma import parse_json
    have = {k: str(v) for k, v in (body.get("have") or {}).items() if k in PARTS + DEEP_PARTS and str(v).strip()}
    want = body.get("parts")
    if want == "rest":
        want = [k for k in PARTS if k not in have]
    want = [k for k in (want or []) if k in PARTS + DEEP_PARTS]
    if not want:
        return {"parts": {}}
    s = store.story()
    world = {"premise": s.get("premise", "")[:1500], "world": (s.get("guide") or {}).get("world", "")[:1200],
             "tone": (s.get("guide") or {}).get("tone", "")[:300]}
    ask = {"name": str(body.get("name") or ""), "story": world, "already_set": have, "fill": want,
           "avoid": [str(x) for x in body.get("avoid") or []][:20]}
    model = app.guide_model()
    with app.ollama.held():   # the idea and its check share one load of Gemma
        raw = app.ollama.generate(model, json.dumps(ask, ensure_ascii=False), system=SUGGEST_SYSTEM, json_format=True,
                                  options={"temperature": 0.9})
        got = {k: str(v).strip()[:200] for k, v in (parse_json(raw) or {}).items() if k in want and str(v).strip()}
        # checked before you see it: does it fit what's set and the world?
        checked = parse_json(app.ollama.generate(model, json.dumps({"story": world, "parts": {**have, **got}}, ensure_ascii=False),
                                                 system=CHECK_SYSTEM, json_format=True)) or {}
    for k in list(got):
        if isinstance(checked.get(k), str) and checked[k].strip():
            got[k] = checked[k].strip()[:200]
    return {"parts": got}


def appearance_from(parts: dict) -> str:
    """The parts as the look the panels use (it starts with the age, as the panel prompts expect)."""
    age, gender = parts.get("age", "").strip(), parts.get("gender", "").strip()
    head = " ".join(x for x in (f"a {age}" if age and age[0].isdigit() and "year" in age else age, gender) if x).strip()
    rest = [parts.get(k, "").strip() for k in ("height", "body", "skin", "hair", "eyes", "face", "marks") if parts.get(k, "").strip()]
    out = ", ".join([head] + rest if head else rest)
    if parts.get("outfit", "").strip():
        out += f". Wears {parts['outfit'].strip()}"
    return out.strip(", .") + "." if out else ""


def save_parts(store, body: dict) -> dict:
    parts = {k: str(v).strip()[:300] for k, v in (body.get("parts") or {}).items() if k in PARTS + DEEP_PARTS}
    fields = {"parts": parts, "appearance": appearance_from(parts), "confirmed": True}
    if parts.get("personality"):
        fields["personality"] = parts["personality"]
    for key in ("fixed_traits", "changes"):   # "Always the same" and "Changes with the scene"
        if key in body:
            raw = body[key]
            fields[key] = [x.strip() for x in (raw if isinstance(raw, list) else str(raw).split(",")) if x.strip()][:8]
    if body.get("name"):
        fields["name"] = str(body["name"]).strip()[:80]
    if body.get("id"):
        fields["id"] = body["id"]
    return store.upsert_character({**fields, "match_name": False})


# ------------------------------------------------------------------ jobs

PLAN_SYSTEM = """You plan a story with its author. From the premise, write a short plan the author will check:
the world (a few sentences), the tone, the world's rules (what is possible and what isn't, if any), the point of view
and tense that suit it, the first ten chapters as one line each, and the characters the premise names or clearly
needs (name, role in the story, a few words on how they look). Keep it short and concrete. Reply with JSON only:
{"world": "", "tone": "", "rules": "", "pov": "", "tense": "", "chapters": ["..."],
 "characters": [{"name": "", "role": "", "look": ""}]}"""


@register("writing.plan", "Gemma's plan for a book", "Writing", "light", "gemma",
          "Gemma writes a short plan from the premise (world, tone, point of view, tense, the first ten chapters) "
          "for you to check before anything is written.", accepts=("text",), produces=("text",))
def _plan(ctx, params):
    from .guide.gemma import parse_json
    from .story.blocks import story_for
    store = story_for(ctx, params)
    s = store.story()
    if not s.get("premise", "").strip():
        raise PlainError("Say what the book is about first.", "no_premise")
    ctx.acquire_gpu("gemma")
    answers = (s.get("plan") or {}).get("answers") or {}
    raw = ctx.app.ollama.generate(ctx.app.guide_model(), json.dumps({"premise": s["premise"], "language": s.get("language"),
                                  "author_answers": answers}, ensure_ascii=False), system=PLAN_SYSTEM, json_format=True)
    data = parse_json(raw) or {}
    guide = {"world": str(data.get("world") or "")[:3000], "tone": str(data.get("tone") or "")[:800]}
    if data.get("rules"):
        guide["rules"] = str(data["rules"])[:2000]
    store.update_story({"guide": guide})
    # the characters the premise names go to Characters (marked "Found": you keep or remove them)
    have = {c["name"].strip().lower() for c in store.cast() if c.get("name")}
    for c in [x for x in data.get("characters") or [] if isinstance(x, dict)][:12]:
        name = " ".join(str(c.get("name") or "").split())[:80]
        if not name or name.lower() in have:
            continue
        have.add(name.lower())
        store.upsert_character({"name": name, "role": str(c.get("role") or "")[:200],
                                "appearance": str(c.get("look") or "")[:400], "origin": "plan", "confirmed": False,
                                "match_name": False})
    plan = dict(s.get("plan") or {})
    plan.update({"pov": str(data.get("pov") or plan.get("pov") or "")[:80], "tense": str(data.get("tense") or plan.get("tense") or "")[:80],
                 "hooks": plan.get("hooks", True), "made": time.time()})
    store.update_story({"plan": plan})

    def fn(m):
        start = (max(store.chapter_numbers()) + 1) if store.chapter_numbers() else 1
        for i, line in enumerate([str(x) for x in data.get("chapters") or []][:10]):
            m["outline"]["beats"][str(start + i)] = line.strip()
        return m
    store.update_memory(fn)
    ctx.progress(1.0)
    return {"chapters": len(data.get("chapters") or [])}


CHANGE_SYSTEM = """You are the author of this novel. Rewrite ONLY the passage given, following the author's change,
true to the story memory (names, injuries, places, who knows what) and in the same voice, point of view and tense.
Reply with the new passage only: no notes, no title."""


@register("writing.change_scene", "Change a scene", "Writing", "light", "gemma",
          "Rewrites one scene (or a passage you selected) the way you say, true to the story notes; the old text is "
          "kept so Undo brings it back.", accepts=("text",), produces=("text",))
def _change_scene(ctx, params):
    from .story import prompts as P
    from .story.blocks import story_for, writer_for
    from .story.writer import clean_prose
    store = story_for(ctx, params)
    n = int(params.get("chapter") or 0)
    ch = store.chapter(n)
    if ch is None:
        raise PlainError("That chapter isn't there.", "no_chapter")
    text = store.chapter_text(n)
    passage = str(params.get("passage") or "").strip()
    if not passage:
        scenes = scenes_of(ch, text)
        k = int(params.get("scene") or 0)
        if not 0 <= k < len(scenes):
            raise PlainError("That scene isn't there.", "no_scene")
        passage = scenes[k]
    if passage not in text:
        raise PlainError("That passage isn't in the chapter any more.", "no_passage")
    writer = writer_for(ctx, store)
    s = writer.story()
    pack = P.memory_pack(s, store.cast(), store.memory(), upto=n)
    msgs = [{"role": "system", "content": P.writer_system(s) + "\n" + CHANGE_SYSTEM},
            {"role": "user", "content": f"{pack}\n\nCHAPTER {n} PASSAGE:\n{passage}\n\nTHE AUTHOR'S CHANGE: {params['change']}"}]
    new = clean_prose(writer.gemma.text(msgs, 0.8, int(len(passage.split()) * 2.4) + 400))
    if not new.strip():
        raise PlainError("Gemma returned nothing. Press Try again.", "empty")
    ch.setdefault("history", []).append(text)
    ch["history"] = ch["history"][-10:]
    store.save_chapter_text(n, text.replace(passage, new.strip(), 1))
    ch["changed_after_notes"] = True
    ch["words"] = len(store.chapter_text(n).split())
    store.save_chapter(n, ch)
    ctx.progress(1.0)
    return {"chapter": n, "words": len(new.split())}
