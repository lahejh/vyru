"""The webtoon panel engine and the panel review, from your earlier manhwa pipeline (asked for 22 Nov 2026).

Each panel gets two versions (seeds 41 and 42). With the Anima + Nova chain the work runs in stages so each model
loads once: first every layout (Anima Turbo, plain sentences: who is where), then the card is freed, then every
repaint (Nova Anime XL, Danbooru tags, the series' style copied from its reference panels, hires for small faces
and wide places, brightness 1.08). A panel whose versions both fail the checks is drawn again with seeds 43 and up.
Nothing is ever overwritten: every version keeps its own file; you pick, and the picks are saved in a file.

Review: contact sheets in reading order (every version of every panel, your pick marked) and a reader page at
phone width (390 px).
"""
from __future__ import annotations

import html
import json
import time
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont
from ..engine.watchdog import PlainError

SEEDS = (41, 42)
FIRST_REDRAW = 43
PHONE_WIDTH = 390


def cards_for(store, panel: dict) -> list[dict]:
    from .panels import find_character
    out = []
    for name in panel.get("characters", []):
        c = find_character(store.cast(), name)
        if c:
            out.append(c)
    return out


def hires_for(panel: dict) -> float | None:
    """Small faces (wide and full shots), monsters and detailed places get the hires pass."""
    shot = (panel.get("shot") or "").lower()
    if any(w in shot for w in ("wide", "full", "bird", "establishing")) or panel.get("hires"):
        return 1.5
    return None


def special_kind(panel: dict, cards: list[dict]) -> str | None:
    """fight (two people trading blows), monster (a creature that isn't a person) or shapes (exact shapes from
    a flat sketch); None for an ordinary panel. From Gemma's reading of the panel and the cards (story/reader.py)."""
    if panel.get("shapes"):
        return "shapes"
    kind = (panel.get("read") or {}).get("kind")
    if kind == "fight" and len(cards) == 2:
        return "fight"
    if kind == "creature" or any(c.get("kind") == "creature" or (c.get("read") or {}).get("creature") for c in cards):
        return "monster"
    return None


def linked_characters(app, cards: list[dict]) -> list[dict]:
    """The panel's characters that have a Library sheet: [{name, references, loras, trigger}] for the face check and
    a taught face."""
    from ..characters import resolve_characters
    out = []
    for c in cards:
        if not c.get("library_id"):
            continue
        got = resolve_characters(app, [c["library_id"]])
        if got and got[0]["references"]:
            item = app.library.get(c["library_id"]) or {}
            out.append({**got[0], "name": c.get("name") or got[0]["name"],
                        "trigger": str((item.get("data") or {}).get("trigger") or "")})
    return out


def taught_face(panel: dict, linked: list[dict]) -> dict | None:
    """One taught face per panel, as in your earlier pipeline (a LoRA acts on the whole picture, so it would put that
    face on everyone): only when the panel shows one person and that person has a taught face for Nova."""
    if len(panel.get("characters") or []) != 1 or len(linked) != 1:
        return None
    lora = (linked[0].get("loras") or {}).get("nova")
    return {"lora": lora, "trigger": linked[0].get("trigger", ""), "name": linked[0]["name"]} if lora else None


def engine_for(app, story: dict, style: str) -> dict:
    from ..modelcards import choose
    look = story.get("look") or {}
    return choose(app, "panel", style, wanted=story.get("panel_model"),
                  locked=look.get("engine") if look.get("locked") else None)


def _version_file(folder: Path, n: int, i: int, seed: int, kind: str = "panel") -> Path:
    d = folder / "panels" / f"chapter-{n:04d}"
    d.mkdir(parents=True, exist_ok=True)
    return d / f"p{i + 1:03d}-{kind}-s{seed}-{time.time_ns()}.png"


def _keep(ctx, got: list[str], target: Path) -> Path:
    """Move ComfyUI's result to its own version file (never over an earlier one)."""
    import shutil
    shutil.move(str(got[0]), str(target))
    for extra in got[1:]:
        Path(extra).unlink(missing_ok=True)
    return target


