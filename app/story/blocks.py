"""The writing and comics blocks: write chapters, help with a scene, import a novel, build the story
memory, storyboard a chapter, draw its panels, Gemma's story check, and lettered webtoon slices.

Every block works on the job's project (the one open in the Project screen). Story text and memory stay
in the project's story folder; the technical log gets counts only.
"""
from __future__ import annotations

import base64
import io
import time
from pathlib import Path

from ..blocks import SHAPES, load_workflow, register, run_comfy
from ..engine.watchdog import PlainError
from .store import StoryStore, parse_range

SHAPE_OF = {"tall": "portrait", "wide": "landscape", "square": "square"}


def project_folder(ctx, params: dict) -> Path:
    pid = ctx.job.get("project_id") or params.get("project")
    row = ctx.app.db.one("SELECT folder FROM projects WHERE id=?", (pid,)) if pid else None
    if not row:
        raise PlainError("Open or make a project first (Project screen), then try again.", "no_project")
    return ctx.app.paths.projects / row["folder"]


def story_for(ctx, params: dict) -> StoryStore:
    return StoryStore(project_folder(ctx, params) / "story")


def progress_for(ctx):
    def progress(stage, detail="", fraction=None):
        if detail and hasattr(ctx, "say"):   # the live line under the chapter: "Chapter 3 · scene 2 of 4"
            ctx.say(f"{stage} · {detail}")
        ctx.progress(fraction)
    return progress


def writer_for(ctx, store):
    from .. import prompts
    from .writer import Gemma, Writer
    style = store.story().get("style") or ""
    return Writer(store, Gemma(ctx), ctx.app.log, progress_for(ctx), prompts.style_words(style))


def _chapter(params: dict, store=None) -> int:
    if str(params.get("chapter") or "").strip().lower() in ("latest", "last") and store is not None:
        numbers = store.chapter_numbers()
        if numbers:
            return numbers[-1]
    try:
        return int(str(params.get("chapter")).strip().split()[-1])
    except (TypeError, ValueError, IndexError):
        raise PlainError("Which chapter? Give its number.", "no_chapter") from None


# ---------------------------------------------------------------- writing

@register("writing.write", "Write chapters", "Writing", "heavy", "gemma",
          "Gemma writes the next chapters scene by scene, within your words-per-chapter range, then updates the "
          "story memory and checks that update against the chapter before keeping it.",
          accepts=("text",), produces=("text",))
def _write(ctx, params):
    store = story_for(ctx, params)
    if params.get("words"):
        store.update_story({"lengths": {"chapter_words": params["words"]}})  # applies until you change it
    count = max(1, min(int(params.get("count") or 1), 100))
    done = writer_for(ctx, store).write_chapters(count, str(params.get("note") or ""), safe_point=ctx.safe_point)
    ctx.progress(1.0)
    return {"chapters": done, "words": [store.status(n)["words"] for n in done]}


@register("writing.outline", "Plan the next chapters", "Writing", "light", "gemma",
          "Gemma plans the next chapters after the last planned one, one line each, and keeps them for you to check "
          "(keep, change a line, or plan them again) before any of them is written.",
          accepts=("text",), produces=("text",))
def _outline(ctx, params):
    store = story_for(ctx, params)
    w = writer_for(ctx, store)
    n = w.next_chapter()
    beats = store.memory()["outline"].get("beats", {})
    while str(n) in beats:
        n += 1
    count = max(1, min(int(params.get("count") or 10), 20))
    w.ensure_outline(n, n + count - 1, str(params.get("note") or ""))
    planned = sorted(int(k) for k in store.memory()["outline"]["beats"] if n <= int(k) < n + count)

    def fn(m):
        m["outline"]["to_check"] = planned
        return m
    store.update_memory(fn)
    ctx.progress(1.0)
    return {"planned": planned}


@register("writing.scene", "Help with a scene", "Writing", "light", "gemma",
          "Gemma drafts one scene you describe, true to the story memory. It's saved as a draft and doesn't change "
          "the story or its memory.", accepts=("text",), produces=("text",))
def _scene(ctx, params):
    store = story_for(ctx, params)
    instruction = str(params.get("scene") or params.get("instruction") or "").strip()
    if not instruction:
        raise PlainError("Say what the scene should be about.", "no_scene")
    n_words = parse_range(params.get("words") or 800, [800, 800])
    text = writer_for(ctx, store).help_scene(instruction, round(sum(n_words) / 2))
    name = time.strftime("draft-%Y%m%d-%H%M%S.md")
    store.write_text(f"drafts/{name}", text + "\n")
    ctx.progress(1.0)
    return {"draft": name, "words": len(text.split())}


