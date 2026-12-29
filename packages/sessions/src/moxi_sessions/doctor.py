"""sessions' doctor checks, `rows()`, which the announcement's `DOCTOR` names: one row per
harness root, then `cowork`, Claude Desktop's local Cowork roots, then `archives`,
whether each archive folder answers, then the older sessions index and walk,
then `retention`, each harness's transcript
retention as set, `shell tails`, the bounded kept output, `uploads`, the upload store,
then `guard`, then `cut list`, then `cloud`, whether a timed pull of a cloud session would
work.

* `ok`: the root is readable. For Codex the imports file beside the sessions root is
  readable too, or absent (an absent one means the user never imported). For OpenCode the
  database opens read only and holds every column sessions reads.
* `warn`, with the reason: the root, or the Codex imports file, exists but cannot be read
  or parsed; a root a config key names is missing; the config file cannot be read.
  For Codex also, after any of those: the newest rollout was written by a Codex version
  later than those sessions' mapping was checked against (`codex.CHECKED_VERSIONS`) and
  holds line kinds or line-1 keys the mapping doesn't know. The detail names the version
  and those names (at most five of each, never a line's content), and that cache reads
  such sessions as unknown; the fix is to update Moxi. A version on the list, an older
  one, or a later one whose lines are all known gives no such warning. The look is
  bounded: the five newest rollouts by name, those of the newest one's version among them,
  the first 256 KiB of each, so a kind that first turns up late in a long rollout is not
  seen.
* `off`: the harness's root is absent and no config key names it, so the harness is not
  used here.

The `cowork` row names each Claude Desktop Cowork root when `cowork.enabled` is true:

* `off`: `cowork.enabled` is false.
* `ok`: each existing Cowork root is readable and its sessions (from transcripts and from
  audit logs) were counted with no unreadable parts.
* `warn`: `cowork.enabled` is on and no Desktop folder is found (naming the folders looked
  in and `cowork.desktop_dirs`), a Cowork root cannot be listed, an audit log names no
  session in its head (or another part is unreadable), or the config file cannot be read.

The `archives` row names each archive folder sessions' config gives (`claude.archives`,
`codex.archives`), tested together within one `archives.answer_wait_s`:

* `off`: none is configured.
* `ok`: each answers.
* `warn`: one or more doesn't, each named with why; or the config file cannot be read.

The `older sessions index` and `older sessions walk` rows read the local index.
They are off before the first walk or when there are no archive folders to walk.
The index row warns if the index cannot be read or needs rebuilding. The walk row
gives each folder's progress, last completed walk and file count when available.
It warns if a walk fails, stops making progress or leaves unreadable parts.

The `retention` row (`retention.retention()`) is `ok` with each harness's setting in its
detail, one for each config folder of a harness with several accounts, each naming its
folder, and `warn` when any answer warns: a settings file can't be read, a configured
account's folder doesn't exist or can't be read, Codex's compression switch is on, or a
setting holds a value that isn't one. It never changes a setting.

The `shell tails` row is `off` before an ended Claude Code shell tail has been kept, and
otherwise reports the bytes in the current and older generations of `shell-tails.jsonl`.

The `uploads` row is the upload store's (`moxi_sessions.uploads`):

* `off`: nothing was ever uploaded and every format loads.
* `ok`: the stored sessions per harness, and the last upload's time and counts.
* `warn`: a format's entry point won't load (named), a stored file can't be opened, the
  record disagrees with the store (the next upload writes it again from the store), or a
  page's upload run is stale (`moxi_sessions.uploadruns`: the sessions page's next upload
  removes it).

The `guard` row is the transcript-read guard's (`moxi_sessions.readguard`):

* `off`: neither `guard.transcript_read` nor turns' `guards.run` turns it on.
* `ok`: it is on, turns is installed to enforce it and turns offers the shell interface;
  the detail names what turned it on and the roots it keeps agents out of.
* `warn`: it is on and turns is absent, so nothing enforces it; turns is installed but
  offers no shell interface, so shell commands aren't judged until turns is updated; or
  turns' guard loader reports a problem with it; or the switch or the roots can't be read.
  The guard lets every call through on a fault, so a fault shows here, not as a refusal.

The `cut list` row is the cut list sessions' config names (`cut_list`,
`moxi_sessions.cutlist`):

* `off`: `cut_list` names none.
* `ok`: every entry checks out, its file (or its archive copy) still holding the bytes
  it was cut at.
* `warn`: one or more entries no longer check out, counted as changed or gone, or are
  read from an archive folder that doesn't answer; or the file can't be read or isn't a
  cut list; or the config file can't be read.

Entries are checked as reads through the list check them (`source.check_cut`): every
archive folder they need is tested for an answer first, and nothing in one that doesn't
answer is opened.

The `cloud` row checks what a timed pull of a cloud session (`moxi_sessions.cloudpull`)
will use, never the doctor's own shell: the environment the `cloud` timer's unit starts
with (`timer_env`) with the pull's rule applied (`cloudpull.pull_env`), so the `claude` on
the `PATH` the terminal record holds and the record's `CLAUDE_CONFIG_DIR`:

* `fail`: Moxi stopped pulls because one couldn't be shown to have used no model
  (`moxi_sessions.cloudstop`), whether `cloud.enabled` is on or not. The detail is the
  stop's own words and the fix the command that ends it.
* `off`: `cloud.enabled` is false.
* `warn`, with each reason: there is no terminal record, or it can't be read; no `claude`
  or no `git` is on the `PATH` the record holds; `claude auth status --json`, run with that `claude`
  and environment within `AUTH_WAIT_S`, doesn't say it is signed in with claude.ai (only
  its `loggedIn` and `authMethod` are read), or doesn't answer; the core reports the
  `cloud` timer not written; the newest pull answered `failed`; a session is `failing`;
  Claude Code won't copy a session into the empty repository a pull runs in; a session is
  set aside after refusals that name no reason sessions knows;
  the list's `leftover` names a pull's copy that is still there; or the config file
  cannot be read.
* `ok`: none of these; the detail names the `claude` a pull runs, the sessions' counts by
  state, the newest pull's time and answer, the sessions with gaps, and the ones set
  aside because the cloud no longer has them.

No check changes anything.
"""

