"""On Windows, turns resolves and launches Codex by one rule. npm's shim is recognized
only by what it runs, never by words in a comment: its ``.cmd`` command lines are
parsed, ``rem`` and ``::`` comment lines ignored, and a line matches when it invokes
node on the ``@openai/codex`` package's entry and forwards ``%*``. The native binary is
where the installed package puts it: ``vendor/<target-triple>/codex-package.json``'s
``entrypoint`` when that path stays inside the triple directory, else
``vendor/<target-triple>/bin/codex.exe``, else the older
``vendor/<target-triple>/codex/codex.exe``. A shim whose package has no native binary
refuses. Any other ``.cmd``, a custom ``codex.program`` included, is launched as named
through ``cmd.exe /d /s /c`` with one command string built here, each quote-free
argument enclosed in double quotes and its trailing backslashes escaped for the
program's Windows argument parser, and that same string is what
``Popen``, the stdin route and ``os.execv`` run. A ``.exe`` is launched directly.

No argument that goes through ``cmd.exe`` carries a double quote. A batch file
re-parses every argument it forwards, so no escaping makes a double quote safe there.
Every ``-c`` flag turns generates uses TOML literal strings for its keys and values
when they can represent the value, leaving the parsed key, value and trust hash
unchanged. A VALUE that holds an apostrophe is written as a TOML multi-line literal
string ('''...'''), which needs no double quote; only a value that holds a double quote,
or the sequence ''', is still refused on the ``cmd.exe`` route.

The child is a foreign binary, so it holds no lifeline of its own. On POSIX it runs
under ``moxi.proc.spawn(lifeline="watch")``. On Windows ``moxi.proc.tie`` starts it
inside a kill-on-close job. Either route ends it and its descendants when the host
goes, by any death. Its stdin is ``/dev/null``: the terminal, when the host has one,
belongs to the window.

``program`` finds the Codex program turns runs, by turns' ``codex.program`` setting, read
at each use: the host's app-server and its window, the rate-limit pull and the doctor's
"Codex binary" row all take it.

``codex_rate_limits`` is the library's pull of the account's Codex rate limits: through a
live Codex host's ``usage.codex_limits``, else through a short-lived app-server of its own
(this module's ``AppServer`` and the WebSocket client), which starts no thread, so no
message reaches a model.
"""

from __future__ import annotations

import contextlib
import errno
import json
import logging
import os
import platform
import re
import shutil
import signal
import subprocess
import tempfile
import time
import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from moxi import proc as moxi_proc
from moxi import files as moxi_files

from .codex_protocol import AppServerOffline
from .procs import TERM_GRACE, with_stdin
from . import unix_link

log = logging.getLogger("moxi.turns.codex.appserver")

BINARY = "codex"
#: The turns setting naming the Codex program; empty means `BINARY` on `PATH`.
PROGRAM_KEY = "codex.program"
#: The app-server's read of the account's rate limits (no params), and its push.
LIMITS_READ = "account/rateLimits/read"
LIMITS_UPDATED = "account/rateLimits/updated"
#: How long a host's own `account/rateLimits/read` may take, in seconds.
LIMITS_READ_S = 2.5
#: `codex_rate_limits`'s default bound, in seconds.
PULL_S = 3.0
_WINDOWS = os.name == "nt"
_CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)


class ProgramMissing(RuntimeError):
    """`codex.program` names a program that isn't there."""


class ProgramLaunchError(RuntimeError):
    """The selected program cannot receive an argument through its launch route."""


