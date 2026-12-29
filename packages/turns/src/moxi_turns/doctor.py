"""turns' checks for `moxi doctor`: the announcement's `DOCTOR`.

`check()` yields `moxi.doctor.Row`s of module `turns`: its config, the start list, the
registered listeners (an after-tool row's floor that does not import fails its module's
row), the guards, the launch-additions contributors, the live endpoints (dead ones
are swept on the way; a `warn` row for one whose `session` answer counts after-tool
calls that came without their input and result, `after_tool_dropped`) and any version 1
endpoint directory left behind, the kept ends
(`kept ends`, and a `warn` row for each one older than a day, with its ref and its
asker, since turns removes none by age), the held copies of reporting children's reports
(`held copies`, and a `warn` row, named by its invocation, for each one held more than an
hour ago whose parent session has no live endpoint), when a live
Codex host last saw the account's rate limits (`codex limits`), the headless Claude
host's last transcript reading (`claude transcript mark`), the hook times,
and each harness adapter's rows (`ADAPTER_ROWS`: the Claude plugins, the placed copy,
`endpoint.json` and the Claude Code version; Codex, with the guards hook in the user's
Codex config; the OpenCode host's binary and the guards plugin in the user's OpenCode
plugin folder; Pi's extension file in the package, `pi` on PATH and turns' extension in
Pi's global extensions folder; turns' hook in Grok's hooks folder, and its run). turns
has no doctor command of its own. Harness probes run side by side, and a probe still
unanswered at the deadline gives its own warning.

The guard rows read the list as an endpoint would, in the doctor's own process (a guard's
`sessions` function is asked with the doctor's own environment): `guards` names each guard
on, its step, what turned it on and where it runs on each harness; `guard <id>` is `off`
for an available guard nobody turned on, with the command that turns it on, except for one
of turns' own guards that only a launch turns on (a `sessions` function and no switch: the
tool list and the run limit), whose line says so and offers none; `fail` for one on the
list that does not load, whose judge does not import or whose `match` does not compile,
and for a switch that fails the core's check or a `sessions` function that reads off,
listed or not, and `warn` for one on the list whose module is not installed, whose import
took over `IMPORT_WARN_MS`, or (the removal guard) when the installed Claude Code is newer
than the one its rule was checked against; `guard <id>: <harness>` says, as information,
that a guard on covers no call there, that the harness has no pre-tool point, that turns'
plugin or hook for it (OpenCode's, Grok's) isn't in place, that turns' Grok hook leaves
the guard out, or that the harness is not installed here. A harness that is not installed
(`GUARD_SETUPS`) is said so in the words of its plugin, hook, extension or runner rows, and
`guards` names no guard running there, whatever plugin or hook of turns' is left from before.
A guard's
breaks are records the core shows.
The doctor adds readings and denies nothing.
"""

from __future__ import annotations

import atexit
import importlib
import json
import os
import queue
import re
import shutil
import subprocess
import sys
import threading
import time
from collections.abc import Callable, Iterator
from concurrent.futures import Future, wait
from contextlib import suppress
from contextvars import ContextVar
from dataclasses import dataclass
from functools import partial

from moxi import doctor as moxi_doctor
from moxi import proc, times
from moxi.config import ConfigError

from . import adapters, client, config, held_copy, hooktimes, kept, listeners, protocol
from . import code as turns_code

MODULE = "turns"

#: `"package.module:function"` of each adapter's rows, in the order they are shown.
ADAPTER_ROWS: tuple[str, ...] = (
    "moxi_turns.claude_setup:rows", "moxi_turns.codex:rows", "moxi_turns.opencode:rows",
    "moxi_turns.pi_endpoint:rows", "moxi_turns.pi_setup:rows",
    "moxi_turns.grok_user:rows",
    "moxi_turns.terminal:rows",
)
#: Each harness's adapter class, whose `tool_points` say where a guard can run there.
HARNESS_CLASSES = adapters.ADAPTER_CLASSES
#: Where a guard runs on a harness with a pre-tool point.
GUARD_PLACES = {"claude": "in the runner", "codex": "behind the hook",
                "grok": "behind the hook", "opencode": "in the plugin",
                "pi": "in the extension"}
#: `"package.module:function"` saying whether the plugin turns places for a harness whose
#: adapter has no pre-tool point is in place: its guards run there when it is.
GUARD_PLUGINS: dict[str, str] = {"grok": "moxi_turns.grok_user:is_placed",
                                 "opencode": "moxi_turns.opencode_plugin:is_placed"}
#: The module that places turns' plugin or hook for a harness, by harness: its
#: `installed` says whether the harness is installed here, the test its setup step skips
#: by, and its `NOT_INSTALLED` is how its doctor rows say it isn't, which the guard rows
#: say too.
GUARD_SETUPS: dict[str, str] = {"claude": "moxi_turns.claude_setup",
                                "codex": "moxi_turns.codex_user",
                                "grok": "moxi_turns.grok_user",
                                "opencode": "moxi_turns.opencode_plugin",
                                "pi": "moxi_turns.pi_setup"}
#: A guard's import (its module's guards, then its judge) slower than this, in
#: milliseconds, is a warn.
IMPORT_WARN_MS = 10.0
#: How long an ACP adapter's version command may run, in seconds.
ACP_VERSION_WAIT_S = 5.0
#: When turns stops waiting for probes, from the start of its rows.
PROBES_DEADLINE_S = 8.5
PROBES_AT_ONCE = 8


class _Late(Exception):
    """The doctor stopped waiting for this answer."""


def _late_row(name: str) -> moxi_doctor.Row:
    return moxi_doctor.Row(
        MODULE, name, "warn", "the check had not finished when the doctor stopped waiting",
        problem="The check had not finished when the doctor stopped waiting",
        fix_words="Try the turns checks again", fix_command=["moxi", "doctor", MODULE])


_READS: ContextVar[_Reads | None] = ContextVar("turns_doctor_reads", default=None)


@dataclass(frozen=True)
class _VersionRead:
    argv: tuple[str, ...]
    started: Future[float]
    answer: Future[tuple[subprocess.CompletedProcess, float]]


