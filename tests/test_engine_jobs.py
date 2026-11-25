"""Engine room — job queue, GPU handover and watchdog."""
import datetime as dt
import threading
import time
import unittest

from app.clients.http import ServiceDown
from app.engine.gpu import DoesNotFit
from app.engine.jobs import JobStore
from app.engine.watchdog import explain
from tests.helpers import AppTestCase


def steps(*blocks, **params):
    return [{"name": f"step {i}", "block": b, "params": dict(params)} for i, b in enumerate(blocks)]


class QueueTests(AppTestCase):
    def test_job_runs_steps_in_order_and_finishes(self):
        """A job runs its steps in order and ends as done with full progress"""
        jid = self.app.jobs.create("made-up job", steps("test.wait", "test.wait"), "light")
        self.assertEqual(self.app.runner.run_next(), jid)
        job = self.app.jobs.get(jid)
        self.assertEqual(job["state"], "done")
        self.assertEqual(job["progress"], 1.0)
        self.assertEqual([s["state"] for s in job["steps"]], ["done", "done"])

    def test_progress_saved_and_job_resumes_after_restart(self):
        """Progress is saved after each step, so a job carries on where it stopped after a restart"""
        jid = self.app.jobs.create("made-up job", steps("test.wait", "test.wait", "test.wait"), "light")
        self.app.jobs.set(jid, state="running", current_step=2)  # as if Vyru crashed during step 3
        store = JobStore(self.app.db)
        self.assertEqual(store.recover(), 1)
        self.app.runner.run_next()
        job = self.app.jobs.get(jid)
        self.assertEqual(job["state"], "done")
        self.assertEqual([s["state"] for s in job["steps"]][:2], ["queued", "queued"])  # never re-run

    def test_heavy_jobs_wait_for_start(self):
        """Heavy jobs never start by themselves: they wait for Start"""
        jid = self.app.jobs.create("made-up render", steps("test.wait"), "heavy")
        self.assertEqual(self.app.jobs.get(jid)["state"], "waiting")
        self.assertIsNone(self.app.runner.run_next())
        self.app.runner.start_job(jid)
        self.assertEqual(self.app.runner.run_next(), jid)
        self.assertEqual(self.app.jobs.get(jid)["state"], "done")

    def test_overnight_jobs_run_only_in_the_window(self):
        """Heavy jobs queued for the night run only inside the overnight window"""
        jid = self.app.jobs.create("made-up render", steps("test.wait"), "heavy", overnight=True)
        self.clock.now = dt.datetime(2026, 11, 21, 22, 0)
        self.assertIsNone(self.app.runner.run_next())
        self.clock.now = dt.datetime(2026, 11, 22, 2, 0)
        self.assertEqual(self.app.runner.run_next(), jid)
        summary = self.app.runner.morning_summary()
        self.assertEqual(summary["finished"], 1)

    def test_overnight_job_stops_at_window_end(self):
        """A night job still running when the window ends stops at the next safe point and waits"""
        jid = self.app.jobs.create("made-up render", steps("test.wait", ticks=50), "heavy", overnight=True)
        self.clock.now = dt.datetime(2026, 11, 22, 6, 59)
        job = self.app.runner.next_job()

        def later():
            time.sleep(0.05)
            self.clock.now = dt.datetime(2026, 11, 22, 7, 1)
        threading.Thread(target=later).start()
        self.app.runner.run_job(job)
        self.assertEqual(self.app.jobs.get(jid)["state"], "waiting")

    def test_stop_and_pause_a_running_job(self):
        """Stop and Pause work on a running job at its next safe point"""
        for action, expected in (("stop_job", "stopped"), ("pause_job", "paused")):
            jid = self.app.jobs.create("made-up job", steps("test.wait", ticks=200, tick_s=0.005), "light")
            t = threading.Thread(target=self.app.runner.run_next)
            t.start()
            time.sleep(0.1)
            getattr(self.app.runner, action)(jid)
            t.join(5)
            self.assertEqual(self.app.jobs.get(jid)["state"], expected)

    def test_out_of_memory_retries_once_lighter(self):
        """Out of memory: tries once more with lighter settings, then carries on"""
        jid = self.app.jobs.create("made-up job", steps("test.oom_once"), "standard")
        self.app.runner.run_next()
        job = self.app.jobs.get(jid)
        self.assertEqual(job["state"], "done")
        self.assertEqual(job["steps"][0]["attempts"], 2)
        self.assertEqual(job["steps"][0]["result"], {"lighter": True})

    def test_failure_is_explained_in_plain_words(self):
        """A failing step stops cleanly with a plain message and no technical text"""
        jid = self.app.jobs.create("made-up job", steps("edit.fix_spot"), "standard")
        self.app.runner.run_next()
        job = self.app.jobs.get(jid)
        self.assertEqual(job["state"], "failed")
        self.assertTrue(job["error_plain"])
        self.assertNotIn("Traceback", job["error_plain"])

    def test_queue_empty_frees_the_card(self):
        """When the queue is empty, everything is released so the PC is free"""
        self.app.jobs.create("made-up job", steps("test.gpu"), "standard")
        self.app.runner.run_next()
        self.assertEqual(self.app.gpu.holder, "comfyui")
        self.assertIsNone(self.app.runner.run_next())
        self.assertIsNone(self.app.gpu.holder)


