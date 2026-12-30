"""Finding the session an act on a launched session acts on, and the caller's own.

    find(session_id) -> Target      # a session id, to its launch, its claim and its liveness
    caller() -> Target              # the session this process runs inside (a self act)

Every act of part 2 (relaunch, exit-session, resume, recycle, keep-warm) finds its session
this one way, from the launch log and turns:

1. `store.resolve` gives the launch row holding the id, with the id it was last known by.
   No row: the id's live session resolves by its process (below), else refused
   `not-launched`. `resolve_launch` also accepts a launch's request id.
2. The claim: the turns endpoint that claimed the launch. A row no endpoint claimed is
   refused `unclaimed`: turns never saw its session.
3. turns' `find(session_id=<the newest id>)` gives the live session, or None, and then the
   target is not live. A live session must be served by the endpoint process the claim
   names, or by a replacement for it (below), else refused `changed`.
4. From the row, the slot and pane, and for a slot launch slots' view of the slot, unless
   the caller asked for none (`slot=False`).

**A Claude launch is its `claude` process.** The row records that process (`pid`,
`pid_started`), and `store.is_launch_parent` tests it, the same test the claim's move
uses, so the two rules below trust nothing new:

- **A replaced endpoint is accepted.** When the claimed endpoint is gone and the one
  serving the session is a child of the launch's own `claude`, it is the launch's
  endpoint whether or not it has claimed the launch yet (`check_claim`).
- **An id no launch knows resolves by process** (`resolve`). A session's id moves with
  a `/clear`, a `/resume` or a reload the launch never recorded, while its `claude`
  process stays. When no launch holds the id, the live session turns finds for it (or
  the caller's own) is the newest Claude launch whose `pid` and `pid_started` name the
  session's harness process, its `newest_session_id` the live id, so a later `find` of
  that id resolves the same way. A session nested in a launched one runs in its own
  `claude`, which no row records, so it stays `not-launched`.

**The claim is compared with the process it recorded.** A claim names the endpoint
process, `<pid>@<start time>` (`listeners.endpoint_id`). For Claude that process is a child
of `claude`, so `Session.endpoint_pid` is compared, never `Session.pid` (the harness); for
turns' Codex host the two are one process. The pid must be the one the claim names, and
that process must still be the one that claimed it: `moxi.proc.alive` on the claim's pid
and start time, which allows for a start time read a little apart. Never string equality.

**The claim itself moves at the new endpoint's `load`, by parent.** Claude Code starts a new
endpoint for a session when its plugins reload, a child of the same `claude`. The new
endpoint raises `load` as soon as it learns its session id, and takes the launch over then
because its parent is the launch's own `claude` (`store.claim`). When the old endpoint is
still ending, the new one waits for it for up to `listen_ready.OVERLAP_WAIT_S`; when the old
one outlives the wait, the claim moves at the new endpoint's next session event (a start, a
resume, a clear or a compaction, or a context crossing: `recycle.crossing_line`). Until it
moves, readers accept the replacement by its parent, above. A live endpoint of any other
parent is refused `changed`, with `reclaim_pending` set when the held endpoint is gone,
and `find` does not wait. Nothing here writes the claim; only the endpoint itself does,
from its own event.

turns and slots are optional links, reached as part 1 reaches them (`first.turns_api`,
`slots.api`), so a test gives fakes on the same seams.
"""

from __future__ import annotations

import dataclasses
import os
import re
import sqlite3
from dataclasses import dataclass
from typing import Any

from moxi import exit as exits
from moxi import proc
from moxi import store as core_store

from . import catalog, first, slots, store, targets

#: The shape of a session id: Claude session ids and Codex thread ids are UUIDs, written
#: as five groups of hex digits joined by hyphens.
SESSION_ID_SHAPE = re.compile(
    r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}")


def session_id_shaped(text: str) -> bool:
    """Whether `text` is shaped like a session id (a UUID), so it names a session and
    never a comms identity."""
    return SESSION_ID_SHAPE.fullmatch(text) is not None


class NotLaunched(catalog.Refused):
    """The session was not launched by the launcher, or no session was found."""

    code = "not-launched"

    def __init__(self, problem: str = "this session was not launched by the launcher",
                 hint: str = "act only on a session the launcher launched; "
                             "`moxi launcher log` lists them"):
        super().__init__(None, problem, hint)


