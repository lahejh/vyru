"""Temperature watch.

If the card stays at or above the pause temperature (default 85 °C) for
about a minute, Vyru pauses at the next safe point and carries on once it is
back under the resume temperature (default 75 °C). Short spikes are ignored,
and the gap between the two numbers stops it switching on and off.

These are starting values, not NVIDIA settings: NVIDIA publishes only a
maximum (90 °C for the RTX 4070 Ti and 4070 Ti Super), where the driver slows
the card. The first long real test session sets them from measurements.
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field

NVIDIA_MAX_C = 90
DUST_WARNING_PAUSES = 3          # pauses ...
DUST_WARNING_WINDOW_S = 7 * 86400  # ... within a week suggest dust or poor airflow


@dataclass
class ThermalState:
    hot: bool = False             # True while Vyru should stay paused
    above_since: float | None = None
    peak_c: float = 0.0
    pauses: list[float] = field(default_factory=list)  # times of each pause


class TemperatureWatch:
    def __init__(self, pause_c: float = 85, resume_c: float = 75, sustain_s: float = 60, clock=time.monotonic):
        if resume_c >= pause_c:
            raise ValueError("resume temperature must be below pause temperature")
        self.pause_c, self.resume_c, self.sustain_s = pause_c, resume_c, sustain_s
        self.clock = clock
        self.state = ThermalState()
        self.samples: list[tuple[float, float]] = []  # (time, °C), for the test-session log

    def configure(self, pause_c: float, resume_c: float, sustain_s: float) -> None:
        if resume_c >= pause_c:
            raise ValueError("resume temperature must be below pause temperature")
        self.pause_c, self.resume_c, self.sustain_s = pause_c, resume_c, sustain_s

    def update(self, temp_c: float | None) -> str:
        """Feed one reading. Returns 'ok', 'warming' (hot but not long enough),
        'pause' (just crossed into a pause), 'hot' (still paused) or 'resume'."""
        now = self.clock()
        s = self.state
        if temp_c is None:  # no reading: keep the current state
            return "hot" if s.hot else "ok"
        self.samples.append((now, temp_c))
        del self.samples[:-20000]
        s.peak_c = max(s.peak_c, temp_c)
        if s.hot:
            if temp_c < self.resume_c:
                s.hot = False
                s.above_since = None
                return "resume"
            return "hot"
        if temp_c >= self.pause_c:
            if s.above_since is None:
                s.above_since = now
            if now - s.above_since >= self.sustain_s:
                s.hot = True
                s.pauses.append(now)
                return "pause"
            return "warming"
        s.above_since = None  # a short spike: forget it
        return "ok"

    def dust_warning(self) -> bool:
        """True if the card keeps reaching the limit (likely dust or airflow)."""
        now = self.clock()
        recent = [t for t in self.state.pauses if now - t <= DUST_WARNING_WINDOW_S]
        return len(recent) >= DUST_WARNING_PAUSES

    def summary(self) -> dict:
        temps = [c for _, c in self.samples]
        return {
            "peak_c": self.state.peak_c,
            "avg_c": round(sum(temps) / len(temps), 1) if temps else None,
            "pauses": len(self.state.pauses),
            "dust_warning": self.dust_warning(),
            "pause_c": self.pause_c,
            "resume_c": self.resume_c,
        }

    def suggest_from_session(self) -> dict | None:
        """After a long real job: suggest pause/resume values from what the card did.
        Pause sits a little above the steady running temperature (so normal work never
        pauses) but stays at least 3 °C under NVIDIA's maximum."""
        if len(self.samples) < 60:
            return None
        temps = sorted(c for _, c in self.samples)
        steady = temps[int(len(temps) * 0.95) - 1]  # 95th percentile
        pause = min(max(steady + 4, 80), NVIDIA_MAX_C - 3)
        resume = pause - 10
        return {"steady_c": steady, "pause_c": pause, "resume_c": resume}
