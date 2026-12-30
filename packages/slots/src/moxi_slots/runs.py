"""How each run in a slot ended, recorded by its run window's `pane-died` hook.

A run is one placement of a command in a slot's run pane, by `start` or `respawn`. Every
placement records, in the slot's `last`, a fresh random token for the run (`run`) and the
id of the tmux server it was placed under (`server`, `<boot id>:<tmux pid>`). It also sets
a `pane-died` hook on the run window at `HOOK`, its own index (`launch.HOOK`, which
`wait_ended` sets, is another), with the token written into the hook's command. When the
pane dies, tmux runs `main` in the background with the slot's state directory, the slot
number, the token, `#{pane_dead_status}`, `#{pane_dead_signal}` (a number, or on macOS
a name, recorded as the number) and `#{pane_dead_time}`. Under the module lock, waited
for up to `LOCK_WAIT_S` seconds, it writes `last.ended` only when the slot's `last.run`
is still that token.

The rule: an ended record is written to the run it belongs to, or not at all. A respawn
places a new run with a new token and sets the hook again, so a late hook from the run
before finds a different token and writes nothing.

The hook prints nothing and always exits 0: tmux shows a `run-shell` command's output, or
its failing status, over the pane. A write it fails (the lock not had, the registry
unreadable) goes as one line to the state directory's `hooks.log`, which the doctor
reports, since the run it missed then reads crashed after the next server start. A hook
that cannot start at all (its Python moved, the module not importable) exits non-zero,
which `main` never does, and the hook's shell then appends that line itself, naming the
exit status, or the signal when one ended the hook (a status of 128 + N). The shell
creates the file 0600, as `main` does; it does not roll it (the next write from `main`
does), and with no state directory it writes nothing.

A run ended by itself when its `ended` record has status 0 and no signal and the caller
placed it with `status_trusted`. A slot is crashed (`crashed`) when it is not occupied,
its last run was placed under a server (`last.server`) that is not the one answering now,
that run did not end by itself, the slot was not settled, and either no end was ever
recorded (the server went down with the run) or the run ended within `WINDOW_S` seconds
before its server's end (a shutdown that signalled the session just before the server
went). A server's end is, for a server of an earlier boot, that boot's last journal
entry (`journalctl --list-boots`), and for one of this boot, the current server's start
time. Where a server's end can't be read, only a run with no end recorded reads crashed.
The journal is never read under the module lock: `registry.locked` reads it, before it
takes the lock, for every earlier boot a crashed reading of the registry would ask about
(`read_journal_first`), and while the lock is held `journal_end` answers only from what
it has read.
Every time compared is from one boot's clock. With no server answering, nothing reads
crashed.
"""

from __future__ import annotations

import secrets
import shlex
import sys
import threading
import time
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from dataclasses import replace
from pathlib import Path
from typing import TYPE_CHECKING

from . import registry, tmux
from .errors import TmuxError
from .model import OCCUPIED, Last, RunEnd
from .panes import ServerNow

if TYPE_CHECKING:
    from moxi.proc import CapPlan, KillLog

#: The run window's `pane-died` hook that records how the run ended.
HOOK = "pane-died[65]"
#: Seconds the hook waits for the module lock.
LOCK_WAIT_S = 60.0
#: Where Linux keeps this boot's id.
BOOT_ID = Path("/proc/sys/kernel/random/boot_id")
#: The macOS sysctl that names this boot: a UUID made fresh at each boot.
MAC_BOOT_SYSCTL = "kern.bootsessionuuid"
#: Where macOS keeps sysctl, for a PATH without /usr/sbin.
MAC_SYSCTL = "/usr/sbin/sysctl"
#: Seconds the sysctl read gets.
BOOT_ID_TIMEOUT_S = 5.0
#: Seconds before its server's end within which a run's death counts as the shutdown's.
WINDOW_S = 120.0
#: Seconds `journalctl --list-boots` gets.
JOURNAL_TIMEOUT_S = 10.0
#: Time an interactive memory journal read gets apart from the wait for a new record.
MEMORY_JOURNAL_TIMEOUT_S = 2.0
#: The journal stamps when it receives a line, which can be after the process ends.
MEMORY_END_GRACE_S = 5.0
MEMORY_JOURNAL_RETRY_S = 0.2
#: Exit status the Windows job sets when its memory limit ends the whole job.
JOB_MEMORY_EXIT = 0xC0000017
#: The size at which the hooks log moves to `hooks.log.1` and starts again.
HOOKS_LOG_BYTES = 100_000

