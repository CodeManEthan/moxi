"""`moxi-turns-codex-host`: a hosted Codex session as a process of its own.

    moxi-turns-codex-host --cwd DIR [--model M] [--sandbox MODE | --permissions PROFILE]
                          [--option KEY=VALUE]... [--options-file F]
                          [--instructions-file F]
                          [--resume THREAD_ID | --fork THREAD_ID] [--no-window]

An internal entry, spawned and never typed: a launcher spawns it (or execs it in a
terminal pane), and comms' Codex wrapper execs it once it has bound its name and forked
its adapter, so every Codex launch takes this one path. It runs `turns.codex.launch()`
with the keywords `launch_args` reads from the flags, and the session is the host
process itself: a caller finds it with `turns.wait_ready(harness_pid=<the host's pid>)`, which
returns the `Session` once the first load is accepted, with Codex's thread id as its
`session_id`. With `--fork` that thread is a new one, forked from THREAD_ID with
`thread/fork`: a copy of its conversation, live or not, which every later load resumes.

The flags build the thread parameters each `thread/start`, `thread/resume` and
`thread/fork` sends: top-level `sandbox` or `permissions` (one or the other) and `model`,
and a nested `config` of Codex config overrides. `--option KEY=VALUE` sets one entry of `config`:
`KEY` is a TOML dotted key, each dot outside quotes a nesting level, so a quoted part
keeps its dots and loses its quotes (`projects."/home/you/my.dir".trust_level`); `VALUE`
is read as TOML, as `codex -c` reads it (text that is not TOML is a string). `--options-file` holds those parameters whole
as one JSON object; flags beside it replace its keys, and `--sandbox` or
`--permissions` replaces the file's choice of either. The sandbox has one spelling,
`--sandbox` (or the file's `sandbox`), so `sandbox_mode` in `config` is refused; a
thread that names a sandbox has its load answers checked by
`turns.codex.verify_options`. A key turns owns is refused before anything starts. These
refusals rest on the flags alone, so the host exits 2 for them. What the options set of
Codex's own features, `features.unified_exec_tty` among them, goes through as given.

The host ends on a lifeline only when it was given one, which it learns from
`moxi.proc.lifeline_kind()`: a Moxi parent that spawned it with `lifeline="fd"` ends it
by closing that pipe, and one that spawned it with `lifeline="stdin"` by closing its
stdin. Given no lifeline, the host never reads its stdin. It also ends when its window's `codex --remote` exits, when its endpoint
is gone, and on SIGTERM, SIGINT or SIGHUP (CTRL_BREAK on Windows). Its environment
passes through unchanged to the app-server, and so to the agent's shell.

Exit status: 0 once the session has ended (the endpoint stopped), 1 when the launch
failed, a setting refuses it, or this system can't run the host (`codex_host_refusal`,
asked once the flags are read and before any endpoint opens; the reason on stderr), or,
on Windows, when a window is wanted and the host's standard input or output is not a
console (`window_refusal`, asked right after, before the log is set up; the reason on
stderr), 2 for a bad flag. A stop that comes
once the first load is accepted ends the session with 0, even while the launch is still
finishing, and so does a window that closes then; one before that point exits 1. With a window, the host's log goes to
`codex-host.log` in turns' state folder, since the terminal belongs to the window; without
one, to stderr.
"""

from __future__ import annotations

import argparse
import contextlib
import functools
import importlib.util
import json
import logging
import os
import re
import signal
import subprocess
import sys
import threading
import tomllib
from pathlib import Path

from .host_life import _Life, _Stopped

PROG = "moxi-turns-codex-host"
#: The sandbox modes `--sandbox` takes.
SANDBOX_MODES = ("read-only", "workspace-write", "danger-full-access")
#: The Codex config key that would name the sandbox a second way.
SANDBOX_CONFIG_KEY = "sandbox_mode"
#: The host's log file in turns' state folder, when it runs a window.
LOG_FILE = "codex-host.log"
# How often the host looks whether its endpoint has ended, in seconds.
_POLL = 0.5
#: The import the `codex` extra adds, which the host needs to start.
EXTRA_IMPORT = "websockets"

log = logging.getLogger("moxi.turns.codex.host")


#: The least Codex the host runs on Windows: it needs one that serves a Unix socket there,
#: and this is the version it has been tried with.
WINDOWS_LEAST_CODEX = "0.172.0"
#: How long the read of `codex --version` may take on Windows, in seconds.
VERSION_READ_S = 5.0
#: Why the host can't start on a Windows whose Winsock has no Unix sockets.
NO_UNIX_SOCKETS = ("this Windows has no Unix sockets; Windows 10 version 1803 is the "
                   "first with them")
