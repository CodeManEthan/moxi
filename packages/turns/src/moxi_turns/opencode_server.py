"""One `opencode serve` per OpenCode host, and the HTTP and event-stream client for it.

    opencode serve --hostname 127.0.0.1 --port 0 --print-logs --log-level INFO

Measured on OpenCode 1.18.34, and each one a rule here:

  * **One server per host.** A session's tools run in the server's own process, so the
    agent's shell inherits the environment the SERVER was started with; a server shared
    between launches would give every session the environment of whoever started it.
  * **Loopback, named, with a password.** The address is given explicitly, and the
    server is started with a per-launch password (`OPENCODE_SERVER_PASSWORD`, HTTP basic
    auth, user `opencode`) that the host holds in memory. Without one, any local process
    can post prompts into the session. The password sits in the server's environment,
    which any process of the same user can read: it keeps out other users and web pages,
    not the same user.
  * **The address comes from the server.** `--port 0` lets the server choose, and it
    says where it listens on its log (`opencode server listening on http://...`).
  * **The log is read, and drained, continuously.** A pipe nobody drains would stall the
    server's logging. Each line goes to `on_line` (the host logs it at debug level),
    with the host's password, and the token of the Basic header made from it, replaced
    by `***`, and the last 20 are kept (`last_lines`, masked again as one text, so a
    password cut by a line's end is masked too) for a server that ends before it
    listens. A server that ended is read to the end of its pipe before its last lines
    are shown, within `DRAIN_WAIT`.
  * **The server never outlives the host**, by any death, on Linux, macOS and Windows:
    it is started by `moxi.proc.tie`, which on Linux and macOS hands it to a watchdog
    that knows the server and its descendants by pid and start time, and on Windows
    starts it in a job that ends with the host. `Server` keeps that lifeline for as long
    as the server may run; a tie that can't be made leaves no server running and raises
    `OSError`. A stop asks first (SIGTERM to the server's own process group on Linux and
    macOS, `moxi.proc.end_tree` on Windows, which has none), waits its grace, and then
    always closes the lifeline, also when the first process, a wrapper perhaps, has
    exited already: what it started ends with it. With `wait`, the stop returns once
    the last server and its descendants are gone, or after `GONE_WAIT`, logged: on
    Windows once each process its job held is gone (`moxi._win.Job.end`, which holds a
    handle on each from before it terminates the job), and only then is the job closed,
    since terminating or closing a job only starts its processes' ending.
"""

from __future__ import annotations

import base64
import collections
import contextlib
import http.client
import json
import logging
import os
import re
import signal
import socket
import subprocess
import threading
import time
from pathlib import Path
from urllib.parse import urlsplit

from .procs import TERM_GRACE

log = logging.getLogger("moxi.turns.opencode.server")

#: How long the server may take to say where it listens.
LISTEN_WAIT = 60.0
#: How many of the server's last log lines `Server` keeps, for a server that ends before
#: it listens.
LAST_LINES = 20
#: The server environment variables that hold the host's password, masked in every line
#: the server prints.
PASSWORD_ENVS = ("OPENCODE_PASSWORD", "OPENCODE_SERVER_PASSWORD")
#: What a password is replaced by.
MASK = "***"
#: The HTTP user OpenCode's basic auth expects.
USERNAME = "opencode"
#: How long the reading of an ended server's output may take before its last lines are
#: shown.
DRAIN_WAIT = 2.0
#: How long a stop that waits gives the server and its descendants to be gone after the
#: lifeline closed: the watchdog's TERM, its two seconds, and its KILL; on Windows, the
#: ending of the job's processes.
GONE_WAIT = 10.0
#: How long one request may take before it counts as unanswered.
REQUEST_TIMEOUT = 10.0
#: How long the launch's session request, the first a server takes, may take while the
#: server runs. With a plugin in its config OpenCode installs the plugin's packages
#: before it answers it (1.19.6: 60 MB, one to two minutes measured), so the bound fits
#: a slow network.
FIRST_START_WAIT_S = 900.0
#: How long that request may take before the host says in its terminal what it waits for.
FIRST_START_SAY_S = 5.0
#: The longest an event stream may stay silent before it counts as cut. The server sends
#: `server.heartbeat` every 10 s (measured on 1.18.34, also while a tool runs), so this
#: is three heartbeats.
SILENCE = 30.0

LISTENING = re.compile(r"listening on (http://[0-9A-Za-z.:\[\]-]+)")


