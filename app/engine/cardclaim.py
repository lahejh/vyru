"""The graphics card between a test copy and your open Vyru.

A real check beside your open Vyru (small tests, the test page on port 8795) once used the card at the same time
as one of your jobs: your carry-on waited about 20 minutes for Gemma and failed, and the check's own carry-on took
28 minutes for 5 seconds (24 Nov 2026). Now a test copy starts a job only when your Vyru isn't running one,
and holds a claim on the card while its jobs run. Your Vyru starts nothing new while a test holds it (the page
says so) and carries on by itself afterwards. The claim is a locked file the operating system lets go of when the
test ends, even after a crash; between the test's jobs it is let go, so your queued jobs get their turn.
"""
from __future__ import annotations

import sqlite3
import time

from ..instance import InstanceLock
from ..paths import Paths, SandboxPaths

CLAIM = "check-card.lock"
ASK_EVERY_S = 10   # how often a waiting test copy looks at your Vyru's jobs


def held_by_test(paths) -> bool:
    """Your Vyru's runner asks this every few seconds: is a test copy using the card right now?"""
    if isinstance(paths, SandboxPaths):
        return False
    path = paths.data / CLAIM
    if not path.exists():
        return False
    probe = InstanceLock(path)
    if probe.acquire():
        probe.release()
        return False
    return True


def yours_running(real) -> int:
    """How many jobs your own Vyru is running (its database, read-only)."""
    db = real.database
    if not db.exists():
        return 0
    try:
        con = sqlite3.connect(f"{db.as_uri()}?mode=ro", uri=True, timeout=5)
        try:
            return int(con.execute("SELECT COUNT(*) FROM jobs WHERE state='running'").fetchone()[0])
        finally:
            con.close()
    except sqlite3.Error:
        return 0


class CardClaim:
    """Held by a test copy's runner while it runs jobs (nothing for your own Vyru)."""

    def __init__(self, paths, log=None):
        self.real = Paths(paths.root) if isinstance(paths, SandboxPaths) else None
        self.log = log
        self.lock: InstanceLock | None = None
        self._asked = 0.0
        self.waiting = False

    def take(self) -> bool:
        """True when this test copy may use the card now. False while your Vyru runs a job (ask again later)."""
        if self.real is None or self.lock is not None:
            return True
        now = time.monotonic()
        if self.waiting and now - self._asked < ASK_EVERY_S:
            return False
        self._asked = now
        if yours_running(self.real):
            if not self.waiting and self.log:
                self.log.write("card_wait", why="yours_running")
            self.waiting = True
            return False
        lock = InstanceLock(self.real.data / CLAIM)
        for _ in range(20):   # your Vyru's runner may be looking at the same moment
            if lock.acquire():
                self.lock, self.waiting = lock, False
                if self.log:
                    self.log.write("card_claimed")
                return True
            time.sleep(0.1)
        self.waiting = True   # another test copy holds it
        return False

    def let_go(self) -> None:
        if self.lock is None:
            return
        self.lock.release()
        self.lock = None
        try:
            (self.real.data / CLAIM).unlink()
        except OSError:
            pass   # your Vyru was looking at it: it stays, unlocked, and means nothing
        if self.log:
            self.log.write("card_let_go")
