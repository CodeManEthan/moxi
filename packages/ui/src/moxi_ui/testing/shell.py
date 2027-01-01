"""The test shell: a real shell in a process of its own, over this environment's modules.

`TestShell(home, ...)` starts `python -P -m moxi_ui.testing.run` with an environment of
its own: `HOME`, the XDG homes, `XDG_RUNTIME_DIR`, `TMPDIR` and `MOXI_HOME` all under
`home`, `PYTHONPATH` the `site` directories given (and nothing of this process's), and
the locale kept, with any `env` a test adds. `PATH` keeps temporary programs a test put
beside the shell's home first, then stand-ins for every harness program the core knows,
then the rest of the given path. `without` names harness programs the shell must not find:
their stand-ins are left out, along with every given PATH directory that holds one. Thus a
test's fake harness still runs unless it is left out, but neither the shell, its page
servers nor a command they start can reach a real harness program. The same stand-in
directory holds a `gh` signed in nowhere, so no page server reaches the machine's own `gh`
or GitHub unless a test puts a `gh` of its own first, and a GitHub token a test's `env`
names (`GH_TOKEN`, `GITHUB_TOKEN` and their enterprise forms) is taken out. They also keep
every file under `home`, and this process's own environment never reaches them.
`MOXI_TEST_RUN_PID`, the test kit's name for its pytest run, is passed on from this
process when set, so the core's agent test stops its process walk at the test run, as it
does in the test process. `MOXI_ANCHOR_HOME`, the test kits' stand-in for the
account's own folder, which places the core's record of the terminal's environment, is
passed on from this process (the test kit's fence sets it to the test's home), else set
under `home`: so the shell reads the record a test wrote with the kit's
`terminal_record`, and never the real account's. With `anchor_at_home`, it is set under
`home` whatever this process has: `ui_shells` gives that to a shell a fixture of wider
scope starts, whose process holds the run's anchor, which every such shell of the run
would otherwise share. The modules it serves are this
environment's installed ones, plus any installed as a distribution in a `site` directory.

A test reaches it three ways:

- a browser: `sign_in(page)` takes a Playwright page through a one-use ticket to the
  shell's document at `/m/ui/`;
- a signed-in session with no browser: `session()`, for routes and streams, one sign-in
  that every call reuses while the shell still honours it;
- the token routes the shell gives only the runtime file's holder: `call()`,
  `servers()`, `server()`, `wait_server()` and `kill()`.

**Gateway mode.** `TestShell(home, gateway=True)` runs the shell with its gateway, under
an environment that sets no Moxi locator variable: no `MOXI_HOME` and no `MOXI_<MODULE>_*`
(`MOXI_ANCHOR_HOME` is still set, and `MOXI_TEST_RUN_PID` passed on; neither names a module
or moves a root).
`HOME`, the XDG homes, `XDG_RUNTIME_DIR` and the temp directories still put every file
under `home`, so the shell, `moxi ui gateway pair` and `on`, and the doctor find one
runtime directory, as they do for a user. On Windows, where the roots come from the known
folders and not from those variables, platformdirs' `WIN_PD_OVERRIDE_APPDATA` and
`WIN_PD_OVERRIDE_LOCAL_APPDATA` point them under `home`. Two guards keep that environment
off the user's own system: `PYTEST_CURRENT_TEST` is set, so the core refuses every real
`systemctl`, `launchctl` or `schtasks` call a process under the shell asks for, and the
same stand-in directory also holds `tailscale` and `cloudflared`, so no tunnel provider
runs.
`moxi_ui.testing.phone` reaches such a shell's gateway from a browser.
"""

from __future__ import annotations

import collections
import http.client
import json
import os
import re
import subprocess
import sys
import threading
import time
from collections.abc import Callable, Iterator, Mapping, Sequence
from contextlib import contextmanager
from pathlib import Path
from typing import Any, BinaryIO

from moxi import files
from moxi.paths import ANCHOR_HOME_ENV, HOME_ENV
from moxi.terminal import TEST_RUN_PID_ENV

#: Seconds a test shell has to print its ready line.
START_TIMEOUT = 30.0
#: The default seconds of a session's sign-in and reads, a token route's call and
#: `wait_server`. A module's first request starts its page server before it answers,
#: which a loaded machine slows.
READ_S = 30.0
#: Seconds between two reads of the Modules page's value while a starting test shell has
#: listed no modules.
LISTED_EVERY_S = 0.25
#: Seconds a stopping test shell has before it is killed.
STOP_TIMEOUT = 15.0
#: Lines of the shell process's stderr kept for a failure's message.
STDERR_LINES = 200
#: The route `TestShell.session` reads to see that its kept sign-in is still honoured:
#: the Modules page's value, the shell's own, which reaches no page server.
SESSION_CHECK = "/m/ui/api/modules"

