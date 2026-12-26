"""A stand-in for a browser in browsers' open tests: no window, no network.

Run as `python fake_browser.py --user-data-dir=STORE ...`. It writes what it was
started with, its arguments and environment, to `STORE/fake-browser.json`, then takes
the store as a browser does: on Windows it holds `lockfile` open, elsewhere it links
`SingletonLock` to `<host>-<pid>`. With `--remote-debugging-port` it serves a tiny
DevTools socket on a port of its own and writes `DevToolsActivePort` naming it: it answers
every command with an empty result, sends one page's `Target.attachedToTarget` on the
browser's `Target.setAutoAttach`, and appends each command it gets to
`STORE/fake-devtools.jsonl`. Then it waits to be ended, and on SIGTERM gives up its lock.

`FAKE_BROWSER_MODE` changes that: `exit` ends at once with code 7, as a browser that
hands its page to another already holding the store does; `silent` never gets ready.
"""

from __future__ import annotations

import json
import os
import signal
import socket
import sys
import threading
import time
from pathlib import Path

#: The browser-level socket's path, as `DevToolsActivePort` names it.
SOCKET_PATH = "/devtools/browser/fake"


def serve_devtools(store: Path) -> int:
    """Serve the stand-in DevTools socket in a thread; returns its port."""
    from websockets.sync.server import serve

    log = store / "fake-devtools.jsonl"

    def answer(conn):
        for text in conn:
            message = json.loads(text)
            with log.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(message) + "\n")
            conn.send(json.dumps({"id": message["id"], "result": {},
                                  **({"sessionId": message["sessionId"]}
                                     if "sessionId" in message else {})}))
            if message.get("method") == "Target.setAutoAttach" and "sessionId" not in message:
                conn.send(json.dumps({"method": "Target.attachedToTarget", "params": {
                    "sessionId": "S1", "waitingForDebugger": True, "targetInfo": {
                        "targetId": "T1", "type": "page", "url": "about:blank"}}}))

    server = serve(answer, "127.0.0.1", 0, compression=None)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server.socket.getsockname()[1]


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
            port = serve_devtools(store)
            (store / "DevToolsActivePort").write_text(f"{port}\n{SOCKET_PATH}\n",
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
