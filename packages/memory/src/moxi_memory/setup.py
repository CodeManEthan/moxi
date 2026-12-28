"""memory's setup and teardown: what `moxi install memory` runs, and what an uninstall runs.

`setup()` is the announcement's `SETUP`. In order:

1. **Roots.** Which harness roots and archive folders sessions found, how many sessions
   each holds, and which archive folders don't answer. Setup says nothing, here or in
   step 2, of a Grok, Muse, Antigravity or Copilot that has no root here and nothing in the
   index (`status.left_out`). When it finds Codex sessions that turns didn't start, it says memory reads them only on a
   catch-up walk, and points at the `ingest` timer that runs one every hour: the install
   asks about the timer right after setup, and setup prints the line that turns it on.
2. **Retention.** memory indexes transcripts where each harness keeps them, so nothing
   outlives a harness's own cleanup. Each harness's setting is read through sessions'
   `retention()` and printed with what to raise. Setup changes no retention setting.
3. **Claude Code's auto memory.** When Claude Code's user settings don't set
   `autoMemoryEnabled` to false and `CLAUDE_CODE_DISABLE_AUTO_MEMORY` isn't set, setup
   says Moxi isn't meant to run beside a second memory tool and offers to turn auto memory
   off. It changes the file only on a yes, and only that one key: it keeps the file's
   mode, keeps a symbolic link a link by writing its target, and keeps every other key's
   value. The file is written back from its parsed form, so key order and indentation may
   change, and setup says so before it asks. It refuses a file it can't parse, and says
   why. With no yes, or nobody at the keyboard, it writes nothing and prints the key to
   set. When auto memory is already off it says nothing, and so it does on a machine with
   no Claude Code, where neither its settings file nor the folder that holds it exists.
4. **When memory was set up here.** Setup settles it (`moxi_memory.old_sessions.settle`),
   which says which sessions are old, and which turns old sessions off on an update where no
   read of them had begun; step 5 then says that the update did. Where it can't be settled, because the config can't
   be read or written or the index can't be read just now, setup says why, starts nothing
   and returns 1.
5. **The first read.** Setup starts or resumes it in the background and says how to
   check its progress or turn old sessions off. With old sessions off, it starts a read
   of newer sessions alone. A completed or running read, an index from an export
   (`import.from`), or an update that just turned old sessions off needs no start.
   This step asks nothing.

Redaction speed: setup says nothing about secrets' engine. The first full ingest runs
fast enough on secrets' fallback, and where no ready wheel of the fast engine fits, its
install would build from source; `moxi doctor secrets` offers it where one fits.

`teardown()` is the announcement's `TEARDOWN`. It leaves Claude Code's settings as they
are and says that auto memory is not turned back on.
"""

from __future__ import annotations

import json
import os
import sys
from collections.abc import Callable, Mapping
from typing import TextIO

MODULE = "memory"
#: Claude Code's setting for auto memory, and the variable that turns it off.
AUTO_MEMORY_KEY = "autoMemoryEnabled"
AUTO_MEMORY_ENV = "CLAUDE_CODE_DISABLE_AUTO_MEMORY"
#: The commands that turn Claude Code's auto memory off and back on.
AUTO_MEMORY_DISABLE_LINE = "moxi memory auto-memory disable"
AUTO_MEMORY_ENABLE_LINE = "moxi memory auto-memory enable"
#: The client name turns' Codex host gives Codex, which Codex writes as a rollout's
#: `originator`. A rollout with another originator was started outside turns.
TURNS_CODEX_CLIENT = "moxi-turns"
#: The line that turns the ingest timer on.
TIMER_LINE = "moxi config set memory ingest.timer.enabled true"
#: The line that starts a walk by hand, and the one that watches it.
INGEST_LINE = "moxi memory ingest"
STATUS_LINE = "moxi memory status"
#: The line that turns ingest back on after an import.
UNSET_IMPORT_LINE = "moxi config unset memory import.from"
#: The line that runs memory's setup again.
SETUP_LINE = "moxi install memory --setup-only"
#: How setup begins to say that settling when memory was set up turned old sessions off.
TURNED_OFF = "This update turned old sessions off"


def _say(out: TextIO, text: str) -> None:
    print(f"memory: {text}", file=out)


