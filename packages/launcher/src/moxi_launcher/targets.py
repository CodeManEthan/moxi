"""Where a launch starts its session: this terminal, headless, a slot, or turns' ACP
host.

A target is looked up by the name the launch's `target` row holds (`get`), and is asked
three things, in this order:

1. `check(resolved)`: the live state it needs, before anything is composed or written. A
   refusal here writes nothing.
2. `prepare(composition, env)`: the command it will run, found before the launch row is
   written, so a harness that is not installed is refused with nothing written.
3. `start(launch)`: after the row is written (`spawning`), start the session, record the
   process and move the row to `started`, or end it `failed` with a reason.

**This terminal** (`terminal`, the default). The launcher becomes the harness. It writes
its own pid to the row (exec keeps it) and `started`, starts the detached deliverer when a
first turn is owed, then execs the harness in the launch's directory. On Windows, where
there is no exec, the harness command starts as a child with this terminal, its pid is
recorded, the deliverer is given that pid, and the launcher waits and exits with the
child's code. The command may start the harness through launcher processes; the
deliverer finds the nearest descendant host endpoint.
The environment it runs the harness in carries the start mark (`moxi.terminal.marked`),
which a replayed launch's environment, rebuilt from the one recorded, would otherwise
lack: a terminal the session hands out is then known as one Moxi started, even after
the launcher has gone, so no command typed in it writes the account's terminal record.

**Headless** (`headless`). The harness's non-interactive mode, with the brief as its
prompt, started detached under its waiter (`waiter`): the waiter, a detached launcher
process, starts the harness as its child in a session of its own (a detached process
group on Windows), stdin closed, its output appended to the run log
`STATE/runs/<request id>.log`, records the harness's pid and start time, and writes the
run's end when it exits. The target returns once the waiter has written the start. A launch with a
comms identity runs comms' wrapper with its headless flags instead, the brief on
`--brief`; the detached deliverer then starts with the wrapper's pid, as for this
terminal, to settle the bind (a name the wrapper could not take ends the row `failed`)
and send nothing, since no first turn is owed. A Codex launch under turns' host has no
prompt on its argv: the host runs with no window, and the deliverer, started with the
host's pid, sends the first turn through turns and ends the host once that turn ends. A
deliverer that can't start ends the wrapper or host (SIGTERM), and with it the session,
and the row `failed`.

**turns' ACP host** (`acp`; with turns and its ACP host installed). Any harness turns
has an ACP profile for runs under `moxi-turns-acp-host`, started detached under its
waiter as headless is, its output in the run log. The launch always waits for ready, up
to `ready.wait_s`, finding the session by the host's process; the ready session names the
id the agent gave, which the row learns with source `acp` (the row is written with
none). A first turn that is owed is then sent through turns, and the session goes on
after it. A host not ready in time, or with turns not loadable, is ended (SIGTERM) and the
row ends `failed`.

**A slot** (`slot`; with slots installed and supported). A launch that names
a slot (a number or a name) goes only there, and `check` refuses it when slots says it is
not launchable: as taken, naming who has it, when it is occupied or held (by a hold not
the launch's own: a replay may come with the hold on its slot), and as missing
when slots has no such slot (a session of its name with no registry row included). A
named slot whose session is gone, with no hold or the launch's own, is made again
(`create`) just before the start. One that names none takes the lowest slot with nothing
running in it, made again when it is missing, or a new one. A new one is recorded as a
`slot-made` event with its number, the launch's line says "made slot N: no slot was
free" (a failed launch's line too), and `Started.slot_made` is true. slots claims the
slot and opens the window in one step (`start`), with the launch's environment on that
command only; a relaunch goes back into its slot's ended run
pane (`respawn`), which keeps the pane, and a launch with the slot's hold passes it, which
ends with the start. slots keeps the launch's request id, session id and chain (the first
request id of its relaunches) as the slot's `meta`. The row records the slot, the pane and the
pane's pid (the harness's, since slots' trampoline execs it), and `started` once slots says
the command started, or `started` with reason `unconfirmed` when slots could not confirm it
either way (the ready wait decides), or `failed` with slots' exec line. A slot taken since
`check` ends the row `failed` with slots' reason, naming the holder (exit 3); slots' lock
held too long ends it `try-again` (exit 75); any other slots error (its registry
unreadable, slots failing) ends it `spawn-failed` with slots' words (exit 1). Nothing
retries. A system where slots' `supported()` says it can't run (not set up, or not a
system slots runs on), and an install without slots, are refused with a hint naming the
other two targets.

**How a slot launch ends.** A Claude slot launch with `startup.trust_dialog` on first marks
its folder trusted in Claude Code's config (`seed`), just before slots starts the session,
and records the outcome as a `trust-seed` event. Once the session runs, the launch reads it
at two points: the startup watch, over every screen on the launcher's startup list
(`startup`), and ready. With a ready signal (turns present, for a Claude session or Codex
under turns' host), every slot launch waits for ready after the watch, up to
`ready.wait_s`, whether or not it owes a first turn. Without one, nothing can confirm the
session got past its screens: the launch ends `started` with the reason `ready-unknown`,
and its line names the slot. A launch that owes a first turn sends it once ready, before it
returns.

What the launcher finds at those two points (a screen it won't answer,
`screen-not-answered`; one slots could not answer, `screen-mismatch`; no ready in time,
`no-ready`) depends on what the launch replaced. A launch that started a session where
none was running (a fresh launch or a resume) ends `failed` with it, exit 1. A relaunch has
already exited the session it replaces, so the new one is the seat now: the finding only
flags it. Its row stays `started`, the finding goes on the row as a `flagged` event with its
code and line, the launch's line says it, and `Started.finding` carries the code; a
relaunch held on a screen sends no first turn. In a launch the run queue did not make,
neither a failure nor a flag stops the session: it stays in its slot for a person to attach
to. A session that died during the watch fails every kind of launch (`exited`).

**A slot launch the run queue made** (`Launch.queued`) does not wait for a person at a
startup screen, since its job fails with the launch. With `startup.trust_dialog` off, a
Claude one reads whether Claude Code already trusts its folder (`seed.read_trust`), records
a `trust-check` event, and ends `failed`, `folder-untrusted` (exit 3), before slots starts
anything when it does not. One that fails while a screen on the startup list shows, at the
watch or at the last read of a session that never got ready, has its process tree ended
once the failure is stored, a relaunch included. Its pane dies, so its slot takes the next
launch. A `screen-ended` event records what came of the end, and the launch's line says it.
One not ready with no such screen showing keeps its session and its slot.

**The sweep.** A launch's run files (its run log, its system prompt file and its
settings run file) and the hash-named settings files of launches that keep skills
(`skills_dir`) are kept for `runs.keep_days` and then removed, and a run log past
`LOG_CAP` is cut from the front to fit, by the sweep each launch runs before it starts its
session. A file whose launch is
still running is left for a later sweep, since its process is still writing to it.
"""

from __future__ import annotations

import logging
import os
import re
import shutil
import signal
import sqlite3
import subprocess
import sys
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

from moxi import exit as exits
from moxi import files, proc, terminal
from moxi import times
from moxi.config import ConfigError
from moxi.paths import Layout

from . import catalog, first, identity, scratch, seed, skills, slots, startup, store
from .compose import Composition
from .compose.common import CODEX_INSTRUCTIONS_SUFFIX, SETTINGS_SUFFIX
from .compose.plain import BRIEF_SUFFIX
from .compose.plain import TERMINAL_WRAPPER

log = logging.getLogger("moxi.launcher.targets")

MODULE = "launcher"
#: The folder under the launcher's state root that holds every launch's run files.
RUNS = "runs"
#: A hash-named settings file in the skills folder (`skills.settings_path`).
_HELD_FILE = re.compile(r"[0-9a-f]{64}\.json")
#: The largest a run log is kept, in bytes; the sweep cuts a longer one from the front.
LOG_CAP = 8 * 1024 * 1024
#: The line a cut run log starts with.
CUT_LINE = "[the launcher cut {size} bytes from the front of this log]\n"
#: The suffix of a page server launch's request file, after its request id: what the page
#: server was asked for, which the launch job reads, and deletes when it ends.
REQUEST_FILE = ".request.json"
#: The suffix of a headless adapter's latest harness-turn result.
TURN_RESULT_FILE = ".turn.json"
#: The suffixes of a launch's run files, after its request id.
RUN_FILES = (".log", ".prompt.md", SETTINGS_SUFFIX, REQUEST_FILE, BRIEF_SUFFIX,
             TURN_RESULT_FILE, CODEX_INSTRUCTIONS_SUFFIX)
#: Reasons a row ends `failed` with when a start fails outright (exit 1).
SPAWN_FAILED = "spawn-failed"
NO_DELIVERER = "no-deliverer"
#: Reasons a launch with a comms identity ends `failed` with when comms' wrapper ends
#: before the harness starts: comms' daemon is not running (the wrapper exits 75), it
#: did not answer the bind in the wrapper's wait (75, from a wrapper that ends the launch
#: then), comms refused the name (3), or the wrapper failed otherwise (1, or any other
#: status). `COMMS_FAILED` is also the end of a wrapper that ends the launch on an
#: unanswered bind but is still alive, the name unbound, when the bind wait runs out.
COMMS_OFFLINE = "comms-offline"
COMMS_NO_ANSWER = "comms-no-answer"
IDENTITY_TAKEN = "identity-taken"
COMMS_FAILED = "comms-failed"
#: comms' wrapper's exit statuses for a bind that failed, by the reason they give. Its
#: 75 is not here: its reason depends on the wrapper and on what comms says (see
#: `settle_bind`).
WRAPPER_EXITS = {exits.REFUSED: IDENTITY_TAKEN}
#: How long the launcher waits for comms' wrapper to bind the name, with a comms whose
#: API does not say how long its wrappers wait (`BIND_WAIT`): such a comms' wrappers wait
#: at most 10 s for their adapter's word, then start the harness or exit.
BIND_WAIT_S = 15.0
#: What the launcher's bind wait adds to comms' `BIND_WAIT`, so that it outlasts every
#: wrapper's own wait.
BIND_MARGIN_S = 5.0
#: How often the bind wait looks.
BIND_POLL_S = 0.25
#: Reasons a failed row exits 1 with; any other failed reason is a refusal (3), except
#: those in `TRY_AGAIN_REASONS` (75).
FAILED_ERRORS = frozenset({SPAWN_FAILED, NO_DELIVERER, first.NO_READY,
                           first.HANDOFF_UNREADABLE, first.NO_TURNS, startup.EXITED,
                           startup.SCREEN_MISMATCH, startup.SCREEN_NOT_ANSWERED,
                           COMMS_FAILED})
