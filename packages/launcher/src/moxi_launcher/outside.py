"""The outside close used by a stuck-session relaunch.

An outside run trusts no request made through the stuck session.  It checks the
launch's recorded process identity, reads the last signs of a turn, subagent or
person, ends that exact process through :mod:`moxi.proc`, and only then uses the
ordinary relaunch job's name, respawn and first-turn steps.
"""

from __future__ import annotations

import dataclasses
import os
import sys
import threading
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

from moxi import modules, proc, times

from . import job, notices, quiet, recycle, slots, store

#: How recently a request by the session or one of its subagents holds the close.
SUBAGENT_RECENT_S = 600.0
#: How long the launch's process gets to end after SIGTERM.
CLOSE_GRACE_S = 10.0
#: How often descendants are read while the launch's process is ending.
DESCENDANT_POLL_S = 0.5
#: How long slots gets to observe the ended pane.
PANE_END_S = 10.0
#: How long the last person-sign read gets before an unreadable pane holds the close.
PANE_READ_S = 2.0
#: The least time between outside runs for one session id.
RETRY_S = 300.0
#: The longest an outside run may stay open before the watch ends it.
OVERDUE_S = 900.0


@dataclass(frozen=True)
class EndedProcess:
    """One process observed in the tree and how the close found it ended."""

    pid: int
    started: float
    ended_by: str


@dataclass(frozen=True)
class CloseResult:
    """The checked root and every descendant observed by an outside close."""

    root: proc.ProcId
    ended: bool
    descendants: tuple[EndedProcess, ...]

    def detail(self) -> dict[str, object]:
        return {
            "pid": self.root.pid,
            "pid_started": self.root.started,
            "ended_by": "handle" if self.ended else "handle-failed",
            "descendants": [dataclasses.asdict(item) for item in self.descendants],
        }


class ProcessTreeUnreadable(RuntimeError):
    """The descendants of a live process could not be read whole."""

    def __init__(self, message: str, *, result: CloseResult | None = None):
        super().__init__(message)
        self.result = result


def descendants(root: proc.ProcId) -> tuple[proc.ProcId, ...]:
    """Every live descendant of ``root``, each fixed by pid and start time.

    A read that cannot be known whole raises.  Silently omitting a child would let the
    relaunch leave work from the old session running.
    """
    found: dict[tuple[int, float], proc.ProcId] = {}
    pending = [root]
    while pending:
        parent = pending.pop()
        children = proc.children(parent)
        if children is None:
            if proc.alive(parent):
                raise ProcessTreeUnreadable(
                    f"the children of process {parent.pid} could not be read")
            continue
        for child in children:
            key = (child.pid, child.started)
            if key not in found:
                found[key] = child
                pending.append(child)
    return tuple(sorted(found.values(), key=lambda item: (item.started, item.pid)))


def close_process(root: proc.ProcId, handle: proc.Handle, *,
                  before: Sequence[proc.ProcId] = (),
                  grace_s: float = CLOSE_GRACE_S,
                  poll_s: float = DESCENDANT_POLL_S) -> CloseResult:
    """End ``root`` first, then each descendant still alive.

    ``handle`` already fixes the root's start time.  Descendants listed before the
    person's final pane check are supplied in ``before``; while ``Handle.end`` gives
    the root its grace, this function adds children started during that grace every
    ``poll_s`` seconds.  A newly reused pid never matches the recorded ``ProcId`` and
    therefore is never signalled by ``end_tree``.
    """
    known = {(item.pid, item.started): item for item in before}
    failure: list[BaseException] = []
    unreadable: ProcessTreeUnreadable | None = None
    done = threading.Event()

    def end_root() -> None:
        try:
            handle.end(grace_s)
        except BaseException as exc:  # noqa: BLE001 -- handed back to the job thread
            failure.append(exc)
        finally:
            done.set()

    worker = threading.Thread(target=end_root, name=f"launcher-close-{root.pid}",
                              daemon=True)
    worker.start()
    while not done.wait(poll_s):
        if not proc.alive(root):
            continue
        try:
            seen = descendants(root)
        except ProcessTreeUnreadable as exc:
            # Retry while the root lives.  A later complete read covers the gap, but an
            # unreadable last poll could miss a child reparented as the root exits.
            unreadable = exc
            continue
        known.update({(item.pid, item.started): item for item in seen})
        unreadable = None
    worker.join()
    if failure:
        raise failure[0]

    root_ended = not proc.alive(root)
    ended: list[EndedProcess] = []
    for child in sorted(known.values(), key=lambda item: (item.started, item.pid)):
        if proc.alive(child):
            proc.end_tree(child)
            ended_by = "end-tree"
        else:
            ended_by = "with-parent"
        ended.append(EndedProcess(child.pid, child.started, ended_by))
    result = CloseResult(root, root_ended, tuple(ended))
    if unreadable is not None:
        raise ProcessTreeUnreadable(str(unreadable), result=result)
    return result