@register("writing.import_novel", "Import a novel", "Writing", "light", None,
          "Splits your Word, text or PDF novel into chapters at its chapter headings and adds them to the project.",
          accepts=("file",), produces=("text",))
def _import(ctx, params):
    from .importer import ImportProblem, import_into
    store = story_for(ctx, params)
    path = Path(str(params.get("file") or ""))
    if not path.is_file() or not ctx.app.paths.inside(path):
        raise PlainError("The novel file wasn't found. Pick it again in the Project screen.", "no_file")
    lo, hi = store.lengths()["chapter_words"]
    try:
        numbers = import_into(store, path, fallback_words=round((lo + hi) / 2))
    except ImportProblem as e:
        raise PlainError(str(e), "import_problem") from None
    ctx.app.log.write("novel_imported", chapters=len(numbers))
    ctx.progress(1.0)
    return {"chapters": numbers, "count": len(numbers)}


@register("gemma.story_memory", "Story memory", "Writing", "heavy", "gemma",
          "Builds the story memory chapter by chapter (summaries, characters, open threads), each update checked "
          "against its chapter. Characters it finds in an imported novel wait for you to confirm.",
          accepts=("text",), produces=("memory",))
def _story_memory(ctx, params):
    from . import prompts as P
    store = story_for(ctx, params)
    writer = writer_for(ctx, store)
    todo = [n for n in store.chapter_numbers() if not (store.chapter(n) or {}).get("memory_done")]
    if params.get("from") or params.get("to"):   # one chunk of a long book (Read in chunks)
        a, b = int(params.get("from") or 1), int(params.get("to") or 10 ** 9)
        todo = [n for n in todo if a <= n <= b]
    if not store.path("snapshots", f"after_{max(min(todo) - 1, 0) if todo else 0:04d}.json").exists():
        store.snapshot(max(min(todo) - 1, 0) if todo else 0)
    check = params.get("check", True) is not False
    for i, n in enumerate(todo):
        ctx.safe_point()
        origin = "import" if (store.chapter(n) or {}).get("source") == "imported" else "story"
        writer.update_memory(n, check=check, origin=origin)
        store.snapshot(n)
        ctx.progress((i + 1) / (len(todo) + 1))
    s = store.story()
    if todo and not s.get("premise", "").strip():  # an imported novel: its premise comes from what's been read
        mem = store.memory()
        sums = [(int(k), v) for k, v in sorted(mem["summaries"].items(), key=lambda kv: int(kv[0]))][:12]
        data = writer.gemma.json(P.arc_messages(sums[0][0], sums[-1][0], sums), P.ARC_SCHEMA, 0.3, 1200)
        store.update_story({"premise": "The story so far: " + (data.get("summary") or "").strip()})
    if todo:
        writer.ensure_guide()
    ctx.progress(1.0)
    waiting = [c["name"] for c in store.cast() if not c.get("confirmed", True)]
    return {"chapters": todo, "characters_to_confirm": len(waiting)}


# ---------------------------------------------------------------- comics

@register("writing.storyboard", "Storyboard", "Writing", "light", "gemma",
          "Breaks a chapter into panels with shot, place, light, who stands where, action and dialogue, within "
          "your panels-per-chapter range; long chapters part by part.", accepts=("text",), produces=("shots",))
def _storyboard(ctx, params):
    from .storyboard import add_missing_characters, make_storyboard
    store = story_for(ctx, params)
    n = _chapter(params, store)
    if params.get("panels"):
        store.update_story({"lengths": {"panels": params["panels"]}})  # applies until you change it
    if params.get("style"):
        store.update_story({"style": params["style"]})
    sb = store.storyboard(n)
    if not sb or params.get("redo"):
        writer = writer_for(ctx, store)
        sb = make_storyboard(store, writer.gemma, n, store.lengths()["panels"], progress_for(ctx), ctx.app.log)
        from .reader import named_people
        add_missing_characters(store, n, people=lambda names: named_people(ctx, names))
        writer.ensure_cards()
    ctx.progress(1.0)
    return {"chapter": n, "panels": len(sb["panels"])}