from __future__ import annotations

import itertools
import os
import re
import sqlite3
import time
from collections.abc import Iterator
from pathlib import Path

from moxi import store, times
from moxi.config import ConfigError
from moxi.doctor import Row
from moxi.paths import Layout

from . import archived
from .shape import ANTIGRAVITY, CHAT, CLAUDE, CODEX, COPILOT, GROK, HARNESSES, MUSE, OPENCODE, PI

from .source import ROOT_KEYS, root_origin

MODULE = "sessions"

#: Each row's name and what it calls the root.
NAMES = {CHAT: ("chat", "chat upload store"),
         CLAUDE: ("claude", "Claude Code projects root"),
         CODEX: ("codex", "Codex sessions root"),
         OPENCODE: ("opencode", "OpenCode database"),
         MUSE: ("muse", "Muse Code sessions root"),
         GROK: ("grok", "Grok Build sessions root"),
         ANTIGRAVITY: ("antigravity", "Antigravity sessions root"),
         PI: ("pi", "Pi sessions root"),
         COPILOT: ("copilot", "Copilot CLI sessions root")}


def _why(exc: OSError) -> str:
    return exc.strerror or str(exc)


def _absent(harness: str, path: Path, *, configured: bool) -> Row | None:
    """The row for a root that does not exist, or None when it exists."""
    name, what = NAMES[harness]
    try:
        os.stat(path)
        return None
    except FileNotFoundError:
        pass
    except OSError as exc:
        return Row(MODULE, name, "warn", f"the {what} {path} cannot be read: {_why(exc)}")
    if harness == CHAT:
        return Row(MODULE, name, "off", f"no {what} at {path}")
    if configured:
        return Row(MODULE, name, "warn",
                   f"{ROOT_KEYS[harness]} names {path}, which does not exist")
    return Row(MODULE, name, "off", f"no {what} at {path}, and no config key names one")


def _dir_row(harness: str, path: Path, detail: str) -> Row:
    name, what = NAMES[harness]
    if not path.is_dir():
        return Row(MODULE, name, "warn", f"the {what} {path} is not a directory")
    try:
        with os.scandir(path):
            pass
    except OSError as exc:
        return Row(MODULE, name, "warn", f"the {what} {path} cannot be listed: {_why(exc)}")
    return Row(MODULE, name, "ok", f"{path} is readable (from {detail})")


def _codex(path: Path, detail: str) -> Row:
    from . import codex

    row = _dir_row(CODEX, path, detail)
    if row.state != "ok":
        return row
    imports = codex.read_imports(codex.imports_path(path))
    newer = codex._newer_unknowns(path)
    if imports.reason is not None and imports.reason != codex.IMPORTS_NOT_FOUND:
        row = Row(MODULE, "codex", "warn", f"{imports.reason} ({imports.path})")
    else:
        said = ("its imports file is absent: nothing was imported" if imports.ids is None
                else f"its imports file lists {len(imports.ids)} threads")
        row = row._replace(detail=f"{row.detail}; {said}")
    if newer is None:
        return row
    return Row(MODULE, "codex", "warn", f"{row.detail}; {_newer_notice(newer)}",
               "update Moxi to its newest release, which may know what this Codex "
               "version writes")


#: A name from a rollout is shown as it is only when it is short plain text.
_PLAIN_NAME = re.compile(r"^[A-Za-z0-9_/.-]{1,64}$")
_UNUSUAL = "one with an unusual name"
_NAMES_SHOWN = 5


def _plain(name: str) -> str:
    return name if _PLAIN_NAME.match(name) else _UNUSUAL


def _listed(names: tuple[str, ...]) -> str:
    shown = [_plain(name) for name in names[:_NAMES_SHOWN]]
    if len(names) > _NAMES_SHOWN:
        shown.append(f"and {len(names) - _NAMES_SHOWN} more")
    return ", ".join(shown)


