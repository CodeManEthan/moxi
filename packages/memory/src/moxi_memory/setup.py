"""memory's setup and teardown: what `moxi install memory` runs, and what an uninstall runs.

`setup()` is the announcement's `SETUP`. In order:

1. **Roots.** Which harness roots and archive folders sessions found, how many sessions
   each holds, and which archive folders don't answer. Setup says nothing, here or in
   step 2, of a Grok, Muse, Antigravity or Copilot that has no root here and nothing in the
   index (`status.left_out`). When it finds Codex sessions that turns didn't start, it says
   memory reads them only on a catch-up walk, and prints the line that turns on the
   `ingest` timer, which runs one every hour. An install leaves that timer off.
2. **Retention.** memory indexes transcripts where each harness keeps them, so nothing
   outlives a harness's own cleanup unless a copy is in an archive folder. Setup says so,
   says what an archive folder does, and names `moxi doctor sessions` for how long each
   harness keeps its files; sessions' own setup prints each harness's lines. Setup
   changes no retention setting.
3. **Claude Code's auto memory.** The one question setup asks, since a yes changes
   something of the person's. With auto memory on, setup asks when Claude Code's folder
   holds anything that is not Moxi's own, and it stops at the first such entry. Moxi's
   own is a target some placement holds (`moxi.place.placed_targets`, compared by
   `target_key`), a folder that holds nothing else, and a settings file with nothing but
   the status line that runs Moxi's render. Anything else, such as `projects/`, means
   Claude Code is in use, with or without a settings file. An entry that can't be read
   counts as the person's. An empty folder, or none, does not. Setup also asks nothing
   where `autoMemoryEnabled` is false, where `CLAUDE_CODE_DISABLE_AUTO_MEMORY` is set,
   where the file can't be parsed or written, or where config `harnesses` leaves out
   claude.
   Else it asks `QUESTION` through
   `moxi.choices.ask_own`, which asks only a person who typed the install, and only until
   memory's setup has finished here once: an update asks nothing. A yes where there is
   no settings file makes the file with that one key, as `moxi memory auto-memory
   disable` does. On a file that is there, a yes changes only that one key: it keeps the
   file's mode, keeps a symbolic link a link by writing its target, and keeps any UTF-8
   byte-order mark and every other key's value, the status line included. If the path
   leads to a different file after the answer, setup writes neither file.
   The file is written back from its parsed form, so key order and indentation may
   change. After a no, no answer, or with nobody there it writes nothing and prints
   nothing: the list the install ends with names auto memory and the command that changes
   it when the settings can be written. If they can't, the list says what to fix.
   A yes that can't be written says why, and setup returns 1.
4. **When memory was set up here.** Setup settles it (`moxi_memory.old_sessions.settle`),
   which says which sessions are old, and which turns old sessions off on an update where no
   read of them had begun; step 5 then says that the update did. Where it can't be settled, because the config can't
   be read or written or the index can't be read just now, setup says why, starts nothing
   and returns 1.
5. **The first read.** Setup starts or resumes it in the background and says how to
   check its progress or turn old sessions off. With old sessions off, it starts a read
   of newer sessions alone. A completed or running read, an index from an export
   (`import.from`), or an update that just turned old sessions off needs no start.

Redaction speed: setup says nothing about secrets' engine. The first full ingest runs
fast enough on secrets' fallback, and where no ready wheel of the fast engine fits, its
install would build from source; `moxi doctor secrets` offers it where one fits.

`own_lines()` is the announcement's `CHOICES`: memory's lines in the list an install ends
with, read from the state as it is. `set_auto_memory()` is what
`moxi memory auto-memory enable` and `disable` do, through the function setup's yes
writes with.

`teardown()` is the announcement's `TEARDOWN`. It leaves Claude Code's settings as they
are and says that auto memory is not turned back on, naming the key to set in the file:
`moxi memory auto-memory` goes with memory.
"""

from __future__ import annotations

import codecs
import json
import os
import sys
from collections.abc import Callable, Mapping
from pathlib import Path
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
#: The line that says how long each harness keeps its transcripts.
RETENTION_LINE = "moxi doctor sessions"
#: The line that starts a walk by hand, and the one that watches it.
INGEST_LINE = "moxi memory ingest"
STATUS_LINE = "moxi memory status"
#: The line that turns ingest back on after an import.
UNSET_IMPORT_LINE = "moxi config unset memory import.from"
#: The line that runs memory's setup again.
SETUP_LINE = "moxi install memory --setup-only"
#: How setup begins to say that settling when memory was set up turned old sessions off.
TURNED_OFF = "This update turned old sessions off"
#: What setup asks about Claude Code's auto memory; `moxi.choices.ask_own` adds `[y/N]`.
QUESTION = ("memory: Claude Code keeps its own memory as well, and Moxi isn't meant to run\n"
            "beside a second one. A yes sets autoMemoryEnabled to false in its settings "
            "file.\n"
            "Turn Claude Code's auto memory off?")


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
        _say(out, f"the ingest timer runs that walk every hour. Turn it on with: {TIMER_LINE}")


