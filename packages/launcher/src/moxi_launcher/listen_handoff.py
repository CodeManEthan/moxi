"""Three listeners on a session's hand-off: the handoff lines at a seat's start, the hold
of a build job's run at its Stop until its hand-off file names a state, and the line about
the session, kept at a turn's end from the handoff it wrote.

**The handoff lines** (`answer`): at a seat's start, the handoff waiting for it, then the
ones waiting for other seats in the same folder.

A `start` row that answers when a session starts, resumes or is cleared (source
`startup`, `resume` or `clear`), not at a compaction. A launched session keeps its claim
across a `/clear` (`listeners.claim`), so a cleared seat is pointed to its own handoff. It
answers nothing on a relaunch
(`MOXI_LAUNCHER_RELAUNCH`, whose first turn carries the handoff), nothing in a headless
launch, and nothing in a fork (`moxi launcher fork`), a short reader that marks no
handoff picked.

- **A launch this endpoint holds** (`listeners.claim`): the key comes from the row. The
  handoff given to the launch itself was recorded when its row was written, so the
  pointer never offers the handoff the first turn carries.
- **A session the launcher did not start** (no stamp): the key is the comms name in its
  environment.
- **A session carrying the stamp that did not claim the launch** (one started from inside
  the launched session) gets nothing.

The pointer names the newest handoff of the key still waiting and how to take it
(`handoffs.pointer`). Showing it picks nothing, so it repeats at every start of the seat
until the handoff is taken (`moxi launcher handoff take`), given to a launch, or a newer
handoff of the key is.

After the pointer come other seats' waiting handoffs in the same folder, one line each,
newest first, at most `handoffs.OTHERS_SHOWN`, then how many more (`handoffs.others`). They
mark nothing picked: each waits for its own seat. A session with no key gets no pointer and
these lines for every waiting handoff in its folder. A session with no handoff folder (notes
installed and no notes directory for it) gets nothing.

**The hold** (`hold`): a `stop` row. turns asks it at each Stop of a session's main loop,
and an answer holds that Stop once with the answer as the reason; turns ignores the
answer on the Stop's second try, so a session never loops on it. It answers
(`HOLD_TEXT`, naming the run's own hand-off file) only for the run of a build job
(`round_step.is_build_job`) not added with `--keep-open`, when all of these hold, and
None otherwise:

- the session carries the launcher's stamp, the queue's way out and its hand-off file
  (usage's `STOP_WAY_OUT_ENV` and `STOP_HANDOFF_ENV`), and that file is the run's own
  (`tick.handoff_path`);
- the run's entry in the job's runs, the one with the session's request id, has `marks`;
- the run's hand-off file is missing, or its first line names no state, read by the
  reader the queue settles a run with (`tick.handoff_result`);
- this endpoint holds the launch (`listeners.claim`): a session started from inside the
  run gets nothing;
- the run has passed its stop mark: its notice or its queue stop fired for this session
  since the launch (`tick.marks_fired`), else usage's `stop_state` over its record says
  `past_mark`.

The checks run in that order and stop at the first that fails: a session without the
launcher's stamp loads nothing, and the launch log is closed before the record is read.
usage without its stop's hand-in (interface 11) holds nothing. Nothing is recorded when a
Stop is held. A later turn's Stop is a new Stop and is held again while the file still
names no state.

**The line about the session** (`describe`): a `ready`, `load`, `turn` and `gone` row. At the end of
each main-loop turn, and as the endpoint ends, it looks for a handoff this session wrote
(`_new_handoff`), and hands the handoff's line about the session (`handoffs.about_session`)
to sessions, which cleans, redacts and keeps it (`save_description`). A line that changed
replaces the one before it; a handoff with no line, or a blank one, leaves the one kept.
It answers nothing. Without sessions, or with one older than interface
`SESSIONS_INTERFACE`, nothing is kept. A fault, a notes that can't be read included, costs
one log line per endpoint, which never holds the text.

- **Whose seat.** For a launch, its row's own key (`handoffs.own_key_of_row`) and folder;
  for a session the launcher did not start, its comms name and its folder's. It stops for a
  headless launch, a fork, a launch whose key is only its project's, which many sessions
  share, and a session started from inside the launched one: this endpoint has to hold the
  launch already. It never claims one.
- **Which file.** The seat's newest handoff, passing over one that counts as another seat's
  (`handoffs.is_own`): `<date>-lead-2.md` can be seat `lead`'s, numbered, or seat `lead-2`'s
  first of the day. Where `lead-2` is a seat the launch log doesn't know, `lead` can take it
  for its own.
- **Whether this session wrote it.** The file was last written after the session began, and
  no pick names it. A launched session began when its launch first knew its id
  (`store.seen_at`), or when this endpoint last heard a return to the id, whichever is
  later; so a session somebody returns to leaves the handoff of the one that ran in between
  alone. A return is a `ready` of source `resume` or `clear`, or the endpoint's `load`: an
  endpoint that replaced another, as after a plugin reload, can't know what the one before
  it heard, so a handoff last written before it started gives it nothing. A session started
  by hand began at the last `startup` or return heard for its id; one started as a fork
  stops until its next return. Where neither is known it stops: no transcript is read for
  it.

The file's time and the session's are both this computer's clock: when it is set back between a
handoff and the seat's next start, that next session can count as the writer until the
handoff is taken. Sessions that run at the same time with one key and one folder all count
as the writer of a handoff any of them writes.

**What it costs.** turns waits for no `turn` row, and for a `gone` row no longer than its
`listen.wait_ms`: a line still being redacted then is lost with the process. A turn's end
with no new handoff ends at the files' times: it reads the launch log, writes nothing to
it, opens no handoff and imports no other module than comms and notes, for the key and the
folder. A handoff looked at once is not looked at again until it is written again, whether
or not its line was kept. One look runs at a time (`_looking`), through the redaction,
which can take some seconds; a later turn's waits for it on its own thread, with no store
open, so two lines are kept in the order they were written.
"""