class _Reads:
    """The commands of one doctor run, with a shared deadline and process cleanup."""

    def __init__(self, deadline: float):
        self.deadline = deadline
        self.reader = threading.current_thread()
        self._wanted: queue.SimpleQueue = queue.SimpleQueue()
        self._count = 0
        self._lock = threading.Lock()
        self._closed = False
        self._processes: set[proc.ProcId] = set()
        self._lifelines = set()
        self.acp = {}
        self.codex = {}
        self.opencode = {}
        self._versions = {}
        atexit.register(self.close)

    def submit[T](self, work: Callable[[], T]) -> Future[T]:
        answer: Future[T] = Future()
        self._wanted.put((work, answer))
        self._count += 1
        return answer

    def start(self) -> None:
        def work() -> None:
            _READS.set(self)
            while not self._closed and time.monotonic() < self.deadline:
                try:
                    check, answer = self._wanted.get_nowait()
                except queue.Empty:
                    return
                try:
                    value = check()
                    if time.monotonic() >= self.deadline:
                        raise _Late
                    answer.set_result(value)
                except BaseException as exc:  # the row reader receives the same exception
                    answer.set_exception(exc)

        for number in range(min(self._count, PROBES_AT_ONCE, os.cpu_count() or 1)):
            threading.Thread(target=work, daemon=True, name=f"turns-doctor {number}").start()

    def result[T](self, answer: Future[T], *, deadline: float | None = None) -> T:
        until = self.deadline if deadline is None else min(deadline, self.deadline)
        done, _ = wait([answer], timeout=max(0.0, until - time.monotonic()))
        if not done:
            raise _Late
        return answer.result()

    def row(self, name: str, answer: Future[moxi_doctor.Row]) -> moxi_doctor.Row:
        try:
            return self.result(answer)
        except _Late:
            return _late_row(name)

    def process(self, argv, *, timeout_s: float, **kwargs) -> subprocess.CompletedProcess:
        if self._closed or time.monotonic() >= self.deadline:
            raise _Late
        started = []

        def remember(process: proc.ProcId) -> None:
            with self._lock:
                if self._closed:
                    # An exception in the start callback makes proc.run end its tree.
                    raise _Late
                self._processes.add(process)
                started.append(process)

        try:
            return proc.run(argv, timeout_s=timeout_s, **kwargs,
                            on_start=remember, end_tree=True, end_leftovers=(os.name == "nt"),
                            grace_s=0)
        finally:
            with self._lock:
                self._processes.difference_update(started)

    def hold(self, lifeline) -> None:
        with self._lock:
            if self._closed:
                lifeline.close()
                raise _Late
            self._lifelines.add(lifeline)

    def drop(self, lifeline) -> None:
        with self._lock:
            self._lifelines.discard(lifeline)

    def version(self, argv, env, *, timeout_s: float) -> _VersionRead:
        key = tuple(argv), frozenset(env.items())
        if key in self._versions:
            return self._versions[key]
        started: Future[float] = Future()

        def run() -> tuple[subprocess.CompletedProcess, float]:
            started.set_result(time.monotonic())
            done = self.process(argv, timeout_s=timeout_s, env=env)
            return done, time.monotonic()

        reading = _VersionRead(tuple(argv), started, self.submit(run))
        self._versions[key] = reading
        return reading

    def version_answer(self, read: _VersionRead, *, timeout_s: float | None = None
                       ) -> subprocess.CompletedProcess:
        if timeout_s is None:
            return self.result(read.answer)[0]
        until = self.result(read.started) + timeout_s
        try:
            done, ended = self.result(read.answer, deadline=until)
        except _Late as exc:
            if until < self.deadline:
                raise subprocess.TimeoutExpired(read.argv, timeout_s) from exc
            raise
        if ended > until:
            raise subprocess.TimeoutExpired(read.argv, timeout_s)
        return done

    def opencode_version(self, binary: str) -> str | None:
        """The shared version answer, in the form the OpenCode host and plugin read."""
        from . import opencode

        answer = self.opencode.get(binary)
        if answer is None:
            return opencode.version_text(binary)
        try:
            done = self.version_answer(answer)
        except (OSError, subprocess.SubprocessError):
            return None
        lines = _process_text(done.stdout).splitlines()
        return lines[0].strip() if done.returncode == 0 and lines else None

    def windows_command(self, command: str, *, timeout_s: float, env,
                        stdin: bytes | None) -> subprocess.CompletedProcess:
        """Run a prequoted cmd line inside a job that closes with the doctor."""
        with self._lock:
            if self._closed or time.monotonic() >= self.deadline:
                raise _Late
            child = proc.tie(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                             stderr=subprocess.PIPE, env=env,
                             creationflags=subprocess.CREATE_NO_WINDOW)
            job = child.lifeline
            self._lifelines.add(job)
        try:
            stdout, stderr = child.communicate(stdin, timeout=timeout_s)
            return subprocess.CompletedProcess(command, child.returncode, stdout, stderr)
        finally:
            with self._lock:
                if job in self._lifelines:
                    self._lifelines.remove(job)
                    job.close()
            with suppress(subprocess.TimeoutExpired):
                child.wait(timeout=0.1)

    def close(self) -> None:
        with self._lock:
            self._closed = True
            active = tuple(self._processes)
            while self._lifelines:
                self._lifelines.pop().close()
        for process in active:
            proc.end_tree(process, grace_s=0, reap=False)
        atexit.unregister(self.close)


def _probe_process(argv, *, timeout_s: float, env, cwd=None, stdin_data=None):
    """A subprocess owned by the doctor, with the text shape its harness readers use."""
    reads = _READS.get()
    stdin = None if stdin_data is None else stdin_data.encode("utf-8")
    if isinstance(argv, str):
        done = reads.windows_command(argv, timeout_s=timeout_s, env=env, stdin=stdin)
    else:
        done = reads.process(argv, timeout_s=timeout_s, env=env, cwd=cwd, stdin_data=stdin,
                             no_window=True)

    def text(value: bytes) -> str:
        return value.decode("utf-8", errors="replace").replace("\r\n", "\n").replace("\r", "\n")

    return subprocess.CompletedProcess(argv, done.returncode, text(done.stdout), text(done.stderr))


def Row(name: str, *, ok: bool, detail: str, problem: str | None,  # noqa: N802 -- the adapter row protocol uses this constructor name
        fix: str | None = None, fix_words: str | None = None,
        fix_command: list[str] | None = None) -> moxi_doctor.Row:
    """An adapter's row in its old spelling: `ok` or not, read as `ok` or `fail`."""
    if fix is not None:
        return moxi_doctor.Row(MODULE, name, "ok" if ok else "fail", detail, fix,
                               problem=problem)
    return moxi_doctor.Row(MODULE, name, "ok" if ok else "fail", detail, problem=problem,
                           fix_words=fix_words, fix_command=fix_command)


def check() -> Iterator[moxi_doctor.Row]:
    deadline = time.monotonic() + PROBES_DEADLINE_S
    settings, row = _config()
    reads = _Reads(deadline)
    try:
        yield row
        ahead = _start_reads(settings, reads)
        yield from _check(settings, reads, ahead)
    finally:
        reads.close()


def _start_reads(settings, reads: _Reads) -> dict:
    from . import claude_setup, codex_user, grok_user, opencode, opencode_plugin
    from .acp import profiles

    binary = opencode.resolve_binary()
    if binary:
        reads.opencode[binary] = reads.version((binary, "--version"), dict(os.environ),
                                              timeout_s=opencode.VERSION_TIMEOUT_S)
    for name in profiles.names():
        profile = profiles.get(name)
        prepared = _prepare_acp(profile, settings)
        command, version_cmd, _ = prepared
        answer = None
        if command and version_cmd:
            answer = reads.version(version_cmd, {**os.environ, **profile.spawn_env},
                                   timeout_s=ACP_VERSION_WAIT_S)
        reads.acp[name] = prepared, answer

    claude = claude_setup._claude()
    ahead = {
        "claude entry": reads.submit(claude_setup._user_scope_entry),
        "claude version": reads.submit(partial(claude_setup._run, [claude, "--version"]))
        if claude is not None else None,
        "grok hook": reads.submit(grok_user.row),
        "grok run": reads.submit(grok_user.run_row),
        "opencode plugin": reads.submit(opencode_plugin.row),
    }
    reads.codex = {codex_user.ROW: reads.submit(codex_user.row),
                   codex_user.RUN_ROW: reads.submit(codex_user.run_row)}
    reads.start()
    return ahead