class OutsideJob(job.RelaunchJob):
    """A relaunch run of mode ``outside``: safety reads, checked close, then respawn."""

    follows_moves = False

    def __init__(self, *args: Any, platform: str = sys.platform, **kwargs: Any):
        super().__init__(*args, **kwargs)
        self.platform = platform
        self._launch_env: dict[str, str] | None = None
        self._session: Any | None = None

    def steps(self) -> None:
        run, row = self.run, self.row
        assert run is not None and row is not None
        if row.harness != "claude" or row.target != "slot" or not row.slot:
            self.end("held", "not-slot", "the launch is not a Claude slot launch")
        if self.platform == "win32":
            self.end("held", "platform", "the outside close is not built for Windows")
        if not run.handoff_path:
            self.end("held", "no-handoff-folder",
                     "the launch has no handoff folder for an outside relaunch")

        root = self._root(row)
        try:
            handle = proc.Handle.open(root.pid, root.started)
        except (OSError, ProcessLookupError) as exc:
            self.end("held", "not-ours", f"the launch's process cannot be fixed: {exc}")
        try:
            self._prepare_env(root)
            self.refresh_pin()
            self.hold()
            self.check_stop()
            request = self.request()
            self._end_if_refused(request)
            self._session = self._find_session()
            self._last_reads()
            before = self._descendants(root)
            self._person()
            latest = self._descendants(root)
            known = {(item.pid, item.started): item for item in before}
            known.update({(item.pid, item.started): item for item in latest})
            before = tuple(sorted(known.values(), key=lambda item: (item.started,
                                                                     item.pid)))
            self.check_stop()
            self.guard()
            self.acting = True
            try:
                closed = close_process(root, handle, before=before)
            except Exception as exc:  # noqa: BLE001 -- an attempted close is a run outcome
                partial = getattr(exc, "result", None)
                detail = (partial.detail() if isinstance(partial, CloseResult) else
                          {"pid": root.pid, "pid_started": root.started,
                           "ended_by": "handle-failed",
                           "descendants": [_identity(item) for item in before]})
                detail["error"] = _words(exc)
                self.event("close", detail)
                self.end("not-exited", "close-failed",
                         f"the launch's process could not be ended: {_words(exc)}")
            self.event("close", closed.detail())
            if not closed.ended:
                self.end("not-exited", "close-failed",
                         f"process {root.pid} still runs after the outside close")
            self._pane_ended()
        finally:
            handle.close()
            if self._session is not None:
                self._session.close()
                self._session = None

        self.name()
        self.respawn(request)

    def _root(self, row: store.LaunchRow) -> proc.ProcId:
        if row.pid is None or row.pid_started is None:
            self.end("held", "not-ours", "the launch records no process identity")
        root = proc.ProcId(int(row.pid), float(row.pid_started))
        if not store.is_launch_parent(row, root):
            self.end("held", "not-ours",
                     "the recorded process is not the launch's live Claude process")
        return root

    def _prepare_env(self, root: proc.ProcId) -> None:
        names = tuple(str(name) for name in self.setting("relaunch.pass_env"))
        try:
            old = proc.process_env(root.pid)
        except Exception:  # noqa: BLE001 -- no read takes the recorded fallback
            old = None
        carried: dict[str, str] = {}
        missing: list[str] = []
        if old is not None:
            carried.update({name: old[name] for name in names if name in old})
        else:
            recorded = self.row.base_env or {}
            for name in names:
                value = recorded.get(name)
                if value is None:
                    missing.append(name)
                else:
                    carried[name] = value
        if missing:
            self.end("held", "env", "the old process environment could not be read and "
                     f"the launch did not record: {', '.join(missing)}")
        env = dict(os.environ)
        for name in names:
            env.pop(name, None)
        env.update(carried)
        self._launch_env = env

    def _end_if_refused(self, request: Any) -> None:
        check = self._check or job.launch_check
        refused = check(dataclasses.replace(request, replacing=self.replacing),
                        env=self._launch_env)
        if refused is not None:
            self.end("held", "launch-check", str(refused.problem))

    def _find_session(self) -> Any | None:
        try:
            api = self.turns
            return None if api is None else api.find(session_id=self.run.session_id)
        except Exception:  # noqa: BLE001 -- turns not answering is the fault being closed
            return None

    def _last_reads(self) -> None:
        session = self._session
        facts = None
        if session is not None:
            pid = getattr(session, "pid", None)
            if isinstance(pid, int) and not isinstance(pid, bool) and pid != self.row.pid:
                self.end("held", "not-ours",
                         f"turns names process {pid}, not the launch's {self.row.pid}")
            try:
                facts = session.facts()
            except Exception:  # noqa: BLE001 -- no turns answer goes on to the cache read
                facts = None
        if facts is not None:
            number = getattr(facts, "turn_number", None)
            if getattr(facts, "turn_open", False):
                self.end("held", "answered", f"turn {number} is open")
            if (self.run.turn_number is not None and isinstance(number, int)
                    and number > self.run.turn_number):
                self.end("held", "answered", f"turn {number} is newer than input turn "
                         f"{self.run.turn_number}")

        agents = None
        if session is not None:
            try:
                agents = session.agents()
            except Exception:  # noqa: BLE001 -- cache is the fallback when turns cannot say
                agents = None
        if agents is not None:
            live = quiet.live_agents(agents)
            direct = [entry for entry in live if entry.state in ("pending", "running")]
            judged = (getattr(agents, "complete", False)
                       and getattr(agents, "judged", True) is not False
                       and "stale-agents" in getattr(session, "capabilities", ()))
            if direct or (judged and live):
                held = direct or live
                self.end("held", "subagents",
                         quiet.agents_words(held, now=self.wall(), judged=judged))
            if judged:
                return
        self._cache_hold()

    def _cache_hold(self) -> None:
        cache = _cache_api() if self._cache is job.LOOK else self._cache
        read = getattr(cache, "last_requests", None)
        if not callable(read):
            self.end("held", "subagents-unread", "cache offers no last_requests read")
        options: dict[str, object] = {"now": self.wall()}
        root = recycle.claude_projects(cache, self.row)
        if root is not None:
            options["projects_root"] = root
        try:
            requests = read(self.row.harness, self.run.session_id, **options)
        except Exception as exc:  # noqa: BLE001 -- an unread request history holds the close
            self.end("held", "subagents-unread",
                     f"the requests read failed: {_words(exc)}")
        if getattr(requests, "kind", None) != "read":
            why = getattr(requests, "reason", None) or "the requests are unknown"
            self.end("held", "subagents-unread", str(why))
        newest = getattr(requests, "newest_at", None)
        now = self.wall()
        if newest is not None and now - float(newest) < SUBAGENT_RECENT_S:
            self.end("held", "subagents",
                     f"the session or a subagent made a request at {times.moment(newest)}")

    def _descendants(self, root: proc.ProcId) -> tuple[proc.ProcId, ...]:
        try:
            return descendants(root)
        except ProcessTreeUnreadable as exc:
            self.end("held", "not-ours", str(exc))

    def _person(self) -> None:
        try:
            pane = _bounded_read(lambda: self.slots_api.pane_use(self.slot), PANE_READ_S)
        except Exception as exc:  # noqa: BLE001 -- no pane read cannot rule a person out
            self.end("held", "person", f"the pane's use could not be read: {_words(exc)}")
        held = quiet.judge(None, None, pane, now=self.wall(),
                           person_s=float(self.setting("relaunch.person_s"))).hold("person")
        if held is not None:
            self.end("held", "person", held.detail)

    def _pane_ended(self) -> None:
        pane = self.pane_id
        if pane is None:
            self.end("relaunch-failed", "pane-kept",
                     "the launch records no pane to confirm ended")
        try:
            found = self.slots_api.wait_ended(self.slot, pane_id=pane,
                                              timeout_s=PANE_END_S)
        except Exception as exc:  # noqa: BLE001 -- the process is down; this is repairable
            self.end("relaunch-failed", "pane-kept",
                     f"the ended pane could not be read: {_words(exc)}")
        if not (getattr(found, "ended", False) or getattr(found, "gone", False)):
            self.end("relaunch-failed", "pane-kept",
                     f"slot {self.slot}'s pane stayed after its process ended")
        self.event("pane-ended", {"pane_id": pane,
                                  "status": getattr(found, "dead_status", None),
                                  "gone": bool(getattr(found, "gone", False))})

    def hold(self) -> None:
        """Hold the recorded slot; a refusal leaves the outside run held and untouched."""
        api, slot = self.slots_api, self.slot
        try:
            api.hold(slot, holder=self.holder, seconds=job.HOLD_S)
        except Exception as exc:  # noqa: BLE001 -- every slot refusal is a safe hold
            self.end("held", "busy", f"slot {slot} could not be held: {_words(exc)}")
        self.held = str(slot)
        self.event("hold", {"slot": str(slot), "holder": self.holder,
                            "seconds": job.HOLD_S})

    def launch(self, request: Any) -> Any:
        if self._launch is None:
            from . import api

            return api.launch(request, env=self._launch_env)
        return self._launch(request, env=self._launch_env)

    def _tell(self) -> None:
        """Tell a held reason or an outside relaunch that did not come up."""
        run = store.get_run(self.conn, self.run_id)
        if run is None or str(self.settings.get("relaunch.stuck", "off")) != "restart":
            return
        _tell_run(self.conn, run, self.row, comms=self.comms, current=self.settings)