# A version's numbers in what `codex --version` prints: the first `X.Y.Z`.
_VERSION = re.compile(r"(\d+)\.(\d+)\.(\d+)")
# The name an example endpoint gets in the socket path's refusal: as long as a real one.
_EXAMPLE_NONCE_CHAR = "x"
# The versions read, by program file: its path, size and modified time.
_VERSIONS: dict[tuple[str, int, int], str | None] = {}
_VERSIONS_LOCK = threading.Lock()
# Whether the version is read in a Windows job (`_version_output`), and the flag that
# keeps its console window from showing.
_IN_JOB = os.name == "nt"
_CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)


def codex_extra_installed() -> bool:
    """Whether the `codex` extra is installed. Looks for its import without importing
    it."""
    return importlib.util.find_spec(EXTRA_IMPORT) is not None


def codex_host_refusal(env=None) -> str | None:
    """Why this system can't run the Codex host, or None when nothing about the system
    stands in the way. `env` is the environment the host would start in (None: this
    process's). On Linux and macOS it is always None, and nothing is read. On Windows,
    keyed on Windows itself and not on whether this Python has Unix sockets, three
    questions are asked, cheapest first, and the first reason wins:

    1. Winsock has Unix sockets (`unix_link.has_unix_sockets`, asked once in a process):
       `NO_UNIX_SOCKETS` when it has none.
    2. The app-server's socket path fits Codex's limit (`unix_link.refusal`): the path an
       endpoint would give it under turns' runtime folder for `env`, with a made-up
       endpoint name as long as a real one, refused with that path, its length and the
       settings that shorten it.
    3. The Codex the host would run (`codex_appserver.program(env)`) is
       `WINDOWS_LEAST_CODEX` or later, by the first `X.Y.Z` its `--version` prints (a
       pre-release counts as its version), read within `VERSION_READ_S` and once for each
       program file in a process (`_codex_version`).

    A question that can't be answered (an unreadable config, no program, a version that
    can't be read, any other error) refuses nothing and raises nothing: the host's start
    and the doctor's binary row say those things. A missing extra is not this answer's
    matter: installing it would not help where there is a reason (`codex_extra_installed`
    says whether it is there). A launch that is about to start the host asks first, so
    the refusal ends the launch before anything starts, with this sentence as its
    reason."""
    if not _on_windows():
        return None
    for question in (_unix_sockets_refusal, _socket_path_refusal, _version_refusal):
        try:
            reason = question(env)
        except Exception:  # noqa: BLE001 - a question that fails shows nothing
            log.debug("the Codex host's %s refuses nothing", question.__name__,
                      exc_info=True)
            reason = None
        if reason is not None:
            return reason
    return None


def _on_windows() -> bool:
    return sys.platform == "win32"


@functools.cache
def _has_unix_sockets() -> bool:
    """Winsock's answer, asked once: it can't change while the process runs."""
    from . import unix_link

    return unix_link.has_unix_sockets()


def _unix_sockets_refusal(env) -> str | None:
    del env  # Winsock's answer rests on the system alone
    return None if _has_unix_sockets() else NO_UNIX_SOCKETS


def _socket_path_refusal(env) -> str | None:
    """`unix_link.refusal` of the app-server socket's path an endpoint would make for
    `env`: each part from the code that makes it, the nonce made up."""
    from moxi.paths import Layout

    from . import protocol, unix_link
    from .codex import CodexHarness
    from .doctor import MODULE
    from .endpoint import new_nonce

    nonce = _EXAMPLE_NONCE_CHAR * len(new_nonce())
    endpoint_dir = (protocol.v2_root(Layout(MODULE).runtime_dir(env))
                    / protocol.endpoint_name(CodexHarness.name, nonce))
    return unix_link.refusal(protocol.endpoint_socket(endpoint_dir,
                                                      protocol.CODEX_APP_SOCK))


def _version_refusal(env) -> str | None:
    from .codex_appserver import program

    found = program(env)
    version = None if found is None else _codex_version(found, env)
    if version is None or _numbers(version) >= _numbers(WINDOWS_LEAST_CODEX):
        return None
    return (f"it needs Codex {WINDOWS_LEAST_CODEX} or later on Windows, and this one is "
            f"{version}")


def _numbers(version: str) -> tuple[int, ...]:
    return tuple(int(part) for part in version.split("."))