def _check(settings, reads: _Reads, ahead: dict) -> Iterator[moxi_doctor.Row]:
    from . import grok_user, opencode, opencode_plugin

    def claude_version():
        return reads.result(ahead["claude version"])

    yield from _ready_wait_rows(settings)
    # A config that does not read leaves the start list at its default.
    registry = listeners.load()
    yield from _start_list(registry)
    yield from _listener_rows(registry)
    yield from _guard_rows(settings, claude_version=claude_version)
    yield from _additions_rows()
    yield from _endpoint_rows(settings, reads=reads)
    yield from _kept_rows()
    yield from _held_rows()
    yield _codex_limits_row()
    yield _field_row()
    yield from _hook_rows()
    for target in ADAPTER_ROWS:
        module_name, _, attr = target.partition(":")
        try:
            adapter_rows = getattr(importlib.import_module(module_name), attr)
            if target == "moxi_turns.claude_setup:rows":
                yield from adapter_rows(
                    read_entry=partial(reads.result, ahead["claude entry"]),
                    read_version=claude_version)
            elif target == "moxi_turns.codex:rows":
                token = _READS.set(reads)
                try:
                    built = adapter_rows()
                finally:
                    _READS.reset(token)
                yield from built
            elif target == "moxi_turns.opencode:rows":
                binary = next(iter(reads.opencode), None)
                if binary is None:
                    yield moxi_doctor.Row(
                        MODULE, "OpenCode binary (experimental host)", "off",
                        "opencode is not on PATH or in the installer's directory")
                else:
                    try:
                        text = reads.opencode_version(binary)
                    except _Late:
                        yield _late_row("OpenCode binary (experimental host)")
                    else:
                        yield opencode._binary_row(binary, text=text)
                yield reads.row(opencode_plugin.ROW, ahead["opencode plugin"])
            elif target == "moxi_turns.grok_user:rows":
                yield reads.row(grok_user.ROW, ahead["grok hook"])
                yield reads.row(grok_user.RUN_ROW, ahead["grok run"])
            else:
                yield from adapter_rows()
        except Exception as exc:  # noqa: BLE001 - a doctor reports, it does not raise
            yield Row(target, ok=False, detail=f"could not be checked: {type(exc).__name__}: {exc}",
                      problem="One of turns' checks could not run")


def _config():
    try:
        settings = config.load()
    except ConfigError as exc:
        return None, Row("config", ok=False, detail=str(exc), problem="The turns settings could not be read")
    allow = list(settings["commands.allow"])
    detail = (f"{settings.file}: {config.STOP_WAIT} {settings[config.STOP_WAIT]}, "
              f"listen.wait_ms {settings['listen.wait_ms']}, "
              f"commands.allow {', '.join(allow) or 'none'}, "
              f"start.limit_chars {settings['start.limit_chars'] or 'the ceiling'}")
    unknown = config.unknown_commands(allow)
    if unknown:
        return settings, moxi_doctor.Row(
            MODULE, "config", "warn",
            f"{detail}; commands.allow names {', '.join(unknown)}, which are not session "
            "commands and grant nothing",
            problem="Some commands allowed in the turns settings are not session commands",
            fix_words="Set commands.allow to only clear, exit and compact")
    return settings, Row("config", ok=True, detail=detail, problem=None)


def _ready_wait_rows(settings) -> Iterator[moxi_doctor.Row]:
    """A warning when `codex.ready_wait_s` is written below its least, which is read as
    that least."""
    from .codex_window import READY_WAIT_KEY, READY_WAIT_LEAST_S

    if settings is None or settings[READY_WAIT_KEY] >= READY_WAIT_LEAST_S:
        return
    yield moxi_doctor.Row(
        MODULE, READY_WAIT_KEY, "warn",
        f"{READY_WAIT_KEY} is written as {settings[READY_WAIT_KEY]} and read as "
        f"{READY_WAIT_LEAST_S}",
        problem="The Codex wait setting is too short, so turns uses the shortest it allows",
        fix_words="Set the Codex wait to the shortest turns allows",
        fix_command=["moxi", "config", "set", MODULE, READY_WAIT_KEY,
                     str(READY_WAIT_LEAST_S)])


def _start_list(registry: listeners.Registry) -> Iterator[moxi_doctor.Row]:
    """The start list's rows: one that names everything a start asks, the list's entries
    and then what is asked besides, and what is skipped with why; a warning for each
    module off the list whose `start` row is asked only while it is listed; and one for
    each file or run entry that adds nothing."""
    from moxi import modules

    plan = listeners.plan(registry, present=modules.present)
    every, skipped = listeners.asked(registry, plan)
    left_out = listeners._left_out(None)
    skipped += tuple((one.name, listeners.SKIPPED_LEFT_OUT) for one in every
                     if one.name in left_out)
    asked = ", ".join(one.name for one in every if one.listed) or "nothing"
    besides = ", ".join(one.name for one in every if not one.listed)
    said = "; ".join(f"{entry}: {why}" for entry, why in skipped)
    yield Row("start list", ok=True, problem=None,
              detail=f"asks {asked}" + (f"; besides the list, {besides}" if besides else "")
              + (f"; skipped {said}" if said else ""))
    for module, why in skipped:
        if why == listeners.SKIPPED_LISTED_ONLY:
            yield moxi_doctor.Row(MODULE, f"start list: {module}", "warn",
                                  f"the start row of {module} is asked only while "
                                  f"{module} is on start.order, and it is not, so it adds "
                                  "no start context",
                                  problem="A module's start context reaches no session "
                                  "because its start row is asked only while the module "
                                  "is on the start list",
                                  fix_words=f"Add {module} to start.order")
    for entry, why in plan.skipped:
        if listeners.is_file_entry(entry):
            yield moxi_doctor.Row(MODULE, f"start list: {entry}", "warn",
                                  f"this file entry adds nothing: {why}",
                                  problem="A file on the start list adds nothing",
                                  fix_words="Correct the path in start.order, or remove it")
        elif listeners.is_run_entry(entry):
            yield moxi_doctor.Row(MODULE, f"start list: {entry}", "warn",
                                  f"this run entry adds nothing: {why}",
                                  problem="A program on the start list adds nothing",
                                  fix_words="Correct the path in start.order, or remove it")


def _listener_rows(registry: listeners.Registry) -> Iterator[moxi_doctor.Row]:
    modules: dict[str, set[str]] = {}
    for listener in registry.listeners:
        modules.setdefault(listener.module, set()).update(listener.events)
    for name, events in sorted(modules.items()):
        yield Row(f"listener {name}", ok=True, problem=None, detail="registered for " + ", ".join(
            e for e in listeners.EVENTS if e in events))
    for b in registry.broken:
        yield Row(f"listener {b.module}", ok=False, detail=b.reason,
                  problem="Turns could not use a module's listeners")
    for listener in registry.listeners:
        # A floor is read only for a row naming `after-tool`.
        if listener.floor is None or listeners.AFTER_TOOL not in listener.events:
            continue
        try:
            listener.floor_function()
        except Exception as exc:  # noqa: BLE001 - a doctor reports, it does not raise
            yield Row(f"listener {listener.module}", ok=False,
                      problem="A listener's smallest result size could not be read, "
                      "so it has no minimum",
                      detail=f"the floor {listener.floor} of its row {listener.target} does not "
                      f"import: {type(exc).__name__}: {exc}; the row reads floor 0, "
                      "so it is asked after every call")
    for n in registry.notices:
        yield moxi_doctor.Row(MODULE, f"listener {n.module}", "warn", n.reason,
                              problem="Turns ignores part of a module's listener registration")