def seeds_for(panel: dict) -> tuple:
    """Two versions for a new panel (41, 42); a panel drawn before gets one more, with the next free seed (43 up)."""
    used = [v.get("seed") for v in panel.get("versions") or [] if isinstance(v.get("seed"), int)]
    return SEEDS if not used else (max(max(used) + 1, FIRST_REDRAW),)


def draw_chain(ctx, store, folder: Path, n: int, todo: list[int], style: str, checks=None, change: str = "",
               auto: bool = False) -> dict:
    """Anima layouts for every panel and seed, then Nova repaints; checks; redraws for panels with no good version."""
    from .. import prompts
    from ..blocks import SHAPES, run_comfy
    from ..checks import Request
    from ..checks.redraw import summary
    from ..graphs import anima_layout, nova_repaint
    from .blocks import SHAPE_OF, _panel_subject
    from .panels import cast_for, panel_prompt
    from . import scale
    from .tags import anima_negative, anima_sentences, panel_tags, style_weight, any_child
    from .reader import read_look, read_panel
    sb = store.storyboard(n)
    story = store.story()
    look = story.get("look") or {}
    refs = [p for p in look.get("style_refs", []) if Path(p).is_file()][:4]
    style_tags = look.get("style_tags", "")
    plans = {}
    for i in todo:
        panel = sb["panels"][i]
        read_panel(ctx, panel)   # Gemma reads the panel and each card's words once (no word lists)
        cards = cards_for(store, panel)
        changed = False
        for c in cards:
            before = (c.get("read") or {}).get("key")
            read_look(ctx, c)
            changed |= (c.get("read") or {}).get("key") != before
        if changed:   # the readings are kept on the cards
            by_name = {c["name"]: c for c in cards}
            store.save_cast([{**x, "read": by_name[x["name"]]["read"]} if x.get("name") in by_name else x for x in store.cast()])
        cast = cast_for(store.cast(), panel)
        sentences = anima_sentences(panel_prompt(prompts.style_words(style), panel, cast, change), cards, panel)
        if any_child(cards) and sexual_scene(ctx, sentences):   # the one content rule kept (23 Nov 2026)
            raise PlainError(f"Panel {i + 1} has a character under 18 in a scene with sexual content. Vyru doesn't draw "
                             "that. Change the scene's words or who is in it.", "child_rule")
        pos, neg = panel_tags(panel, cards, style_tags)
        w, h = SHAPES[SHAPE_OF.get(panel.get("shape"), "square")]
        kind = special_kind(panel, cards)
        scaled = None
        if not kind and scale.wants_scale(panel):   # true-scale layout when the place's sizes are confirmed
            place = scale.place_for(story, panel)
            if place:
                scaled = scale.frame(place, scale.people_for(panel, cards, place), panel.get("shot", "wide"), (w, h))
        # characters with a sheet are checked against it, and a lone one with a taught face is drawn with it
        # (26 Nov 2026: panels were drawn from words only and never compared with the sheets)
        linked = linked_characters(ctx.app, cards)
        face = None if kind else taught_face(panel, linked)
        if face and face["trigger"]:
            pos = f"{face['trigger']}, {pos}"
        wanted = list(checks) if isinstance(checks, list) else ["blur", "stray_text", "count", "prompt_match"]
        if linked and not isinstance(checks, list):
            wanted.append("character_match")
        plans[i] = {"sentences": sentences, "tags": pos, "negative": neg, "size": (w, h), "cards": cards,
                    "kind": kind, "panel": panel, "scale": scaled, "face": face,
                    "style": style_weight(cards, float(look.get("style", 1.0))), "hires": hires_for(panel),
                    # a crowd isn't counted (a card test: "15 people found, 2 asked for" on a busy quay)
                    "request": Request(subject=_panel_subject(panel, [c[0] for c in cast]), style=style,
                                       people=None if (panel.get("read") or {}).get("crowd") else (len(cast) or None),
                                       kind="panel",
                                       characters=[{"name": c["name"], "references": c["references"]} for c in linked],
                                       checks=wanted)}
        if face:
            ctx.app.log.write("taught_face", n=n, panel=i + 1)
    made = {i: [] for i in todo}
    planned = {i: seeds_for(sb["panels"][i]) for i in todo}

    work = folder / "panels" / f"chapter-{n:04d}" / "work"

    def layout(i, seed, fixes=()):
        p = plans[i]
        if p["scale"]:   # the true-scale sketch, then Anima over it at 0.8
            work.mkdir(parents=True, exist_ok=True)
            sketch, pose = work / f"p{i + 1:03d}-sketch.png", work / f"p{i + 1:03d}-pose.png"
            p["scale"]["sketch"].save(sketch)
            p["scale"]["pose"].save(pose)
            p["pose_file"] = str(pose)
            got, recipe = run_comfy(ctx, anima_layout(from_sketch=True, denoise=0.8), prompt=" ".join([p["sentences"], *fixes]),
                                    negative=anima_negative(p["cards"]), seed=seed, images=[str(sketch)])
        else:
            got, recipe = run_comfy(ctx, anima_layout(), prompt=" ".join([p["sentences"], *fixes]), negative=anima_negative(p["cards"]),
                                    seed=seed, width=p["size"][0], height=p["size"][1])
        return _keep(ctx, got, _version_file(folder, n, i, seed, "layout"))

    def repaint(i, seed, layout_file, extra_negative=()):
        p = plans[i]
        if p["kind"]:
            return special(i, seed, extra_negative)
        face = {"lora": p["face"]["lora"]} if p.get("face") else {}
        if p["scale"]:   # the pose map holds everyone where the layout put them (OpenPose 0.7, ending at 0.6)
            small = p["scale"]["small_figures"]
            g = nova_repaint(style_refs=len(refs), style=p["style"], pose=True, pose_strength=0.7, pose_end=0.6,
                             denoise=0.55 if small else (0.8 if face else 0.6), hires=1.5 if small else p["hires"], **face)
            images = [str(layout_file), p["pose_file"]] + refs
        else:   # a taught face repaints at 0.8 (your earlier pipeline's setting with a face LoRA)
            g = nova_repaint(style_refs=len(refs), style=p["style"], hires=p["hires"], denoise=0.8 if face else 0.6, **face)
            images = [str(layout_file)] + refs
        got, recipe = run_comfy(ctx, g, prompt=p["tags"], negative=", ".join([p["negative"], *extra_negative]),
                                seed=seed, images=images)
        if p["scale"]:
            recipe["true_scale"] = {"camera": p["scale"]["camera"], "problems": p["scale"]["problems"]}
        if len(p["cards"]) == 2:   # two people: each side again with only their own words (your earlier pipeline)
            got, sides = repaint_sides(ctx, got, p, refs, seed, work, extra_negative)
            if sides:
                recipe["sides"] = sides
        return _keep(ctx, got, _version_file(folder, n, i, seed)), recipe

    def scale_check(i, file, report):
        """The people found in the drawing against the layout's boxes; a miss fails the panel (drawn again)."""
        p = plans[i]
        if not p["scale"] or not p["scale"]["boxes"]:
            return report
        from ..checks import measures as m
        scale.overlay(file, p["scale"]["boxes"], work / f"{Path(file).stem}-overlay.jpg")
        try:
            img = m.load_rgb(file)
            sx = img.size[0] / p["size"][0]
            found = [tuple(v / sx for v in f["box"]) for f in m.people_drawn(img, ctx.app.check_models, 0.3)]
        except Exception:   # without the detector the layout check is skipped, never guessed
            return report
        missed = scale.misses(found, p["scale"]["boxes"])
        if missed:
            report = dict(report, ok=False, failed=list(report.get("failed", [])) + ["true_scale"],
                          results=list(report.get("results", [])) + [{"check": "true_scale", "ok": False, "score": len(missed),
                                                                      "why": "Not where the layout put them: " + ", ".join(missed)}])
        return report

    def special(i, seed, extra_negative=()):
        p = plans[i]
        got, recipe = draw_special(ctx, p["kind"], p["panel"], p["cards"], p["size"], seed, refs, work,
                                   style=p["style"], extra_negative=list(extra_negative), style_tags=style_tags)
        return _keep(ctx, got, _version_file(folder, n, i, seed)), recipe

    # stage 1: every layout (Anima loads once); fights, monsters and exact shapes have their own first step
    layouts = {}
    for i in todo:
        for seed in planned[i]:
            ctx.safe_point()
            layouts[(i, seed)] = layout(i, seed) if not plans[i]["kind"] else None
            ctx.progress(None)
    ctx.app.comfy.free()
    # stage 2: every repaint (Nova loads once), each checked
    try:
        for i in todo:
            for seed in planned[i]:
                ctx.safe_point()
                file, recipe = repaint(i, seed, layouts[(i, seed)])
                report = scale_check(i, file, ctx.app.check(str(file), plans[i]["request"]))
                made[i].append(_add_version(ctx, store, folder, n, i, file, seed, recipe, report, change,
                                            layouts[(i, seed)], plans[i], auto))
        # stage 3: panels with no good version are drawn again (seeds 43 and up), layout then repaint
        from ..checks.run import fixes_for
        tries = int(ctx.app.settings.get("max_redraws") or 2)
        for i in todo:
            seed = max(planned[i][-1] + 1, FIRST_REDRAW)
            start = seed
            while not any(v["ok"] for v in made[i]) and seed < start + tries:
                ctx.safe_point()
                last = made[i][-1]
                fixes = fixes_for(last["report"], plans[i]["request"], None)
                lay = layout(i, seed, fixes["prompt"]) if not plans[i]["kind"] else None
                file, recipe = repaint(i, seed, lay, fixes["negative"])
                report = scale_check(i, file, ctx.app.check(str(file), plans[i]["request"]))
                made[i].append(_add_version(ctx, store, folder, n, i, file, seed, recipe, report, change, lay, plans[i],
                                            auto))
                seed += 1
    finally:
        ctx.app.check_models.release()
    review = [i for i in todo if not any(v["ok"] for v in made[i])]
    write_picks(store, folder, n)
    return {"panels": len(todo), "versions": sum(len(v) for v in made.values()), "review": review,
            "summary": {i: [v["ok"] for v in made[i]] for i in todo}}


