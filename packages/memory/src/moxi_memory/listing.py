"""`moxi memory list`'s reading: an agent's past sessions, or a project's, newest first.

`read` answers a `Listing` from memory's session table alone, opened read-only: it opens
no transcript and no index, so its time doesn't grow with the history. Whose sessions it
lists is, in this order:

1. the agent or the project the caller names;
2. the caller's own name, which comms gives (`ask_caller`), with the caller's live session
   left out where comms knows its id;
3. where comms gives no name, the project of the working folder.

A named agent or project asks comms nothing, and leaves no session out.

comms is asked in a daemon thread and waited for `CALLER_WAIT_S` in all, loading it
included. A name that isn't there by then raises `NameLate`, since it is not the same as
no name; a session id that isn't leaves nothing out. comms gives no name to a session that
has none, and also to one whose adapter has lost the daemon or is gone, and doesn't say
which: what a list says of it holds for both.

The rows are `table.agent_sessions`' and `table.project_sessions`': subagents, scratch and
fork launches and sessions memory hasn't read an answer of are never in them. `total`
counts them up to `COUNT_CAP`, or one past the limit when that is more.

`lines` gives the rows as text, each own session's with its line where it has one.

**The lines** (`read_descriptions`) are the one line sessions keeps for a session
(`moxi_sessions.api.descriptions`, interface 22), cut and redacted there. The start lists,
`moxi memory list` and the connector's `Recent sessions` section all read them here. A line
that is missing, late or unreadable costs only itself: the answer is `{}`, with an older
sessions, with no pairs or no time, and for any exception. One read runs at a time in a
process: `read_descriptions` asks sessions from a daemon thread of its own, which holds
`_READING` from its start to its end, and gives sessions `READ_HOLD_S` as its time, so that
thread ends only when sessions' read has ended or that time is up. The caller waits its own
`timeout_s` at most; an ask while the lock is held answers `{}` at once and starts nothing.

Standard library only at import.
"""

from __future__ import annotations

import os
import threading
import time
from collections.abc import Mapping
from typing import NamedTuple

from . import table

#: sessions' interface that keeps a line for a session (`descriptions`).
SESSIONS_INTERFACE = 22
#: How many sessions a list shows when the caller names no number.
LIMIT = 20
#: The most the caller's name and live session id are waited for, together. Loading comms
#: takes most of it on a busy machine. An answer that doesn't come costs the command all of
#: it, on top of its own time. Longer than the start lists wait
#: (`listener.IDENTITY_WAIT`), since those share a session's start.
CALLER_WAIT_S = 0.75
#: How far the sessions behind a list are counted. Each counted row is a lookup, so this
#: keeps the count to a few milliseconds whatever the history holds.
COUNT_CAP = 1000
#: The most a list waits for a locked state store.
STORE_WAIT_S = 0.5
#: The most `moxi memory list` waits for the lines of the sessions it shows.
DESCRIPTIONS_WAIT_S = 0.25
#: The time sessions' read of the lines is given, in its own thread: a caller stops waiting
#: much sooner, and no other read starts in this process while this one runs on.
READ_HOLD_S = 30.0
#: The largest number SQLite takes as a limit.
_LIMIT_MAX = 2**63 - 2


class ListRefused(Exception):
    """A list that can't be given: `kind` is a word for `--json`, the message says why."""

    kind = "refused"


class NameLate(ListRefused):
    """comms didn't give the caller's name in time."""

    kind = "name-late"


class NobodyNamed(ListRefused):
    """comms gives the caller no name and its folder is in no project."""

    kind = "nobody-named"


class TableMissing(ListRefused):
    """memory has no session table yet."""

    kind = "missing"


class TableUnreadable(ListRefused):
    """The session table can't be read."""

    kind = "unreadable"


class Caller(NamedTuple):
    """Who is asking, as comms says: the name (None when it gives none), the live session id behind
    it (None when comms gave none in time), whether the name is late, and why comms
    couldn't be asked (empty when it could)."""

    name: str | None = None
    session_id: str | None = None
    late: bool = False
    failed: str = ""


class Listing(NamedTuple):
    """One list: the agent or the project it is of (the other is None), its rows, how
    many sessions there are, whether that count stopped at its cap, and a sentence to say
    first (empty for none)."""

    agent: str | None
    project: str | None
    rows: tuple[table.Listed, ...]
    total: int
    is_total_capped: bool = False
    note: str = ""


# -- who is calling ----------------------------------------------------------------------