def _guard_rows(settings, *, claude_version=None) -> list[moxi_doctor.Row]:
    try:
        return list(_guards(settings, claude_version=claude_version))
    except Exception as exc:  # noqa: BLE001 - a doctor reports, it does not raise
        return [Row("guards", ok=False, detail=f"could not be checked: {type(exc).__name__}: {exc}", problem="The guards could not be checked")]


#: Which sentence leads when a guard has several faults. Detail keeps all of them.
_GUARD_PROBLEMS = {
    "setting": "One of the settings that can turn this guard on could not be read",
    "broken": "This guard is set to run, but it does not work",
    "missing": "This guard is set to run, but its module does not offer it",
    "newer": "This guard has not been checked with the installed Claude Code version",
    "slow": "This guard takes too long to load",
}


def _guards(settings, *, claude_version=None) -> Iterator[moxi_doctor.Row]:
    from . import guards
    from .guards import removal, run

    loaded = guards.load(env=os.environ)
    max_wait = guards.MAX_WAIT_MS if settings is None else settings[guards.MAX_WAIT_KEY]
    points = _tool_points()
    absent = _absent()
    fails: dict[str, list[tuple[str, str]]] = {}
    warns: dict[str, list[tuple[str, str]]] = {}
    fixes: dict[str, list[str]] = {}
    for p in loaded.problems:
        if p.kind in ("switch", "sessions"):
            fails.setdefault(p.id, []).append(("setting", p.reason))
        elif p.on:
            if p.kind == "missing":
                warns.setdefault(p.id, []).append(("missing", p.reason))
            else:
                fails.setdefault(p.id, []).append(("broken", p.reason))
            fixes[p.id] = ["moxi", "config", "set", MODULE, guards.ON_KEY, "--remove", p.id]

    places: dict[str, list[str]] = {}
    info: list[moxi_doctor.Row] = []
    for o in loaded.on:
        ms = loaded.import_ms.get(o.found.module, 0.0) if o.found.module else 0.0
        if o.guard.judge is not None:
            t0 = time.perf_counter()
            try:
                guards.judge_of(o.found)
            except Exception as exc:  # noqa: BLE001 - the guard's own fault, reported
                fails.setdefault(o.id, []).append((
                    "broken", f"its judge {o.guard.judge} does not import: "
                    f"{type(exc).__name__}: {exc}; each call it covers is a break"))
            ms += (time.perf_counter() - t0) * 1000
        if ms > IMPORT_WARN_MS:
            warns.setdefault(o.id, []).append((
                "slow", f"its import took {ms:.0f} ms, over {IMPORT_WARN_MS:g} ms"))
        where = places.setdefault(o.id, [])
        for harness in guards.HARNESSES:
            if harness in absent:
                info.append(moxi_doctor.Row(
                    MODULE, f"guard {o.id}: {harness}", "ok",
                    f"on, but {absent[harness]}, so it runs nowhere there"))
                continue
            if not points.get(harness, {}).get("pre"):
                if harness in GUARD_PLUGINS:
                    why = f"turns' plugin isn't in place for {harness}"
                else:
                    why = f"{harness} has no pre-tool point"
                info.append(moxi_doctor.Row(
                    MODULE, f"guard {o.id}: {harness}", "ok",
                    f"on, but {why}, so it runs nowhere there"))
                continue
            left = _left_out(harness, o)
            if left is not None:
                info.append(moxi_doctor.Row(MODULE, f"guard {o.id}: {harness}", "ok",
                                            f"on, but {left}"))
                continue
            try:
                entry = run.entry_for(o, harness, max_wait)
            except re.error as exc:
                fails.setdefault(o.id, []).append((
                    "broken", f"a match regex does not compile: {exc}"))
                continue
            if entry is None:
                info.append(moxi_doctor.Row(MODULE, f"guard {o.id}: {harness}", "ok",
                                            f"on, but it covers no call on {harness}"))
            else:
                where.append(f"{harness} {GUARD_PLACES.get(harness, '')}".rstrip())
        if o.id == "turns.removal" and o.guard.patterns("claude"):
            newer = _claude_newer_than(removal.CHECKED_CLAUDE, read_version=claude_version)
            if newer:
                warns.setdefault(o.id, []).append((
                    "newer", f"the installed Claude Code is {newer}, newer than "
                    f"{removal.CHECKED_CLAUDE}, which its rule was checked against; "
                    "Claude Code's own removal handling may have moved"))

    if loaded.on:
        yield Row("guards", ok=True, problem=None, detail="; ".join(
            f"{o.id} ({o.guard.step} step, on by "
            f"{' and '.join(_BY.get(b, b) for b in o.by)}): runs "
            f"{', '.join(places.get(o.id) or ['nowhere'])}" for o in loaded.on))
    else:
        yield Row("guards", ok=True, problem=None, detail="no guard is on")
    for f in loaded.off:
        if f.id in fails:
            continue
        detail = f.guard.doc or "available and off"
        fix: str | None
        if _launch_only(f):
            fix = None
            detail = (f"{detail.rstrip('.')}; a launch turns it on, in each session it "
                      "stamps")
        else:
            fix = (f"moxi config set {f.module} {f.guard.switch} true"
                   if f.module and f.guard.switch
                   else f"moxi config set turns {guards.ON_KEY} --add {f.id}")
            if f.guard.sessions:
                detail = (f"{detail.rstrip('.')}; it also runs in each session "
                          f"{f.guard.sessions} picks")
        yield moxi_doctor.Row(MODULE, f"guard {f.id}", "off", detail, fix)
    on_ids = {o.id: o for o in loaded.on}
    for gid in dict.fromkeys([*fails, *warns]):
        reasons = fails.get(gid, []) + warns.get(gid, [])
        command = fixes.get(gid)
        if command is None and gid in on_ids:
            command = _off_fix(on_ids[gid])
        kinds = {kind for kind, _ in reasons}
        problem = next(sentence for kind, sentence in _GUARD_PROBLEMS.items() if kind in kinds)
        yield moxi_doctor.Row(MODULE, f"guard {gid}", "fail" if gid in fails else "warn",
                              "; ".join(reason for _, reason in reasons), problem=problem,
                              fix_words="Turn the guard off" if command else None,
                              fix_command=command)
    yield from info
    yield _guard_coverage_row()


def _launch_only(found) -> bool:
    """Whether `found` is one of turns' own guards that only a launch turns on: it has a
    `sessions` function that reads the launch's stamp and no switch (the tool list, the
    run limit). Such a guard does nothing in a session its launch didn't stamp, so the
    doctor offers no command that turns it on."""
    return (found.module == MODULE and bool(found.guard.sessions)
            and not found.guard.switch)


def _left_out(harness: str, on) -> str | None:
    """Why turns' hook for `harness` doesn't run guard `on` there, which covers its calls;
    None when it does. Only Grok's hook leaves guards out (`grok_user.left_out`)."""
    if harness != "grok":
        return None
    from . import grok_user

    return grok_user.left_out(on)


def _guard_coverage_row() -> moxi_doctor.Row:
    """Which guard point each ACP harness reads, `guards` or `interaction-guards`, and
    whether an unattended launch of it may run with prompts off (`prompts_off_proved`)."""
    from .acp import profiles

    parts = []
    for name in profiles.names():
        profile = profiles.get(name)
        cover = "guards" if profile.pre_tool_complete else "interaction-guards"
        prompts = ("prompts off when unattended"
                   if profile.pre_tool_complete and profile.prompts_off_proved
                   else "keeps its prompts")
        parts.append(f"{name}: {cover}, {prompts}")
    detail = "; ".join(parts) if parts else "no ACP profile is registered"
    return moxi_doctor.Row(MODULE, "guard coverage", "ok", detail)