TRY_AGAIN = "try-again"
#: Reasons a failed row exits 75 with: worth trying again as it was.
TRY_AGAIN_REASONS = frozenset({TRY_AGAIN, COMMS_OFFLINE, COMMS_NO_ANSWER})
#: slots' exec verdicts that start the row: the command started, or slots could not say
#: (the row's reason then); `failed` is the third.
STARTED = "started"
UNCONFIRMED = "unconfirmed"
#: The reason a slot launch ends `started` with when nothing can report its session ready.
READY_UNKNOWN = "ready-unknown"
#: The `events` kind of a finding that flags a relaunch instead of failing it.
FLAGGED = "flagged"
#: The event of a slot launch for which slots made a new slot, with its number.
SLOT_MADE = "slot-made"
#: The reason a Claude slot launch the run queue made ends `failed` with, before it takes
#: a slot, when Claude Code does not trust its folder and `startup.trust_dialog` is off.
NOT_TRUSTED = "folder-untrusted"
#: The event of a queued slot launch's end at a startup screen, with what came of it.
SCREEN_ENDED = "screen-ended"
#: The startup watch's findings that flag a relaunch: its session is running, held on a
#: screen. `exited` is not here: a session that died fails every launch.
FLAGGED_AT_SCREENS = frozenset({startup.SCREEN_NOT_ANSWERED, startup.SCREEN_MISMATCH})

WINDOWS = sys.platform == "win32"

# The calls a target starts processes through, named here so a test can stand in for
# them.
_execve = os.execve
_popen = subprocess.Popen
_spawn = proc.spawn


# -- refusals ---------------------------------------------------------------------------

class NoCommand(catalog.Refused):
    """The command a launch runs is not found. Nothing is written. Given the folder
    `cwd` it runs in, on Windows the refusal names a program of that name lying there and
    the `.\\name` that runs it."""

    code = "not-found"
    exit_code = exits.ERROR

    def __init__(self, command: str, what: str = "the harness", *,
                 cwd: str | None = None):
        self.command = command
        problem = f"{command} is not found on PATH; {what} can't be started"
        hint = f"install {command}, or put it on PATH"
        here = _in_cwd(command, cwd)
        if here is not None:
            problem = f"{problem}; write .\\{command} to run {here}"
            hint = f"write .\\{command} to run the one in its folder"
        super().__init__(None, problem, hint)


def _in_cwd(command: str, cwd: str | None) -> str | None:
    """On Windows, the program a bare `command` names in folder `cwd`, which a bare name
    doesn't run; None elsewhere, for a name with a folder, or when none lies there."""
    if not WINDOWS or cwd is None or os.path.dirname(command):
        return None
    return shutil.which(os.path.join(cwd, command))


#: The endings of a Windows batch file, which `cmd.exe` runs: such a command can't take
#: free text on its command line safely.
BATCH_ENDINGS = (".cmd", ".bat")


class BatchPrompt(catalog.Refused):
    """A launch whose first turn goes on the command line of a command found as a Windows
    batch file that the launcher can't run otherwise: a plain harness's, or, for a
    harness whose traits let its first turn ride a batch file (`batch_prompt`), one that
    is not npm's cmd-shim (`npm_shim`). Nothing is written."""

    code = "batch-prompt"

    def __init__(self, harness: str, command: str, *, shim_read: bool = False):
        cat = catalog.load(harness)
        files_at = [name for name, mode in cat.modes.items()
                    if mode.prompt == "file"]
        targets = sorted({t for name in files_at
                          for t in cat.modes[name].targets})
        name = cat.command or harness
        hint = (f"launch with --target {' or --target '.join(targets)}, which passes the "
                "first turn in a file" if targets
                else f"install a non-batch {name} command to pass the first turn safely")
        problem = (f"on this system {harness} is the batch file {command}, which can't "
                   "take free text on its command line safely")
        if shim_read:
            problem += (", and it is not an npm shim whose own program the launcher can "
                        "run itself")
            hint = f"install {name} with npm, or put a non-batch {name} first on PATH"
        super().__init__("target", problem, hint)


#: The line of npm's cmd-shim that runs its script: node (`"%_prog%"`, or in an older
#: shim `"%~dp0\node.exe"` or `node`), the script under the shim's folder, then every
#: argument (`%*`).
_SHIM_RUN = re.compile(
    r'(?:"%_prog%"|"%~?dp0%?\\node\.exe"|(?:^|\s)node)\s+'
    r'"%~?dp0%?\\(?P<script>[^"%\r\n]+)"\s+%\*\s*$', re.IGNORECASE | re.MULTILINE)
#: The line of npm's cmd-shim that makes `node` its program when no `node.exe` is beside
#: it; a shim for another program (`sh`) sets another.
_SHIM_NODE = re.compile(r'SET\s+"_prog=node"', re.IGNORECASE)
#: The line of npm's cmd-shim for a package whose command is a Windows program: the
#: program under the shim's folder, then every argument.
_SHIM_PROGRAM = re.compile(
    r'^\s*@?"%~?dp0%?\\(?P<program>[^"%\r\n]+\.exe)"\s+%\*\s*$',
    re.IGNORECASE | re.MULTILINE)
#: The most of a batch file read to tell whether it is npm's cmd-shim; the shim is a few
#: hundred bytes.
_SHIM_READ_CHARS = 16384


def npm_shim(command: str, env: Mapping[str, str]) -> tuple[str, ...] | None:
    """The words npm's cmd-shim `command` puts before its arguments, as the shim finds
    them: for a script, its node (the `node.exe` beside the shim, else `node` on `env`'s
    `PATH`) and the script; for a Windows program, the program alone. None when `command`
    can't be read, is not such a shim (another batch file, or a shim for a script of a
    program other than node), or what it runs is not there."""
    try:
        with open(command, encoding="utf-8") as fh:
            text = fh.read(_SHIM_READ_CHARS)
    except (OSError, UnicodeDecodeError):
        return None
    shim_dir = os.path.dirname(os.path.abspath(command))
    native = _SHIM_PROGRAM.search(text)
    if native is not None:
        program = os.path.join(shim_dir, *native.group("program").split("\\"))
        return (program,) if os.path.isfile(program) else None
    found = _SHIM_RUN.search(text)
    if found is None or ("%_prog%" in found.group(0) and not _SHIM_NODE.search(text)):
        return None
    script = os.path.join(shim_dir, *found.group("script").split("\\"))
    beside = os.path.join(shim_dir, "node.exe")
    node = beside if os.path.isfile(beside) else shutil.which(
        "node", path=env.get("PATH", os.defpath))
    if node is None or not os.path.isfile(script):
        return None
    return node, script


def _batch_cuts(composition: Composition) -> bool:
    """Whether a batch file's command line would carry free text that `cmd.exe` cuts:
    the first turn, or a word with a line break, where `cmd.exe` ends the line."""
    return composition.prompt is not None or any(
        "\n" in word or "\r" in word for word in composition.argv[1:])


def runnable(composition: Composition, env: Mapping[str, str]) -> Composition:
    """`composition` as it runs: where the child's `PATH` finds its command as npm's
    cmd-shim (`npm_shim`) for a harness whose traits let its first turn ride a batch
    file (`catalog.traits`, `batch_prompt`: Claude and Codex), its argv runs what the
    shim runs, its node and script or its program, in the shim's place, so that no word
    passes through `cmd.exe`, which ends the command line at the first line break and
    reads `%` and `&` itself. Any other composition is given back as it is; a command
    that is not found is left for `prepare` to refuse."""
    if not composition.argv or not catalog.traits(composition.harness).batch_prompt:
        return composition
    try:
        command = find(composition.argv[0], env)
    except NoCommand:
        return composition
    shim = npm_shim(command, env) if command.lower().endswith(BATCH_ENDINGS) else None
    if shim is None:
        return composition
    return replace(composition, argv=(*shim, *composition.argv[1:]))


def command_of(composition: Composition, env: Mapping[str, str]) -> str:
    """The command `composition` runs as the child's PATH finds it (`find`). Raises
    `BatchPrompt` when what is found is a batch file and the first turn rides its
    command line, for a harness whose traits don't let it (`catalog.traits`,
    `batch_prompt`), a plain harness's among them. A harness whose traits let it (Claude,
    Codex) is refused when the batch file is not npm's cmd-shim (`npm_shim`) and its
    command line carries the first turn or a word with a line break; what npm's shim
    runs is run in its place (`runnable`)."""
    command = find(composition.argv[0], env)
    if not command.lower().endswith(BATCH_ENDINGS):
        return command
    if not catalog.traits(composition.harness).batch_prompt:
        if composition.prompt is not None:
            raise BatchPrompt(composition.harness, command)
        return command
    if _batch_cuts(composition) and npm_shim(command, env) is None:
        raise BatchPrompt(composition.harness, command, shim_read=True)
    return command


#: The hint every refusal of the slot target itself gives.
OTHER_TARGETS = "launch with --target terminal or --target headless"


class NoSlots(catalog.Refused):
    """A slot launch without slots installed. Nothing is written."""

    code = "no-slots"

    def __init__(self):
        super().__init__("target", "the slot target needs slots, which is not installed",
                         f"install moxi-slots, or {OTHER_TARGETS}")


class SlotsUnsupported(catalog.Refused):
    """A slot launch where slots can't run, as slots' `supported()` says. Nothing is
    written."""

    code = "unsupported"

    def __init__(self, why: str):
        super().__init__("target", f"slots can't run here: {why}", OTHER_TARGETS)


class SlotTaken(catalog.Refused):
    """A named slot that is not launchable because someone has it (held or occupied);
    `holder` names who. Nothing is written."""

    code = "slot-taken"

    def __init__(self, slot: object, problem: str, hint: str, holder: str | None = None):
        self.slot, self.holder = slot, holder
        super().__init__("slot", problem, hint)