def _codex_version(found: str, env) -> str | None:
    """The `X.Y.Z` program `found` prints for `--version`, or None when none can be read.
    Read once for each program file in this process, keyed on the file's path, size and
    modified time, so a process that runs for days sees an upgraded Codex; a read that
    gave nothing is kept the same way, so a Codex that hangs costs its time limit once.
    A custom `.cmd` is keyed on itself: a program it calls can change under it unseen."""
    info = os.stat(found)
    key = (os.path.normcase(os.path.abspath(found)), info.st_size, info.st_mtime_ns)
    with _VERSIONS_LOCK:
        if key not in _VERSIONS:
            _VERSIONS[key] = _read_version(found, env)
        return _VERSIONS[key]


def _read_version(found: str, env) -> str | None:
    from .codex_appserver import launch_argv

    printed = _version_output(launch_argv(found, ["--version"], windows=True), env)
    match = _VERSION.search(printed) if printed is not None else None
    return match.group(0) if match else None


def _version_output(argv: list[str], env) -> str | None:
    """What `argv` prints on its standard output, or None when it can't start, exits with
    a status other than 0, or is still running after `VERSION_READ_S`. Started as
    `codex_appserver` starts Codex on Windows: a custom `.cmd` as the one command line
    `windows_command_line` builds, its input closed, with no console window, in a
    kill-on-close job (`moxi.proc.tie`) that is closed once the read ends, at the time
    limit too: Windows then ends what it started, which may run a moment past the read's
    return. Elsewhere, where a test stands Windows in, `moxi.proc.run` ends what it
    started before it returns."""
    from moxi import proc as moxi_proc

    from .codex_appserver import windows_command_line

    if not _IN_JOB:
        try:
            done = moxi_proc.run(argv, timeout_s=VERSION_READ_S, env=env,
                                 end_leftovers=True)
        except (OSError, subprocess.SubprocessError):
            return None
        return _decoded(done.stdout) if done.returncode == 0 else None
    try:
        child = moxi_proc.tie(windows_command_line(argv) or argv, stdin=subprocess.DEVNULL,
                              stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, env=env,
                              creationflags=_CREATE_NO_WINDOW)
    except OSError:
        return None
    try:
        out, _ = child.communicate(timeout=VERSION_READ_S)
    except subprocess.TimeoutExpired:
        out = None
    finally:
        child.lifeline.close()
    if out is None:
        with contextlib.suppress(subprocess.SubprocessError):
            child.communicate(timeout=moxi_proc.KILL_GRACE)
        return None
    return _decoded(out) if child.returncode == 0 else None


def _decoded(out: bytes | None) -> str:
    return (out or b"").decode("utf-8", "replace")


def codex_host_available() -> bool:
    """Whether the Codex host can start: the `codex` extra is installed and this system
    can run the host (`codex_host_refusal` gives no reason). Imports nothing on Linux and
    macOS; on Windows the refusal's questions are asked. The entry
    `moxi-turns-codex-host` is installed either way, so a launcher asks this, not the
    path, before it picks the host."""
    return codex_extra_installed() and codex_host_refusal() is None


class UsageError(ValueError):
    """A flag the host refuses: exit 2, before anything starts."""


class _Parser(argparse.ArgumentParser):
    def error(self, message: str):
        raise UsageError(message)


def _parser() -> _Parser:
    parser = _Parser(prog=PROG, allow_abbrev=False,
                     description="Run a hosted Codex session as a process of its own.")
    parser.add_argument("--cwd", required=True, help="the thread's working directory")
    parser.add_argument("--model", help="the model the thread runs")
    choice = parser.add_mutually_exclusive_group()
    choice.add_argument("--sandbox", choices=SANDBOX_MODES, help="the sandbox mode")
    choice.add_argument("--permissions", metavar="PROFILE",
                        help="a named permission profile, in place of a sandbox mode")
    parser.add_argument("--option", action="append", default=[], metavar="KEY=VALUE",
                        help="one Codex config override (KEY a TOML dotted key, VALUE TOML)")
    parser.add_argument("--options-file", metavar="F",
                        help="a JSON object of thread parameters")
    parser.add_argument("--instructions-file", metavar="F",
                        help="the thread's developer instructions")
    thread = parser.add_mutually_exclusive_group()
    thread.add_argument("--resume", metavar="THREAD_ID",
                        help="resume this thread instead of starting one")
    thread.add_argument("--fork", metavar="THREAD_ID",
                        help="fork this thread into a new one instead of starting one")
    parser.add_argument("--no-window", dest="window", action="store_false",
                        help="run no Codex window in this terminal")
    return parser