class _Ask:
    """The ask of comms, in a daemon thread. `named` is set once the name is known (or
    known to be none), `done` once the session id is too."""

    def __init__(self) -> None:
        self.named = threading.Event()
        self.done = threading.Event()
        self.name: str | None = None
        self.session_id: str | None = None
        self.failed = ""

    def start(self) -> None:
        threading.Thread(target=self._run, name="memory-list-caller", daemon=True).start()

    def _run(self) -> None:
        try:
            self._ask()
        except Exception as exc:  # noqa: BLE001 - a comms that fails is one we can't ask
            if not self.named.is_set():
                self.failed = str(exc) or type(exc).__name__
        finally:
            self.named.set()
            self.done.set()

    def _ask(self) -> None:
        from . import links

        link = links.session_names()
        if link.state == links.FAILING:
            self.failed = link.reason or "comms didn't load"
        if not link.ready:
            return
        name = link.api.caller_identity()
        self.name = name if isinstance(name, str) and name.strip() else None
        self.named.set()
        if self.name is not None:
            session_id = link.api.session_of(self.name, timeout_s=CALLER_WAIT_S)
            self.session_id = session_id if isinstance(session_id, str) else None


def ask_caller(*, timeout_s: float = CALLER_WAIT_S) -> Caller:
    """The calling process's comms name and that name's live session id, waited for
    `timeout_s` together."""
    ends = time.monotonic() + timeout_s
    ask = _Ask()
    ask.start()
    if not ask.named.wait(max(0.0, timeout_s)):
        return Caller(late=True)
    if ask.name is None:
        return Caller(failed=ask.failed)
    ask.done.wait(max(0.0, ends - time.monotonic()))
    return Caller(ask.name, ask.session_id)


# -- the list ----------------------------------------------------------------------------

def read(*, agent: str | None = None, project: str | None = None, limit: int = LIMIT,
         env: Mapping[str, str] | None = None, cwd: str | None = None) -> Listing:
    """The newest `limit` sessions of `agent`, of `project`, or, with neither, of the
    caller (the module's docstring says how it is found). Raises a `ListRefused`."""
    if agent is not None and project is not None:
        raise ValueError("a list is of an agent or of a project, not both")
    leave_out: tuple[tuple[str, str], ...] = ()
    note = ""
    if agent is None and project is None:
        caller = ask_caller()
        if caller.late:
            raise NameLate("your name didn't come in time; try again, or give "
                           "--agent NAME")
        agent = caller.name
        if caller.session_id is not None:
            leave_out = _any_harness(caller.session_id)
        if agent is None:
            project = _project_here(cwd)
            why = (f"comms couldn't give your name ({caller.failed})" if caller.failed
                   else "comms gives no name for this session")
            if project is None:
                raise NobodyNamed(f"{why}, and this folder is in no project; give "
                                  "--agent NAME or --project LABEL")
            note = (f"{why}, so this is project {project} (--agent NAME lists an "
                    "agent's)")
    rows, total, cap = _read_table(agent, project, leave_out, limit, env)
    return Listing(agent, project, tuple(rows), total, total >= cap, note)


def _project_here(cwd: str | None) -> str | None:
    """The label of the project `cwd` (this process's folder for None) is in, or None."""
    from .labels import project_label

    try:
        return project_label(os.getcwd() if cwd is None else cwd)
    except (OSError, ValueError):
        return None


def _any_harness(session_id: str) -> tuple[tuple[str, str], ...]:
    """`session_id` under every harness: comms gives the id alone."""
    from .settings import HARNESSES

    return tuple((harness, session_id) for harness in HARNESSES)


def _read_table(agent: str | None, project: str | None, leave_out, limit: int,
                env: Mapping[str, str] | None) -> tuple[list[table.Listed], int, int]:
    """The rows, how many there are, and the cap that count had."""
    import sqlite3

    from moxi import store

    from . import state

    limit = max(1, min(int(limit), _LIMIT_MAX))
    cap = max(COUNT_CAP, limit + 1)
    path = state.path(env)
    try:
        conn = store.connect_read_only(path, timeout_s=STORE_WAIT_S)
    except store.StoreError:
        raise TableMissing("memory has recorded no sessions yet. `moxi memory ingest` "
                           "reads the past ones, and `moxi memory status` shows how far "
                           "it is.") from None
    except (sqlite3.Error, OSError) as exc:
        raise TableUnreadable(f"memory's session table can't be read ({path}: "
                              f"{exc})") from None
    try:
        if agent is not None:
            rows = table.agent_sessions(conn, agent, None, leave_out=leave_out,
                                        limit=limit, cap=limit)
        else:
            rows = table.project_sessions(conn, project or "", None, leave_out=leave_out,
                                          limit=limit, cap=limit)
        if len(rows) < limit:
            return rows, len(rows), cap
        if agent is not None:
            total = table.count_agent_sessions(conn, agent, leave_out=leave_out, cap=cap)
        else:
            total = table.count_project_sessions(conn, project or "", leave_out=leave_out,
                                                 cap=cap)
        return rows, max(total, len(rows)), cap
    except sqlite3.Error as exc:
        raise TableUnreadable(f"memory's session table can't be read ({path}: "
                              f"{exc})") from None
    finally:
        conn.close()