class SlotMissing(catalog.Refused):
    """A named slot that slots has no slot for: none of that number or name, a session
    of that name with no registry row, or a registered slot whose session is gone.
    Nothing is written."""

    code = "slot-missing"

    def __init__(self, slot: object, problem: str, hint: str):
        self.slot = slot
        super().__init__("slot", problem, hint)


class SlotsBusy(catalog.Refused):
    """slots' lock, or its server, did not answer in its bound. Nothing is written."""

    code = "try-again"
    exit_code = exits.TEMPFAIL


class SlotsFailed(catalog.Refused):
    """slots could not be asked about the slot. Nothing is written."""

    code = "slots-failed"
    exit_code = exits.ERROR


# -- the shapes -------------------------------------------------------------------------

@dataclass(frozen=True)
class Launch:
    """What a target is handed to start: one launch, composed and in the launch log.

    `argv` is the composition's, as `preview` shows it; `command` the executable found for
    its first word, which the target runs it as. `env` is the child's whole environment,
    `cwd` its directory. `deliverer_env` is the launcher's own environment, the one the
    detached deliverer runs in and the one the launch's files are placed by (the launch
    log, the run files), None for this process's.

    For the slot target: `hold` is the slot hold the launch comes with, which lets it into
    the slot it holds and ends with its start; `respawn` starts it in the slot's ended run
    pane, keeping the pane; `chain` is the first request id of its chain of relaunches,
    kept in the slot's `meta` (None reads as the launch's own id); `queued` says the run
    queue made it, so it is refused or ended at a startup screen, never left there."""

    conn: sqlite3.Connection
    request_id: str
    composition: Composition
    argv: tuple[str, ...]
    command: str
    env: Mapping[str, str]
    cwd: str
    deliverer_env: Mapping[str, str] | None = None
    hold: str | None = None
    respawn: bool = False
    chain: str | None = None
    desktop: bool = False
    queued: bool = False
    #: Called with the pid the harness keeps just before this terminal execs it (Linux
    #: and macOS); the reason it returns ends the row `failed` with nothing started.
    before_exec: Callable[[int], str | None] | None = None

    @property
    def first_owed(self) -> bool:
        """Whether the session is owed a first turn that the sender delivers."""
        return self.composition.first is not None


@dataclass(frozen=True)
class Started:
    """What a target did: the state it left the row in, the reason with a `failed`, the
    process it started, the code the launch exits with, a line for the caller, the first
    turn's outcome when the target sent it itself, `finding`, the code of what flagged
    a relaunch (`screen-not-answered`, `screen-mismatch` or `no-ready`), else None, and
    `slot_made`, whether slots made a new slot for the launch because none was free."""

    state: str
    exit_code: int
    reason: str | None = None
    pid: int | None = None
    pane_id: str | None = None
    slot: str | None = None
    line: str = ""
    outcome: first.Outcome | None = None
    finding: str | None = None
    slot_made: bool = False


class Target:
    """One place a session starts. A subclass sets `name` and overrides what it needs."""

    name = ""

    def check(self, resolved: Any) -> list[catalog.Refused]:
        """The refusals of the live state this target needs; writes nothing."""
        return []

    def prepare(self, composition: Composition, env: Mapping[str, str]) -> str:
        """The command the launch's argv runs as. Raises a refusal (`NoCommand`) before
        anything is written."""
        return composition.argv[0]

    def start(self, launch: Launch) -> Started:
        raise NotImplementedError


# -- the targets ------------------------------------------------------------------------

class Terminal(Target):
    """This terminal: exec on Linux and macOS, a waited-for child on Windows."""

    name = "terminal"

    def prepare(self, composition: Composition, env: Mapping[str, str]) -> str:
        command = command_of(composition, env)
        if composition.first is not None or _wrapped(composition):
            try:
                first.deliverer_argv("-", 0)
            except FileNotFoundError:
                raise NoCommand("moxi", "the first turn's deliverer") from None
        return command

    def start(self, launch: Launch) -> Started:
        made, refused = _session_cap(launch)
        if refused is not None:
            return refused
        if WINDOWS:
            return self._start_child(launch, made)
        rid = launch.request_id
        command, argv = launch.command, list(launch.argv)
        if made is not None:
            # It execs into its scope: no waiter, so nothing binds it but its own root.
            try:
                argv = proc.capped_argv(made, [launch.command, *launch.argv[1:]])
            except OSError as exc:
                return fail(launch.conn, rid, SPAWN_FAILED,
                            f"{launch.argv[0]} was not started: {exc}")
            command = shutil.which(argv[0], path=launch.env.get("PATH")) or argv[0]
        pid = os.getpid()
        if launch.before_exec is not None:
            why = launch.before_exec(pid)
            if why is not None:
                return fail(launch.conn, rid, SPAWN_FAILED,
                            f"{launch.argv[0]} was not started: {why}")
        if made is None:
            _on_started(launch.conn, rid, pid)
        else:
            from . import jobcap

            cgroup = jobcap.planned_cgroup(made, launch.deliverer_env)
            with store.writing(launch.conn):
                store.add_values(launch.conn, rid, **{jobcap.CAP: {
                    **jobcap.described(made), "cgroup": cgroup, "pid": pid,
                    "started_at": store.now()}})
                _on_started(launch.conn, rid, pid)
        if launch.first_owed or _wrapped(launch.composition):
            failed = _start_deliverer(launch, pid)
            if failed is not None:
                return failed
        here = os.getcwd()
        sys.stdout.flush()
        sys.stderr.flush()
        try:
            os.chdir(launch.cwd)
            _execve(command, argv, terminal.marked(launch.env))
        except OSError as exc:
            os.chdir(here)
            return fail(launch.conn, rid, SPAWN_FAILED,
                           f"{launch.argv[0]} could not be started: {exc}")
        # Only a stand-in for exec returns.
        return Started("started", exits.OK, pid=pid)

    def _start_child(self, launch: Launch, made=None) -> Started:
        rid = launch.request_id
        try:
            if made is None:
                child = _popen([launch.command, *launch.argv[1:]],
                               env=terminal.marked(launch.env), cwd=launch.cwd)
            else:
                # Its job, which this process holds, keeps this terminal as a plain
                # child has it.
                child = _spawn([launch.command, *launch.argv[1:]], lifeline="watch",
                               env=terminal.marked(launch.env), cwd=launch.cwd, cap=made)
        except OSError as exc:
            return fail(launch.conn, rid, SPAWN_FAILED,
                           f"{launch.argv[0]} could not be started: {exc}")
        _on_started(launch.conn, rid, child.pid)
        failed = _start_deliverer(launch, child.pid) if launch.first_owed else None
        while True:
            try:
                code = child.wait()
                break
            except KeyboardInterrupt:
                # The harness has the terminal and takes its own Ctrl-C.
                continue
        if failed is not None:
            # The harness ran, but its first turn had no deliverer: the row says failed,
            # and so does the launch, with the code a retry of it would give.
            return replace(failed, pid=child.pid)
        if made is not None:
            from . import jobcap, waiter

            row = store.get(launch.conn, rid)
            if jobcap.job_limit_ended(row, code):
                store.add_event(launch.conn, waiter.ENDED,
                                {"at": store.now(), "cause": jobcap.MEMORY, "status": code},
                                request_id=rid)
        return Started("started", code, pid=child.pid)

class Headless(Target):
    """Headless: started detached, its output in the run log, and left. A launch under
    comms' wrapper also starts the detached deliverer with the wrapper's pid, which owes
    no first turn (the wrapper carries it on `--brief`) and settles the bind: a name the
    wrapper could not take ends the row `failed` with comms' cause. A launch under turns'
    Codex host with no window owes its first turn: the deliverer, started with the host's
    pid, sends it and ends the host once that turn ends (`first.deliver`). When the
    deliverer can't start, the wrapper or host gets SIGTERM, which ends its session, and
    the row ends `failed`, `no-deliverer`."""

    name = "headless"

    def prepare(self, composition: Composition, env: Mapping[str, str]) -> str:
        command = command_of(composition, env)
        if _wrapped(composition) or composition.first is not None:
            try:
                first.deliverer_argv("-", 0)
            except FileNotFoundError:
                raise NoCommand("moxi", "the first turn's deliverer") from None
        return command

    def start(self, launch: Launch) -> Started:
        rid = launch.request_id
        output = run_log(rid, launch.deliverer_env)
        argv = [launch.command, *launch.argv[1:]] if WINDOWS else list(launch.argv)
        try:
            pid = _under_waiter(launch, argv, output)
        except OSError as exc:
            return fail(launch.conn, rid, SPAWN_FAILED,
                           f"{launch.argv[0]}'s waiter could not be started: {exc}")
        except TimeoutError as exc:
            return fail(launch.conn, rid, SPAWN_FAILED,
                        f"{launch.argv[0]} was not started: {exc}")
        if pid is None:
            row = store.get(launch.conn, rid)
            reason = (row.reason if row is not None else None) or SPAWN_FAILED
            whys = [event.detail.get("why") for event in store.events(launch.conn, rid)
                    if event.kind == "start-failed"]
            why = whys[-1] if whys and whys[-1] else f"{launch.argv[0]} could not be started"
            return Started("failed", failed_exit(reason), reason=reason,
                           line=f"launch {rid} failed: {why}")
        if _wrapped(launch.composition) or launch.first_owed:
            try:
                first.start_deliverer(rid, pid=pid, env=launch.deliverer_env)
            except OSError as exc:
                # Nothing would watch the bind or send the first turn, and the row can't
                # say whether the name was taken: end the wrapper or host, which ends
                # the session, so nothing runs with no first turn while the row says
                # failed.
                _end_process(pid)
                what = ("watches its comms bind" if _wrapped(launch.composition)
                        else "sends its first turn")
                return replace(fail(
                    launch.conn, rid, NO_DELIVERER,
                    f"the deliverer that {what} could not be started ({exc}), so the "
                    f"headless session was ended (SIGTERM to pid {pid})"), pid=pid)
        return Started("started", exits.OK, pid=pid,
                       line=f"launch {rid} started headless, pid {pid}; its output goes "
                            f"to {output}")