def restart(conn: Any, row: store.LaunchRow, session_id: str, *,
            reading: Any | None = None, cache: Any = job.LOOK,
            slots_api: Any = job.LOOK, sessions: Any = job.LOOK,
            comms: Any = job.LOOK,
            current: Mapping[str, Any] | None = None,
            env: Mapping[str, str] | None = None,
            now: float | None = None) -> store.Run | None:
    """Start one eligible outside relaunch for a stuck session.

    The same gate serves the first stuck mark and both held-run retry paths. It spaces
    runs by ``RETRY_S`` for a session id, retries only a held end, and keeps a not-up
    chain closed until cache records a later model request. An ``answered`` hold ends
    only its stuck stretch: a model request after that run began starts a fresh stretch.
    """
    from . import relaunch, settings as launcher_settings, stuck

    found_settings = launcher_settings.current() if current is None else current
    if str(found_settings.get("relaunch.stuck", "off")) != "restart":
        return None
    moment = datetime.now(timezone.utc).timestamp() if now is None else float(now)
    found = reading if reading is not None else stuck.read(
        conn, row, session_id, cache=stuck.LOOK if cache is job.LOOK else cache,
        env=env, now=moment)
    if not getattr(found, "stuck", False):
        return None

    runs = _outside_runs(conn, row, session_id=session_id)
    chain_runs = _outside_runs(conn, row)
    latest = runs[0] if runs else None
    if any(moment - store.parse_time(run.created_at).timestamp() < RETRY_S
           for run in runs):
        return None
    last_not_up = next((run for run in chain_runs if _not_up(conn, run)), None)
    if (last_not_up is not None
            and not _request_after(conn, row, session_id, last_not_up, found,
                                   cache=cache, now=moment)):
        return None
    if latest is not None:
        blocked = latest.open or latest.outcome != "held"
        if latest.outcome == "held" and latest.word == "answered":
            newest = getattr(found, "newest_request_at", None)
            blocked = (newest is None
                       or float(newest) <= store.parse_time(latest.created_at).timestamp())
        if blocked:
            if _not_up(conn, latest) and last_not_up == latest:
                pass
            else:
                return None

    api = slots.api() if slots_api is job.LOOK else slots_api
    handoff = relaunch.prepare_outside_handoff(
        conn, row, session_id,
        stopped_at=getattr(found.inputs[-1], "at", None) if found.inputs else None,
        sessions=relaunch.LOOK if sessions is job.LOOK else sessions,
        env=env)
    run_id = store.new_run_id()
    input_run = store.get_run(conn, found.inputs[-1].run_id) if found.inputs else None
    at = store.stamp(datetime.fromtimestamp(moment, timezone.utc))
    try:
        run = store.insert_run(
            conn, kind="relaunch", mode="outside", request_id=row.request_id,
            session_id=session_id, by=store.LAUNCHER,
            handoff_path=None if handoff is None else str(handoff), slot=row.slot,
            pane_id=row.pane_id,
            turn_number=None if input_run is None else input_run.turn_number,
            job=f"slots:{job.job_name('relaunch', run_id)}",
            gone=lambda name: job.gone(name, slots_api=api), at=at, run_id=run_id)
    except store.RunOpen as open_exc:
        with store._writing(conn):  # noqa: SLF001 -- a refusal row, ended at once
            held = store._insert_run(  # noqa: SLF001 -- a refusal row, ended at once
                conn, kind="relaunch", mode="outside", request_id=row.request_id,
                session_id=session_id, by=store.LAUNCHER, state="ended",
                job=None, handoff_path=None if handoff is None else str(handoff),
                slot=row.slot, pane_id=row.pane_id,
                turn_number=None if input_run is None else input_run.turn_number,
                repair_of=None, crossing_key=None, at=at, run_id=store.new_run_id())
            conn.execute(
                "UPDATE runs SET outcome = ?, word = ?, detail = ? WHERE run_id = ?",
                ("held", "busy", store.cut(str(open_exc)), held.run_id))
        ended = store.get_run(conn, held.run_id)
        if ended is not None:
            found_comms = _comms_api() if comms is job.LOOK else comms
            _tell_run(conn, ended, row, comms=found_comms, current=found_settings)
        return None
    relaunch.start_job(conn, run, "relaunch", api,
                       dict(os.environ if env is None else env))
    return store.get_run(conn, run.run_id)


