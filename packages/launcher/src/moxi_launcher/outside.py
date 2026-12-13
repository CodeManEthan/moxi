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
from typing import Any

from moxi import modules, proc, times

from . import job, quiet, recycle, slots, store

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
        if self.platform == "win32" or os.name == "nt":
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
        """Held and not-up tells are enabled with the restart setting in the later stage."""


def _cache_api() -> Any | None:
    if not modules.available("cache"):
        return None
    found = modules.load("cache", interface=1)
    return found.api if found.ok else None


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
    "OutsideJob",
    "PANE_END_S",
    "PANE_READ_S",
    "ProcessTreeUnreadable",
    "SUBAGENT_RECENT_S",
    "close_process",
    "descendants",
    # keep-sorted end
]
