"""Job queue and runner.

Every action is a job made of steps. Progress is saved after each step, so a
job survives a restart and carries on where it stopped. Heavy jobs never
start by themselves: they wait for Start or for the overnight window.
"""
from __future__ import annotations

import datetime as dt
import threading
import time
import uuid
from dataclasses import dataclass
from pathlib import Path

from ..db import Database, dumps, loads
from .cardclaim import CardClaim, held_by_test
from .watchdog import PlainError, Problem, Watchdog, explain

WAIT_FOR_SERVICE_S = 600    # ComfyUI or Ollama starting or restarting: wait this long before giving up
WAIT_FOR_CARD_S = 1800      # another program holding the card's memory: wait this long for it to free up
from .window import in_window

STATES = ("queued", "waiting", "running", "paused", "stopped", "failed", "done")
ACTIVE = ("queued", "waiting", "running", "paused")


def _where(e: BaseException) -> str:
    """Where in Vyru's own code a step failed (file, line and function of the deepest Vyru frame), for the
    technical log; no message text, so nothing of your work is written."""
    import traceback
    frames = [f for f in traceback.extract_tb(e.__traceback__) if "app" in f.filename.replace("\\", "/").split("/")]
    f = (frames or traceback.extract_tb(e.__traceback__) or [None])[-1]
    return f"{Path(f.filename).name}:{f.lineno} {f.name}" if f else ""


# failures that come from a full graphics card: the message says what held it
CARD_CODES = ("gemma_error", "out_of_memory", "card_busy", "handover_failed")

class JobStopped(Exception):
    pass


class StepStalled(TimeoutError):
    pass


class InterruptForPause(Exception):
    """A game started (or Pause everything) while an outside program was working: that
    piece of work is interrupted and redone after the pause, so the card is free at once."""


@dataclass
class StepSpec:
    name: str
    block: str
    params: dict


class JobStore:
    def __init__(self, db: Database):
        self.db = db

    def create(self, title: str, steps: list[StepSpec | dict], weight: str, project_id: str | None = None,
               template_id: str | None = None, start_now: bool = False, overnight: bool = False) -> str:
        jid = uuid.uuid4().hex[:12]
        now = time.time()
        state = "queued" if (weight != "heavy" or start_now) else "waiting"
        with self.db.transaction() as db:
            db.execute("INSERT INTO jobs(id, project_id, template_id, title, weight, state, started_by_user, overnight,"
                       " created, updated) VALUES (?,?,?,?,?,?,?,?,?,?)",
                       (jid, project_id, template_id, title, weight, state, int(start_now), int(overnight), now, now))
            for i, s in enumerate(steps):
                s = s if isinstance(s, StepSpec) else StepSpec(**s)
                db.execute("INSERT INTO steps(job_id, idx, name, block, state, params) VALUES (?,?,?,?,?,?)",
                           (jid, i, s.name, s.block, "queued", dumps(s.params)))
        return jid

    def get(self, jid: str) -> dict | None:
        row = self.db.one("SELECT * FROM jobs WHERE id=?", (jid,))
        if not row:
            return None
        job = dict(row)
        job["steps"] = [dict(s, params=loads(s["params"], {}), result=loads(s["result"]))
                        for s in self.db.query("SELECT * FROM steps WHERE job_id=? ORDER BY idx", (jid,))]
        return job

    def list(self, states=None, limit: int = 200) -> list[dict]:
        if states:
            marks = ",".join("?" * len(states))
            rows = self.db.query(f"SELECT * FROM jobs WHERE state IN ({marks}) ORDER BY created LIMIT ?",
                                 (*states, limit))
        else:
            rows = self.db.query("SELECT * FROM jobs ORDER BY created DESC LIMIT ?", (limit,))
        return [dict(r) for r in rows]

    def set(self, jid: str, **fields) -> None:
        fields["updated"] = time.time()
        cols = ", ".join(f"{k}=?" for k in fields)
        self.db.execute(f"UPDATE jobs SET {cols} WHERE id=?", (*fields.values(), jid))

    def set_step(self, jid: str, idx: int, **fields) -> None:
        if "result" in fields:
            fields["result"] = dumps(fields["result"])
        cols = ", ".join(f"{k}=?" for k in fields)
        self.db.execute(f"UPDATE steps SET {cols} WHERE job_id=? AND idx=?", (*fields.values(), jid, idx))

    def recover(self) -> int:
        """After a restart or crash: running jobs go back to the queue and resume at their step."""
        cur = self.db.execute("UPDATE jobs SET state='queued' WHERE state='running'")
        self.db.execute("UPDATE steps SET state='queued' WHERE state='running'")
        return cur.rowcount