#: Seconds after which a boot the journal did not list is asked about again.
JOURNAL_RETRY_S = 60.0

#: This boot's id once read on macOS: a boot's id doesn't change while a process lives. A
#: failed read is not kept.
_mac_boot: str | None = None
#: The last journal entry of each earlier boot read in this process, by boot id; a past
#: boot's last entry never changes, so it is read once.
_journal_ends: dict[str, float] = {}
#: When the journal was last read without listing a boot, by boot id (monotonic time):
#: that boot reads unknown until `JOURNAL_RETRY_S` has passed, then the journal is read
#: again, so a long-lived process does not keep one failed read for good.
_journal_misses: dict[str, float] = {}
#: How deep this thread is in `journal_closed` blocks: while it is above 0, the module
#: lock is held and `journal_end` reads no journal.
_closed = threading.local()


def new_token() -> str:
    """A fresh run token."""
    return secrets.token_hex(8)


def boot_id(platform_name: str | None = None) -> str | None:
    """This boot's id, or None where it can't be read: Linux's
    `/proc/sys/kernel/random/boot_id`, read each time; macOS's `sysctl
    kern.bootsessionuuid`, read once per process (a failed read is asked again);
    Windows' boot time in whole seconds; None on any other system. `platform_name`
    stands in for `sys.platform`."""
    global _mac_boot
    name = sys.platform if platform_name is None else platform_name
    if name == "darwin":
        if _mac_boot is None:
            _mac_boot = _sysctl_boot()
        return _mac_boot
    if name in ("win32", "cygwin"):
        return _windows_boot()
    if not name.startswith("linux"):
        return None
    try:
        text = BOOT_ID.read_text(encoding="ascii").strip()
    except OSError:
        return None
    return text or None


#: Windows FILETIME (100-ns intervals since 1601-01-01) at the Unix epoch (1970-01-01).
_WIN_EPOCH_FILETIME = 116_444_736_000_000_000
#: SystemTimeOfDayInformation class for NtQuerySystemInformation.
_WIN_TIMEOFDAY_CLASS = 3
#: Size in bytes of the Windows time-of-day info struct (starts with BootTime FILETIME).
_WIN_TIMEOFDAY_BYTES = 48


def _windows_boot() -> str | None:
    """Windows' boot time in whole seconds since the epoch, or None when unread."""
    import ctypes

    windll = getattr(ctypes, "windll", None)
    if windll is None:
        return None
    try:
        buf = ctypes.create_string_buffer(_WIN_TIMEOFDAY_BYTES)
        ret = ctypes.c_ulong()
        status = windll.ntdll.NtQuerySystemInformation(
            _WIN_TIMEOFDAY_CLASS, buf, _WIN_TIMEOFDAY_BYTES, ctypes.byref(ret))
        if status == 0:
            boot_ft = int.from_bytes(buf.raw[:8], byteorder="little", signed=True)
            boot_s = (boot_ft - _WIN_EPOCH_FILETIME) // 10_000_000
            if boot_s > 0:
                return str(boot_s)
    except (AttributeError, OSError):
        pass
    try:
        get_tick = windll.kernel32.GetTickCount64
        get_tick.restype = ctypes.c_uint64
        uptime_ms = int(get_tick())
    except (AttributeError, OSError):
        return None
    boot_s = int(time.time() - uptime_ms / 1000.0)
    return str(boot_s) if boot_s > 0 else None


def _sysctl_boot() -> str | None:
    """macOS's boot id from `sysctl -n kern.bootsessionuuid`, or None when sysctl is
    missing, fails, times out or prints nothing."""
    import shutil
    import subprocess

    from moxi import proc

    program = shutil.which("sysctl") or MAC_SYSCTL
    try:
        done = proc.run([program, "-n", MAC_BOOT_SYSCTL], timeout_s=BOOT_ID_TIMEOUT_S)
    except (OSError, subprocess.SubprocessError):
        return None
    if done.returncode != 0:
        return None
    out = done.stdout.decode("utf-8", "replace") if isinstance(done.stdout, bytes) \
        else (done.stdout or "")
    return out.strip() or None