class PauseTests(AppTestCase):
    def run_with(self, change, undo, ticks=600):
        jid = self.app.jobs.create("made-up job", steps("test.gpu", ticks=ticks, tick_s=0.01), "standard")
        t = threading.Thread(target=self.app.runner.run_next)
        t.start()
        time.sleep(0.08)
        change()
        self.app.runner._last_tick = 0
        deadline = time.time() + 5   # a busy PC reads the card more slowly (the self-check once ran beside Vyru)
        time.sleep(1.3)
        while time.time() < deadline and not (self.app.runner.pause_reasons and self.app.gpu.holder is None):
            time.sleep(0.05)
        paused_state = (sorted(self.app.runner.pause_reasons), self.app.gpu.holder)
        undo()
        self.app.runner._last_tick = 0
        t.join(10)
        return jid, paused_state

    def test_game_pauses_job_and_frees_card(self):
        """When a game starts, the job stops at a safe point, the card is freed, and it resumes after"""
        game = (5150, "C+G", r"D:\Made Up\madeup.exe", 4000)
        jid, (reasons, holder) = self.run_with(lambda: self.smi.play(*game), self.smi.quit_games)
        self.assertIn("game", reasons)
        self.assertIsNone(holder)
        self.assertEqual(self.app.jobs.get(jid)["state"], "done")
        self.assertTrue(self.app.log.find("paused_game"))

    def test_game_interrupts_comfy_and_redoes_the_piece(self):
        """A game starting while ComfyUI draws interrupts that picture and redoes it after the game"""
        self.comfy.run_seconds = 3.0
        jid = self.app.jobs.create("made-up picture", [{"name": "draw", "block": "comfy.workflow", "params": {
            "workflow": "test_txt2img", "prompt": "fox", "poll": 0.05}}], "standard")
        game = (5150, "C+G", r"D:\MadeUp\Content\madeup.exe", 4000)
        t = threading.Thread(target=self.app.runner.run_next)
        t.start()
        started = time.time() + 10   # the game starts once ComfyUI is really drawing (a busy PC needs longer)
        while time.time() < started and not self.comfy.prompts:
            time.sleep(0.02)
        self.smi.play(*game)
        self.app.runner._last_tick = 0
        deadline = time.time() + 8  # slower PCs need longer before the next safe point
        while time.time() < deadline and not (self.comfy.interrupts and self.app.gpu.holder is None):
            time.sleep(0.05)
        self.assertGreaterEqual(self.comfy.interrupts, 1)
        self.assertIsNone(self.app.gpu.holder)
        self.smi.quit_games()
        self.app.runner._last_tick = 0
        t.join(15)
        job = self.app.jobs.get(jid)
        self.assertEqual(job["state"], "done")
        self.assertEqual(len(self.comfy.prompts), 2)  # the interrupted picture was drawn again
        self.assertEqual(job["steps"][0]["attempts"], 1)

    def test_a_picture_that_takes_far_too_long_is_stopped_in_comfyui(self):
        """A real check, 25 Nov 2026: a stuck MOSS picture ran on after Vyru's time limit and its retry queued behind
        it. Now the time limit stops Vyru's own prompt in ComfyUI (by its id, so another Vyru's prompt is left
        alone) and the retry is lighter."""
        self.comfy.run_seconds = 1.5
        jid = self.app.jobs.create("made-up picture", [{"name": "draw", "block": "comfy.workflow", "params": {
            "workflow": "test_txt2img", "prompt": "fox", "poll": 0.05, "timeout": 0.3}}], "standard")
        self.app.runner.run_next()
        job = self.app.jobs.get(jid)
        self.assertEqual(job["state"], "failed")
        self.assertEqual(job["steps"][0]["attempts"], 2)          # tried once more, lighter
        self.assertTrue(self.app.log.find("retry_lighter"))
        self.assertEqual(self.comfy.interrupts, 2)
        self.assertEqual(sorted(self.comfy.interrupted), sorted(self.comfy.prompts))   # each its own prompt only

    def test_game_pause_can_be_switched_off(self):
        """With Pause for games off, a running game doesn't pause Vyru (Pause everything still works)"""
        self.app.settings.set("game_pause", "off")
        self.smi.play(1, "C+G", r"D:\Made Up\madeup.exe", 100)
        self.app.runner.tick(force=True)
        self.app.runner.tick(force=True)
        self.assertNotIn("game", self.app.runner.pause_reasons)
        self.app.settings.set("game_pause", "auto")
        self.app.runner.tick(force=True)
        self.app.runner.tick(force=True)
        self.assertIn("game", self.app.runner.pause_reasons)

    def test_game_closed_waits_for_resume_when_set_to_ask(self):
        """With 'ask first', Vyru waits for Resume after the game closes"""
        self.app.settings.set("game_resume", "ask")
        self.smi.play(1, "C+G", r"D:\x\x.exe", 100)
        self.app.runner.tick(force=True)
        self.app.runner.tick(force=True)
        self.smi.quit_games()
        self.app.runner.tick(force=True)
        self.assertIn("game_closed", self.app.runner.pause_reasons)
        self.app.runner.resume_all()
        self.assertEqual(self.app.runner.pause_reasons, set())

    def test_heat_pauses_and_resumes(self):
        """A hot card pauses the job at a safe point; under 75 °C it carries on"""
        self.app.thermal.configure(85, 75, 0.1)

        def cool():
            self.smi.temp = 70
        jid, (reasons, holder) = self.run_with(lambda: setattr(self.smi, "temp", 88), cool)
        self.assertIn("heat", reasons)
        self.assertEqual(self.app.jobs.get(jid)["state"], "done")
        self.assertTrue(self.app.log.find("paused_heat"))

    def test_pause_everything_button(self):
        """Pause everything stops new work until Resume"""
        self.app.runner.pause_all()
        jid = self.app.jobs.create("made-up job", steps("test.wait"), "light")
        self.assertIsNone(self.app.runner.run_next())
        self.app.runner.resume_all()
        self.assertEqual(self.app.runner.run_next(), jid)