class StepContext:
    """What a block sees while it runs."""

    def __init__(self, runner: "Runner", job: dict, idx: int, lighter: bool):
        self.runner, self.job, self.idx, self.lighter = runner, job, idx, lighter
        self.app = runner.app
        self.key = f"{job['id']}:{idx}"

    def progress(self, fraction: float | None) -> None:
        self.runner.watchdog.progress(self.key)
        if fraction is not None:
            n = max(len(self.job["steps"]), 1)
            overall = (self.idx + max(0.0, min(fraction, 1.0))) / n
            self.runner.store.set(self.job["id"], progress=round(overall, 4))
            self.runner.publish_job(self.job["id"])

    def say(self, note: str) -> None:
        """What the step is doing now, in a few words (shown live: "Gemma is writing scene 2 of 4")."""
        self.runner.notes[self.job["id"]] = str(note)[:120]
        self.runner.publish_job(self.job["id"])

    def safe_point(self) -> None:
        self.runner.safe_point(self.job["id"], self.key)

    def poll_point(self) -> None:
        """Called while ComfyUI or another program works. Stop and games interrupt;
        heat waits for the current piece to finish (no work wasted)."""
        self.runner.poll_point(self.job["id"], self.key)

    def earlier_files(self) -> list[str]:
        """Files made by the steps before this one, so blocks chain (draw → upscale → cut out)."""
        job = self.runner.store.get(self.job["id"])
        return [f for s in job["steps"][:self.idx] for f in ((s.get("result") or {}).get("files") or [])]

    def acquire_gpu(self, holder: str, need_mb: int = 0) -> None:
        # while the card is handed over the job says so (a book plan showed only "running" for 6 minutes)
        had = self.runner.notes.get(self.job["id"])
        if self.runner.gpu.holder != holder:
            self.say({"gemma": "Getting the graphics card ready for Gemma", "comfyui": "Getting the graphics card ready for ComfyUI",
                      "blender": "Getting the graphics card ready for Blender"}.get(holder, "Getting the graphics card ready"))
        try:
            self.runner.gpu.acquire(holder, need_mb)
        finally:
            if had:
                self.runner.notes[self.job["id"]] = had
            else:
                self.runner.notes.pop(self.job["id"], None)

    def save_output(self, filename: str, data: bytes) -> Path:
        folder = self.app.output_folder(self.job)
        folder.mkdir(parents=True, exist_ok=True)
        target = folder / Path(filename).name
        stem, suffix, n = target.stem, target.suffix, 1
        while target.exists():
            target = folder / f"{stem}-{n}{suffix}"
            n += 1
        target.write_bytes(data)
        return target


