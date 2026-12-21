"""The functions behind memory's turns listeners: the start line, the start lists, the
reminder and the ingest trigger.

turns imports this module in a listener thread of the session's endpoint, at a function's
first ask. It imports only the standard library at import time.

`start(event)` answers a `start` with the start line, the same for every harness. It names
the session's project label when the session's folder gives one, and leaves the
parenthesis about `--project` out when it doesn't.

No answer tells a session to run a command its launch refuses it (turns'
`refused_command`, asked only when an answer is built; without turns nothing is refused):
the start line drops its sentences about `moxi memory search` when that command is
refused, its sentence about `moxi sessions read` when that one is, and is None with both
refused; `lists` is None when `moxi sessions read` is refused; `prompt` is None when
`moxi memory search` is refused, and its note leaves out the closest sessions' read
commands when only `moxi sessions read` is.

`prompt(event)` answers a main-loop prompt with the weighed prompt note when its switches
cover the session, otherwise with the reminder (or None when config `reminder.enabled`
is off). The note path never raises and keeps a small record without prompt text.

`fire(event)` only starts the ingest child for a `turn` or a `gone`, detached, and
returns (`moxi_memory.start.fire`).

**In a snapshot seat** (the session's environment names a run folder,
`MOXI_MEMORY_SNAPSHOT`), `start` and `fire` each record the session in the runs ledger
beside the snapshots (`record_seat`), once per session id, so every later snapshot leaves
it out, and `fire` starts no ingest: the seat's index is the snapshot's, frozen. The start
line, the lists and the prompt note answer as anywhere, from the seat's own copies.

`lists(event)` answers a `start` with two lists of recent sessions, read from memory's
session table and nothing else: this agent's own recent sessions from any project, then
the project's, each leaving out this session, subagents, scratch and fork launches and
sessions whose launch kind isn't settled. It works to one deadline, `DEADLINE` seconds after its
first line runs, and every wait in it has its own cap and is cut to the time left:

1. It writes this session's row (the harness, the id, and the label when the row has
   none), waiting at most `ROW_WAIT` for the store.
2. Then it asks comms for the session's identity, in a daemon thread of its own, and
   waits at most `IDENTITY_WAIT`. An identity in time is written to the row, waiting at
   most `IDENTITY_WRITE_WAIT`. One that comes later is written by that thread when it
   comes, only to this session's row, only if the row is there and still holds no
   identity, and never as an empty value; the next start uses it.
3. It runs the two list queries, each at most `QUERY_WAIT`. A query cut off leaves its
   list out. A session refused `moxi sessions read` skips them: steps 1 and 2 still run.

A step that has no time left is skipped. No answer opens the index, and none of these
ever raises: a store that is busy or broken costs the lists, never the start line.
"""

from __future__ import annotations

import dataclasses
import os
import shlex
import threading
import time

#: The start line's sentence about `moxi memory search`, with `{project}` filled in by
#: `PROJECT` or by nothing.
START_SEARCH = ("`moxi memory search \"<words>\"` searches past sessions in every "
                "project{project}.")
#: The start line's sentence about `moxi sessions read`.
START_READ = "`moxi sessions read <session>` shows part of one of the sessions listed below."
#: The start line's last sentence, which goes with `START_SEARCH`.
START_WHEN = "Search when the task needs something from an earlier session."
#: The whole start line, with `{project}` filled in by `PROJECT` or by nothing.
START_LINE = f"memory: {START_SEARCH} {START_READ} {START_WHEN}"
#: The start line's parenthesis, with the session's label.
PROJECT = " (`--project {label}` for this one)"
#: The reminder at each prompt.
REMINDER = "memory: search past sessions if this turn needs them."
#: The two commands memory's texts tell a session to run, as words.
SEARCH_COMMAND = ("moxi", "memory", "search")
READ_COMMAND = ("moxi", "sessions", "read")