def _newer_notice(newer) -> str:
    """The words for what a Codex version off the checked list writes that sessions
    doesn't know: names only, never a line's content."""
    version = newer.version
    writer = (f"Codex {version}" if _PLAIN_NAME.match(version)
              else "a Codex version with an unusual name")
    parts = []
    if newer.kinds:
        parts.append(f"line kinds {_listed(newer.kinds)}")
    if newer.keys:
        parts.append(f"line-1 keys {_listed(newer.keys)}")
    return (f"the newest rollout was written by {writer}, which sessions was not checked "
            f"against, and holds what sessions doesn't know ({'; '.join(parts)}): cache "
            "reads such sessions as unknown, so keep-warm and recycle on expiry don't act "
            "on them")


def _opencode(path: Path, detail: str) -> Row:
    from .errors import Unreadable
    from .opencode import TABLES, Snapshot

    try:
        with Snapshot(path) as snap:
            snap.require(*TABLES)
    except Unreadable as exc:
        return Row(MODULE, "opencode", "warn", exc.reason)
    return Row(MODULE, "opencode", "ok",
               f"{path} opens read only and holds every column sessions reads "
               f"(from {detail})")


def check(harness: str) -> Row:
    """The row for one harness's root."""
    try:
        name, what = NAMES[harness]
    except KeyError:
        raise ValueError(f"{harness!r} is not a harness sessions reads") from None
    try:
        origin = root_origin(harness)
    except ConfigError as exc:
        return Row(MODULE, name, "warn",
                   f"the {what} cannot be named: the config file cannot be read ({exc})",
                   "moxi config sessions")
    row = _absent(harness, origin.path, configured=origin.configured)
    if row is not None:
        return row
    if harness == CLAUDE:
        return _dir_row(CLAUDE, origin.path, origin.detail)
    if harness == CODEX:
        return _codex(origin.path, origin.detail)
    if harness == OPENCODE:
        return _opencode(origin.path, origin.detail)
    return _dir_row(harness, origin.path, origin.detail)


def cowork_row(env=None) -> Row:
    """Claude Desktop's Cowork roots: `off` while `cowork.enabled` is false, `ok` with
    each Desktop folder found and its transcript/audit counts, `warn` when none is found,
    a root can't be listed, an audit log names no session, or the config can't be read."""
    from . import cowork
    from .settings import current

    try:
        settings = current()
        enabled = bool(settings["cowork.enabled"])
        if not enabled:
            return Row(MODULE, "cowork", "off",
                       "Claude Desktop Cowork pickup is off; turn it on with: "
                       "moxi config set sessions cowork.enabled true")
        candidates = cowork.cowork_candidate_dirs(env)
        found = cowork.cowork_dirs(env)
    except ConfigError as exc:
        return Row(MODULE, "cowork", "warn",
                   f"the Cowork roots cannot be named: the config file cannot be read ({exc})",
                   "moxi config sessions")
    if not found:
        looked = ", ".join(str(p) for p in candidates) if candidates else "none"
        return Row(MODULE, "cowork", "warn",
                   f"cowork.enabled is on, but no Desktop Cowork folder was found "
                   f"(looked in: {looked}); set cowork.desktop_dirs if Desktop lives elsewhere",
                   "moxi config set sessions cowork.desktop_dirs '[\"/path/to/Claude\"]'")
    summaries = [cowork.summarize_root(root_dir) for root_dir in found]
    detail = "; ".join(summary.describe() for summary in summaries)
    if any(not summary.ok or summary.unreadable > 0 for summary in summaries):
        return Row(MODULE, "cowork", "warn", detail)
    return Row(MODULE, "cowork", "ok", detail)


#: The fix the `archives` row's warning names.
ARCHIVES_FIX = "make it answer, or take it off claude.archives/codex.archives"


def archives_row() -> Row:
    """The archive folders: `off` with none configured, `ok` when each answers, `warn`
    naming each that doesn't."""
    from .archives import ARCHIVE_KEYS, archive_answers, archive_dirs

    try:
        named = [(harness, archive_dir) for harness, key in ARCHIVE_KEYS.items() if key is not None
                 for archive_dir in archive_dirs(harness)]
        said = archive_answers([archive_dir for _, archive_dir in named]) if named else {}
    except ConfigError as exc:
        return Row(MODULE, "archives", "warn",
                   f"the archive folders cannot be named: the config file cannot be read "
                   f"({exc})", "moxi config sessions")
    if not named:
        return Row(MODULE, "archives", "off",
                   "no archive folder is configured (claude.archives, codex.archives)")
    bad = [f"{harness} {archive_dir} doesn't answer: {said[archive_dir].reason}"
           for harness, archive_dir in named if not said[archive_dir].ok]
    if bad:
        return Row(MODULE, "archives", "warn", "; ".join(bad), ARCHIVES_FIX)
    return Row(MODULE, "archives", "ok", "each archive folder answers: " + ", ".join(
        f"{harness} {archive_dir}" for harness, archive_dir in named))