#: The variables passed on from this process, when set. `USERNAME` is the account's name
#: on Windows, where `getpass.getuser()` reads it, as a person's shell has it from the
#: terminal or the scheduled task it runs as. `MOXI_ANCHOR_HOME` is the test kit's
#: stand-in for the account's folder, so the shell reads the test's record;
#: `MOXI_TEST_RUN_PID` names the kit's pytest run, where the core's agent test stops its
#: process walk.
_KEPT = ("PATH", "LANG", "LANGUAGE", "SYSTEMROOT", "WINDIR", "COMSPEC", "PATHEXT",
         "USERNAME", ANCHOR_HOME_ENV, TEST_RUN_PID_ENV)
#: The variables that keep a test shell under its home; a test's `env` can't set them.
_OWNED = frozenset({"HOME", "XDG_CONFIG_HOME", "XDG_DATA_HOME", "XDG_STATE_HOME",
                    "XDG_CACHE_HOME", "XDG_RUNTIME_DIR", HOME_ENV, "TMPDIR", "TEMP", "TMP",
                    "USERPROFILE", "APPDATA", "LOCALAPPDATA", "PYTHONPATH",
                    "WIN_PD_OVERRIDE_APPDATA", "WIN_PD_OVERRIDE_LOCAL_APPDATA",
                    "PYTEST_CURRENT_TEST", ANCHOR_HOME_ENV})
#: A Moxi locator variable: `MOXI_HOME`, `MOXI_<M>_HOME`, `MOXI_<M>_<KIND>_HOME` or
#: `MOXI_<M>_RUNTIME_DIR`. Gateway mode sets none.
_LOCATOR = re.compile(r"MOXI_(?:HOME|[A-Z0-9_]+_(?:HOME|RUNTIME_DIR))")
#: The tunnel providers added to the harness stand-ins in gateway mode.
_GATEWAY_STAND_INS = ("tailscale", "cloudflared")
#: What the stand-in `gh` says, as a `gh` signed in nowhere does, with its exit code.
_GH_SIGNED_OUT = "To get started with GitHub CLI, please run:  gh auth login"
_GH_SIGNED_OUT_CODE = 4
#: The variables a `gh` takes a GitHub token from; a test shell's environment holds none.
_GH_TOKENS = ("GH_ENTERPRISE_TOKEN", "GH_TOKEN", "GITHUB_ENTERPRISE_TOKEN", "GITHUB_TOKEN")
_BROWSER = (("Sec-Fetch-Site", "same-origin"), ("Sec-Fetch-Mode", "cors"),
            ("Sec-Fetch-Dest", "empty"))


class ShellError(RuntimeError):
    """A test shell that did not start, or answered what a test helper can't use."""