class Acp(Target):
    """turns' shared ACP host, for a launch of any harness turns has an ACP profile for:
    started detached under its waiter, its output in the run log, then waited on until
    turns says the session is ready (`ready.wait_s`), found by the host's process. The
    ready session names the id the agent gave, which the row learns with source `acp`.
    When a first turn is owed it is sent then through turns (`first.send`), as a slot
    launch's is; the session goes on after it. A host that is not ready in time, or with
    turns not loadable here, gets SIGTERM, which ends its session, and the row ends
    `failed`. A launch with a comms name runs comms' ACP wrapper, which binds the name
    before it becomes the host: the bind is waited for first (`settle_bind`), and a
    wrapper that ended before it ends the row `failed` with comms' cause, its exit status
    read from the waiter's `ended` event, and no first turn is sent."""

    name = "acp"

    def prepare(self, composition: Composition, env: Mapping[str, str]) -> str:
        return command_of(composition, env)

    def start(self, launch: Launch) -> Started:
        conn, rid = launch.conn, launch.request_id
        output = run_log(rid, launch.deliverer_env)
        argv = [launch.command, *launch.argv[1:]] if WINDOWS else list(launch.argv)
        try:
            pid = _under_waiter(launch, argv, output)
        except OSError as exc:
            return fail(conn, rid, SPAWN_FAILED,
                        f"{launch.argv[0]}'s waiter could not be started: {exc}")
        except TimeoutError as exc:
            return fail(conn, rid, SPAWN_FAILED, f"{launch.argv[0]} was not started: {exc}")
        if pid is None:
            row = store.get(conn, rid)
            reason = (row.reason if row is not None else None) or SPAWN_FAILED
            whys = [event.detail.get("why") for event in store.events(conn, rid)
                    if event.kind == "start-failed"]
            why = whys[-1] if whys and whys[-1] else f"{launch.argv[0]} could not be started"
            return Started("failed", failed_exit(reason), reason=reason,
                           line=f"launch {rid} failed: {why}")
        here = f"launch {rid} started on turns' ACP host, pid {pid}; its output goes to {output}"
        if _wrapped(launch.composition):
            ended = settle_bind(conn, rid, pid=pid,
                                status=lambda: _waiter_status(conn, rid))
            if ended is not None:
                return replace(ended, pid=pid)
        turns = first.turns_api(quiet=True)
        if turns is None:
            _end_process(pid)
            return replace(fail(conn, rid, first.NO_TURNS,
                                "turns can't be loaded, so nothing can reach the ACP "
                                f"session (SIGTERM to pid {pid})"), pid=pid)
        current = _settings()
        if launch.first_owed:
            outcome = first.send(conn, rid, pid=pid, turns=turns,
                                 ready_wait_s=_number(current, "ready.wait_s"),
                                 first_wait_s=_number(current, "first.wait_s"))
            if outcome.outcome == "no-ready":
                _end_process(pid)
            now = store.get(conn, rid)
            return Started(now.state if now else "started", outcome.exit_code,
                           now.reason if now else outcome.reason, pid,
                           line=f"{here}; {outcome.line()}", outcome=outcome)
        row = store.get(conn, rid)
        session = None if row is None else first.wait_ready(
            conn, row, turns=turns, pid=pid, timeout=_number(current, "ready.wait_s"))
        if session is None or isinstance(session, str):
            _end_process(pid)
            why = session or "the launch is gone"
            return replace(fail(conn, rid, first.NO_READY,
                                f"the ACP session was not ready ({why}), so its host was "
                                f"ended (SIGTERM to pid {pid})"), pid=pid)
        return Started("started", exits.OK, pid=pid, line=here)


def _session_cap(launch: Launch) -> tuple[Any, Started | None]:
    """The job scope a terminal launch starts in (`jobcap.plan`, at `memory.session_*`,
    with no waiter), kept on its row; or the `failed` start its refusal ends the row
    with. `(None, None)`: it starts as today."""
    from . import jobcap

    try:
        made = jobcap.plan(jobcap.SESSION, launch.request_id, waiter=False,
                           env=launch.deliverer_env)
    except (jobcap.Refused, ConfigError) as exc:
        words = exc.words if isinstance(exc, jobcap.Refused) else str(exc)
        return None, fail(launch.conn, launch.request_id, SPAWN_FAILED,
                          f"{launch.argv[0]} was not started: {words}")
    if made is not None:
        store.add_values(launch.conn, launch.request_id,
                         **{jobcap.CAP: jobcap.described(made)})
    return made, None


def _under_waiter(launch: Launch, argv: list[str], output: Path) -> int | None:
    """Start a headless launch's harness under its waiter (`waiter.start`): the
    harness's pid once the row is `started`, None once the waiter ended it `failed`."""
    from . import waiter

    return waiter.start(launch, argv, output,
                        spawn=in_desktop(launch.request_id) if launch.desktop else None)


#: The name a launch's desktop-session job takes, after this prefix: its request id.
DESKTOP_JOB = "launcher-"


def in_desktop(request_id: str) -> Callable[..., int]:
    """A spawn for `waiter.start` that starts the waiter as a one-off job in the user's
    desktop session, its output the run log. Raises `OSError` when it can't."""
    def spawn(argv, *, detached: bool = True, output, env, cwd) -> int:
        from moxi import units

        Path(output).parent.mkdir(parents=True, exist_ok=True)
        try:
            units.start_in_session(f"{DESKTOP_JOB}{request_id}", list(argv), env=dict(env),
                                   cwd=cwd, output=str(output))
        except ValueError as exc:
            raise OSError(f"the desktop session job could not be written: {exc}") from None
        return 0
    return spawn


#: The harnesses whose exit status in a slot says nothing of how they ended: slots is
#: told so at every placement, and reads their runs by its 120 s window alone.
UNTRUSTED_STATUS = ("codex",)