from __future__ import annotations

import logging
import os
import threading
import time

from . import handoffs, listeners

log = logging.getLogger("moxi.launcher.handoffs")

#: The start sources the lines are shown at.
SOURCES = ("startup", "resume", "clear")
#: What a held Stop says; `{path}` is the run's own hand-off file.
HOLD_TEXT = ("Write your hand-off to {path} before you stop: its first line is "
             "`state: left` (or `state: done`), then done, left and where.")

#: sessions with `save_description`.
SESSIONS_INTERFACE = 22

#: One session, as an event names it: its harness and its session id.
Session = tuple[str, str]

#: When this endpoint heard each session start (`ready` of source `startup`), and when it
#: last heard a return to it (`ready` of source `resume` or `clear`, or `load`), in seconds
#: since the epoch.
_started: dict[Session, float] = {}
_returned: dict[Session, float] = {}
#: The sessions this endpoint heard start as a fork and not return since.
_forks: set[Session] = set()
#: Each session's files newer than itself as the last look found them, each with its time.
_looked_at: dict[Session, tuple[tuple[str, int], ...]] = {}
#: Held through one look at a turn's end.
_looking = threading.Lock()
#: Whether this endpoint has logged why a line was not kept.
_fault_logged = False


def answer(event) -> str | None:
    """The handoff lines for a session that starts, resumes or is cleared, or None."""
    if event.event != "start" or getattr(event, "source", None) not in SOURCES:
        return None
    env = listeners.event_env(event)
    if env.get(listeners.RELAUNCH_ENV):
        return None
    conn = listeners.open_store()
    try:
        if env.get(listeners.REQUEST_ENV):
            lines = _launched(event, conn)
        else:
            lines = _by_hand(event, env, conn)
    finally:
        if conn is not None:
            conn.close()
    return "\n".join(lines) or None


def _launched(event, conn) -> list[str]:
    row = listeners.claim(event, conn)
    if row is None or row.target == "headless" or row.fork_of:
        return []
    key = handoffs.key_of_row(row)
    try:
        where = handoffs.handoff_dir_of_row(row, create=key is not None)
    except handoffs.NoNotesDir:
        return []
    return _lines(conn, where, key)


def _by_hand(event, env, conn) -> list[str]:
    key = handoffs.key_of_env(env)
    try:
        where = handoffs.handoff_dir(_cwd(event, env), create=key is not None)
    except handoffs.NoNotesDir:
        return []
    return _lines(conn, where, key)


