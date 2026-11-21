"""Live updates for the page: every change is published here and streamed
to the browser over one open connection (server-sent events)."""
from __future__ import annotations

import queue
import threading
import time


class EventBus:
    def __init__(self, max_queue: int = 500):
        self._subs: list[queue.Queue] = []
        self._lock = threading.Lock()
        self._max = max_queue
        self.last: dict[str, dict] = {}  # last event per type, sent to new subscribers

    def subscribe(self) -> queue.Queue:
        q: queue.Queue = queue.Queue(self._max)
        with self._lock:
            self._subs.append(q)
            for ev in self.last.values():
                q.put_nowait(ev)
        return q

    def unsubscribe(self, q: queue.Queue) -> None:
        with self._lock:
            if q in self._subs:
                self._subs.remove(q)

    def publish(self, kind: str, data: dict) -> None:
        ev = {"type": kind, "t": round(time.time(), 3), "data": data}
        with self._lock:
            self.last[kind] = ev
            dead = []
            for q in self._subs:
                try:
                    q.put_nowait(ev)
                except queue.Full:
                    dead.append(q)  # a page that stopped reading is dropped; it reconnects
            for q in dead:
                self._subs.remove(q)

    @property
    def subscriber_count(self) -> int:
        with self._lock:
            return len(self._subs)
