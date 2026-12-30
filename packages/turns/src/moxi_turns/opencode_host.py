"""`moxi-turns-opencode-host`: a hosted OpenCode session as a process of its own.

    moxi-turns-opencode-host --cwd DIR [--model M] [--agent A] [--options-file F]
                             [--instructions-file F] [--instruction-file F]...
                             [--auto-approve]
                             [--resume SESSION | --fork SESSION] [--no-window]

An internal entry, spawned and never typed: a launcher spawns it, or execs it in a
terminal pane. It runs `turns.opencode.launch()` with the keywords `launch_args` reads
from the flags, and the session is the host process itself: a caller finds it with
`turns.wait_ready(harness_pid=<the host's pid>)`, which returns the `Session` once the
session is up, with OpenCode's session id as its `session_id`. With `--resume` that is
the session named, loaded on the host's own server; with `--fork` a new session, forked
from the one named with the server's fork route.

`--options-file` holds OpenCode's config object, one JSON object, which the host lays
into its server's `OPENCODE_CONFIG_CONTENT`; `--model` sets its `model` and `--agent`
its `default_agent`, each replacing the file's. A key turns owns (`instructions`) is
refused before anything starts; `--instructions-file` gives turns' own instructions,
and each `--instruction-file` appends one OpenCode instruction path after it.

**The window.** Without `--no-window` the host runs `opencode attach <url> --session
<id>` in its own terminal (`OpenCodeWindow`), with the server's password in its
environment, and ends when the person closes it. A window whose server was lost closes,
and opens again on the server the host starts in its place. On OpenCode 2, whose window
no route can move, Moxi's clear closes the window and opens it on the new session.

**Permission asks.** A host with a window leaves its session's asks to the person in
it. A host with no window answers every ask of its session and its child sessions at
once: `reject`, as `opencode run` does, or `once` with `--auto-approve`, as
`opencode run --auto` does, and rejects their questions, so a headless run never waits
on one. Each answer goes in the log.

The host ends on a lifeline only when it was given one, which it learns from
`moxi.proc.lifeline_kind()`, as the Codex host does (`codex_host`). It also ends when
its window exits, when its endpoint is gone, and on SIGTERM, SIGINT or SIGHUP
(CTRL_BREAK on Windows). Its environment passes through to the server, and so to the
agent's shell.

Exit status: 0 once the session has ended, 1 when the launch failed (the reason on
stderr), 2 for a bad flag. A stop that comes once the session is up ends it with 0; one
before that point exits 1. With a window, the host's log goes to `opencode-host.log` in
turns' state folder; without one, to stderr.

The host needs the `opencode` binary; `opencode_host_available()` says whether it is
there.
"""

from __future__ import annotations

import contextlib
import logging
import os
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path

from .host_life import _Life, _Stopped

PROG = "moxi-turns-opencode-host"
#: The host's log file in turns' state folder, when it runs a window.
LOG_FILE = "opencode-host.log"
#: How often the host looks whether its endpoint has ended, in seconds.
_POLL = 0.5
#: How often the window looks at its process and its server, in seconds.
WINDOW_POLL = 0.1
#: How long a window that exited waits for its server's health answer, in seconds.
HEALTH_WAIT = 2.0

log = logging.getLogger("moxi.turns.opencode.host")


def opencode_host_available() -> bool:
    """Whether the OpenCode host can start: an `opencode` binary resolves
    (`opencode.resolve_binary`). The entry `moxi-turns-opencode-host` is installed
    either way, so a launcher asks this, not the path, before it picks the host."""
    from .opencode import resolve_binary

    return resolve_binary() is not None


def _parser():
    from .codex_host import _Parser

    parser = _Parser(prog=PROG, allow_abbrev=False,
                     description="Run a hosted OpenCode session as a process of its own.")
    parser.add_argument("--cwd", required=True, help="the session's working directory")
    parser.add_argument("--model", help="the model, as provider/model")
    parser.add_argument("--agent", help="the session's default agent")
    parser.add_argument("--options-file", metavar="F",
                        help="a JSON object of OpenCode config")
    parser.add_argument("--instructions-file", metavar="F",
                        help="the session's instructions")
    parser.add_argument("--instruction-file", action="append", default=[], metavar="F",
                        help="an extra OpenCode instruction file")
    parser.add_argument("--auto-approve", action="store_true",
                        help="with no window, answer every permission ask once")
    session = parser.add_mutually_exclusive_group()
    session.add_argument("--resume", metavar="SESSION",
                         help="load this session instead of creating one")
    session.add_argument("--fork", metavar="SESSION",
                         help="fork this session into a new one instead of creating one")
    parser.add_argument("--no-window", dest="window", action="store_false",
                        help="run no OpenCode window in this terminal")
    return parser