class Unclaimed(catalog.Refused):
    """The launch's row was never claimed by a turns endpoint."""

    code = "unclaimed"

    def __init__(self, request_id: str):
        self.request_id = request_id
        super().__init__(None, f"launch {request_id} was never claimed by a turns endpoint; "
                               "turns never saw its session",
                         "a launch made without turns, or one whose session never started, "
                         "can't be acted on by the launcher; send this, with its session "
                         "id, to the launcher's owner rather than waking the session")


class Changed(catalog.Refused):
    """The live session is served by an endpoint other than the one the claim names.

    `reclaim_pending` is True when the claimed endpoint is gone and a live one serves the
    launch's session id: the new endpoint takes the launch within seconds, or at its next
    session event when the old one outlived its wait."""

    code = "changed"

    def __init__(self, request_id: str, claimed: str, serving: str | None,
                 *, reclaim_pending: bool):
        self.request_id, self.claimed, self.serving = request_id, claimed, serving
        self.reclaim_pending = reclaim_pending
        if reclaim_pending:
            problem = (f"the endpoint that claimed launch {request_id} ({claimed}) is gone, "
                       f"and a new one ({serving}) serves its session but has not claimed "
                       "it yet")
            hint = ("the new endpoint claims the launch within seconds, else at the "
                    "session's next start, clear or compaction; try again in a moment")
        else:
            problem = (f"launch {request_id} was claimed by endpoint {claimed}, but its "
                       f"session is served by {serving or 'an endpoint that names no process'}")
            hint = ("the session is not the one the launcher started, so the launcher can't "
                    "act on it; nothing was done. Send this, with its session id, to the "
                    "launcher's owner; don't wake the session")
        super().__init__(None, problem, hint)


class NoTurns(catalog.Refused):
    """turns is not installed, or can't be loaded: no session can be found."""

    code = first.NO_TURNS

    def __init__(self):
        super().__init__(None, "finding a launched session needs turns, which is not "
                               "installed or can't be loaded", "install moxi-turns")


class TurnsFailed(catalog.Refused):
    """turns could not be asked for the session."""

    code = "turns-failed"
    exit_code = exits.ERROR

    def __init__(self, error: BaseException):
        self.error = error
        super().__init__(None, f"turns could not be asked for the session: {error}",
                         "check `moxi doctor`, then try again; if it repeats, send this "
                         "and `moxi doctor`'s output to the launcher's owner")


@dataclass
class Target:
    """The session an act acts on.

    `row` is the launch row (`newest_session_id` set); `session` is turns' live `Session`,
    or None when `live` is false; `slot` is slots' view of the slot for a slot launch
    (None for another target, or when slots is not installed or has no such slot);
    `pane_id` is the row's. The caller closes `session` (`close()`).
    """

    row: store.LaunchRow
    session: Any | None
    slot: Any | None
    pane_id: str | None
    live: bool

    @property
    def session_id(self) -> str | None:
        """The id the launch was last known by."""
        return self.row.newest_session_id

    def close(self) -> None:
        if self.session is not None:
            self.session.close()


def find(session_id: str, *, conn: sqlite3.Connection | None = None,
         turns: Any | None = None, slots_api: Any | None = None,
         slot: bool = True) -> Target:
    """The target of an act on `session_id`. Raises `NotLaunched`, `Unclaimed`, `Changed`,
    `NoTurns`, `TurnsFailed`, or slots' refusals (`targets.SlotsBusy`,
    `targets.SlotsFailed`) when the slot can't be read.

    `conn` is the launch log (opened and closed here when not given); `turns` and
    `slots_api` stand in for turns' and slots' APIs. With `slot` false, slots is not asked:
    the target's `slot` is None and no slots refusal is raised, for a reader that needs the
    claim and the live session only.
    """
    return _with_store(conn, lambda c: _find(c, session_id, None, turns, slots_api,
                                             slot=slot))


