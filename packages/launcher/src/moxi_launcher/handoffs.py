"""Handoffs: the key a handoff is filed under, the folder it goes in, its file name, and
which handoffs are still waiting for their seat.

A handoff is a short file a session writes for the next session of its seat. The launcher
points a seat to its waiting handoff at the seat's start, resume or `/clear` (`listen_handoff`),
and gives a handoff to a launch as its first turn.

**The key.** For a launch, from its row: the comms identity without its `@scope`; else the
seat's name; else the project key. For a session the launcher did not start: the comms name
in its environment, without any `@scope`. No key, no pointer. The project a session's
folder belongs to is not a key: working in a project's folder doesn't make a session that
project's seat.

**The folder.** With notes installed, notes' `handoffs/` folder for the session's folder,
the launch's `notes_dir` passed as notes' override; where notes gives that folder no notes
directory (or can't be read), the session has no handoff folder (`NoNotesDir`). Only
without notes is it the launcher's own `handoffs` folder in its data directory. A key named
from outside its sessions (`handoffs --key`) is read in the folder of its newest launch,
else in the caller's directory's folder.

**The file name.** `<YYYY-MM-DD>-<key>.md`, then `-2`, `-3` before `.md` when the day's name
is taken. Files sort by their date, then that count. Read without a key (`others`), a name's
trailing `-<n>` (n of 2 or more) is the count only when the same date holds the name
without it; otherwise it is part of the key.

The rule is ambiguous for a key that itself ends in `-<n>`: `2026-10-29-lead-2.md` is both
seat `lead`'s second handoff of that day and seat `lead-2`'s first. A seat reads names
for its own key (`parse`), so seats `lead` and `lead-2` each take that file as their own
waiting handoff, and `lead`'s other-seat lines leave it out even on a date with no
`2026-10-29-lead.md`. Only a read without a key uses the same-date test above.

Where a seat has to have written the file (`listen_handoff.describe`), `is_own` settles
whether it counts for the seat that asks. It counts for `lead` unless `lead-2` is known as a
seat, by a launch or a picked handoff in the launch log: a seat can number its handoffs with
no plain one beside them. It counts for `lead-2` unless the folder holds
`2026-10-29-lead.md`. So with that name there and `lead-2` known, it counts for neither;
with no such name and `lead-2` unknown, it counts for both.

**Other seats' handoffs.** A seat's start also lists the handoffs other keys have waiting
in its folder (`others`), newest first, at most `OTHERS_SHOWN` lines, then how many more.
Listing one picks nothing: it waits for its own seat.

**A handoff waits until it is picked.** Showing it picks nothing: the pointer comes back at
every start of the seat. It counts as picked when the launcher gave it to a launch (unless
that launch ended `failed`), or when it was taken (`take`, `moxi launcher handoff take`). A
`shown` pick an older launcher recorded at a seat's start counts too. A handoff waits while
it is newer than the newest handoff of its key a pick names.

**Taking a handoff.** `take` records a `taken` pick for a handoff and its key. The key is
the one passed, else the caller's (`current`); with neither it refuses (`TakeRefused`). With
no file it takes the key's waiting handoff, and refuses when none waits. A file named
without a key must be in the caller's handoff folder and be named for the caller's key; a
file named with a key must be named for that key, wherever it is. A refusal writes nothing.

**The line about the session.** A handoff may hold one line that says what the session was
about, `About this session: <a sentence>` (`about_session`), which the skill asks for under
the title. It counts in any case, after heading, list, quote or bold marks, and the marks
that close it are no part of the text. The first such line outside a fenced code block
counts: what a fence holds is an example, or quoted from another handoff.
`listen_handoff.describe` hands it to sessions for the session that wrote the file.
"""

from __future__ import annotations

import hashlib
import logging
import os
import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import TYPE_CHECKING

from moxi import exit as exits
from moxi import files, modules, times
from moxi.paths import Layout

if TYPE_CHECKING:
    from .store import LaunchRow

log = logging.getLogger("moxi.launcher.handoffs")

MODULE = "launcher"
#: The launcher's own handoff folder, under its data directory (the `handoffs` store).
HANDOFFS_DIR = "handoffs"
def comms_name_env() -> str | None:
    """Comms' identity stamp, when the optional comms module is available."""
    if not modules.available("comms"):
        return None
    found = modules.load("comms", interface=2)
    return found.api.NAME_ENV if found.ok and found.api is not None else None