class Runner:
    def __init__(self, app, store: JobStore, blocks: dict, gpu, monitor, thermal, gamewatch, settings,
                 log, events, clock=dt.datetime.now, poll: float = 0.5):
        self.app, self.store, self.blocks = app, store, blocks
        self.gpu, self.monitor, self.thermal, self.gamewatch = gpu, monitor, thermal, gamewatch
        self.settings, self.log, self.events = settings, log, events
        self.clock, self.poll = clock, poll
        self.watchdog = Watchdog(settings.get("stall_seconds"))
        self.pause_reasons: set[str] = set()
        self.game_names: list[str] = []
        self._stop_requests: set[str] = set()
        self._pause_requests: set[str] = set()
        self._tonight_requests: set[str] = set()
        self._thread: threading.Thread | None = None
        self._halt = threading.Event()
        self._last_tick = 0.0
        self.current_job: str | None = None
        self.notes: dict[str, str] = {}   # what a running job is waiting for, in plain words (shown in the Queue)
        self.wait_service_s, self.wait_card_s = WAIT_FOR_SERVICE_S, WAIT_FOR_CARD_S
        self.overnight_report: list[dict] = []
        self.started_at = time.time()
        # a test copy (a real check beside your open Vyru) holds the card only while it runs jobs
        self.claim = CardClaim(app.paths, log) if getattr(app, "paths", None) is not None else None
        self.store.recover()

    # ------------------------------------------------------------ monitoring
    def tick(self, force: bool = False, interval: float = 1.0) -> None:
        """One look at the card: temperature and games. Rate-limited (every second while
        working, every few seconds while idle)."""
        now = time.monotonic()
        if not force and now - self._last_tick < interval:
            return
        self._last_tick = now
        reading = self.monitor.read()
        state = self.thermal.update(reading.temp_c)
        if state == "pause":
            self.pause_reasons.add("heat")
            self.log.write("paused_heat", temp=reading.temp_c, limit=self.thermal.pause_c)
            self.overnight_report.append({"event": "heat_pause", "temp_c": reading.temp_c})
        elif state == "resume":
            self.pause_reasons.discard("heat")
            self.log.write("resumed_heat", temp=reading.temp_c)
        games = (self.gamewatch.games(self.monitor.processes(), self.monitor)
                 if self.settings.get("game_pause") != "off" else [])
        self.game_names = sorted({g.name for g in games})   # named on the page, with "This isn't a game"
        if games and "game" not in self.pause_reasons:
            self.pause_reasons.add("game")
            self.log.write("paused_game", count=len(games))
            if self.current_job is None and self.gpu.holder:
                self.gpu.release_all()  # nothing running: free the card straight away
        elif not games and "game" in self.pause_reasons:
            self.pause_reasons.discard("game")
            if self.settings.get("game_resume") == "ask" and self.settings.get("game_pause") != "off":
                self.pause_reasons.add("game_closed")  # waits for Resume
            self.log.write("game_closed")
        held = getattr(self.app, "paths", None) is not None and held_by_test(self.app.paths)
        if held and "test" not in self.pause_reasons:   # a real check is using the card: nothing new starts
            self.pause_reasons.add("test")
            self.log.write("paused_test")
        elif not held and "test" in self.pause_reasons:
            self.pause_reasons.discard("test")
            self.log.write("resumed_test")
        self.events.publish("gpu", {"temp_c": reading.temp_c, "used_mb": reading.used_mb,
                                    "total_mb": reading.total_mb, "holder": self.gpu.holder,
                                    "paused": sorted(self.pause_reasons), "games": self.game_names})

    # ------------------------------------------------------------ controls
    def pause_all(self) -> None:
        self.pause_reasons.add("user")
        self.tick(force=True)

    def resume_all(self) -> None:
        self.pause_reasons -= {"user", "game_closed"}
        self.tick(force=True)

    def start_job(self, jid: str) -> None:
        job = self.store.get(jid)
        if job and job["state"] in ("waiting", "paused", "stopped", "failed"):
            self.store.set(jid, state="queued", started_by_user=1, error_code=None, error_plain=None)
            self._stop_requests.discard(jid)
            self._pause_requests.discard(jid)
            self.publish_job(jid)

    def pause_job(self, jid: str) -> None:
        job = self.store.get(jid)
        if not job:
            return
        if job["state"] == "running":
            self._pause_requests.add(jid)
        elif job["state"] in ("queued", "waiting"):
            self.store.set(jid, state="paused")
            self.publish_job(jid)

    def tonight_job(self, jid: str) -> None:
        """Move a job to the overnight window. A running job stops at its next safe point and waits."""
        job = self.store.get(jid)
        if not job or job["state"] in ("done", "dismissed"):
            return
        self.store.set(jid, overnight=1, started_by_user=0)
        if job["state"] == "running":
            self._tonight_requests.add(jid)
            self._pause_requests.add(jid)
        else:
            self.store.set(jid, state="waiting", error_code=None, error_plain=None)
            self.publish_job(jid)

    def dismiss_job(self, jid: str) -> None:
        """A failed or stopped job you've seen: it leaves Home and the Queue's waiting list."""
        job = self.store.get(jid)
        if job and job["state"] in ("failed", "stopped", "done"):
            self.store.set(jid, state="dismissed")
            self.publish_job(jid)

    def stop_job(self, jid: str) -> None:
        job = self.store.get(jid)
        if not job:
            return
        if job["state"] == "running":
            self._stop_requests.add(jid)
        elif job["state"] in ACTIVE:
            self.store.set(jid, state="stopped")
            self.publish_job(jid)

    # ------------------------------------------------------------ safe points
    def safe_point(self, jid: str, key: str | None = None) -> None:
        self.tick()
        if jid in self._stop_requests:
            raise JobStopped()
        if jid in self._pause_requests:
            raise JobStopped("pause")
        job = self.store.get(jid)
        if job and job["overnight"] and not job["started_by_user"] and not self._window_open():
            raise JobStopped("window")
        if key and key in self.watchdog.stalled():
            raise StepStalled("no progress")
        released = False
        while self.pause_reasons and not self._halt.is_set():
            if not released:
                if self.pause_reasons - {"test"}:   # a real check's models in ComfyUI are left alone
                    self.gpu.release_all()  # frees the card for the game, or lets it cool
                released = True
                self.events.publish("paused", {"reasons": sorted(self.pause_reasons)})
            if jid in self._stop_requests:
                raise JobStopped()
            time.sleep(self.poll)
            self.tick()
            if key:
                self.watchdog.progress(key)  # paused time isn't a stall
        if released:
            self.events.publish("resumed", {})

    def poll_point(self, jid: str, key: str | None = None) -> None:
        self.tick()
        if key:
            self.watchdog.progress(key)
        if jid in self._stop_requests or jid in self._pause_requests:
            raise JobStopped("pause" if jid in self._pause_requests and jid not in self._stop_requests else "")
        if self.pause_reasons & {"game", "user"}:
            raise InterruptForPause()

    def _window_open(self) -> bool:
        return in_window(self.clock(), self.settings.get("overnight_start"), self.settings.get("overnight_end"))

    # ------------------------------------------------------------ choosing and running
    def next_job(self) -> dict | None:
        for job in self.store.list(states=("queued", "waiting")):
            if job["state"] == "queued":
                if job["weight"] == "heavy" and not job["started_by_user"]:
                    if not (job["overnight"] and self._window_open()):
                        continue
                return self.store.get(job["id"])
            if job["state"] == "waiting" and job["overnight"] and self._window_open():
                self.store.set(job["id"], state="queued")
                return self.store.get(job["id"])
        return None

    def run_next(self) -> str | None:
        """Run one job to its end (or until it stops). Returns its id, or None if nothing to run."""
        self.tick(interval=1.0 if self.current_job else 5.0)
        if self.pause_reasons:
            return None
        job = self.next_job()
        if not job:
            if self.gpu.holder:
                self.gpu.release_all()  # queue empty: the PC is free
            if self.claim:
                self.claim.let_go()   # a test copy: your Vyru's queued jobs get their turn
            return None
        if self.claim and not self.claim.take():
            return None   # a test copy waits while your Vyru runs a job
        self.run_job(job)
        return job["id"]

    def run_job(self, job: dict) -> None:
        jid = job["id"]
        self.current_job = jid
        self.store.set(jid, state="running")
        self.publish_job(jid)
        self.log.write("job_start", job=jid, steps=len(job["steps"]), weight=job["weight"])
        try:
            for idx in range(job["current_step"], len(job["steps"])):
                step = job["steps"][idx]
                self._run_step(job, idx, step)
                self.store.set(jid, current_step=idx + 1, progress=round((idx + 1) / len(job["steps"]), 4))
                self.publish_job(jid)
            self.store.set(jid, state="done", progress=1.0)
            self.log.write("job_done", job=jid)
            self.overnight_report.append({"event": "done", "job": jid})
        except JobStopped as e:
            reason = str(e)
            new_state = {"pause": "paused", "window": "waiting"}.get(reason, "stopped")
            if reason == "pause" and jid in self._tonight_requests:   # moved to tonight while it ran
                new_state = "waiting"
                self._tonight_requests.discard(jid)
            self.store.set(jid, state=new_state)
            self._stop_requests.discard(jid)
            self._pause_requests.discard(jid)
            self.log.write("job_" + new_state, job=jid)
            if reason == "window":
                self.overnight_report.append({"event": "window_end", "job": jid})
        except Exception as e:  # noqa: BLE001 — every failure becomes a plain message
            problem = explain(e)
            plain = problem.plain
            if problem.code in CARD_CODES and getattr(self, "app", None) is not None:
                from ..cardinfo import full_note
                plain += full_note(self.app)   # how full the card was and what held it (26 Nov 2026: "Ollama
                                               # reported an error" with 11.9 of 12 GB held by other programs)
            self.store.set(jid, state="failed", error_code=problem.code, error_plain=plain)
            self.log.write("job_failed", job=jid, code=problem.code, error=type(e).__name__,
                           reason=str(getattr(e, "reason", "") or getattr(e, "status", ""))[:40], where=_where(e))
            self.overnight_report.append({"event": "failed", "job": jid, "code": problem.code})
        finally:
            self.current_job = None
            self.notes.pop(jid, None)
            self.publish_job(jid)

    def _start_service(self, name: str) -> bool:
        """Start ComfyUI or Ollama when it isn't answering (once a minute at most). True if it was started."""
        last = getattr(self, "_started_at", {})
        self._started_at = last
        if time.monotonic() - last.get(name, -1e9) < 60:
            return True   # started a moment ago for another job: just wait for it
        try:
            from ..api3 import start_service
            ok = bool(start_service(self.app, name).get("started"))
        except Exception as e:  # noqa: BLE001 - starting is a convenience; waiting still works
            self.log.write("service_start_failed", name=name, error=type(e).__name__)
            ok = False
        if ok:
            last[name] = time.monotonic()
        return ok

    def _wait_for(self, jid: str, ready, note: str, limit: float, poll: float = 15.0) -> bool:
        """Wait (the job stays running, the Queue says why) until ready() or the limit; False if it never got ready
        or the job was stopped meanwhile."""
        self.notes[jid] = note
        self.publish_job(jid)
        self.log.write("job_waiting", job=jid, why=note[:40])
        t0 = time.monotonic()
        try:
            while time.monotonic() - t0 < limit:
                if self._halt.is_set() or jid in self._stop_requests:
                    return False
                self.tick()   # games and heat are watched while waiting too (it can be 30 minutes)
                try:
                    if ready():
                        return True
                except Exception:  # noqa: BLE001 - not ready yet
                    pass
                self._halt.wait(poll)
            return bool(ready())
        except Exception:  # noqa: BLE001
            return False
        finally:
            self.notes.pop(jid, None)
            self.publish_job(jid)

    def _card_free(self, need_mb: int) -> bool:
        r = self.monitor.read()
        if not r.total_mb:
            return True
        return r.free_mb >= (need_mb or int(r.total_mb * 0.6))

    def _run_step(self, job: dict, idx: int, step: dict) -> None:
        jid = job["id"]
        block = self.blocks[step["block"]]
        attempts = 0
        lighter = False
        waited_service = waited_card = False
        while True:
            attempts += 1
            ctx = StepContext(self, job, idx, lighter)
            self.store.set_step(jid, idx, state="running", attempts=attempts, started=time.time())
            self.watchdog.progress(ctx.key)
            try:
                params = dict(step["params"] or {})
                stack_of = params.pop("stack_of", None)
                with self.app.library.landing(job.get("project_id"), stack_of):   # lands in the job's project
                    result = block.run(ctx, params)
                self.store.set_step(jid, idx, state="done", result=result, finished=time.time())
                return
            except JobStopped:
                self.store.set_step(jid, idx, state="queued")
                raise
            except InterruptForPause:
                self.log.write("step_interrupted", job=jid, step=idx)
                self.store.set_step(jid, idx, state="queued")
                attempts -= 1          # not a failure: redo it after the pause
                self.safe_point(jid)   # waits here, card freed, until the pause ends
                continue
            except Exception as e:  # noqa: BLE001
                problem: Problem = explain(e)
                # ComfyUI or Ollama starting or restarting: wait for it instead of failing at once
                if problem.code in ("comfy_down", "ollama_down") and not waited_service:
                    waited_service = True
                    client, name = (self.app.comfy, "ComfyUI") if problem.code == "comfy_down" else (self.app.ollama, "Ollama")
                    what = "the picture and video maker" if name == "ComfyUI" else "where Gemma runs"
                    self.store.set_step(jid, idx, state="running")
                    # start it ourselves instead of waiting for you to notice (a real case, 24 Nov 2026: two video
                    # jobs each waited 10 minutes for a ComfyUI that wasn't open, then failed)
                    started = self._start_service("comfyui" if name == "ComfyUI" else "ollama")
                    note = (f"Starting {name} ({what}) — about a minute. This carries on by itself." if started else
                            f"{name} ({what}) isn't open and Vyru couldn't find it to start it. Open {name} from the "
                            "Start menu; this carries on by itself as soon as it answers.")
                    if self._wait_for(jid, client.alive, note, self.wait_service_s,
                                      poll=min(15.0, max(0.01, self.wait_service_s / 4))):
                        attempts -= 1
                        continue
                    self.store.set_step(jid, idx, state="failed", finished=time.time())
                    mins = max(1, round(self.wait_service_s / 60))
                    raise PlainError(f"{name} ({what}) didn't answer for {mins} minute{'s' if mins != 1 else ''}. "
                                     f"Open {name} from the Start menu, then press Try again.",
                                     problem.code, problem.fix) from e
                self.store.set_step(jid, idx, state="failed", finished=time.time())
                if problem.retry_lighter and attempts == 1:
                    self.log.write("retry_lighter", job=jid, step=idx, code=problem.code)
                    lighter = True
                    continue
                # not enough card memory: another program may be using the card, so free Vyru's own models and
                # wait for room instead of failing
                if problem.code in ("out_of_memory", "card_busy") and not waited_card:
                    waited_card = True
                    need = int(getattr(e, "need_mb", 0) or 0)
                    try:
                        self.gpu.release_all()
                    except Exception:  # noqa: BLE001
                        pass
                    self.store.set_step(jid, idx, state="running")
                    if self._wait_for(jid, lambda: self._card_free(need), "The graphics card is busy with another "
                                      "program; this starts as soon as there is room.", self.wait_card_s,
                                      poll=min(20.0, max(0.01, self.wait_card_s / 4))):
                        attempts -= 1
                        continue
                    self.store.set_step(jid, idx, state="failed", finished=time.time())
                    raise PlainError("The graphics card stayed too full for this job for half an hour (another "
                                     "program is using it). Close it, then press Try again.", "card_busy") from e
                raise
            finally:
                self.watchdog.done(ctx.key)

    # ------------------------------------------------------------ thread
    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._halt.clear()
        self._thread = threading.Thread(target=self._loop, name="vyru-runner", daemon=True)
        self._thread.start()

    def shutdown(self, timeout: float = 5) -> None:
        self._halt.set()
        if self.current_job:
            self._stop_requests.add(self.current_job)
        if self._thread:
            self._thread.join(timeout)

    def _loop(self) -> None:
        while not self._halt.is_set():
            try:
                ran = self.run_next()
            except Exception as e:  # noqa: BLE001 — the loop must never die
                self.log.write("runner_error", error=type(e).__name__)
                ran = None
            if not ran:
                self._daily()
                self._halt.wait(self.poll)

    def _daily(self) -> None:
        """When the queue is empty and nothing is paused: the daily backup, if it's due (checked once a minute)."""
        now = time.monotonic()
        if now - getattr(self, "_daily_at", -1e9) < 60 or self.pause_reasons:
            return
        self._daily_at = now
        try:
            from ..backup import due
            if due(self.app.paths, self.settings) and not any(
                    j["title"] == "Daily backup" and j["state"] in ("queued", "waiting", "running") for j in self.store.list()):
                self.store.create("Daily backup", [{"name": "backup", "block": "backup.run", "params": {}}], "light")
        except Exception as e:  # noqa: BLE001 — a backup problem never stops the queue
            self.log.write("backup_not_started", error=type(e).__name__)
        try:   # Recently deleted keeps things 3 days; then their files are freed
            from ..bin import purge_all
            purge_all(self.app)
        except Exception as e:  # noqa: BLE001
            self.log.write("purge_failed", error=type(e).__name__)
        if now - getattr(self, "_comfy_at", -1e9) >= 600:   # ComfyUI updated itself? (looked at every ten minutes)
            self._comfy_at = now
            try:
                from ..comfywatch import changed
                change = changed(self.app)
                if change:
                    import json as _json
                    (self.app.paths.data / "comfy_change.json").write_text(_json.dumps(change), encoding="utf-8")
                    self.log.write("comfy_updated", before=change["before"].get("version"), now=change["now"]["version"])
                    self.store.create("ComfyUI update check", [{"name": "check", "block": "comfy.update_check", "params": {}}],
                                      "standard")
            except Exception as e:  # noqa: BLE001
                self.log.write("comfy_watch_failed", error=type(e).__name__)

    def publish_job(self, jid: str) -> None:
        job = self.store.get(jid)
        if job:
            self.events.publish(f"job:{jid}", {**{k: job[k] for k in ("id", "title", "state", "progress", "weight",
                                                                      "current_step", "error_plain")},
                                                "note": self.notes.get(jid, "")})

    def morning_summary(self) -> dict:
        finished = [e for e in self.overnight_report if e["event"] == "done"]
        failed = [e for e in self.overnight_report if e["event"] == "failed"]
        waiting = [j["id"] for j in self.store.list(states=("waiting", "paused"))]
        return {"since": self.started_at, "finished": len(finished), "failed": [(e["job"], e["code"]) for e in failed],
                "waiting_for_you": waiting, "heat_pauses": sum(e["event"] == "heat_pause" for e in self.overnight_report),
                "dust_warning": self.thermal.dust_warning()}
