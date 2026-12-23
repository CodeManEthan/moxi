"""A stand-in for a browser in browsers' open tests: no window, no network.

Run as `python fake_browser.py --user-data-dir=STORE ...`. It writes what it was
started with, its arguments and environment, to `STORE/fake-browser.json`, then takes
the store as a browser does: on Windows it holds `lockfile` open, elsewhere it links
`SingletonLock` to `<host>-<pid>`. With `--remote-debugging-port` it writes
`DevToolsActivePort`. Then it waits to be ended, and on SIGTERM gives up its lock.

`FAKE_BROWSER_MODE` changes that: `exit` ends at once with code 7, as a browser that
hands its page to another already holding the store does; `silent` never gets ready.
"""

from __future__ import annotations

import json
import os
import signal
import socket
import sys
import time
from pathlib import Path

PORT = 39217


def main() -> int:
    words = sys.argv[1:]
    store = Path(next(word.partition("=")[2] for word in words
                      if word.startswith("--user-data-dir=")))
    mode = os.environ.get("FAKE_BROWSER_MODE", "")
    store.mkdir(parents=True, exist_ok=True)
    (store / "fake-browser.json").write_text(json.dumps(
        {"argv": words, "env": dict(os.environ), "pid": os.getpid()}), encoding="utf-8")
    if mode == "exit":
        return 7
    held = None
    link = store / "SingletonLock"
    if mode != "silent":
        if sys.platform == "win32":
            held = open(store / "lockfile", "w")  # noqa: SIM115 - held while it runs
        else:
            os.symlink(f"{socket.gethostname()}-{os.getpid()}", link)
        if any(word.startswith("--remote-debugging-port") for word in words):
            (store / "DevToolsActivePort").write_text(f"{PORT}\n/devtools/browser/fake\n",
                                                     encoding="utf-8")

    def ended(signum, frame):
        if os.path.lexists(link):
            link.unlink()
        sys.exit(0)

    signal.signal(signal.SIGTERM, ended)
    try:
        while True:
            time.sleep(0.1)
    finally:
        if held is not None:
            held.close()


if __name__ == "__main__":
    sys.exit(main())