def _add_version(ctx, store, folder, n, i, file: Path, seed, recipe, report, change, layout_file, plan,
                 auto: bool = False) -> dict:
    from ..checks.redraw import summary
    summ = summary(report)
    recipe = {**recipe, "panel": {"chapter": n, "index": i}, "model": "anima_nova", "prompt": plan["tags"],
              "layout_prompt": plan["sentences"], "negative": plan["negative"], "style_weight": plan["style"],
              "hires": plan["hires"], "seed": seed,
              # the chain's start, so it can be read end to end: what the panel plan said and Gemma's reading of it
              "source": {k: plan["panel"].get(k) for k in ("shot", "characters", "action", "setting", "lighting",
                                                           "placement", "dialogue") if plan["panel"].get(k)},
              "read": {k: v for k, v in (plan["panel"].get("read") or {}).items() if k != "key"},
              **({"face": plan["face"]["lora"]} if plan.get("face") else {})}
    tags = ["panel", f"chapter-{n}"] + (["review"] if summ and not summ["ok"] else [])
    iid = ctx.app.library.add("result", f"Chapter {n} panel {i + 1} (seed {seed})", recipe=recipe,
                              files={"image": [str(file)]}, tags=tags, data={"checks": summ} if summ else None)
    if ctx.job.get("project_id"):
        ctx.app.library.use(iid, ctx.job["project_id"])
    version = {"file": str(file.relative_to(folder)),
               "layout": str(Path(layout_file).relative_to(folder)) if layout_file else None, "kind": plan.get("kind"),
               "seed": seed, "note": change, "checks": summ, "story": None, "item": iid, "made": time.time(),
               "model": "anima_nova", "auto": auto}
    passed = bool(summ is None or summ["ok"])

    def fn(sb):
        pn = sb["panels"][i]
        before = len(pn.get("versions") or [])
        pn.setdefault("versions", []).append(version)
        if pn.get("picked"):
            return sb   # your pick stands
        ok = [k for k, v in enumerate(pn["versions"]) if (v.get("checks") or {}).get("ok", True)]
        if before and passed and (change or auto):   # a redraw with a fix replaces the shown version
            pn["chosen"] = len(pn["versions"]) - 1
        elif not before or not ok or pn.get("chosen", 0) not in ok:   # the first version that passed is shown
            pn["chosen"] = ok[0] if ok else 0
        return sb
    store.update_storyboard(n, fn)
    return {"ok": bool(summ is None or summ["ok"]), "report": report, "file": str(file)}