def server_id(pid: int | None, boot: str | None = None, *,
              started: float | None = None) -> str | None:
    """`<boot id>:<process identity>` of a server, or None when either is unknown.

    With `started` (the server's process start time, epoch seconds), the process
    identity includes the start time in milliseconds (`<pid>@<started_ms>`) so a reused
    pid after a server restart never matches."""
    boot = boot_id() if boot is None else boot
    if boot is None or pid is None:
        return None
    if started is not None:
        return f"{boot}:{pid}@{int(round(started * 1000))}"
    return f"{boot}:{pid}"


def server_pid() -> int:
    """The pid of the server answering on the socket. Raises as `tmux.call` does."""
    out = tmux.call("display-message", "-p", "#{pid}").out.strip()
    if not out.isdigit():
        raise TmuxError(f"tmux gave no server pid: {out!r}")
    return int(out)


def tmux_quoted(text: str) -> str:
    """`text` as one word of a tmux command, single-quoted (tmux joins quoted parts)."""
    return "'" + text.replace("'", "'\"'\"'") + "'"


#: The hooks log line the hook's shell writes when this module did not run: `printf`'s
#: format, given the time, the slot, the token, the Python and the exit status.
_NOT_STARTED = ('{"at":%s,"slot":"%s","run":"%s",'
                '"error":"the hook could not start %s (exit %s)"}\\n')
#: The line when a signal ended the hook (a status of 128 + N): the same, with the
#: signal's number in place of the status.
_KILLED = ('{"at":%s,"slot":"%s","run":"%s",'
           '"error":"the hook %s was ended by signal %s"}\\n')


def _word(text: str) -> str:
    """`text` as one shell word inside a tmux format (a `#` doubled)."""
    return shlex.quote(text).replace("#", "##")


def hook_command(number: int, token: str, state_dir: Path | str | None = None) -> str:
    """The `pane-died` hook's command for slot `number`'s run `token`: a `run-shell -b`
    of this module in this Python, its output and status dropped. When it exits
    non-zero (it did not start, or a signal ended it) the shell appends a line to
    `hooks.log` itself, creating the file 0600 (`umask 077`)."""
    import json

    from . import places

    state_dir = places.state_dir() if state_dir is None else state_dir
    words = [_word(w) for w in (sys.executable, "-I", "-m", __name__, str(state_dir),
                                str(number), token)]
    words += ["'#{pane_dead_status}'", "'#{pane_dead_signal}'", "'#{pane_dead_time}'"]
    fields = ['"$(date +%s)"', _word(json.dumps(str(number))[1:-1]),
              _word(json.dumps(token)[1:-1]), _word(json.dumps(sys.executable)[1:-1])]
    logged = ["s=$?;", "umask", "077;", "if", "[", '"$s"', "-gt", "128", "];", "then",
              "printf", _word(_KILLED), *fields, '"$((s-128))";', "else",
              "printf", _word(_NOT_STARTED), *fields, '"$s";', "fi",
              ">>" + _word(str(places.hooks_log(Path(state_dir))))]
    return "run-shell -b " + tmux_quoted(
        " ".join(words) + " >/dev/null 2>&1 || { " + " ".join(logged)
        + "; } 2>/dev/null || :")


def set_hook_args(window: str, number: int, token: str) -> list[str]:
    """The tmux arguments that set the hook on `window`, to chain after a placement."""
    return ["set-hook", "-w", "-t", window, HOOK, hook_command(number, token)]


def _boot_key(boot: str) -> str:
    return boot.replace("-", "").lower()