def shell_env(home: str | os.PathLike, site: Sequence[str | os.PathLike] = (),
              extra: Mapping[str, str] | None = None, *,
              gateway: bool = False, anchor_at_home: bool = False,
              without: Sequence[str] = ()) -> dict[str, str]:
    """The whole environment a test shell under `home` runs with (see the module doc).

    `extra` adds variables of a test's own, or replaces a kept one such as `PATH`. Raises
    `ValueError` for a variable that keeps the shell under `home` (`HOME`, the XDG homes,
    `XDG_RUNTIME_DIR`, `MOXI_HOME`, the temp directories, `PYTHONPATH` and their Windows
    forms, and `MOXI_ANCHOR_HOME`), or a name or value that isn't a string. With
    `gateway`, the gateway mode's environment (see the module doc), which also refuses any
    Moxi locator variable. A GitHub token variable in `extra` is left out. With `anchor_at_home`, `MOXI_ANCHOR_HOME` is under `home`
    whatever this process has. `without` names built-in harness programs the shell must
    not find; any other name raises `ValueError`.
    """
    home = Path(home)
    extra = dict(extra or {})
    for key, value in extra.items():
        if not isinstance(key, str) or not isinstance(value, str):
            raise ValueError(f"a test shell's env maps names to strings, not {key!r}: {value!r}")
        if key.upper() in _OWNED:
            raise ValueError(f"a test shell's env can't set {key}: the shell sets it to keep "
                             "its files under its home")
        if gateway and _LOCATOR.fullmatch(key.upper()):
            raise ValueError(f"a gateway-mode test shell's env can't set {key}: a locator "
                             "variable moves the runtime directory, and the gateway takes "
                             "no hold under one")
    env = {key: value for key, value in os.environ.items()
           if key in _KEPT or key.startswith("LC_")}
    env["HOME"] = str(home)
    for key, rel in (("XDG_CONFIG_HOME", ".config"), ("XDG_DATA_HOME", ".local/share"),
                     ("XDG_STATE_HOME", ".local/state"), ("XDG_CACHE_HOME", ".cache")):
        env[key] = str(home / rel)
    env["XDG_RUNTIME_DIR"] = str(home / "run")
    if not gateway:
        env[HOME_ENV] = str(home / "moxi")
    for key in ("TMPDIR", "TEMP", "TMP"):
        env[key] = str(home / "tmp")
    if sys.platform == "win32":
        env["USERPROFILE"] = str(home)
        env["APPDATA"] = str(home / "AppData" / "Roaming")
        env["LOCALAPPDATA"] = str(home / "AppData" / "Local")
        if gateway:
            env["WIN_PD_OVERRIDE_APPDATA"] = env["APPDATA"]
            env["WIN_PD_OVERRIDE_LOCAL_APPDATA"] = env["LOCALAPPDATA"]
    if anchor_at_home or not env.get(ANCHOR_HOME_ENV):  # the shell's own home stands in
        env[ANCHOR_HOME_ENV] = env.get("LOCALAPPDATA") or str(home)
    if site:
        env["PYTHONPATH"] = os.pathsep.join(str(Path(path)) for path in site)
    env.update(extra)
    for key in _GH_TOKENS:
        env.pop(key, None)
    left_out = _without_names(without)
    env["PATH"] = _stand_in_path(home, env.get("PATH", ""), left_out,
                                 pathext=env.get("PATHEXT", ""))
    if gateway:
        env["PYTEST_CURRENT_TEST"] = os.environ.get("PYTEST_CURRENT_TEST") or "moxi_ui.testing"
    return env


def _stand_in_path(home: Path, path: str, without: Sequence[str] = (), *,
                   pathext: str = "") -> str:
    """`path` with `<home>/bin` after its leading paths under the test's temp root.

    Test fakes made beside a shell's home stay first. Everything else follows the
    stand-ins, so an installed harness program cannot win merely by being on the PATH
    pytest inherited.
    """
    where = str(home / "bin")
    parts = path.split(os.pathsep) if path else []
    parts = [part for part in parts
             if not any(_holds_program(part or os.curdir, name, pathext)
                        for name in without)]
    root = os.path.normcase(os.path.realpath(home.parent))
    before = 0
    for part in parts:
        if not part:
            break
        try:
            common = os.path.commonpath((root, os.path.normcase(os.path.realpath(part))))
        except ValueError:
            break
        if os.path.normcase(common) != root:
            break
        before += 1
    return os.pathsep.join([*parts[:before], where, *parts[before:]])


def _holds_program(part: str, name: str, pathext: str) -> bool:
    """Whether PATH directory `part` holds executable harness program `name`."""
    for candidate in _program_candidates(Path(part), name, pathext):
        if candidate.is_file() and (os.name == "nt" or os.access(candidate, os.X_OK)):
            return True
    return False


def _program_candidates(where: Path, name: str, pathext: str) -> tuple[Path, ...]:
    """Files PATH lookup considers for harness program `name` in `where`."""
    suffixes = ("",)
    if os.name == "nt":
        suffixes += tuple(suffix for suffix in pathext.split(os.pathsep) if suffix)
    return tuple(where / (name if not suffix else name + suffix) for suffix in suffixes)


def _harness_programs() -> tuple[str, ...]:
    """The program names in the core's built-in harness rows."""
    from moxi.harnesses import built_in

    programs = (program for facts in built_in().values() for program in facts.programs)
    return tuple(dict.fromkeys(programs))


def _without_names(given: Sequence[str]) -> tuple[str, ...]:
    """Validated, de-duplicated built-in harness programs in `given`."""
    known = set(_harness_programs())
    names = tuple(dict.fromkeys(given))
    unknown = [name for name in names if not isinstance(name, str) or name not in known]
    if unknown:
        raise ValueError(f"a test shell's without names built-in harness programs, not "
                         + ", ".join(repr(name) for name in unknown))
    return names