class Slot(Target):
    """A slot, through slots: the launch claims a slot and starts there, its startup
    screens are watched and those it is set to answer are answered, it waits for ready,
    and the first turn is sent before the launch returns."""

    name = "slot"

    def check(self, resolved: Any) -> list[catalog.Refused]:
        api = slots.api()
        if api is None:
            return [NoSlots()]
        support = api.supported()
        if not support.ok:
            return [SlotsUnsupported(support.why or "slots says so")]
        named = named_slot(getattr(resolved, "values", {}) or {})
        if named is None:
            return []
        try:
            found = api.show(named)
        except api.TryAgain as exc:
            return [SlotsBusy("slot", f"slots did not answer about slot {named}: {exc}",
                              "try again in a moment")]
        except api.UsageError as exc:
            return [catalog.BadValue("slot", f"slots does not take slot {named!r}: {exc}",
                                     "name a slot by its number (1-999) or its name")]
        except api.SlotsError as exc:
            return [SlotsFailed("slot", f"slots could not show slot {named}: "
                                        f"{_error_words(exc)}",
                                "moxi slots list shows the slots")]
        if found is None:
            return [SlotMissing(named, f"there is no slot {named}",
                                "make it with moxi slots create, or leave out the slot to "
                                "take the lowest free one")]
        # A session named like a slot but with no registry row is not a slot to slots:
        # it reads not launchable, and slots' start refuses it `no-slot`. Its words.
        if found.created is None:
            return [SlotMissing(named, f"there is no slot {found.number} (a session of "
                                       "that name runs with no registry row)",
                                f"moxi slots create {found.number} makes it")]
        if found.launchable or _own_hold(found, getattr(resolved, "hold", None)) \
                or _own_pane(found, resolved):
            return []
        if found.state == "missing" and found.hold is None:
            return []  # made again at the start
        # As slots' own refusal at start: an occupied slot names its last launch, even when
        # it is held too; a held one names the hold.
        if found.state == "occupied":
            state, holder = "occupied", _last_words(found.last)
        elif found.hold is not None:
            state, holder = "held", _hold_words(found.hold.holder, found.hold.until)
        else:
            state, holder = found.state or "not launchable", None
        by = f" by {holder}" if holder else ""
        hint = "name another slot, or leave out the slot to take the lowest free one"
        if state == "held" and found.hold.holder.startswith(store.HOLDER_PREFIX):
            # A park reservation: the slot is kept for the session parked or crashed in it.
            hint = (f"moxi launcher restore {named} brings its session back, or moxi "
                    f"launcher unpark {named} gives the slot up")
        return [SlotTaken(named, f"slot {named} is {state}{by}", hint, holder)]

    def prepare(self, composition: Composition, env: Mapping[str, str]) -> str:
        # slots' trampoline finds the command on the child's PATH; a harness that is not
        # there is refused now, before anything is written.
        command_of(composition, env)
        return composition.argv[0]

    def start(self, launch: Launch) -> Started:
        made: list[int] = []
        started = self._start(launch, made)
        if not made:
            return started
        # Every line says a slot was made, a failed launch's too: the slot stays made.
        words = _made_words(made[0])
        line = started.line if words in started.line else f"{started.line}; {words}"
        return replace(started, slot_made=True, line=line)

    def _start(self, launch: Launch, made: list[int]) -> Started:
        """The slot launch; a slot slots made for it goes on `made`."""
        conn, rid = launch.conn, launch.request_id
        api = slots.api()
        if api is None:
            return fail(conn, rid, SPAWN_FAILED, "slots can't be loaded")
        named = named_slot(launch.composition.values)
        row = store.get(conn, rid)
        relaunch = bool(row is not None and row.relaunch_of)
        current = _settings()
        notes = _seed(conn, rid, launch, current)
        untrusted = _trust_check(conn, rid, launch, current)
        if untrusted is not None:
            return untrusted
        meta = {"request_id": rid, "session_id": row.session_id if row else None,
                "chain": launch.chain or rid}
        # Codex ends with status 0 on SIGHUP and SIGTERM alike, so its exit status can't
        # tell slots a clean end from a kill.
        place = dict(env=dict(launch.env), cwd=launch.cwd, label=f"launcher:{rid}",
                     meta=meta, hold=launch.hold,
                     status_trusted=launch.composition.harness not in UNTRUSTED_STATUS)
        try:
            if launch.respawn:
                if named is None:
                    return fail(conn, rid, SPAWN_FAILED,
                                "a respawn names the slot whose run pane it reuses")
                placed = api.respawn(named, list(launch.argv), **place)
            else:
                if named is not None:
                    _make_again(api, named)
                placed = api.start(named, list(launch.argv), **place, create=named is None)
        except api.Refused as refused_exc:
            holder = _refused_holder(refused_exc.reason, refused_exc.holder)
            words = refused_exc.words or f"slots refused the slot: {refused_exc.reason}"
            if holder and holder not in words:
                words += f" ({refused_exc.reason} by {holder})"
            return fail(conn, rid, refused_exc.reason, words)
        except api.TryAgain as exc:
            return fail(conn, rid, TRY_AGAIN, f"slots' lock was not had in time: {exc}")
        except api.SlotsError as exc:
            # Its registry unreadable or unwritable, slots failing, or an argument slots
            # does not take: the launch fails with slots' words.
            return fail(conn, rid, SPAWN_FAILED,
                        f"{launch.argv[0]} could not be started in a slot: "
                        f"{_error_words(exc)}")

        slot, pane_id = placed.slot, placed.pane_id
        where = {"slot": str(slot), "pane_id": pane_id}
        if placed.made_new:
            made.append(slot)
            store.add_event(conn, SLOT_MADE, {"slot": slot}, request_id=rid)
        verdict = placed.exec
        if verdict not in (STARTED, UNCONFIRMED):
            line = placed.exec_line or verdict or "no verdict"
            status = placed.dead_status
            store.set_facts(conn, rid, **where)
            return fail(conn, rid, SPAWN_FAILED,
                        f"{launch.argv[0]} did not start in slot {slot}: {line}"
                        + (f" (pane status {status})" if status is not None else ""))
        pid = _pane_pid(api, slot)
        ident = proc.identity(pid) if pid else None
        turns = first.turns_api(quiet=True)
        ready = _ready(turns, launch, row, pid)
        if verdict == UNCONFIRMED:
            reason = UNCONFIRMED
        else:
            reason = READY_UNKNOWN if ready is None else None
        store.set_state(conn, rid, "started", reason=reason, leaving=("spawning",), pid=pid,
                        pid_started=ident.started if ident is not None else None, **where)
        if _wrapped(launch.composition):
            ended = settle_bind(conn, rid, pid=pid,
                                status=lambda: _dead_status(api, slot, placed),
                                where=f"on slot {slot}'s pane")
            if ended is not None:
                return Started(ended.state, ended.exit_code, ended.reason, pid, pane_id,
                               str(slot), ended.line)
        here = f"launch {rid} started in slot {slot}"
        if verdict == UNCONFIRMED:
            here += (" (slots could not confirm that the command started: "
                     f"{placed.exec_line or 'no verdict'})")
        if made:
            here += f"; {_made_words(slot)}"

        screens = _startup_list(launch.composition, api, current)
        is_ready = False
        if screens:
            bound = None if current is not None else _number(None, "startup.wait_s")
            watched = startup.watch(conn, rid, slot, screens, api=api, ready=ready,
                                    wait_s=bound, notes=notes,
                                    queued=launch.queued)
            if watched.failed:
                capture = f"; the screen is saved at {watched.capture}" \
                    if watched.capture else ""
                more = {"capture": watched.capture, "screen": watched.screen,
                        "rows": list(watched.rows) or None}
                at_screen = watched.reason in FLAGGED_AT_SCREENS
                if relaunch and at_screen and not launch.queued:
                    return _flag(conn, rid, watched.reason, watched.why + capture,
                                 Started("started", exits.OK, reason, pid, pane_id,
                                         str(slot), here), **more)
                done = fail(conn, rid, watched.reason or startup.EXITED, watched.why,
                            **more)
                failed = Started(done.state, done.exit_code, done.reason, pid, pane_id,
                                 str(slot), done.line + capture)
                if launch.queued and at_screen:
                    return _end_at_screen(conn, rid, slot, watched.screen, failed)
                return failed
            is_ready = watched.ended == "ready"

        if ready is None:
            if not launch.first_owed:
                return Started("started", exits.OK, reason, pid=pid, pane_id=pane_id,
                               slot=str(slot),
                               line=f"{here}; nothing could confirm that the session is "
                                    f"ready: attach to slot {slot} to see it")
        elif not is_ready and not _came_ready(ready, _number(current, "ready.wait_s")):
            why = ("not ready: turns never reported the session ready; a screen the "
                   "launcher does not know may be waiting, or turns may not be running in "
                   f"the session; attach to slot {slot}")
            rows, held_on = _last_read(api, slot, screens)
            if launch.queued and held_on is not None:
                done = fail(conn, rid, first.NO_READY,
                            startup.held_words(held_on, slot, queued=True),
                            screen=held_on.name, rows=rows)
                return _end_at_screen(conn, rid, slot, held_on.name,
                                      Started(done.state, done.exit_code, done.reason, pid,
                                              pane_id, str(slot), done.line))
            if relaunch:
                return _flag(conn, rid, first.NO_READY, why,
                             Started("started", exits.OK, reason, pid, pane_id, str(slot),
                                     here), rows=rows)
            done = fail(conn, rid, first.NO_READY, why, rows=rows)
            return Started(done.state, done.exit_code, done.reason, pid, pane_id,
                           str(slot), done.line)

        if not launch.first_owed:
            return Started("started", exits.OK, reason, pid=pid, pane_id=pane_id,
                           slot=str(slot), line=here)
        outcome = first.send(conn, rid, pid=pid, turns=turns)
        line = f"{here}; {outcome.line()}"
        now = store.get(conn, rid)
        sent = Started(now.state if now else "started", outcome.exit_code,
                       now.reason if now else outcome.reason, pid, pane_id, str(slot),
                       line, outcome)
        if launch.queued and ready is None and sent.state == "failed":
            # No ready wait read the pane after the watch, so it is read here.
            _, held_on = _last_read(api, slot, screens)
            if held_on is not None:
                return _end_at_screen(conn, rid, slot, held_on.name, sent)
        return sent


#: The targets by the `target` row's values.
TARGETS: dict[str, Target] = {
    "acp": Acp(),
    "headless": Headless(),
    "slot": Slot(),
    "terminal": Terminal(),
}


def get(name: str) -> Target:
    """The target `name`; a `catalog.BadValue` for a name no target has."""
    try:
        return TARGETS[name]
    except KeyError:
        raise catalog.BadValue("target", f"there is no target {name!r}",
                               "use one of " + ", ".join(TARGETS)) from None


# -- what the targets share -------------------------------------------------------------

def find(command: str, env: Mapping[str, str], *, cwd: str | None = None) -> str:
    """`command` as the child finds it; `NoCommand` when it is not there.

    With `cwd`, relative program paths and PATH entries start there, and the result is
    absolute; a bare name is looked up on `PATH` alone, on Windows too, where an empty
    entry is skipped and an `env` with no `PATH` searches nothing. Without it, lookup
    keeps the launcher's process-relative behavior.
    """
    path = env.get("PATH", "" if WINDOWS and cwd is not None else os.defpath)
    if cwd is None:
        found = shutil.which(command, path=path)
    else:
        cwd = cwd if os.path.isabs(cwd) else os.path.join(os.getcwd(), cwd)
        command_dir = os.path.dirname(command)
        if command_dir:
            candidate = command if os.path.isabs(command) else os.path.join(cwd, command)
            found = shutil.which(candidate, path=path)
        else:
            found = None
            for path_dir in path.split(os.pathsep):
                if WINDOWS and not path_dir:
                    continue
                if not os.path.isabs(path_dir):
                    path_dir = os.path.join(cwd, path_dir)
                found = shutil.which(os.path.join(path_dir, command), path=path)
                if found is not None:
                    break
    if found is None:
        raise NoCommand(command, cwd=cwd)
    return (found if os.path.isabs(found) else os.path.join(cwd, found)) \
        if cwd is not None else found


@dataclass(frozen=True)
class Located:
    """Where `locate` found a harness's command: `path`, its full path, or None when
    nothing has it; `search_dir`, the search folder it was found in (None when `PATH` had
    it); `tried`, the search folders looked in, each expanded."""

    path: str | None
    search_dir: str | None = None
    tried: tuple[str, ...] = ()

    def where(self) -> str:
        """Where it was found, for a person: `on PATH` or `in <folder>`."""
        return "on PATH" if self.search_dir is None else f"in {self.search_dir}"


#: The folders a harness's own installers use, per system, are read from its catalog's
#: `[catalog.search]` under these names.
SYSTEM = {"win32": "windows", "darwin": "macos"}.get(sys.platform, "linux")
_VAR = re.compile(r"%([A-Za-z_][A-Za-z0-9_()]*)%|\$\{([A-Za-z_][A-Za-z0-9_]*)\}"
                  r"|\$([A-Za-z_][A-Za-z0-9_]*)")


def search_dirs(harness: str, env: Mapping[str, str], *,
                   system: str | None = None) -> tuple[str, ...]:
    """The folders `harness`'s catalog names for this system (`system`, default
    `SYSTEM`), each with its variables and `~` expanded from `env`; a folder whose
    variable `env` lacks is left out."""
    search_dirs = []
    for search_dir in catalog.load(harness).search.get(system or SYSTEM, ()):
        expanded = expand(search_dir, env)
        if expanded is not None:
            search_dirs.append(expanded)
    return tuple(search_dirs)


def expand(search_dir: str, env: Mapping[str, str]) -> str | None:
    """`search_dir` with `%NAME%`, `$NAME` and `${NAME}` read from `env` and a leading `~`
    the home folder `env` names (`HOME`, else `USERPROFILE`); None when one is unset."""
    missing = []

    def value(found: re.Match) -> str:
        name = next(group for group in found.groups() if group)
        if name in env:
            return env[name]
        # Windows reads its variable names in any case.
        same = [key for key in env if key.upper() == name.upper()]
        if sys.platform == "win32" and same:
            return env[same[0]]
        missing.append(name)
        return ""

    out = _VAR.sub(value, search_dir)
    if out == "~" or out.startswith(("~/", "~\\")):
        home = env.get("HOME") or env.get("USERPROFILE")
        if not home:
            return None
        out = home + out[1:]
    return None if missing else out