def launch_args(argv) -> dict:
    """The keywords of `turns.opencode.launch()` from the host's flags: `cwd`,
    `options`, `instructions`, `instruction_files`, `resume`, `fork`, `window` and
    `asks`. Reads the options and turns instructions files. Raises `UsageError` for any
    flag the host refuses."""
    from .codex_host import UsageError, _options_file, _why
    from .opencode import OWNED_OPTIONS

    if isinstance(argv, (str, bytes)):
        raise TypeError("argv is a sequence of arguments, not one string")
    args = _parser().parse_args(list(argv))
    cwd = Path(args.cwd)
    if not cwd.is_dir():
        raise UsageError(f"--cwd {args.cwd} is not a directory")
    options = _options_file(args.options_file) if args.options_file else {}
    if args.model is not None:
        options["model"] = args.model
    if args.agent is not None:
        options["default_agent"] = args.agent
    owned = sorted(OWNED_OPTIONS.intersection(options))
    if owned:
        raise UsageError(f"the options name keys turns owns: {', '.join(owned)}; "
                         "give instructions with --instructions-file")
    instructions = None
    if args.instructions_file:
        try:
            instructions = Path(args.instructions_file).read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as exc:
            raise UsageError(f"--instructions-file {args.instructions_file}: "
                             f"{_why(exc)}") from None
    for flag, value in (("--resume", args.resume), ("--fork", args.fork)):
        if value is not None and not value.strip():
            raise UsageError(f"{flag} names a session id")
    if args.window:
        asks = None
    elif args.auto_approve:
        asks = "once"
    else:
        asks = "reject"
    return {"cwd": str(cwd), "options": options, "instructions": instructions,
            "instruction_files": args.instruction_file,
            "resume": args.resume, "fork": args.fork, "window": args.window,
            "asks": asks}


# -- the window --------------------------------------------------------------------------

def window_argv(binary: str, url: str, session_id: str) -> list[str]:
    """`opencode attach` on one session of a running server: OpenCode 1's window
    (`opencode_wire.Wire1.window_argv`)."""
    from .opencode_wire import Wire1

    return Wire1.window_argv(binary, url, session_id)