def _stand_in_names(*, gateway: bool) -> tuple[str, ...]:
    """The core harness programs, with the tunnel providers in gateway mode."""
    return tuple(dict.fromkeys([*_harness_programs(),
                                *(_GATEWAY_STAND_INS if gateway else ())]))


def write_stand_ins(home: str | os.PathLike, *, gateway: bool = False,
                    without: Sequence[str] = (), pathext: str | None = None) -> Path:
    """Write the shell's harness stand-ins into `<home>/bin`, plus tunnel-provider
    stand-ins in gateway mode. No stand-in is written for a harness program in `without`.
    Each says what it stands in for on stderr and exits 1. A `gh` signed in nowhere is
    written too: it says so on stderr, as `gh` does, and exits 4."""
    from moxi import files

    where = Path(home) / "bin"
    left_out = set(_without_names(without))
    for name in left_out:
        extensions = pathext or os.environ.get("PATHEXT", "")
        for candidate in _program_candidates(where, name, extensions):
            if candidate.is_file():
                candidate.unlink()
    for name in _stand_in_names(gateway=gateway):
        if name in left_out:
            continue
        said = f"{name}: a stand-in; no real {name} runs under the test shell"
        if sys.platform == "win32":
            files.atomic_write(where / f"{name}.cmd", f"@echo {said} 1>&2\r\n@exit /b 1\r\n")
        else:
            files.atomic_write(where / name, f"#!/bin/sh\necho '{said}' >&2\nexit 1\n",
                               mode=0o700)
    if sys.platform == "win32":
        files.atomic_write(where / "gh.cmd", f"@echo {_GH_SIGNED_OUT} 1>&2\r\n"
                                             f"@exit /b {_GH_SIGNED_OUT_CODE}\r\n")
    else:
        files.atomic_write(where / "gh", f"#!/bin/sh\necho '{_GH_SIGNED_OUT}' >&2\n"
                                         f"exit {_GH_SIGNED_OUT_CODE}\n", mode=0o700)
    return where


