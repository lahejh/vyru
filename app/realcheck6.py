"""Real checks of the fix build of 26 Nov 2026 (his go the same night): what failed for him, run on the card in the
test copy that is wiped afterwards, made-up material only; pictures and clips go to logs\\small-tests-<time> for
Claude to look at.

- video: a 10 s video from a description on Home (the one that failed twice with "couldn't be read"); why each of
  Gemma's answers stopped, the shots, the length; then the same with a character picked under Who (after webtoon).
- plan: a made-up book whose ten planned chapters are written: Plan the next 10 (Gemma), keep them with one line
  changed, then chapter 11 written from the kept line.
- webtoon: a made-up book, chapter 1 written by Gemma, a sheet for each main character (four options, the first
  picked), then the chapter's panels in the usual look, each checked against the sheets; the look test's place.
"""
from __future__ import annotations

import json
import shutil
import time
from pathlib import Path


def fixes_test(app, api, run, files_of, items_of, report, say, out, pid, scenes=("plan", "webtoon", "video")) -> None:
    made = {}
    for key in scenes:
        try:
            {"video": _video, "plan": _plan, "webtoon": _webtoon, "lesson": _lesson}[key](
                app, api, run, files_of, items_of, report, say, out, pid, made)
        except Exception as e:  # noqa: BLE001
            report(False, f"Fixes {key}: {type(e).__name__}: {str(e)[:300]}")


def _events(app, since: float, kinds) -> list[dict]:
    return [e for e in app.log.recent if e.get("t", 0) >= since and e.get("event") in kinds]


def _video(app, api, run, files_of, items_of, report, say, out, pid, made) -> None:
    from . import media
    tries = [("plain", [], "a made-up red kite rises over a green hill, loops twice in the wind, then drifts down "
                           "towards a small white farmhouse at the bottom of the hill")]
    if made.get("character"):
        tries.append(("with Who", [made["character_name"]], "she walks along the made-up quay at dusk holding a small "
                                                              "lantern, stops and looks out at the sea"))
    for name, who, words in tries:
        t0 = time.time()
        plan = api("POST", "guide/plan", {"text": words, "type": "Video", "chosen": ["10 seconds long"] +
                                          ([f"with {who[0]}"] if who else [])})
        if plan.get("pick_template") or not plan.get("id"):   # Gemma unsure of the kind: pick it like he would
            say(f"INFO  Video ({name}): Gemma asked which kind: {plan.get('pick_template')}")
            plan = api("POST", "guide/plan", {"text": words, "type": "Video", "template": "video_from_description",
                                              "chosen": ["10 seconds long"] + ([f"with {who[0]}"] if who else [])})
        for q in plan.get("questions") or []:
            plan = api("POST", "guide/answer", {"plan": plan["id"], "key": q["key"], "you_choose": True})
        seconds = (plan.get("values") or {}).get("seconds", {}).get("value")
        jid = api("POST", "guide/approve", {"plan": plan["id"], "project": pid, "start_now": True, "who": who})["job"]
        job, secs = run(jid)
        step = job["steps"][0]
        res = step.get("result") or {}
        calls = _events(app, t0, ("gemma_call", "gemma_bad_json", "gemma_salvaged", "shots_fallback", "video_shots"))
        say(f"INFO  Video ({name}): template {plan.get('template')}, seconds asked {seconds}; Gemma: " +
            "; ".join(f"{e['event']} {e.get('kind', '')} {e.get('secs', '')}s stop={e.get('stop', '')} tokens={e.get('tokens', '')}"
                      if e["event"] == "gemma_call" else f"{e['event']} {json.dumps({k: v for k, v in e.items() if k not in ('t', 'event')})}"
                      for e in calls))
        vids = [f for f in files_of(job) if f.lower().endswith(".mp4")]
        length = media.probe(app, Path(vids[0])).get("duration") if vids else 0
        if vids:
            shutil.copyfile(vids[0], out / f"fix_video_{name.replace(' ', '_')}.mp4")
            for k, at in enumerate((0.5, (length or 10) / 2, max(0.5, (length or 10) - 0.5))):
                try:
                    media.poster(app, Path(vids[0]), out / f"fix_video_{name.replace(' ', '_')}_{k}.jpg", at=at)
                except Exception:  # noqa: BLE001 - the clip itself is there to look at
                    pass
        shots = res.get("shots") or []
        chars = step["params"].get("characters")
        report(job["state"] == "done" and vids and length and length >= 8.5,
               f"Video ({name}): {job['state']} in {secs:.0f} s, {len(shots)} shots "
               f"({', '.join(s['start'] + ' ' + str(s['seconds']) + ' s' for s in shots)}), {length or 0:.1f} s long"
               f"{'; note: ' + res['note'] if res.get('note') else ''}{'; characters ' + str(chars) if who else ''}"
               f"{'; ' + str(job.get('error_plain')) if job['state'] != 'done' else ''}")
        if who:
            report(bool(chars) and chars == [made["character"]], f"Video ({name}): the picked character reached the job: {chars}")
        from .chain import job_chain
        (out / f"chain_video_{name.replace(' ', '_')}.txt").write_text(job_chain(app, jid), encoding="utf-8")