def journal_end(boot: str) -> float | None:
    """When boot `boot`'s journal ends (its last entry, epoch seconds), or None when the
    journal can't be read or doesn't list that boot. Inside `journal_closed` it reads no
    journal: a boot not read before is None there."""
    key = _boot_key(boot)
    if key in _journal_ends:
        return _journal_ends[key]
    if getattr(_closed, "depth", 0):
        return None
    missed = _journal_misses.get(key)
    if missed is not None and time.monotonic() - missed < JOURNAL_RETRY_S:
        return None
    _journal_ends.update(_journal_boots())
    if key in _journal_ends:
        _journal_misses.pop(key, None)
        return _journal_ends[key]
    _journal_misses[key] = time.monotonic()
    return None


def _earlier_boot(server: str) -> str | None:
    """The boot of server `server` (`<boot id>:<pid>`) when it is not this boot."""
    boot = server.rsplit(":", 1)[0]
    return None if _boot_key(boot) == _boot_key(boot_id() or "") else boot


def _journal_asked(last: Last | None) -> str | None:
    """The earlier boot whose journal end `crashed` asks about for last launch `last`, or
    None when it asks none: no server recorded, this boot's server, no end recorded,
    settled, or ended by itself. Occupancy is tmux's, not the registry's, so an occupied
    slot's row still names its boot."""
    if last is None or last.server is None or last.ended is None:
        return None
    if last.ended.settled is not None or ended_by_itself(last):
        return None
    return _earlier_boot(last.server)


def read_journal_first(reg: registry.Registry) -> None:
    """Read the journal's end of every earlier boot a crashed reading of `reg`'s rows would
    ask about, so one taken under the module lock finds it read. A registry no reading
    would ask about reads no journal."""
    for row in reg.rows.values():
        boot = _journal_asked(row.last)
        if boot is not None:
            journal_end(boot)


@contextmanager
def journal_closed() -> Iterator[None]:
    """For the length of the block, this thread's `journal_end` reads no journal."""
    depth = getattr(_closed, "depth", 0)
    _closed.depth = depth + 1
    try:
        yield
    finally:
        _closed.depth = depth


def _journal_boots() -> dict[str, float]:
    import json
    import shutil
    import subprocess

    from moxi import proc

    found = shutil.which("journalctl")
    if found is None:
        return {}
    try:
        done = proc.run([found, "--list-boots", "--output=json", "--no-pager"],
                        timeout_s=JOURNAL_TIMEOUT_S)
        out = done.stdout.decode("utf-8", "replace") if isinstance(done.stdout, bytes) \
            else (done.stdout or "")
        boots = json.loads(out) if done.returncode == 0 else []
    except (OSError, subprocess.SubprocessError, ValueError):
        return {}
    ends = {}
    for boot in boots if isinstance(boots, list) else []:
        if isinstance(boot, dict) and isinstance(boot.get("boot_id"), str) \
                and isinstance(boot.get("last_entry"), int):
            ends[_boot_key(boot["boot_id"])] = boot["last_entry"] / 1e6
    return ends


def server_end(server: str, current: ServerNow) -> float | None:
    """When server `server` (`<boot id>:<pid>`) ended, by `current`'s reading of it:
    this boot's current server start for a server of this boot, else that boot's last
    journal entry; None when unknown."""
    boot = _earlier_boot(server)
    if boot is None:
        return None if current.start_time is None else float(current.start_time)
    return journal_end(boot)


def ended_by_itself(last: Last) -> bool:
    """Whether `last`'s run ended by itself: status 0, no signal, a trusted status."""
    ended = last.ended
    return (ended is not None and ended.settled is None and ended.status == 0
            and ended.signal is None and last.status_trusted)


def planned_cgroup(plan: CapPlan, env: Mapping[str, str]) -> str | None:
    """The pane scope's cgroup path, from the user manager's root and the plan's slice."""
    import subprocess

    try:
        done = subprocess.run(
            ["systemctl", "--user", "show", "--property=ControlGroup", "--value"],
            capture_output=True, text=True, errors="replace", env=env,
            timeout=MEMORY_JOURNAL_TIMEOUT_S, stdin=subprocess.DEVNULL, check=True)
    except (OSError, subprocess.SubprocessError):
        return None
    root = done.stdout.strip()
    if not root.startswith("/"):
        return None
    parts = plan.slice_name.removesuffix(".slice").split("-")
    slices = "/".join("-".join(parts[:n]) + ".slice" for n in range(1, len(parts) + 1))
    return f"{root.rstrip('/')}/{slices}/{plan.unit}"