def _off_fix(on) -> list[str] | None:
    """The command that turns guard `on` off: off the list, else its switch off; None when
    only its `sessions` function turned it on."""
    from .guards import ON_KEY

    found = on.found
    if "list" in on.by:
        return ["moxi", "config", "set", MODULE, ON_KEY, "--remove", found.path or found.id]
    if "switch" in on.by and found.module and found.guard.switch:
        return ["moxi", "config", "set", found.module, found.guard.switch, "false"]
    return None


#: How the `guards` row says what turned a guard on.
_BY = {"list": "guards.run", "switch": "its switch", "sessions": "its sessions function"}


def _tool_points() -> dict[str, dict[str, bool]]:
    """Each harness's `tool_points`, read off its adapter's class; an adapter that does
    not import reads as having neither point. A harness in `GUARD_PLUGINS` has a pre-tool
    point while turns' plugin for it is in place, and none otherwise: a placed copy of
    any age judges its calls guards-only. So OpenCode's `pre` comes from
    `opencode_plugin.is_placed`, and its `after` from the class's read
    (`OpenCodeHarness.tool_points`, this turns' own plugin naming this environment's
    ping)."""
    out = {}
    for harness, target in HARNESS_CLASSES.items():
        module_name, _, attr = target.partition(":")
        try:
            out[harness] = dict(getattr(importlib.import_module(module_name),
                                        attr).tool_points())
        except Exception:  # noqa: BLE001 - a doctor reports, it does not raise
            out[harness] = {"pre": False, "after": False}
    for harness, target in GUARD_PLUGINS.items():
        module_name, _, attr = target.partition(":")
        try:
            placed = bool(getattr(importlib.import_module(module_name), attr)())
        except Exception:  # noqa: BLE001 - a doctor reports, it does not raise
            placed = False
        out[harness] = {**out.get(harness, {}), "pre": placed}
    return out


def _absent() -> dict[str, str]:
    """Each harness in `GUARD_SETUPS` that is not installed here, with its module's
    `NOT_INSTALLED`. A module that does not import, or whose `installed` raises, reads as
    installed: the harness's own rows report it."""
    out = {}
    for harness, module_name in GUARD_SETUPS.items():
        try:
            module = importlib.import_module(module_name)
            if not module.installed():
                out[harness] = module.NOT_INSTALLED
        except Exception:  # noqa: BLE001 - a doctor reports, it does not raise
            continue
    return out


def _version(text: str) -> tuple[int, ...] | None:
    m = re.match(r"(\d+)\.(\d+)\.(\d+)", text)
    return tuple(int(x) for x in m.groups()) if m else None


def _claude_newer_than(checked: str, *, read_version=None) -> str | None:
    """The installed Claude Code's version when it is newer than `checked`; None when it
    is not, or `claude --version` cannot say."""
    from . import claude_setup

    claude = claude_setup._claude()
    if claude is None:
        return None
    try:
        done = (claude_setup._run([claude, "--version"])
                if read_version is None else read_version())
    except Exception:  # noqa: BLE001 - the Claude rows report a failing claude
        return None
    installed = (done.stdout.split() or ["?"])[0]
    have, want = _version(installed), _version(checked)
    return installed if have is not None and want is not None and have > want else None


def _additions_rows() -> list[moxi_doctor.Row]:
    from . import additions

    try:
        return additions.rows()
    except Exception as exc:  # noqa: BLE001 - a doctor reports, it does not raise
        return [Row("additions", ok=False, detail=f"could not be checked: {type(exc).__name__}: {exc}", problem="The launch additions could not be checked")]


def _endpoint_rows(settings=None, *, reads: _Reads | None = None) -> Iterator[moxi_doctor.Row]:
    agent_records = _acp_agent_records()
    live = client.sessions()
    newest_record = turns_code.newest_record_mtime()
    yield Row("endpoints", ok=True, problem=None, detail=f"{len(live)} live under {client.runtime_dir()}")
    for s in live:
        info = s.info
        mod = f", mod {info['mod_version']}" if info.get("mod_version") else ""
        trouble = info.get("trouble")
        detail = (f"session {s.session_id or '(not yet known)'}; offers "
                  f"{', '.join(sorted(s.capabilities)) or 'nothing'}; endpoint "
                  f"{info.get('endpoint_version')}{mod}")
        code_state = info.get("code")
        code_warning = _code_warning(code_state, info, newest_record)
        code_detail = code_warning or _code_detail(code_state)
        if code_detail:
            detail += f"; {code_detail}"
        if trouble:
            detail += f"; {trouble}"
        if code_warning:
            problem = ("A live session runs from before the last Moxi update and reports "
                       "another problem" if trouble else
                       "A live session still runs from before the last Moxi update")
            restart = _restart_words(s.harness)
            yield moxi_doctor.Row(MODULE, f"endpoint {s.harness} pid {s.pid}", "warn", detail,
                                  problem=problem, fix_words=restart[:1].upper() + restart[1:])
        elif trouble:
            yield moxi_doctor.Row(MODULE, f"endpoint {s.harness} pid {s.pid}", "warn", detail,
                                  problem="A live session reports a problem")
        else:
            yield moxi_doctor.Row(MODULE, f"endpoint {s.harness} pid {s.pid}", "ok", detail)
        dropped = info.get("after_tool_dropped")
        if isinstance(dropped, dict) and dropped:
            counts = ", ".join(f"{row_id} {n}" for row_id, n in sorted(dropped.items()))
            yield moxi_doctor.Row(
                MODULE, f"endpoint {s.harness} pid {s.pid}: after-tool drops", "warn",
                "calls of a tool an after-tool row names whose input and result would not "
                f"fit a 4 MiB message, by row: {counts}; each row got the call with "
                "tool_io_dropped and neither",
                problem="Some tool calls were too large to hand to a module's listener",
                fix_words="In that module, read those results another way, or leave the tool "
                "out of the listener's tools option")
    if reads is None:
        yield from _acp_rows(settings, agent_records)
    else:
        yield from _acp_rows(settings, agent_records, reads=reads)
    yield from _orphaned_acp_rows(agent_records, {s.dir for s in live})
    for endpoint_dir in protocol.v1_endpoint_dirs(client.runtime_dir()):
        yield moxi_doctor.Row(
            MODULE, f"endpoints: v1 {endpoint_dir}", "warn",
            "an endpoint directory of turns 0.1, which this turns neither reads nor "
            "removes",
            problem="An old endpoint directory from turns 0.1 is left behind",
            fix_words="Reload that session's plugins or restart it; once no turns 0.1 "
            "session runs, remove the directory")


def _code_warning(value, info: dict, newest_record: float | None) -> str | None:
    """The held-code part of one live endpoint's row, or None when it is current."""
    if isinstance(value, dict):
        state = value.get("state")
        if state == "current":
            return None
        if state == "old":
            since = value.get("since")
            when = times.moment(since) if isinstance(since, (int, float)) else "an unknown time"
            packages = value.get("packages")
            names = [name for name in packages if isinstance(name, str)] \
                if isinstance(packages, list) else []
            changed = f" ({' and '.join(names)} changed)" if names else ""
            words = f"runs Moxi from before the update at {when}{changed}"
            asking = _asking_words(value)
            return f"{words}; {asking}" if asking else words
        return None
    started = info.get("started")
    if (isinstance(started, (int, float)) and newest_record is not None
            and started < newest_record):
        return (f"started before the last update at {times.moment(newest_record)}; "
                "which parts changed is not known")
    return None