def _plan(app, api, run, files_of, items_of, report, say, out, pid, made) -> None:
    bid = api("POST", "books", {"title": "Made-up Tide Clock", "about": "A made-up clockmaker in a small fishing town "
                                "builds a clock that tells the tides, and finds it also tells when people will leave."})["id"]
    job, secs = run(api("POST", f"books/{bid}/plan")["job"])
    store = app.story(bid)
    beats = store.memory()["outline"]["beats"]
    report(job["state"] == "done" and len(beats) >= 5, f"Plan: Gemma's book plan in {secs:.0f} s, {len(beats)} chapters planned")
    for n in sorted(int(k) for k in beats):
        store.save_chapter_text(n, f"# Chapter {n}\n\n{beats[str(n)]}\n")
        store.save_chapter(n, {"number": n, "title": f"Chapter {n}", "written": True, "memory_done": True,
                               "words": len(beats[str(n)].split())})
    book = api("GET", f"books/{bid}")
    try:
        api("POST", f"books/{bid}/write", {"count": 1})
        refused = False
    except Exception as e:  # noqa: BLE001 - the refusal is the point
        refused = "Plan the next chapters first" in str(getattr(e, "plain", e))
    report(book["planned_left"] == 0 and refused, f"Plan: with every planned chapter written, writing is refused "
                                                 f"({book['planned_left']} left)")
    t0 = time.time()
    job, secs = run(api("POST", f"books/{bid}/plan-next", {"count": 10})["job"])
    book = api("GET", f"books/{bid}")
    check = book["to_check"]
    beats = store.memory()["outline"]["beats"]
    lines = [beats.get(str(k), "") for k in check]
    (out / "fix_plan_next.txt").write_text("\n".join(f"{k}. {t}" for k, t in zip(check, lines)), encoding="utf-8")
    calls = _events(app, t0, ("gemma_call", "gemma_bad_json"))
    report(job["state"] == "done" and len(check) == 10 and all(len(x.split()) >= 4 for x in lines),
           f"Plan: the next 10 planned in {secs:.0f} s, chapters {check[:1]}–{check[-1:]}, waiting to be looked at; "
           f"Gemma {[(e['event'], e.get('stop')) for e in calls]}")
    first = check[0]
    mine = "Made-up change: the clock stops at midnight and the clockmaker's sister arrives by the last ferry."
    api("POST", f"books/{bid}/plan-next/keep", {"beats": {str(first): mine}})
    job, secs = run(api("POST", f"books/{bid}/write", {"count": 1})["job"])
    text = store.chapter_text(first) if first in store.chapter_numbers() else ""
    (out / f"fix_plan_chapter{first}.txt").write_text(text, encoding="utf-8")
    hit = [w for w in ("midnight", "sister", "ferry") if w in text.lower()]
    report(job["state"] == "done" and len(text.split()) > 400 and len(hit) >= 2,
           f"Plan: chapter {first} written in {secs:.0f} s from the kept line, {len(text.split())} words; "
           f"follows the changed line: {hit}")