def watch_runs(conn: Any, *, cache: Any = job.LOOK, comms: Any = job.LOOK,
               slots_api: Any = job.LOOK, sessions: Any = job.LOOK,
               current: Mapping[str, Any] | None = None,
               env: Mapping[str, str] | None = None,
               now: float | None = None) -> tuple[str, ...]:
    """End stale or overdue outside runs, tell them, then retry eligible holds."""
    from . import settings as launcher_settings

    found_settings = launcher_settings.current() if current is None else current
    if str(found_settings.get("relaunch.stuck", "off")) != "restart":
        return ()
    moment = datetime.now(timezone.utc).timestamp() if now is None else float(now)
    api = slots.api() if slots_api is job.LOOK else slots_api
    found_comms = _comms_api() if comms is job.LOOK else comms
    keyed = callable(getattr(found_comms, "tell", None))
    changed: list[str] = []
    when = datetime.fromtimestamp(moment, timezone.utc)
    at = store.stamp(when)
    for run in store.runs(conn):
        if run.kind != "relaunch" or run.mode != "outside":
            continue
        if not run.open:
            if keyed and _watch_notice_owed(conn, run):
                _tell_watch_end(conn, run, comms=found_comms, current=found_settings,
                                retry=True)
            continue
        age_s = moment - store.parse_time(run.created_at).timestamp()
        if store.run_stale(run, lambda name: job.gone(name, slots_api=api), when):
            word, detail = store.JOB_GONE[1], "the outside relaunch job is gone"
        elif age_s > OVERDUE_S:
            word, detail = "overdue", "the outside relaunch stayed open past 15 minutes"
        else:
            continue
        with store.writing(conn):
            if not store.end_run(conn, run.run_id, "error", word=word, detail=detail, at=at):
                continue
            event = {"outcome": "error", "word": word, "detail": detail}
            if keyed:
                event["watch_notice"] = "owed"
            store.add_run_event(conn, run.run_id, "ended", event, at=at)
        ended = store.get_run(conn, run.run_id)
        if ended is not None:
            if keyed:
                _tell_watch_end(conn, ended, comms=found_comms, current=found_settings,
                                retry=False)
            else:
                _tell_run(conn, ended, store.get(conn, run.request_id), comms=found_comms,
                          current=found_settings)
            changed.append(run.run_id)

    latest: dict[tuple[str, str], store.Run] = {}
    for run in store.runs(conn):
        if run.kind == "relaunch" and run.mode == "outside":
            latest.setdefault((run.request_id, run.session_id), run)
    for run in latest.values():
        if run.open or run.outcome != "held":
            continue
        row = store.get(conn, run.request_id)
        if row is None:
            continue
        started = restart(conn, row, run.session_id, cache=cache, slots_api=api,
                          sessions=sessions, comms=found_comms,
                          current=found_settings, env=env, now=moment)
        if started is not None:
            changed.append(started.run_id)
    return tuple(changed)