def serve_argv(binary: str) -> list:
    """OpenCode 1's serve argv (`opencode_wire.Wire1.serve_argv`)."""
    from .opencode_wire import Wire1

    return Wire1.serve_argv(binary)


class Unreachable(OSError):
    """The request never reached the server: nothing was sent."""


class NoAnswer(OSError):
    """The request was sent and no answer came: the server may have acted on it."""


class Server:
    """One supervised `opencode serve` child. `start`, `alive`, `stop`, and the log.
    `argv` is the wire's serve argv, OpenCode 1's (`serve_argv`) when not given."""

    def __init__(self, binary: str, *, env: dict, cwd: str, log_path=None, on_line=None,
                 argv: list | None = None):
        self.binary = binary
        self.argv = list(argv) if argv is not None else serve_argv(binary)
        secrets = [env[name] for name in PASSWORD_ENVS if env.get(name)]
        # The Basic header's token too: `Http` sends it on every request.
        secrets += [base64.b64encode(f"{USERNAME}:{secret}".encode()).decode()
                    for secret in secrets]
        self._secrets = sorted(set(secrets), key=len, reverse=True)
        # A secret with a line's end anywhere in it, for the kept lines read as one text.
        self._split = [re.compile("(?:\r?\n)?".join(map(re.escape, secret)))
                       for secret in self._secrets]
        #: The last `LAST_LINES` lines the server printed, each masked; `last_lines`
        #: shows them masked as one text.
        self._last: collections.deque = collections.deque(maxlen=LAST_LINES)
        self.env = env
        self.cwd = cwd
        self.log_path = Path(log_path) if log_path else None
        self.on_line = on_line
        self.process: subprocess.Popen | None = None
        self.url: str | None = None
        self.starts = 0
        self._listening = threading.Event()
        self._drained: threading.Thread | None = None
        #: The last server's lifeline and first process, kept until a stop closed it.
        self._tied: subprocess.Popen | None = None

    def start(self) -> "Server":
        """Start the server tied to this process; `OSError` when it can't be started or
        tied, and then none runs."""
        from moxi import proc as moxi_proc

        self.url = None
        self._listening.clear()
        self._last.clear()
        self.process = moxi_proc.tie(
            self.argv, cwd=self.cwd, env=self.env, stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, start_new_session=True)
        self._tied = self.process
        self.starts += 1
        log.info("spawned opencode server pid=%s (start #%d)", self.process.pid,
                 self.starts)
        self._drained = threading.Thread(target=self._drain, args=(self.process,),
                                         daemon=True)
        self._drained.start()
        return self

    @property
    def last_lines(self) -> list:
        """The last `LAST_LINES` lines the server printed, masked as one text."""
        text = "\n".join(self._last)
        for pattern in self._split:
            text = pattern.sub(MASK, text)
        return text.splitlines()

    def _drain(self, proc: subprocess.Popen) -> None:
        sink = self.log_path.open("ab") if self.log_path else None
        try:
            for raw in proc.stdout:
                line = self.mask(raw.decode(errors="replace"))
                if sink is not None:
                    sink.write(line.encode())
                    sink.flush()
                if proc is self.process:
                    self._last.append(line.rstrip("\r\n"))
                if self.url is None and proc is self.process:
                    m = LISTENING.search(line)
                    if m:
                        self.url = m.group(1).rstrip("/")
                        self._listening.set()
                if self.on_line is not None:
                    try:
                        self.on_line(line)
                    except Exception:                       # noqa: BLE001
                        log.exception("a server log line could not be read")
        finally:
            if sink is not None:
                sink.close()

    def mask(self, text: str) -> str:
        """`text` with the host's password replaced by `MASK`."""
        for secret in self._secrets:
            text = text.replace(secret, MASK)
        return text

    def wait_listening(self, timeout: float = LISTEN_WAIT) -> str | None:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if self._listening.wait(0.05):
                return self.url
            if not self.alive:
                # Its last lines are read to the end of the pipe before they are shown.
                drained = self._drained
                if drained is not None:
                    drained.join(DRAIN_WAIT)
                return None
        return self.url

    @property
    def alive(self) -> bool:
        return self.process is not None and self.process.poll() is None

    @property
    def returncode(self):
        return None if self.process is None else self.process.poll()

    def stop(self, grace: float = TERM_GRACE, *, wait: bool = False) -> None:
        """Ask the server to end, give it `grace`, then close its lifeline, which ends
        it and every descendant, also when the first process has exited already. With
        `wait`, return once they are gone, or after `GONE_WAIT`, logged."""
        proc, self.process = self.process, None
        tied, self._tied = self._tied, None
        if proc is not None and proc.poll() is None and not hasattr(os, "killpg"):
            from moxi import proc as moxi_proc

            found = moxi_proc.identity(proc.pid)
            if found is not None:
                moxi_proc.end_tree(found, grace_s=grace)
            with contextlib.suppress(subprocess.TimeoutExpired):
                proc.wait(timeout=grace)
        elif proc is not None and hasattr(os, "killpg"):
            # The group, also when its leader is gone: what it started may still run.
            with contextlib.suppress(OSError, ProcessLookupError):
                os.killpg(proc.pid, signal.SIGTERM)
            with contextlib.suppress(subprocess.TimeoutExpired):
                proc.wait(timeout=grace)
        if tied is not None:
            _untie(tied, wait=wait)