# ------------------------------------------------------------------ two people in one panel

def garments(card: dict) -> list[str]:
    """A card's clothes and things worn, as plain words ("navy wool cap"), from Gemma's reading of its words."""
    out = []
    for o in (card.get("read") or {}).get("outfit") or []:
        if isinstance(o, dict) and o.get("garment"):
            out.append(" ".join(f"{o.get('colour') or ''} {o['garment']}".split()).lower())
    return out


def sides_for(boxes: list[tuple], panel: dict, cards: list[dict]) -> list[tuple[dict, tuple]]:
    """Which found person is which card: by where the panel plan puts them (left/right), else in the order named."""
    boxes = sorted(boxes, key=lambda b: (b[0] + b[2]) / 2)
    placement = panel.get("placement") or {}
    pos = [(placement.get(c.get("name"), {}) or {}).get("position") for c in cards]
    if pos == ["right", "left"] or (pos[0] == "right" and pos[1] != "right") or (pos[1] == "left" and pos[0] != "left"):
        cards = list(reversed(cards))
    return list(zip(cards, boxes))


def repaint_sides(ctx, got: list[str], p: dict, refs: list, seed, work: Path, extra_negative=()) -> tuple[list[str], list]:
    """Tags can't say whose cap is whose, so one person's things land on the other (the card test of 26 Nov 2026: the
    sailor's navy cap on Mira, again after a redraw). Each person found in the picture is repainted on their own
    (mask, denoise 0.55) with only their own words, the other's clothes in the negative. Skipped when two people
    aren't found."""
    from PIL import Image
    from ..blocks import run_comfy
    from ..checks import measures as m
    from ..graphs import nova_repaint
    from . import poses
    try:
        with Image.open(got[0]) as im:
            img = im.convert("RGB")
        found = [tuple(b["box"]) for b in m.people_drawn(img, ctx.app.check_models, 0.35)]
    except Exception as e:  # noqa: BLE001 - without the person finder the panel stays as drawn
        ctx.app.log.write("sides_skipped", why=type(e).__name__)
        return got, []
    if len(found) != 2:
        ctx.app.log.write("sides_skipped", why=f"{len(found)} people found")
        return got, []
    work.mkdir(parents=True, exist_ok=True)
    current, done = got[0], []
    pair = sides_for(found, p["panel"], p["cards"])
    for card, box in pair:
        other = next(c for c, _ in pair if c is not card)
        mine = set(garments(card))
        theirs = [g for g in garments(other) if g not in mine]
        pad = 0.06 * img.width
        box = (max(0, box[0] - pad), max(0, box[1] - pad), min(img.width, box[2] + pad), min(img.height, box[3] + pad))
        mask_file = work / f"side-{seed}-{time.time_ns()}.png"
        poses.mask_for((img.width, img.height), box).save(mask_file)
        g = nova_repaint(style_refs=len(refs), denoise=0.55, style=min(p["style"], 0.6), mask=True,
                         width=img.width, height=img.height, brightness=1.0)
        words = ", ".join(x for x in (p["tags"].split(", ")[0], _person_tags(card), (p["panel"].get("setting") or "").lower()) if x)
        neg = ", ".join(x for x in (p["negative"], *theirs, *extra_negative) if x)
        out, _ = run_comfy(ctx, g, prompt=words, negative=neg, seed=seed, width=img.width, height=img.height,
                           images=[current, str(mask_file)] + list(refs))
        if current != got[0]:
            Path(current).unlink(missing_ok=True)
        current = out[0]
        done.append({"name": card.get("name"), "box": [round(v) for v in box], "not": theirs})
    ctx.app.log.write("sides_repainted", people=len(done))
    return [current], done


