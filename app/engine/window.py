"""Overnight window: heavy jobs queued for the night run only inside it."""
from __future__ import annotations

import datetime as dt


def parse_hhmm(text: str) -> dt.time:
    try:
        h, m = text.strip().split(":")
        return dt.time(int(h), int(m))
    except (ValueError, AttributeError):
        raise ValueError(f"Time must look like 01:00, not {text!r}") from None


def in_window(now: dt.datetime, start: str, end: str) -> bool:
    """True if now is inside start–end. Windows may cross midnight (01:00–07:00 or 22:00–06:00)."""
    s, e, t = parse_hhmm(start), parse_hhmm(end), now.time()
    if s == e:
        return False
    if s < e:
        return s <= t < e
    return t >= s or t < e


def window_end(now: dt.datetime, start: str, end: str) -> dt.datetime | None:
    """When the current window ends, or None if outside it."""
    if not in_window(now, start, end):
        return None
    e = parse_hhmm(end)
    candidate = now.replace(hour=e.hour, minute=e.minute, second=0, microsecond=0)
    if candidate <= now:
        candidate += dt.timedelta(days=1)
    return candidate


def next_start(now: dt.datetime, start: str) -> dt.datetime:
    s = parse_hhmm(start)
    candidate = now.replace(hour=s.hour, minute=s.minute, second=0, microsecond=0)
    if candidate <= now:
        candidate += dt.timedelta(days=1)
    return candidate
