"""The shared runner for a harness's own usage command.

One reader per harness runs that harness's usage command and decodes its reply
into limits. Every reader shares this runner: the version check before every
run, the run through `moxi.proc.run`, the `commands/`
folder the command starts in, the deadlines, and the outcome words below. A
reader is one row of `READERS`: its harness, the command's arguments after the
program, the first version known to have the command, the settings that say how
often it runs and that turn it off, any extra environment variables and flags,
the environment variables it drops, its decoder, and the refusals it knows by
name in the command's stderr. A row may give its own words for any outcome
(`reasons`), naming `{program}`, `{name}`, `{version}`, `{min}`, `{terminal}` and
`{detail}` and `{exit_code}`. A row that supplies `stdin` runs its usage command
with that input, and the deadline ends the process tree. Other commands use
`leave_tree`. A row with `account_env` can select any account's environment.
Claude's direct answers use their own table.

A row with `terminal` set reads a screen in place of a command: the runner first asks
the core whether a private terminal can be opened (`NO_TERMINAL` when not, with no
process started), then runs the version check and calls `terminal` with the program, the
child environment, the `commands/` folder and a captured-run callable for any check it
runs before its screen. Grok's row is the one such row (`moxi_usage.grok_screen`). Such a
read can outlast the process that asked for it, so its attempt is written `NOT_FINISHED`
when it is claimed (`moxi_usage.limits`), and its own outcome replaces that at the end.

A row with `signed_in` set asks it, with the child environment and the `commands/`
folder, before any process starts: on False the outcome is `NOT_SIGNED_IN` and the
program is never started.

An outcome is a short word; `reason` gives its fixed words. No text a harness
prints goes into a reason, a log line or the store, beyond the version and exit
code the table names. Only stdout is decoded, and stderr is matched against the
reader's refusals and then dropped.

`run_due` runs the claimed readers side by side on worker threads, each
reader's version check and usage command in turn. On an interrupt the main
thread sets a stop flag, ends each running command's own process (never what
it started) and joins the pool, then raises the interrupt again. The flag is
checked when a command starts and before each command a reader runs, so a
reader that has not started its next command starts none. A read the flag
stops has the `interrupted` outcome.
"""

from __future__ import annotations

import logging
import os
import re
import shutil
import signal
import subprocess
import threading
import time
from collections.abc import Callable, Iterable, Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any

from moxi import proc

from . import antigravity_limits
from . import claude_limits
from . import muse_limits
from . import readings as store
from .harnesses import ANTIGRAVITY, CLAUDE, MUSE
from .readings import Reading

if TYPE_CHECKING:
    import sqlite3

log = logging.getLogger("moxi.usage")

#: Seconds a usage command may take.
COMMAND_TIMEOUT_S = 10.0
#: Seconds a `--version` check may take.
VERSION_TIMEOUT_S = 5.0
#: The first `X.Y.Z` in a version reply.
_VERSION = re.compile(r"(\d+)\.(\d+)\.(\d+)")

OK = "ok"
TURNED_OFF = "turned-off"
NOT_INSTALLED = "not-installed"
VERSION_NOT_STARTED = "version-not-started"
VERSION_TIMED_OUT = "version-timed-out"
VERSION_UNREAD = "version-unread"
TOO_OLD = "too-old"
NOT_STARTED = "not-started"
TIMED_OUT = "timed-out"
FAILED = "failed"
UNSUPPORTED = "unsupported"
OTHER_ACCOUNT = "other-account"
INTERRUPTED = "interrupted"
NO_TERMINAL = "no-terminal"
NOT_SIGNED_IN = "not-signed-in"
NOT_FINISHED = "not-finished"


@dataclass(frozen=True, kw_only=True, slots=True)
class Refusal:
    """One refusal a reader knows by name: `phrase` in the command's stderr
    gives `outcome`, whose words the reader's own table gives."""

    phrase: str
    outcome: str