#: What a key may be: it is part of a file name.
_KEY = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")
_DATE = r"(\d{4}-\d{2}-\d{2})"
#: A key and the count after it.
_COUNTED = re.compile(r"(.+)-([2-9]|[1-9]\d+)")
#: How much of a handoff is read for its line about the session, in bytes.
ABOUT_READ_BYTES = 64 * 1024
#: A line about the session: the marks before it, the bold marks closed before its colon,
#: and its text.
_ABOUT = re.compile(r"[ \t]*(?P<marks>(?:(?:[#>+*_-]|\d+[.)])[ \t]*)*)about this session"
                    r"(?P<closed>[*_]*)[ \t]*:(?P<text>.*)", re.IGNORECASE | re.DOTALL)
#: A line that opens a fenced code block, as Markdown reads one: the list marks before the
#: fence, the fence and what follows it.
_FENCE = re.compile(r"(?P<item> {0,3}(?:(?:[-+*]|\d{1,9}[.)]) {1,4})+)?(?: {0,3})"
                    r"(?P<fence>`{3,}|~{3,})(?P<rest>.*)", re.DOTALL)
#: How many other seats' handoffs a start lists before it counts the rest.
OTHERS_SHOWN = 5


class NoKey(Exception):
    """The session has no key, so it has no handoff folder of its own."""

    exit_code = exits.REFUSED


class TakeRefused(Exception):
    """`take` can't pick the handoff asked for; nothing was written."""

    exit_code = exits.REFUSED

    def __init__(self, code: str, problem: str, hint: str | None = None):
        self.code = code
        self.problem = problem
        self.hint = hint
        super().__init__(problem if hint is None else f"{problem}; {hint}")


class NoNotesDir(Exception):
    """Notes is installed and gives the session's folder no notes directory, so the
    session has no handoff folder: the launcher's own is used only without notes. `reason`
    is why notes couldn't be read, None where it answered that it has none."""

    code = "no-notes-dir"
    exit_code = exits.REFUSED

    def __init__(self, cwd: str | Path, reason: str | None = None):
        self.cwd = str(cwd)
        self.reason = reason
        self.problem = (f"this launch has no notes directory (no notes_dir and none for "
                        f"{cwd}), so it has no handoffs/ to read from")
        if reason:
            self.problem += f": {reason}"
        self.hint = "launch it with notes_dir set, or in a folder notes keeps notes for"
        super().__init__(f"{self.problem}; {self.hint}")


@dataclass(frozen=True)
class Handoff:
    """One handoff file of a key."""

    path: Path
    date: str
    count: int

    @property
    def order(self) -> tuple[str, int]:
        return (self.date, self.count)


# -- the key -----------------------------------------------------------------------------


def check_key(key: str | None, *, warn: bool = True) -> str | None:
    """`key` when it can be part of a file name, else None (and one log line, where `warn`
    is true)."""
    if not key:
        return None
    if _KEY.fullmatch(key):
        return key
    if not warn:
        return None
    log.warning("handoff key %r can't be part of a file name; no handoff is kept for it",
                key)
    return None


def key_of_row(row, *, warn: bool = True) -> str | None:
    """A launch's key: its identity without the `@scope`, else its seat's name, else its
    project key. A key that can't be part of a file name is None, logged where `warn` is
    true (`check_key`)."""
    own = _own_name(row)
    return check_key(row.project_key if own is None else own, warn=warn)


def own_key_of_row(row) -> str | None:
    """A launch's key when it is its own, from its identity or its seat's name; None for a
    launch with neither, whose key is its project's and so every such launch's there."""
    own = _own_name(row)
    return None if own is None else check_key(own)


def _own_name(row) -> str | None:
    if row.identity:
        return row.identity.split("@", 1)[0]
    if row.preset_kind == "seat" and row.preset_name:
        return row.preset_name
    return None


def key_of_env(env: Mapping[str, str]) -> str | None:
    """The key of a session the launcher did not start: its comms name without any
    `@scope`."""
    name = env.get(comms_name_env() or "")
    return check_key(name.split("@", 1)[0]) if name else None


# -- the folder --------------------------------------------------------------------------


def own_handoffs_dir(env: Mapping[str, str] | None = None, *, create: bool = True) -> Path:
    """The launcher's own handoff folder, used when notes is not installed."""
    handoffs_dir = Layout(MODULE).data_dir(env) / HANDOFFS_DIR
    if create:
        files.private_dir(handoffs_dir)
    return handoffs_dir