def _lines(conn, where, key, *, given: tuple[str, ...] = ()) -> list[str]:
    """The pointer for `key`'s waiting handoff in `where`, then other seats' lines.
    `given` names handoffs that count as picked beside the launch log's
    (`handoffs.waiting`)."""
    lines = []
    found = handoffs.waiting(conn, where, key, given=given) if key is not None else None
    if found is not None:
        lines.append(handoffs.pointer(found))
    return lines + handoffs.other_lines(handoffs.others(conn, where, key))


def start_skipped(env) -> bool:
    """Whether a session's start shows a seat no lines of its own, read from the launch
    whose stamp the session's environment `env` carries: true for a headless launch, a
    fork, and a session started from inside the launched one (the launch held by another
    endpoint that still runs). False with no stamp, no launch log or no such launch, and
    for a launch no endpoint holds yet. Reads the launch log and writes nothing but an
    older log's schema update; it claims nothing, as `answer` does."""
    from . import store

    request_id = env.get(listeners.REQUEST_ENV)
    if not request_id:
        return False
    conn = listeners.open_store()
    if conn is None:
        return False
    try:
        row = store.get(conn, request_id)
    finally:
        conn.close()
    if row is None:
        return False
    if row.target == "headless" or row.fork_of:
        return True
    held = row.endpoint
    return bool(held) and held != listeners.endpoint_id() and not store.endpoint_gone(held)


def describe(event) -> None:
    """Remember when a session starts or somebody returns to it, and keep the line about
    it from the handoff it wrote when a main-loop turn or the endpoint ends (module doc).
    Answers nothing and never raises."""
    session_id = getattr(event, "session_id", None)
    if not session_id:
        return
    session = (event.harness, session_id)
    if event.event == "ready":
        _hear_ready(session, getattr(event, "source", None))
    elif event.event == "load":
        # Each row has its own thread, so the first `ready` may be here already.
        _returned.setdefault(session, time.time())
    elif event.event in ("turn", "gone"):
        try:
            with _looking:
                found = _new_handoff(event, session)
                if found is not None:
                    _keep_line(session, handoffs.about_session(found.path))
        except Exception as exc:  # noqa: BLE001 - the agent's turn has no part in it
            _log_fault(session, type(exc).__name__)


def _keep_line(session: Session, text: str) -> None:
    """Hand the line about `session` to sessions, where it is installed."""
    if not text.strip():
        return
    from moxi import modules

    found = modules.load("sessions", interface=SESSIONS_INTERFACE)
    if found.ok and found.api is not None:
        found.api.save_description(*session, text)
    elif found.state != modules.ABSENT:
        _log_fault(session, found.reason)


def _log_fault(session: Session, why: str) -> None:
    global _fault_logged
    if not _fault_logged:
        _fault_logged = True
        log.warning("no line kept from the handoff of %s session %s: %s", *session, why)


def _hear_ready(session: Session, source: str | None) -> None:
    if source == "startup":
        _started[session] = time.time()
    elif source in SOURCES:
        _returned[session] = time.time()
        _forks.discard(session)
    elif source == "fork":
        _forks.add(session)


def _new_handoff(event, session: Session) -> handoffs.Handoff | None:
    """The handoff `session` wrote (module doc), once for each time it is written; None
    when there is none, or none since the last look."""
    env = listeners.event_env(event)
    request_id = env.get(listeners.REQUEST_ENV)
    if not request_id and session not in _started and session not in _returned:
        return None
    conn = listeners.open_store()
    try:
        seat = (_launched_seat(conn, request_id, session) if request_id
                else _by_hand_seat(event, env, session))
        if seat is None:
            return None
        key, where, began_s = seat
        named = [(found, handoffs.written_ns(found))
                 for found in handoffs.handoffs(where, key)]
        newer = tuple((str(found.path), written_ns) for found, written_ns in named
                      if written_ns > began_s * 1_000_000_000)
        if not newer or _looked_at.get(session) == newer:
            return None
        newest = next(((found, written_ns) for found, written_ns in named
                       if handoffs.is_own(conn, found, key)), None)
        wrote = (newest is not None and (str(newest[0].path), newest[1]) in newer
                 and not handoffs.is_picked(conn, newest[0], key))
        _looked_at[session] = newer
        return newest[0] if wrote else None
    except handoffs.NoNotesDir as exc:
        if exc.reason:
            _log_fault(session, exc.reason)
        return None
    finally:
        if conn is not None:
            conn.close()


