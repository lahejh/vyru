"""One Vyru at a time per Vyru folder.

Two copies would share one queue: both would start the same job, and each would put the other's running
job back in the queue when it starts. A second start therefore opens the window of the Vyru that is
already running, and a real check waits until Vyru is closed. The lock is a file in data\\ that the
operating system frees by itself when Vyru ends, even after a crash.
"""
from __future__ import annotations

import os
from pathlib import Path


class InstanceLock:
    def __init__(self, path: str | os.PathLike):
        self.path = Path(path)
        self._fh = None

    def acquire(self) -> bool:
        """True if this is the only Vyru using this folder (and now holds it); False if another one does."""
        if self._fh:
            return True
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fh = open(self.path, "a+b")
        try:
            if os.name == "nt":
                import msvcrt
                fh.seek(0)
                msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            fh.close()
            return False
        self._fh = fh
        return True

    def release(self) -> None:
        if not self._fh:
            return
        try:
            if os.name == "nt":
                import msvcrt
                self._fh.seek(0)
                msvcrt.locking(self._fh.fileno(), msvcrt.LK_UNLCK, 1)
        except OSError:
            pass
        self._fh.close()
        self._fh = None

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.release()


def lock_for(paths) -> InstanceLock:
    return InstanceLock(paths.data / "vyru.lock")