class OpenCodeWindow:
    """`opencode attach` on the host's session, in the host's terminal, on a thread of
    its own. It opens once the host's server is up and its stream reconciled, and runs
    under `moxi.proc.spawn(lifeline="watch")`: it keeps the host's terminal, and the
    watchdog ends it when the host goes. A window that exits while its server still
    answers was closed by the person, and the session ends
    (`OpenCodeHarness.window_closed`); one whose server went, or was replaced, opens
    again on the new server, and one asked to `move` opens again on the session it
    names (OpenCode 2's clear)."""

    def __init__(self, harness, *, fd=None, binary: str | None = None):
        from .codex_window import Terminal, terminal_fd

        self.harness = harness
        self.binary = binary
        self.fd = terminal_fd() if fd is None else fd
        if self.fd is None:
            raise RuntimeError("an OpenCode window needs a controlling terminal")
        self.terminal = Terminal(self.fd)
        self.proc: subprocess.Popen | None = None
        self.opened = 0
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._take_back_lock = threading.Lock()
        self._taken_back = False
        #: The session the window shows, as its last open named it.
        self.session: str | None = None
        #: The session `move` asked the window to show, until it opens on it.
        self._move_to: str | None = None
        #: Wakes the loop before its poll is up: a stop or a move.
        self._wake = threading.Event()

    def start(self) -> "OpenCodeWindow":
        self._thread = threading.Thread(target=self.run, daemon=True,
                                        name="turns-opencode-window")
        self._thread.start()
        return self

    def move(self, session_id: str) -> None:
        """Show `session_id`: the window closes and opens again on it, as on a replaced
        server. It is the host's own close, not the person's: the session goes on. A
        window that had already exited when the loop looks was closed by the person, and
        that still ends the session."""
        self._move_to = session_id
        self._wake.set()

    def _moving(self) -> bool:
        """Whether a `move` names a session other than the one the window shows."""
        target = self._move_to
        return target is not None and target != self.session

    def stop(self) -> None:
        self._stop.set()
        self._wake.set()
        thread = self._thread
        if thread is not None and thread is not threading.current_thread():
            from moxi import proc as moxi_proc

            from .procs import TERM_GRACE

            timeout_s = WINDOW_POLL + TERM_GRACE + TERM_GRACE + moxi_proc.KILL_GRACE
            thread.join(timeout=timeout_s)
        proc = self.proc
        if proc is not None:
            self._end(proc)
            self._take_back()

    def run(self) -> None:
        while not self._stop.is_set():
            url = self._wait_ready()
            if url is None:
                return
            try:
                proc = self._spawn(url)
            except (OSError, ValueError) as exc:
                self.harness.window_failed(f"the OpenCode window did not start: {exc}")
                return
            moved = False
            while not self._stop.is_set():
                # An exit comes first: one the host didn't cause is the person's.
                if _exited(proc):
                    break
                if self._replaced(url):
                    log.info("the OpenCode server at %s was replaced; the window "
                             "closes and opens again", url)
                    self._end(proc)
                    break
                if self._moving():
                    log.info("the window on session %s closes and opens again on "
                             "session %s", self.session, self._move_to)
                    self._end(proc)
                    moved = True
                    break
                self._wake.wait(WINDOW_POLL)
                self._wake.clear()
            if self._stop.is_set():
                self._end(proc)
            self._take_back()
            if self._stop.is_set():
                return
            if moved:
                continue
            if self._replaced(url) or not self._answers(url):
                log.info("the window on %s exited as its server went; it opens again "
                         "when the server is back", url)
                continue
            self.harness.window_closed(proc.returncode)
            return

    def _wait_ready(self) -> str | None:
        """The URL of the host's server once its stream is reconciled; None once the
        window is stopping."""
        harness = self.harness
        while not self._stop.is_set():
            http = harness.http
            if harness.is_ready and http is not None:
                return http.url
            self._stop.wait(WINDOW_POLL)
        return None

    def _replaced(self, url: str) -> bool:
        harness = self.harness
        http, server = harness.http, harness.server
        return http is None or http.url != url or server is None or not server.alive

    def _answers(self, url: str) -> bool:
        """Whether the server at `url` still answers its wire's health route."""
        from .opencode_server import Http, NoAnswer, Unreachable

        try:
            status, _ = Http(url, self.harness.password, timeout=HEALTH_WAIT).json(
                "GET", self.harness.wire.health)
        except (Unreachable, NoAnswer):
            return False
        return status == 200

    def _spawn(self, url: str) -> subprocess.Popen:
        from moxi import proc as moxi_proc

        from .opencode import resolve_binary

        harness = self.harness
        env = harness.server_env()
        binary = self.binary or harness.binary or resolve_binary(env.get("PATH"))
        if binary is None:
            raise OSError("no opencode binary resolves for the window")
        session = harness.session_id
        argv = harness.wire.window_argv(binary, url, session)
        with self._take_back_lock:
            self._taken_back = False
        self.terminal.save()
        out = None
        if os.name != "nt":
            from .procs import with_stdin

            out = self.fd
            if self.fd != 0:
                # The window inherits the host's stdin, which is not this terminal.
                argv = with_stdin(os.ttyname(self.fd), argv, env)
        proc = moxi_proc.spawn(argv, lifeline="watch", cwd=harness.cwd, env=env,
                               stdout=out, stderr=out)
        self.proc = proc
        self.session = session
        if self._move_to == session:
            self._move_to = None
        self.opened += 1
        log.info("window pid %s opened on session %s at %s", proc.pid,
                 harness.session_id, url)
        return proc

    def _end(self, proc: subprocess.Popen) -> None:
        """SIGTERM to the window, up to `TERM_GRACE` for it to end, then its lifeline
        closed, which ends what is left of it and its descendants."""
        from moxi import proc as moxi_proc

        from .procs import TERM_GRACE

        if not _exited(proc):
            with contextlib.suppress(OSError):
                proc.terminate()
            _wait_exit(proc, TERM_GRACE)
        lifeline = getattr(proc, "lifeline", None)
        if lifeline is not None:
            with contextlib.suppress(OSError):
                lifeline.close()
        _wait_exit(proc, TERM_GRACE + moxi_proc.KILL_GRACE)

    def _take_back(self) -> None:
        with self._take_back_lock:
            if self._taken_back:
                return
            self.terminal.take_back()
            self._taken_back = True


