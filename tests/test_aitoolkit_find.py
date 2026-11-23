"""Finding AI Toolkit on this PC — read-only, folder names only."""
import json
import subprocess
import tempfile
import unittest
from pathlib import Path

from app import aitoolkit_find as f


class FindTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())

    def make(self, rel):
        d = self.root / rel
        (d / "toolkit").mkdir(parents=True)
        (d / "run.py").write_text("# stand-in", encoding="utf-8")
        return d

    def test_found_by_its_own_files_and_never_inside_the_manhwa_library(self):
        """AI Toolkit is found by run.py beside its toolkit folder; Documents\\Manhwa Library is never entered"""
        want = self.make("AI/ai-toolkit")
        self.make("Documents/Manhwa Library/ai-toolkit")
        (self.root / "Documents" / "notes").mkdir(parents=True)
        self.assertEqual(f.search([self.root]), [want])

    def test_describe_reads_versions_without_starting_it(self):
        """Its Python's package versions come from the package list (torch is not imported), and its git version"""
        d = self.make("ai-toolkit")
        py = d / "venv" / "Scripts" / "python.exe"
        py.parent.mkdir(parents=True)
        py.write_text("", encoding="utf-8")
        (d / ".git" / "refs" / "heads").mkdir(parents=True)
        (d / ".git" / "HEAD").write_text("ref: refs/heads/main\n", encoding="utf-8")
        (d / ".git" / "refs" / "heads" / "main").write_text("0123456789abcdef\n", encoding="utf-8")
        calls = []

        def runner(cmd, **kw):
            calls.append(cmd)
            return subprocess.CompletedProcess(cmd, 0, json.dumps({"torch": "2.7.0+cu128"}), "")
        info = f.describe(d, runner=runner)
        self.assertEqual((info["python"], info["packages"], info["git"]), (str(py), {"torch": "2.7.0+cu128"}, "0123456789"))
        self.assertNotIn("import torch", calls[0][-1])