class HandoverTests(AppTestCase):
    unload_delay = 0.3

    def test_comfy_waits_until_gemma_is_confirmed_gone(self):
        """Before ComfyUI draws, every Ollama model is unloaded and confirmed gone"""
        self.ollama.load("gemma-test:latest")
        started = time.monotonic()
        self.app.gpu.acquire("comfyui")
        self.assertGreaterEqual(time.monotonic() - started, 0.25)  # waited for the slow unload
        self.assertEqual(self.ollama.still_loaded(), [])
        self.assertEqual(self.app.gpu.holder, "comfyui")

    def test_gemma_frees_comfy_first(self):
        """Before Gemma runs, ComfyUI frees its models"""
        self.app.gpu.acquire("comfyui")
        self.comfy.models_loaded = True
        self.app.gpu.acquire("gemma")
        self.assertFalse(self.comfy.models_loaded)
        self.assertGreaterEqual(self.comfy.free_calls, 1)

    def test_blender_frees_both(self):
        """Before Blender renders, both Gemma and ComfyUI are freed"""
        self.ollama.load("gemma-test:latest")
        self.comfy.models_loaded = True
        self.app.gpu.acquire("blender")
        self.assertEqual(self.ollama.still_loaded(), [])
        self.assertFalse(self.comfy.models_loaded)

    def test_job_too_big_for_the_card(self):
        """If a job won't fit in the card's free memory, Vyru says so"""
        self.smi.used = 11000
        with self.assertRaises(DoesNotFit):
            self.app.gpu.acquire("comfyui", need_mb=4000)

    def test_hardware_profile_detected(self):
        """Each PC detects its own card size (12 GB on PC one, 16 GB on HBL)"""
        self.assertEqual(self.app.monitor.read().profile, "12gb")
        self.smi.total = 16376
        self.assertEqual(self.app.monitor.read().profile, "16gb")

    def test_missing_nvidia_smi_is_harmless(self):
        """Without nvidia-smi the readings are empty instead of crashing"""
        self.smi.broken = True
        self.assertIsNone(self.app.monitor.read().temp_c)


class WatchdogTests(unittest.TestCase):
    def test_plain_messages_with_fix_buttons(self):
        """Programs going down are explained in plain words with a fix button"""
        p = explain(ServiceDown("ComfyUI", "http://127.0.0.1:8188"))
        self.assertIn("Comfy Desktop", p.plain)
        self.assertEqual(p.fix, "open_comfy")
        self.assertEqual(explain(ServiceDown("Ollama", "x")).fix, "start_ollama")

    def test_missing_workflow_or_model_explained(self):
        """A missing workflow or model is explained, pointing to Models"""
        p = explain(FileNotFoundError(2, "No such file", "moss_txt2img.json"))
        self.assertEqual((p.code, p.fix), ("missing_file", "open_models"))

    def test_out_of_memory_recognised(self):
        """Out-of-memory errors are recognised and retried lighter"""
        self.assertTrue(explain(RuntimeError("CUDA error: out of memory")).retry_lighter)
        self.assertFalse(explain(ValueError("x")).retry_lighter)


