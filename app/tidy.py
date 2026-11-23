"""One-off clean-up of Claude's test material (asked for and approved by you, 23 Nov 2026).

Run from the build helper with inbox\\realcheck-mode.json:
  {"mode": "tidy-tests", "items": [...], "projects": [...], "timelines": [...], "before": <time>}

Only the listed things are touched, and only when they were made before `before` (the moment you started
using Vyru yourself), so nothing of yours can be caught by mistake:
  - items go to Recently deleted through Vyru's own delete (they can be brought back until it empties),
  - test projects are deleted with Vyru's own project delete,
  - test timelines move to Recently deleted (data\\deleted\\timelines).
It also brings back the starter materials that were deleted with Select all.
"""
from __future__ import annotations

import json
import shutil
import time
from pathlib import Path


def tidy(app, items: list[str], projects: list[str], timelines: list[str], before: float, say=print) -> dict:
    from .models_admin import delete_project
    gone_items = skipped = 0
    for iid in items:
        row = app.db.one("SELECT created, deleted, locked FROM items WHERE id=?", (str(iid),))
        if not row or row["deleted"] or row["created"] >= before:
            skipped += 1
            continue
        if row["locked"]:
            app.library.lock(iid, False)
        app.library.remove(iid)
        gone_items += 1
    gone_projects = 0
    for pid in projects:
        row = app.db.one("SELECT name, created FROM projects WHERE id=?", (str(pid),))
        if not row or row["created"] >= before or not row["name"].lower().startswith("real check"):
            skipped += 1
            continue
        plan_ids = [r["item_id"] for r in app.db.query("SELECT item_id FROM item_usage WHERE project_id=?", (pid,))]
        delete_project(app, pid, plan_ids)
        gone_projects += 1
    folder = app.paths.data / "timelines"
    bin_ = app.paths.data / "deleted" / "timelines"
    gone_timelines = 0
    for tid in timelines:
        tid = "".join(c for c in str(tid) if c.isalnum())
        src = folder / f"{tid}.json"
        if not src.is_file():
            skipped += 1
            continue
        data = json.loads(src.read_text(encoding="utf-8"))
        if float(data.get("made") or 0) >= before or src.stat().st_mtime >= before:
            skipped += 1   # touched since you started using Vyru: it's yours
            continue
        bin_.mkdir(parents=True, exist_ok=True)
        for f in folder.glob(f"{tid}*"):
            shutil.move(str(f), str(bin_ / f.name))
        (bin_ / f"{tid}.deleted").write_text(str(time.time()), encoding="utf-8")
        gone_timelines += 1
    back = [r["id"] for r in app.db.query("SELECT id FROM items WHERE kind='material' AND deleted=1 AND tags LIKE '%\"starter\"%'")]
    restored = sum(1 for iid in back if app.library.restore(iid))
    result = {"items": gone_items, "projects": gone_projects, "timelines": gone_timelines,
              "materials_back": restored, "skipped": skipped}
    say(f"PASS  Test material moved out: {gone_items} items to Recently deleted, {gone_projects} test projects deleted, "
        f"{gone_timelines} test timelines to Recently deleted; {restored} starter materials brought back; "
        f"{skipped} left alone (not found, already gone, or made after you started)")
    app.log.write("tidy_tests", **result)
    return result


def main(note: dict, say=print) -> int:
    from .core import VyruApp
    app = VyruApp()
    try:
        tidy(app, list(note.get("items") or []), list(note.get("projects") or []), list(note.get("timelines") or []),
             float(note.get("before") or 0), say=say)
    finally:
        app.close()
    return 0


if __name__ == "__main__":   # pragma: no cover
    import sys
    raise SystemExit(main(json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))))