def handoff_dir(cwd: str | Path, *, notes_dir: str | None = None,
           env: Mapping[str, str] | None = None, create: bool = True,
           create_own: bool | None = None, warn: bool = True) -> Path:
    """The handoff folder for a session working in `cwd`.

    With notes installed, notes' `handoffs/` folder for `cwd`, `notes_dir` (a launch's
    `notes_dir` value) passed as its override; raises `NoNotesDir` when notes gives none
    or can't be read. Without notes, the launcher's own. `create` is passed to notes, and
    makes the launcher's own folder unless `create_own` says otherwise. `warn` logs why
    notes can't be read; a caller that says it itself passes False.
    """
    if modules.available("notes"):
        return _notes_handoff_dir(cwd, notes_dir, create=create, warn=warn)
    return own_handoffs_dir(env, create=create if create_own is None else create_own)


def handoff_dir_of_row(row, *, env: Mapping[str, str] | None = None,
                  create: bool = True, warn: bool = True) -> Path:
    """A launch's handoff folder, for its cwd and its `notes_dir` value. Raises
    `NoNotesDir`, and logs where `warn` is true, as `handoff_dir` does."""
    notes_dir = row.values.get("notes_dir")
    return handoff_dir(row.cwd, notes_dir=notes_dir or None, env=env, create=create,
                       warn=warn)


@dataclass(frozen=True)
class KeyFolder:
    """The handoff folder `handoff_dir_of_key` read for a key, and the launch it came from:
    None when the key has no launch and the folder is the caller's directory's."""

    handoff_dir: Path
    launch: LaunchRow | None


def handoff_dir_of_key(key: str, *, cwd: str | Path | None = None,
                  env: Mapping[str, str] | None = None, create: bool = False,
                  timeout_s: float = 5.0) -> KeyFolder:
    """`key`'s own handoff folder: the one of its newest launch (`handoff_dir_of_row`), so a
    seat that works in another project is read where it files. A key with no launch, or
    no launch log at all, gets the folder of `cwd` (this directory by default). Raises
    `NoNotesDir` as `handoff_dir` does. `timeout_s` bounds the wait for the launch log."""
    launch = newest_launch(key, env=env, timeout_s=timeout_s)
    if launch is not None:
        return KeyFolder(handoff_dir_of_row(launch, env=env, create=create), launch)
    where = cwd if cwd is not None else Path.cwd()
    return KeyFolder(handoff_dir(where, env=env, create=create), None)


def newest_launch(key: str, *, env: Mapping[str, str] | None = None,
                  timeout_s: float = 5.0) -> LaunchRow | None:
    """The newest launch whose key (`key_of_row`) is `key`, or None, also when the launch
    log was never made or is held past `timeout_s`. Raises `moxi.store.StoreTooNew` when
    a newer launcher wrote it."""
    from moxi import store as core_store

    from . import store

    try:
        conn = store.connect(env=env, create=False, timeout=timeout_s)
    except core_store.StoreTooNew:
        raise
    except core_store.StoreError:
        return None
    try:
        return _newest_launch(conn, key)
    finally:
        conn.close()


def _newest_launch(conn, key: str) -> LaunchRow | None:
    from . import store

    # Every row that can have the key, newest first; `key_of_row` decides, since a
    # row's identity outranks its seat's name and its project key.
    cursor = conn.execute(
        "SELECT " + ", ".join(store.COLUMNS) + " FROM launches WHERE identity = ? OR "
        "substr(identity, 1, ?) = ? OR preset_name = ? OR project_key = ? "
        "ORDER BY created_at DESC, rowid DESC",
        (key, len(key) + 1, key + "@", key, key))
    names = [column[0] for column in cursor.description]
    for values in cursor:
        row = store.LaunchRow(**dict(zip(names, values)))
        if key_of_row(row) == key:
            return row
    return None


def notes_home(cwd: str | Path, *, notes_dir: str | None = None) -> Path | None:
    """The notes directory notes gives a session in `cwd`, or None: notes not installed,
    not readable, or giving that folder none. Makes nothing."""
    if not modules.available("notes"):
        return None
    try:
        return _notes_handoff_dir(cwd, notes_dir, create=False).parent
    except NoNotesDir:
        return None


def _notes_handoff_dir(cwd, notes_dir, *, create: bool, warn: bool = True) -> Path:
    found = modules.load("notes", interface=1)
    handoffs_dir = getattr(found.api, "handoffs_dir", None) if found.api else None
    if found.state != modules.PRESENT or handoffs_dir is None:
        reason = found.reason or "notes has no handoffs_dir"
        if warn:
            log.warning("notes is installed but its handoff folder can't be read (%s)", reason)
        raise NoNotesDir(cwd, f"notes can't be read ({reason})")
    try:
        got = handoffs_dir(str(cwd), create=create, override=notes_dir)
    except Exception as exc:  # noqa: BLE001 - a broken link costs the folder, not the caller
        if warn:
            log.warning("notes' handoff folder for %s failed: %s: %s", cwd,
                        type(exc).__name__, exc)
        raise NoNotesDir(cwd, f"{type(exc).__name__}: {exc}") from None
    if got is None:
        raise NoNotesDir(cwd)
    return Path(got)


