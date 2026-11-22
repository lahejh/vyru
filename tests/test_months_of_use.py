"""Six months of made-up daily use, faked day by day: Vyru's own leftovers (check runs, helper logs, day logs,
working files, timeline previews) stay bounded, backups stay small, and nothing you made is ever removed."""
import datetime as dt
import os
import time
from unittest import mock

from app import backup, housekeeping
from app.models_admin import clean_working_files, working_files
from tests.helpers import AppTestCase

DAY = 86400


def _age(p, when):
    os.utime(p, (when, when))


class MonthsOfUseTests(AppTestCase):
    def test_six_months_of_use(self):
        p = self.app.paths
        self.app.settings.set("low_space_gb", 1)
        self.app.settings.set("backup_folder", str(p.backups / "store"))   # never the PC's other drives in a test
        start = time.time() - 182 * DAY
        made = []                                   # everything "you" made, which must all still be there
        store_sizes = []
        for d in range(182):
            now = start + d * DAY
            stamp = time.strftime("%Y%m%d", time.localtime(now))
            # you: a picture most days, a new chapter now and then, a character once a month
            pic = p.library / "results" / f"made-up-{d:03d}.png"
            pic.write_bytes(os.urandom(3000))
            _age(pic, now)
            made.append(pic)
            if d % 3 == 0:
                story = p.projects / "made-up-project" / "story" / "chapters"
                story.mkdir(parents=True, exist_ok=True)
                ch = story / f"{d // 3 + 1:04d}.md"
                ch.write_text(f"# Chapter {d // 3 + 1}\n\nA made-up chapter.\n" * 20, encoding="utf-8")
                _age(ch, now)
                made.append(ch)
            # Vyru: working files, a day log, a check run and helper logs on some days, timeline previews
            for k in range(5):
                w = p.cache / "frames" / f"{stamp}-{k}.png"
                w.parent.mkdir(parents=True, exist_ok=True)
                w.write_bytes(b"w" * 2000)
                _age(w, now)
            log = p.logs / f"vyru-{stamp}.log"
            log.write_text("made-up log line\n", encoding="utf-8")
            _age(log, now)
            if d % 2 == 0:
                run = p.logs / f"partscheck-{stamp}-1200"
                run.mkdir(exist_ok=True)
                (run / "report.txt").write_text("made-up report", encoding="utf-8")
                _age(run, now)
                h = p.logs / f"helper-{d:03d}-selfcheck.txt"
                h.write_text("made-up helper log", encoding="utf-8")
                _age(h, now)
            tl = p.data / "timelines" / f"made-up-{d:03d}_preview.mp4"
            tl.parent.mkdir(parents=True, exist_ok=True)
            tl.write_bytes(b"v" * 4000)
            _age(tl, now)
            with mock.patch("time.time", return_value=now + 3600):
                housekeeping.prune(p)                                      # after every helper run
                res = backup.run(p, self.app.settings, now=dt.datetime.fromtimestamp(now + 3600))
                if d % 30 == 29:                                           # you press "Remove them" once a month
                    clean_working_files(self.app, dry_run=False)
                    self.assertEqual(working_files(self.app), [])
            self.assertTrue(res["ok"], res)
            store_sizes.append(res["store_bytes"])
        # everything you made is still there
        self.assertTrue(all(f.exists() for f in made))
        # Vyru's own leftovers stayed bounded
        self.assertLessEqual(len(list(p.logs.glob("partscheck-*"))), 1)
        self.assertLessEqual(len(list(p.logs.glob("helper-*"))), 5)
        self.assertLessEqual(len(list(p.logs.glob("vyru-*.log"))), 15)
        self.assertLessEqual(len(list((p.cache / "frames").glob("*"))), 5 * 31)
        # backups: 7 daily + 4 weekly + 6 monthly at most, and only changes cost space
        store = backup.Store(backup.store_folder(p, self.app.settings))
        self.assertLessEqual(len(store.list()), 17)
        last = store.snapshot(store.list()[-1]["id"])["files"]
        self.assertFalse([n for n in last if n.endswith("_preview.mp4")])   # previews are made again, not kept
        mine = sum(f.stat().st_size for f in made)
        self.assertLess(store_sizes[-1], 2.5 * mine)