def _panel_subject(panel: dict, cast_names: list[str]) -> str:
    """What prompt match compares with: the panel's first sentence of action, without camera words, and
    with names replaced (the model doesn't know your characters' names)."""
    import re
    action = re.split(r"(?<=[.!?])\s", (panel.get("action") or "").strip(), maxsplit=1)[0]
    action = re.sub(r"(?i)^an?\s+(?:extreme\s+)?(?:wide|close-up|medium|full[- ]body|establishing|low[- ]angle|"
                    r"high[- ]angle|over-the-shoulder|bird'?s-eye)(?:\s+(?:establishing|angle))?\s+shot\s+(?:of|on)\s+",
                    "", action)
    action = re.sub(r"(?i)^close-up on\s+", "", action)
    names = set(cast_names) | {n.split()[0] for n in cast_names if len(n.split()[0]) >= 3}
    for name in sorted(names, key=len, reverse=True):
        action = re.sub(r"\b" + re.escape(name) + r"(?:'s|’s)\b", "a person's", action)
        action = re.sub(r"\b" + re.escape(name) + r"\b", "a person", action)
    return action.strip()


def draw_panel(ctx, store: StoryStore, folder: Path, n: int, i: int, style: str, checks, change: str = "",
               auto: bool = False) -> dict:
    """Draw (and check, and redraw) one panel; the kept picture becomes the panel's chosen version. With the
    Anima + Nova chain, one more version is drawn by the panel engine."""
    from .engine import draw_chain, engine_for
    if engine_for(ctx.app, store.story(), style).get("id") == "anima_nova":
        got = draw_chain(ctx, store, folder, n, [i], style, checks, change, auto=auto)
        pn = store.storyboard(n)["panels"][i]
        v = pn["versions"][pn.get("chosen", 0)]
        return {"file": str(folder / v["file"]), "item": v["item"], "ok": i not in got["review"]}
    return _draw_panel_moss(ctx, store, folder, n, i, style, checks, change, auto)


def _draw_panel_moss(ctx, store: StoryStore, folder: Path, n: int, i: int, style: str, checks, change: str = "",
                     auto: bool = False) -> dict:
    from .. import prompts
    from ..checks import Request
    from ..checks.redraw import draw_checked, summary
    from .panels import cast_for, panel_negative, panel_prompt
    from .reader import read_panel
    sb = store.storyboard(n)
    panel = sb["panels"][i]
    story = store.story()
    cast = cast_for(store.cast(), panel)
    text = panel_prompt(prompts.style_words(style), panel, cast, change)
    neg = panel_negative(story.get("negative") or "", cast)
    w, h = SHAPES[SHAPE_OF.get(panel.get("shape"), "square")]
    close = "close" in (panel.get("shot") or "")
    generic = bool(read_panel(ctx, panel).get("crowd")) or any(name == "Unnamed person" for name, *_ in cast)
    people = None if (generic or close) else len(cast)
    wanted = list(checks) if isinstance(checks, list) else None
    if close:   # a face or a hand close up says little to the prompt model; Gemma's story check judges it
        from ..checks import CHECK_ORDER
        wanted = [c for c in (wanted if wanted is not None else CHECK_ORDER) if c not in ("prompt_match", "layout_kept", "seam", "repeats", "object_face")]
    request = Request(subject=_panel_subject(panel, [c[0] for c in cast]), style=style, people=people,
                      checks=wanted, kind="panel")
    graph, workflow = load_workflow(ctx, "moss_txt2img"), "moss_txt2img"
    # cast members linked to a library character are drawn from their reference sheets
    from .. import characters as ch
    from .panels import find_character
    linked = []
    for name in panel.get("characters", []):
        c = find_character(store.cast(), name)
        if c and c.get("library_id"):
            linked.append({"id": c["library_id"]})
    chars = ch.resolve_characters(ctx.app, linked)
    kit = ch.resolve_style_kit(ctx.app, story.get("style_kit"))
    refs, ref_words = ch.reference_plan(chars, kit) if (chars or kit) else ([], "")
    if refs:
        from ..graphs import MOSS_EDIT_NEGATIVE, moss_edit
        graph, workflow = moss_edit(len(refs), size_from_image=False), "moss_reference"
        text = text + " " + ref_words
        neg = ", ".join([MOSS_EDIT_NEGATIVE, neg])
        request.characters = ch.check_characters(chars)

    def draw(fixes, seed):
        t = text + ("" if not fixes["prompt"] else " " + " ".join(fixes["prompt"]))
        ng = ", ".join([neg] + fixes["negative"])
        got, recipe = run_comfy(ctx, graph, prompt=t, negative=ng, seed=seed, width=w, height=h, images=refs or None)
        recipe.update({"workflow": workflow, "style": style, **({"references": refs} if refs else {})})
        return got, recipe
    if checks == []:
        (files, recipe), report = draw({"prompt": [], "negative": []}, None), None
    else:
        files, recipe, report = draw_checked(ctx, draw, request)
    picture = files[0]
    summ = summary(report)
    recipe["panel"] = {"chapter": n, "index": i}
    tags = ["panel", f"chapter-{n}"] + ([style] if style else []) + (["review"] if summ and not summ["ok"] else [])
    iid = ctx.app.library.add("result", f"Chapter {n} panel {i + 1}", recipe=recipe, files={"image": [picture]},
                              tags=tags, data={"checks": summ} if summ else None)
    if ctx.job.get("project_id"):
        ctx.app.library.use(iid, ctx.job["project_id"])
    version = {"file": str(Path(picture).relative_to(folder)), "seed": recipe.get("seed"), "note": change,
               "auto": auto, "checks": summ, "story": None, "item": iid, "made": time.time()}

    def fn(sb):
        pn = sb["panels"][i]
        pn.setdefault("versions", []).append(version)
        pn["chosen"] = len(pn["versions"]) - 1
        return sb
    store.update_storyboard(n, fn)
    return {"file": picture, "item": iid, "ok": bool(summ is None or summ["ok"])}