def launch_args(argv) -> dict:
    """The keywords of `turns.codex.launch()` from the host's flags: `cwd`, `options`,
    `instructions`, `resume`, `fork` and `window`. Reads the options and instructions files.
    Raises `UsageError` for any flag the host refuses."""
    from .codex import OWNED_OPTIONS

    if isinstance(argv, (str, bytes)):
        raise TypeError("argv is a sequence of arguments, not one string")
    args = _parser().parse_args(list(argv))
    cwd = Path(args.cwd)
    if not cwd.is_dir():
        raise UsageError(f"--cwd {args.cwd} is not a directory")

    options = _options_file(args.options_file) if args.options_file else {}
    config = options.pop("config", None)
    if config is None:
        config = {}
    elif not isinstance(config, dict):
        raise UsageError(f"{args.options_file}: config is a JSON object of Codex "
                         "config overrides")
    if args.sandbox or args.permissions:
        # The sandbox mode and a permission profile are one choice.
        options.pop("sandbox", None)
        options.pop("permissions", None)
    if args.sandbox:
        options["sandbox"] = args.sandbox
    if args.permissions:
        options["permissions"] = args.permissions
    if args.model:
        options["model"] = args.model
    for item in args.option:
        key, value = _option(item)
        _put(config, key, value)
    if config or args.option:
        options["config"] = config

    owned = sorted(OWNED_OPTIONS.intersection(options))
    if owned:
        raise UsageError(f"the options name keys turns owns: {', '.join(owned)}")
    if "sandbox" in options and "permissions" in options:
        raise UsageError("sandbox and permissions are one choice; name one")
    if "sandbox" in options and options["sandbox"] not in SANDBOX_MODES:
        raise UsageError(f"sandbox {options['sandbox']!r} is not one of "
                         f"{', '.join(SANDBOX_MODES)}")
    if SANDBOX_CONFIG_KEY in config:
        raise UsageError(f"{SANDBOX_CONFIG_KEY} is not set as an option; "
                         "name the sandbox with --sandbox")

    instructions = None
    if args.instructions_file:
        try:
            instructions = Path(args.instructions_file).read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as exc:
            raise UsageError(f"--instructions-file {args.instructions_file}: "
                             f"{_why(exc)}") from None
    if args.resume is not None and not args.resume.strip():
        raise UsageError("--resume names a thread id")
    if args.fork is not None and not args.fork.strip():
        raise UsageError("--fork names a thread id")
    return {"cwd": str(cwd), "options": options, "instructions": instructions,
            "resume": args.resume, "fork": args.fork, "window": args.window}


def _options_file(name: str) -> dict:
    try:
        value = json.loads(Path(name).read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, ValueError) as exc:
        raise UsageError(f"--options-file {name}: {_why(exc)}") from None
    if not isinstance(value, dict):
        raise UsageError(f"--options-file {name}: not a JSON object")
    return value


def _option(item: str) -> tuple[list[str], object]:
    # The key ends at the first `=` outside quotes: the first `=` whose text before it
    # reads as a whole dotted key.
    at = item.find("=")
    while at != -1:
        parts = _key_parts(item[:at])
        if parts is not None:
            return parts, _toml_value(item[at + 1:], item)
        at = item.find("=", at + 1)
    raise UsageError(f"--option {item!r}: expected KEY=VALUE, KEY a TOML dotted key")


def _key_parts(key: str) -> list[str] | None:
    """The parts of `key` read as a TOML dotted key, quotes taken off, or None when it
    is not one."""
    if "\n" in key or "\r" in key:
        return None
    try:
        table = tomllib.loads(f"{key} = 0")
    except tomllib.TOMLDecodeError:
        return None
    parts = []
    node = table
    while isinstance(node, dict):
        if len(node) != 1:
            return None
        (part, node), = node.items()
        parts.append(part)
    # One chain of single-key tables ending at the placeholder, or not a bare key.
    if node != 0 or isinstance(node, bool) or not parts:
        return None
    return parts


def _toml_value(text: str, item: str):
    """`text` read as a TOML value, or, when it is not one, as a string with its
    surrounding quotes taken off (what `codex -c` does)."""
    try:
        value = tomllib.loads(f"value = {text}")["value"]
    except tomllib.TOMLDecodeError:
        return text.strip().strip("\"'")
    try:
        json.dumps(value)
    except TypeError:
        raise UsageError(f"--option {item!r}: a date or time is not a thread "
                         "parameter") from None
    return value