# -- the files ---------------------------------------------------------------------------


def file_name(key: str, date: str, count: int = 1) -> str:
    """The file name of the `count`th handoff of `key` on `date` (`YYYY-MM-DD`)."""
    return f"{date}-{key}.md" if count <= 1 else f"{date}-{key}-{count}.md"


def write_pointer_handoff(handoff_dir: str | Path, key: str, session_id: str, *,
                          began_at: str, stopped_at: str, sessions_installed: bool,
                          at: str | None = None,
                          refuse_env: Mapping[str, str] | None = None) -> Path:
    """Write the pointer handoff for a session that stopped taking input.

    The file is named as the seat's handoffs are, using the first free count for the
    day.  It names the newest handoff written before the session began, when there is
    one, and the sessions read command when sessions is installed and the session that
    reads it may run it: `refuse_env` carries the refuse stamp of the launch it is
    written for, and a stamp refusing the command (`parent_refuse.refused`) leaves the
    line out.  A new file is claimed rather than replacing an existing handoff.
    """
    from . import first, parent_refuse, store

    handoff_dir = Path(handoff_dir)
    written_at = at or store.now()
    resolved = os.path.realpath(os.path.abspath(handoff_dir))
    digest = hashlib.sha256(os.fsencode(resolved)).hexdigest()
    lock_path = Layout(MODULE).state_dir() / "handoff-locks" / f"{digest}.lock"
    with files.lock(lock_path):
        earlier = _newest_before(handoff_dir, key, began_at)
        lines = [
            "# Launcher handoff",
            "",
            (f"The launcher wrote this handoff because session {session_id} stopped "
             f"taking input at {times.moment(stopped_at)}. It left no handoff after it "
             f"began at {times.moment(began_at)}."),
        ]
        if earlier is not None:
            lines += ["", f"The seat's newest earlier handoff is {earlier.path}."]
        read_refused = bool(refuse_env) and parent_refuse.refused(
            refuse_env, first.SESSIONS_READ_COMMAND) is not None
        if sessions_installed and not read_refused:
            lines += ["", f"To see how the session ended, run `moxi sessions read "
                           f"{session_id}`."]
        text = "\n".join(lines) + "\n"

        count = 1
        while True:
            path = handoff_dir / file_name(key, times.day(written_at), count)
            if path.exists():
                count += 1
                continue
            files.atomic_write(path, text, mode=0o600)
            return path


def _newest_before(handoff_dir: str | Path, key: str, at: str) -> Handoff | None:
    """The newest handoff of ``key`` last written before ``at``."""
    from . import store

    cutoff = store.parse_time(at).timestamp()
    found = [handoff for handoff in handoffs(handoff_dir, key)
             if _mtime(handoff.path) / 1_000_000_000 < cutoff]
    return max(found, key=lambda handoff: (_mtime(handoff.path), handoff.order),
               default=None)


def parse(path: str | Path, key: str) -> Handoff | None:
    """The handoff `path` names when its file name is one of `key`'s, else None. A
    trailing `-<n>` is read as `key`'s count whether or not the date holds the name
    without it, so `<date>-<key>-<n>.md` is `key`'s even when a seat named `<key>-<n>`
    wrote it (the module's note on the file name)."""
    match = re.fullmatch(_DATE + "-" + re.escape(key) + r"(?:-([2-9]|[1-9]\d+))?\.md",
                         Path(path).name)
    if match is None:
        return None
    return Handoff(Path(path), match.group(1), int(match.group(2) or 1))


def handoffs(where: str | Path, key: str) -> list[Handoff]:
    """The handoff files of `key` in folder `where`, newest first."""
    try:
        named = [Path(where, name) for name in os.listdir(where) if key in name]
    except OSError:
        return []
    found = [h for p in named if (h := parse(p, key)) is not None and p.is_file()]
    return sorted(found, key=lambda h: h.order, reverse=True)