@register("comic.draw_panels", "Draw the panels", "Comics", "heavy", "comfyui",
          "Draws every panel of a chapter's storyboard in the project's style, each one checked and redrawn if it "
          "fails; panels that still fail wait in the review tray.", accepts=("shots",), produces=("image",))
def _draw_panels(ctx, params):
    store = story_for(ctx, params)
    folder = project_folder(ctx, params)
    n = _chapter(params)
    sb = store.storyboard(n)
    if not sb:
        raise PlainError(f"Chapter {n} has no storyboard yet.", "no_storyboard")
    style = params.get("style") or store.story().get("style") or "manhwa"
    if params.get("style"):
        store.update_story({"style": style})
    only = params.get("only")
    todo = [i for i, p in enumerate(sb["panels"]) if (i in only if only else not p.get("versions"))]
    from .engine import draw_chain, engine_for
    engine = engine_for(ctx.app, store.story(), style)
    ctx.app.log.write("panel_model", n=n, model=engine.get("id"), why=engine.get("why"))
    if engine.get("id") == "anima_nova" and todo:
        got = draw_chain(ctx, store, folder, n, todo, style, params.get("checks"), str(params.get("change") or ""))
        ctx.app.log.write("panels_drawn", n=n, drawn=got["versions"], review=len(got["review"]))
        return {"chapter": n, "versions": got["versions"], "review_panels": [i + 1 for i in got["review"]],
                "model": engine["name"], "why": engine["why"], "files": []}
    files, review = [], []
    try:
        for k, i in enumerate(todo):
            ctx.safe_point()
            got = _draw_panel_moss(ctx, store, folder, n, i, style, params.get("checks"), str(params.get("change") or ""))
            files.append(got["file"])
            if not got["ok"]:
                review.append(got["item"])
            ctx.progress((k + 1) / len(todo))
    finally:
        ctx.app.check_models.release()
    ctx.app.log.write("panels_drawn", n=n, drawn=len(files), review=len(review))
    return {"chapter": n, "files": files, "review": review, "model": engine.get("name") or "MOSS Image",
            "why": engine.get("why", "")}


def _thumb_b64(path: Path, side: int = 1024) -> str:
    from PIL import Image
    with Image.open(path) as im:
        im = im.convert("RGB")
        im.thumbnail((side, side))
        buf = io.BytesIO()
        im.save(buf, "JPEG", quality=90)
    return base64.b64encode(buf.getvalue()).decode()