#: The whole `lists` answer's deadline, in seconds from its first line.
DEADLINE = 1.5
#: The most the row write waits for the store.
ROW_WAIT = 0.25
#: The most `lists` waits for comms' answer about the identity.
IDENTITY_WAIT = 0.5
#: The most an identity write waits for the store.
IDENTITY_WRITE_WAIT = 0.25
#: The most each list query runs.
QUERY_WAIT = 0.25
#: The most a prompt waits to read its session's identity from the state store.
PROMPT_IDENTITY_WAIT = 0.1
#: The most a prompt waits to write its prompt-note record.
PROMPT_RECORD_WAIT = 0.1
#: The part of the bound left for the record, imports and return to turns.
PROMPT_MARGIN_MS = 500
#: How many sessions each list shows.
SHOWN = 5
#: The lists' headings.
AGENT_HEADING = "your recent sessions ({identity}):"
PROJECT_HEADING = "recent sessions in {label}:"


# -- the session's folder ---------------------------------------------------------------

def _work_dir(value) -> str | None:
    if not isinstance(value, str) or not value or "\0" in value:
        return None
    if not os.path.isabs(value) or not os.path.isdir(value):
        return None
    return os.path.normpath(value)


def session_path(event) -> str:
    """The session's folder: `event.cwd`, then `PWD` from its environment, then this
    process's working directory."""
    env = getattr(event, "env", None) or {}
    return (_work_dir(getattr(event, "cwd", None)) or _work_dir(env.get("PWD"))
            or os.getcwd())


def _label(event) -> str | None:
    from .labels import project_label

    try:
        return project_label(session_path(event))
    except (OSError, ValueError):
        return None


# -- refused commands -------------------------------------------------------------------

def refused(event, words: tuple[str, ...]) -> bool:
    """Whether `event`'s session is refused the command `words`, by turns'
    `refused_command` on the session's environment; False without turns."""
    try:
        from moxi_turns import refused_command
    except ImportError:
        return False
    return refused_command(getattr(event, "env", None) or {}, words) is not None


# -- start, prompt, fire ----------------------------------------------------------------

def start_line(label: str | None, *, search: bool = True, read: bool = True) -> str | None:
    """The start line for a session whose project label is `label` (None: no label),
    with the sentences about `moxi memory search` only when `search`, the one about
    `moxi sessions read` only when `read`; None with neither."""
    parts = [START_SEARCH] if search else []
    if read:
        parts.append(START_READ)
    if search:
        parts.append(START_WHEN)
    if not parts:
        return None
    project = PROJECT.format(label=shlex.quote(label)) if label and search else ""
    return ("memory: " + " ".join(parts)).format(project=project)


def start(event) -> str | None:
    """The start line for `event`'s session, without what names a command it is
    refused. In a snapshot seat it records the session in the runs ledger first."""
    record_seat(event)
    search = not refused(event, SEARCH_COMMAND)
    read = not refused(event, READ_COMMAND)
    if not (search or read):
        return None
    return start_line(_label(event), search=search, read=read)


_PROMPT_IDENTITIES: dict[tuple[str, str], str] = {}


def _prompt_identity(event) -> str | None:
    """The session's recorded identity, caching a found value for this process."""
    harness = getattr(event, "harness", None)
    session_id = getattr(event, "session_id", None)
    if not (isinstance(harness, str) and harness and isinstance(session_id, str)
            and session_id):
        return None
    key = (harness, session_id)
    if key in _PROMPT_IDENTITIES:
        return _PROMPT_IDENTITIES[key]

    from . import state, table

    deadline = time.monotonic() + PROMPT_IDENTITY_WAIT
    conn = None
    try:
        left = deadline - time.monotonic()
        if left <= 0:
            return None
        conn = state.connect(getattr(event, "env", None) or None,
                             timeout=left,
                             create=False)
        left = deadline - time.monotonic()
        if left <= 0:
            return None
        with state.bounded(conn, left):
            found = table.row(conn, harness, session_id)
        identity = None if found is None else found.identity
        if identity:
            _PROMPT_IDENTITIES[key] = identity
        return identity
    except Exception:  # noqa: BLE001 - an unavailable identity leaves the note off
        return None
    finally:
        if conn is not None:
            conn.close()