def _ask(question: str) -> str:
    try:
        return input(question)
    except EOFError:
        print()
        return ""


def _yes(answer: str) -> bool | None:
    text = answer.strip().lower()
    if text in ("y", "yes"):
        return True
    if text in ("", "n", "no"):
        return False
    return None


def confirm(question: str, ask: Callable[[str], str] = _ask) -> bool:
    """True only on a typed yes; three answers that are neither read as no."""
    for _ in range(3):
        answer = _yes(ask(question))
        if answer is not None:
            return answer
    return False


def _harnesses(env) -> tuple[str, ...]:
    from moxi.config import ConfigError

    from . import settings

    try:
        return tuple(settings.read(env)["harnesses"])
    except ConfigError:
        return settings.HARNESSES


# -- 1. the roots -----------------------------------------------------------------------

def _spawned(header, unknown) -> bool:
    spawn = getattr(header, "spawn", None)
    return spawn is not None and spawn is not unknown


def _outside_turns(header) -> bool:
    meta = getattr(header, "meta", None)
    originator = meta.get("originator") if isinstance(meta, Mapping) else None
    return originator != TURNS_CODEX_CLIENT


def _harness_name(name: str, env: Mapping[str, str] | None = None) -> str:
    """Harness `name` as the core's harness table names it."""
    from moxi import harnesses

    return harnesses.display_name(name, env)


def roots(harnesses, out: TextIO, env: Mapping[str, str] | None = None) -> int:
    """Print each folder of each harness (its root, then its archive folders) and how
    many sessions each holds, and each archive folder that doesn't answer; return how many
    Codex sessions turns didn't start."""
    from moxi_sessions import api

    from .ingest import imported

    outside = 0
    for harness in harnesses:
        name = _harness_name(harness, env)
        try:
            listings = api.corpus(harness, heads=(harness == "codex"))
        except Exception as exc:  # noqa: BLE001 - folders that can't be read are said
            _say(out, f"{name}: its folders can't be read: {exc}")
            continue
        for listing in listings:
            held_in = getattr(listing, "held_in", "archive" if listing.is_archive else "live")
            where = (f"archive folder {listing.root}" if held_in == "archive"
                     else listing.root if held_in == "live"
                     else f"{held_in} root {listing.root}")
            if not listing.ok:
                if held_in == "archive":
                    _say(out, f"{name}: {where} doesn't answer: {listing.reason}")
                else:
                    _say(out, f"{name}: no sessions found ({listing.root}: "
                              f"{listing.reason})")
                continue
            count = 0
            for entry in listing:
                source = entry.source
                if source.agent_id is not None:
                    continue
                header = entry.header
                if harness == "codex":
                    if header is not None and (_spawned(header, api.UNKNOWN)
                                               or imported(header)):
                        continue
                    if header is not None and _outside_turns(header) \
                            and held_in == "live":
                        outside += 1
                if harness == "opencode" and header is not None:
                    if getattr(header, "parent", None) not in (None, api.UNKNOWN):
                        continue
                count += 1
            _say(out, f"{name}: {count} session{'s' if count != 1 else ''} in {where}")
    return outside


def timer_lines(outside: int, *, timer_on: bool, out: TextIO) -> None:
    """The Codex sessions turns didn't start, and the timer that reads them."""
    if not outside:
        return
    _say(out, f"{outside} Codex session{'s' if outside != 1 else ''} here "
              f"{'were' if outside != 1 else 'was'} not started through turns. memory "
              "reads such a session only on a catch-up walk, which runs when some other "
              "session ends; if Codex compresses its rollout first, it is not read.")
    if not timer_on:
        _say(out, "the ingest timer runs that walk every hour. Turn it on when the "
                  f"install asks, or later with: {TIMER_LINE}")


# -- 2. retention -----------------------------------------------------------------------

def retention_lines(harnesses, out: TextIO, env=None) -> None:
    """memory's retention head, then each harness's lines from sessions."""
    from moxi_sessions import api

    _say(out, "memory indexes transcripts where each harness keeps them, so nothing "
              "outlives a harness's own cleanup unless a copy is in an archive folder "
              "sessions reads. Setup changes no retention setting and no archive key.")
    for item in api.retention(env):
        if item.harness in harnesses:
            for line in item.lines:
                _say(out, line)
    _say(out, "A session copied into an archive folder stays in memory while the folder "
              "keeps it; sessions never changes the folder. Add one to sessions' "
              "`claude.archives` or `codex.archives` (`moxi config sessions`).")