def locate(command: str, env: Mapping[str, str], *,
           search_dirs: tuple[str, ...] = ()) -> Located:
    """Where `command` is found: on the child's `PATH` (`env`'s), else in the first of
    `search_dirs` that holds it. Never raises; `path` is None when nothing has it."""
    found = shutil.which(command, path=env.get("PATH", os.defpath))
    if found is not None:
        return Located(found, None, search_dirs)
    for search_dir in search_dirs:
        found = shutil.which(command, path=search_dir)
        if found is not None:
            return Located(found, search_dir, search_dirs)
    return Located(None, None, search_dirs)


def with_search_dir(env: Mapping[str, str], search_dir: str) -> dict[str, str]:
    """`env` with `search_dir` first on its `PATH`, so a script beside a command found there
    (npm's `.cmd` shims call `node`) is found too."""
    path = env.get("PATH", "")
    return {**env, "PATH": search_dir + (os.pathsep + path if path else "")}


def run_log(request_id: str, env: Mapping[str, str] | None = None) -> Path:
    """A launch's run log, `STATE/runs/<request id>.log`: a headless session's output,
    and the deliverer's line for a launch in this terminal."""
    return first.run_log(request_id, env)


def runs_dir(env: Mapping[str, str] | None = None) -> Path:
    return Layout(MODULE).state_dir(env) / RUNS


def skills_dir(env: Mapping[str, str] | None = None) -> Path:
    """The folder of the hash-named settings files a launch keeping skills passes."""
    return Layout(MODULE).state_dir(env) / skills.SETTINGS_DIR


def request_file(request_id: str, env: Mapping[str, str] | None = None) -> Path:
    """A page launch's request file, `STATE/runs/<request id>.request.json`."""
    return runs_dir(env) / f"{request_id}{REQUEST_FILE}"


def exit_of(row: store.LaunchRow) -> int:
    """The code a launch exits with for its stored row: 0 unless it ended `failed`; then
    1 for a start or boot that failed, 75 for a lock held too long or comms' daemon not
    running or not answering the bind, and 3 for a refusal."""
    return exits.OK if row.state != "failed" else failed_exit(row.reason)


def failed_exit(reason: str | None) -> int:
    """The code a launch that ended `failed` with `reason` exits with."""
    if reason in TRY_AGAIN_REASONS:
        return exits.TEMPFAIL
    return exits.ERROR if reason in FAILED_ERRORS else exits.REFUSED


def _on_started(conn: sqlite3.Connection, request_id: str, pid: int) -> None:
    ident = proc.identity(pid)
    store.set_state(conn, request_id, "started", leaving=("spawning",), pid=pid,
                    pid_started=ident.started if ident is not None else None)


def _made_words(slot: int | str) -> str:
    """The words a launch's line carries when slots made slot `slot` for it."""
    return f"made slot {slot}: no slot was free"


def fail(conn: sqlite3.Connection, request_id: str, reason: str, why: str, *,
         at: str | None = None, **more: Any) -> Started:
    """End a launch's row `failed` with `reason` from before or just after its start (or
    before its session is ready), and record why, with anything in `more`, as a
    `start-failed` event, both at `at` (default now). The exit code is the reason's
    (`failed_exit`)."""
    store.set_state(conn, request_id, "failed", reason=reason,
                    leaving=("spawning", "started", "ready"), at=at)
    detail = {"reason": reason, "why": why,
              **{k: v for k, v in more.items() if v is not None}}
    store.add_event(conn, "start-failed", detail, request_id=request_id, at=at)
    return Started("failed", failed_exit(reason), reason=reason,
                   line=f"launch {request_id} failed: {why}")


def settle_bind(conn: sqlite3.Connection, request_id: str, *, pid: int | None = None,
                status: Callable[[], int | None] | None = None,
                where: str | None = None,
                wait_s: float | None = None, poll_s: float = BIND_POLL_S,
                clock: Callable[[], float] = time.monotonic,
                sleep: Callable[[float], None] = time.sleep) -> Started | None:
    """For a launch with a comms identity, wait until comms' wrapper has bound the name
    or has ended, and record an end before the bind as the launch's failure.

    The bind is through once comms says the name is held (by this launch's session, when
    both ids are known; on the `acp` target, until they are, once turns also finds the
    launch's own ACP host, `_held_here`) or the row has moved past `started`
    (the session is ready). An end
    of the process (`pid`, default the row's) before that is the wrapper's, since it starts
    the harness only after the bind: the row ends `failed` with the cause
    (`_wrapper_ended`), read from the process's exit status when `status` can give it (a
    slot's pane), else from what comms now says of the name. `where` says where comms' own
    words are to read: by default the terminal it ran in, or for a headless launch its
    run log.

    The wait lasts `wait_s`, by default `bind_wait()` of comms' API, which outlasts every
    wrapper's own wait. When it runs out with the process alive, what that process is
    depends on the wrapper. One whose harness comms lists as ending the launch on an
    unanswered bind (`ends_on_bind_timeout()`) never starts the harness without the name,
    so comms is asked once more: held by this launch, it bound late and the wait returns
    None; any other answer ends the row `failed` with `COMMS_FAILED`, exit 1. When comms
    doesn't answer that ask, or the wrapper is one that starts the harness anyway after its
    wait, the live process can't be told from a running harness: the wait returns None and
    the row stays `started`. No cause is read from timing alone, and no process is stopped.

    Returns that failure, or None when the bind went through, the row has no identity, or
    the wait ran out as above."""
    row = store.get(conn, request_id)
    if row is None or not row.identity:
        return None
    if where is None:
        where = ("in its run log" if row.target in ("headless", "acp")
                 else "in the terminal it ran in")
    pid = row.pid if pid is None else pid
    comms = _comms()
    if pid is None:
        # No process to watch: an end the caller has already seen still counts.
        ended = status() if status is not None else None
        return None if ended is None else _wrapper_ended(conn, row, comms, ended, where)
    ident = (proc.ProcId(pid, row.pid_started) if pid == row.pid and row.pid_started
             else proc.identity(pid))
    wait_s = bind_wait(comms) if wait_s is None else wait_s
    hosted = _host_seen(pid) if row.target == "acp" else None
    deadline = clock() + wait_s
    while True:
        if ident is None or not proc.alive(ident):
            return _wrapper_ended(conn, row, comms,
                                  status() if status is not None else None, where)
        now = store.get(conn, request_id)
        if now is None or now.state not in ("spawning", "started"):
            return None
        out = clock() >= deadline
        try:
            state = identity.ask(row.identity, row.scope, comms)
        except Exception:  # noqa: BLE001  (an unanswered ask is not a bind; the wait goes on)
            state = None
        if state is not None and _held_here(row, state, hosted=hosted):
            return None
        if out:
            return _ran_out(conn, row, comms, state, wait_s)
        sleep(poll_s)


def bind_wait(comms: Any) -> float:
    """How long the launcher waits for comms' wrapper to bind the name: comms' own
    `BIND_WAIT` (the longest wait of its wrappers) and `BIND_MARGIN_S`, or `BIND_WAIT_S`
    with a comms whose API doesn't say."""
    from . import presets

    wrapper = presets.comms_bind_wait(comms)
    return BIND_WAIT_S if wrapper is None else wrapper + BIND_MARGIN_S


def ends_on_bind_timeout(comms: Any) -> frozenset[str]:
    """The harnesses whose comms wrapper ends the launch when its bind isn't answered in
    time, as comms' API lists them, and, with a comms that offers its terminal wrapper,
    the harnesses a named launch runs behind it (`named_terminal.HARNESSES`), since that
    wrapper always does; empty with a comms that lists none and has no terminal wrapper,
    or none."""
    from . import named_terminal, presets

    listed = presets.comms_ends_on_bind_timeout(comms)
    if getattr(comms, "TERMINAL_WRAPPER", False) is True:
        listed |= frozenset(named_terminal.HARNESSES)
    return listed


def _ends_unbound(row: store.LaunchRow, comms: Any) -> bool:
    """Whether the launch's wrapper ends the launch (exit 75) when its bind isn't answered
    in its wait, so it never starts the harness without the name: comms' ACP wrapper, on
    the `acp` target, for every harness; elsewhere the harnesses comms lists
    (`ends_on_bind_timeout`)."""
    return row.target == "acp" or row.harness in ends_on_bind_timeout(comms)


def _wrapped(composition: Composition) -> bool:
    """Whether the launch runs under comms' wrapper (`moxi comms <harness>`, on the `acp`
    target `moxi comms acp`, or for a named Grok or Muse launch in a terminal or a slot
    `moxi comms terminal`): it has a comms identity."""
    argv = composition.argv
    wrapper = "acp" if getattr(composition, "target", None) == "acp" \
        else getattr(composition, "harness", None)
    return bool(composition.values.get("identity")) and len(argv) > 2 and \
        tuple(argv[1:3]) in (("comms", wrapper), TERMINAL_WRAPPER)


#: How long the `acp` target looks for the waiter's `ended` event of a wrapper it saw end.
ENDED_WAIT_S = 2.0


def _waiter_status(conn: sqlite3.Connection, request_id: str, *,
                   wait_s: float = ENDED_WAIT_S, poll_s: float = BIND_POLL_S
                   ) -> int | None:
    """The exit status the waiter wrote in the launch's `ended` event, looked for up to
    `wait_s`, since it writes it just after the process ends; None when it wrote none, or
    the process ended by a signal."""
    from . import waiter

    deadline = time.monotonic() + wait_s
    while True:
        event = waiter.ended_event(conn, request_id)
        if event is not None:
            status = event.detail.get("status")
            return status if isinstance(status, int) and not isinstance(status, bool) \
                else None
        if time.monotonic() >= deadline:
            return None
        time.sleep(poll_s)


def _comms() -> Any:
    from . import presets

    return presets.comms_api()


def _held_here(row: store.LaunchRow, state: Any, *,
               hosted: Callable[[], bool] | None = None) -> bool:
    """Whether comms' `state` of the launch's name says it is held, and not by another
    session.

    On the `acp` target a new launch's row learns its session id only once its session
    is ready, and a holder that has found no session yet reports none, so a hold without
    both ids can't be told apart from another session's: it counts as this launch's only
    when `hosted()` says turns finds the launch's own ACP host, since comms' ACP wrapper
    starts the host only after it has bound the name. A resume knows both from the bind
    on (its row's id is the session it resumes, which its holder reports at once). With
    no `hosted` (turns can't be loaded, and the launch then ends without a session) the
    hold counts as on any other target."""
    if state.state != "held":
        return False
    holder = getattr(getattr(state, "holder", None), "session_id", None)
    if not (holder and row.session_id):
        return hosted() if hosted is not None and row.target == "acp" else True
    return holder == row.session_id