def _record_prompt(event, *, at: float, identity: str | None, shown: str, why: str,
                   elapsed_ms: int, parts_count: int = 0, new_count: int = 0,
                   common: int = 0, uncounted: int = 0, closest: str = "") -> None:
    """Write what this listener returned, bounded; a failed write is skipped."""
    harness = getattr(event, "harness", None)
    session_id = getattr(event, "session_id", None)
    if not (isinstance(harness, str) and harness and isinstance(session_id, str)
            and session_id):
        return

    from . import state

    record = state.PromptNote(
        harness=harness, session_id=session_id, at=at, identity=identity,
        own=bool(getattr(event, "own", False)),
        delivered=getattr(event, "delivery_by", None) is not None, shown=shown, why=why,
        elapsed_ms=elapsed_ms, parts_count=parts_count, new_count=new_count,
        common=common, uncounted=uncounted, closest=closest)
    deadline = time.monotonic() + PROMPT_RECORD_WAIT
    conn = None
    try:
        left = deadline - time.monotonic()
        if left <= 0:
            return
        conn = state.connect(getattr(event, "env", None) or None,
                             timeout=left)
        left = deadline - time.monotonic()
        if left <= 0:
            return
        with state.bounded(conn, left):
            state.write_prompt_note(conn, record)
    except Exception:  # noqa: BLE001 - a record never costs the prompt answer
        pass
    finally:
        if conn is not None:
            conn.close()


def prompt(event) -> str | None:
    """The prompt note when its switch covers this session, else today's reminder; None,
    with nothing weighed or recorded, for a session refused `moxi memory search`.

    The deadline starts on entry, so the identity read comes out of the weighing budget.
    A record's `shown` says what this function returned; turns may still drop an answer
    that reaches it after the remaining margin. A session refused `moxi sessions read`
    gets the note without its closest sessions' read commands.
    """
    entered = time.monotonic()
    at = time.time()
    if refused(event, SEARCH_COMMAND):
        return None
    from . import settings

    try:
        config = settings.read(getattr(event, "env", None) or None)
    except Exception:  # noqa: BLE001 - unreadable config keeps today's reminder
        return REMINDER

    fallback = REMINDER if config["reminder.enabled"] else None
    if not (config["prompt_note.enabled"] or config["prompt_note.identities"]):
        return fallback
    identity = _prompt_identity(event)
    active = bool(config["prompt_note.enabled"]
                  or identity in config["prompt_note.identities"])
    if not active:
        return fallback

    from . import listeners

    kept_ms = listeners.kept_prompt_wait_ms()
    if kept_ms is None:
        elapsed_ms = max(0, round((time.monotonic() - entered) * 1000))
        _record_prompt(event, at=at, identity=identity,
                       shown="reminder" if fallback else "none", why="unbound",
                       elapsed_ms=elapsed_ms)
        return fallback

    timeout_s = min(config["prompt_note.wait_ms"] / 1000,
                    entered + (kept_ms - PROMPT_MARGIN_MS) / 1000 - time.monotonic())
    answer = fallback
    shown = "reminder" if fallback else "none"
    why = "late"
    counts = {"parts_count": 0, "new_count": 0, "common": 0, "uncounted": 0,
              "closest": ""}
    if timeout_s > 0:
        from . import index, weigh

        try:
            result = weigh.weigh(getattr(event, "text", None) or "",
                                 session_id=getattr(event, "session_id", None),
                                 timeout_s=timeout_s,
                                 env=getattr(event, "env", None) or None)
            if result.closest and refused(event, READ_COMMAND):
                result = dataclasses.replace(result, closest=())
            note = weigh.note(result)
            if result.partial and not result.parts:
                why = "late"
            elif note is None:
                why = "nothing"
            else:
                answer, shown = note, "note"
                why = "partial" if result.partial else "weighed"
                counts = {"parts_count": len(result.parts),
                          "new_count": len(result.new), "common": result.common,
                          "uncounted": result.uncounted,
                          "closest": " ".join(item.session_id
                                                for item in result.closest)}
        except index.IndexMissing:
            why = "no-index"
        except (index.IndexUnreadable, OSError):
            why = "unreadable"
        except Exception:  # noqa: BLE001 - the prompt note never breaks a prompt
            why = "error"
    elapsed_ms = max(0, round((time.monotonic() - entered) * 1000))
    _record_prompt(event, at=at, identity=identity, shown=shown, why=why,
                   elapsed_ms=elapsed_ms, **counts)
    return answer