def about_session(path: str | Path) -> str:
    """The text of the handoff's line about its session (module doc), as it stands after
    the colon; "" when the first `ABOUT_READ_BYTES` hold no such line outside a fenced code
    block; a block never closed runs to the end. A line that goes on past those bytes is
    left out whole. Raises `OSError` for a file that can't be read."""
    with open(path, "rb") as fh:
        data = fh.read(ABOUT_READ_BYTES + 1)
    if len(data) > ABOUT_READ_BYTES:
        ends = (data.rfind(end, 0, ABOUT_READ_BYTES) for end in (b"\n", b"\r"))
        data = data[:max(ends) + 1]
    text = data.decode("utf-8-sig", errors="replace")
    open_fence, column = "", 0
    for line in text.replace("\r", "\n").split("\n"):
        # Markdown reads a tab as the spaces to the next multiple of four.
        spaced = line.expandtabs(4)
        if open_fence:
            words, indent = spaced.strip(" "), len(spaced) - len(spaced.lstrip(" "))
            # A block opened in a list item ends with the item: at the first words that
            # start left of the item's own.
            if not words or indent >= column:
                # Only a bare fence of the same mark, at least as long, closes a block.
                if (words.startswith(open_fence) and not words.strip(open_fence[0])
                        and indent <= column + 3):
                    open_fence = ""
                continue
            open_fence = ""
        fenced = _FENCE.fullmatch(spaced)
        if fenced and not (fenced["fence"][0] == "`" and "`" in fenced["rest"]):
            open_fence, column = fenced["fence"], len(fenced["item"] or "")
            continue
        match = _ABOUT.fullmatch(line)
        if match is not None:
            return _unmarked(match)
    return ""


def _unmarked(match: re.Match[str]) -> str:
    """The text of an `_ABOUT` match without the marks that close the line's heading and
    its bold."""
    marks, text = match["marks"], match["text"]
    if "#" in marks:
        open_text = text.rstrip().rstrip("#")
        if not open_text or open_text[-1] in " \t":
            text = open_text
    bold = marks[len(marks.rstrip("*_")):][::-1]
    if not bold or match["closed"]:
        return text
    if text.startswith(bold):
        return text[len(bold):]
    return text.rstrip().removesuffix(bold)


def is_own(conn, found: Handoff, key: str) -> bool:
    """Whether `found`, a file named for `key`, counts as written by the seat `key`.

    Only a name that ends in a count can be two seats'. `<date>-lead-2.md` counts for
    `lead` as long as the launch log `conn` (None: never made) knows no seat `lead-2`, and
    for `lead-2` as long as its folder has no `<date>-lead.md`."""
    whole = key if found.count == 1 else f"{key}-{found.count}"
    counted = _COUNTED.fullmatch(whole)
    if counted is None:
        return True
    plain = counted.group(1)
    if key == plain:
        return not _is_known_seat(conn, whole)
    return not (found.path.parent / file_name(plain, found.date)).is_file()


def _is_known_seat(conn, key: str) -> bool:
    """Whether the launch log `conn` (None: never made) holds a launch of `key` or a
    handoff picked under it."""
    from . import store

    return conn is not None and (_newest_launch(conn, key) is not None
                                 or bool(store.picked(conn, key)))


def is_picked(conn, found: Handoff, key: str) -> bool:
    """Whether a pick of `key` in the launch log `conn` (None: never made) names the very
    file of `found`, in whatever spelling of its folder."""
    from . import store

    if conn is None:
        return False
    return any(os.path.normcase(Path(p).name) == os.path.normcase(found.path.name)
               and _same_dir(Path(p).parent, found.path.parent)
               for p in store.picked(conn, key))


def unpicked(where: str | Path, key: str, picked: Iterable[str]) -> list[Handoff]:
    """The handoffs of `key` in `where` newer than the newest one a pick names, newest
    first. `picked` is the paths `store.picked(conn, key)` returns."""
    named = [h.order for p in picked if (h := parse(p, key)) is not None]
    newest = max(named) if named else None
    return [h for h in handoffs(where, key) if newest is None or h.order > newest]


def waiting(conn, where: str | Path, key: str, *,
            given: Iterable[str] = ()) -> Handoff | None:
    """The newest handoff of `key` still waiting for its seat, or None. `conn` is the
    launch log, or None when it was never made (nothing was picked). `given` names more
    handoff paths that count as picked: the one given to a launch whose row isn't written
    yet."""
    from . import store

    picked = store.picked(conn, key) if conn is not None else []
    left = unpicked(where, key, [*picked, *given])
    return left[0] if left else None