def _older_sessions_rows() -> tuple[Row, Row]:
    index_name = "older sessions index"
    walk_name = "older sessions walk"
    try:
        keys = archived.configured_archives()
    except ConfigError as exc:
        return (Row(MODULE, index_name, "warn", str(exc)),
                Row(MODULE, walk_name, "warn", "cannot tell which archive folders to walk"))
    if not keys:
        detail = "no archive folders to walk"
        return Row(MODULE, index_name, "off", detail), Row(MODULE, walk_name, "off", detail)

    db_path = archived.path()
    try:
        db_path.stat()
        walks = archived.read_archives(keys, require_current=True)
    except FileNotFoundError:
        walks = tuple(archived.ArchiveState(key) for key in keys)
        index = Row(MODULE, index_name, "off", "the first walk creates the index")
    except (OSError, sqlite3.Error, store.StoreError) as exc:
        return (Row(MODULE, index_name, "warn", f"{db_path}: {exc}"),
                Row(MODULE, walk_name, "warn", "walk status is unavailable"))
    else:
        index = Row(MODULE, index_name, "ok", f"{db_path} is readable")
    return index, _older_sessions_walk_row(walks, time.time())


def _older_sessions_walk_row(walks: tuple[archived.ArchiveState, ...], now: float) -> Row:
    details = []
    warned = False
    walked = False
    for walk in walks:
        state, reason = walk.status(now)
        if walk.walk_id is None and walk.finished_at is None and state == "reading":
            details.append(f"{walk.key.harness} {walk.key.root} is waiting for its first walk")
            continue
        walked = True
        detail = f"{walk.key.harness} {walk.key.root} is {state} ({walk.read_count} files seen)"
        if reason:
            detail += f". {reason}"
        if walk.finished_at is not None:
            detail += f". Last completed walk {times.moment(walk.finished_at)}"
        if walk.unreadable_count:
            detail += f". Unreadable files or folders: {walk.unreadable_count}"
        warned |= state == "offline" or walk.unreadable_count > 0
        details.append(detail)
    state = "warn" if warned else "ok" if walked else "off"
    return Row(MODULE, "older sessions walk", state, " | ".join(details))


def retention_row() -> Row:
    """Each harness's transcript retention as set, one answer per config folder sessions
    reads, in one row that warns when any answer does."""
    from .retention import retention

    said = retention()
    detail = "; ".join(item.brief for item in said)
    if any(item.warn for item in said):
        return Row(MODULE, "retention", "warn", detail)
    return Row(MODULE, "retention", "ok", detail)


#: The fix the `guard` row's warning names when turns is absent.
GUARD_FIX = "moxi install sessions --with turns"


def guard_row(env=None) -> Row:
    """The transcript-read guard: `off`, `ok` when on and turns enforces it, `warn` when
    on and nothing does, when turns offers no shell interface, while the configured cut
    list can't be loaded, or on a fault."""
    import moxi.modules

    from .readguard import (GUARD_ID, SHELL_INTERFACE, SWITCH, _cut_fault, archive_roots,
                            guard_cowork_roots, transcript_roots)
    from .settings import current

    try:
        switched = bool(current()[SWITCH])
    except ConfigError as exc:
        return Row(MODULE, "guard", "warn",
                   f"the transcript-read guard's switch {SWITCH} cannot be read: {exc}",
                   "moxi config sessions")
    turns = moxi.modules.available("turns")
    found, problem = _in_turns(GUARD_ID, env) if turns else (None, None)
    by = [f"sessions' {SWITCH}"] if switched else []
    if found is not None and "list" in found.by:
        by.append("turns' guards.run")
    if not by:
        return Row(MODULE, "guard", "off",
                   "the transcript-read guard is off; turn it on with: moxi config set "
                   f"sessions {SWITCH} true")
    on = " and ".join(by)
    if not turns:
        return Row(MODULE, "guard", "warn",
                   f"the transcript-read guard is on ({on}) but turns is not installed, "
                   "so nothing enforces it", GUARD_FIX)
    if problem is not None:
        return Row(MODULE, "guard", "warn",
                   f"the transcript-read guard is on ({on}) but turns' guard loader "
                   f"reports: {problem}")
    if SHELL_INTERFACE not in moxi.modules.load("turns").interfaces:
        return Row(MODULE, "guard", "warn",
                   f"the transcript-read guard is on ({on}) but turns offers no shell "
                   "interface, so shell commands aren't judged until turns is updated",
                   "moxi install turns")
    try:
        roots = sorted({r for _, r in transcript_roots(env)})
        roots += [croot for _, croot in guard_cowork_roots(env) if croot not in roots]
        roots += [archive_dir for _, archive_dir in archive_roots() if archive_dir not in roots]
        fault = _cut_fault()
    except ConfigError as exc:
        return Row(MODULE, "guard", "warn",
                   f"the transcript-read guard is on ({on}) but its roots cannot be named: "
                   f"{exc}; it lets every call through", "moxi config sessions")
    if fault is not None:
        return Row(MODULE, "guard", "warn",
                   f"the transcript-read guard is on ({on}) but sessions' cut list "
                   f"{fault[0]} (cut_list) can't be loaded ({fault[1]}), so it refuses every "
                   "call that names a path until it can", "moxi config sessions")
    return Row(MODULE, "guard", "ok",
               f"the transcript-read guard is on ({on}); turns refuses agents' reads under "
               + ", ".join(roots))