@dataclass(frozen=True, kw_only=True, slots=True)
class Decoded:
    """A decoder's answer: the readings it read, and the ids of the parts it
    left out, by the harness's own window or bucket id. `outcome` names one of
    the reader's own outcomes when the reply says why it holds no reading."""

    readings: tuple[Reading, ...] = ()
    left_out: tuple[str, ...] = ()
    outcome: str | None = None


#: A decoder: stdout, when the reply was got, and the account it belongs to.
Decoder = Callable[..., Decoded]


@dataclass(frozen=True, kw_only=True, slots=True)
class Reader:
    """One harness's reader row (the module doc names each field). `program`
    names the executable when it is not the first program of the harness's row
    in the core harness table. `decode` reads the usage command's stdout; a row with
    `terminal` reads a screen instead (module doc), and its `args` are unused."""

    harness: str
    args: tuple[str, ...]
    min_version: tuple[int, int, int]
    pull_after_key: str
    switch_key: str
    source: str
    decode: Decoder
    program: str = ""
    extra_env: Mapping[str, str] = field(default_factory=dict)
    extra_flags: tuple[str, ...] = ()
    drop_env: tuple[str, ...] = ()
    refusals: tuple[Refusal, ...] = ()
    refusal_reasons: Mapping[str, str] = field(default_factory=dict)
    reasons: Mapping[str, str] = field(default_factory=dict)
    terminal: Callable[..., Any] | None = None
    signed_in: Callable[[Mapping[str, str], Path], bool] | None = None
    stdin: str | None = None
    account_env: Callable[[str, Mapping[str, str] | None], dict[str, str]] | None = None
    keep_answer: Callable[[sqlite3.Connection, str, Iterable[Reading]], int | None] | None = None


def _no_decode(stdout: Any, **_: Any) -> Decoded:  # noqa: ARG001 - a screen row decodes no stdout
    return Decoded()


def _grok_screen(program: str, **kw: Any) -> Any:
    from . import grok_screen

    return grok_screen.read(program, **kw)


def _grok_signed_in(env: Mapping[str, str], cwd: Path) -> bool:
    from . import grok_screen

    return grok_screen.has_sign_in(env, cwd)


#: Grok's words for its screen read's outcomes.
_GROK_REASONS = {
    "exited": "{program} dashboard exited before Moxi read its usage screen",
    "grok-service": ("a Grok background service is running ({program} leader list); Moxi "
                     "opens Grok's usage screen only while none runs, and tries again at "
                     "the next read"),
    "no-terminal": "reading Grok's usage screen needs a private terminal: {terminal}",
    "no-weekly": "Grok's usage screen shows no weekly limit",
    "not-finished": ("the last read of Grok's usage screen has not finished; Moxi tries "
                     "again at the next read"),
    "not-ready": ("{program} dashboard did not show its dispatch box within 20 seconds, "
                  "which can happen if Grok is signed out, its dashboard is off, or Grok "
                  "is asking a question such as whether to trust the folder."),
    "not-signed-in": ("Grok isn't signed in (Moxi found no Grok sign-in file and no API "
                      "key), so Moxi did not start it; sign in with {program} login"),
    "not-started": "{program} dashboard could not be started",
    "other-account": "{program} dashboard reads only the account Moxi runs as",
    "screen-changed": ("Grok's usage screen did not look as Moxi expects{detail}; a Grok "
                       "update may have changed it"),
    "service-unknown": ("Moxi could not tell from {program} leader list whether a Grok "
                        "background service is running, so it did not open Grok's usage "
                        "screen"),
    "too-old": ("{program} {version} is older than {min}, the first known to show its "
                "usage screen; update Grok"),
    "unread": ("Moxi could not read the weekly percent and reset on Grok's usage screen; a "
               "Grok update may have changed it"),
    "unsupported": "Moxi could not read Grok's usage screen",
}