def seat_written(key: str, *, cwd: str | Path | None = None,
                 env: Mapping[str, str] | None = None,
                 timeout_s: float = 1.0) -> dict[str, str] | None:
    """The newest handoff file of the seat `key`, picked or not, in its own handoff folder
    (`handoff_dir_of_key`, `cwd` for a key with no launch), as `{"path", "written_at"}`:
    the newest by its name's date and count (`parse`), `written_at` the file's last write
    as the store stamps times. None for a key that can't be one, a seat with no handoff
    folder, and a folder with no handoff of the key. Reads only: it marks nothing picked
    and creates no folder. Raises `moxi.store.StoreTooNew` as `newest_launch` does."""
    if check_key(key) is None:
        return None
    try:
        where = handoff_dir_of_key(key, cwd=cwd, env=env, timeout_s=timeout_s).handoff_dir
    except NoNotesDir:
        return None
    for found in handoffs(where, key):
        written_at_ns = written_ns(found)
        if written_at_ns:
            from . import store

            moment = datetime.fromtimestamp(written_at_ns / 1_000_000_000, timezone.utc)
            return {"path": str(found.path), "written_at": store.stamp(moment)}
    return None


def pointer(handoff: Handoff) -> str:
    """The line a seat's start shows for its waiting handoff."""
    return (f"Handoff waiting: {handoff.path} ({handoff.date}). Read it before other work, "
            f"then run: {take_command(handoff.path)}")


def take_command(path: str | Path) -> str:
    """The command that takes the handoff at `path`, the path quoted where it needs it."""
    from .cli import command_line

    return command_line(["moxi", "launcher", "handoff", "take", os.fspath(path)])


def keyed(where: str | Path) -> list[tuple[str, Handoff]]:
    """Every handoff file in folder `where` with the key its name gives: the date, then
    the key, then an optional `-<n>` count that is a count only when the same date also
    holds the name without it. Names that give no usable key are left out."""
    try:
        paths = [p for p in Path(where).iterdir() if p.is_file()]
    except OSError:
        return []
    names = {p.name for p in paths}
    out: list[tuple[str, Handoff]] = []
    for path in paths:
        match = re.fullmatch(_DATE + r"-(.+)\.md", path.name)
        if match is None:
            continue
        date, rest = match.group(1), match.group(2)
        key, count = rest, 1
        counted = _COUNTED.fullmatch(rest)
        if counted is not None and f"{date}-{counted.group(1)}.md" in names:
            key, count = counted.group(1), int(counted.group(2))
        if _KEY.fullmatch(key):
            out.append((key, Handoff(path, date, count)))
    return out


def others(conn, where: str | Path, key: str | None) -> list[tuple[str, Handoff]]:
    """Each other key's newest handoff still waiting in folder `where`, as `(key,
    handoff)`, newest first (by date, then when the file was last written). `key` is the
    asking seat's, left out with every file its own names read as; None leaves out
    nothing. `conn` is the launch log, or None when it was never made."""
    from . import store

    grouped: dict[str, list[Handoff]] = {}
    for other, found in keyed(where):
        if other == key or (key is not None and parse(found.path, key) is not None):
            continue
        grouped.setdefault(other, []).append(found)
    out: list[tuple[str, Handoff]] = []
    for other, found in grouped.items():
        picked = store.picked(conn, other) if conn is not None else []
        named = [h.order for p in picked if (h := parse(p, other)) is not None]
        newest = max(named) if named else None
        left = [h for h in found if newest is None or h.order > newest]
        if left:
            out.append((other, max(left, key=lambda h: h.order)))
    return sorted(out, key=lambda item: (item[1].date, _mtime(item[1].path), item[0]),
                  reverse=True)


def other_lines(found: list[tuple[str, Handoff]], shown: int | None = None) -> list[str]:
    """The lines a seat's start shows for other keys' waiting handoffs: at most `shown`
    (`OTHERS_SHOWN`), then one line counting the rest."""
    shown = OTHERS_SHOWN if shown is None else shown
    lines = [f"Another seat's handoff: {h.path} ({other}, {h.date})"
             for other, h in found[:shown]]
    if len(found) > shown:
        lines.append(f"\u2026 and {len(found) - shown} more")
    return lines


def written_ns(found: Handoff) -> int:
    """When the handoff's file was last written, in nanoseconds since the epoch; 0 for a
    file that is gone."""
    return _mtime(found.path)


def _mtime(path: Path) -> int:
    try:
        return path.stat().st_mtime_ns
    except OSError:
        return 0


# -- the current session -----------------------------------------------------------------


@dataclass(frozen=True)
class Current:
    """The current session's key and handoff folder."""

    key: str
    handoff_dir: Path
    request_id: str | None