# -- 3. Claude Code's auto memory -------------------------------------------------------

class Unreadable(Exception):
    """A settings file memory won't write, and why."""


class NoClaudeCode(Exception):
    """This machine shows no sign of Claude Code; the text names where it was looked for."""


def _settings_file(env) -> str:
    from moxi_sessions import api

    for item in api.retention(env):
        if item.harness == "claude" and item.file:
            return item.file
    raise Unreadable("Claude Code's settings file is not known")


def _load(path: str) -> dict | None:
    """The parsed settings, or None when the file doesn't exist. Raises `Unreadable`."""
    try:
        with open(path, "rb") as fh:
            data = fh.read()
    except FileNotFoundError:
        return None
    except OSError as exc:
        raise Unreadable(f"{path} can't be read: {exc.strerror or exc}") from None
    try:
        parsed = json.loads(data.decode("utf-8"))
    except (ValueError, UnicodeDecodeError) as exc:
        raise Unreadable(f"{path} can't be parsed: {exc}") from None
    if not isinstance(parsed, dict):
        raise Unreadable(f"{path} doesn't hold a JSON object")
    return parsed


def auto_memory_on(env: Mapping[str, str], data: dict | None) -> bool:
    """Whether Claude Code's auto memory is on for these settings and this environment."""
    if env.get(AUTO_MEMORY_ENV):
        return False
    return not (data is not None and data.get(AUTO_MEMORY_KEY) is False)


def write_auto_memory(path: str, *, on: bool) -> str:
    """Set `autoMemoryEnabled` to `on` in the settings file at `path`, keeping its mode,
    its link and every other key's value; a file that doesn't exist is made. Returns the
    file written (a link's target). Raises `Unreadable` when the file can't be parsed, and
    OSError when it can't be written."""
    from moxi import files

    target = os.path.realpath(path)
    data = _load(target)
    try:
        mode = os.stat(target).st_mode & 0o7777
    except FileNotFoundError:
        mode = 0o600
    data = {} if data is None else data
    data[AUTO_MEMORY_KEY] = on
    files.atomic_write(target, json.dumps(data, indent=2, ensure_ascii=False) + "\n",
                       mode=mode)
    return target


def _no_claude_code(path: str) -> bool:
    """Whether this machine shows no sign of Claude Code: neither its settings file nor
    the folder that holds it exists."""
    return not os.path.lexists(path) and not os.path.isdir(os.path.dirname(path))


def set_auto_memory(env: Mapping[str, str], *, on: bool) -> tuple[str, bool]:
    """Turn Claude Code's auto memory on or off in its user settings file, which is what
    `moxi memory auto-memory` does. Returns the file and whether it was written: a file
    that says so already is left alone, byte for byte, and with `on` so is one that
    doesn't exist. Raises `NoClaudeCode` where neither the file nor its folder exists,
    and makes no folder; `Unreadable` when the file can't be parsed; and OSError when it
    can't be written."""
    path = _settings_file(env)
    if _no_claude_code(path):
        raise NoClaudeCode(f"neither {path} nor its folder exists")
    target = os.path.realpath(path)
    data = _load(target)
    if (data is not None and data.get(AUTO_MEMORY_KEY) is False) is not on:
        return target, False
    return write_auto_memory(path, on=on), True