def _asking_words(value: dict) -> str | None:
    """Where an old session's process holds the old-code line (`asks`), what became of
    it; None for a process that holds none, or one from before `asks`."""
    if value.get("asks") is not True:
        return None
    asked = value.get("asked")
    at = [t for t in asked if isinstance(t, (int, float)) and not isinstance(t, bool)] \
        if isinstance(asked, list) else []
    if len(at) >= 2:
        return (f"asked twice, the last at {times.moment(at[-1])}, and still running: "
                "restart it when it suits you")
    if at:
        return f"asked at {times.moment(at[0])} to restart at its next pause"
    return "it will be asked when it next runs"


def _code_detail(value) -> str | None:
    """A healthy endpoint row's explanation for code that cannot be judged."""
    if not isinstance(value, dict) or value.get("state") != "unknown":
        return None
    why = value.get("why")
    reason = why if isinstance(why, str) and why else "the endpoint gave no reason"
    return f"whether its held Moxi code is current is not known: {reason}"


def _restart_words(harness: str) -> str:
    if harness == "claude":
        return "exit the session, then resume it in Claude Code"
    if harness in ("codex", "opencode", "pi"):
        return "exit the session, then start or resume it"
    return "end the session, then start it again from where it was started"


def _acp_agent_records() -> list[tuple[object, dict, dict]]:
    """Readable ACP agent records, captured before dead endpoints are swept."""
    found = []
    for endpoint_dir in protocol.v2_endpoint_dirs(client.runtime_dir()):
        try:
            text = (endpoint_dir / protocol.ACP_AGENT).read_text(encoding="utf-8")
            record = json.loads(text)
        except (OSError, ValueError):
            continue
        if isinstance(record, dict):
            found.append((endpoint_dir, protocol.read_hello(endpoint_dir) or {}, record))
    return found


def _prepare_acp(profile, settings):
    """Resolve the command and the version call before the doctor starts its probes."""
    from .acp import profiles

    name = profile.name
    values = {} if settings is None else settings
    try:
        argv = profile.argv(values, os.environ)
    except profiles.NotInstalled as exc:
        return None, None, moxi_doctor.Row(MODULE, f"ACP {name}", "off", str(exc))
    except Exception as exc:  # noqa: BLE001 -- a doctor reports the profile fault
        return None, None, Row(f"ACP {name}", ok=False, problem="An agent's command could not be read",
                               detail=f"its command could not be read: {type(exc).__name__}: {exc}")
    command = _found_command(argv[0]) if argv else None
    if command is None:
        return None, None, argv[0] if argv else "an empty command"
    version_cmd = profile.version_cmd
    if version_cmd:
        default_argv = profile.command(values, os.environ)
        if profile.version_from_command:
            version_cmd = (command, *version_cmd[1:])
        elif version_cmd[:len(default_argv)] == default_argv:
            version_cmd = (*argv, *version_cmd[len(default_argv):])
        elif argv != default_argv:
            version_cmd = (*argv, *version_cmd[1:])
        if version_cmd[0] == argv[0] or (
                argv == default_argv and _stem(version_cmd[0]) == _stem(argv[0])):
            version_cmd = (command, *version_cmd[1:])
    else:
        version_cmd = argv
    return command, version_cmd, None


def _acp_rows(settings, records: list[tuple[object, dict, dict]], *,
              reads: _Reads | None = None) -> Iterator[moxi_doctor.Row]:
    """One base row for each registered ACP profile."""
    from .acp import profiles

    selected: dict[str, tuple[float, object, object]] = {}
    last_mcp: dict[str, tuple[float, object]] = {}
    unguarded: dict[str, dict[str, str]] = {}
    plugin_judged: dict[str, dict[str, str]] = {}
    for _, hello, record in records:
        harness = record.get("harness") or hello.get("harness")
        if not isinstance(harness, str):
            continue
        for key, into in (("unguarded", unguarded), ("plugin_judged", plugin_judged)):
            left = record.get(key)
            if isinstance(left, dict):
                into.setdefault(harness, {}).update(
                    {str(tool): str(why) for tool, why in left.items()})
        started = record.get("started")
        order = float(started) if isinstance(started, (int, float)) else 0.0
        if harness not in selected or order > selected[harness][0]:
            selected[harness] = (order, record.get("protocol_version"),
                                 record.get("agent_version"))
            last_mcp[harness] = (order, record.get("mcp"))
    installed = []
    versions: dict[str, str | None] = {}
    for name in profiles.names():
        profile = profiles.get(name)
        if reads is None:
            prepared, answer = _prepare_acp(profile, settings), None
        else:
            prepared, answer = reads.acp[name]
        command, version_cmd, asked = prepared
        if isinstance(asked, moxi_doctor.Row):
            yield asked
            continue
        _, protocol_version, agent_version = selected.get(name, (0.0, None, None))
        protocol_text = f"ACP v{protocol_version}" if isinstance(protocol_version, int) \
            else "no protocol version recorded"
        if command is None:
            yield moxi_doctor.Row(MODULE, f"ACP {name}", "off",
                                  f"{asked} was not found; {protocol_text}")
            continue
        installed.append(profile)
        try:
            if answer is None:
                done = proc.run(version_cmd, timeout_s=ACP_VERSION_WAIT_S,
                                env={**os.environ, **profile.spawn_env}, end_tree=True)
            else:
                done = reads.version_answer(answer, timeout_s=ACP_VERSION_WAIT_S)
            output = _process_text(done.stdout) or _process_text(done.stderr)
        except _Late:
            yield _late_row(f"ACP {name}")
            continue
        except subprocess.TimeoutExpired:
            yield moxi_doctor.Row(
                MODULE, f"ACP {name}", "warn",
                f"command {command}; its version command did not end within "
                f"{ACP_VERSION_WAIT_S:g} s; tested {profile.tested}; {protocol_text}",
                problem="An agent's version command did not finish in time")
            continue
        except Exception as exc:  # noqa: BLE001 -- a doctor reports a bounded probe
            yield moxi_doctor.Row(
                MODULE, f"ACP {name}", "warn",
                f"command {command}; its version could not be read: "
                f"{type(exc).__name__}: {exc}; tested {profile.tested}; {protocol_text}",
                problem="An agent's version could not be read")
            continue
        version = _first_version(output)
        if version is None and isinstance(agent_version, str):
            version = agent_version
        versions[name] = version
        state = "ok" if done.returncode == 0 and version == profile.tested else "warn"
        if done.returncode != 0:
            version_text = f"version command exited {done.returncode}"
            problem = "This agent's version command failed"
        elif version is None:
            version_text = "version not found"
            problem = "This agent's version command gave no version"
        else:
            version_text = f"version {version}"
            problem = "This agent's version is not the one turns was tested with"
        if profile.guard_list_tested is not None:
            version_text += f"; guard tool list read from {profile.guard_list_tested}"
        yield moxi_doctor.Row(
            MODULE, f"ACP {name}", state,
            f"command {command}; {version_text}, tested {profile.tested}; {protocol_text}",
            problem=problem)
    for name in profiles.names():
        yield _acp_mcp_row(profiles.get(name), last_mcp.get(name, (0.0, None))[1])
    for name in profiles.names():
        profile = profiles.get(name)
        if profile.guard_reach is not None:
            if profile in installed:
                yield _acp_reach_row(profile)
        elif isinstance(profile.hooks, profiles.HookPath):
            yield _acp_hook_guard_row(profile, settings)
        elif profile.guard_note is not None:
            yield _acp_guard_row(profile, unguarded.get(name, {}),
                                 plugin_judged.get(name, {}), settings,
                                 version=versions.get(name))
        if profile.doctor_rows is not None:
            for title, state, detail in profile.doctor_rows(os.environ):
                # A harness that isn't installed here has nothing to warn about.
                if state == "warn" and profile not in installed:
                    state, detail = "off", f"{profile.title} isn't installed here; {detail}"
                yield moxi_doctor.Row(MODULE, title, state, detail)
        if profile in installed:
            for what, detail in profile.doctor_notes.items():
                yield moxi_doctor.Row(MODULE, f"ACP {profile.name} {what}", "ok", detail)