#: Grok's row: its weekly limit read off `grok dashboard`'s `/usage` window.
GROK_READER = Reader(
    harness="grok", args=("dashboard",), min_version=(1, 0, 92),
    pull_after_key="limits.grok_pull_after_s", switch_key="limits.pull_grok",
    source="grok-screen", decode=_no_decode,
    extra_env={
        "GROK_DISABLE_AUTOUPDATER": "1",
        # Grok trusts Moxi's own empty commands folder for this launch alone and
        # writes no trust record.
        "GROK_FOLDER_TRUST": "0",
        "TERM": "xterm-256color",
    },
    reasons=_GROK_REASONS, terminal=_grok_screen, signed_in=_grok_signed_in)

#: The readers, one per harness. A harness reader adds its row here.
READERS: tuple[Reader, ...] = (
    Reader(harness=ANTIGRAVITY, args=("usage", "--json"), min_version=(1, 5, 22),
           pull_after_key="limits.antigravity_pull_after_s",
           switch_key="limits.pull_antigravity",
           source=antigravity_limits.SOURCE, decode=antigravity_limits.decode,
           extra_env={"AGY_CLI_DISABLE_AUTO_UPDATE": "true"}),
    Reader(
        harness=CLAUDE,
        args=("-p", "--input-format", "stream-json", "--output-format", "stream-json",
              "--verbose", "--safe-mode", "--setting-sources", "",
              "--no-session-persistence", "--tools", ""),
        min_version=(2, 1, 353), pull_after_key="limits.claude_pull_after_s",
        switch_key="limits.pull_claude", source=store.CLAUDE_USAGE,
        decode=claude_limits.decode, stdin=claude_limits.STDIN,
        account_env=claude_limits.account_env, extra_env={"DISABLE_AUTOUPDATER": "1"},
        keep_answer=store.keep_claude_answer,
        reasons={
            FAILED: "Claude Code exited {exit_code} when Moxi asked it for the account's limits",
            NOT_SIGNED_IN: "this account is signed out; sign in with `claude auth login`",
            NOT_STARTED: "Claude Code could not be started when Moxi asked for the account's limits",
            TIMED_OUT: "Claude Code did not answer within 10 seconds when Moxi asked "
                       "for the account's limits",
            TOO_OLD: "{program} {version} is older than {min}, the oldest Moxi reads "
                     "limits from; update Claude Code",
            UNSUPPORTED: "Moxi can't read this Claude Code's answer about limits; "
                         "a Claude Code update may have changed it",
            claude_limits.NO_PLAN: "Claude Code gave no plan limits for this account: "
                                   "it isn't signed in to a Claude plan, or its sign-in has run out",
            claude_limits.OLD_ANSWER: "Claude Code got no new limits from Anthropic, "
                                      "only the ones it remembered; it does that without a "
                                      "network, and when CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC "
                                      "is set",
            claude_limits.WRONG_SIGNIN: "this account's folder is signed in to another account",
        }),
    GROK_READER,
    Reader(harness=MUSE, args=("usage", "--json"), min_version=(1, 5, 0),
           pull_after_key="limits.muse_pull_after_s", switch_key="limits.pull_muse",
           source=muse_limits.SOURCE, decode=muse_limits.decode,
           extra_env={"MUSE_NO_AUTO_UPDATE": "1"}, drop_env=("META_API_KEY",),
           refusal_reasons={muse_limits.NO_DATA: muse_limits.NO_DATA_REASON}),
)


def reader_for(harness: str, readers: Sequence[Reader] | None = None) -> Reader | None:
    table = READERS if readers is None else readers
    return next((reader for reader in table if reader.harness == harness), None)


@dataclass(frozen=True, kw_only=True, slots=True)
class CommandRead:
    """One reader's outcome for one account: the `outcome` word, its fixed
    `reason` (None when `ok`), the usage command's `exit_code` when it ran, the
    version the last check read and whether it passed, how many readings were
    stored, and one note per part the decoder left out."""

    harness: str
    outcome: str
    reason: str | None = None
    exit_code: int | None = None
    version: str | None = None
    version_ok: bool | None = None
    added: int = 0
    notes: tuple[str, ...] = ()

    @property
    def ok(self) -> bool:
        return self.outcome == OK