def auto_memory(ask: Callable[[str], str] | None, out: TextIO, env) -> bool:
    """Step 3. Returns False only when a write failed."""
    try:
        path = _settings_file(env)
        if _no_claude_code(path):
            return True
        data = _load(os.path.realpath(path))
    except Unreadable as exc:
        if env.get(AUTO_MEMORY_ENV):
            return True
        _say(out, f"Claude Code's auto memory may be on, but {exc}, so setup won't change "
                  f"it. To turn it off, set \"{AUTO_MEMORY_KEY}\": false there.")
        return True
    if not auto_memory_on(env, data):
        return True
    _say(out, "Claude Code's auto memory is on. Moxi isn't meant to run beside a second "
              "memory tool. Bringing Claude Code's saved memories into Moxi may come later.")
    key_line = f"set \"{AUTO_MEMORY_KEY}\": false in {path}"
    if ask is None:
        _say(out, f"to turn auto memory off, {key_line}")
        return True
    _say(out, f"setup can turn it off by setting {AUTO_MEMORY_KEY} to false in {path}. "
              "The file is written back from its parsed form, so its key order and "
              "indentation may change; every other key keeps its value.")
    if not confirm("Turn Claude Code's auto memory off? [y/N] ", ask):
        _say(out, f"auto memory stays on; to turn it off later, {key_line}")
        return True
    try:
        written = write_auto_memory(path, on=False)
    except Unreadable as exc:
        _say(out, f"{exc}, so setup didn't change it; to turn auto memory off, {key_line}")
        return True
    except OSError as exc:
        _say(out, f"{path} was not written: {exc.strerror or exc}; to turn auto memory "
                  f"off, {key_line}")
        return False
    _say(out, f"auto memory is off: {AUTO_MEMORY_KEY} is false in {written}")
    return True


# -- 4. when memory was set up ----------------------------------------------------------

def settle(out: TextIO, env: Mapping[str, str] | None = None, *,
           on_turned_off: Callable[[], object] | None = None) -> float | None:
    """Step 4: the time memory was set up here, settled now if it wasn't; None when it
    can't be, with why printed. Calls `on_turned_off` when settling it turned old sessions
    off."""
    from . import old_sessions

    try:
        return old_sessions.settle(env, from_setup=True, on_turned_off=on_turned_off)
    except old_sessions.settle_errors() as exc:
        _say(out, f"setup can't record when memory was set up here, so nothing is read: "
                  f"{exc}. Run it again with: {SETUP_LINE}")
        return None


# -- 5. the first read -----------------------------------------------------------------

def imported_lines(source: str, *, is_on: bool, moment: float | None,
                   turned_off: bool = False) -> list[str]:
    """Why memory reads no transcripts while the index comes from the export `source`,
    and, with old sessions off, what it leaves out once it reads them again. `turned_off`
    says that this run of setup turned them off."""
    from . import old_sessions
    from .clock import show

    lines = [f"the index came from the export in {source}, so memory reads no transcripts "
             f"here; unset config import.from ({UNSET_IMPORT_LINE}) to index them again"]
    if not is_on:
        since = "memory was set up here" if moment is None else show(moment)
        off = (f"{TURNED_OFF}, so" if turned_off else "Old sessions are off too, so")
        lines.append(f"{off} sessions from before {since} are left "  # noqa: MX7 -- since is clock.show
                     f"out then. To read the old ones too: {old_sessions.ENABLE_LINE}")
    return lines


def _first_read_done(env, *, is_on: bool) -> bool:
    from . import index, old_sessions

    try:
        with index.open_read(env) as reader:
            return (index.meta_get(reader.conn, "first_read") == "1"
                    and not (is_on and old_sessions.is_marked(reader.conn)))
    except index.IndexMissing:
        return False