# -- 2. retention -----------------------------------------------------------------------

def retention_lines(out: TextIO) -> None:
    """memory's two sentences on what it keeps: nothing outlives a harness's own cleanup,
    and what an archive folder does. sessions' setup prints each harness's own lines."""
    _say(out, "memory indexes transcripts where each harness keeps them, so nothing "
              "outlives a harness's own cleanup unless a copy is in an archive folder "
              "sessions reads. Setup changes no retention setting and no archive key. "
              f"How long each harness keeps its files: {RETENTION_LINE}")
    _say(out, "A session copied into an archive folder stays in memory while the folder "
              "keeps it; sessions never changes the folder. Add one to sessions' "
              "`claude.archives` or `codex.archives` (`moxi config sessions`).")


# -- 3. Claude Code's auto memory -------------------------------------------------------

class Unreadable(Exception):
    """A settings file memory won't write, and why."""


class NoClaudeCode(Exception):
    """This machine shows no sign of Claude Code; the text names where it was looked for."""


def _settings_file(env: Mapping[str, str]) -> str:
    from moxi import harnesses

    try:
        claude_dir = harnesses.own_dir("claude", env)
    except LookupError as exc:
        raise Unreadable(f"Can't find Claude Code's settings file. {exc}") from None
    assert claude_dir is not None  # Claude Code's shipped entry gives a default.
    return str(claude_dir / "settings.json")


def _load(path: str) -> tuple[dict | None, bool]:
    """The parsed settings and whether the file has a UTF-8 byte-order mark.

    A missing file gives None and no mark. Raises `Unreadable` on a read or parse error.
    """
    try:
        with open(path, "rb") as fh:
            data = fh.read()
    except FileNotFoundError:
        return None, False
    except OSError as exc:
        raise Unreadable(f"{path} can't be read: {exc.strerror or exc}") from None
    try:
        parsed = json.loads(data.decode("utf-8-sig"))
    except (ValueError, UnicodeDecodeError) as exc:
        raise Unreadable(f"{path} can't be parsed: {exc}") from None
    if not isinstance(parsed, dict):
        raise Unreadable(f"{path} doesn't hold a JSON object")
    return parsed, data.startswith(codecs.BOM_UTF8)


def off_by_variable(env: Mapping[str, str]) -> bool:
    """Whether `CLAUDE_CODE_DISABLE_AUTO_MEMORY` is set in `env`, which keeps Claude
    Code's auto memory off whatever its settings file says."""
    return bool(env.get(AUTO_MEMORY_ENV))


def auto_memory_on(env: Mapping[str, str], data: dict | None) -> bool:
    """Whether Claude Code's auto memory is on for these settings and this environment."""
    if off_by_variable(env):
        return False
    return not (data is not None and data.get(AUTO_MEMORY_KEY) is False)


def write_auto_memory(path: str, *, on: bool) -> str:
    """Set `autoMemoryEnabled` to `on` in the settings file at `path`, keeping its mode,
    its link, any UTF-8 byte-order mark and every other key's value. A file that doesn't
    exist is made. Returns the file written (a link's target). Raises `Unreadable` when
    the file can't be parsed, and OSError when it can't be written."""
    target = os.path.realpath(path)
    _write_auto_memory(target, on=on)
    return target


def _write_auto_memory(target: str, *, on: bool) -> None:
    """Read the current settings and write the one key at the resolved target."""
    from moxi import files

    data, has_bom = _load(target)
    try:
        mode = os.stat(target).st_mode & 0o7777
    except FileNotFoundError:
        mode = 0o600
    data = {} if data is None else data
    data[AUTO_MEMORY_KEY] = on
    text = json.dumps(data, indent=2, ensure_ascii=False) + "\n"
    encoding = "utf-8-sig" if has_bom else "utf-8"
    files.atomic_write(target, text.encode(encoding), mode=mode)