def _story_check(ctx, writer, store, folder, n, i) -> dict:
    from . import prompts as P
    from .panels import cast_for
    sb = store.storyboard(n)
    panel = sb["panels"][i]
    v = panel["versions"][panel.get("chosen", 0)]
    try:
        res = writer.gemma.json(P.check_messages(panel, cast_for(store.cast(), panel)), P.CHECK_SCHEMA, 0.1, 400,
                                images=[_thumb_b64(folder / v["file"])])
    except PlainError as e:   # an unreadable answer leaves the panel as it is
        if e.code != "bad_json":
            raise
        res = {"has_text": False, "matches": True, "problem": ""}
    facing, single, dup = bool(res.get("facing_ok", True)), bool(res.get("single_image", True)), bool(res.get("duplicate", False))
    extra = _words(res.get("extra"))[:200]
    looks_ok = bool(res.get("looks_ok", True))
    chk = {"ok": (not res.get("has_text")) and bool(res.get("matches", True)) and facing and single and not dup
           and looks_ok and not extra, "looks_ok": looks_ok, "extra": extra,
           "has_text": bool(res.get("has_text")), "matches": bool(res.get("matches", True)), "facing_ok": facing,
           "single_image": single, "duplicate": dup, "problem": _words(res.get("problem"))[:300],
           "speaker_side": res.get("speaker_side") if res.get("speaker_side") in ("left", "center", "right") else "",
           "free_corner": res.get("free_corner") if res.get("free_corner") in ("top-left", "top-right") else ""}

    def fn(sb):
        pn = sb["panels"][i]
        pn["versions"][pn.get("chosen", 0)]["story"] = chk
        pn["speaker_side"] = chk["speaker_side"]
        return sb
    store.update_storyboard(n, fn)
    return chk


def _words(v) -> str:
    """Gemma's text in a field, whatever shape it came in (a list of points, a number, nothing)."""
    if isinstance(v, str):
        return v.strip()
    if isinstance(v, (list, tuple)):
        return "; ".join(_words(x) for x in v if _words(x))
    return "" if v is None or isinstance(v, bool) else str(v).strip()


def _fix_words(chk: dict) -> str:
    chk = chk or {}
    fix = _words(chk.get("problem"))
    if _words(chk.get("extra")):   # the panel check flags anything the scene didn't ask for
        fix = (f"Leave out {_words(chk['extra']).rstrip('.')}: the scene doesn't have it. " + fix).strip()
    if chk.get("looks_ok") is False:
        fix = ("Each person must look exactly as 'Right now' says. " + fix).strip()
    if chk.get("single_image") is False:
        fix = ("One single full-frame illustration: no comic page, no panels, no split screen. " + fix).strip()
    if chk.get("duplicate"):
        fix = ("Each character appears only once in the picture. " + fix).strip()
    if chk.get("facing_ok") is False:
        fix = ("Every character must face exactly the direction the action says. " + fix).strip()
    if chk.get("has_text"):
        fix = ("Absolutely no writing, letters or speech bubbles anywhere in the image. " + fix).strip()
    return fix


@register("check.story", "Gemma's story check", "Quality", "standard", "gemma",
          "Gemma looks at each drawn panel that passed the measuring checks: writing, the right moment, who faces "
          "where, one single picture, no duplicates. Flagged panels are redrawn once with Gemma's fix; what still "
          "fails goes to the review tray.", accepts=("image",), produces=("report",))
def _check_story(ctx, params):
    store = story_for(ctx, params)
    folder = project_folder(ctx, params)
    n = _chapter(params)
    sb = store.storyboard(n)
    if not sb:
        raise PlainError(f"Chapter {n} has no storyboard yet.", "no_storyboard")
    model = ctx.app.guide_model()
    if not ctx.app.ollama.can_see(model):
        ctx.app.log.write("story_check_skipped", reason="no_vision")
        return {"chapter": n, "skipped": "The guide model can't look at pictures, so Gemma's story check was "
                                          "skipped. A local model that can see pictures can be picked in Settings."}
    writer = writer_for(ctx, store)

    def waiting(sb):
        out = []
        for i, p in enumerate(sb["panels"]):
            v = p["versions"][p.get("chosen", 0)] if p.get("versions") else None
            if v and v.get("story") is None and (v.get("checks") is None or v["checks"].get("ok", True)):
                out.append(i)
        return out
    first = waiting(sb)
    flagged = []
    for k, i in enumerate(first):
        if not _story_check(ctx, writer, store, folder, n, i)["ok"]:
            flagged.append(i)
        ctx.progress((k + 1) / (len(first) + 1) * 0.6)
    style = store.story().get("style") or "manhwa"
    redrawn = []
    try:
        for i in flagged:   # one automatic redraw with Gemma's fix
            ctx.safe_point()
            # Gemma's notes on the version that was checked (the chosen one), not the newest: a panel drawn with
            # several versions failed here on the card (26 Nov 2026, the first webtoon chapter run end to end)
            pn = store.storyboard(n)["panels"][i]
            chk = pn["versions"][pn.get("chosen", 0)].get("story") or {}
            got = draw_panel(ctx, store, folder, n, i, style, params.get("checks"), _fix_words(chk), auto=True)
            redrawn.append(i)
            if got["ok"]:
                _story_check(ctx, writer, store, folder, n, i)
    finally:
        ctx.app.check_models.release()
    review = []
    sb = store.storyboard(n)
    for i in flagged:
        v = sb["panels"][i]["versions"][sb["panels"][i].get("chosen", 0)]
        st = v.get("story") or {}
        if st.get("ok") is False or (v.get("checks") or {}).get("ok") is False:
            why = ["Gemma: " + (st.get("problem") or "the panel doesn't match the storyboard")] if st.get("ok") is False else []
            checks = dict(v.get("checks") or {"ok": False, "failed": [], "tries": 1, "results": []})
            checks["why"] = list(checks.get("why") or []) + why
            checks["ok"] = False
            review.append(ctx.app.library.to_review(str(folder / v["file"]), checks))
    ctx.app.log.write("story_checked", n=n, checked=len(first), flagged=len(flagged), review=len(review))
    ctx.progress(1.0)
    return {"chapter": n, "checked": len(first), "flagged": len(flagged), "redrawn": len(redrawn), "review": review}