def current(env: Mapping[str, str] | None = None, *, cwd: str | Path | None = None,
            create: bool = True) -> Current:
    """The key and handoff folder of the session whose environment is `env` (this
    process's by default), for `moxi launcher handoff dir`.

    A session the launcher started is read through its launch stamp; any other through
    its comms name, in `cwd` (this directory by default). Raises `NoKey` when the session
    has no key, and `NoNotesDir` as `handoff_dir` does.
    """
    from . import listeners, store

    env = os.environ if env is None else env
    request_id = env.get(listeners.REQUEST_ENV)
    if request_id:
        conn = listeners.open_store()
        row = None
        if conn is not None:
            try:
                row = store.get(conn, request_id)
            finally:
                conn.close()
        if row is not None:
            key = key_of_row(row)
            if key is None:
                raise NoKey(f"launch {request_id} has no identity, seat or project key, "
                            "so it has no handoff folder")
            return Current(key, handoff_dir_of_row(row, create=create), request_id)
    key = key_of_env(env)
    if key is None:
        raise NoKey("this session has no comms name and no launch of the launcher's, so "
                    "it has no handoff folder")
    return Current(key, handoff_dir(cwd if cwd is not None else Path.cwd(), create=create), None)


def start_dir() -> str | None:
    """The folder the session this process runs in started in, where turns knows it:
    the `cwd` of the live endpoint above this process. None without turns, without such
    an endpoint, or when it can't be asked. A by-hand session's start lines read the
    handoff folder of that folder, and so does `take`, so a later `cd` doesn't move it."""
    from .first import turns_api

    turns = turns_api(quiet=True)
    if turns is None:
        return None
    try:
        session = turns.find(pid=os.getpid())
    except Exception:  # noqa: BLE001 - an unread start folder falls back to this one
        return None
    if session is None:
        return None
    try:
        found = session.info.get("cwd")
    finally:
        session.close()
    return found if isinstance(found, str) and found else None


# -- taking a handoff --------------------------------------------------------------------


@dataclass(frozen=True)
class Taken:
    """The handoff `take` picked, the key it was taken under and the folder read."""

    key: str
    path: Path
    handoff_dir: Path
    request_id: str | None


def take(file: str | Path | None = None, *, key: str | None = None,
         env: Mapping[str, str] | None = None, cwd: str | Path | None = None) -> Taken:
    """Record a `taken` pick for the handoff `file`, or with no file for the waiting
    handoff of the key, and return what was taken.

    `key` names the key; without it the key and folder are the caller's (`current`, with
    `env` this process's by default and `cwd` the session's start folder where turns
    knows it, else this directory). `env` is read for the
    session's launch stamp and comms name only; the launch log and the folders are this
    process's. Raises `TakeRefused`,
    writing nothing, when there is no key, when `file` is not a file, is named for
    another key, or (with no `key` passed) lies outside the caller's handoff folder, and
    when no file is named and nothing waits. Raises `NoNotesDir` as `handoff_dir` does.
    """
    from . import listeners, store

    env = os.environ if env is None else env
    request_id = env.get(listeners.REQUEST_ENV) or None
    if key is not None:
        checked = check_key(key)
        if checked is None:
            raise TakeRefused("bad-key", f"{key!r} can't be a handoff key",
                              "a key is letters, digits, '.', '_' and '-'")
        key = checked
        where = handoff_dir_of_key(key, cwd=cwd).handoff_dir
        named = True
    else:
        try:
            here = current(env, cwd=cwd if cwd is not None else start_dir(),
                           create=False)
        except NoKey:
            raise TakeRefused("no-seat", "this session has no seat",
                              "pass --key") from None
        key, where, named = here.key, here.handoff_dir, False
    if file is not None:
        path = Path(file).expanduser().absolute()
        if not path.is_file():
            raise TakeRefused("no-handoff", f"{path} is not a file")
        if parse(path, key) is None:
            raise TakeRefused("another-key", f"{path.name} is not a handoff of {key}",
                              None if named else "pass --key with the key it names")
        if not named and not _same_dir(path.parent, where):
            raise TakeRefused("another-folder",
                              f"{path} is not in {key}'s handoff folder {where}",
                              "pass --key with the key it names")
    conn = store.connect()
    try:
        if file is None:
            found = waiting(conn, where, key)
            if found is None:
                raise TakeRefused("nothing-waiting",
                                  f"no handoff of {key} is waiting in {where}",
                                  f"moxi launcher handoffs --key {key} lists them")
            path = found.path
        store.add_pick(conn, str(path), key, "taken", request_id=request_id)
    finally:
        conn.close()
    return Taken(key, path, where, request_id)


def _same_dir(one: Path, other: Path) -> bool:
    try:
        return one.resolve() == Path(other).resolve()
    except OSError:
        return False


#: The first line of the hand-off the queue writes for a run its waiter ended past its
#: stop, and the line that sets apart text the run wrote with no state line.
STUB_STATE = "state: left"
STUB_KEPT = "The run wrote this in its hand-off file, with no state line:"