def _watch_notice_owed(conn: Any, run: store.Run) -> bool:
    """Whether the watch ended this run and has yet to finish telling it."""
    if run.outcome != "error" or run.word not in (store.JOB_GONE[1], "overdue"):
        return False
    events = store.run_events(conn, run.run_id)
    return any(e.kind == "ended" and e.detail.get("watch_notice") for e in events) \
        and not any(e.kind == "watch-notice-done" for e in events)


def _tell_watch_end(conn: Any, run: store.Run, *, comms: Any,
                    current: Mapping[str, Any], retry: bool) -> None:
    retry_told = getattr(comms, "retry_told", None)
    if retry and callable(retry_told):
        try:
            retry_told(notices.MODULE, prefix=("error", run.run_id))
        except Exception:  # noqa: BLE001 -- try the keyed tells below
            pass
    _tell_run(conn, run, store.get(conn, run.request_id), comms=comms, current=current)
    store.add_run_event(conn, run.run_id, "watch-notice-done", {})


def _outside_runs(conn: Any, row: store.LaunchRow, *,
                  session_id: str | None = None) -> list[store.Run]:
    found = [run for request_id in store.chain(conn, row.request_id)
             for run in store.runs(conn, request_id=request_id)
             if run.kind == "relaunch" and run.mode == "outside"
             and (session_id is None or run.session_id == session_id)]
    return sorted(found, key=lambda run: (run.created_at, run.run_id), reverse=True)