#: The package entry npm's generated Windows shim runs. A `.cmd` is that shim
#: when a command line invokes node on this entry and forwards `%*` (see
#: `native_program`). Slashes in the file are read as backslashes.
NPM_ENTRY = "@openai\\codex\\bin\\codex.js"
_NPM_INVOCATION = re.compile(
    "(?i)(?:^|[&|])\\s*"
    "(?:\"%_prog%\"|node(?:\\.exe)?|\"(?:[^\"]*\\\\)?node\\.exe\")\\s+"
    "\"[^\"]*" + re.escape(NPM_ENTRY) + "\"\\s+%\\*"
)
_VENDOR_PACKAGES = {
    "amd64": ("codex-win32-x64", "x86_64-pc-windows-msvc"),
    "x86_64": ("codex-win32-x64", "x86_64-pc-windows-msvc"),
    "arm64": ("codex-win32-arm64", "aarch64-pc-windows-msvc"),
    "aarch64": ("codex-win32-arm64", "aarch64-pc-windows-msvc"),
}


def _line_is_comment(line: str) -> bool:
    """Whether `line` is a `rem` or `::` comment, so its words are not a command.

    A leading ``@`` is the cmd echo switch and is skipped. ``rem`` counts only as
    a whole word, so a command named ``remove`` is still a command.
    """
    body = line.strip()
    if body[:1] == "@":
        body = body[1:].lstrip()
    if body.startswith("::"):
        return True
    head = body.split(None, 1)[0].lower() if body else ""
    return head == "rem"


def _is_npm_codex_wrapper(wrapper: Path) -> bool:
    """Whether `wrapper` is npm's generated Codex shim, by the command it runs.

    Comment lines are ignored (`_line_is_comment`). A remaining line matches
    when it invokes node on ``NPM_ENTRY`` and forwards ``%*``, case aside and
    with either slash. Words that only appear in a comment do not match. An
    unreadable file is not the shim.
    """
    try:
        text = wrapper.read_text(encoding="utf-8-sig", errors="replace")
    except OSError:
        return False
    for line in text.splitlines():
        if not line.strip() or _line_is_comment(line):
            continue
        if _NPM_INVOCATION.search(line.replace("/", "\\")):
            return True
    return False


def _cmd_quote(word: str) -> str:
    """One argument in double quotes for `cmd.exe`.

    The launch gate has already refused a word containing a double quote. A run of
    backslashes before the closing quote is doubled for the program's Windows argument
    parser. Other backslashes are copied unchanged. ``%`` is escaped outside the
    quoted part because cmd expands it even inside quotes; closing and reopening the
    quoted part keeps the escaped percent in the same argv word. The surrounding
    quotes keep spaces and cmd's ``&``, ``|``, ``<``, ``>`` and ``^`` operators inside
    the argument.
    """
    if '"' in word:
        raise ValueError("a cmd.exe argument cannot contain a double quote")
    quoted = ['"']
    backslashes = 0
    for char in word:
        if char == "\\":
            backslashes += 1
        elif char == "%":
            quoted.append('"')
            quoted.append("\\" * backslashes)
            quoted.append("^%")
            quoted.append('"')
            backslashes = 0
        else:
            quoted.append("\\" * backslashes)
            quoted.append(char)
            backslashes = 0
    quoted.append("\\" * (backslashes * 2))
    quoted.append('"')
    return "".join(quoted)


def _quote_in_value(value, path: str) -> tuple[str, str] | None:
    """The first quote a TOML value would carry through cmd, and its value path."""
    if isinstance(value, dict):
        for key, item in value.items():
            key_path = f"{path}.{key}" if path else str(key)
            for character in ("'", '"'):
                if character in key:
                    return key_path, character
            found = _quote_in_value(item, key_path)
            if found is not None:
                return found
    elif isinstance(value, list):
        for index, item in enumerate(value):
            found = _quote_in_value(item, f"{path}[{index}]")
            if found is not None:
                return found
    elif isinstance(value, str):
        for character in ("'", '"'):
            if character in value:
                return path, character
    return None


def _config_quote(word: str) -> tuple[str, str] | None:
    """The value path and source character behind a quote in one ``-c`` word."""
    try:
        parsed = tomllib.loads(word)
    except (tomllib.TOMLDecodeError, UnicodeError):
        return None
    found = _quote_in_value(parsed, "")
    if found is not None:
        return found
    return word.partition("=")[0] or "-c", '"'