def _memory_journal(deadline: float, *args: str) -> tuple[int, str]:
    import subprocess

    left_s = deadline - time.monotonic()
    if left_s <= 0:
        return 124, ""
    try:
        done = subprocess.run(["journalctl", "--no-pager", "--quiet", *args],
                              capture_output=True, text=True, errors="replace",
                              timeout=min(left_s, MEMORY_JOURNAL_TIMEOUT_S),
                              stdin=subprocess.DEVNULL)
    except subprocess.TimeoutExpired:
        return 124, ""
    except OSError:
        return 127, ""
    return done.returncode, done.stdout


def _memory_limit_words(last: Last, figure: str, *, windows_job: bool = False) -> str:
    from .shell import MAX_KEY

    session = (last.meta or {}).get("session_id")
    resume = (f" Go on with it: moxi launcher run --resume {shlex.quote(session)}."
              if last.label.startswith("launcher:") and isinstance(session, str)
              and session else "")
    whole_job = " Windows ended the whole session." if windows_job else ""
    return (f"ended: it reached its memory limit{figure}.{whole_job}"
            f"{resume} Change the limit: moxi config set slots {MAX_KEY} N")


def memory_end_words(last: Last, *, log: KillLog | None = None) -> str | None:
    """Explain a pane's end using its job's exit status or its scope's journal evidence."""
    from moxi import proc

    scope, ended = last.scope, last.ended
    if scope is None or ended is None or ended.settled is not None:
        return None
    if scope.unit == "":
        if scope.max_mib and ended.signal is None and ended.status == JOB_MEMORY_EXIT:
            return _memory_limit_words(last, f" ({scope.max_mib} MiB)", windows_job=True)
        return None
    if (ended.signal not in (None, 9)
            or (ended.signal is None and ended.status is not None)):
        return None
    until = ended.at + MEMORY_END_GRACE_S
    if ended.at == int(ended.at):
        # Include the last microsecond of the whole second tmux gives as pane_dead_time.
        until = max(until, ended.at + 0.999999)
    wait_s = max(0.0, min(MEMORY_END_GRACE_S, until - time.time()))
    if log is None:
        journal_deadline = time.monotonic() + wait_s + MEMORY_JOURNAL_TIMEOUT_S
        log = proc.KillLog(journal=lambda *args: _memory_journal(journal_deadline, *args))
    deadline = log.clock() + wait_s

    def journal(*args: str) -> tuple[int, str]:
        if "--user" in args:
            args += (f"--since=@{last.at:.6f}",)
        if "short-unix" in args:
            args += (f"--until=@{until:.6f}",)
        return log.journal(*args)

    bounded_log = replace(log, journal=journal)
    while True:
        found = proc.memory_kills(scope.cgroup or "", last.at, unit=scope.unit, log=bounded_log)
        kill = next((item for item in reversed(found.kills)
                     if item.pid == scope.pid and item.task_memcg == scope.cgroup
                     and item.at is not None and last.at <= item.at <= until), None)
        left_s = deadline - log.clock()
        if kill is not None or found.by_oomd or found.log != "read" or left_s <= 0:
            break
        log.sleeper(min(left_s, MEMORY_JOURNAL_RETRY_S))
    if kill is not None:
        if kill.cap == "own":
            figure = (f" ({scope.max_mib} MiB and {scope.swap_mib} MiB of swap)"
                      if scope.max_mib is not None else "")
            return _memory_limit_words(last, figure)
        return "ended: the computer ran out of memory. Its own limit wasn't the cause."
    if found.by_oomd:
        return "ended by the system because memory was short."
    return None


def crashed(state: str, last: Last | None, current: ServerNow | None) -> bool:
    """Whether a slot in `state` with last launch `last` reads crashed against
    `current`, the server answering now (None: none answers, and nothing is crashed)."""
    if current is None or state == OCCUPIED or last is None or last.server is None:
        return False
    current_id = current.server_id if current.server_id is not None else server_id(current.pid)
    if last.server == current_id:
        return False
    if ended_by_itself(last):
        return False
    if last.ended is None:
        return True
    if last.ended.settled is not None:
        return False
    end = server_end(last.server, current)
    return end is not None and last.ended.at >= end - WINDOW_S