def _names_state(text: str) -> bool:
    """Whether `text`'s first line names a hand-off state, as the queue reads it
    (`tick.handoff_result`)."""
    first = text.lstrip("\ufeff").split("\n", 1)[0].strip()
    word, colon, rest = first.partition(":")
    return bool(colon) and word.strip() == "state" and \
        rest.strip().partition(":")[0].strip() in ("done", "left", "blocked")


def _stub_target(conn, row: LaunchRow) -> tuple[Path | None, str | None]:
    """A run's own hand-off file (`handoff_to` on its row, else its job's run file,
    `tick.handoff_path`) and the folder it ran in (its job run's `cwd`, else its row's)."""
    from . import queue_store, tick

    named = (row.values or {}).get("handoff_to")
    path = Path(named) if isinstance(named, str) and named else None
    work_dir = None
    job = queue_store.of_request(conn, row.request_id) if conn is not None else None
    if job is not None and job.request_id == row.request_id and job.runs:
        run = job.runs[-1]
        work_dir = run.get("cwd") if isinstance(run.get("cwd"), str) else None
        path = path or tick.handoff_path(job, run)
    return path, work_dir or row.cwd


def write_stop_stub(conn, row: LaunchRow, stop_end: Mapping[str, object]
                    ) -> tuple[bool, str | None]:
    """Write the hand-off of a run the queue ended past its stop for making no hand-in
    progress, when the run's own file is missing or its first line names no state: first
    `state: left`, then that the queue ended the run and that the run wrote no hand-off,
    the folder's HEAD, and whether its tree was clean (with the count of uncommitted
    paths); text the file held with no state line follows, under a line that says the
    run wrote it. A file whose first line names a state is never touched. Returns
    (written, why not), why being None when nothing had to be written."""
    from . import tick

    path, work_dir = _stub_target(conn, row)
    if path is None:
        return False, "the run names no hand-off file"
    try:
        held = path.read_text(encoding="utf-8-sig")
    except FileNotFoundError:
        held = None
    except (OSError, UnicodeDecodeError) as exc:
        return False, f"its hand-off file can't be read: {exc}"
    if held is not None and _names_state(held):
        return False, None
    idle_s = stop_end.get("idle_s")
    grace = stop_end.get("grace_minutes")
    idle_words = (f" for {round(float(idle_s) / 60)} minutes"
                  if isinstance(idle_s, (int, float)) and not isinstance(idle_s, bool)
                  else "")
    grace_words = f" (its grace, {grace} minutes)" if isinstance(grace, int) else ""
    lines = [STUB_STATE,
             f"The queue ended this run after its queue stop because it made no hand-in "
             f"progress{idle_words}{grace_words}. The run wrote no hand-off of its own.",
             f"Folder: {work_dir}"]
    found = tick.where(work_dir) if work_dir else tick.Where()
    if found.record():
        lines.append(f"HEAD: {found.head} on {found.branch}")
        left = tick.uncommitted(work_dir)
        if left is None:
            lines.append("Tree: unread (git could not list it)")
        elif left[0] == 0:
            lines.append("Tree: clean")
        else:
            lines.append(f"Tree: not clean, {left[0]} uncommitted paths")
    elif not work_dir:
        lines.append("HEAD: unread (the run names no folder)")
    else:
        lines.append(f"HEAD: unread ({found.why()})")
    text = "\n".join(lines) + "\n"
    if held is not None and held.strip():
        kept = held if held.endswith("\n") else held + "\n"
        text += f"\n{STUB_KEPT}\n\n{kept}"
    try:
        files.private_dir(path.parent)
        files.atomic_write(path, text)
    except OSError as exc:
        return False, f"{type(exc).__name__}: {exc}"
    return True, None


__all__ = [
    "ABOUT_READ_BYTES",
    "Current",
    "HANDOFFS_DIR",
    "Handoff",
    "KeyFolder",
    "NoKey",
    "NoNotesDir",
    "OTHERS_SHOWN",
    "STUB_KEPT",
    "STUB_STATE",
    "TakeRefused",
    "Taken",
    "about_session",
    "check_key",
    "comms_name_env",
    "current",
    "file_name",
    "handoff_dir",
    "handoff_dir_of_key",
    "handoff_dir_of_row",
    "handoffs",
    "is_own",
    "is_picked",
    "key_of_env",
    "key_of_row",
    "keyed",
    "newest_launch",
    "notes_home",
    "other_lines",
    "others",
    "own_handoffs_dir",
    "own_key_of_row",
    "parse",
    "pointer",
    "seat_written",
    "take",
    "take_command",
    "unpicked",
    "waiting",
    "write_pointer_handoff",
    "write_stop_stub",
    "written_ns",
]