def _refuse_cmd_quotes(given: str, args) -> None:
    """Refuse any argument content that a batch file would re-parse as quote syntax."""
    words = list(args)
    for index, word in enumerate(words):
        if '"' not in word:
            continue
        problem = _config_quote(word) if index and words[index - 1] == "-c" else None
        path, character = problem or (f"argument {index + 1}", '"')
        name = "single quote" if character == "'" else "double quote"
        raise ProgramLaunchError(
            f"turns can't launch {given} through cmd.exe: {path} contains the {name} "
            f"character {character!r}; a .exe or npm's Codex shim launches this value"
        )


def launch_argv(given: str, args, *, windows: bool | None = None,
                machine: str | None = None) -> list[str]:
    """The argv that starts the Codex program `given` with `args`.

    On Windows an npm Codex shim starts as the native executable
    `native_program` finds. A ``.exe``, and any program that is not a
    ``.cmd``, starts as itself. Any other Windows ``.cmd`` starts as named.
    The returned list is ``cmd.exe``, ``/d``, ``/s``, ``/c`` and one quoted
    command. Joining that list with spaces is the command line
    (`windows_command_line`). ``Popen`` is given that string. ``os.execv`` is
    given this list, and joining it with spaces is the same command line.
    """
    windows = os.name == "nt" if windows is None else windows
    resolved = native_program(given, windows=windows, machine=machine)
    if not windows or Path(resolved).suffix.lower() != ".cmd":
        return [resolved, *args]
    _refuse_cmd_quotes(given, args)
    inner = " ".join(_cmd_quote(word) for word in (resolved, *args))
    return ["cmd.exe", "/d", "/s", "/c", f'"{inner}"']


def windows_command_line(argv) -> str | None:
    """The command line ``Popen`` runs for `launch_argv`'s Windows ``.cmd`` list.

    That list is ``cmd.exe /d /s /c`` and one quoted command. The line is those
    words joined with spaces, which is the string cmd runs. ``list2cmdline`` of
    the same list is a different string. Any other argv is started as a
    sequence, so this returns None.
    """
    if len(argv) != 5 or tuple(argv[:4]) != ("cmd.exe", "/d", "/s", "/c"):
        return None
    command = argv[4]
    if not isinstance(command, str) or len(command) < 2 or command[0] != '"' \
            or command[-1] != '"':
        return None
    return " ".join(argv)


def _entrypoint_path(triple_dir: Path) -> Path | None:
    """The file `codex-package.json`'s `entrypoint` names, inside `triple_dir`.

    The path is read relative to `triple_dir`. An absolute path, a drive path,
    or a path that leaves the directory is ignored, as is a missing or unreadable
    manifest. The caller checks that the file is there.
    """
    try:
        text = (triple_dir / "codex-package.json").read_text(encoding="utf-8-sig")
    except OSError:
        return None
    try:
        data = json.loads(text)
    except (json.JSONDecodeError, UnicodeError):
        return None
    entry = data.get("entrypoint") if isinstance(data, dict) else None
    if not isinstance(entry, str) or entry == "":
        return None
    if entry[:1] in "/\\" or (len(entry) > 1 and entry[1] == ":"):
        return None
    root = triple_dir.resolve()
    candidate = (triple_dir / entry).resolve()
    try:
        candidate.relative_to(root)
    except ValueError:
        return None
    return candidate


def _vendor_executable(packages_dir: Path, package: str, triple: str) -> Path | None:
    """The native executable under one installed package directory, if it is there."""
    triple_dir = packages_dir / "@openai" / package / "vendor" / triple
    named = _entrypoint_path(triple_dir)
    if named is not None and named.is_file():
        return named
    for relative in (Path("bin") / "codex.exe", Path("codex") / "codex.exe"):
        candidate = triple_dir / relative
        if candidate.is_file():
            return candidate
    return None