def _launched_seat(conn, request_id: str, session: Session):
    """The key, the handoff folder and the beginning (in seconds since the epoch) of a
    session this endpoint holds the launch of; None where the look stops. Raises
    `handoffs.NoNotesDir` for a session with no handoff folder."""
    from . import store

    row = store.get(conn, request_id) if conn is not None else None
    if (row is None or row.endpoint != listeners.endpoint_id()
            or row.harness != session[0] or row.target == "headless" or row.fork_of):
        return None
    key = handoffs.own_key_of_row(row)
    seen_at = store.seen_at(conn, request_id, session[1]) if key is not None else None
    if seen_at is None:
        return None
    began_s = max(store.parse_time(seen_at).timestamp(), _returned.get(session, 0.0))
    return key, handoffs.handoff_dir_of_row(row, create=False, warn=False), began_s


def _by_hand_seat(event, env, session: Session):
    """`_launched_seat` for a session the launcher did not start, which this endpoint
    heard start or return."""
    key = handoffs.key_of_env(env) if session not in _forks else None
    if key is None:
        return None
    where = handoffs.handoff_dir(_cwd(event, env), create=False, warn=False)
    return key, where, max(_started.get(session, 0.0), _returned.get(session, 0.0))


def _cwd(event, env) -> str:
    """The session's folder: the event's, else the session's `PWD`, else the endpoint's."""
    return getattr(event, "cwd", None) or env.get("PWD") or os.getcwd()


def hold(event) -> str | None:
    """`HOLD_TEXT` for a build job's marked run that stops past its stop mark with no
    state in its hand-off file, else None."""
    if event.event != "stop":
        return None
    env = listeners.event_env(event)
    request_id = env.get(listeners.REQUEST_ENV)
    if not request_id:
        return None
    from moxi import modules

    from . import catalog

    usage = modules.load("usage", interface=catalog.STOP_ROOT_USAGE_INTERFACE)
    if not usage.ok or usage.api is None:
        return None
    path = env.get(usage.api.STOP_HANDOFF_ENV)
    if not path or env.get(usage.api.STOP_WAY_OUT_ENV) != usage.api.QUEUE_STOP_WAY_OUT:
        return None
    held = _held_run(event, request_id, path)
    if held is None or not _past_mark(usage.api, env, *held):
        return None
    return HOLD_TEXT.format(path=path)


def _held_run(event, request_id: str, path: str):
    """(launch row, session id, record path) of the build job's marked run this endpoint
    holds, its hand-off file `path` naming no state; None otherwise. The launch log is
    closed before this returns."""
    from . import listen_ready, queue_store, round_step, tick

    conn = listeners.open_store()
    if conn is None:
        return None
    try:
        job = queue_store.of_request(conn, request_id)
        if (job is None or job.settings.get("keep_open") is True
                or not round_step.is_build_job(job)):
            return None
        run = next((one for one in job.runs if one.get("request_id") == request_id), None)
        if run is None or not run.get("marks"):
            return None
        if not _same_file(path, tick.handoff_path(job, run)):
            return None
        if tick.handoff_result(job, run).state is not None:
            return None
        row = listeners.claim(event, conn)
        if row is None:
            return None
        session_id = getattr(event, "session_id", None) or row.session_id
        if not session_id:
            return None
        return row, session_id, listen_ready.recorded_path(conn, request_id, session_id)
    finally:
        conn.close()


def _past_mark(usage_api, env, row, session_id: str, record_path: str | None) -> bool:
    """Whether the run has passed its stop mark: its notice or queue stop fired since the
    launch, else usage's reading of its record."""
    from . import api, tick

    if tick.marks_fired(row, {}):
        return True
    found = usage_api.stop_state(session_id, harness=row.harness, stamps=env,
                                 record_path=record_path, env=env,
                                 session_roots=api.session_roots(row))
    return found.past_mark is True


def _same_file(stamped: str, own) -> bool:
    """Whether the stamped hand-off file is the run's own, compared as the system does."""
    return (os.path.normcase(os.path.abspath(stamped))
            == os.path.normcase(os.path.abspath(str(own))))


__all__ = ["HOLD_TEXT", "SOURCES", "answer", "describe", "hold"]