if __name__ == "__main__":
    unittest.main()


class ComfyUpdateTests(AppTestCase):
    def test_an_update_is_noticed_checked_and_reported(self):
        """ComfyUI updating itself: the first look only remembers; a new version queues a check that looks for the
        nodes Vyru uses, draws one small made-up picture and writes a short report (nothing sent anywhere)"""
        from app import comfywatch
        self.assertIsNone(comfywatch.changed(self.app))          # first look: remembered
        self.assertIsNone(comfywatch.changed(self.app))          # nothing changed
        self.comfy.version = "0.9.1"
        self.app.runner._daily_at = self.app.runner._comfy_at = -1e9
        self.app.settings.set("backups", "off")
        self.app.runner._daily()
        [job] = [j for j in self.app.jobs.list() if j["title"] == "ComfyUI update check"]
        self.app.runner.run_next()
        job = self.app.jobs.get(job["id"])
        self.assertEqual(job["state"], "done", job.get("error_plain"))
        rep = comfywatch.latest_report(self.app.paths)
        text = open(rep["file"], encoding="utf-8").read()
        self.assertIn("standin → 0.9.1", text)
        self.assertIn("Small test picture", text)
        self.assertNotIn(str(self.app.paths.data / "comfy_change.json"), text)
        self.assertFalse((self.app.paths.data / "comfy_change.json").exists())

    def test_vyru_nodes_cover_its_graphs(self):
        from app import comfywatch
        used = comfywatch.vyru_nodes(self.app.paths)
        for node in ("KSampler", "IPAdapterAdvanced", "ControlNetApplyAdvanced", "CFGGuider"):
            self.assertIn(node, used)


class WaitInsteadOfFailTests(AppTestCase):
    """A job waits (and says why in the Queue) when ComfyUI is restarting or another program fills the card, and
    carries on by itself; it fails with a clear message only after waiting"""

    def flaky_block(self, error, times=1):
        from app.blocks import REGISTRY, Block
        calls = {"n": 0}

        def run(ctx, params):
            calls["n"] += 1
            if calls["n"] <= times:
                raise error
            return {"ok": True}
        REGISTRY["test.flaky"] = Block("test.flaky", "Flaky", "System", "light", None, "", run, 0, (), (), "built")
        self.addCleanup(REGISTRY.pop, "test.flaky", None)
        return calls

    def test_waits_for_comfyui_to_come_back(self):
        from unittest import mock
        from app.clients.http import ServiceDown
        from app.engine import jobs as J
        calls = self.flaky_block(ServiceDown("ComfyUI", "http://127.0.0.1:8188"))
        seen = []
        alive = iter([False, True])
        with mock.patch.object(self.app.comfy, "alive", side_effect=lambda: (seen.append(dict(self.app.runner.notes)), next(alive))[1]):
            with mock.patch.object(self.app.runner, "wait_service_s", 5):
                jid = self.app.jobs.create("made-up", steps("test.flaky"), "light")
                self.app.runner.poll = 0.01
                with mock.patch.object(self.app.runner._halt, "wait", return_value=False):
                    self.app.runner.run_next()
        self.assertEqual(self.app.jobs.get(jid)["state"], "done")
        self.assertEqual(calls["n"], 2)
        self.assertIn("carries on by itself", list(seen[0].values())[0])
        self.assertEqual(self.app.runner.notes, {})

    def test_gives_up_with_a_clear_message(self):
        from unittest import mock
        from app.clients.http import ServiceDown
        from app.engine import jobs as J
        self.flaky_block(ServiceDown("ComfyUI", "http://127.0.0.1:8188"), times=9)
        with mock.patch.object(self.app.comfy, "alive", return_value=False), mock.patch.object(self.app.runner, "wait_service_s", 0.05):
            jid = self.app.jobs.create("made-up", steps("test.flaky"), "light")
            with mock.patch.object(self.app.runner._halt, "wait", return_value=False):
                self.app.runner.run_next()
        job = self.app.jobs.get(jid)
        self.assertEqual(job["state"], "failed")
        self.assertIn("didn't answer for", job["error_plain"])

    def test_waits_for_room_on_the_card(self):
        from unittest import mock
        from app.engine.gpu import DoesNotFit
        calls = self.flaky_block(DoesNotFit(9000, 1200))
        self.smi.used = 11000          # another program holds most of the card
        free_later = iter([False, True])
        with mock.patch.object(self.app.runner, "_card_free", side_effect=lambda need: next(free_later)), \
                mock.patch.object(self.app.runner._halt, "wait", return_value=False):
            jid = self.app.jobs.create("made-up", steps("test.flaky"), "light")
            self.app.runner.run_next()
        self.assertEqual(self.app.jobs.get(jid)["state"], "done")
        self.assertEqual(calls["n"], 2)