def _host_seen(pid: int) -> Callable[[], bool] | None:
    """For an `acp` launch whose process is `pid`: whether turns finds its ACP host now,
    by that process as the ready wait looks for it (`first.host_where`), with no wait;
    None when turns can't be loaded. A turns read that fails finds nothing."""
    turns = first.turns_api(quiet=True)
    find = getattr(turns, "find", None) if turns is not None else None
    if find is None:
        return None
    where = first.host_where(pid)

    def seen() -> bool:
        try:
            return find(**where) is not None
        except Exception:  # noqa: BLE001  (a read that fails is no host seen; the wait goes on)
            return False

    return seen


def _comms_words(row: store.LaunchRow, state: Any) -> str:
    """comms' words for its `state` of the launch's name."""
    return identity.words(
        getattr(state, "qualified", None) or identity.shown(row.identity, row.scope),
        state.state, str(state.holder) if getattr(state, "holder", None) else None,
        module=getattr(state, "module", None), reason=getattr(state, "reason", None),
        registered=bool(getattr(state, "registered", False)))


def _ran_out(conn: sqlite3.Connection, row: store.LaunchRow, comms: Any, state: Any,
             wait_s: float) -> Started | None:
    """The bind wait ran out with the wrapper alive, and comms' last answer (`state`,
    None when it gave none) is not a bind of this launch: end the row `COMMS_FAILED` when
    the wrapper is one that never starts the harness without the name, else None."""
    if state is None or not _ends_unbound(row, comms):
        return None
    name = identity.shown(row.identity, row.scope)
    why = (f"comms' wrapper neither bound {name} nor ended in {wait_s:g} s: "
           f"{_comms_words(row, state)}")
    return fail(conn, row.request_id, COMMS_FAILED, why)


def _wrapper_ended(conn: sqlite3.Connection, row: store.LaunchRow, comms: Any,
                   status: int | None, where: str) -> Started:
    """End the row of a launch whose wrapper ended before the bind, with its cause.

    With an exit status: 3 is `IDENTITY_TAKEN`. 75 from a wrapper that ends the launch on
    an unanswered bind is `COMMS_OFFLINE` when comms now says its daemon is not running,
    else `COMMS_NO_ANSWER`; 75 from any other wrapper is `COMMS_OFFLINE`, since such a
    wrapper exits 75 only when its adapter found no daemon. Any other status is
    `COMMS_FAILED`. Without one, the cause is what comms says of the name: not running is
    `COMMS_OFFLINE`, taken is `IDENTITY_TAKEN`, and anything else `COMMS_FAILED`."""
    try:
        state = identity.ask(row.identity, row.scope, comms)
    except Exception as exc:  # noqa: BLE001  (the cause is then the status's, or unknown)
        state, said = None, f"comms could not say why: {exc}"
    else:
        said = None if state is None else _comms_words(row, state)
    offline = state is not None and state.state == "offline"
    if status == exits.TEMPFAIL:
        ends = _ends_unbound(row, comms)
        reason = COMMS_NO_ANSWER if ends and not offline else COMMS_OFFLINE
    elif status is not None:
        reason = WRAPPER_EXITS.get(status, COMMS_FAILED)
    elif offline:
        reason = COMMS_OFFLINE
    elif state is not None and state.state in identity.TAKEN:
        reason = IDENTITY_TAKEN
    else:
        reason = COMMS_FAILED
    name = identity.shown(row.identity, row.scope)
    cause = {COMMS_OFFLINE: f"the comms daemon is not running, so {name} was not bound",
             COMMS_NO_ANSWER: (f"the comms daemon did not answer the bind for {name} "
                               "in time"),
             IDENTITY_TAKEN: f"comms refused {name}",
             COMMS_FAILED: f"comms' wrapper could not start the session for {name}"}[reason]
    exited = f" (exit {status})" if status is not None else ""
    why = f"{cause}, and {row.harness} did not start{exited}"
    agrees = state is None or (reason == COMMS_OFFLINE and offline) or (
        reason == IDENTITY_TAKEN and state.state in identity.TAKEN)
    if said and agrees:
        why += f": {said}"
    if reason == COMMS_NO_ANSWER:
        why += "; try again"
    why += f"; comms' own words are {where}"
    return fail(conn, row.request_id, reason, why)


def _dead_status(api: Any, slot: Any, placed: Any) -> int | None:
    """The exit status of a slot's dead run pane, when slots can show it."""
    if placed.dead_status is not None:
        return int(placed.dead_status)
    try:
        found = api.show(slot)
    except api.SlotsError:
        return None
    status = found.dead_status if found is not None else None
    return None if status is None else int(status)


def _own_hold(found: Any, hold: str | None) -> bool:
    """Whether a slot takes a launch only because the hold on it is the launch's own: it
    is free, ended or missing (made again at the start), and held by `hold`."""
    return bool(hold) and found.state in ("free", "ended", "missing") \
        and found.hold is not None and found.hold.holder == hold


def _make_again(api: Any, named: int | str) -> None:
    """Make the named slot's session again when it is gone; its registry row, with
    its hold and last launch, stays. slots' refusal (a session of that name with no row)
    is raised for the start to fail with."""
    found = api.show(named)
    if found is not None and found.created is not None and found.state == "missing":
        api.create([found.number])


def _own_pane(found: Any, resolved: Any) -> bool:
    """Whether a slot is occupied only by the session a relaunch's check replaces: its
    run pane is the replaced launch's, and any hold on it is the relaunch's own."""
    pane = getattr(resolved, "replacing_pane", None)
    if not pane or found.state != "occupied" or found.pane_id != pane:
        return False
    return found.hold is None or found.hold.holder == getattr(resolved, "hold", None)


def named_slot(values: Mapping[str, object]) -> int | str | None:
    """The slot a launch's values name, a number or a name, or None when they name none."""
    value = values.get("slot")
    if value is None or not str(value).strip():
        return None
    text = str(value).strip()
    return int(text) if text.isdigit() else text


def _refused_holder(reason: str, holder: Any) -> str | None:
    """Who has the slot a `start` was refused, in a few words. slots' `Refused.holder` is
    a mapping: the hold's `holder` and `until` for `held`, and the last launch's `label`
    and `meta` for `occupied` (also when the slot is held too). Other refusals name
    nobody."""
    if not isinstance(holder, Mapping):
        return None
    if reason == "held":
        return _hold_words(holder.get("holder"), holder.get("until"))
    if reason == "occupied":
        return _last_words(holder)
    return None


def _hold_words(holder: Any, until: Any) -> str | None:
    """A hold (its `holder` word, `until` in epoch seconds) in a few words."""
    if not holder:
        return None
    when = (f" until {times.moment(until, show_seconds=True)}"
            if isinstance(until, (int, float)) and not isinstance(until, bool) else "")
    return f"{holder}{when}"


def _last_words(last: Any) -> str | None:
    """A last launch (`label`, and the launcher's own `meta`) in a few words: slots'
    `Last`, or the mapping a refusal carries."""
    if last is None:
        return None
    if isinstance(last, Mapping):
        label, meta = last.get("label"), last.get("meta")
    else:
        label, meta = last.label, last.meta
    words = str(label or "")
    if isinstance(meta, Mapping) and meta:
        facts = ", ".join(f"{k} {v}" for k, v in meta.items() if v is not None)
        words = f"{words} ({facts})" if words else facts
    return words or None


def _error_words(error: BaseException) -> str:
    """A slots error as words: its class (`RegistryError`, `TmuxError`, ...) and message."""
    return f"{type(error).__name__}: {error}".rstrip(": ")


def _pane_pid(api: Any, slot: Any) -> int | None:
    """The pid of slot `slot`'s run pane, as slots shows it, or None."""
    try:
        found = api.show(slot)
    except api.SlotsError:  # the pid is a fact the row can do without
        return None
    pid: int | None = found.pane_pid if found is not None else None
    return pid if pid and pid > 0 else None


def _ready(turns: Any, launch: Launch, row: store.LaunchRow | None,
           pid: int | None):
    """How the screens loop asks turns whether the session is ready, or None without
    turns, as the harness's traits say (`catalog.traits`, `turns`): by the minted session
    id (Claude's), by the exact pane pid in mode `host` (Codex's host). None for `none`,
    a plain harness's among them."""
    found_by = None if turns is None else catalog.traits(launch.composition.harness).turns
    if found_by in (None, "none"):
        return None
    if found_by == "host":
        if launch.composition.mode != "host" or not pid:
            return None
        where = {"harness_pid": pid}
    else:
        if row is None or not row.session_id:
            return None
        where = {"session_id": row.session_id}
    return lambda timeout: turns.wait_ready(**where, timeout_s=timeout)


def _settings() -> Any | None:
    """The launcher's settings, or None when they can't be read (logged)."""
    from . import settings

    try:
        return settings.current()
    except ConfigError as exc:
        log.warning("the launcher's settings can't be read: %s", exc)
        return None


def _number(current: Any | None, key: str) -> float:
    """A wait from the settings, or its schema default when they can't be read."""
    if current is not None:
        return float(current[key])
    from . import settings

    return float(settings.schema().keys[key].default)


def _startup_list(composition: Composition, api: Any, current: Any | None
                  ) -> list[startup.Listed]:
    """The startup list of the slot launch `composition`, with the scratch folder the
    launcher made for it; with the settings unreadable, every screen with a setting
    unanswered."""
    harness = composition.harness
    if current is None:
        current = {key: False for key, _ in startup.SCREENS.get(harness, ())
                   if key is not None}
    return startup.listed(harness, api, current,
                          scratch_dir=composition.env.get(scratch.SCRATCH_ENV))