def _exited(proc: subprocess.Popen) -> bool:
    """Whether the window has exited. On Linux and macOS a window stopped by job
    control is continued at once: it shares the host's process group, and a stopped
    window would hold the terminal with nothing on it."""
    if proc.returncode is not None:
        return True
    if os.name == "nt":
        return proc.poll() is not None
    try:
        pid, status = os.waitpid(proc.pid, os.WNOHANG | os.WUNTRACED)
    except ChildProcessError:
        proc.returncode = 0
        return True
    if pid == 0:
        return False
    if os.WIFSTOPPED(status):
        with contextlib.suppress(OSError):
            os.kill(proc.pid, signal.SIGCONT)
        return False
    proc.returncode = os.waitstatus_to_exitcode(status)
    return True


def _wait_exit(proc: subprocess.Popen, timeout_s: float) -> bool:
    deadline = time.monotonic() + timeout_s
    while not _exited(proc):
        if time.monotonic() >= deadline:
            return False
        time.sleep(0.02)
    return True


# -- the process -------------------------------------------------------------------------

def main(argv: list[str] | None = None) -> int:
    """`moxi-turns-opencode-host`. See the module's docstring."""
    from moxi import exit as moxi_exit
    from moxi import proc as moxi_proc

    from .codex_host import UsageError, _log_to, _why

    try:
        kwargs = launch_args(sys.argv[1:] if argv is None else argv)
    except UsageError as exc:
        print(f"{PROG}: {exc}", file=sys.stderr, flush=True)
        return moxi_exit.USAGE

    _log_to(window=kwargs["window"], prog=PROG, log_file=LOG_FILE)
    life = _Life()
    endpoint = None
    opened: list = []
    try:
        life.install()
        if kwargs["window"] and hasattr(signal, "SIGTSTP"):
            from .codex_window import JOB_CONTROL_SIGNALS

            # The window inherits what the host ignores; give it the defaults.
            for sig in JOB_CONTROL_SIGNALS:
                signal.signal(sig, signal.SIG_DFL)
        if moxi_proc.lifeline_kind() is not None:
            moxi_proc.lifeline(on_close=life.on_lifeline)

        from . import opencode

        _, endpoint = opencode._launch(**kwargs, opened=opened)
        log.info("hosting OpenCode session %s", endpoint.harness.session_id)
        while not endpoint.wait_closed(_POLL):
            pass
    except _Stopped:
        life.disarm()
        if endpoint is None and opened and opened[0].harness.started.is_set() \
                and not opened[0].is_gone:
            # The session was up (a caller may hold it already) while the launch was
            # still finishing: an ordinary stop.
            endpoint = opened[0]
        if endpoint is None:
            print(f"{PROG}: the launch was stopped before the session was ready "
                  f"({life.reason})", file=sys.stderr, flush=True)
            return moxi_exit.ERROR
        endpoint.stop(f"the OpenCode host was stopped ({life.reason})")
    except Exception as exc:  # noqa: BLE001 - the launch failed; say why and exit 1
        life.disarm()
        if endpoint is not None:
            endpoint.stop(f"the OpenCode host failed: {exc}")
        print(f"{PROG}: the OpenCode launch failed: {_why(exc)}", file=sys.stderr,
              flush=True)
        return moxi_exit.ERROR
    life.disarm()
    log.info("the session ended: %s", endpoint.gone_reason)
    return moxi_exit.OK


__all__ = [
    "LOG_FILE",
    "OpenCodeWindow",
    "PROG",
    "launch_args",
    "main",
    "opencode_host_available",
    "window_argv",
]


if __name__ == "__main__":
    sys.exit(main())