def _request_after(conn: Any, row: store.LaunchRow, session_id: str,
                   run: store.Run, reading: Any, *, cache: Any,
                   now: float) -> bool:
    api = _cache_api() if cache is job.LOOK else cache
    read = getattr(api, "last_requests", None)
    if not callable(read):
        return False
    cutoff = store.parse_time(run.updated_at).timestamp()
    ids = {session_id}
    request_ids = set(store.chain(conn, row.request_id))
    if run.new_request_id:
        request_ids.add(run.new_request_id)
    for request_id in request_ids:
        launch = store.get(conn, request_id)
        if launch is not None and launch.session_id:
            ids.add(launch.session_id)
        ids.update(sid for sid, _source in store.session_ids(conn, request_id))
    root = recycle.claude_projects(api, row)
    for sid in ids:
        if sid == session_id and getattr(reading, "kind", None) == "read":
            newest = getattr(reading, "newest_request_at", None)
        else:
            options: dict[str, object] = {"now": now}
            if root is not None:
                options["projects_root"] = root
            try:
                answer = read(row.harness, sid, **options)
            except Exception:  # noqa: BLE001 -- an unread request cannot reopen the chain
                continue
            newest = (getattr(answer, "newest_at", None)
                      if getattr(answer, "kind", None) == "read" else None)
        if newest is not None and float(newest) > cutoff:
            return True
    return False