_GUARD_REFUSAL = "A launch here would be refused, because the guards cannot check every call"
_GUARD_CHECK_FAILED = "The guard check before a launch failed"


def _acp_reach_row(profile) -> moxi_doctor.Row:
    """What the guards that are on judge on a harness that asks over ACP only for some
    calls: `fail` when one would refuse a launch in this folder."""
    reach = profile.reach(os.getcwd(), os.environ)
    detail = reach.note if reach.said is None else reach.said
    if reach.refuse is not None:
        detail = f"a launch here is refused: {reach.refuse}; {detail}"
    return moxi_doctor.Row(MODULE, f"ACP {profile.name} guards",
                           "ok" if reach.refuse is None else "fail", detail,
                           problem=_GUARD_REFUSAL)


def _acp_hook_guard_row(profile, settings=None) -> moxi_doctor.Row:
    """Whether the guards see every call of a harness that takes turns' hooks here."""
    from .acp.profiles import NotInstalled
    from .guards import GUARDS

    if profile.guard_check is not None:
        try:
            launch = _guard_launch(profile, settings)
            if (problem := profile.guard_check(launch)) is not None:
                return moxi_doctor.Row(MODULE, f"ACP {profile.name} guards", "fail", problem,
                                       problem=_GUARD_REFUSAL)
        except Exception as exc:  # noqa: BLE001 -- a doctor reports a failed check
            if isinstance(exc, NotInstalled):
                return moxi_doctor.Row(MODULE, f"ACP {profile.name} guards", "off", str(exc))
            return moxi_doctor.Row(
                MODULE, f"ACP {profile.name} guards", "fail",
                f"the pre-launch guard check failed: {type(exc).__name__}: {exc}",
                problem=_GUARD_CHECK_FAILED)
    here = sys.platform in profile.hooks.systems
    if here and profile.pre_tool_complete:
        systems = ", ".join({"darwin": "macOS", "linux": "Linux", "win32": "Windows"}
                            .get(system, system) for system in profile.hooks.systems)
        question_mode = next(g for g in GUARDS if g.name == "question-mode")
        unnamed = "" if question_mode.patterns(profile.name) else ", question mode among them,"
        typed = "" if profile.guard_note is None else f", but {profile.guard_note}"
        kinds = ("judges only what " if not profile.kind_tools else
                 f"judges the tools of {', '.join(sorted(profile.kind_tools))} and, for any "
                 "other kind, only what ")
        detail = (f"turns' hooks judge every tool call, a subagent's and an MCP call "
                  f"included{typed} ({profile.hook_proof or f'proved on {systems}'}; "
                  f"{profile.title} {profile.tested}); "
                  f"a guard that "
                  f"names no {profile.title} tool{unnamed} doesn't "
                  f"cover it, and one that names only ACP kinds of call {kinds}"
                  f"{profile.title} asks about; the launch names each one that is on")
    elif here and profile.guard_note is not None:
        # The hooks run here but don't see every call: the profile says which.
        detail = profile.guard_note
    else:
        system = {"darwin": "macOS", "linux": "Linux", "win32": "Windows"}.get(
            sys.platform, sys.platform)
        detail = (f"turns' hooks are not proved on {system}: the guards judge only "
                  "what the agent asks about, and a launch whose calls a guard covers is "
                  "refused")
    return moxi_doctor.Row(MODULE, f"ACP {profile.name} guards", "ok" if here else "warn",
                           detail,
                           problem="The guards are not proved on this system")


def _stem(word: str) -> str:
    return os.path.splitext(os.path.basename(word))[0]


def _acp_guard_row(profile, unguarded: dict[str, str],
                   plugin_judged: dict[str, str] | None = None,
                   settings=None, *, version: str | None = None) -> moxi_doctor.Row:
    """What the guards don't see on `profile`: the refusal its next launch here would get,
    in that launch's own words; else each tool a guard covers that runs unguarded, or that
    turns' plugin alone judges, here (by the harness's `version`) or in a session now live;
    the profile's note; and the guards whose tools turns doesn't know on that harness
    (`Profile.guard_unknown`)."""
    unguarded, plugin_judged = dict(unguarded), dict(plugin_judged or {})
    problem = unknown = None
    sentence = "Some calls a guard covers run without a guard"
    try:
        launch = _guard_launch(profile, settings)
        if not launch.argv or _found_command(launch.argv[0]) is None:
            return moxi_doctor.Row(MODULE, f"ACP {profile.name} guards", "off",
                                   f"{profile.title} was not found here")
        if profile.guard_check is not None:
            problem = profile.guard_check(launch)
            if problem is not None:
                sentence = _GUARD_REFUSAL
        if problem is None and profile.guard_gaps is not None:
            gaps, judged = profile.guard_gaps(launch, version)
            for tool, why in gaps.items():
                (plugin_judged if judged else unguarded).setdefault(tool, why)
        if profile.guard_unknown is not None:
            unknown = profile.guard_unknown(launch)
    except Exception as exc:  # noqa: BLE001 - a doctor reports a failed check
        problem = f"the pre-launch guard check failed: {type(exc).__name__}: {exc}"
        sentence = _GUARD_CHECK_FAILED

    def named(tools: dict[str, str]) -> str:
        return "; ".join(f"{tool} ({why})" for tool, why in sorted(tools.items()))

    said = []
    if unguarded:
        said.append(f"unguarded in a session here: {named(unguarded)}")
    if plugin_judged:
        said.append(f"judged only by turns' plugin: {named(plugin_judged)}")
    said.append(profile.guard_note if problem is None else problem)
    if unknown is not None:
        said.append(unknown)
    return moxi_doctor.Row(MODULE, f"ACP {profile.name} guards",
                           "fail" if problem is not None else "warn" if unguarded else "ok",
                           "; ".join(said), problem=sentence)


def _guard_launch(profile, settings):
    """A launch of `profile` from here, with the guards that are on, as its host reads it."""
    from . import guards
    from .acp.profiles import ProcessLaunch
    from .guards.run import entry_for

    entries = tuple(entry for on in guards.load(env=os.environ).on
                    if (entry := entry_for(on, profile.name, guards.MAX_WAIT_MS,
                                           reads_name=profile.reads_name,
                                           acp_match=True)) is not None)
    return ProcessLaunch(argv=profile.argv({} if settings is None else settings, os.environ),
                         cwd=os.getcwd(), env=os.environ, guards=entries)