def native_program(given: str, *, windows: bool | None = None,
                   machine: str | None = None) -> str:
    """The program Windows starts for `given`.

    A ``.cmd`` whose command lines are npm's generated shim is replaced by the
    native executable the installed package puts on disk (`_vendor_executable`).
    A shim with no such file, or an architecture with no known package, raises
    `ProgramMissing`. Every other program, a custom ``.cmd`` included, is
    returned as named.
    """
    windows = os.name == "nt" if windows is None else windows
    wrapper = Path(given)
    if not windows or wrapper.suffix.lower() != ".cmd" \
            or not _is_npm_codex_wrapper(wrapper):
        return given
    architecture = (platform.machine() if machine is None else machine).lower()
    target = _VENDOR_PACKAGES.get(architecture)
    if target is None:
        raise ProgramMissing(
            f"{given} is an npm Codex wrapper, but {architecture or 'this architecture'} "
            "has no known native Codex package"
        )
    package, triple = target
    roots = [wrapper.parent / "node_modules"]
    if wrapper.parent.name.lower() == ".bin":
        roots.insert(0, wrapper.parent.parent)
    for root in roots:
        for packages_dir in (root, root / "@openai" / "codex" / "node_modules"):
            found = _vendor_executable(packages_dir, package, triple)
            if found is not None:
                return str(found)
    raise ProgramMissing(
        f"{given} is an npm Codex wrapper, but its native Codex executable is missing"
    )


def program(env=None) -> str | None:
    """The Codex program to run, found now. With `codex.program` set: a bare name looked
    up on `env`'s `PATH` (Windows adds `PATHEXT`), or a full path (`~` expanded) used as
    it is; either raises `ProgramMissing` when it finds no program. With it empty: `codex`
    on `PATH`, or None when it isn't there. Raises `moxi.config.ConfigError` when turns'
    config can't be read."""
    from . import config

    value = str(config.load(env)[PROGRAM_KEY] or "").strip()
    path = (os.environ if env is None else env).get("PATH")
    if not value:
        found = shutil.which(BINARY, path=path)
        return native_program(found) if found is not None else None
    expanded = os.path.expanduser(value)
    if os.path.dirname(expanded):
        found = shutil.which(expanded) if os.path.isabs(expanded) else None
    else:
        found = shutil.which(expanded, path=path)
    if found is None:
        raise ProgramMissing(f"{PROGRAM_KEY} names {value}, which is not a program here")
    return native_program(found)


class AppServerBusy(AppServerOffline):
    """A live app-server already answers on the requested socket."""


def listen_argv(socket_path, binary: str = BINARY, flags=(), *,
                windows: bool | None = None, machine: str | None = None) -> list[str]:
    """The argv of `binary` as an app-server on `socket_path`, with `flags` after
    its own arguments: the launch `launch_argv` builds for that program."""
    return launch_argv(
        binary,
        ["app-server", "--listen", f"unix://{socket_path}", *flags],
        windows=windows, machine=machine,
    )


def socket_answers(socket_path, timeout: float = 1.0) -> bool:
    try:
        sock = unix_link.connect(socket_path, timeout_s=timeout)
    except OSError as exc:
        if unix_link.no_server(exc):
            return False
        raise
    sock.close()
    return True