# ------------------------------------------------------------------ special panels (your earlier pipeline)

def _person_tags(card: dict) -> str:
    from .tags import character_tags, count_tags
    t, _ = character_tags(card)
    return ", ".join([count_tags([card])] + t)


def draw_special(ctx, kind: str, panel: dict, cards: list[dict], size, seed, refs, work: Path, style: float = 1.0,
                 extra_negative=(), style_tags: str = ""):
    """fight: two stick figures (ControlNet 0.9, ending at 0.8) drawn by Nova, then each side repainted on its own
    (mask, denoise 0.9, series style 0.4) with only that person's words. monster: Nova from words alone, no series
    style, body plan in the tags and the negative, hires 1.75x at 0.5. shapes: a flat sketch of the exact shapes,
    Nova over it (0.5 for small things, 0.65 for weapons and places), hires 1.5x at 0.4."""
    from ..blocks import run_comfy
    from ..graphs import NOVA_NEGATIVE, nova_repaint
    from . import poses
    from .tags import panel_tags
    work.mkdir(parents=True, exist_ok=True)
    w, h = size
    pos, neg = panel_tags(panel, cards, style_tags)
    neg = ", ".join([neg, *extra_negative])
    tag = f"{seed}-{time.time_ns()}"
    if kind == "fight":
        action = panel.get("action") or ""
        said = [p for p in (panel.get("read") or {}).get("poses") or [] if p in poses.POSES]
        first = said[0] if said else "punch"
        second = said[1] if len(said) > 1 else ("block" if first in ("punch", "kick", "swing") else "stand")
        placement = panel.get("placement") or {}
        left_first = (placement.get(cards[0].get("name"), {}) or {}).get("position") != "right"
        pose_img, boxes = poses.fight((w, h), first if left_first else second, second if left_first else first)
        pose_file = work / f"pose-{tag}.png"
        pose_img.save(pose_file)
        got, recipe = run_comfy(ctx, nova_repaint(style_refs=len(refs), from_image=False, width=w, height=h, pose=True,
                                                  style=style, brightness=1.0),
                                prompt=pos, negative=neg, seed=seed, width=w, height=h, images=[str(pose_file)] + list(refs))
        current = got[0]
        order = cards if left_first else list(reversed(cards))
        for card, box in zip(order, boxes):   # each side repainted with only that person's words
            mask_file = work / f"mask-{tag}-{len(card.get('name', ''))}.png"
            poses.mask_for((w, h), box).save(mask_file)
            g = nova_repaint(style_refs=len(refs), denoise=0.9, style=min(style, 0.4), mask=True, pose=True,
                             brightness=1.0 if card is not order[-1] else 1.08)
            got, recipe = run_comfy(ctx, g, prompt=", ".join([_person_tags(card), pos.split(", ")[0]]), negative=neg,
                                    seed=seed, images=[current, str(mask_file), str(pose_file)] + list(refs))
            Path(current).unlink(missing_ok=True)
            current = got[0]
        recipe["special"] = {"kind": "fight", "poses": [first, second]}
        return [current], recipe
    if kind == "monster":
        body = ", ".join(c.get("body", "") for c in cards if c.get("body"))
        g = nova_repaint(style_refs=0, from_image=False, width=w, height=h, hires=1.75, hires_denoise=0.5)
        got, recipe = run_comfy(ctx, g, prompt=", ".join(x for x in (pos, body, "monster, creature, full body") if x),
                                negative=", ".join([neg, "humanoid, human face"]), seed=seed, width=w, height=h)
        recipe["special"] = {"kind": "monster"}
        return got, recipe
    if kind == "shapes":
        sketch = work / f"sketch-{tag}.png"
        shapes_sketch((w, h), panel.get("shapes") or []).save(sketch)
        big = any(s.get("kind") in ("weapon", "place") for s in panel.get("shapes") or [])
        g = nova_repaint(style_refs=len(refs) if big else 0, denoise=0.65 if big else 0.5, style=0.6 if big else 0.0,
                         hires=1.5, hires_denoise=0.4)
        got, recipe = run_comfy(ctx, g, prompt=pos, negative=neg, seed=seed, images=[str(sketch)] + (list(refs) if big else []))
        recipe["special"] = {"kind": "shapes"}
        return got, recipe
    raise ValueError(kind)