def caller(*, pid: int | None = None, conn: sqlite3.Connection | None = None,
           turns: Any | None = None, slots_api: Any | None = None,
           slot: bool = True) -> Target:
    """The target of a self act: the session this process runs inside, found by turns
    walking up from `pid` (this process by default), then checked as `find` checks it.
    With `slot` false, slots is not asked, as for `find`.

    A process inside no session turns serves, and a session nested inside a launched one
    (its id is in no launch's row and its `claude` is no launch's), are refused
    `not-launched`.
    """
    turns = turns if turns is not None else _turns()
    try:
        session = turns.find(pid=os.getpid() if pid is None else pid)
    except Exception as exc:
        raise TurnsFailed(exc) from exc
    if session is None:
        raise NotLaunched("no session turns serves was found above this process",
                          "run a self act from the session's own tool shell")
    sid = session.session_id
    if not sid:
        session.close()
        raise NotLaunched("the session above this process has no session id yet")
    try:
        return _with_store(conn, lambda c: _find(c, sid, session, turns, slots_api,
                                                 slot=slot))
    except BaseException:
        session.close()
        raise


# -- the steps --------------------------------------------------------------------------


def _with_store(conn: sqlite3.Connection | None, run):
    if conn is not None:
        return run(conn)
    try:
        store_conn = store.connect(create=False)
    except core_store.StoreTooNew:
        raise
    except core_store.StoreError:
        raise NotLaunched() from None
    try:
        return run(store_conn)
    finally:
        store_conn.close()


def resolve(conn: sqlite3.Connection, session_id: str, *,
            turns: Any | None = None, strict: bool = False) -> store.LaunchRow | None:
    """The launch `session_id` belongs to, with `newest_session_id` the id to act on, or
    None: `store.resolve`, else the Claude launch whose `claude` serves the live session of
    that id (`by_process`). turns is asked only when no launch holds the id; when it is not
    installed or can't answer, the id resolves to None. `turns` stands in for its API.
    For the callers that read a launch before `find`, so they find the launch `find`
    does.

    With `strict` (cache's timer's asks), a turns that can't answer is not read as an
    answer: turns not installed still resolves by the log alone, but an installed turns
    whose API does not load, or whose `find` raises, raises `TurnsFailed`."""
    row = store.resolve(conn, session_id)
    if row is not None:
        return row
    session = _asked_live(session_id, turns) if strict else _live(session_id, turns)
    if session is None:
        return None
    try:
        return by_process(conn, session)
    finally:
        session.close()


def resolve_launch(conn: sqlite3.Connection, given: str, *,
                   turns: Any | None = None) -> store.LaunchRow | None:
    """The launch `given` names: a session id as `resolve` finds it, else a request id
    (`store.get`), with `newest_session_id` the id it was last known by, None when it
    has none (a plain harness's launch, or a Codex launch that never learned one).
    None when neither names a launch."""
    row = resolve(conn, given, turns=turns)
    if row is not None:
        return row
    row = store.get(conn, given)
    if row is None:
        return None
    known = store.session_ids(conn, row.request_id)
    return dataclasses.replace(row, newest_session_id=known[-1][0] if known
                               else row.session_id)


def by_process(conn: sqlite3.Connection, session: Any) -> store.LaunchRow | None:
    """The Claude launch whose own process (`pid`, `pid_started`) is the live `session`'s
    harness process, newest first, with `newest_session_id` the session's id; None when no
    launch's is, or the session names no id or no process."""
    sid = getattr(session, "session_id", None)
    pid = getattr(session, "pid", None)
    if not sid or not isinstance(pid, int) or isinstance(pid, bool):
        return None
    harness = proc.identity(pid)
    if harness is None:
        return None
    found = store.launch_of_process(conn, harness)
    return None if found is None else dataclasses.replace(found, newest_session_id=sid)


def _live(session_id: str, turns: Any | None) -> Any | None:
    """turns' live session of `session_id`, or None: none, or turns is absent or can't
    answer (an id no launch holds is then not the launcher's, as it was before the
    process was asked)."""
    try:
        turns = turns if turns is not None else _turns()
        return turns.find(session_id=session_id)
    except Exception:  # noqa: BLE001  (no answer: the id resolves to no launch)
        return None


def _asked_live(session_id: str, turns: Any | None) -> Any | None:
    """turns' live session of `session_id`, or None when there is none or turns is not
    installed. Raises `TurnsFailed` when an installed turns does not load or its `find`
    raises."""
    if turns is None:
        if not first.turns_installed():
            return None
        turns = first.turns_api(quiet=True)
        if turns is None:
            raise TurnsFailed(RuntimeError("turns is installed but its API does not load"))
    try:
        return turns.find(session_id=session_id)
    except Exception as exc:
        raise TurnsFailed(exc) from exc