class AppServer:
    """One child, identified only by the ``Popen`` handle this object created."""

    def __init__(self, socket_path, *, env=None, cwd=None, binary: str = BINARY,
                 argv=None, log_path=None):
        self.socket_path = Path(socket_path)
        self.env = env
        self.cwd = cwd
        self.argv = list(argv) if argv else listen_argv(self.socket_path, binary)
        self.log_path = Path(log_path) if log_path else None
        self.process: subprocess.Popen | None = None
        self.starts = 0
        self._log = None

    def start(self) -> "AppServer":
        if _WINDOWS:
            moxi_files.private_dir(self.socket_path.parent)
        else:
            self.socket_path.parent.mkdir(parents=True, exist_ok=True)
            os.chmod(self.socket_path.parent, 0o700)
        if self._log is not None:
            with contextlib.suppress(OSError):
                self._log.close()
            self._log = None
        if self.socket_path.exists():
            if socket_answers(self.socket_path):
                raise AppServerBusy(
                    f"an app-server already listens on {self.socket_path}; refusing to "
                    "replace a live process"
                )
            with contextlib.suppress(OSError):
                self.socket_path.unlink()
        stderr = subprocess.DEVNULL
        if self.log_path:
            self.log_path.parent.mkdir(parents=True, exist_ok=True)
            self._log = self.log_path.open("ab")
            stderr = self._log
        if _WINDOWS:
            command = windows_command_line(self.argv) or self.argv
            self.process = moxi_proc.tie(
                command,
                stdin=subprocess.DEVNULL,
                cwd=self.cwd,
                env=self.env,
                stdout=stderr,
                stderr=stderr,
                creationflags=_CREATE_NO_WINDOW,
            )
        else:
            argv = with_stdin(os.devnull, self.argv, self.env)
            self.process = moxi_proc.spawn(
                argv,
                lifeline="watch",
                cwd=self.cwd,
                env=self.env,
                stdout=stderr,
                stderr=stderr,
            )
        self.starts += 1
        log.info("spawned app-server pid=%s socket=%s", self.process.pid,
                 self.socket_path)
        return self

    @property
    def alive(self) -> bool:
        return self.process is not None and self.process.poll() is None

    @property
    def returncode(self):
        return None if self.process is None else self.process.poll()

    def wait_for_socket(self, timeout: float = 30.0, interval: float = 0.05) -> bool:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            try:
                if socket_answers(self.socket_path, timeout=min(interval, 0.05)):
                    return True
            except OSError as exc:
                # A busy moment passes; a path too long for a socket doesn't.
                if exc.errno == errno.ENAMETOOLONG:
                    raise
            if not self.alive:
                return False
            time.sleep(interval)
        return socket_answers(self.socket_path)

    def stop(self, grace: float = TERM_GRACE) -> None:
        """SIGTERM to the child, up to `grace` seconds for it to end, then its lifeline
        closed: the watchdog ends whatever of the child and its descendants is left
        (SIGTERM, then SIGKILL). Only the child's own pid is signalled here; it shares
        the host's process group."""
        proc, self.process = self.process, None
        if proc is not None:
            if proc.poll() is None:
                with contextlib.suppress(OSError):
                    proc.send_signal(signal.SIGTERM)
                with contextlib.suppress(subprocess.TimeoutExpired):
                    proc.wait(timeout=grace)
            lifeline = getattr(proc, "lifeline", None)
            if lifeline is not None:
                with contextlib.suppress(OSError):
                    lifeline.close()
            try:
                proc.wait(timeout=grace + moxi_proc.KILL_GRACE)
            except subprocess.TimeoutExpired:
                with contextlib.suppress(OSError):
                    proc.kill()
                with contextlib.suppress(subprocess.TimeoutExpired):
                    proc.wait(timeout=grace)
        if self._log is not None:
            with contextlib.suppress(OSError):
                self._log.close()
            self._log = None
        with contextlib.suppress(OSError):
            self.socket_path.unlink()

    def restart(self) -> "AppServer":
        self.stop()
        return self.start()


@dataclass(frozen=True)
class CodexLimits:
    """One reading of the account's Codex rate limits.

    `payload` is `account/rateLimits/read`'s answer as given, unparsed (the limits, and
    `accountId` and `planType` beside them); `received_at` is when it arrived (Unix
    seconds); `via` is `host` (a live Codex host read it) or `app-server` (an app-server
    started for this read)."""

    payload: dict[str, Any]
    received_at: float
    via: str