def _in_turns(guard_id: str, env) -> tuple[object | None, str | None]:
    """The guard as turns' guard loader reports it: `(On or None, problem or None)`.

    turns' public names offer no read of which guards are on, so this imports turns' guard
    loader, `moxi_turns.guards`, and reads `load(env=)`. A loader that can't be read is the
    problem."""
    import importlib

    try:
        loaded = importlib.import_module("moxi_turns.guards").load(env=env)
    except Exception as exc:  # noqa: BLE001 - a loader that can't be read is the problem
        return None, f"{type(exc).__name__}: {exc}"
    problems = [p.reason for p in loaded.problems
                if p.id in (guard_id, guard_id.partition(".")[0])]
    return loaded.get(guard_id), ("; ".join(problems) if problems else None)


# --- the `cloud` row ------------------------------------------------------------------

#: How long `claude auth status --json` gets to answer.
AUTH_WAIT_S = 20.0
#: The sign-in a pull needs, as `claude auth status --json` names it in `authMethod`.
CLAUDE_AI = "claude.ai"
#: The `cloud` row's fix for a `claude` that isn't signed in with claude.ai.
SIGN_IN_FIX = ("sign in to Claude Code with your claude.ai account: run claude in your own "
               "terminal and type /login")
#: The names a unit has from the account and the system rather than from a shell, taken
#: from this process: on Linux and macOS, and on Windows.
POSIX_ACCOUNT_ENV = ("USER", "LOGNAME", "SHELL", "LANG", "TMPDIR")
WINDOWS_SYSTEM_ENV = ("SYSTEMROOT", "SYSTEMDRIVE", "WINDIR", "COMSPEC", "OS",
                      "PROCESSOR_ARCHITECTURE", "NUMBER_OF_PROCESSORS", "USERNAME",
                      "USERDOMAIN", "COMPUTERNAME", "PROGRAMDATA", "PROGRAMFILES",
                      "PROGRAMFILES(X86)", "PROGRAMW6432", "COMMONPROGRAMFILES",
                      "ALLUSERSPROFILE", "PUBLIC", "APPDATA", "LOCALAPPDATA")
#: The `cloud` timer's name in the announcement's `TIMERS`.
CLOUD_TIMER = "cloud"
#: The unit states in which the core has written no `cloud` timer (`moxi.units.status`).
_UNWRITTEN = ("missing", "nobackend", "off")


def _saved_env() -> dict[str, str]:
    """The user's saved variables on Windows (`HKCU\\Environment`), which a scheduled task
    starts with; empty when they can't be read."""
    try:
        import winreg
    except ImportError:
        return {}
    found: dict[str, str] = {}
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment") as key:
            index = 0
            while True:
                try:
                    name, value, kind = winreg.EnumValue(key, index)
                except OSError:
                    break
                index += 1
                if isinstance(value, str):
                    if kind == winreg.REG_EXPAND_SZ:
                        value = winreg.ExpandEnvironmentStrings(value)
                    found[name] = value
    except OSError:
        return {}
    return found


def timer_env(env=None, *, is_windows: bool = os.name == "nt",
              saved=None) -> dict[str, str]:
    """The environment the `cloud` timer's unit starts with, as far as it can be told
    without starting one: the account's and system's own names from `env` (None: this
    process's), `POSIX_ACCOUNT_ENV` or `WINDOWS_SYSTEM_ENV`; on Windows then the user's
    saved variables (`saved`, None: read now), which a scheduled task gets; then the
    variables the core writes sessions' units with (`moxi.units.unit_env`, `MOXI_HOME`
    for a tagged home) and the log file (`MOXI_LOG_FILE`) where the supervisor gives one.
    A pull removes every `MOXI_*` name and takes the terminal record's names over these
    (`cloudpull.pull_env`)."""
    from moxi import units
    from moxi.log import LOG_FILE_ENV

    source = os.environ if env is None else env
    wanted = WINDOWS_SYSTEM_ENV if is_windows else POSIX_ACCOUNT_ENV
    norm = str.upper if is_windows else (lambda name: name)
    out = {name: value for name, value in source.items() if norm(name) in wanted}
    if is_windows:
        out.update(_saved_env() if saved is None else saved)
    out.update(units.unit_env(MODULE, source))
    if units.backend() in ("launchd", "schtasks"):
        out[LOG_FILE_ENV] = str(Layout(MODULE).state_dir(source) / "logs"
                                / f"{CLOUD_TIMER}.log")
    return out