def _untie(proc: subprocess.Popen, *, wait: bool) -> None:
    """Close `proc`'s lifeline: its watchdog (Linux, macOS) or its job (Windows) ends
    what is left of it. With `wait`, until that is done, within `GONE_WAIT`."""
    lifeline = getattr(proc, "lifeline", None)
    if wait and getattr(proc, "watchdog", None) is None and _is_job(lifeline):
        _end_job(proc, lifeline)
        return
    if lifeline is not None:
        with contextlib.suppress(OSError, ValueError):
            lifeline.close()
    if not wait:
        return
    watchdog = getattr(proc, "watchdog", None)
    try:
        if watchdog is not None:
            watchdog.wait(timeout=GONE_WAIT)     # it exits once none is left
        proc.wait(timeout=GONE_WAIT)
    except subprocess.TimeoutExpired:
        _not_gone(proc)


def _is_job(lifeline) -> bool:
    """Whether `lifeline` is a Windows job that can be ended and waited for until its
    processes are gone (`moxi._win.Job`), and not only closed."""
    return all(callable(getattr(lifeline, name, None)) for name in ("end", "terminate"))


def _end_job(proc: subprocess.Popen, job) -> None:
    """End `job`, the Windows job `proc` was started in, and return once every process
    it held is gone, or after `GONE_WAIT`, logged; then close it. Closing a job, or
    terminating it, only starts its processes' ending, so `job.end` holds a handle on
    each from before its terminate and waits on those. A process it may not open counts
    as not gone. Whatever goes wrong while it ends, the job is closed, and the stop
    waits for `proc` alone, within what is left of `GONE_WAIT`."""
    deadline = time.monotonic() + GONE_WAIT
    emptied: bool | None = None         # None: the job could not be asked
    try:
        ended = job.end(GONE_WAIT)
        if ended.error is not None:
            raise ended.error
        emptied = not ended.left and not ended.unopened
    except (OSError, ValueError) as exc:
        emptied = None
        log.warning("could not read whether the last opencode server (pid %s) and what "
                    "it started are gone: %s", proc.pid, exc)
    finally:
        with contextlib.suppress(OSError, ValueError):
            job.close()
    try:
        proc.wait(timeout=max(deadline - time.monotonic(), 0.0))
    except subprocess.TimeoutExpired:
        emptied = False
    if emptied is False:
        _not_gone(proc)


def _not_gone(proc: subprocess.Popen) -> None:
    log.warning("the last opencode server (pid %s) or what it started was not gone "
                "within %gs; the next one starts all the same", proc.pid, GONE_WAIT)


class Http:
    """Requests to one server, with its password. Every answer is (status, body)."""

    def __init__(self, url: str, password: str | None, timeout: float | None = None):
        parts = urlsplit(url)
        self.url = url
        self.host = parts.hostname or "127.0.0.1"
        self.port = parts.port or 80
        self.password = password
        self.timeout = REQUEST_TIMEOUT if timeout is None else timeout

    def headers(self) -> dict:
        h = {"content-type": "application/json", "accept": "application/json"}
        if self.password:
            token = base64.b64encode(f"{USERNAME}:{self.password}".encode()).decode()
            h["authorization"] = f"Basic {token}"
        return h

    def connect(self, timeout: float | None = None) -> http.client.HTTPConnection:
        conn = http.client.HTTPConnection(self.host, self.port,
                                          timeout=timeout or self.timeout)
        try:
            conn.connect()
        except OSError as exc:
            conn.close()
            raise Unreachable(f"{self.url}: {exc}") from exc
        return conn

    def request(self, method: str, path: str, body=None,
                timeout: float | None = None) -> tuple:
        """`Unreachable` when nothing was sent, `NoAnswer` when it was sent and no
        answer came."""
        conn = self.connect(timeout)
        try:
            data = None if body is None else json.dumps(body).encode()
            try:
                conn.request(method, path, body=data, headers=self.headers())
                resp = conn.getresponse()
                return resp.status, resp.read().decode(errors="replace")
            except (OSError, http.client.HTTPException) as exc:
                raise NoAnswer(f"{method} {path}: {exc}") from exc
        finally:
            conn.close()

    def json(self, method: str, path: str, body=None, timeout: float | None = None):
        """(status, the decoded body or None)."""
        status, raw = self.request(method, path, body, timeout)
        try:
            return status, (json.loads(raw) if raw else None)
        except ValueError:
            return status, None