def codex_rate_limits(*, timeout_s: float = PULL_S) -> CodexLimits | None:
    """The account's Codex rate limits now, or None, with the reason logged.

    First a live Codex host that offers `usage`, newest first: its `usage.codex_limits`
    reads them on the host's own app-server. Else, when `codex` is on `PATH`, an
    app-server of its own on a private socket: `initialize`, `account/rateLimits/read`,
    and it is stopped again. Neither starts a thread, so no message is sent. A host that
    errs or does not answer passes to the next way while time is left; past `timeout_s`
    seconds, None."""
    deadline = time.monotonic() + timeout_s
    reading = _from_hosts(deadline)
    if reading is not None:
        return reading
    if time.monotonic() >= deadline:
        log.info("no Codex rate limits within %g s", timeout_s)
        return None
    try:
        binary = program()
    except Exception as exc:  # noqa: BLE001 - the pull answers None with the reason
        log.info("no Codex rate limits: no live Codex host answered and %s", exc)
        return None
    if binary is None:
        log.info("no Codex rate limits: no live Codex host answered and %s is not on "
                 "PATH", BINARY)
        return None
    try:
        return _from_app_server(binary, deadline)
    except Exception as exc:  # noqa: BLE001 - the pull answers None with the reason
        log.info("no Codex rate limits from an app-server of its own: %s",
                 str(exc).strip() or type(exc).__name__)
        return None


def _from_hosts(deadline: float) -> CodexLimits | None:
    from . import client

    try:
        live = client.sessions()
    except Exception as exc:  # noqa: BLE001 - no host is then the answer
        log.info("the live sessions could not be listed: %s", exc)
        return None
    try:
        for session in live:
            if session.harness != "codex" or "usage" not in session.capabilities:
                continue
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                return None
            try:
                answer = session.codex_limits(timeout_s=remaining)
            except Exception as exc:  # noqa: BLE001 - the next way is tried
                log.info("the Codex host pid %s did not read the rate limits: %s",
                         session.pid, exc)
                continue
            payload, at = answer.get("payload"), answer.get("received_at")
            if isinstance(payload, dict) and isinstance(at, (int, float)) \
                    and not isinstance(at, bool):
                return CodexLimits(payload, float(at), "host")
            log.info("the Codex host pid %s could not read the rate limits: %s",
                     session.pid, answer.get("reason") or "no reading")
    finally:
        for session in live:
            with contextlib.suppress(Exception):
                session.close()
    return None


def _from_app_server(binary: str, deadline: float) -> CodexLimits:
    """`account/rateLimits/read` on an app-server started for it, under a private
    directory of its own; the app-server is stopped and the directory removed after."""
    from .codex_ws import AppServerClient

    def left() -> float:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise TimeoutError("the time ran out")
        return remaining

    server_dir = Path(tempfile.mkdtemp(prefix="moxi-turns-limits-"))
    server = AppServer(server_dir / "app.sock", binary=binary)
    ws = None
    try:
        server.start()
        if not server.wait_for_socket(timeout=left()):
            raise AppServerOffline(f"the app-server did not open its socket "
                                   f"(exit {server.returncode})")
        ws = AppServerClient(server.socket_path, timeout=left())
        ws.connect(open_timeout=left())
        ws.initialize()
        payload = ws.call(LIMITS_READ, None, timeout=left())
        if not isinstance(payload, dict):
            raise AppServerOffline(f"{LIMITS_READ} answered {payload!r}")
        return CodexLimits(payload, time.time(), "app-server")
    finally:
        if ws is not None:
            ws.close()
        server.stop()
        shutil.rmtree(server_dir, ignore_errors=True)


__all__ = ["AppServer", "AppServerBusy", "BINARY", "CodexLimits", "LIMITS_READ",
           "NPM_ENTRY", "PROGRAM_KEY", "ProgramLaunchError", "ProgramMissing",
           "launch_argv", "native_program", "program", "windows_command_line",
           "LIMITS_UPDATED", "codex_rate_limits", "listen_argv", "socket_answers"]
