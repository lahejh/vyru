"""Start Vyru:  python -m app   (Vyru.bat does this with Vyru's private Python)."""
from __future__ import annotations

import sys as _sys

for _stream in (_sys.stdout, _sys.stderr):  # a Windows console without UTF-8 must never crash a run
    try:
        _stream.reconfigure(errors="replace")
    except (AttributeError, ValueError):
        pass

import os
import shutil
import subprocess
import sys
import time
import webbrowser

from .core import VyruApp
from .server import serve


def open_window(url: str) -> None:
    """Open Vyru in its own app window (Edge app mode, already on Windows); fall back to the browser."""
    for exe in (shutil.which("msedge"), r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
                r"C:\Program Files\Microsoft\Edge\Application\msedge.exe"):
        if exe and os.path.exists(exe):
            subprocess.Popen([exe, f"--app={url}", "--no-first-run"])
            return
    webbrowser.open(url)


def main(argv: list[str]) -> int:
    app = VyruApp()
    httpd = serve(app)
    port = httpd.server_address[1]
    url = f"http://127.0.0.1:{port}/"
    app.runner.start()
    print(f"Vyru is running at {url} (this PC only). Close this window to stop Vyru.")
    if "--no-window" not in argv:
        open_window(url)
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        pass
    finally:
        httpd.shutdown()
        app.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
