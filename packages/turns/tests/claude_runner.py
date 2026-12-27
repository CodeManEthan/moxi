"""A stand-in for the Claude runner and gate: reads the endpoint's lines and posts to its
`mod.sock`, as the two plugins do over the leg (`moxi_turns.claude_leg`)."""

from __future__ import annotations

import http.client
import itertools
import json
import os
import queue
import site
import sys
import threading

from moxi_turns import claude_leg as leg
from moxi_turns import unix_link


def python(source: str) -> list[str]:
    """The argv that runs `source` with this environment's packages. On Windows it runs
    the interpreter itself: there a virtual environment's `python.exe` is a launcher that
    keeps the interpreter as its child, a process between a test and the one it starts."""
    if sys.platform != "win32":
        return [sys.executable, "-c", source]
    dirs = site.getsitepackages()
    return [getattr(sys, "_base_executable", None) or sys.executable, "-c",
            f"import site\nfor d in {dirs!r}:\n    site.addsitedir(d)\n{source}"]

#: A line only a test writes, through the endpoint's own line writer: the runner's reader
#: parks on it until `resume()`, so the endpoint's next lines fill the pipe and block.
LINE_PAUSE = "test.pause"


class UnixHTTP(http.client.HTTPConnection):
    def __init__(self, path: str, timeout: float = 5.0):
        super().__init__("localhost", timeout=timeout)
        self.unix_path = path

    def connect(self) -> None:
        sock = unix_link.connect(self.unix_path, self.timeout)
        sock.settimeout(self.timeout)
        self.sock = sock


def post(sock_path: str, path: str, body: dict, timeout: float = 5.0) -> tuple[int, dict]:
    conn = UnixHTTP(sock_path, timeout)
    try:
        conn.request("POST", path, json.dumps(body), {"Content-Type": "application/json"})
        response = conn.getresponse()
        return response.status, json.loads(response.read() or b"{}")
    finally:
        conn.close()