def shapes_sketch(size, shapes: list[dict]) -> Image.Image:
    """Flat colour shapes (boxes as shares of the panel): rect, circle, triangle, arrow or polygon points."""
    w, h = size
    img = Image.new("RGB", size, (200, 200, 205))
    d = ImageDraw.Draw(img)
    for sh in shapes:
        x0, y0, x1, y1 = (float(v) for v in sh.get("box", (0.4, 0.4, 0.6, 0.6)))
        box = (x0 * w, y0 * h, x1 * w, y1 * h)
        colour = sh.get("color") or "#7a6a5a"
        kind = sh.get("shape", "rect")
        if kind == "circle":
            d.ellipse(box, fill=colour)
        elif kind == "triangle":
            d.polygon([((box[0] + box[2]) / 2, box[1]), (box[2], box[3]), (box[0], box[3])], fill=colour)
        elif kind == "arrow":
            mid = (box[1] + box[3]) / 2
            t = (box[3] - box[1]) * 0.12
            d.rectangle((box[0], mid - t, box[2] - (box[3] - box[1]) * 0.4, mid + t), fill=colour)
            d.polygon([(box[2] - (box[3] - box[1]) * 0.45, box[1]), (box[2], mid), (box[2] - (box[3] - box[1]) * 0.45, box[3])],
                      fill=colour)
        elif kind == "polygon" and sh.get("points"):
            d.polygon([(px * w, py * h) for px, py in sh["points"]], fill=colour)
        else:
            d.rectangle(box, fill=colour)
    return img