def display_name(harness: str, env: Mapping[str, str] | None) -> str:
    from moxi.harnesses import display_name as core_name

    return core_name(harness, env)


def program_name(reader: Reader, env: Mapping[str, str] | None) -> str:
    """The bare program a reader runs: its own, or the first program of its
    harness's row in the core harness table."""
    if reader.program:
        return Path(reader.program).name
    from moxi.harnesses import known

    facts = known(env).get(reader.harness)
    if facts is not None and facts.programs:
        return facts.programs[0]
    return reader.harness


def reason_for(reader: Reader, outcome: str, *, env: Mapping[str, str] | None,
               version: str | None = None, exit_code: int | None = None,
               detail: str = "") -> str:
    """The fixed words of `outcome` for `reader`. No harness text goes in."""
    name = display_name(reader.harness, env)
    program = program_name(reader, env)
    if outcome in reader.reasons:
        minimum = ".".join(str(part) for part in reader.min_version)
        return reader.reasons[outcome].format(
            program=program, name=name, version=version, min=minimum, detail=detail,
            terminal=proc.terminal_here() or "", exit_code=exit_code)
    if outcome in reader.refusal_reasons:
        return reader.refusal_reasons[outcome]
    if outcome == TURNED_OFF:
        return f"reading {name}'s limits is turned off (limits.pull_{reader.harness})"
    if outcome == NOT_INSTALLED:
        return f"{name} is not installed, or {program} is not on PATH"
    if outcome == VERSION_NOT_STARTED:
        return f"{program} --version could not be started"
    if outcome == VERSION_TIMED_OUT:
        return f"{program} --version did not answer within 5 seconds"
    if outcome == VERSION_UNREAD:
        return f"{program} --version gave no version Moxi can read"
    if outcome == TOO_OLD:
        minimum = ".".join(str(part) for part in reader.min_version)
        return (f"{program} {version} is older than {minimum}, the first with "
                f"{program} usage --json; update {name}")
    if outcome == NOT_STARTED:
        return f"{program} usage could not be started"
    if outcome == TIMED_OUT:
        return f"{program} usage did not answer within 10 seconds"
    if outcome == FAILED:
        return f"{program} usage exited {exit_code}; is {name} signed in?"
    if outcome == UNSUPPORTED:
        return f"{program} usage gave a reply Moxi does not read (an older or newer shape)"
    if outcome == OTHER_ACCOUNT:
        return f"{program} usage reads only the account Moxi runs as"
    return outcome


def commands_dir(env: Mapping[str, str] | None = None) -> Path:
    """The empty folder usage commands start in: `commands/` beside the
    readings store, made when missing."""
    target_dir = store.path(env).parent / "commands"
    target_dir.mkdir(parents=True, exist_ok=True)
    return target_dir


def _setting(settings: Any, key: str, *, default: Any) -> Any:
    if settings is None:
        return default
    try:
        return settings[key]
    except (KeyError, TypeError):
        return default


def pull_after_s(reader: Reader, settings: Any) -> float:
    return float(_setting(settings, reader.pull_after_key, default=600))


def is_on(reader: Reader, settings: Any) -> bool:
    return bool(_setting(settings, reader.switch_key, default=True))


def _child_env(reader: Reader, usage_account_id: str,
               env: Mapping[str, str] | None) -> dict[str, str]:
    child = (dict(os.environ if env is None else env) if reader.account_env is None
             else reader.account_env(usage_account_id, env))
    for name in reader.drop_env:
        child.pop(name, None)
    child.update(reader.extra_env)
    return child


def _resolve(reader: Reader, env: Mapping[str, str] | None) -> str | None:
    name = program_name(reader, env)
    wanted = reader.program or name
    base = os.environ if env is None else env
    return shutil.which(wanted, path=base.get("PATH"))


def _text(data: Any) -> str:
    if data is None:
        return ""
    if isinstance(data, str):
        return data
    return bytes(data).decode("utf-8", errors="replace")