def _seed(conn: sqlite3.Connection, request_id: str, launch: Launch,
          current: Any | None) -> dict[str, dict[str, Any]]:
    """Seed a Claude launch's folder trust when `startup.trust_dialog` is on, recording a
    `trust-seed` event, and give the notes the startup watch adds to each screen's events:
    the folder and file the trust screen is about (and the seed's outcome), the scratch
    folder the question about an added directory is answered for, and the settings file
    Claude Code writes after the bypass warning is answered."""
    if launch.composition.harness != "claude":
        return {}
    notes: dict[str, dict[str, Any]] = {
        startup.ADD_DIR_SCREEN: {
            "scratch_dir": launch.composition.env.get(scratch.SCRATCH_ENV)},
        "CLAUDE_BYPASS_WARNING": {"file": str(seed.settings_file(launch.env))}}
    if current is None or not current["startup.trust_dialog"]:
        notes["CLAUDE_TRUST_DIR"] = {"folder": str(seed.trust_root(launch.cwd)),
                                     "file": str(seed.config_file(launch.env))}
        return notes
    seeded = seed.seed(launch.cwd, launch.env)
    store.add_event(conn, seed.EVENT, seeded.detail(), request_id=request_id)
    trust = {"folder": seeded.root_dir, "file": seeded.file, "seed": seeded.outcome}
    if seeded.written:
        trust["seed_missed"] = True
    notes["CLAUDE_TRUST_DIR"] = trust
    return notes


def _trust_check(conn: sqlite3.Connection, request_id: str, launch: Launch,
                 current: Any | None) -> Started | None:
    """Fail a Claude launch the run queue made, before slots starts anything, when its
    folder is one Claude Code does not trust and `startup.trust_dialog` is off (or the
    settings can't be read). Records a `trust-check` event; None lets the launch go on."""
    if not launch.queued or launch.composition.harness != "claude" \
            or (current is not None and current["startup.trust_dialog"]):
        return None
    found = seed.read_trust(launch.cwd, launch.env)
    store.add_event(conn, seed.CHECK_EVENT, {**found.detail(), "queued": True},
                    request_id=request_id)
    if found.verdict != seed.UNTRUSTED:
        return None
    # Trust given in a terminal lasts only that session in the home folder.
    once = "" if found.why == seed.HOME_WHY else \
        "; or trust the folder once in a terminal session"
    return fail(conn, request_id, NOT_TRUSTED,
                f"the folder {found.root_dir} is not trusted by Claude Code ({found.file}) "
                "and startup.trust_dialog is off, so this queued launch was refused before "
                f"it took a slot: {startup.HINTS['CLAUDE_TRUST_DIR']}{once}")


def _end_at_screen(conn: sqlite3.Connection, request_id: str, slot: Any, screen: str | None,
                   failed: Started) -> Started:
    """End the session of a launch the run queue made that failed while startup screen
    `screen` showed, once its row is `failed`, so its slot is free for the next launch.
    Records a `screen-ended` event and returns `failed` with what came of the end on its
    line. Nothing tries a failed end again."""
    from . import exits as launcher_exits

    row = store.get(conn, request_id)  # read again: the start wrote its process
    assert row is not None
    try:
        data = launcher_exits.end_process_tree(conn, row).data or {}
        outcome, why = str(data["outcome"]), str(data["detail"])
    except catalog.Refused as exc:
        outcome, why = exc.code, exc.problem
    if outcome == "exited":
        words = f"its session was ended, so slot {slot} is free"
    else:
        words = (f"its session could not be ended ({why}); moxi slots list shows slot "
                 f"{slot}")
    store.add_event(conn, SCREEN_ENDED,
                    {"screen": screen, "reason": failed.reason, "outcome": outcome,
                     "outcome_why": words, "queued": True}, request_id=request_id)
    return replace(failed, line=f"{failed.line}; {words}")


def _came_ready(ready: Callable[[float], Any], wait_s: float) -> bool:
    """Whether the session says it is ready within `wait_s`."""
    try:
        return bool(ready(wait_s))
    except Exception:  # noqa: BLE001  (not ready in time, or turns can't say)
        return False


def _last_read(api: Any, slot: Any, screens: list[startup.Listed]
               ) -> tuple[list[str] | None, startup.Listed | None]:
    """The rows one more read of the pane shows, for a launch whose session is not ready,
    and the startup screen it shows, if its pane is alive. slots reads a pane only against
    screens, so a harness with none on the startup list gets neither."""
    if not screens:
        return None, None
    try:
        seen = api.read_screen(slot, screens=[entry.screen for entry in screens])
    except api.SlotsError:
        return None, None
    shown = None if seen.dead else startup.named(seen.screen, screens)
    return list(seen.rows or ()) or None, shown


def _flag(conn: sqlite3.Connection, request_id: str, code: str, why: str,
          started: Started, **more: Any) -> Started:
    """Flag a relaunch with a finding: a `flagged` event with its code and line, the row
    left as it is, and the line saying it."""
    detail = {"code": code, "line": why, **{k: v for k, v in more.items() if v is not None}}
    store.add_event(conn, FLAGGED, detail, request_id=request_id)
    return replace(started, line=f"{started.line}; flagged {code}: {why}", finding=code)


def _end_process(pid: int) -> None:
    """Send SIGTERM to `pid`, a process this launch has just started; one already gone is
    left."""
    try:
        os.kill(pid, signal.SIGTERM)
    except OSError:
        pass


def _start_deliverer(launch: Launch, pid: int) -> Started | None:
    try:
        first.start_deliverer(launch.request_id, pid=pid, env=launch.deliverer_env)
    except OSError as exc:
        return fail(launch.conn, launch.request_id, NO_DELIVERER,
                       f"the first turn's deliverer could not be started: {exc}")
    return None


# -- the sweep --------------------------------------------------------------------------

@dataclass(frozen=True)
class Swept:
    """What one sweep did: the run files it removed and the run logs it cut."""

    removed: tuple[str, ...] = ()
    cut: tuple[str, ...] = ()


def sweep(conn: sqlite3.Connection | None = None, *, env: Mapping[str, str] | None = None,
          keep_days: float | None = None, cap: int = LOG_CAP,
          now: float | None = None) -> Swept:
    """Remove the run files older than `keep_days` (`runs.keep_days`) and cut each run log
    past `cap` bytes from the front, keeping its newest lines. A file whose launch is
    still running (its row's process alive, by pid and start time) is left alone. A file
    that can't be read or removed is left for the next sweep."""
    run_dir = runs_dir(env)
    held_dir = skills_dir(env)
    if not run_dir.is_dir() and not held_dir.is_dir():
        return Swept()
    if keep_days is None:
        from . import settings

        keep_days = float(settings.current()["runs.keep_days"])
    now = time.time() if now is None else now
    removed: list[str] = []
    cut: list[str] = []
    removed += _sweep_skills(held_dir, now - keep_days * 86400)
    for path in sorted(run_dir.iterdir()) if run_dir.is_dir() else ():
        request_id = _request_of(path.name)
        if request_id is None or not path.is_file():
            continue
        try:
            info = path.stat()
        except OSError:
            continue
        old = now - info.st_mtime > keep_days * 86400
        if not old and not (path.name.endswith(".log") and info.st_size > cap):
            continue
        if _running(conn, request_id):
            continue
        try:
            if old:
                path.unlink()
                removed.append(path.name)
            else:
                _cut(path, info.st_size, cap)
                cut.append(path.name)
        except OSError:
            continue
    return Swept(tuple(removed), tuple(cut))


def _sweep_skills(held_dir: Path, before: float) -> list[str]:
    """Remove the hash-named settings files in `held_dir` last written before `before`,
    each named `skills/<name>` in the list it returns. Every launch that passes one
    writes it again before its sweep, so only a file no launch has passed since is old."""
    removed: list[str] = []
    try:
        entries = sorted(held_dir.iterdir())
    except OSError:
        return removed
    for path in entries:
        if not _HELD_FILE.fullmatch(path.name):
            continue
        try:
            if not path.is_file() or path.stat().st_mtime >= before:
                continue
            path.unlink()
        except OSError:
            continue
        removed.append(f"{skills.SETTINGS_DIR}/{path.name}")
    return removed


def _request_of(name: str) -> str | None:
    for suffix in RUN_FILES:
        if name.endswith(suffix) and len(name) > len(suffix):
            return name[:-len(suffix)]
    return None


def _running(conn: sqlite3.Connection | None, request_id: str) -> bool:
    if conn is None:
        return False
    row = store.get(conn, request_id)
    if row is None or row.pid is None or row.pid_started is None:
        return False
    return proc.alive(proc.ProcId(row.pid, row.pid_started))


def _cut(path: Path, size: int, cap: int) -> None:
    """Keep the newest part of the log at `path`, from a line's start, with the cut line
    first, so the whole fits in `cap` bytes."""
    head = CUT_LINE.format(size=size).encode("utf-8")
    keep = max(cap - len(head) - 32, 0)
    with open(path, "rb") as fh:
        fh.seek(max(size - keep, 0))
        tail = fh.read(keep)
    newline = tail.find(b"\n")
    if 0 <= newline < len(tail) - 1:
        tail = tail[newline + 1:]
    head = CUT_LINE.format(size=size - len(tail)).encode("utf-8")
    files.atomic_write(path, head + tail, mode=0o600)


__all__ = ["BIND_MARGIN_S", "BIND_POLL_S", "BIND_WAIT_S", "COMMS_FAILED",
           "COMMS_NO_ANSWER", "COMMS_OFFLINE", "CUT_LINE",
           "FAILED_ERRORS", "IDENTITY_TAKEN", "LOG_CAP", "NO_DELIVERER", "OTHER_TARGETS",
           "REQUEST_FILE", "RUNS", "RUN_FILES", "SPAWN_FAILED", "TARGETS", "TRY_AGAIN",
           "TRY_AGAIN_REASONS", "WRAPPER_EXITS", "Headless", "Launch",
           "NoCommand", "NoSlots", "Slot", "SlotMissing", "SlotTaken", "SlotsBusy",
           "STARTED", "SlotsFailed", "SlotsUnsupported", "Started", "Swept", "Target",
           "Terminal", "UNCONFIRMED", "BATCH_ENDINGS", "BatchPrompt",
           "bind_wait", "command_of", "ends_on_bind_timeout", "exit_of", "fail",
           "failed_exit", "find", "get", "named_slot", "npm_shim",
           "request_file", "run_log", "runnable", "runs_dir", "settle_bind", "skills_dir",
           "sweep"]