def _read_terminal():
    """The core's terminal record, or the reason there is none to use."""
    from moxi import terminal

    try:
        held = terminal.read()
    except LookupError as exc:
        return None, f"there is no terminal record: {exc}"
    if isinstance(held, terminal.Record):
        return held, None
    if isinstance(held, terminal.Unreadable):
        return None, f"the terminal record at {held.path} can't be read ({held.error})"
    if isinstance(held, terminal.NewerFormat):
        return None, (f"the terminal record at {held.path} is in a newer format than this "
                      "moxi reads")
    return None, "there is no terminal record"


def _signed_in(claude: str, env) -> tuple[str | None, str | None]:
    """What `claude auth status --json` says, run with `claude` and `env`: (None, the
    method) when it is signed in with claude.ai, else (the reason, a fix)."""
    import json
    import subprocess

    from moxi import proc

    argv = [claude, "auth", "status", "--json"]
    try:
        done = proc.run(argv, timeout_s=AUTH_WAIT_S, env=env, end_tree=True)
    except subprocess.TimeoutExpired:
        return (f"{claude} auth status --json didn't answer within {AUTH_WAIT_S:g} s, so "
                "whether it is signed in with claude.ai isn't known"), None
    except OSError as exc:
        return f"{claude} can't be run: {_why(exc)}", None
    out = done.stdout.decode("utf-8", "replace") if isinstance(done.stdout, bytes) \
        else (done.stdout or "")
    try:
        said = json.loads(out)
    except ValueError:
        said = None
    if not isinstance(said, dict):
        return (f"{claude} auth status --json gave no answer sessions can read, so whether "
                "it is signed in with claude.ai isn't known"), None
    if said.get("loggedIn") is not True:
        return (f"{claude} isn't signed in; a pull needs a claude.ai sign-in"), SIGN_IN_FIX
    method = said.get("authMethod")
    if method != CLAUDE_AI:
        return (f"{claude} is signed in with {method or 'an unnamed method'}, not "
                "claude.ai; a pull needs a claude.ai sign-in (Claude Code refuses a "
                "teleport with \"Cloud sessions need a claude.ai sign-in\")"), SIGN_IN_FIX
    return None, None


def _timer_unwritten() -> tuple[str, str | None] | None:
    """Why the core reports the `cloud` timer not written, with its fix, or None when it
    is written."""
    from moxi import units

    try:
        states = units.status(MODULE)
    except Exception as exc:  # noqa: BLE001 - a status that can't be read is the answer
        return f"the cloud timer's state can't be read: {exc}", None
    state = next((s for s in states if s.name == CLOUD_TIMER and s.kind == "timer"), None)
    if state is not None and state.state not in _UNWRITTEN:
        return None
    why = f" ({state.detail})" if state is not None and state.detail else ""
    fix = "moxi install sessions" if state is None or state.state == "missing" else None
    return f"the cloud timer isn't written, so nothing pulls on a schedule{why}", fix


def _pulls_said(doc: dict, config_dir: str | None
                ) -> tuple[list[tuple[str, str | None]], list[str]]:
    """The list's problems as (line, fix) pairs, and its `ok` words. `config_dir` is the
    folder the pulls are signed in with, None when that isn't known."""
    from moxi import times

    from . import cloud

    entries = sorted(doc["sessions"][cloud.HARNESS].values(), key=lambda e: e["key"])
    problems: list[tuple[str, str | None]] = []
    pulled = [(cloud.stamp_seconds(e.get("last_pull_at")), e) for e in entries]
    pulled = [(at, e) for at, e in pulled if at is not None]
    newest = max(pulled, key=lambda item: item[0]) if pulled else None
    if newest is not None and newest[1].get("last_answer") == cloud.FAILED:
        at, entry = newest
        line = entry.get("last_answer_line")
        problems.append((f"the newest pull, of {entry['key']} at {times.near(at)}, answered "
                         f"failed" + (f": {line}" if line else ""),
                         "moxi sessions cloud list"))
    not_found = list(itertools.takewhile(
        lambda e: e.get("last_answer") == cloud.NOT_FOUND,
        (e for _, e in sorted(pulled, key=lambda item: item[0], reverse=True))))
    if len(not_found) > 1:
        # One session gone is that session's; several in a row look like an account that
        # never had them.
        where = f"the config folder {config_dir}" if config_dir else "Claude Code"
        problems.append((
            f"the newest pulls, of {', '.join(e['key'] for e in not_found)}, all answered "
            f"that the cloud has no such session: {where} may be signed in to another "
            "account than theirs",
            "claude auth status with that config folder names the account; sign in to the "
            "one that has them, then moxi sessions cloud add SESSION for each set aside"))
    failing = [e["key"] for e in entries if e.get("state") == cloud.FAILING]
    if failing:
        problems.append((f"failing, after {cloud.IN_A_ROW} failed pulls in a row: "
                         + ", ".join(failing), "moxi sessions cloud list"))
    try_again = ("moxi sessions cloud pull SESSION to try one again, or moxi sessions "
                 "cloud remove SESSION")
    unwanted = [e["key"] for e in entries if e.get("last_answer") == cloud.NO_CHECKOUT]
    if unwanted:
        problems.append(("Claude Code won't copy these into the empty repository Moxi "
                         "copies in, and Moxi never copies in a checkout of yours: "
                         + ", ".join(unwanted), try_again))
    aside = [e for e in entries if e.get("state") == cloud.UNPULLABLE]
    refused = [e for e in aside if e.get("last_answer") == cloud.REFUSED]
    if refused:
        problems.append((f"set aside after {cloud.REFUSED_IN_A_ROW} refusals in a row: "
                         + ", ".join(f"{e['key']} ({e.get('last_answer_line')})"
                                     for e in refused), try_again))
    leftover = doc.get("leftover")
    if isinstance(leftover, str) and leftover and os.path.exists(leftover):
        problems.append((f"a pull's copy is still at {leftover}",
                         f"claude purge {cloud.pull_dir()} -y, or remove the file"))
    if not entries:
        return problems, ["no cloud session is recorded yet"]
    counts = [f"{sum(e.get('state') == state for e in entries)} {state}"
              for state in cloud.STATES if any(e.get("state") == state for e in entries)]
    said = [f"{len(entries)} cloud sessions: " + ", ".join(counts)]
    if newest is None:
        said.append("none pulled yet")
    else:
        said.append(f"newest pull {times.near(newest[0])} ({newest[1].get('last_answer')})")
    gaps = [f"{e['key']} ({len(e['gaps'])})" for e in entries if e.get("gaps")]
    if gaps:
        said.append("gaps in " + ", ".join(gaps))
    gone = [e["key"] for e in aside
            if e.get("last_answer") in (cloud.NOT_FOUND, cloud.NO_HISTORY)]
    if gone:
        said.append("set aside, since the cloud has no history of them: " + ", ".join(gone))
    return problems, said