def _run(argv: list[str], *, timeout_s: float, env: Mapping[str, str],
         cwd: Path, on_start: Callable[[Any], None] | None,
         stdin: str | None = None) -> subprocess.CompletedProcess:
    if stdin is not None:
        return proc.run(argv, timeout_s=timeout_s, env=env, cwd=cwd, on_start=on_start,
                        stdin_data=stdin.encode("utf-8"), no_window=True)
    return proc.run(argv, timeout_s=timeout_s, env=env, cwd=cwd,
                    leave_tree=True, on_start=on_start)


def _is_stopped(stopped: Any) -> bool:
    if stopped is None:
        return False
    is_set = getattr(stopped, "is_set", None)
    if callable(is_set):
        return bool(is_set())
    if callable(stopped):
        return bool(stopped())
    return bool(stopped)


def read_one(reader: Reader, *, usage_account_id: str, source_root: str,
             now: float, days: float, env: Mapping[str, str] | None = None,
             on_start: Callable[[Any], None] | None = None,
             on_done: Callable[[], None] | None = None,
             stopped: Any = None) -> CommandRead:
    """Run one reader for one account and store what it reads. Never raises
    for a reader: any problem becomes its outcome. When `stopped` is set, no
    further command is started and the outcome is `interrupted`."""

    stop_flag = stopped if stopped is not None else getattr(on_start, "stopped", None)

    def is_stopped() -> bool:
        return _is_stopped(stop_flag)

    def guarded_on_start(started: Any) -> None:
        if on_start is not None:
            on_start(started)
        if is_stopped():
            _end_one_process(started)

    def done(result: CommandRead) -> CommandRead:
        if on_done is not None:
            on_done()
        return result

    def interrupted() -> CommandRead:
        return done(CommandRead(harness=reader.harness, outcome=INTERRUPTED))

    def failed(outcome: str, **kw: Any) -> CommandRead:
        return done(CommandRead(
            harness=reader.harness, outcome=outcome,
            reason=reason_for(reader, outcome, env=env,
                              version=kw.get("version"),
                              exit_code=kw.get("exit_code"),
                              detail=kw.get("detail", "")),
            notes=kw.get("notes", ()),
            exit_code=kw.get("exit_code"), version=kw.get("version"),
            version_ok=kw.get("version_ok")))

    program = program_name(reader, env)
    try:
        if reader.harness == CLAUDE:
            conn = store.open_store(env)
            try:
                refusal = claude_limits.refusal(conn, usage_account_id, now=now, env=env)
            finally:
                conn.close()
            if refusal is not None:
                return failed(refusal)
        found = _resolve(reader, env)
        if found is None:
            return failed(NOT_INSTALLED)
        if reader.terminal is not None and proc.terminal_here() is not None:
            return failed(NO_TERMINAL)
        child_env = _child_env(reader, usage_account_id, env)
        cwd = commands_dir(env)
        if reader.signed_in is not None and not reader.signed_in(child_env, cwd):
            return failed(NOT_SIGNED_IN)
        if is_stopped():
            return interrupted()
        try:
            version_run = _run([found, "--version"], timeout_s=VERSION_TIMEOUT_S,
                               env=child_env, cwd=cwd, on_start=guarded_on_start)
        except subprocess.TimeoutExpired:
            return interrupted() if is_stopped() else failed(VERSION_TIMED_OUT)
        except OSError:
            return interrupted() if is_stopped() else failed(VERSION_NOT_STARTED)
        if is_stopped():
            return interrupted()
        match = _VERSION.search(_text(version_run.stdout))
        if match is None:
            return failed(VERSION_UNREAD)
        version = ".".join(match.groups())
        parsed = tuple(int(part) for part in match.groups())
        if parsed < reader.min_version:
            return failed(TOO_OLD, version=version, version_ok=False)
        if is_stopped():
            return interrupted()
        if reader.terminal is not None:
            return _read_screen(reader, found, env=env, child_env=child_env, cwd=cwd,
                                now=now, days=days, usage_account_id=usage_account_id,
                                source_root=source_root, on_start=guarded_on_start,
                                is_stopped=is_stopped, done=done, failed=failed,
                                interrupted=interrupted, version=version)
        argv = [found, *reader.args, *reader.extra_flags]
        decode_context = {}
        if reader.harness == CLAUDE:
            decode_context = {"started_at": time.time(), "child_env": child_env}
        try:
            run = _run(argv, timeout_s=COMMAND_TIMEOUT_S, env=child_env, cwd=cwd,
                       on_start=guarded_on_start, stdin=reader.stdin)
        except subprocess.TimeoutExpired:
            return interrupted() if is_stopped() else failed(
                TIMED_OUT, version=version, version_ok=True)
        except OSError:
            return interrupted() if is_stopped() else failed(
                NOT_STARTED, version=version, version_ok=True)
        if is_stopped():
            return interrupted()
        stderr = _text(run.stderr)
        refused = _refused(reader, stderr, env=env, version=version,
                           exit_code=run.returncode)
        if refused is not None:
            return done(refused)
        if run.returncode != 0:
            return failed(FAILED, version=version, version_ok=True,
                          exit_code=run.returncode)
        try:
            decoded = reader.decode(run.stdout, observed_at=now,
                                    usage_account_id=usage_account_id,
                                    source_root=source_root, **decode_context)
        except Exception:  # noqa: BLE001 - a decoder's failure is its outcome
            log.warning("usage command read failed: %s %s", reader.harness, UNSUPPORTED)
            return failed(UNSUPPORTED, version=version, version_ok=True,
                          exit_code=run.returncode)
        if decoded.outcome is not None:
            return failed(decoded.outcome, version=version, version_ok=True,
                          exit_code=run.returncode)
        if not decoded.readings:
            return failed(UNSUPPORTED, version=version, version_ok=True,
                          exit_code=run.returncode)
        stamped = [reading._replace(source_root=source_root,
                                    usage_account_id=usage_account_id)
                   for reading in decoded.readings]
        conn = store.open_store(env)
        try:
            if reader.keep_answer is not None:
                added = reader.keep_answer(conn, usage_account_id, stamped)
            else:
                added = store.store(conn, stamped, now=now, days=days, env=env)
        finally:
            conn.close()
        if added is None:
            return failed(claude_limits.WRONG_SIGNIN, version=version, version_ok=True,
                          exit_code=run.returncode)
        notes = tuple(f"{program} usage left out {part}" for part in decoded.left_out)
        return done(CommandRead(harness=reader.harness, outcome=OK,
                                exit_code=run.returncode, version=version,
                                version_ok=True, added=added, notes=notes))
    except Exception:  # noqa: BLE001 - limits() never raises for a reader
        if is_stopped():
            return interrupted()
        log.warning("usage command read failed: %s %s", reader.harness, UNSUPPORTED)
        return failed(UNSUPPORTED)