def fire(event) -> None:
    """Start the ingest child for a `turn` or a `gone`, and return. In a snapshot seat
    record the session in the runs ledger instead, and start nothing."""
    if record_seat(event):
        return None
    from . import start as starter

    starter.fire(event)
    return None


# -- a snapshot seat --------------------------------------------------------------------

def record_seat(event) -> bool:
    """Whether `event`'s session runs in a snapshot seat (its environment, else this
    process's, names a run folder): if so, write it to the runs ledger unless it is there
    (`snapshot_seat.record_session`). A ledger that can't be written is logged, never
    raised."""
    from .snapshot_guard import SNAPSHOT_ENV

    env = getattr(event, "env", None) or os.environ
    run_dir = (env.get(SNAPSHOT_ENV) or "").strip()
    if not run_dir:
        return False
    harness = getattr(event, "harness", None)
    session_id = getattr(event, "session_id", None)
    if isinstance(harness, str) and harness and isinstance(session_id, str) and session_id:
        try:
            from .snapshot_seat import record_session

            record_session(run_dir, harness, session_id)
        except Exception:  # noqa: BLE001 - a listener never breaks its session
            import logging

            logging.getLogger("moxi.memory").warning(
                "memory could not write session %s of the snapshot seat in %s to the runs "
                "ledger, so a later snapshot may hold it", session_id, run_dir,
                exc_info=True)
    return True


# -- lists ------------------------------------------------------------------------------

class _Clock:
    """The deadline of one `lists` answer."""

    def __init__(self, seconds: float):
        self.deadline = time.monotonic() + seconds

    def left(self) -> float:
        return self.deadline - time.monotonic()

    def cap(self, wait: float) -> float:
        """`wait`, cut to the time left; 0 or less means skip the step."""
        return min(wait, self.left())


def _open(seconds: float):
    """The state store, opened waiting at most `seconds`, or None."""
    from . import state

    if seconds <= 0:
        return None
    try:
        return state.connect(timeout=seconds)
    except Exception:  # noqa: BLE001 - a store that can't be opened costs only the lists
        return None


def _step(conn, seconds: float, fn, *args, **kwargs):
    """`fn(conn, *args, **kwargs)` within `seconds`: (True, its answer), or (False, None)
    when it ran out of time or failed."""
    from . import state

    if conn is None or seconds <= 0:
        return False, None
    try:
        with state.bounded(conn, seconds):
            return True, fn(conn, *args, **kwargs)
    except Exception:  # noqa: BLE001 - a step cut off or failing is skipped
        return False, None


class _Identity:
    """The ask for a session's identity, in a daemon thread. The answer is used when it
    comes in time; once `lists` has stopped waiting, the thread writes it itself."""

    def __init__(self, env, me: tuple[str, str]):
        self.env = dict(env or {})
        self.me = me
        self.lock = threading.Lock()
        self.done = threading.Event()
        self.answer: str | None = None
        self.late = False

    def start(self) -> None:
        threading.Thread(target=self._run, name="memory-identity", daemon=True).start()

    def _run(self) -> None:
        answer = None
        try:
            from . import links

            link = links.comms()
            if link.ready:
                answer = link.api.caller_identity(self.env)
        except Exception:  # noqa: BLE001 - an identity that can't be read is none
            answer = None
        if not (isinstance(answer, str) and answer.strip()):
            answer = None
        with self.lock:
            self.answer = answer
            late = self.late
            self.done.set()
        if late and answer is not None:
            write_late_identity(self.me, answer)

    def wait(self, seconds: float) -> str | None:
        """The answer if it comes within `seconds`; else None, and the thread writes it
        when it comes."""
        self.done.wait(max(0.0, seconds))
        with self.lock:
            if self.done.is_set():
                return self.answer
            self.late = True
            return None