class FakeRunner:
    """Reads the endpoint's lines from `stream` (a binary file); answers `live` lines
    itself from `agents` and `draft` unless `answer_live` is off (or with `live_answer`
    when set), and `agents` lines from `agent_list` (`$.agent.list()` as the engine gives
    it; None: unreadable)."""

    def __init__(self, stream):
        self.stream = stream
        self.first: dict | None = None
        self.lines: queue.Queue = queue.Queue()
        self.agents = 0
        self.draft = False
        self.agent_list: list | None = []
        self.reply_text: str | None = None
        self.answer_live = True
        #: The body a `live` line is answered with, in place of `agents` and `draft`.
        self.live_answer: dict | None = None
        #: Every `guards` line's table, in order; the hello's table is in `first`.
        self.tables: queue.Queue = queue.Queue()
        #: Every `guards` line whole, in order.
        self.guards_lines: queue.Queue = queue.Queue()
        self._seq = itertools.count(1)
        self._first = threading.Event()
        self.parked = threading.Event()
        self._resume = threading.Event()
        self.thread = threading.Thread(target=self._read, daemon=True)
        self.thread.start()

    def _read(self) -> None:
        for raw in iter(self.stream.readline, b""):
            line = json.loads(raw)
            if self.first is None:
                self.first = line
                self._first.set()
                continue
            if line.get("op") == LINE_PAUSE:
                self.parked.set()
                self._resume.wait()
                self.parked.clear()
                continue
            if line.get("op") == leg.LINE_GUARDS:
                self.tables.put(line["table"])
                self.guards_lines.put(line)
                continue
            if line.get("op") == leg.LINE_AGENTS:
                if self.answer_live:
                    threading.Thread(target=self.post, args=(leg.PATH_AGENTS, {
                        "ask": line["ask"], "entries": self.agent_list}),
                        daemon=True).start()
                continue
            if line.get("op") == leg.LINE_LIVE:
                if self.answer_live:
                    body = self.live_answer
                    if body is None:
                        body = {"agents": self.agents, "draft": self.draft}
                    threading.Thread(target=self.post, args=(leg.PATH_LIVE, {
                        "ask": line["ask"], **body}), daemon=True).start()
                continue
            if line.get("op") == leg.LINE_REPLY:
                if self.answer_live:
                    threading.Thread(target=self.post, args=(leg.PATH_REPLY, {
                        "ask": line["ask"], "text": self.reply_text}),
                        daemon=True).start()
                continue
            self.lines.put(line)

    def pause(self, lines: leg.LineWriter, timeout: float = 5.0) -> None:
        """Park the reader: the endpoint's lines after this one stay in the pipe."""
        self._resume.clear()
        assert lines.write({"op": LINE_PAUSE}), "the endpoint's line is closed"
        assert self.parked.wait(timeout), "the runner did not park"

    def resume(self) -> None:
        self._resume.set()

    def wait_first(self, timeout: float = 5.0) -> dict:
        assert self._first.wait(timeout), "no first line from the endpoint"
        return self.first

    @property
    def mod_sock(self) -> str:
        return self.wait_first()["mod_sock"]

    def next_line(self, timeout: float = 5.0) -> dict:
        return self.lines.get(timeout=timeout)

    def no_line(self, timeout: float = 0.3) -> bool:
        try:
            line = self.lines.get(timeout=timeout)
        except queue.Empty:
            return True
        self.lines.put(line)
        return False

    def post(self, path: str, body: dict, timeout: float = 5.0) -> dict:
        status, answer = post(self.mod_sock, path, body, timeout)
        assert status == 200, (status, answer)
        return answer

    def report(self, kind: str, *, seq: int | None = None, **fields) -> dict:
        return self.post(leg.PATH_REPORT, {"seq": next(self._seq) if seq is None else seq,
                                           "kind": kind, **fields})

    # The runner's reports, by name.

    def session(self, session_id: str, mod_version: str = "0.1.0",
                transcript_path: str | None = None, turn_id: str | None = None) -> dict:
        """The session report; `transcript_path` and `turn_id` as a runner loaded again in
        a running session sends what it kept."""
        kept = {} if transcript_path is None else {"transcript_path": transcript_path}
        if turn_id is not None:
            kept["turn_id"] = turn_id
        return self.report(leg.R_SESSION, session_id=session_id, mod_version=mod_version,
                           **kept)

    def turn_start(self, turn_id: str, *, prompted: bool | None = None) -> dict:
        """The turn.start report; `prompted` as a runner from 0.3.16 sends it."""
        kept = {} if prompted is None else {"prompted": prompted}
        return self.report(leg.R_TURN_START, turn_id=turn_id, **kept)

    def turn_complete(self, turn_id: str, reason: str = "answer",
                      *, is_aborted: bool = False, answer: str | None = None) -> dict:
        return self.report(leg.R_TURN_COMPLETE, turn_id=turn_id, reason=reason,
                           is_aborted=is_aborted, answer=answer)

    def close(self, delivery: str, end: str, reason: str | None = None) -> dict:
        return self.report(leg.R_SUBMIT_CLOSE, delivery=delivery, end=end, reason=reason)

    def bound(self, delivery: str, reason: str = "unsettled after 5000 ms with no turn open"
              ) -> dict:
        return self.report(leg.R_SUBMIT_BOUND, delivery=delivery, reason=reason)

    # The gate's ask, as a runner prompt enters.

    def enter(self, nonce: str, *, draft: bool = False, agents=0) -> dict:
        return self.post(leg.PATH_GATE_ENTRY, {"nonce": nonce, "draft": draft,
                                               "agents": agents})


def pipe_pair():
    """(read end as a binary file, write end as an unbuffered binary file)."""
    r, w = os.pipe()
    return os.fdopen(r, "rb"), os.fdopen(w, "wb", buffering=0)
