"""Engine room — riding out a busy ComfyUI, and never loading Gemma on top of a stuck one."""
from __future__ import annotations

import unittest
from unittest import mock

from app.clients.comfy import ComfyClient
from app.clients.http import ServiceDown
from app.engine.gpu import GpuMonitor, GpuScheduler, HandoverFailed
from app.engine.watchdog import explain
from app.standins import FakeSmi


class BusyComfyTests(unittest.TestCase):
    def test_a_short_silence_is_ridden_out(self):
        """ComfyUI going quiet for a moment while it works doesn't stop the job; a long silence does"""
        c = ComfyClient("http://127.0.0.1:9", patience=5)
        done = {"status": {"status_str": "success", "completed": True}, "outputs": {}}
        down = ServiceDown("ComfyUI", c.base, "timeout")
        with mock.patch.object(c, "history", side_effect=[down, down, done]), mock.patch("time.sleep"):
            self.assertEqual(c.wait("x", poll=0.01), done)
        c.patience = 0
        with mock.patch.object(c, "history", side_effect=down), mock.patch("time.sleep"):
            with self.assertRaises(ServiceDown):
                c.wait("x", poll=0.01)


class StuckComfyHandoverTests(unittest.TestCase):
    def setUp(self):
        self.smi = FakeSmi(used=11400)
        self.comfy = mock.Mock()
        self.comfy.free.side_effect = ServiceDown("ComfyUI", "http://127.0.0.1:8188", "timeout")
        self.ollama = mock.Mock()
        self.ollama.unload_all.return_value = True
        self.gpu = GpuScheduler(GpuMonitor(self.smi), self.ollama, self.comfy, confirm_timeout=0.01)

    def test_gemma_never_loads_on_top_of_a_stuck_comfyui(self):
        """If ComfyUI stops answering while it still fills the card, Gemma waits, then the job says what to do"""
        with mock.patch("time.sleep"):
            with self.assertRaises(HandoverFailed) as cm:
                self.gpu.acquire("gemma")
        self.assertIn("Close and reopen Comfy Desktop", explain(cm.exception).plain)

    def test_closed_comfyui_with_an_empty_card_is_fine(self):
        """A closed ComfyUI with nothing on the card hands over at once"""
        self.smi.used = 900
        self.gpu.acquire("gemma")
        self.assertEqual(self.gpu.holder, "gemma")