def _came_up(conn: Any, run: store.Run) -> bool:
    if run.outcome != "relaunched" or run.word or not run.new_request_id:
        return False
    row = store.get(conn, run.new_request_id)
    return row is not None and row.state == "first-sent" and row.reason != "unconfirmed"


def _not_up(conn: Any, run: store.Run) -> bool:
    if run.kind != "relaunch" or run.mode != "outside" or run.open:
        return False
    if run.outcome == "error" and run.word in (store.JOB_GONE[1], "overdue"):
        return True
    events = store.run_events(conn, run.run_id)
    return any(event.kind == "close" for event in events) and not _came_up(conn, run)


def _tell_run(conn: Any, run: store.Run, row: store.LaunchRow | None, *,
              comms: Any, current: Mapping[str, Any]) -> None:
    if run.outcome == "held":
        if run.word == "answered":
            return
        outcome = "held"
        key = (outcome, run.word or "held", run.session_id)
        body = held_text(run, row)
        ring_line = _held_ring(row)
    elif _not_up(conn, run):
        outcome = run.outcome or "error"
        key = (outcome, run.run_id)
        body = not_up_text(conn, run, row)
        ring_line = _not_up_ring(row)
    else:
        return
    fallback = str(current.get("relaunch.fallback", "") or "")
    _tell_agents(conn, run, row, outcome, key, body, comms=comms, fallback=fallback)
    notices.tell_operator(conn, run, outcome, key, body, ring_line,
                          comms=comms, ring=True)


def _tell_agents(conn: Any, run: store.Run, row: store.LaunchRow | None,
                 outcome: str, key: tuple[str, ...], body: str, *,
                 comms: Any, fallback: str) -> None:
    call = getattr(comms, "tell", None)
    if not callable(call):
        notices.notify(conn, run, row, outcome, comms=comms, fallback=fallback,
                       body=body, operator_fallback=False)
        return
    to, _left_out = notices.awake_recipients(conn, run, row, comms)
    if fallback.strip() and fallback.strip() not in to:
        to.append(fallback.strip())
    agent_key = (*key, "agents")
    try:
        told = call(notices.MODULE, notices.SENDER, agent_key, to, body, split=True,
                    retry_reserved=True, why_nobody="no awake agent recipient")
    except Exception as exc:  # noqa: BLE001 -- the run keeps the failed tell
        store.add_run_event(conn, run.run_id, "notice",
                            {"key": list(key), "verdict": "failed",
                             "why": _words(exc), "text": body})
        return
    state = str(getattr(told, "state", None) or "sent")
    store.add_run_event(conn, run.run_id, "notice",
                        {"key": list(key), "verdict": state, "text": body})


def held_text(run: store.Run, row: store.LaunchRow | None) -> str:
    """The held outside close notice."""
    identity = row.identity if row is not None and row.identity else "unnamed"
    slot = f", slot {row.slot}" if row is not None and row.slot else ""
    why = run.detail or run.word or "no reason was recorded"
    look = (f"attach to slot {row.slot}, or " if row is not None and row.slot else "")
    return (f"Moxi launcher: session {run.session_id} ({identity}{slot}) has stopped "
            f"taking input, and the launcher did not close it: {why}. It tries again at "
            "most every 5 minutes while the session stays stuck; you get this message "
            f"once for this reason. To look: {look}run moxi launcher show "
            f"{run.session_id}.")


