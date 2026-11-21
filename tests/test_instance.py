"""One Vyru at a time: a second start opens the running one instead of sharing the queue."""
import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from app import __main__ as vyru_main
from app.instance import InstanceLock
from tests.helpers import temp_root


class InstanceLockTests(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp(prefix="vyru-lock-"))

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def test_second_copy_is_refused_until_the_first_ends(self):
        """While one Vyru holds the folder a second one can't; once it ends the folder is free again"""
        first, second = InstanceLock(self.dir / "vyru.lock"), InstanceLock(self.dir / "vyru.lock")
        self.assertTrue(first.acquire())
        self.assertFalse(second.acquire())
        first.release()
        self.assertTrue(second.acquire())
        second.release()

    def test_other_folders_are_separate(self):
        """Tests and sandboxes in other folders don't block each other"""
        with InstanceLock(self.dir / "a" / "vyru.lock") as a, InstanceLock(self.dir / "b" / "vyru.lock") as b:
            self.assertTrue(a.acquire() and b.acquire())


class SecondStartTests(unittest.TestCase):
    def test_second_start_opens_the_running_vyru(self):
        """Starting Vyru while it runs opens its window and starts nothing (no second queue)"""
        root = temp_root()
        try:
            with mock.patch.dict(os.environ, {"VYRU_ROOT": str(root)}):
                from app.paths import Paths
                held = InstanceLock(Paths().ensure().data / "vyru.lock")
                self.assertTrue(held.acquire())
                with mock.patch.object(vyru_main, "VyruApp") as made, \
                        mock.patch.object(vyru_main, "open_window") as opened:
                    self.assertEqual(vyru_main.main([]), 0)
                made.assert_not_called()
                opened.assert_called_once()
                self.assertIn("127.0.0.1", opened.call_args[0][0])
                held.release()
        finally:
            shutil.rmtree(root, ignore_errors=True)