def _only_placed_line(data: dict) -> bool:
    """Whether `data` is nothing but a status line that runs Moxi's render.

    Statusline writes that, and no other key, when Claude Code's folder is there and its
    settings file is not. That file is Moxi's. Setup still asks when something else in
    the folder is the person's, and a yes keeps this line."""
    if set(data) != {"statusLine"}:
        return False
    value = data["statusLine"]
    if not isinstance(value, dict):
        return False
    command = value.get("command")
    if not isinstance(command, str):
        return False
    normalized = command.replace("\\", "/").lower()
    render = "/moxi-statusline-render"
    return render in normalized or render + ".exe" in normalized


def _placed_keys() -> frozenset[str]:
    """Every target a placement holds, as the ledger keys it."""
    from moxi.place import placed_targets

    return placed_targets()


def _entry_is_moxis(entry: os.DirEntry, placed: frozenset[str]) -> bool:
    """Whether this one entry is Moxi's. A placed target is not entered."""
    from moxi.place import target_key

    try:
        key = target_key(entry.path)
    except OSError:
        return False
    if key in placed:
        return True
    if entry.name == "settings.json":
        try:
            data, _ = _load(entry.path)
        except Unreadable:
            return False
        return data is not None and _only_placed_line(data)
    try:
        is_dir = entry.is_dir(follow_symlinks=False)
    except OSError:
        return False
    if is_dir:
        return _only_moxis(entry.path, placed)
    return False


def _only_moxis(path: str, placed: frozenset[str]) -> bool:
    """Whether `path` holds nothing that is the person's.

    Stops at the first entry that is. An entry that can't be read is the person's, and
    so is a file that is not a placed target or the status-line settings file. An empty
    directory holds nothing else."""
    try:
        with os.scandir(path) as scan:
            entries = list(scan)
    except OSError:
        return False
    return all(_entry_is_moxis(entry, placed) for entry in entries)


def _person_uses_claude(claude_dir: str) -> bool:
    """Whether `claude_dir` holds something of the person's, looked at until the first."""
    return not _only_moxis(claude_dir, _placed_keys())


def _no_claude_code(path: str) -> bool:
    """Whether this machine shows no sign of Claude Code: neither its settings file nor
    the folder that holds it exists."""
    return not os.path.lexists(path) and not os.path.isdir(os.path.dirname(path))


def _write_obstacle(target: str, *, exists: bool) -> str | None:
    """Explain a known obstacle to replacing the resolved settings file."""
    # Atomic writes create a sibling and rename it over the file. POSIX checks the
    # directory permissions. Windows also refuses to replace a read-only file, which
    # os.access can see. Windows ACLs and sharing violations can still refuse the write.
    if sys.platform == "win32" and exists and not os.access(target, os.W_OK):
        return (f"The file {target} is read-only. Clear its read-only attribute "
                "to change auto memory.")
    settings_dir = Path(target).parent
    while not settings_dir.exists() and settings_dir != settings_dir.parent:
        settings_dir = settings_dir.parent
    if not os.access(settings_dir, os.W_OK | os.X_OK):
        return (f"The folder {settings_dir} can't be written. Restore write access "
                "to the folder to change auto memory.")
    return None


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
    data, _ = _load(target)
    if (data is not None and data.get(AUTO_MEMORY_KEY) is False) is not on:
        return target, False
    _write_auto_memory(target, on=on)
    return target, True


def auto_memory(out: TextIO, env: Mapping[str, str]) -> bool:
    """Step 3: look, then ask. Returns False only when a yes couldn't be written."""
    from moxi import choices

    try:
        path = _settings_file(env)
    except Unreadable as exc:
        _say(out, str(exc))
        return True
    claude_dir = os.path.dirname(path)
    exists = os.path.lexists(path)
    if not exists and not os.path.isdir(claude_dir):
        return True
    target = os.path.realpath(path)
    data = None
    if exists:
        try:
            data, _ = _load(target)
        except Unreadable:
            return True
    if not auto_memory_on(env, data):
        return True
    if _write_obstacle(target, exists=data is not None):
        return True
    if not _person_uses_claude(claude_dir):
        return True
    if not choices.ask_own(MODULE, QUESTION, suggest=False):
        return True
    try:
        if os.path.realpath(path) != target:
            _say(out, f"{path} is now a different settings file, so setup didn't turn "
                      "auto memory off")
            return False
        _write_auto_memory(target, on=False)
    except Unreadable as exc:
        _say(out, f"{exc}, so setup didn't turn auto memory off")
        return False
    except OSError as exc:
        _say(out, f"{path} was not written ({exc.strerror or exc}), so setup didn't turn "
                  "auto memory off")
        return False
    _say(out, f"auto memory is off: {AUTO_MEMORY_KEY} is false in {target}")
    return True


# -- the list of choices ----------------------------------------------------------------