def _read_screen(reader: Reader, found: str, *, env: Mapping[str, str] | None,
                 child_env: Mapping[str, str], cwd: Path, now: float, days: float,
                 usage_account_id: str, source_root: str,
                 on_start: Callable[[Any], None], is_stopped: Callable[[], bool],
                 done: Callable[[CommandRead], CommandRead],
                 failed: Callable[..., CommandRead],
                 interrupted: Callable[[], CommandRead], version: str) -> CommandRead:
    """Run a terminal row's screen read and store its reading. The exit code of a
    screen is not kept."""

    def captured(argv: list[str], timeout_s: float) -> subprocess.CompletedProcess:
        return _run(argv, timeout_s=timeout_s, env=child_env, cwd=cwd, on_start=on_start)

    assert reader.terminal is not None
    answer = reader.terminal(found, env=dict(child_env), cwd=cwd, now=now,
                             captured=captured, on_start=on_start, is_stopped=is_stopped)
    if is_stopped() or answer.outcome == INTERRUPTED:
        return interrupted()
    if answer.outcome != OK or answer.reading is None:
        return failed(answer.outcome, version=version, version_ok=True,
                      detail=answer.detail, notes=answer.notes)
    reading = answer.reading._replace(source_root=source_root,
                                      usage_account_id=usage_account_id)
    conn = store.open_store(env)
    try:
        added = store.store(conn, [reading], now=now, days=days, env=env)
    finally:
        conn.close()
    return done(CommandRead(harness=reader.harness, outcome=OK, version=version,
                            version_ok=True, added=added, notes=answer.notes))