def first_ingest(out: TextIO, moment: float, env: Mapping[str, str] | None = None, *,
                 turned_off: bool = False) -> bool:
    """Step 5: start an asked walk when the first read still needs one. `moment` is when
    memory was set up here. If settling it in this run turned old sessions off, say so
    and start nothing. Returns False only when the settings can't be read."""
    from moxi import files
    from moxi.config import ConfigError

    from . import importer, index, old_sessions, settings, start
    from .clock import show

    try:
        read = settings.read(env)
    except ConfigError as exc:
        _say(out, f"{exc}, so setup starts no read of your past sessions")
        return False
    is_on = old_sessions.is_on(read)
    source = importer.imported_from(read)
    if source is not None:
        for line in imported_lines(source, is_on=is_on, moment=moment,
                                   turned_off=turned_off):
            _say(out, line)
        return True
    if not is_on:
        said = (f"{TURNED_OFF}, since no read of them had begun: memory doesn't read "
                f"sessions from before {show(moment)}." if turned_off else
                "Old sessions are off: memory doesn't read sessions from before "
                f"{show(moment)}, and this install doesn't change that.")
        fault = index.pointer_fault(env)
        if fault is not None:
            _say(out, f"{said} The index can't be read now ({fault}).")
            return True
        _say(out, f"{said} New ones are read. To read the old ones too: "
                  f"{old_sessions.ENABLE_LINE}")
        if turned_off:
            return True
    try:
        reading = files.lock_held(index.writer_lock_path(env))
        done = _first_read_done(env, is_on=is_on)
    except old_sessions.settle_errors() as exc:
        _say(out, f"setup can't tell whether the first read is done ({exc}). "
                  f"See {STATUS_LINE}.")
        return True
    if done or reading:
        sessions = "your past sessions" if is_on else "your newer sessions"
        if done:
            _say(out, f"Memory has already finished its first read of {sessions}.")
        else:
            _say(out, f"A read is already running. See {STATUS_LINE}.")
        if is_on:
            _say(out, f"To keep old sessions out, run {old_sessions.DISABLE_LINE}.")
        return True

    try:
        start.start_walk(asked=True)
    except Exception as exc:  # noqa: BLE001 - a child that can't start is said
        _say(out, f"The first read didn't start ({exc}). To start it, run {INGEST_LINE}.")
        return True
    if is_on:
        _say(out, "Memory started a background read of your past sessions so you can "
                  "search them. The read sends nothing anywhere. Until it finishes, "
                  "a search may miss some sessions.")
    else:
        _say(out, "Memory started a background read of your newer sessions.")
    _say(out, f"To check its progress, run {STATUS_LINE}.")
    if is_on:
        _say(out, f"To keep old sessions out, run {old_sessions.DISABLE_LINE}.")
    return True


# -- SETUP and TEARDOWN -----------------------------------------------------------------

def _timer_on(env) -> bool:
    from moxi.config import ConfigError

    from . import settings

    try:
        return bool(settings.read(env)["ingest.timer.enabled"])
    except ConfigError:
        return False


def setup(*, ask: Callable[[str], str] | None = None, out: TextIO | None = None,
          env: Mapping[str, str] | None = None) -> int:
    """`SETUP`. `ask` stands in for the question at the keyboard and returns the answer
    typed; with no terminal nothing is asked. Returns 0, or 1 when a write failed, the
    settings can't be read or the time of memory's setup can't be settled."""
    from . import status

    out = sys.stdout if out is None else out
    env = os.environ if env is None else env
    if ask is None and sys.stdin is not None and sys.stdin.isatty():
        ask = _ask
    harnesses = _harnesses(env)
    absent = status.left_out(harnesses, env)
    harnesses = tuple(h for h in harnesses if h not in absent)
    outside = roots(harnesses, out, env)
    timer_lines(outside, timer_on=_timer_on(env), out=out)
    retention_lines(harnesses, out, env)
    ok = True
    if "claude" in harnesses:
        ok = auto_memory(ask, out, env)
    turned = []
    moment = settle(out, env, on_turned_off=lambda: turned.append(True))
    if moment is None:
        if turned:
            from .old_sessions import ENABLE_LINE

            _say(out, f"{TURNED_OFF} all the same. To read them too: {ENABLE_LINE}")
        return 1
    ok = first_ingest(out, moment, env, turned_off=bool(turned)) and ok
    return 0 if ok else 1


def teardown(*, out: TextIO | None = None, env: Mapping[str, str] | None = None) -> int:
    """`TEARDOWN`: leave Claude Code's settings as they are, and say so. Returns 0."""
    out = sys.stdout if out is None else out
    env = os.environ if env is None else env
    try:
        where = f" ({_settings_file(env)})"
    except Unreadable:
        where = ""
    _say(out, f"Claude Code's settings{where} are left as they are. If setup turned auto "
              f"memory off, it stays off; set {AUTO_MEMORY_KEY} to true there to turn it "
              "back on.")
    return 0


__all__ = ["AUTO_MEMORY_DISABLE_LINE", "AUTO_MEMORY_ENABLE_LINE", "AUTO_MEMORY_ENV",
           "AUTO_MEMORY_KEY", "INGEST_LINE", "NoClaudeCode", "SETUP_LINE",
           "STATUS_LINE", "TIMER_LINE", "TURNED_OFF", "TURNS_CODEX_CLIENT", "UNSET_IMPORT_LINE",
           "Unreadable", "auto_memory", "auto_memory_on", "first_ingest",
           "imported_lines", "retention_lines", "roots", "set_auto_memory", "settle", "setup",
           "teardown", "timer_lines", "write_auto_memory"]