def write_late_identity(me: tuple[str, str], identity: str) -> bool:
    """Write an identity that came after `lists` stopped waiting: only to this session's
    row, only when the row is there and holds no identity. Returns whether it wrote."""
    from . import table

    conn = _open(IDENTITY_WRITE_WAIT)
    if conn is None:
        return False
    try:
        ok, wrote = _step(conn, IDENTITY_WRITE_WAIT, table.write_late_identity, me[0],
                          me[1], identity)
        return bool(ok and wrote)
    finally:
        conn.close()


def _when(newest: float) -> str:
    from .clock import show

    return show(newest)


def format_lists(identity: str | None, agent_rows, label: str | None,
                 project_rows) -> str | None:
    """The two lists as text; a list with no rows is left out with its heading, and None
    when both are empty."""
    lines: list[str] = []
    if identity and agent_rows:
        lines.append(AGENT_HEADING.format(identity=identity))
        lines += [f"- {r.session_id}  {_when(r.newest)}" for r in agent_rows]
    if label and project_rows:
        lines.append(PROJECT_HEADING.format(label=label))
        lines += [f"- {r.session_id}  {_when(r.newest)}  {r.identity or r.harness}"
                  for r in project_rows]
    return "\n".join(lines) if lines else None


def lists(event) -> str | None:
    """The two start lists for `event`'s session, or None. See the module's docstring."""
    clock = _Clock(DEADLINE)
    harness = getattr(event, "harness", None)
    session_id = getattr(event, "session_id", None)
    if not (isinstance(harness, str) and harness and isinstance(session_id, str)
            and session_id):
        return None
    from . import table

    me = (harness, session_id)
    label = _label(event)
    shown_lists = not refused(event, READ_COMMAND)
    conn = None
    try:
        # 1. this session's row, before anything is asked
        cap = clock.cap(ROW_WAIT)
        if cap > 0:
            ends = time.monotonic() + cap
            conn = _open(cap)
            _step(conn, ends - time.monotonic(), table.write_start, harness, session_id,
                  label)

        # 2. the identity
        identity = None
        cap = clock.cap(IDENTITY_WAIT)
        if cap > 0:
            asker = _Identity(getattr(event, "env", None), me)
            asker.start()
            identity = asker.wait(cap)
        if identity is not None:
            cap = clock.cap(IDENTITY_WRITE_WAIT)
            if cap > 0:
                ends = time.monotonic() + cap
                if conn is None:
                    conn = _open(cap)
                _step(conn, ends - time.monotonic(), table.write_identity, harness,
                      session_id, identity)

        # 3. the two lists, only for a session that may open what they list
        if not shown_lists:
            return None
        agent_rows: list = []
        if identity is not None:
            cap = clock.cap(QUERY_WAIT)
            if cap > 0:
                ends = time.monotonic() + cap
                if conn is None:
                    conn = _open(cap)
                ok, found = _step(conn, ends - time.monotonic(), table.agent_sessions,
                                  identity, me, limit=SHOWN)
                agent_rows = list(found or ())[:SHOWN] if ok else []
        project_rows: list = []
        if label:
            cap = clock.cap(QUERY_WAIT)
            if cap > 0:
                ends = time.monotonic() + cap
                if conn is None:
                    conn = _open(cap)
                shown = [(r.harness, r.session_id) for r in agent_rows]
                ok, found = _step(conn, ends - time.monotonic(), table.project_sessions,
                                  label, me, leave_out=shown, limit=SHOWN)
                project_rows = list(found or ())[:SHOWN] if ok else []
        return format_lists(identity, agent_rows, label, project_rows)
    finally:
        if conn is not None:
            conn.close()


__all__ = ["START_LINE", "START_SEARCH", "START_READ", "START_WHEN", "PROJECT",
           "REMINDER", "SEARCH_COMMAND", "READ_COMMAND", "DEADLINE", "ROW_WAIT",
           "IDENTITY_WAIT", "IDENTITY_WRITE_WAIT", "QUERY_WAIT", "PROMPT_IDENTITY_WAIT",
           "PROMPT_RECORD_WAIT", "PROMPT_MARGIN_MS", "SHOWN", "session_path", "refused",
           "start_line", "start", "prompt", "fire", "lists", "format_lists",
           "write_late_identity"]