def _number(text: str) -> int | None:
    text = text.strip()
    return int(text) if text.lstrip("-").isdigit() else None


def _signal(text: str) -> int | None:
    """The hook's `#{pane_dead_signal}` as a signal number. tmux on Linux prints the
    number and tmux on macOS the name (hup, term), so a name is matched case-blind,
    with or without its `SIG` prefix, against this system's signal table. Anything else
    is no signal. The name lookup is the core's idiom for systemd's `$EXIT_STATUS`
    (`moxi.run._systemd_exit`), repeated here rather than imported."""
    if (number := _number(text)) is not None:
        return number
    import signal

    try:
        return int(signal.Signals[f"SIG{text.strip().upper().removeprefix('SIG')}"])
    except KeyError:
        return None


def write_ended(number: int, token: str, status: int | None, signal: int | None,
                at: float | None, *, state_dir: Path | None = None,
                timeout_s: float = LOCK_WAIT_S,
                only_if_absent: bool = False,
                trust: bool | None = None) -> bool:
    """Write `last.ended` for slot `number` when its `last.run` is `token`; True when
    written. `at` None is now. With `only_if_absent`, writes nothing when `last.ended` is
    already recorded. With `trust` False, also marks `last.status_trusted` False so an
    untrusted end never reads as a clean end. Raises `TryAgain` when the lock is not had
    in `timeout_s` seconds."""
    path = lock = None
    if state_dir is not None:
        path, lock = Path(state_dir) / "slots.json", Path(state_dir) / "slots.lock"
    with registry.locked(timeout_s, path=lock):
        reg = registry.read(path)
        row = reg.rows.get(number)
        if row is None or row.last is None or row.last.run != token:
            return False
        if only_if_absent and row.last.ended is not None:
            return False
        ended = RunEnd(time.time() if at is None else float(at), status, signal)
        row.last = _with_ended(row.last, ended, trust=trust)
        registry.write(reg, path)
        return True


def _with_ended(last: Last, ended: RunEnd, *, trust: bool | None = None) -> Last:
    if trust is False:
        return replace(last, ended=ended, status_trusted=False)
    return replace(last, ended=ended)


def main(argv: list[str] | None = None) -> int:
    """`python -m moxi_slots.runs STATE_DIR N TOKEN STATUS SIGNAL TIME`: the hook's entry
    point. Always 0, and prints nothing a person would see."""
    args = sys.argv[1:] if argv is None else argv
    try:
        state_dir, number, token, status, signal, at = args
        write_ended(int(number), token, _number(status), _signal(signal),
                    None if _number(at) is None else float(_number(at)),
                    state_dir=Path(state_dir))
    except Exception as exc:  # noqa: BLE001 -- the screen is no place for it; the log is
        _log_failure(args, exc)
    return 0


def _log_failure(args: list[str], exc: Exception) -> None:
    """One line in the state directory's hooks log for a run end the hook could not
    write, for the doctor to report: the run it missed reads crashed later."""
    from moxi import files

    from . import places

    try:
        state_dir = Path(args[0]) if args else None
        files.append_record(places.hooks_log(state_dir), {
            "at": time.time(), "slot": args[1] if len(args) > 1 else None,
            "run": args[2] if len(args) > 2 else None,
            "error": f"{type(exc).__name__}: {exc}"[:500]}, max_bytes=HOOKS_LOG_BYTES)
    except Exception:  # noqa: BLE001 -- nowhere left to say it
        pass


__all__ = ["HOOK", "LOCK_WAIT_S", "BOOT_ID", "WINDOW_S", "JOURNAL_TIMEOUT_S",
           "JOURNAL_RETRY_S", "HOOKS_LOG_BYTES", "new_token", "boot_id", "server_id",
           "server_pid", "tmux_quoted", "hook_command", "set_hook_args", "journal_end",
           "read_journal_first", "journal_closed", "server_end", "ended_by_itself",
           "crashed", "write_ended", "main"]


if __name__ == "__main__":
    sys.exit(main())