# ------------------------------------------------------------------ picks, contact sheets, reader page

def pick(store, folder: Path, n: int, i: int, version: int) -> None:
    """Your pick for a panel (kept in the storyboard and in the picks file)."""
    def fn(sb):
        pn = sb["panels"][i]
        if not 0 <= version < len(pn.get("versions", [])):
            raise IndexError(f"Panel {i + 1} has no version {version + 1}.")
        pn["chosen"], pn["picked"] = version, True
        return sb
    store.update_storyboard(n, fn)
    write_picks(store, folder, n)


def write_picks(store, folder: Path, n: int) -> Path:
    sb = store.storyboard(n)
    rows = []
    for k, pn in enumerate(sb.get("panels", [])):
        vs = pn.get("versions") or []
        if vs:
            v = vs[pn.get("chosen", 0)]
            rows.append({"panel": k + 1, "id": pn.get("id"), "version": pn.get("chosen", 0) + 1, "seed": v.get("seed"),
                         "file": v["file"], "picked_by_you": bool(pn.get("picked")), "versions": len(vs)})
    out = folder / "panels" / f"chapter-{n:04d}" / "picks.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps({"chapter": n, "picks": rows}, indent=1), encoding="utf-8")
    return out


def _font(size: int):
    for name in ("DejaVuSans-Bold.ttf", "arialbd.ttf", "Arial Bold.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default()


def contact_sheets(store, folder: Path, n: int, per_sheet: int = 8, thumb: int = 300) -> list[Path]:
    """Every version of every panel in reading order, one row per panel, your pick framed in green."""
    sb = store.storyboard(n)
    panels = [(k, pn) for k, pn in enumerate(sb.get("panels", [])) if pn.get("versions")]
    out_dir = folder / "panels" / f"chapter-{n:04d}" / "sheets"
    out_dir.mkdir(parents=True, exist_ok=True)
    for old in out_dir.glob("sheet-*.jpg"):
        old.unlink()
    files, f = [], _font(18)
    for s in range(0, len(panels), per_sheet):
        chunk = panels[s:s + per_sheet]
        cols = max(len(pn["versions"]) for _, pn in chunk)
        sheet = Image.new("RGB", (60 + cols * (thumb + 12), len(chunk) * (thumb + 40) + 10), (245, 245, 245))
        d = ImageDraw.Draw(sheet)
        for r, (k, pn) in enumerate(chunk):
            y = 10 + r * (thumb + 40)
            d.text((8, y + thumb // 2), f"{k + 1}", fill=(20, 20, 20), font=f)
            for c, v in enumerate(pn["versions"]):
                x = 60 + c * (thumb + 12)
                try:
                    with Image.open(folder / v["file"]) as im:
                        im.thumbnail((thumb, thumb))
                        sheet.paste(im, (x + (thumb - im.width) // 2, y + (thumb - im.height) // 2))
                except OSError:
                    d.rectangle((x, y, x + thumb, y + thumb), outline=(180, 0, 0))
                ok = (v.get("checks") or {}).get("ok", True)
                label = f"v{c + 1} · seed {v.get('seed')}" + ("" if ok else " · check failed")
                d.text((x, y + thumb + 6), label, fill=(20, 20, 20) if ok else (170, 0, 0), font=f)
                if c == pn.get("chosen", 0):
                    d.rectangle((x - 4, y - 4, x + thumb + 4, y + thumb + 4), outline=(0, 150, 60), width=5)
        path = out_dir / f"sheet-{s // per_sheet + 1:02d}.jpg"
        sheet.save(path, quality=85)
        files.append(path)
    return files


def reader_page(out_folder: Path, n: int, strip_files: list[Path]) -> Path:
    """A page that shows the chapter's lettered parts at phone width (390 px), to read as a reader would."""
    out = Path(out_folder) / "reader.html"
    out.parent.mkdir(parents=True, exist_ok=True)
    imgs = "\n".join(f'<img src="{html.escape(Path(p).relative_to(out.parent).as_posix())}" alt="part {k + 1}">'
                     for k, p in enumerate(strip_files))
    out.write_text(f"""<!DOCTYPE html><html><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>Chapter {n}</title>
<style>body{{margin:0;background:#222}}main{{max-width:{PHONE_WIDTH}px;margin:0 auto;background:#fff}}
img{{display:block;width:100%;height:auto}}</style></head><body><main>
{imgs}
</main></body></html>""", encoding="utf-8")
    return out


SEXUAL_SYSTEM = ("Answer with JSON only: {\"sexual\": true or false}. Is anything in this picture description sexual "
                 "(sexual acts, sexual touching, nudity shown in a sexual way, sexual poses)?")


def sexual_scene(ctx, text: str) -> bool:
    """Gemma reads the panel's own words (no word list)."""
    from .writer import Gemma
    try:
        data = Gemma(ctx).json([{"role": "system", "content": SEXUAL_SYSTEM}, {"role": "user", "content": text[:4000]}],
                               {"type": "object", "properties": {"sexual": {"type": "boolean"}}}, temperature=0.0)
    except PlainError:
        return False
    return bool(data.get("sexual"))
