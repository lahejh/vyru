"""The graphics card between a test copy and your open Vyru (24 Nov 2026): a real check beside your open Vyru once ran
at the same time as your carry-on, which waited about 20 min for Gemma and failed. A test copy now waits while your Vyru runs
a job, holds the card while its own jobs run, and lets go between them; your Vyru starts nothing new meanwhile and says
so. Made-up jobs only."""
from __future__ import annotations

import shutil
import unittest
from unittest import mock

from app.core import VyruApp
from app.engine import cardclaim
from app.paths import SandboxPaths
from app.standins import FakeComfy, FakeOllama, FakeSmi
from tests.helpers import temp_root


class CardBetweenTestAndYours(unittest.TestCase):
    def setUp(self):
        self.root = temp_root()
        self.ollama, self.comfy = FakeOllama(), FakeComfy()
        urls = {"ollama_url": self.ollama.url, "comfy_url": self.comfy.url}
        self.yours = VyruApp(self.root, smi_runner=FakeSmi(), runner_poll=0.01, **urls)
        self.test = VyruApp(SandboxPaths(self.root / "logs" / "smalltests-1", self.root), smi_runner=FakeSmi(),
                            runner_poll=0.01, **urls)
        self.asks = mock.patch.object(cardclaim, "ASK_EVERY_S", 0)
        self.asks.start()

    def tearDown(self):
        self.asks.stop()
        self.test.close()
        self.yours.close()
        self.ollama.close()
        self.comfy.close()
        shutil.rmtree(self.root, ignore_errors=True)

    def made_up_job(self, app, title):
        return app.jobs.create(title, [{"name": "Wait", "block": "gemma.text", "params": {"prompt": "hi"}}], "light")

    def test_a_check_waits_for_your_job_then_holds_the_card(self):
        mine = self.made_up_job(self.yours, "Made-up carry-on of yours")
        self.yours.jobs.set(mine, state="running")
        claim = self.test.runner.claim
        self.assertFalse(claim.take())            # your carry-on is running: the check waits
        self.assertIsNone(self.test.runner.run_next())
        self.assertEqual(self.test.log.find("card_wait")[-1]["why"], "yours_running")
        self.yours.jobs.set(mine, state="done")
        self.assertTrue(claim.take())             # now it may
        self.assertTrue(cardclaim.held_by_test(self.yours.paths))
        self.assertFalse(cardclaim.held_by_test(self.test.paths))   # a test copy never waits for itself

    def test_your_vyru_starts_nothing_new_while_a_check_holds_the_card(self):
        self.assertTrue(self.test.runner.claim.take())
        queued = self.made_up_job(self.yours, "Made-up picture of yours")
        self.yours.runner.start_job(queued)
        self.yours.runner.tick(force=True)
        self.assertIn("test", self.yours.runner.pause_reasons)
        self.assertIsNone(self.yours.runner.run_next())
        self.assertEqual(self.yours.jobs.get(queued)["state"], "queued")
        self.assertEqual(self.yours.comfy and self.comfy.free_calls, 0)   # the check's models are left alone
        self.test.runner.run_next()               # the check's queue is empty: it lets go
        self.assertIsNone(self.test.runner.claim.lock)
        self.yours.runner.tick(force=True)
        self.assertNotIn("test", self.yours.runner.pause_reasons)
        self.assertEqual(self.yours.runner.run_next(), queued)
        self.assertEqual(self.yours.log.find("paused_test")[0]["event"], "paused_test")

    def test_the_check_runs_its_own_jobs_when_your_vyru_is_idle(self):
        jid = self.made_up_job(self.test, "Made-up check job")
        self.test.runner.start_job(jid)
        self.assertEqual(self.test.runner.run_next(), jid)
        self.assertEqual(self.test.jobs.get(jid)["state"], "done")
        self.assertTrue(self.test.log.find("card_claimed"))


if __name__ == "__main__":
    unittest.main()