def _webtoon(app, api, run, files_of, items_of, report, say, out, pid, made) -> None:
    from .looktest import series_scenes
    bid = api("POST", "books", {"title": "Made-up Harbour Lantern", "about": "A made-up girl finds a lantern on the "
                                "quay that lights up only near the old sailor who lives in the lighthouse."})["id"]
    store = app.story(bid)
    store.update_story({"style": "manhwa", "lengths": {"chapter_words": "500-700", "panels": "3-4"},
                        "plan": {"made": time.time(), "pov": "third person, close on Mira", "tense": "past"}})
    mira = store.upsert_character({"name": "Mira", "role": "main character", "appearance":
                                   "a made-up 17-year-old girl, slim, short teal hair with a side fringe, amber eyes, "
                                   "a yellow raincoat over a grey hoodie, dark jeans, red rubber boots"})
    oren = store.upsert_character({"name": "Oren", "role": "old sailor", "appearance":
                                   "a made-up old man in his seventies, broad shoulders, a white beard, a navy wool cap, "
                                   "a thick navy fisherman's sweater, brown trousers"})
    store.update_memory(lambda m: {**m, "outline": {**m["outline"], "beats": {"1": (
        "At dusk Mira finds a made-up brass lantern on the quay; it glows when old Oren walks past, and he tells her "
        "to bring it to the lighthouse.")}}})
    job, secs = run(api("POST", f"books/{bid}/write", {"count": 1})["job"])
    text = store.chapter_text(1)
    (out / "fix_webtoon_chapter1.txt").write_text(text, encoding="utf-8")
    report(job["state"] == "done" and len(text.split()) > 300, f"Webtoon: chapter 1 written in {secs:.0f} s, {len(text.split())} words")
    place = series_scenes(store, "manhwa")[0]["sentences"]
    say(f"INFO  Webtoon: the look test's first moment would read: {place[:220]}")
    from .books import sheets_needed
    need = sheets_needed(app, store, 1)
    report(any(c["name"] == "Mira" for c in need), f"Webtoon: sheets needed first: {[(c['name'], c['state']) for c in need]}")
    for c in need:
        job, secs = run(api("POST", f"books/{bid}/cast/sheet", {"id": c["id"]})["job"])
        lib = next(x for x in store.cast() if x["id"] == c["id"]).get("library_id")
        item = app.library.get(lib) if lib else None
        opts = (item or {}).get("files", {}).get("option") or []
        for k, f in enumerate(opts[:4]):
            shutil.copyfile(f, out / f"fix_sheet_{c['name']}_option{k + 1}.png")
        report(job["state"] == "done" and len(opts) >= 2, f"Webtoon: {c['name']}'s sheet options in {secs:.0f} s ({len(opts)}), linked {bool(lib)}")
        if not opts:
            continue
        job, secs = run(api("POST", f"library/{lib}/pick", {"option": 1})["job"])
        item = app.library.get(lib)
        sheet = (item["files"].get("sheet") or [None])[0]
        if sheet:
            shutil.copyfile(sheet, out / f"fix_sheet_{c['name']}.png")
        report(job["state"] == "done" and bool(sheet), f"Webtoon: {c['name']}'s sheet finished in {secs:.0f} s")
        if c["name"] == "Mira" and sheet:
            made["character"], made["character_name"] = lib, item["name"]
    need = sheets_needed(app, store, 1)
    report(all(c["state"] == "ready" for c in need), f"Webtoon: sheets now {[(c['name'], c['state']) for c in need]}")
    t0 = time.time()
    job, secs = run(api("POST", f"projects/{bid}/chapters/1/webtoon", {})["job"])
    sb = store.storyboard(1) or {}
    panels = sb.get("panels") or []
    folder = Path(store.root).parent
    rows = []
    for i, p in enumerate(panels):
        for v, ver in enumerate(p.get("versions") or []):
            f = folder / ver["file"]
            if f.is_file():
                shutil.copyfile(f, out / f"fix_panel{i + 1:02d}_v{v + 1}.png")
            res = {r.get("check"): (r.get("ok"), r.get("score")) for r in ((ver.get("checks") or {}).get("results") or [])}
            rows.append(f"panel {i + 1} v{v + 1}: ok={(ver.get('checks') or {}).get('ok')} match={res.get('character_match')}")
        with (out / "fix_panels.txt").open("a", encoding="utf-8") as fh:
            fh.write(json.dumps({"panel": i + 1, "shot": p.get("shot"), "characters": p.get("characters"),
                                 "action": p.get("action"), "setting": p.get("setting")}) + "\n")
    say("INFO  Webtoon panels: " + " | ".join(rows))
    from .chain import chapter_chain
    (out / "chain_webtoon_chapter1.txt").write_text(chapter_chain(app, store, 1), encoding="utf-8")
    model = _events(app, t0, ("panel_model",))
    matched = sum(1 for r in rows if "match=(" in r and "match=(None" not in r)
    report(job["state"] == "done" and len(panels) >= 3 and matched > 0,
           f"Webtoon: chapter 1 in {secs:.0f} s, {len(panels)} panels in {model[-1].get('model') if model else '?'}, "
           f"{matched} versions compared with the sheets{'; ' + str(job.get('error_plain')) if job['state'] != 'done' else ''}")