class EventStream:
    """`GET /event`, read on its own thread. Every event goes to `on_event`; the end of
    the stream, for any reason, goes once to `on_close`. A stream that sends nothing,
    not even a heartbeat, for `silence` seconds is closed as cut. `path` is the wire's
    event route."""

    def __init__(self, http_client: Http, *, on_event, on_close, silence: float = SILENCE,
                 path: str = "/event"):
        self.http = http_client
        self.path = path
        self.on_event = on_event
        self.on_close = on_close
        self.silence = silence
        self.connected = threading.Event()
        self.closed = threading.Event()
        self.reason: str | None = None
        self._conn = None
        self._sock = None

    def start(self, timeout: float = REQUEST_TIMEOUT) -> "EventStream":
        """Open the stream; raises `Unreachable`/`NoAnswer`, or `NoAnswer` for any
        answer but 200."""
        conn = self.http.connect(timeout)
        try:
            conn.request("GET", self.path, headers=dict(self.http.headers(),
                                                       accept="text/event-stream"))
            # Set before the response is read: the response keeps this socket, and
            # every read on it then gives up after `silence` seconds with nothing.
            sock = conn.sock
            if sock is not None:
                sock.settimeout(self.silence)
            resp = conn.getresponse()
        except (OSError, http.client.HTTPException) as exc:
            conn.close()
            raise NoAnswer(f"GET {self.path}: {exc}") from exc
        if resp.status != 200:
            conn.close()
            raise NoAnswer(f"GET {self.path} answered {resp.status}")
        self._conn = conn
        self._sock = sock
        self.connected.set()
        threading.Thread(target=self._read, args=(resp,), daemon=True).start()
        return self

    def _read(self, resp) -> None:
        reason = "the server closed the event stream"
        try:
            while True:
                try:
                    raw = resp.readline()
                except socket.timeout:
                    reason = f"no event for {self.silence:g}s"
                    break
                if not raw:
                    break
                line = raw.decode(errors="replace").rstrip("\r\n")
                if not line.startswith("data:"):
                    continue
                try:
                    event = json.loads(line[5:].strip())
                except ValueError:
                    continue
                if isinstance(event, dict):
                    try:
                        self.on_event(event)
                    except Exception:                       # noqa: BLE001
                        log.exception("an event could not be handled")
        except Exception as exc:                              # noqa: BLE001
            # A close from another thread can leave http.client half torn down, and
            # what it raises then is not always an OSError. Either way the stream ended.
            reason = self.reason or f"the event stream failed: {exc!r}"
        finally:
            self.close(reason)

    def close(self, reason: str = "closed by the host") -> None:
        if self.closed.is_set():
            return
        self.closed.set()
        self.connected.clear()
        self.reason = reason
        conn, self._conn = self._conn, None
        sock, self._sock = self._sock, None
        if sock is not None:
            with contextlib.suppress(OSError):
                sock.shutdown(socket.SHUT_RDWR)   # the reader's next read ends at once
        if conn is not None:
            with contextlib.suppress(OSError):
                conn.close()
        try:
            self.on_close(reason)
        except Exception:                                   # noqa: BLE001
            log.exception("the stream's close could not be handled")


__all__ = [
    "DRAIN_WAIT",
    "EventStream",
    "FIRST_START_SAY_S",
    "FIRST_START_WAIT_S",
    "GONE_WAIT",
    "Http",
    "LAST_LINES",
    "LISTEN_WAIT",
    "MASK",
    "NoAnswer",
    "PASSWORD_ENVS",
    "REQUEST_TIMEOUT",
    "SILENCE",
    "Server",
    "USERNAME",
    "Unreachable",
    "serve_argv",
]