def not_up_text(conn: Any, run: store.Run, row: store.LaunchRow | None) -> str:
    """The outside relaunch notice when the replacement did not come up."""
    identity = row.identity if row is not None and row.identity else "unnamed"
    slot = f", slot {row.slot}" if row is not None and row.slot else ""
    close = next((event for event in store.run_events(conn, run.run_id)
                  if event.kind == "close"), None)
    stopped = times.clock(store.parse_time(close.at if close is not None
                                           else run.created_at).timestamp())
    detail = run.detail or run.word or "no detail was recorded"
    if run.word == "close-failed":
        return (f"Moxi launcher: session {run.session_id} ({identity}{slot}) stopped "
                f"taking input at {stopped}. The launcher tried to close it, but its "
                f"process would not end: {detail}. Nothing more will be tried until a "
                "session of this launch makes a request. To look: "
                f"{_look(row)}run moxi launcher show {run.session_id}.")
    handoff = run.handoff_path or "no handoff"
    action = (f"closed it and relaunched it from {handoff}"
              if close is not None else
              "started an outside relaunch job, which stopped before recording a close")
    return (f"Moxi launcher: session {run.session_id} ({identity}{slot}) stopped taking "
            f"input at {stopped}, so the launcher {action}, but the relaunch did not "
            f"come up: {run.outcome or 'error'}: {detail}. Nothing more will be tried "
            "until a session of this launch makes a request. To look: "
            f"{_look(row)}run moxi launcher relaunch --status {run.run_id}.")


def _look(row: store.LaunchRow | None) -> str:
    return f"attach to slot {row.slot}, or " if row is not None and row.slot else ""


def _held_ring(row: store.LaunchRow | None) -> str:
    identity = row.identity if row is not None and row.identity else "a session"
    slot = f" in slot {row.slot}" if row is not None and row.slot else ""
    return (f"Moxi launcher: {identity}{slot} is stuck and was not closed; details in "
            "your comms mail")[:120]


def _not_up_ring(row: store.LaunchRow | None) -> str:
    identity = row.identity if row is not None and row.identity else "a session"
    slot = f" in slot {row.slot}" if row is not None and row.slot else ""
    return (f"Moxi launcher: {identity}'s relaunch{slot} did not come up; details in "
            "your comms mail")[:120]


def _cache_api() -> Any | None:
    if not modules.available("cache"):
        return None
    found = modules.load("cache", interface=1)
    return found.api if found.ok else None


def _comms_api() -> Any | None:
    from . import presets

    return presets.comms_api()


def _bounded_read(call: Callable[[], Any], timeout_s: float) -> Any:
    """Return one read within ``timeout_s``, or raise when it did not answer.

    The read-only worker is a daemon because an OS client may outlast its advertised
    bound.  It can finish later, but it cannot keep the job alive or change the slot.
    """
    answer: list[Any] = []
    failure: list[BaseException] = []
    done = threading.Event()

    def read() -> None:
        try:
            answer.append(call())
        except BaseException as exc:  # noqa: BLE001 -- carried to the job thread
            failure.append(exc)
        finally:
            done.set()

    threading.Thread(target=read, name="launcher-outside-read", daemon=True).start()
    if not done.wait(timeout_s):
        raise TimeoutError(f"the read did not answer within {timeout_s:g} s")
    if failure:
        raise failure[0]
    return answer[0]


def _identity(item: proc.ProcId) -> dict[str, object]:
    return {"pid": item.pid, "started": item.started}


def _words(exc: BaseException) -> str:
    return str(exc) or type(exc).__name__


__all__ = [
    # keep-sorted start
    "CLOSE_GRACE_S",
    "CloseResult",
    "DESCENDANT_POLL_S",
    "EndedProcess",
    "OVERDUE_S",
    "OutsideJob",
    "PANE_END_S",
    "PANE_READ_S",
    "ProcessTreeUnreadable",
    "RETRY_S",
    "SUBAGENT_RECENT_S",
    "close_process",
    "descendants",
    "held_text",
    "not_up_text",
    "restart",
    "watch_runs",
    # keep-sorted end
]