# Gemma's lesson, graded by Claude (the doc of 26 Nov 2026): what she does with a wide set of made-up requests. Only
# Gemma runs (no pictures); her plans and shot lists go to lesson_grades.jsonl for Claude to read.
LESSON_REQUESTS = [
    ("a cat", "Picture", []), ("my two kids on a beach, golden hour, they're building a sandcastle", "Picture", []),
    ("a 30 s ad for my bakery, upbeat", "Video", []), ("music video, sad rainy city", "Video", []),
    ("a dragon fight, 2 minutes, no blood", "Video", []), ("a 3-bedroom bungalow", "3D", []),
    ("an oak side table, 50 cm high", "3D", []), ("a product shot of a blue water bottle", "Picture", []),
    ("a calm narrator voice for chapter 1", "Sound", []), ("something cool", "Picture", []),
    ("a red car, actually make it blue", "Picture", []), ("a 10 seconds video of waves", "Video", ["30 seconds long"]),
    ("a red kite flying over a hill", "Picture", []), ("a woman walks her dog in the park at night, rain", "Video", []),
]
SHOT_REQUESTS = [("a 30 s ad for a made-up bakery: fresh bread out of the oven, a smiling baker, the shop sign", 30),
                 ("a sad music video in a rainy city at night: a man walks alone, neon reflections, he stops at a bus stop", 20),
                 ("a red kite rises over a green hill and loops in the wind", 10)]


def _lesson(app, api, run, files_of, items_of, report, say, out, pid, made) -> None:
    rows = []
    for text, kind, chosen in LESSON_REQUESTS:
        t0 = time.time()
        try:
            plan = api("POST", "guide/plan", {"text": text, "type": kind, "chosen": chosen})
        except Exception as e:  # noqa: BLE001
            plan = {"error": f"{type(e).__name__}: {str(e)[:200]}"}
        rows.append({"request": text, "type": kind, "chosen": chosen, "secs": round(time.time() - t0, 1),
                     "template": plan.get("template"), "pick": plan.get("pick_template"),
                     "values": {k: {"value": v.get("value"), "source": v.get("source"), "label": v.get("label")}
                                for k, v in (plan.get("values") or {}).items()},
                     "questions": [q.get("text") for q in plan.get("questions") or []], "error": plan.get("error")})
    for text, secs in SHOT_REQUESTS:
        jid = app.jobs.create("Lesson: shots", [{"name": "Shots", "block": "video.long", "params": {
            "description": text, "seconds": secs, "style": "realistic", "plan_only": True}}], "light", start_now=True)
        job, took = run(jid)
        res = (job["steps"][0].get("result") or {})
        rows.append({"shots_for": text, "seconds": secs, "state": job["state"], "secs": round(took, 1),
                     "gemma": res.get("gemma_shots"), "note": res.get("note")})
    with (out / "lesson_grades.jsonl").open("w", encoding="utf-8") as fh:
        for r in rows:
            fh.write(json.dumps(r, ensure_ascii=False) + "\n")
    answered = sum(1 for r in rows if not r.get("error") and (r.get("template") or r.get("pick") or r.get("gemma")))
    report(answered == len(rows), f"Lesson: Gemma answered {answered} of {len(rows)} made-up requests (graded by Claude "
                                  f"from lesson_grades.jsonl)")