def webtoon_for_chapter(ctx, params) -> dict:
    from ..exporting import save_chapter
    from .lettering import lettered_strip
    store = story_for(ctx, params)
    folder = project_folder(ctx, params)
    n = _chapter(params)
    sb = store.storyboard(n)
    if not sb:
        raise PlainError(f"Chapter {n} has no storyboard yet.", "no_storyboard")
    panels, missing = [], 0
    for p in sb["panels"]:
        if not p.get("versions"):
            missing += 1
            continue
        v = p["versions"][p.get("chosen", 0)]
        panels.append({"file": str(folder / v["file"]), "dialogue": p.get("dialogue", []),
                       "characters": p.get("characters", []), "scene_change": p.get("scene_change", False),
                       "flashback": p.get("flashback", False), "space_after": p.get("space_after"),
                       "bubble_moves": p.get("bubble_moves") or {},
                       "placement": p.get("placement", {}), "speaker_side": (v.get("story") or {}).get("speaker_side", "")})
    if not panels:
        raise PlainError(f"Chapter {n} has no drawn panels yet.", "no_panels")
    strip = lettered_strip(panels, int(params.get("width", 800)))
    out = folder / "exports" / time.strftime(f"chapter-{n:04d}-%Y%m%d-%H%M%S")
    saved = save_chapter(strip, out, int(params.get("height", 1280)), int(params.get("quality", 80)))
    files = saved["parts"]
    from .engine import reader_page
    page = reader_page(out, n, files)

    def fn(sb):
        sb["exported"] = time.time()
        return sb
    store.update_storyboard(n, fn)
    ctx.app.log.write("webtoon_exported", n=n, slices=len(files), missing=missing)
    return {"files": [str(f) for f in files], "chapter": n, "missing_panels": missing, "whole": str(saved["whole"]),
            "phone": str(saved["phone"]), "reader_page": str(page)}


@register("comic.look_test", "Look test for a series", "Comics", "heavy", "comfyui",
          "Draws the same six moments (close-up, two people talking, action, an empty place, strong coloured light, a "
          "comic beat) twice with each model that could draw the series, with its own characters; you compare the "
          "sheets and lock one look for the series.", accepts=("shots",), produces=("image",))
def _look_test(ctx, params):
    from .. import looktest
    store = story_for(ctx, params)
    folder = project_folder(ctx, params)
    style = params.get("style") or store.story().get("style") or "manhwa"
    models = params.get("models") or looktest.candidates(ctx.app, "panel", style)
    if not models:
        raise PlainError("No model on this PC can draw this series yet.", "no_model")
    out = folder / "look-test" / time.strftime("%Y%m%d-%H%M%S")
    try:
        results = looktest.run(ctx, out, models, looktest.series_scenes(store, style))
    finally:
        ctx.app.check_models.release()
    store.update_story({"look_test": {"made": time.time(), "folder": str(out.relative_to(folder)), "style": style,
                                      "results": [{**r, "sheet": str(Path(r["sheet"]).relative_to(folder)),
                                                   "files": {k: [str(Path(f).relative_to(folder)) for f in v]
                                                             for k, v in r["files"].items()}} for r in results]}})
    return {"files": [r["sheet"] for r in results], "models": [r["name"] for r in results]}