def _put(config: dict, key: list[str], value) -> None:
    for part in key[:-1]:
        inner = config.get(part)
        if not isinstance(inner, dict):
            inner = config[part] = {}
        config = inner
    config[key[-1]] = value


def _why(exc: BaseException) -> str:
    if isinstance(exc, OSError) and exc.strerror:
        return exc.strerror
    if isinstance(exc, TimeoutError) and not str(exc):
        return "the request did not answer in time"
    return str(exc) or type(exc).__name__


# -- the process -------------------------------------------------------------------------

def _log_to(*, window: bool, prog: str = PROG, log_file: str = LOG_FILE) -> None:
    """The host's log: stderr without a window, else `log_file` in turns' state
    folder, since the terminal belongs to the window."""
    fmt = f"{prog}[%(process)d] %(asctime)s %(levelname)s %(name)s %(message)s"
    if not window:
        logging.basicConfig(stream=sys.stderr, level=logging.INFO, format=fmt)
        return
    from moxi.paths import Layout

    from .doctor import MODULE

    try:
        state_dir = Layout(MODULE).state_dir()
        state_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
        logging.basicConfig(filename=str(state_dir / log_file), level=logging.INFO,
                            format=fmt)
    except OSError:
        # No log is better than one written over the window.
        logging.basicConfig(handlers=[logging.NullHandler()], level=logging.INFO)


def main(argv: list[str] | None = None) -> int:
    """`moxi-turns-codex-host`. See the module's docstring."""
    from moxi import exit as moxi_exit
    from moxi import proc as moxi_proc

    try:
        kwargs = launch_args(sys.argv[1:] if argv is None else argv)
    except UsageError as exc:
        print(f"{PROG}: {exc}", file=sys.stderr, flush=True)
        return moxi_exit.USAGE
    refusal = codex_host_refusal()
    if refusal is not None:
        print(f"{PROG}: turns' Codex host can't start here: {refusal}", file=sys.stderr,
              flush=True)
        return moxi_exit.ERROR
    if kwargs["window"]:
        from .codex_window import window_refusal

        reason = window_refusal()
        if reason is not None:
            print(f"{PROG}: {reason}", file=sys.stderr, flush=True)
            return moxi_exit.ERROR

    _log_to(window=kwargs["window"])
    life = _Life()
    endpoint = None
    opened: list = []
    try:
        life.install()
        if kwargs["window"] and hasattr(signal, "SIGTSTP"):
            from .codex_window import JOB_CONTROL_SIGNALS

            # The window inherits what the host ignores; give it the defaults, so its
            # own job control (Ctrl-Z) works whatever the host's parent set.
            for sig in JOB_CONTROL_SIGNALS:
                signal.signal(sig, signal.SIG_DFL)
        if moxi_proc.lifeline_kind() is not None:
            # A pipe or stdin, whichever the parent gave; `lifeline()` holds that one.
            moxi_proc.lifeline(on_close=life.on_lifeline)

        from . import codex

        _, endpoint = codex._launch(**kwargs, opened=opened)
        log.info("hosting Codex thread %s", endpoint.harness.session_id)
        while not endpoint.wait_closed(_POLL):
            pass
    except _Stopped:
        life.disarm()
        if endpoint is None and opened and not opened[0].is_gone:
            # The first load was accepted, so the session was ready (a caller may hold
            # it already) while the launch was still finishing: an ordinary stop.
            endpoint = opened[0]
        if endpoint is None:
            print(f"{PROG}: the launch was stopped before the session was ready "
                  f"({life.reason})", file=sys.stderr, flush=True)
            return moxi_exit.ERROR
        endpoint.stop(f"the Codex host was stopped ({life.reason})")
    except Exception as exc:  # noqa: BLE001 - the launch failed; say why and exit 1
        life.disarm()
        if endpoint is not None:
            endpoint.stop(f"the Codex host failed: {exc}")
        print(f"{PROG}: the Codex launch failed: {_why(exc)}", file=sys.stderr,
              flush=True)
        return moxi_exit.ERROR
    life.disarm()
    log.info("the session ended: %s", endpoint.gone_reason)
    return moxi_exit.OK


__all__ = [
    "PROG",
    "SANDBOX_MODES",
    "UsageError",
    "codex_extra_installed",
    "codex_host_available",
    "codex_host_refusal",
    "launch_args",
    "main",
]


if __name__ == "__main__":
    sys.exit(main())