def cloud_row(env=None, *, saved=None) -> Row:
    """Whether a timed pull of a cloud session would work: `fail` with the stop's words
    while pulls are stopped, `off` while `cloud.enabled` is
    false, `warn` naming each problem, else `ok` with the sessions' counts (module
    docstring). `env` stands for this process's environment and `saved` for the user's
    saved variables on Windows (`timer_env`)."""
    from moxi import paths, terminal

    from . import cloud, cloudpull, cloudstop
    from .settings import current

    stop = cloudstop.stopped()
    if stop is not None:
        return Row(MODULE, "cloud", "fail", cloudstop.words(stop), cloudstop.ENABLE_COMMAND)
    try:
        enabled = bool(current()["cloud.enabled"])
    except ConfigError as exc:
        return Row(MODULE, "cloud", "warn",
                   f"cloud pulls can't be checked: the config file cannot be read ({exc})",
                   "moxi config sessions")
    if not enabled:
        return Row(MODULE, "cloud", "off",
                   "cloud pulls are off; turn them on with: moxi config set sessions "
                   "cloud.enabled true")
    problems: list[tuple[str, str | None]] = []
    claude = config_dir = None
    record, no_record = _read_terminal()
    if record is None:
        problems.append((f"{no_record}, so a timed pull may not find claude or its config "
                         "folder", f"type {terminal.RECORD_COMMAND} in your own terminal"))
    else:
        pull_env = cloudpull.pull_env(timer_env(env, saved=saved), record=record)
        if paths.which("git", pull_env) is None:
            problems.append((f"{cloudpull.NO_GIT}, so every timed pull fails",
                             f"install git, or type {terminal.RECORD_COMMAND} in the "
                             "terminal that runs git"))
        found = paths.which("claude", pull_env)
        if found is None:
            problems.append((f"{cloudpull.NO_CLAUDE}, so every timed pull fails",
                             "install Claude Code, or type "
                             f"{terminal.RECORD_COMMAND} in the terminal that runs claude"))
        else:
            not_in, fix = _signed_in(found, pull_env)
            if not_in is not None:
                problems.append((not_in, fix))
            else:
                config_dir = str(paths.claude_home(pull_env))
                claude = (f"pulls run {found} with the config folder {config_dir}, signed "
                          "in with claude.ai")
    unwritten = _timer_unwritten()
    if unwritten is not None:
        problems.append(unwritten)
    listed, said = _pulls_said(cloud.read_list(), config_dir)
    problems += listed
    if problems:
        fixes = list(dict.fromkeys(fix for _, fix in problems if fix))
        return Row(MODULE, "cloud", "warn", "; ".join(line for line, _ in problems),
                   "; ".join(fixes) or None)
    return Row(MODULE, "cloud", "ok", "; ".join([claude, *said]) if claude else "; ".join(said))


def rows() -> Iterator[Row]:
    """One row per harness root, in the order Claude Code, Codex, OpenCode, then
    `cowork`, `archives`, the older sessions index and walk, `retention`, `shell tails`,
    `uploads`, `guard`, `cut list` and `cloud`."""
    for harness in HARNESSES:
        yield check(harness)
    yield cowork_row()
    yield archives_row()
    yield from _older_sessions_rows()
    yield retention_row()
    yield shell_tails_row()
    yield uploads_row()
    yield guard_row()
    yield cut_list_row()
    yield cloud_row()