def _acp_mcp_row(profile, last: object) -> moxi_doctor.Row:
    """The MCP path a tokened Moxi server takes on `profile`, whether the model's shells
    inherit its token variable, and each server's path at the harness's last launch."""
    from .acp import mcp

    path = mcp.harness_path(profile)
    if path == "skipped":
        detail = (f"path skipped: Moxi's MCP servers with a token, comms' tools among "
                  f"them, are off for {profile.title}")
    else:
        detail = f"path {path}"
        detail += ("; the model's shells never see a token variable"
                   if profile.mcp.shell_filter else
                   "; the model's shells inherit a token variable")
    if isinstance(last, dict) and last:
        detail += "; last launch: " + ", ".join(f"{server} {how}"
                                                for server, how in sorted(last.items()))
    return moxi_doctor.Row(MODULE, f"ACP {profile.name} MCP",
                           "warn" if path == "skipped" else "ok", detail,
                           problem="Moxi's MCP servers with a token are off for this agent")


def _found_command(word: str) -> str | None:
    if os.path.dirname(word):
        return word if os.path.isfile(word) else None
    return shutil.which(word)


def _process_text(value) -> str:
    if isinstance(value, bytes):
        return value.decode("utf-8", errors="replace").strip()
    return value.strip() if isinstance(value, str) else ""


def _first_version(text: str) -> str | None:
    found = re.search(r"(?<![0-9])([0-9]+(?:\.[0-9]+)+(?:[-+][0-9A-Za-z.-]+)?)", text)
    return None if found is None else found.group(1)


def _orphaned_acp_rows(records: list[tuple[object, dict, dict]], live_dirs: set) \
        -> Iterator[moxi_doctor.Row]:
    """Warn about an identity-matched ACP agent whose endpoint host is gone."""
    from moxi import proc

    for endpoint_dir, hello, record in records:
        if endpoint_dir in live_dirs:
            continue
        pid, started = record.get("pid"), record.get("started")
        if isinstance(pid, bool) or not isinstance(pid, int) \
                or isinstance(started, bool) or not isinstance(started, (int, float)):
            continue
        if not proc.alive(proc.ProcId(pid, float(started))):
            continue
        harness = record.get("harness") or hello.get("harness") or "ACP"
        yield moxi_doctor.Row(
            MODULE, f"orphaned {harness} agent pid {pid}", "warn",
            "the ACP agent is still running after its endpoint host ended; the doctor "
            "reports it and sends no signal",
            problem="An agent is still running after its host ended")


def _kept_rows(now: float | None = None) -> Iterator[moxi_doctor.Row]:
    """`kept ends`: how many there are; and one `warn` row for each older than a day."""
    now = time.time() if now is None else now
    found = [r for _, r in kept.records()]
    ages = [(r, now - r["settled_at"]) for r in found
            if isinstance(r.get("settled_at"), (int, float))]
    old = [(r, age_s) for r, age_s in ages if age_s > kept.OLD_S]
    yield Row("kept ends", ok=True, problem=None,
              detail=f"{len(found)} kept under {kept.kept_dir()}, {len(old)} older than a day")
    for record, age_s in old:
        age_h = age_s / 3600
        by = record.get("by")
        yield moxi_doctor.Row(
            MODULE, f"kept end {record['ref']}", "warn",
            f"asked by {by or 'an asker that gave no name'}, settled {age_h:.0f} h ago in session "
            f"{', '.join(record.get('session_ids') or ()) or '(not known)'}; not acked",
            problem="A finished result has waited more than a day for the one who asked for it",
            fix_words=f"It goes away once {by or 'the one who asked'} has taken the result "
            "and acked it (turns.ack)")


def _held_rows(now: float | None = None,
               live: set[str] | None = None) -> Iterator[moxi_doctor.Row]:
    """`held copies`: how many reporting children's copies are held; and one `warn` row
    for each held more than an hour ago whose parent session has no live endpoint
    (`live`, the live endpoints' session ids, read only when a copy is that old)."""
    now = time.time() if now is None else now
    found = [r for _, r in held_copy.records()]
    old = [(r, now - r["held_at"]) for r in found
           if isinstance(r.get("held_at"), (int, float))
           and now - r["held_at"] > held_copy.OLD_S]
    if old and live is None:
        live = {s.session_id for s in client.sessions() if s.session_id}
    stranded = [(r, age_s) for r, age_s in old if r.get("parent") not in (live or set())]
    yield Row("held copies", ok=True, problem=None,
              detail=f"{len(found)} held under {held_copy.held_dir()}, {len(stranded)} "
                     "older than an hour with no live parent")
    for record, age_s in stranded:
        age_h = age_s / 3600
        yield moxi_doctor.Row(
            MODULE, f"held copy {record['invocation']}", "warn",
            f"child {record.get('child') or '(not known)'} held its report {age_h:.0f} h "
            f"ago for parent session {record.get('parent') or '(not known)'}, which has "
            "no live endpoint, so no endpoint will place it",
            problem="A child session's report is held and its parent has no live turns endpoint",
            fix_words=f"To read the report, open {held_copy.path(record['invocation'])}; "
            "turns may remove it once it is a day old")


def _field_row() -> moxi_doctor.Row:
    """The headless Claude host's transcript check: the last Claude Code version
    whose transcript row held the mark, a warning for one that left none, and
    `not seen yet` when no host has recorded a reading."""
    from . import claude_host

    record = claude_host.read_field_record(os.environ)
    if record is None:
        return moxi_doctor.Row(MODULE, "claude transcript mark", "ok", "not seen yet")
    version = record.get("version")
    seen = f"Claude Code {version}" if isinstance(version, str) and version \
        else "a Claude Code"
    if record.get("marked") is True:
        return moxi_doctor.Row(MODULE, "claude transcript mark", "ok",
                               f"{seen} left the mark in its transcript when last seen")
    return moxi_doctor.Row(MODULE, "claude transcript mark", "warn",
                           f"{seen} left no mark in its transcript when last seen",
                           problem="Claude Code did not mark a message from turns as one "
                           "that nobody typed")


def _codex_limits_row() -> moxi_doctor.Row:
    """`codex limits`, information: when a live Codex host last saw the account's rate
    limits (its read after a load, a push from Codex, or a pull), the newest across the
    live hosts; or that no Codex session is live. Each host answers from its own record
    (`usage.codex_limits` with `cached`), so no app-server is asked."""
    live = client.sessions()
    newest = None
    hosts = unread = 0
    try:
        for s in live:
            if s.harness != "codex" or "usage" not in s.capabilities:
                continue
            hosts += 1
            try:
                answer = s.codex_limits(cached=True)
            except Exception:  # noqa: BLE001 - a doctor reports, it does not raise
                unread += 1
                continue
            at = answer.get("received_at")
            if isinstance(at, (int, float)) and not isinstance(at, bool) \
                    and (newest is None or at > newest[0]):
                newest = (at, answer.get("kind"), s.pid)
    finally:
        for s in live:
            s.close()
    if not hosts:
        return Row("codex limits", ok=True, problem=None, detail="no live Codex session")
    if newest is None:
        detail = f"no reading yet on {hosts} live Codex host{'s' if hosts > 1 else ''}"
    else:
        at, kind, pid = newest
        detail = f"last reading {times.moment(at, show_seconds=True)} ({kind or 'read'}), Codex host pid {pid}"
    if unread:
        detail += f"; {unread} host{'s' if unread > 1 else ''} did not answer"
    return Row("codex limits", ok=True, problem=None, detail=detail)


def _hook_rows() -> list[moxi_doctor.Row]:
    from . import module

    return hooktimes.rows(hooktimes.read(), budget=module.BUDGETS["hook_ms"])


__all__ = ["ADAPTER_ROWS", "check"]
