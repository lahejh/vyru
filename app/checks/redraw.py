"""Draw, check, and redraw what fails.

Each try after the first gets a new seed and words aimed at what failed (and,
once reference workflows are built, stronger references). The reason for every
redraw goes to the technical log as check names only, never your words. If
every try fails, the best one is kept and goes to the review tray; the other
tries are drafts and are deleted.
"""
from __future__ import annotations

from pathlib import Path

from .run import badness, fixes_for

IMAGE_TYPES = {".png", ".jpg", ".jpeg", ".webp"}


def _delete(app, files) -> None:
    for f in files:
        try:
            if app.paths.inside(f):
                Path(f).unlink(missing_ok=True)
        except OSError:
            pass


def draw_checked(ctx, draw, request, first_seed=None):
    """draw(fixes, seed) -> (files, recipe). Returns (files, recipe, report) for the try that's kept."""
    app = ctx.app
    max_redraws = int(app.settings.get("max_redraws"))
    fixes = {"prompt": [], "negative": [], "reasons": []}
    tries: list[tuple] = []
    try:
        for attempt in range(1 + max_redraws):
            if attempt:
                ctx.safe_point()
            files, recipe = draw(fixes, first_seed if attempt == 0 else None)
            pictures = [f for f in files if Path(f).suffix.lower() in IMAGE_TYPES]
            if not pictures:
                return files, recipe, None  # not a picture (video, sound): the picture checks don't apply
            report = app.check(pictures[0], request)
            report["try"] = attempt + 1
            app.log.write("check", job=ctx.job["id"], step=ctx.idx, attempt=attempt + 1, ok=report["ok"],
                          failed=",".join(report["failed"]) or "-", seconds=report["seconds"])
            tries.append((files, recipe, report))
            ctx.progress(None)
            if report["ok"]:
                break
            if attempt < max_redraws:
                fixes = fixes_for(report, request, fixes)
                app.log.write("redraw", job=ctx.job["id"], step=ctx.idx, attempt=attempt + 2,
                              because=",".join(report["failed"]))
    except BaseException:
        _delete(app, [f for t in tries for f in t[0]])  # this piece is redone after a pause or stop
        raise
    keep = len(tries) - 1 if tries[-1][2]["ok"] else min(range(len(tries)), key=lambda i: (badness(tries[i][2]), i))
    _delete(app, [f for i, t in enumerate(tries) if i != keep for f in t[0]])
    files, recipe, report = tries[keep]
    report["tries"] = len(tries)
    recipe = {**recipe, "tries": len(tries), "redraw_reasons": fixes["reasons"]}
    return files, recipe, report


def summary(report: dict | None) -> dict | None:
    """What the library and the review tray keep about a picture's checks."""
    if not report:
        return None
    from .run import plain
    return {"ok": report["ok"], "failed": report["failed"], "why": plain(report), "tries": report.get("tries", 1),
            "results": [{k: r.get(k) for k in ("check", "ok", "score", "why", "found") if k in r}
                        for r in report["results"]]}
