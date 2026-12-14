"""The handlers of turns' page, and the feed that carries the live list to its stream.

One `pagereader.Reader` per page server keeps the list. It starts on the page's first read
or subscribe and runs until the page server stops: its scans, watches and timed reads are
not a request, a stream or a busy hold, so they never delay loopback's idle exit, and that
exit is what stops them when no one has looked for the page's idle time. At process exit
every watch is closed.

- `GET /api/sessions` waits, on its worker thread, at most `FIRST_S` seconds for the
  reader's first scan and the first read of each session it found, then answers the list
  as it stands with the server's `now`. Later reads answer at once.
- `GET /api/shells` asks the matching live Codex endpoint for its in-memory running
  shell tails. A missing, mismatched, incapable or unreadable endpoint answers an empty,
  complete list.
- `GET /api/events` streams the `sessions` topic. Each change the reader reports asks the
  topic's `Snapshot` for one rebuild, which publishes only when the list differs from the
  last one sent; the first value goes out once the first scan has finished.

Like `page`, this module reaches loopback only through `moxi.modules.load`.
"""

from __future__ import annotations

import asyncio
import atexit
import logging
import math
import threading
import time
from typing import Any

from moxi import modules

from . import client
from .page import TOPIC
from .pagereader import Reader

_ui = modules.load("ui", interface=3)
if not _ui.ok:
    raise ImportError(f"turns' page needs the ui module: {_ui.reason}")
lb = _ui.api.loopback

#: The longest the page's first read waits for the first scan and reads, in seconds.
FIRST_S = 5.0

log = logging.getLogger("moxi.turns.page")

_reader_lock = threading.Lock()
_reader_now: Reader | None = None


def _reader() -> Reader:
    """The page server's one reader, started on first use."""
    global _reader_now
    with _reader_lock:
        if _reader_now is None:
            _reader_now = Reader()
            _reader_now.start()
        return _reader_now


@atexit.register
def _stop_reader() -> None:
    with _reader_lock:
        reader = _reader_now
    if reader is not None:
        reader.stop()


def sessions(call: Any) -> dict[str, Any]:
    """`GET /api/sessions`: the list now, with the server's `now`."""
    reader = _reader()
    reader.wait_first(FIRST_S)
    return {"now": time.time(), **_named(reader.value())}


def _named(value: dict[str, Any]) -> dict[str, Any]:
    from moxi.harnesses import display_name

    names = dict.fromkeys(row["harness"] for row in value["sessions"])
    return {**value, "harness_names": {name: display_name(name) for name in names}}


def shells(call: Any) -> dict[str, Any]:
    """`GET /api/shells`: running Codex shell tails for one exact live session."""
    empty = {"entries": [], "complete": True}
    session = None
    try:
        session = client.find(session_id=call.query["session"])
        if (session is None or session.harness != call.query["harness"]
                or session.session_id != call.query["session"]
                or "shells" not in session.capabilities):
            return empty
        answer = session.shells()
        return {"entries": answer["entries"], "complete": answer["complete"]}
    except Exception as exc:  # noqa: BLE001 - a page read never exposes endpoint failure
        log.debug("turns' page could not read shell tails: %s", exc, exc_info=exc)
        return empty
    finally:
        if session is not None:
            session.close()


def hooks(call: Any) -> dict[str, Any]:
    """`GET /api/hooks?harness=&session_id=&since=`: kept results for one session."""
    from . import hookresults

    harness = call.query.get("harness")
    session_id = call.query.get("session_id")
    if not isinstance(harness, str) or not isinstance(session_id, str) or not session_id:
        return {"records": []}
    raw_since = call.query.get("since")
    since = None
    if raw_since is not None:
        try:
            since = float(raw_since)
        except (TypeError, ValueError):
            return {"records": []}
        if not math.isfinite(since):
            return {"records": []}
    return {"records": hookresults.read(harness, session_id, since=since)}


async def events(call: Any) -> Any:
    """`GET /api/events`: the stream over the `sessions` topic."""
    return call.stream(_feed().topics)


class _Feed:
    """The topic, its Snapshot and the task that rebuilds it, on one event loop."""

    def __init__(self, loop: asyncio.AbstractEventLoop, reader: Reader):
        self.loop = loop
        self.reader = reader
        self.topics = lb.Topics(TOPIC)
        self.snapshot = lb.Snapshot(self._gather, self.topics, TOPIC)
        self.kick = asyncio.Event()
        self.kick.set()
        self.task = loop.create_task(self._run(), name="turns sessions feed")
        reader.listen(self._on_changed)

    async def _gather(self) -> dict[str, Any]:
        # The reader's lock is held only while rows are copied, so this runs on the loop.
        return _named(self.reader.value())

    def _on_changed(self) -> None:
        # From a reader thread.
        try:
            self.loop.call_soon_threadsafe(self.kick.set)
        except RuntimeError:
            # This feed's loop has closed; its streams are gone with it.
            self.reader.unlisten(self._on_changed)

    async def _run(self) -> None:
        while True:
            await self.kick.wait()
            self.kick.clear()
            if not self.reader.listed:
                continue
            try:
                await self.snapshot.on_changed()
            except Exception as exc:  # noqa: BLE001 - the next change rebuilds again
                log.warning("turns' page could not rebuild its topic: %s", exc, exc_info=exc)


_feed_now: _Feed | None = None


def _feed() -> _Feed:
    # A page server runs one loop for its life; a loop of its own per in-process test
    # gets a fresh feed, since a task and its Snapshot belong to one loop.
    global _feed_now
    loop = asyncio.get_running_loop()
    if _feed_now is None or _feed_now.loop is not loop:
        if _feed_now is not None:
            _feed_now.reader.unlisten(_feed_now._on_changed)
        _feed_now = _Feed(loop, _reader())
    return _feed_now


__all__ = [
    # keep-sorted start
    "FIRST_S",
    "events",
    "hooks",
    "sessions",
    "shells",
    # keep-sorted end
]
