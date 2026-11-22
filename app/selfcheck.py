"""Self-check: runs every test and writes a plain log — what passed, what
failed and why. Runs after every change during the build, and from the
System screen later.

    python -m app.selfcheck
"""
from __future__ import annotations

import sys as _sys

for _stream in (_sys.stdout, _sys.stderr):  # a Windows console without UTF-8 must never crash a run
    try:
        _stream.reconfigure(errors="replace")
    except (AttributeError, ValueError):
        pass

import io
import sys
import time
import unittest
from pathlib import Path

from .paths import Paths


class _Result(unittest.TestResult):
    def __init__(self):
        super().__init__()
        self.records: list[tuple[str, str, str, str]] = []  # (part, description, status, why)

    @staticmethod
    def _describe(test) -> tuple[str, str]:
        module = sys.modules.get(type(test).__module__)
        part = ((module.__doc__ or type(test).__module__).strip().splitlines() or ["?"])[0].rstrip(".")
        doc = (test.shortDescription() or test.id().split(".")[-1].replace("_", " ")).rstrip(".")
        return part, doc

    @staticmethod
    def _why(err) -> str:
        """The first line, and the test's own explanation (the part after ' : ' that unittest adds), so a
        failure on another PC can be understood from the log alone."""
        import traceback
        exc = err[1]
        text = str(exc).strip().splitlines()
        first = (f"{type(exc).__name__}: {text[0]}" if text else type(exc).__name__)[:300]
        own = str(exc).rsplit(" : ", 1)[1].strip()[:1500] if " : " in str(exc) else ""
        if not isinstance(exc, AssertionError):   # a crash: where it happened
            tb = traceback.extract_tb(err[2])
            if tb:
                f = tb[-1]
                own = (own + f" [at {Path(f.filename).name}:{f.lineno} {f.name}]").strip()
        return first + (f" — {own}" if own else "")

    def addSuccess(self, test):
        super().addSuccess(test)
        self.records.append((*self._describe(test), "passed", ""))

    def addFailure(self, test, err):
        super().addFailure(test, err)
        self.records.append((*self._describe(test), "FAILED", self._why(err)))

    def addError(self, test, err):
        super().addError(test, err)
        self.records.append((*self._describe(test), "FAILED", "crashed — " + self._why(err)))

    def addSkip(self, test, reason):
        super().addSkip(test, reason)
        self.records.append((*self._describe(test), "skipped", reason))


def run_selfcheck(paths: Paths | None = None, pattern: str = "test_*.py", write: bool = True) -> dict:
    paths = paths or Paths()
    started = time.time()
    loader = unittest.TestLoader()
    if str(paths.root) not in sys.path:
        sys.path.insert(0, str(paths.root))
    suite = loader.discover(str(paths.tests), pattern=pattern, top_level_dir=str(paths.root))
    result = _Result()
    stderr, sys.stderr = sys.stderr, io.StringIO()  # keep test noise out of the console
    try:
        suite.run(result)
    finally:
        sys.stderr = stderr
    seconds = time.time() - started
    passed = sum(r[2] == "passed" for r in result.records)
    failed = [r for r in result.records if r[2] == "FAILED"]
    skipped = sum(r[2] == "skipped" for r in result.records)

    lines = [
        "Vyru self-check",
        time.strftime("Run: %Y-%m-%d %H:%M:%S"),
        f"Result: {passed} passed, {len(failed)} failed, {skipped} skipped ({seconds:.1f} s)",
        "Verdict: ALL PASSED" if not failed else "Verdict: SOMETHING FAILED — see below",
        "",
    ]
    if failed:
        lines.append("FAILED")
        for part, desc, _, why in failed:
            lines += [f"  [{part}] {desc}", f"      why: {why}"]
        lines.append("")
    lines.append("BY PART")
    parts: dict[str, list] = {}
    for rec in result.records:
        parts.setdefault(rec[0], []).append(rec)
    for part in sorted(parts):
        recs = parts[part]
        ok = sum(r[2] == "passed" for r in recs)
        lines.append(f"  {part}: {ok}/{len(recs)} passed")
        for _, desc, status, why in sorted(recs, key=lambda r: r[1]):
            mark = {"passed": "ok  ", "FAILED": "FAIL", "skipped": "skip"}[status]
            lines.append(f"    {mark} {desc}" + (f" ({why})" if status == "skipped" else ""))
    text = "\n".join(lines) + "\n"
    log_path = None
    if write:
        paths.logs.mkdir(parents=True, exist_ok=True)
        log_path = paths.logs / time.strftime("selfcheck-%Y%m%d-%H%M%S.txt")
        log_path.write_text(text, encoding="utf-8")
    return {"passed": passed, "failed": len(failed), "skipped": skipped, "seconds": round(seconds, 1),
            "log": str(log_path) if log_path else None, "text": text}


def main() -> int:
    out = run_selfcheck()
    print(out["text"])
    if out["log"]:
        print(f"Log written to {out['log']}")
    return 1 if out["failed"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