def own_lines(env: Mapping[str, str]) -> list:
    """`CHOICES`: memory's own lines in the list an install ends with and
    `moxi modules --choices` shows, each read from the state as it is now. One says
    whether memory reads the sessions from before it was set up, from config
    `ingest.old_sessions` alone. One says whether Claude Code's auto memory is on, where
    Claude Code is here and config `harnesses` names claude (`auto_memory_line`).

    It reads memory's config and Claude Code's settings file and only reads: it starts
    nothing and opens neither the index nor a transcript. Raises `ConfigError` when
    memory's config can't be read, which the list gives as the reason in place of the
    lines."""
    from moxi.choices import OFF, ON, Choice

    from . import old_sessions, settings

    read = settings.read(env)
    if old_sessions.is_on(read):
        lines = [Choice(MODULE, ON, "Reading your past sessions",
                        old_sessions.DISABLE_LINE, key=old_sessions.KEY)]
    else:
        lines = [Choice(MODULE, OFF, "Reading sessions from before memory was installed",
                        old_sessions.ENABLE_LINE, key=old_sessions.KEY)]
    if "claude" in read["harnesses"]:
        line = auto_memory_line(env)
        if line is not None:
            lines.append(line)
    return lines


def auto_memory_line(env: Mapping[str, str]):
    """The line of the list for Claude Code's auto memory, which is the person's own: on
    with the command that turns it off, or off with the one that turns it back on. Where
    `CLAUDE_CODE_DISABLE_AUTO_MEMORY` is set or the settings file can't be parsed or
    written, the line gives the reason without a command. None on a machine with no
    Claude Code."""
    from moxi.choices import YOURS, Choice

    off_words = (f"Claude Code's auto memory is off while {AUTO_MEMORY_ENV} is set"
                 if off_by_variable(env) else "")
    try:
        path = _settings_file(env)
    except Unreadable as exc:
        words = f"{off_words}. {exc}" if off_words else f"Claude Code's auto memory can't be told: {exc}"
        return Choice(MODULE, YOURS, words, "")
    if _no_claude_code(path):
        return None
    if off_words:
        return Choice(MODULE, YOURS, off_words, "")
    target = os.path.realpath(path)
    try:
        data, _ = _load(target)
    except Unreadable as exc:
        return Choice(MODULE, YOURS, f"Claude Code's auto memory can't be told: {exc}", "")
    on = auto_memory_on(env, data)
    words = f"Claude Code's auto memory is {'on' if on else 'off'}"
    if obstacle := _write_obstacle(target, exists=data is not None):
        return Choice(MODULE, YOURS, f"{words}. {obstacle}", "")
    if on:
        return Choice(MODULE, YOURS, words,
                      AUTO_MEMORY_DISABLE_LINE, label="turn it off")
    return Choice(MODULE, YOURS, words, AUTO_MEMORY_ENABLE_LINE, label="turn it back on")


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


def setup(*, out: TextIO | None = None, env: Mapping[str, str] | None = None) -> int:
    """`SETUP`. Returns 0, or 1 when a yes about auto memory couldn't be written, the
    settings can't be read or the time of memory's setup can't be settled."""
    from . import status

    out = sys.stdout if out is None else out
    env = os.environ if env is None else env
    harnesses = _harnesses(env)
    absent = status.left_out(harnesses, env)
    harnesses = tuple(h for h in harnesses if h not in absent)
    outside = roots(harnesses, out, env)
    timer_lines(outside, timer_on=_timer_on(env), out=out)
    retention_lines(out)
    ok = True
    if "claude" in harnesses:
        ok = auto_memory(out, env)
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
    except Unreadable as exc:
        _say(out, f"Claude Code's settings are left as they are. {exc}")
        return 0
    _say(out, f"Claude Code's settings{where} are left as they are. If setup turned auto "
              f"memory off, it stays off; set {AUTO_MEMORY_KEY} to true there to turn it "
              "back on.")
    return 0


__all__ = ["AUTO_MEMORY_DISABLE_LINE", "AUTO_MEMORY_ENABLE_LINE", "AUTO_MEMORY_ENV",
           "AUTO_MEMORY_KEY", "INGEST_LINE", "NoClaudeCode", "QUESTION", "RETENTION_LINE",
           "SETUP_LINE",
           "STATUS_LINE", "TIMER_LINE", "TURNED_OFF", "TURNS_CODEX_CLIENT", "UNSET_IMPORT_LINE",
           "Unreadable", "auto_memory", "auto_memory_line", "auto_memory_on", "first_ingest",
           "imported_lines", "off_by_variable", "own_lines", "retention_lines", "roots", "set_auto_memory",
           "settle", "setup",
           "teardown", "timer_lines", "write_auto_memory"]