def cut_list_row() -> Row:
    """The configured cut list: `off` with none named, `ok` when every entry checks
    out, `warn` counting the entries that don't, or when it can't be read."""
    from .cutlist import CHANGED, GONE, BadCutList, load
    from .settings import cut_list
    from .source import OFFLINE, check_cut

    try:
        path = cut_list()
    except ConfigError as exc:
        return Row(MODULE, "cut list", "warn",
                   f"the cut list cannot be named: the config file cannot be read ({exc})",
                   "moxi config sessions")
    if path is None:
        return Row(MODULE, "cut list", "off", "no cut list is configured (cut_list)")
    try:
        listed = load(path)
    except OSError as exc:
        return Row(MODULE, "cut list", "warn",
                   f"cut_list names {path}, which cannot be read: {_why(exc)}")
    except BadCutList as exc:
        return Row(MODULE, "cut list", "warn",
                   f"cut_list names {path}, which is not a cut list: {exc}")
    try:
        said = list(check_cut(listed.entries).values())
    except ConfigError as exc:
        return Row(MODULE, "cut list", "warn",
                   f"the cut list's entries cannot be checked: the config file cannot be "
                   f"read ({exc})", "moxi config sessions")
    changed = sum(1 for check in said if check.kind == CHANGED)
    gone = sum(1 for check in said if check.kind == GONE)
    offline = [check.reason for check in said if check.kind == OFFLINE]
    total = len(said)
    faults = []
    if changed or gone:
        faults.append(f"{changed + gone:,} of the {total:,} files in {path} no longer check "
                      f"out ({changed:,} changed, {gone:,} gone since the cut)")
    if offline:
        faults.append(f"{len(offline):,} of the {total:,} files in {path} can't be checked "
                      f"or read: {offline[0]}")
    if faults:
        return Row(MODULE, "cut list", "warn", "; ".join(faults))
    return Row(MODULE, "cut list", "ok", f"each of the {total:,} files in {path} checks out")


def shell_tails_row() -> Row:
    """The size of the bounded kept-tail log and its older generation."""
    from .shells import STORE_NAME

    path = Layout(MODULE).state_dir() / STORE_NAME
    sizes = []
    for item in (path, path.with_name(path.name + ".1")):
        try:
            sizes.append(os.stat(item).st_size)
        except FileNotFoundError:
            sizes.append(0)
        except OSError as exc:
            return Row(MODULE, "shell tails", "warn",
                       f"{item} cannot be read: {_why(exc)}")
    total = sum(sizes)
    if not total:
        return Row(MODULE, "shell tails", "off", "no ended shell tail has been kept")
    generations = " and its older generation" if sizes[1] else ""
    return Row(MODULE, "shell tails", "ok",
               f"{total:,} bytes in {STORE_NAME}{generations}")


def uploads_row() -> Row:
    """The upload store: what it holds per harness and the last upload, or what is
    wrong with it."""
    from . import uploadruns, uploads
    from .formats import installed

    try:
        broken = installed().broken
        held = uploads.store_sessions()
        record = uploads.read_record()
        unreadable = uploads.unreadable_files()
        disagree = uploads.disagreements()
        stale = uploadruns.stale_runs()
    except OSError as exc:
        return Row(MODULE, "uploads", "warn", f"the upload store can't be read: {_why(exc)}")
    problems = [f"format {name} {why}" for name, why in broken]
    if unreadable:
        problems.append(f"{len(unreadable)} stored file(s) can't be opened: "
                        + ", ".join(unreadable[:3]))
    if disagree:
        problems.append("the record disagrees with the store (the next upload writes it "
                        "again): " + "; ".join(disagree[:3]))
    if stale:
        problems.append(f"{len(stale)} upload run(s) from the sessions page are stale (the "
                        "page's next upload removes them): " + ", ".join(stale[:3]))
    if problems:
        return Row(MODULE, "uploads", "warn", "; ".join(problems))
    if not held and not record["uploads"]:
        return Row(MODULE, "uploads", "off", "nothing has been uploaded")
    per: dict[str, int] = {}
    for harness, _session in held:
        per[harness] = per.get(harness, 0) + 1
    parts = [", ".join(f"{count} {harness}" for harness, count in sorted(per.items()))
             or "no stored session"]
    last = next((e for e in reversed(record["uploads"]) if e.get("counts") is not None),
                None)
    if last is not None:
        from moxi import times

        counts = last.get("counts") or {}
        parts.append(f"last upload {times.moment(last.get('at') or 0)}: "
                     + ", ".join(f"{key} {value}" for key, value in counts.items()))
    return Row(MODULE, "uploads", "ok", "; ".join(parts))


__all__ = ["rows", "check", "cowork_row", "archives_row", "retention_row",
           "shell_tails_row", "uploads_row", "guard_row", "cut_list_row", "GUARD_FIX",
           "ARCHIVES_FIX", "MODULE",
           "cloud_row", "timer_env", "AUTH_WAIT_S", "CLAUDE_AI", "SIGN_IN_FIX"]