def _find(conn: sqlite3.Connection, session_id: str, session: Any | None, turns: Any | None,
          slots_api: Any | None, *, slot: bool = True) -> Target:
    row = store.resolve(conn, session_id)
    if row is None:
        # The session a caller passed is the caller's to close; one asked for here is ours.
        asked = session is None
        if asked:
            session = _live(session_id, turns)
        row = by_process(conn, session) if session is not None else None
        if row is None or not row.endpoint:
            if asked and session is not None:
                session.close()
            if row is None:
                raise NotLaunched()
    if not row.endpoint:
        raise Unclaimed(row.request_id)
    if session is None:
        turns = turns if turns is not None else _turns()
        try:
            session = turns.find(session_id=row.newest_session_id)
        except Exception as exc:
            raise TurnsFailed(exc) from exc
    try:
        if session is not None:
            check_claim(row, session)
        seen = _slot(row, slots_api) if slot else None
    except BaseException:
        if session is not None:
            session.close()
        raise
    return Target(row, session, seen, row.pane_id, session is not None)


def check_claim(row: store.LaunchRow, session: Any) -> None:
    """Refuse `changed` unless `session` is served by the endpoint process `row`'s claim
    names, or, for a Claude launch whose claimed endpoint is gone, by a child of the
    launch's own `claude` (`replaces`)."""
    claimed = row.endpoint or ""
    serving = getattr(session, "endpoint_pid", None)
    if isinstance(serving, int) and claims(claimed, serving):
        return
    serving_id = proc.identity(serving) if isinstance(serving, int) else None
    pending = serving_id is not None and store.endpoint_gone(claimed)
    if pending and replaces(row, serving_id):
        return
    named = (f"{serving_id.pid}@{serving_id.started:.6f}" if serving_id is not None
             else (str(serving) if serving is not None else None))
    raise Changed(row.request_id, claimed, named, reclaim_pending=pending)


def replaces(row: store.LaunchRow, endpoint: Any) -> bool:
    """Whether the endpoint process `endpoint` (a `moxi.proc.ProcId`) is one Claude Code
    started for the Claude launch `row`'s session: its parent is the launch's own `claude`
    (`store.is_launch_parent`), a parent that started before it. Never on the `acp`
    target, whose endpoint is turns' ACP host itself, as `store.claim` holds."""
    if row.harness != "claude" or row.target == "acp" or endpoint is None:
        return False
    parent_pid = proc.parent(endpoint.pid)
    parent = proc.identity(parent_pid) if parent_pid else None
    if parent is None or parent.started > endpoint.started:
        return False
    return store.is_launch_parent(row, parent)


def claims(endpoint: str, pid: int) -> bool:
    """Whether the claim text `endpoint` names the running process `pid`: the same pid,
    and that process the one that claimed (its start time within `moxi.proc.alive`'s
    tolerance; for a claim named by its pid alone, any process of that pid)."""
    parsed = store.parse_endpoint(endpoint)
    if parsed is None or parsed[0] != pid:
        return False
    return not store.endpoint_gone(endpoint)


def _slot(row: store.LaunchRow, slots_api: Any | None) -> Any | None:
    if row.target != "slot" or not row.slot:
        return None
    api = slots_api if slots_api is not None else slots.api()
    if api is None:
        return None
    try:
        return api.show(row.slot)
    except api.TryAgain as exc:
        raise targets.SlotsBusy("slot", f"slots did not answer about slot {row.slot}: "
                                f"{exc}", "try again in a moment") from exc
    except api.SlotsError as exc:
        raise targets.SlotsFailed("slot", f"slots could not show slot {row.slot}: {exc}",
                                  "moxi slots list shows the slots") from exc


def _turns() -> Any:
    api = first.turns_api(quiet=True)
    if api is None:
        raise NoTurns()
    return api


__all__ = ["SESSION_ID_SHAPE", "Changed", "NoTurns", "NotLaunched", "Target", "TurnsFailed",
           "Unclaimed", "by_process", "caller", "check_claim", "claims", "find", "replaces",
           "resolve", "resolve_launch", "session_id_shaped"]