# -- the lines ---------------------------------------------------------------------------

#: Held by the thread of the one read of the lines that runs in this process.
_READING = threading.Lock()


def read_descriptions(keys, *, timeout_s: float) -> dict[tuple[str, str], str]:
    """The line sessions keeps for each `(harness, session id)` pair of `keys` that has one,
    by pair, waited for `timeout_s` at most; `{}` for no pairs, no time, an older sessions,
    any exception, and while an earlier read of this process still runs (module doc)."""
    pairs = list(dict.fromkeys(keys or ()))
    if not pairs or timeout_s <= 0:
        return {}
    if not _READING.acquire(blocking=False):
        return {}
    answer: list[dict] = []
    done = threading.Event()

    def run() -> None:
        try:
            answer.append(_ask_sessions(pairs))
        except Exception:  # noqa: BLE001 - a line that can't be read costs only itself
            pass
        finally:
            _READING.release()
            done.set()

    try:
        threading.Thread(target=run, name="memory-descriptions", daemon=True).start()
    except RuntimeError:  # no more threads, or the interpreter is ending
        _READING.release()
        return {}
    if not done.wait(timeout_s) or not answer:
        return {}
    return answer[0]


def _ask_sessions(pairs: list[tuple[str, str]]) -> dict[tuple[str, str], str]:
    from moxi import modules

    found = modules.load("sessions", interface=SESSIONS_INTERFACE)
    if found.api is None:
        return {}
    got = found.api.descriptions(pairs, timeout_s=READ_HOLD_S)
    if not isinstance(got, Mapping):
        return {}
    return {key: line for key, line in got.items()
            if key in pairs and isinstance(line, str) and line}


# -- the text ----------------------------------------------------------------------------

def lines(listing: Listing,
          descriptions: Mapping[tuple[str, str], str] | None = None) -> list[str]:
    """`listing` as text: its note, then a line per session (the time of its newest
    record, its harness, its id, in a project's list the agent that ran it, and the
    session's own line where it has one), then how many there are when the list doesn't
    show them all. `descriptions` holds one line of text per (harness, session id), as
    `read_descriptions` gives them, put at the end of that session's line; a session it
    doesn't hold gets nothing there."""
    from .clock import show

    out = [listing.note] if listing.note else []
    if not listing.rows:
        whose = (f"of {listing.agent}" if listing.agent is not None
                 else f"in project {listing.project}")
        return [*out, f"no past sessions {whose}"]
    cells = []
    for row in listing.rows:
        cell = [show(row.newest), row.harness, row.session_id]
        if listing.agent is None:
            cell.append(row.identity or "-")
        cell.append((descriptions or {}).get((row.harness, row.session_id), ""))
        cells.append(cell)
    widths = [max(len(cell[n]) for cell in cells) for n in range(len(cells[0]))]
    out += ["  ".join(text.ljust(width) for text, width in zip(cell, widths)).rstrip()
            for cell in cells]
    if listing.total > len(listing.rows):
        of = f"{listing.total} or more" if listing.is_total_capped else str(listing.total)
        out.append(f"the newest {len(listing.rows)} of {of} (--limit for more)")
    return out


__all__ = [
    # keep-sorted start
    "CALLER_WAIT_S",
    "COUNT_CAP",
    "Caller",
    "DESCRIPTIONS_WAIT_S",
    "LIMIT",
    "ListRefused",
    "Listing",
    "NameLate",
    "NobodyNamed",
    "READ_HOLD_S",
    "SESSIONS_INTERFACE",
    "STORE_WAIT_S",
    "TableMissing",
    "TableUnreadable",
    "ask_caller",
    "lines",
    "read",
    "read_descriptions",
    # keep-sorted end
]