class TestShell:
    """One test shell under `home` (see the module doc). Use it as a context manager, or
    call `start()` and `stop()`.

    `site` are directories put on the shell's `PYTHONPATH`, where a test installs modules
    of its own. `child_args` go to every page server the shell starts (for example
    `("--idle-s", "0.5")`), and `leave_out` names installed modules the shell's snapshot
    leaves out, and as `<module>[<extra>]` extras that read not installed (`ui[gateway]`);
    a left-out module is out of the listing and each module's `requires`, reads `absent`
    in the catalogue, and its name as an extra reads not installed. `failed_for` shortens the seconds a page server's failed start answers
    with its failure (10 by default), for a test that waits out several. These reach only
    this shell: no setting or variable carries them. `port` is the port it binds on
    127.0.0.1, 0 (the default) for one the system picks. `env` adds variables to the
    shell's environment, which its page servers and the `moxi` commands it runs inherit
    (for example `{"GIT_CONFIG_NOSYSTEM": "1"}`); see `shell_env` for the ones it can't set.
    `gateway` runs the shell with its gateway, in gateway mode (see the module doc).
    `without` names built-in harness programs the shell and its children must not find.
    `checks` lets the shell run the doctor for its kept run. Without it (the default)
    `/m/ui/api/checks` and its run act answer with what is kept and start no doctor, so
    no test starts a process it did not ask for. `kept` is a doctor run to keep before the
    shell starts, `{"rows": [...], "at": ..., "error": ...}` as `/m/ui/api/checks` answers
    it: `start()` writes it to ui's `checks.json`, `at` the time it is written unless given
    (`YYYY-MM-DDTHH:MM:SSZ`), `error` None unless given; each row is a doctor row, `fix`
    and `needs` None unless given.
    """

    __test__ = False  # pytest: not a test class

    def __init__(self, home: str | os.PathLike, *, site: Sequence[str | os.PathLike] = (),
                 child_args: Sequence[str] = (), leave_out: Sequence[str] = (),
                 failed_for: float | None = None, port: int = 0,
                 env: Mapping[str, str] | None = None,
                 start_timeout: float = START_TIMEOUT, gateway: bool = False,
                 checks: bool = False, kept: Mapping[str, Any] | None = None,
                 anchor_at_home: bool = False,
                 without: Sequence[str] = ()):
        self.home = Path(home)
        self.site = tuple(Path(path) for path in site)
        self.child_args = tuple(str(arg) for arg in child_args)
        self.leave_out = tuple(leave_out)
        self.failed_for = None if failed_for is None else float(failed_for)
        self.bind_port = int(port)
        self.start_timeout = start_timeout
        self.gateway = bool(gateway)
        self.checks = bool(checks)
        self.kept = None if kept is None else dict(kept)
        self.without = _without_names(without)
        self.env = shell_env(self.home, self.site, env, gateway=self.gateway,
                             anchor_at_home=anchor_at_home, without=self.without)
        self.port: int | None = None
        self.info: Any = None
        self._process: subprocess.Popen | None = None
        self._stderr: collections.deque[str] = collections.deque(maxlen=STDERR_LINES)
        self._stderr_reader: threading.Thread | None = None
        self._signed_in: Session | None = None
        self._signing_in = threading.Lock()

    # -- the process ----------------------------------------------------------------------

    def __enter__(self) -> TestShell:
        self.start()
        return self

    def __exit__(self, *exc: object) -> None:
        self.stop()

    @property
    def url(self) -> str:
        """The shell's origin, `http://127.0.0.1:<port>`."""
        if self.port is None:
            raise ShellError("the test shell is not running")
        return f"http://127.0.0.1:{self.port}"

    def start(self) -> TestShell:
        """Start the shell and wait for a module listing without an error. Raises
        `ShellError`, with the shell's stderr, when it doesn't print its ready line in
        `start_timeout` seconds, or, with the listing's last error, when it has no such
        listing `start_timeout` seconds after that."""
        from moxi import proc
        from moxi.paths import Layout, python
        from moxi_ui.loopback.api import RuntimeInfo

        if self._process is not None:
            raise ShellError("the test shell is already started")
        for sub in ("tmp", "run"):
            (self.home / sub).mkdir(parents=True, exist_ok=True)
        os.chmod(self.home / "run", 0o700)
        write_stand_ins(self.home, gateway=self.gateway, without=self.without,
                        pathext=self.env.get("PATHEXT", ""))
        if self.kept is not None:
            self._write_kept()
        cwd = Layout("ui").runtime_dir(self.env, create=True)
        given: dict[str, Any] = {"child_args": list(self.child_args),
                                 "leave_out": list(self.leave_out), "port": self.bind_port,
                                 "gateway": self.gateway, "checks": self.checks}
        if self.failed_for is not None:
            given["failed_for"] = self.failed_for
        options = json.dumps(given)
        self._process = proc.spawn([python(), "-P", "-m", "moxi_ui.testing.run", options],
                                   lifeline="fd", env=self.env, cwd=cwd,
                                   stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        self._stderr_reader = threading.Thread(target=self._keep_stderr,
                                               args=(self._process.stderr,),
                                               name="moxi-ui-test-shell-stderr", daemon=True)
        self._stderr_reader.start()
        line = self._ready_line()
        ready = json.loads(line)
        self.port = ready["port"]
        self.info = RuntimeInfo(module="ui", server_id=ready["server_id"], pid=ready["pid"],
                                transport="tcp", address="127.0.0.1", port=ready["port"],
                                token=ready["token"], version=ready["version"],
                                started_at=ready["started_at"])
        threading.Thread(target=self._drain_stdout, name="moxi-ui-test-shell-stdout",
                         daemon=True).start()
        try:
            self._wait_listed()
        except BaseException:
            self._kill()
            raise
        return self

    def _wait_listed(self) -> None:
        """Wait for the Modules page's value to carry no error: the shell has listed its
        modules. The first request under /m/ waits for the shell's first snapshot; take
        that wait here, so no test's first page pays for it."""
        deadline = time.monotonic() + self.start_timeout
        session = self.session(timeout=self.start_timeout)
        while True:
            status, data = session.get("/m/ui/api/modules")
            if status != 200:
                raise ShellError(f"the test shell's modules route answered {status}"
                                 + self._stderr_text())
            error = data.get("error") if isinstance(data, dict) else "no value"
            if error is None:
                return
            if time.monotonic() >= deadline or not self.running:
                raise ShellError(f"the test shell listed no modules in "
                                 f"{self.start_timeout:g}s: {error}" + self._stderr_text())
            time.sleep(LISTED_EVERY_S)

    def _write_kept(self) -> None:
        """Write `kept` to ui's `checks.json`, as the shell keeps a run."""
        from moxi_ui.checks import CHECKS_FILE

        assert self.kept is not None
        rows = [{"fix": None, "needs": None, **row} for row in self.kept.get("rows", [])]
        at = self.kept.get("at") or time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        files.atomic_write(self.state_dir("ui") / CHECKS_FILE,
                           json.dumps({"at": at, "rows": rows, "error": self.kept.get("error")}))

    def _ready_line(self) -> str:
        assert self._process is not None and self._process.stdout is not None
        found: list[bytes] = []
        reader = threading.Thread(target=lambda: found.append(self._process.stdout.readline()),
                                  daemon=True)
        reader.start()
        reader.join(self.start_timeout)
        line = found[0].decode("utf-8", "replace").strip() if found else ""
        if not line.startswith("ready "):
            code = self._process.poll()
            self._kill()
            said = f"exited {code}" if code is not None else \
                f"printed no ready line in {self.start_timeout:g}s"
            raise ShellError(f"the test shell {said}" + self._stderr_text())
        return line[len("ready "):]

    def _keep_stderr(self, stream: BinaryIO | None) -> None:
        if stream is None:
            return
        for raw in stream:
            self._stderr.append(raw.decode("utf-8", "replace").rstrip("\n"))

    def _drain_stdout(self) -> None:
        stream = self._process.stdout if self._process else None
        if stream is not None:
            for _ in stream:
                pass

    def _stderr_text(self) -> str:
        time.sleep(0.2)  # let the reader take the last lines of an exited shell
        lines = list(self._stderr)[-40:]
        return (":\n" + "\n".join(lines)) if lines else " (its stderr was empty)"

    def stderr(self) -> list[str]:
        """The last lines the shell process wrote to its stderr."""
        return list(self._stderr)

    def _finish_stderr(self) -> None:
        reader, self._stderr_reader = self._stderr_reader, None
        if reader is not None:
            reader.join(STOP_TIMEOUT)

    def stop(self) -> int | None:
        """Stop the shell, and so every page server it started: close its lifeline and
        wait, then kill it after `STOP_TIMEOUT` seconds. Collect the last stderr lines
        and return the exit code."""
        process, self._process = self._process, None
        self._signed_in = None
        if process is None:
            return None
        try:
            process.lifeline.close()
        except OSError:
            pass
        try:
            return process.wait(STOP_TIMEOUT)
        except subprocess.TimeoutExpired:
            process.kill()
            return process.wait(STOP_TIMEOUT)
        finally:
            self.port = None
            self._finish_stderr()

    def _kill(self) -> None:
        process, self._process = self._process, None
        self._signed_in = None
        if process is not None:
            try:
                process.kill()
                process.wait(STOP_TIMEOUT)
            finally:
                self._finish_stderr()

    @property
    def running(self) -> bool:
        """Whether the shell process is still running."""
        return self._process is not None and self._process.poll() is None

    # -- where its files are --------------------------------------------------------------

    def runtime_dir(self, module: str) -> Path:
        """`module`'s runtime directory as the shell and its page servers see it."""
        from moxi.paths import Layout

        return Layout(module).runtime_dir(self.env)

    def state_dir(self, module: str) -> Path:
        """`module`'s state directory as the shell and its page servers see it."""
        from moxi.paths import Layout

        return Layout(module).state_dir(self.env)

    def config_file(self, module: str) -> Path:
        """`module`'s config file as `moxi config` in the shell's children sees it."""
        from moxi.paths import Layout

        return Layout(module).config_file(self.env)

    def moxi(self, *args: str, timeout: float = 60.0) -> subprocess.CompletedProcess:
        """Run `moxi <args>` as a user would beside this shell: in its environment, its
        output kept as text. Never in a terminal, so a command that asks a question takes
        its no-terminal path."""
        from moxi.paths import python

        return subprocess.run([python(), "-P", "-m", "moxi", *args], env=self.env,
                              cwd=self.home, stdin=subprocess.DEVNULL, capture_output=True,
                              text=True, timeout=timeout, check=False)

    def log_path(self) -> Path:
        """The shell's log file, where each page server's stderr goes."""
        return self.state_dir("ui") / "logs" / "shell.log"

    # -- signing in -----------------------------------------------------------------------

    def ticket(self) -> str:
        """A fresh one-use sign-in ticket, as `moxi ui open` mints one."""
        from moxi_ui.session import TICKETS_DIR, Tickets

        return Tickets(self.runtime_dir("ui") / TICKETS_DIR).mint()

    def signin_url(self) -> str:
        """A fresh sign-in URL, its ticket in the fragment."""
        from moxi_ui.session import signin_url

        if self.port is None:
            raise ShellError("the test shell is not running")
        return signin_url(self.port, self.ticket())

    def sign_in(self, page: Any) -> Any:
        """Sign the Playwright `page`'s browser context in, and leave the page on the
        shell's document at `/m/ui/` with ui's page placed. Returns the page.

        It is a first load (`moxi_ui.testing._first_load`). Loaded again, a page already on
        `/m/ui/` is signed in, so it reloads where it stands and the ticket's URL is never
        opened twice; a page refused on the way there signs in once more with a new
        ticket."""
        from . import _first_load

        document = self.url + "/m/ui/"

        def panel() -> None:
            page.locator("#moxi-panel > moxi-ui-page").wait_for(state="attached")

        def signed_in() -> None:
            page.goto(self.signin_url())
            page.wait_for_url(document)
            panel()

        def again() -> None:
            if page.url.split("#")[0] == document:
                page.reload()
                panel()
            else:
                signed_in()

        _first_load(page, signed_in, again)
        return page

    def session(self, *, timeout: float = READ_S) -> Session:
        """The shell's signed-in session with no browser: the cookie and the key a sign-in
        gives, sent the way the shell's document sends them, each request waiting up to
        `timeout` seconds.

        Every call reuses one sign-in. It reads `SESSION_CHECK` with it first, and signs in
        again only when the shell no longer honours it (a test that opened more browsers
        than the shell keeps sessions for pushed it out). The shell keeps a limited number
        of sessions and drops the least recently used one first, so a sign-in per call would
        push out a test's idle browser instead."""
        if self.port is None:
            raise ShellError("the test shell is not running")
        with self._signing_in:
            held = self._signed_in
            if held is not None and held.port == self.port:
                reused = Session(held.port, held.cookie, held.key, timeout=timeout)
                if reused.get(SESSION_CHECK)[0] == 200:
                    return reused
            self._signed_in = Session.sign_in(self.port, self.ticket(), timeout=timeout)
            return self._signed_in

    # -- the token routes -----------------------------------------------------------------

    def call(self, method: str, path: str, body: Any = None, *,
             timeout: float = READ_S) -> tuple[int, Any]:
        """One request to a shell route with the runtime file's token, as `moxi ui status`
        sends it: `(status, data)`.

        The transport gives the shell's proof one second inside `timeout`, and a shell
        stalled under load (a check's memory stall lasts seconds) misses it: the call
        raises `NotOurServer`. No other server can answer on this shell's port while its
        process runs, so a failed proof is tried again on a new connection while the
        process runs and `timeout` has time left. Nothing is sent before the proof, so no
        request is sent twice."""
        from moxi_ui.loopback.api import NotOurServer, call

        if self.info is None:
            raise ShellError("the test shell is not running")
        deadline = time.monotonic() + timeout
        while True:
            try:
                return call(self.info, method, path, body,
                            timeout=max(deadline - time.monotonic(), 0.0))
            except NotOurServer:
                process = self._process
                if process is None or process.poll() is not None \
                        or time.monotonic() >= deadline:
                    raise

    def servers(self) -> list[dict[str, Any]]:
        """The shell's page-server rows, `/m/ui/api/servers`'s `servers`."""
        status, data = self.call("GET", "/m/ui/api/servers")
        if status != 200:
            raise ShellError(f"/m/ui/api/servers answered {status}")
        return list(data["servers"])

    def server(self, module: str) -> dict[str, Any] | None:
        """`module`'s page-server row, or None when the shell has none for it."""
        return next((row for row in self.servers() if row["module"] == module), None)

    def wait_server(self, module: str, check: str | Callable[[dict[str, Any]], bool], *,
                    timeout: float = READ_S) -> dict[str, Any]:
        """Wait for `module`'s row to be in state `check` (or for `check(row)` to be
        true), and return it. Raises `AssertionError` after `timeout` seconds."""
        wanted = (lambda row: row["state"] == check) if isinstance(check, str) else check
        deadline = time.monotonic() + timeout
        row = None
        while True:
            row = self.server(module)
            if row is not None and wanted(row):
                return row
            if time.monotonic() >= deadline:
                raise AssertionError(f"{module}'s page server did not reach {check!r} in "
                                     f"{timeout:g}s; its row: {row}")
            time.sleep(0.05)

    def kill(self, module: str) -> int:
        """Kill `module`'s running page server outright, as a crash would end it, and
        return its pid. Raises `ShellError` when none is running."""
        import psutil

        row = self.server(module)
        if row is None or row["state"] not in ("running", "draining") or not row["pid"]:
            raise ShellError(f"{module} has no running page server: {row}")
        process = psutil.Process(row["pid"])
        process.kill()
        process.wait(STOP_TIMEOUT)
        return row["pid"]


class Session:
    """A signed-in session with no browser, over plain HTTP to the shell's listener."""

    def __init__(self, port: int, cookie: str, key: str, *, timeout: float = READ_S):
        self.port = port
        self.cookie = cookie
        self.key = key
        self.timeout = timeout

    @classmethod
    def sign_in(cls, port: int, ticket: str, *, timeout: float = READ_S) -> Session:
        """Redeem `ticket` at the shell's sign-in route, as the sign-in page does."""
        body = json.dumps({"ticket": ticket}).encode()
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=timeout)
        try:
            conn.request("POST", "/m/ui/api/signin", body=body, headers={
                "Origin": f"http://127.0.0.1:{port}", "Sec-Fetch-Site": "same-origin",
                "Sec-Fetch-Mode": "cors", "Sec-Fetch-Dest": "empty",
                "Content-Type": "application/json"})
            answer = conn.getresponse()
            data = answer.read()
            cookie = answer.getheader("Set-Cookie") or ""
        finally:
            conn.close()
        if answer.status != 200 or not cookie:
            raise ShellError(f"the sign-in answered {answer.status}")
        return cls(port, cookie.split(";", 1)[0], json.loads(data)["key"], timeout=timeout)

    def headers(self, *, act: bool = False) -> dict[str, str]:
        """The headers the shell's document sends on a route: the cookie, the key and
        Fetch Metadata, and for an act its `Origin` and JSON type."""
        headers = {"Cookie": self.cookie, "X-Moxi-Key": self.key, **dict(_BROWSER)}
        if act:
            headers["Origin"] = f"http://127.0.0.1:{self.port}"
            headers["Content-Type"] = "application/json"
        return headers

    def request(self, method: str, path: str, body: Any = None) -> tuple[int, Any]:
        """One request: `(status, data)`, `data` the parsed JSON or None."""
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=self.timeout)
        try:
            payload = None if body is None else json.dumps(body).encode()
            conn.request(method, path, body=payload, headers=self.headers(act=method == "POST"))
            answer = conn.getresponse()
            raw = answer.read()
        finally:
            conn.close()
        kind = answer.getheader("Content-Type") or ""
        return answer.status, (json.loads(raw) if raw and "json" in kind else None)

    def get(self, path: str) -> tuple[int, Any]:
        return self.request("GET", path)

    def post(self, path: str, body: Mapping[str, Any] | None = None) -> tuple[int, Any]:
        return self.request("POST", path, dict(body or {}))

    @contextmanager
    def stream(self, path: str, *, timeout: float | None = None) -> Iterator[Stream]:
        """A server-sent event stream at `path` (a module's stream route through the
        proxy, or `/m/ui/api/push?topics=...`), open for the `with` block."""
        conn = http.client.HTTPConnection("127.0.0.1", self.port,
                                          timeout=self.timeout if timeout is None else timeout)
        try:
            headers = {**self.headers(), "Accept": "text/event-stream"}
            conn.request("GET", path, headers=headers)
            yield Stream(conn.getresponse())
        finally:
            conn.close()


class Stream:
    """One open server-sent event stream. `status` is its answer's status."""

    def __init__(self, response: http.client.HTTPResponse):
        self.response = response
        self.status = response.status

    def event(self) -> tuple[str, Any]:
        """The next event, `(name, data)` with `data` parsed as JSON; comments are
        skipped. Raises `EOFError` when the stream ends, and the socket's timeout when
        nothing comes in time."""
        name, data = "message", []
        while True:
            raw = self.response.readline()
            if not raw:
                raise EOFError("the stream ended")
            line = raw.decode("utf-8").rstrip("\r\n")
            if line == "":
                if data:
                    return name, json.loads("\n".join(data))
                name = "message"
                continue
            if line.startswith(":"):
                continue
            field, _, value = line.partition(":")
            value = value[1:] if value.startswith(" ") else value
            if field == "event":
                name = value
            elif field == "data":
                data.append(value)

    def until(self, check: Callable[[str, Any], bool]) -> tuple[str, Any]:
        """Read events until `check(name, data)` is true; return that event."""
        while True:
            name, data = self.event()
            if check(name, data):
                return name, data