def _refused(reader: Reader, stderr: str, *, env: Mapping[str, str] | None,
             version: str, exit_code: int) -> CommandRead | None:
    for refusal in reader.refusals:
        if refusal.phrase in stderr:
            return CommandRead(
                harness=reader.harness, outcome=refusal.outcome,
                reason=reason_for(reader, refusal.outcome, env=env),
                exit_code=exit_code, version=version, version_ok=True)
    return None


def _end_one_process(started: Any) -> None:
    """End the one process `started` names, and nothing it started."""
    pid = getattr(started, "pid", None)
    if not isinstance(pid, int) or pid <= 0:
        return
    current = proc.identity(pid)
    if current is None or abs(current.started - float(started.started)) >= 1.0:
        return
    if not proc.alive(current):
        return
    try:
        os.kill(pid, getattr(signal, "SIGKILL", signal.SIGTERM))
    except OSError:
        pass


def run_due(jobs: Sequence[Callable[..., Any]]) -> list[Any]:
    """Run `jobs` side by side, each given the callbacks that name its running
    command's process. On an interrupt, ends each running command's own
    process, joins the pool and raises the interrupt again."""
    active: dict[int, Any] = {}
    lock = threading.Lock()
    counter = [0]
    stopped = threading.Event()

    def callbacks() -> tuple[Callable[[Any], None], Callable[[], None]]:
        with lock:
            key = counter[0]
            counter[0] += 1

        def on_start(started: Any, *, _key: int = key) -> None:
            with lock:
                active[_key] = started
            if stopped.is_set():
                _end_one_process(started)

        on_start.stopped = stopped  # type: ignore[attr-defined]

        def on_done(*, _key: int = key) -> None:
            with lock:
                active.pop(_key, None)

        return on_start, on_done

    if not jobs:
        return []
    pool = ThreadPoolExecutor(max_workers=len(jobs))
    try:
        futures = [pool.submit(job, *callbacks()) for job in jobs]
        results = [future.result() for future in as_completed(futures)]
    except KeyboardInterrupt:
        stopped.set()
        with lock:
            running = list(active.values())
        for started in running:
            _end_one_process(started)
        raise
    finally:
        pool.shutdown(wait=True)
    return results


def outcome_reason(reader: Reader, outcome: str, *, env: Mapping[str, str] | None,
                   version: str | None = None, exit_code: int | None = None) -> str:
    return reason_for(reader, outcome, env=env, version=version, exit_code=exit_code)


__all__ = [
    # keep-sorted start
    "COMMAND_TIMEOUT_S",
    "CommandRead",
    "Decoded",
    "FAILED",
    "GROK_READER",
    "INTERRUPTED",
    "NOT_FINISHED",
    "NOT_INSTALLED",
    "NOT_SIGNED_IN",
    "NOT_STARTED",
    "NO_TERMINAL",
    "OK",
    "OTHER_ACCOUNT",
    "READERS",
    "Reader",
    "Refusal",
    "TIMED_OUT",
    "TOO_OLD",
    "TURNED_OFF",
    "UNSUPPORTED",
    "VERSION_NOT_STARTED",
    "VERSION_TIMED_OUT",
    "VERSION_TIMEOUT_S",
    "VERSION_UNREAD",
    "commands_dir",
    "display_name",
    "is_on",
    "outcome_reason",
    "program_name",
    "pull_after_s",
    "read_one",
    "reader_for",
    "reason_for",
    "run_due",
    # keep-sorted end
]
