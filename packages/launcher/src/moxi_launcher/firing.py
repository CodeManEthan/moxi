"""A child's firing and its ends: the detached process that launches a child its parent's
prompt fired, and the one path that ends a child.

    start(job)                     # spawn `moxi launcher fire INVOCATION`, at once
    fire(invocation)               # fire INVOCATION: the detached process's work
    end_child(row)                 # end-child REQUEST_ID: revoke its grant, exit it

**A firing** belongs to one invocation, the id the parent's `prompt` row minted
(`listen_children`) and turns registered with the parent's endpoint. The row writes the
firing's `Job` to `STATE/fires/<invocation>.json` and starts this process, so it answers
turns at once. The process, its output appended to `STATE/runs/<invocation>.log`:

1. finds the parent's endpoint through turns, and launches nothing when the parent has
   gone (its endpoint logs its open invocations `parent-gone` as it ends);
2. ends each earlier child of the same name for this parent (`children_of`): it waits
   while the earlier child's invocation is in flight, at most the flight bound, so ending
   it never cuts a report that was accepted, then ends it (`end_child`), which revokes its
   granted sender before this firing's launch asks for its own. An earlier child still
   running once it was ended tells the parent `launch-failed`, and nothing launches
   beside it. A session child with `lifetime = "with-parent"` that still runs is not
   ended: it takes this firing as its next turn (step 4);
3. builds the brief (`children.build_brief`): a builder's None tells the parent
   `declined`, a builder that raises or overruns `launch-failed`. A fork whose preset
   sets `parent_instructions` or `parent_reminder` carries, in its copy of the
   conversation, text addressed to the main agent about this child, so its first turn
   ends with its `fork_notice`, or `SELF_NOTICE` when that is empty: that text is about
   the fork itself. A fork that sets only `fork_notice` ends its first turn with it too;
4. launches the child (`launch_child`): a child reporting to its parent is granted its
   sender by comms for the new launch, and the fork of the parent goes into the first
   place of its `target` list that runs here (a slot, else headless) with the brief as
   its first turn, turns' report duty (the invocation and the grant) among
   its stamps and the child mark on its row. It tells the parent `launched` with the
   launch's request id and the child's session id; a launch that raises tells
   `launch-failed`, its grant revoked;
5. ends what it launched when the parent has gone or the invocation had already ended by
   then;
6. for a brief in two parts, once the parent took the launch, builds the rest within the
   brief's bound (`children.later_text`) and appends it to the child's feed as a `brief`
   entry bound to this invocation (`feed.append_brief`), which the feeder steers into
   the child's open turn.

A brief comes in two parts only for a child that takes later entries through its feed
(`refire = "feed"`, `lifetime = "until-report"`) and starts a new launch: its firing
sets `later_ok` in the builder's facts, so the child starts on the brief's first text
without waiting for the rest.

A child that lives with its parent and still runs gets the brief through turns as its
next turn (`hand_later`), carrying this firing's invocation: its endpoint puts the report
duty line ahead of the brief and moves the duty to the new invocation when that turn
starts, so the earlier invocation runs to its own end first. The parent is told
`launched` with the running child's launch and session; a hand-in turns refuses tells
`launch-failed`. A child whose endpoint can't be reached is ended and a new one launched.

**A child fired by name** (`fire_one`, `moxi launcher child NAME`) is one of the
children on the caller's own launch row, so a child whose own preset turns children on
fires them from inside itself, and they report to it. An ask of a child that lives until
its report never ends a running one: it goes through the child's feed, and registers
with turns' `keep_open` (`register_firing`), so while an earlier invocation of the child
is `open` or `in-flight` turns registers nothing, and the ask waits at the front of the
feed's queue for that fork (`feed.hand_back`). Each such firing is noted in
`STATE/fired/<request id>.jsonl`, and `wait_children` (`moxi launcher child --wait`) reads
those notes back: it waits until the newest firing of each child has reported or ended,
or its bound passes, and gives each child's state (`WAIT_STATES`); an ask queued for the
running fork, noted `queued`, reads `queued` and is not waited on. A firing at a prompt
that a status line reads (`listen_status.noted`) is noted there too, marked `prompted`;
the wait leaves those out.

**A child's slot list** (`slot = [18, 19]`) is settled at its launch: the first of them
that is free (`free_slot`), or the launch fails naming them.

Each word to the parent is a turns call naming the parent by its session id. turns
registers the invocation once every `prompt` row has answered, which may come after this
process's first word; a call answered `unknown` is asked again until the launch bound the
row named has passed.

**Ending a child** (`end_child`) is one path, whatever noticed the end: the child's
granted sender is revoked (comms' `revoke_grant`, when comms offers it), then the
launcher's `exit_session` ends the session without waiting for its turn to become quiet.
A launch already ended is left as it is. Revoking first frees the child's name for a
newer firing even while the earlier child's turn still runs. A child whose exit is held,
because its turn still runs, gets the `child.end_grace_s` setting's grace: its exit is
asked again within it, and once it is over its recorded process tree is ended with the
core's tree ender. A headless child has no terminal to exit: one that claimed its turns
endpoint gets the same grace to end on its own, and one that never claimed it is ended
through its process tree at once. The
sweep for children whose parent's endpoint crashed (`end_orphaned_children`) starts one
detached end per child, so the grace holds up no caller.

The detached end a child's turn starts while turns says its report is still on its way
(`listen_children.turn`) first waits (`wait_for_report`): it asks the parent's endpoint
for the child's invocation every `REPORT_POLL_S` and ends the child once it reads ended or
unknown, or once its deadline (the child's `report_grace_s` after the turn's end) passes.
The grant is revoked only then, so a report posted meanwhile still reaches the parent.
"""

from __future__ import annotations

import contextlib
import inspect
import json
import logging
import os
import time
import uuid
from collections.abc import Callable, Mapping, Sequence
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from moxi import paths, proc
from moxi.paths import Layout

from . import children, first, store
from .first import MODULE

log = logging.getLogger("moxi.launcher.firing")

#: Where a firing's job waits for its process, under the launcher's state folder.
JOBS = "fires"
#: Where each launch's firings by name are noted, one file a launch.
FIRED = "fired"
#: How long `moxi launcher child --wait` waits at most, by default, in seconds.
WAIT_S = 300.0
#: A child's state as the wait gives it: fired (no launch yet), running, reported, ended,
#: or queued (its ask waits for the fork already running).
WAIT_STATES = ("fired", "running", "reported", "ended", "queued")
#: The wait's state for an ask queued for the running fork.
QUEUED = "queued"
#: turns' answer to a registration with `keep_open` while the child still owes a report.
OWED = "owed"
#: The invocation ends that mean the child's report came.
_REPORTED_ENDS = ("passed", "nothing-found")
#: How often a word answered `unknown`, or a report in flight, is asked again, in seconds.
STEP_S = 0.1
#: How often the end of a child whose report is on its way asks the parent's endpoint
#: for its invocation, in seconds (`wait_for_report`).
REPORT_POLL_S = 0.5
#: The ends this process tells.
DECLINED, LAUNCH_FAILED = "declined", "launch-failed"
#: The lifetime whose child ends with its report.
UNTIL_REPORT = "until-report"
#: Who this process says it is in the parent's log.
BY = "launcher"
#: comms' interface that grants senders.
GRANTS_INTERFACE = 4
#: The setting that bounds how long a child still in its turn gets to end.
END_GRACE_KEY = "child.end_grace_s"
#: How often a held child's exit is asked again within its grace, in seconds: each ask
#: writes one row in the exit log.
HELD_STEP_S = 3.0
#: `end_child`'s outcome for another act open on the launch, and for a child whose
#: process tree was ended once its grace was over.
RUN_OPEN, FORCED = "run-open", "forced"
#: The outcomes that are asked again within the grace.
ASK_AGAIN = ("held", RUN_OPEN)
#: The lifetime whose child takes each later firing as a turn of its own.
WITH_PARENT = "with-parent"
#: The general line a fork's first turn ends with when its parent was told about it
#: and its preset sets no `fork_notice`: the fork reads, in its copy of the
#: conversation, what the main agent was told to ask it.
SELF_NOTICE = "You are {name}. Don't call {name}; do that work yourself."


def self_notice(child: Mapping[str, Any], name: str) -> str | None:
    """The line a fork child's (`start = "fork"`) first turn ends with, or None. A fork
    whose preset sets `fork_notice`, `parent_instructions` or `parent_reminder` gets its
    `fork_notice` as written, else `SELF_NOTICE` naming it."""
    if str(child.get("start") or "fork") != "fork":
        return None
    own = str(child.get("fork_notice") or "")
    if not own and not child.get("parent_instructions") \
            and not child.get("parent_reminder"):
        return None
    return own or SELF_NOTICE.format(name=name)


@dataclass(frozen=True)
class Job:
    """One firing: its `invocation`; the parent's session id (`parent`) and launch request
    id (`parent_request`), harness and folder; the prompt's text; the child as the parent's
    launch row records it (`children.Child.as_json`); the launch bound `launch_s`; turns'
    flight bound `flight_s`; and `failed`, a reason the row found at the trigger, which
    makes the firing tell `launch-failed` and launch nothing."""

    invocation: str
    parent: str
    parent_request: str
    harness: str
    cwd: str
    prompt: str
    child: Mapping[str, Any]
    launch_s: float
    flight_s: float
    #: The request API the parent's prompt event named, used when its Pi session file
    #: holds no completed request yet.
    api: str | None = None
    failed: str | None = None
    #: The parent's recent turns for a fresh child that asks for them, oldest first,
    #: each a `(prompt, answer)` pair or a mapping with `prompt` and `answer`.
    recent_turns: tuple = ()
    #: What started this firing: a person's prompt or the main agent's ask.
    source: str = "prompt"
    #: Whether a prompt firing is recorded for a visible child status line.
    note_prompted: bool = False

    @property
    def name(self) -> str:
        return str(self.child.get("name") or self.child.get("preset"))


@dataclass(frozen=True)
class Launched:
    """A child's launch: its request id and the child's session id when known."""

    request_id: str
    session_id: str | None = None
    warning: str | None = None


class LaunchFailed(Exception):
    """A child's launch failed, with the reason."""


def job_path(invocation: str, env: Mapping[str, str] | None = None) -> Path:
    return Layout(MODULE).state_dir(env) / JOBS / f"{invocation}.json"


def run_log(invocation: str, env: Mapping[str, str] | None = None) -> Path:
    """A firing's log, `STATE/runs/<invocation>.log`."""
    return Layout(MODULE).state_dir(env) / "runs" / f"{invocation}.log"


def write_job(job: Job, env: Mapping[str, str] | None = None) -> Path:
    from moxi import files

    path = job_path(job.invocation, env)
    data = asdict(job)
    data["child"] = dict(job.child)
    files.atomic_write(path, json.dumps(data))
    return path


def read_job(invocation: str, env: Mapping[str, str] | None = None) -> Job:
    """The firing's job, removed from the state folder as it is read. Raises `OSError` or
    `ValueError` when there is none or it can't be read."""
    path = job_path(invocation, env)
    raw = json.loads(path.read_text(encoding="utf-8"))
    path.unlink(missing_ok=True)
    if isinstance(raw.get("recent_turns"), list):
        raw["recent_turns"] = tuple(
            tuple(t) if isinstance(t, list) else t for t in raw["recent_turns"])
    return Job(**raw)


def process_env(env: Mapping[str, str]) -> dict[str, str]:
    """The environment a firing's process gets: the session's, less the launcher's stamps,
    which name the parent's launch and not this process's."""
    from .listeners import RELAUNCH_ENV, REQUEST_ENV

    return {k: v for k, v in env.items() if k not in (REQUEST_ENV, RELAUNCH_ENV)}


def start(job: Job, *, env: Mapping[str, str] | None = None,
          spawn: Callable[..., Any] = proc.spawn) -> None:
    """Write the firing's job and start `moxi launcher fire INVOCATION`, detached; returns
    at once. Raises `OSError` when the job can't be written or the process can't start."""
    whole = process_env(os.environ if env is None else env)
    write_job(job, whole)
    spawn([str(paths.script("moxi")), "launcher", "fire", job.invocation], detached=True,
          output=run_log(job.invocation, whole), env=whole)


def start_end(row: store.LaunchRow, *, env: Mapping[str, str] | None = None,
              report_deadline: float | None = None,
              spawn: Callable[..., Any] = proc.spawn) -> None:
    """Start `moxi launcher end-child REQUEST_ID` for the child launch `row`, detached;
    returns at once. With `report_deadline` (a Unix time in seconds) the process first
    waits for the child's report to reach its parent (`wait_for_report`), at most until
    then. Raises `OSError` when the process can't start."""
    from . import first

    whole = process_env(os.environ if env is None else env)
    argv = [str(paths.script("moxi")), "launcher", "end-child", row.request_id]
    if report_deadline is not None:
        argv += ["--report-deadline", repr(float(report_deadline))]
    spawn(argv, detached=True, output=first.run_log(row.request_id, whole), env=whole)


# -- the parent ---------------------------------------------------------------------------


def _turns(turns: Any) -> Any:
    from . import first

    return first.turns_api(quiet=True) if turns is None else turns


def tell(turns: Any, parent: str, call: Callable[[Any], dict], *, deadline: float,
         clock: Callable[[], float] = time.monotonic,
         sleep: Callable[[float], None] = time.sleep) -> dict | None:
    """Make one turns call on the parent's endpoint: its answer, asked again while it
    reads `unknown` until `deadline` on `clock`; None when the parent's endpoint is gone
    or never answered."""
    answer: dict | None = None
    while True:
        try:
            session_obj = turns.find(session_id=parent)
        except Exception as exc:  # noqa: BLE001 -- an endpoint that can't be read is gone
            log.info("firing.parent-unread parent=%s: %s", parent, exc)
            session_obj = None
        if session_obj is None:
            return answer
        try:
            answer = call(session_obj)
        except Exception as exc:  # noqa: BLE001 -- asked again until the deadline
            log.info("firing.call-failed parent=%s: %s", parent, exc)
            answer = None
        finally:
            closer = getattr(session_obj, "close", None)
            if closer is not None:
                closer()
        if answer is not None and answer.get("state") != "unknown":
            return answer
        if clock() >= deadline:
            return answer
        sleep(STEP_S)


def _end_word(turns: Any, job: Job, end: str, reason: str | None, *, deadline: float,
              clock, sleep) -> None:
    answer = tell(turns, job.parent, lambda s: s.report_ended(job.invocation, end, reason,
                                                              by=BY),
                  deadline=deadline, clock=clock, sleep=sleep)
    log.info("firing.%s invocation=%s child=%s reason=%s answer=%s", end, job.invocation,
             job.name, reason, answer)


def _warning_word(turns: Any, job: Job, line: str, *, deadline: float,
                  clock, sleep) -> None:
    """Put one warning line into the parent's running turn, or its next input when the
    turn is not open, and record the same line in the firing log."""
    def hand(session_obj) -> dict:
        try:
            delivery = session_obj.steer(line, by=BY)
        except Exception:  # noqa: BLE001 -- an idle parent takes the line as its next input
            delivery = session_obj.deliver(line, by=BY)
        else:
            wait_started = getattr(delivery, "wait_started", None)
            if wait_started is not None:
                try:
                    result = wait_started(0.0)
                except TimeoutError:
                    pass  # the steer was admitted and waits for the harness to take it
                else:
                    if getattr(result, "KIND", None) == "refused":
                        delivery = session_obj.deliver(line, by=BY)
        return {"state": "warned", "delivery": getattr(delivery, "id", None)}

    answer = tell(turns, job.parent, hand, deadline=deadline, clock=clock, sleep=sleep)
    log.warning("firing.warning invocation=%s child=%s line=%s answer=%s",
                job.invocation, job.name, line, answer)


# -- the child ----------------------------------------------------------------------------


def duty_of(row: store.LaunchRow, turns: Any = None) -> dict:
    """The report duty a child launch was stamped with (turns' `REPORT_ENV`, read from the
    row's recorded environment), or {} when it has none or it can't be read."""
    name = getattr(_turns(turns), "REPORT_ENV", None)
    try:
        raw = row.env.get(name) if name else None
        found = json.loads(raw) if raw else {}
    except (ValueError, TypeError, AttributeError):
        return {}
    return found if isinstance(found, dict) else {}


def revoke_grant(row: store.LaunchRow, *, turns: Any = None,
                 comms: Any = None) -> bool:
    """Revoke the granted sender of the child launch `row` through comms'
    `revoke_grant(grant id)`. False when the row holds no grant, comms can't be loaded or
    offers no `revoke_grant`, or the call raised; each logged."""
    grant = duty_of(row, turns).get("grant")
    if not grant:
        return False
    revoke = getattr(_comms(comms), "revoke_grant", None)
    if revoke is None:
        log.warning("firing.revoke-unavailable launch=%s grant=%s: comms offers no "
                    "revoke_grant; its sweep revokes the grant", row.request_id, grant)
        return False
    try:
        revoke(str(grant))
    except Exception as exc:  # noqa: BLE001 -- logged; comms' sweep revokes it
        log.warning("firing.revoke-failed launch=%s grant=%s: %s", row.request_id, grant,
                    exc)
        return False
    log.info("firing.revoked launch=%s grant=%s", row.request_id, grant)
    return True


def end_child(row: store.LaunchRow, *, turns: Any = None, comms: Any = None,
              exit_session: Callable[..., Any] | None = None,
              grace_s: float | None = None,
              clock: Callable[[], float] = time.monotonic,
              sleep: Callable[[float], None] = time.sleep) -> str:
    """End the child launch `row`: revoke its granted sender, then exit its session
    without waiting for its turn to become quiet. A child that has not claimed a turns
    endpoint is ended through its recorded process tree (`moxi.proc.end_tree`) at once;
    one in a slot with no process to end is asked to exit all the same.

    A grace of `grace_s` seconds (the `child.end_grace_s` setting when None) bounds the
    rest. A headless child that claimed its endpoint has no terminal to exit: it is left
    to end on its own, asked whether it still runs every `HELD_STEP_S`. A slot child
    whose exit is held (its turn still runs) is asked again every `HELD_STEP_S`; one
    whose exit was taken but whose process still runs is waited for. A child still
    running when the grace is over has its recorded process tree ended (`forced`).
    Returns the exit's outcome (`exited` for a headless child that ended within its
    grace), or why nothing was exited (`not-launched`, `not-live`, ...). Never raises."""
    from . import exits, live, target
    from .catalog import Refused

    revoke_grant(row, turns=turns, comms=comms)
    if row.target == "headless":
        if not row.endpoint:
            return _end_tree(row)
        return _left_to_end(row, grace_s=grace_s, clock=clock, sleep=sleep)
    try:
        with contextlib.closing(store.connect(create=False)) as conn:
            known = store.session_ids(conn, row.request_id)
    except Exception:  # noqa: BLE001 -- the row's own id stands in
        known = []
    else:
        if not row.endpoint:
            ended = _end_tree(row)
            if ended in ("exited", "not-exited"):
                return ended
    sid = known[-1][0] if known else row.session_id
    if not sid:
        return "no-session-id"

    def ask() -> str:
        try:
            result = (exit_session or exits.exit_session)(sid, mode="child")
        except target.NotLaunched:
            return "not-launched"
        except Refused as exc:
            return getattr(exc, "code", None) or "refused"
        except store.RunOpen:
            return RUN_OPEN
        except Exception as exc:  # noqa: BLE001 -- logged; the grace's end ends it
            log.warning("firing.exit-failed launch=%s session=%s: %s", row.request_id,
                        sid, exc)
            return "failed"
        return str((getattr(result, "data", None) or {}).get("outcome") or "exited")

    deadline = clock() + (end_grace_s() if grace_s is None else max(0.0, grace_s))
    outcome = ask()
    while outcome != "exited" and live.alive(row):
        remaining = deadline - clock()
        if remaining <= 0:
            log.info("firing.end-grace-over launch=%s session=%s outcome=%s: ending its "
                     "process tree", row.request_id, sid, outcome)
            forced = _end_tree(row)
            return FORCED if forced == "exited" else forced
        sleep(min(HELD_STEP_S, remaining))
        if outcome in ASK_AGAIN:
            outcome = ask()
    return outcome


def _left_to_end(row: store.LaunchRow, *, grace_s: float | None,
                 clock: Callable[[], float],
                 sleep: Callable[[float], None]) -> str:
    """Wait up to the grace for the headless child launch `row` to end on its own, then
    end its recorded process tree (`forced`). Returns `exited` when it ended within the
    grace."""
    from . import live

    deadline = clock() + (end_grace_s() if grace_s is None else max(0.0, grace_s))
    while live.alive(row):
        remaining = deadline - clock()
        if remaining <= 0:
            log.info("firing.end-grace-over launch=%s target=headless: ending its process "
                     "tree", row.request_id)
            forced = _end_tree(row)
            return FORCED if forced == "exited" else forced
        sleep(min(HELD_STEP_S, remaining))
    return "exited"


def end_grace_s() -> float:
    """The `child.end_grace_s` setting, in seconds; its default when the launcher's
    config can't be read."""
    from . import settings

    try:
        value = settings.current()[END_GRACE_KEY]
    except Exception:  # noqa: BLE001 -- a config that can't be read keeps the default
        value = settings.schema().keys[END_GRACE_KEY].default
    return max(0.0, float(value))


def _end_tree(row: store.LaunchRow) -> str:
    """End the child launch `row`'s recorded process tree (`exits.end_process_tree`) and
    return the outcome, or why nothing was ended. Never raises."""
    from . import exits
    from .catalog import Refused

    try:
        with contextlib.closing(store.connect(create=False)) as conn:
            result = exits.end_process_tree(conn, row)
    except Refused as exc:
        return getattr(exc, "code", None) or "refused"
    except Exception as exc:  # noqa: BLE001 -- logged; its own end ends it
        log.warning("firing.end-failed launch=%s: %s", row.request_id, exc)
        return "failed"
    return str((result.data or {}).get("outcome") or "exited")


def orphaned_children(conn) -> list[store.LaunchRow]:
    """Live child launches whose parent endpoint has ended or is no longer recorded,
    newest first. Only the launches that may run with a parent are looked at
    (`store.candidates`), and only the live orphans' rows are read whole, in the same read
    transaction."""
    from . import live

    with store.read_together(conn):
        children = [one for one in store.candidates(conn) if one.child_of]
        is_alive = live.alive_now()
        found = []
        for child in children:
            if not is_alive(child):
                continue
            parent = store.resolve(conn, child.child_of)
            if parent is None or (parent.endpoint and store.endpoint_gone(parent.endpoint)):
                found.append(child.request_id)
        return store.rows_of(conn, found)


def end_orphaned_children(conn, *, ending: Callable[[store.LaunchRow], Any] | None = None) \
        -> list[tuple[store.LaunchRow, str]]:
    """End each live child whose parent endpoint is gone and return its outcome. Each is
    ended by its own detached `end-child` process (`start_end`) unless `ending` is given,
    so a child still in its turn holds no caller for its grace."""
    ending = ending or _start_end
    ended = []
    for row in orphaned_children(conn):
        outcome = str(ending(row))
        ended.append((row, outcome))
        log.info("firing.ended-orphan launch=%s parent=%s outcome=%s", row.request_id,
                 row.child_of, outcome)
    return ended


def _start_end(row: store.LaunchRow) -> str:
    """Start the detached end of the child launch `row`: `started`, or why it could not
    start."""
    try:
        start_end(row)
    except OSError as exc:
        log.warning("firing.end-not-started launch=%s: %s", row.request_id, exc)
        return "not-started"
    return "started"


def _comms(comms: Any) -> Any:
    """comms' API with granted senders, or None when comms can't be loaded here."""
    if comms is not None:
        return comms
    from moxi import modules

    found = modules.load("comms", interface=GRANTS_INTERFACE)
    return found.api if found.ok else None


def _grant(job: Job, parent_row: store.LaunchRow, request_id: str, comms: Any) -> str:
    """Ask comms for the child's granted sender: the parent's comms name may receive
    from it, under the child's name, for the launch `request_id`, unclaimed at most the
    launch bound. Raises `LaunchFailed` with comms' reason."""
    api = _comms(comms)
    grant_sender = getattr(api, "grant_sender", None)
    if grant_sender is None:
        raise LaunchFailed("comms here grants no senders, so the report can't reach "
                           "its parent")
    if not parent_row.identity:
        raise LaunchFailed("the session has no comms name for its report to reach")
    try:
        return str(grant_sender(parent_row.identity, job.name, request_id,
                                unclaimed_s=job.launch_s))
    except Exception as exc:  # noqa: BLE001 -- comms' refusal is the launch's reason
        raise LaunchFailed(str(exc) or type(exc).__name__) from exc


def _revoke(grant: str | None, comms: Any) -> None:
    """Revoke a grant made for a launch that then failed; logged, never raises."""
    if not grant:
        return
    revoke = getattr(_comms(comms), "revoke_grant", None)
    try:
        if revoke is not None:
            revoke(grant)
    except Exception as exc:  # noqa: BLE001 -- comms' sweep revokes it
        log.warning("firing.revoke-failed grant=%s: %s", grant, exc)


def _duty(turns: Any, job: Job, grant: str | None) -> dict[str, str]:
    """The child's stamps: turns' report duty (`REPORT_ENV`) when it reports to its
    parent, naming the first invocation and the grant; else none."""
    report = job.child.get("report") or {}
    if report.get("to") != "parent":
        return {}
    from . import feed

    await_by = (feed.BY[feed.REPLY]
                if job.source == feed.PROMPT
                and job.child.get("parent_replies") == "feed-and-wait" else None)
    duty = turns.Duty(child=job.name, parent=job.parent, invocation=job.invocation,
                      target="parent", grant=grant,
                      fields=tuple(str(f) for f in report.get("fields") or ()),
                      references=tuple(str(r) for r in report.get("references") or ()),
                      checklist=tuple(str(item) for item in report.get("checklist") or ()),
                      tries=int(report.get("tries") or 1),
                      nothing_found=str(report.get("nothing_found") or ""),
                      deliver_nothing_found=bool(report.get("deliver_nothing_found")),
                      await_by=await_by,
                      stream_findings=bool(report.get("stream_findings")),
                      group_by_topic=bool(report.get("group_by_topic")),
                      at_limit=str(report.get("at_limit") or "checked"))
    return {str(turns.REPORT_ENV): duty.stamp()}


def context_text(job: Job) -> str:
    """A fresh child's context: nothing, the firing prompt, or the recent turns (each
    prompt and answer, oldest first) followed by the firing prompt."""
    settings = job.child
    kind = str(settings.get("context") or "none")
    if kind == "prompt":
        return job.prompt
    if kind == "recent-turns":
        parts: list[str] = []
        for turn in recent_turns(job):
            if isinstance(turn, Mapping):
                prompt, answer = turn.get("prompt"), turn.get("answer")
            elif isinstance(turn, (list, tuple)) and len(turn) >= 2:
                prompt, answer = turn[0], turn[1]
            else:
                continue
            if prompt:
                parts.append(f"Person: {prompt}")
            if answer:
                parts.append(f"Agent: {answer}")
        if job.prompt:
            parts.append(f"Person: {job.prompt}")
        return "\n\n".join(parts)
    return ""


def recent_turns(job: Job) -> tuple:
    """The recent turns this child requested, sliced from the shared session read."""
    if str(job.child.get("context") or "none") != "recent-turns":
        return ()
    count = int(job.child.get("context_turns") or 3)
    return tuple(job.recent_turns or ())[-count:]


def first_turn(job: Job, brief: str) -> str:
    """A fresh child's first turn: its context ahead of its brief, under its heading."""
    context = context_text(job)
    if not context:
        return brief
    return f"Context from the session that started you:\n{context}\n\n{brief}"


def launch_subagent(job: Job, brief: str, *, turns: Any) -> Launched:
    """Launch the fired child as a subagent in its parent's session: turns' fork request
    named for the child, a fresh subagent when the child starts fresh, its round's
    answer checked by the parent's endpoint before it returns. Raises `LaunchFailed`."""
    if turns is None:
        raise LaunchFailed("turns can't be loaded, so no subagent can run")
    settings = job.child
    report = settings.get("report") or {}
    session_obj = turns.find(session_id=job.parent)
    if session_obj is None:
        raise LaunchFailed("the parent session is gone, so no subagent can run")
    try:
        spec = None
        if report.get("to") == "parent":
            spec = {"invocation": job.invocation, "child": job.name,
                    "fields": list(report.get("fields") or ()),
                    "references": list(report.get("references") or ()),
                    "tries": int(report.get("tries") or 1),
                    "nothing_found": str(report.get("nothing_found") or ""),
                    "deliver_nothing_found": bool(report.get("deliver_nothing_found")),
                    "cwd": job.cwd}
        fresh = str(settings.get("start") or "fork") == "fresh"
        text = first_turn(job, brief) if fresh else brief
        bound = float(settings.get("hold_cap_s") or settings.get("hold_s") or 120)
        from . import tool_limit

        entries = tool_limit.entries(children.tool_rows(settings),
                                     tool_limit.column("claude"))
        rows = settings.get("rows") or {}
        model = str(rows.get("model") or "") if fresh else ""
        delivery = session_obj.fork(text, by=BY, name=job.name, fresh=fresh, report=spec,
                                    round_timeout_s=bound,
                                    tools=tuple(entries) if entries else (),
                                    model=model or None)
        try:
            session_obj.launched(job.invocation, delivery.id)
        except Exception:  # noqa: BLE001 -- the fork runs; its end is told by its check
            log.info("firing.subagent-launched-tell-failed invocation=%s", job.invocation)
        ended = delivery.wait_ended(bound + job.launch_s)
        if ended is None:
            raise LaunchFailed(
                f"the subagent did not end within {bound + job.launch_s:g} s")
        outcome = type(ended).__name__
        if outcome == "Lost":
            raise LaunchFailed(str(getattr(ended, "reason", None) or "the subagent was lost"))
        if outcome == "Refused":
            raise LaunchFailed(str(getattr(ended, "reason", None)
                                   or "the subagent was refused"))
        return Launched(str(delivery.id), None)
    finally:
        closer = getattr(session_obj, "close", None)
        if closer is not None:
            closer()


def _end_failed_launch(result: Any, grant: str | None, turns: Any, comms: Any) -> None:
    """End a failed launch that left a process, or revoke its unused grant."""
    row = None
    if getattr(result, "pid", None) is not None:
        try:
            with contextlib.closing(store.connect(create=False)) as conn:
                row = store.get(conn, str(result.request_id))
        except Exception as exc:  # noqa: BLE001 -- the direct revoke remains available
            log.warning("firing.failed-launch-unreadable launch=%s: %s",
                        getattr(result, "request_id", None), exc)
    if row is None:
        _revoke(grant, comms)
        return
    outcome = end_child(row, turns=turns, comms=comms)
    log.info("firing.ended-failed-launch launch=%s outcome=%s", row.request_id, outcome)


def place(settings: Mapping[str, Any], harness: str) -> str | None:
    """Where a session child runs here: the first of its `target` list that can
    (`children.target_here`), slots asked whether they are installed and run here for
    `harness`."""
    from . import catalog, slots

    return children.target_here(
        settings, available=slots.links,
        conditions=lambda name: catalog.CONDITIONS[name](harness) is None)


def free_slot(numbers: Sequence[str], *, slots_api: Any = None) -> str:
    """The first of the slot `numbers` that is free, as the slot target judges one
    (`targets.Slot.check`): registered, and launchable or gone with no hold (made again
    at its start). A slot that is not registered, or can't be read, is not free. Raises
    `LaunchFailed` naming them all when none is. `slots_api` stands in for slots'."""
    from . import slots

    found_api = slots_api if slots_api is not None else slots.api()
    listed = ", ".join(str(n) for n in numbers)
    if found_api is None:
        raise LaunchFailed(f"slots can't be loaded here, so none of slots {listed} is free")
    for number in numbers:
        try:
            found = found_api.show(int(number))
        except Exception as exc:  # noqa: BLE001 -- a slot that can't be read is not free
            log.info("firing.slot-unread slot=%s: %s", number, exc)
            continue
        if found is None or getattr(found, "created", None) is None:
            continue
        if getattr(found, "launchable", False) or (
                getattr(found, "state", None) == "missing"
                and getattr(found, "hold", None) is None):
            return str(number)
    raise LaunchFailed(f"none of slots {listed} is free")


def with_free_slot(rows: Mapping[str, object], target: str, *,
                   slots_api: Any = None) -> dict[str, object]:
    """A child's `rows` with a `slot` list made one slot: the first free one
    (`free_slot`) when it launches into a slot (`target` "slot"), else dropped. Other
    rows, and a single `slot`, are kept. Raises `LaunchFailed` when none is free."""
    out = dict(rows)
    if isinstance(out.get(children.SLOT), list):
        if target == "slot":
            out[children.SLOT] = free_slot(out[children.SLOT], slots_api=slots_api)
        else:
            out.pop(children.SLOT)
    return out


def _pi_fork_api(job: Job, *, sessions: Any = None) -> str | None:
    """The API of a Pi parent's newest assistant request at the fork point, falling
    back to the prompt event's API for a first-prompt firing. The existing fork wait
    supplies the same complete parent file the launch will copy."""
    from moxi import modules

    from . import fork

    path = fork.recorded_file(job.parent)
    if path is None:
        return job.api
    if sessions is None:
        found = modules.load("sessions", interface=fork.SESSIONS_PI_INTERFACE)
        sessions = found.api if found.ok else None
    reader = getattr(sessions, "pi", None) if sessions is not None else None
    if reader is None:
        return job.api
    fork.wait_parent(path, reader)
    try:
        _head, records = reader.conversation(path)
    except (OSError, ValueError):
        return job.api
    for record in reversed(records):
        if getattr(record, "raw_kind", None) != "message/assistant":
            continue
        api = reader.request_api(record)
        if isinstance(api, str) and api:
            return api
    return job.api


def _pi_fork_warning(job: Job, *, sessions: Any = None) -> str | None:
    """Refuse a Pi child fork on an API whose fork likely misses its parent's cache;
    otherwise return the one warning line for an API never measured."""
    api = _pi_fork_api(job, sessions=sessions)
    if api in children.FORK_REFUSED_APIS:
        raise children.ChildRefused(
            "child-needs", job.name,
            f"a Pi fork on {api} is known or likely not to read its parent's prompt "
            "cache",
            "use a provider whose Pi forks read the parent's prompt cache")
    if api not in children.FORK_CACHE_MEASURED:
        where = api if api else "this API"
        return f"[child {job.name}: a Pi fork's cache read on {where} was never measured]"
    return None


def launch_child(job: Job, brief: str, *, turns: Any = None, comms: Any = None,
                 start: Callable[..., Any] | None = None,
                 fresh_launch: Callable[..., Any] | None = None,
                 slots_api: Any = None, sessions: Any = None) -> Launched:
    """Launch the fired child into the first place of its `target` list that runs here
    (`place`: a slot, else headless), its first turn `brief` (a fresh child's context
    ahead of it). A fork copies its parent; a fresh child is a launch of its
    own, on the harness its preset names or its parent's, whose row's kind reads
    `child`. A child that reports to its parent through comms is granted its sender
    first, for the new launch's request id; the grant goes in turns' report duty with
    the firing's invocation, which the launch stamps on the child. Its row records
    `child_of`, `child` and `lifetime`. Raises `LaunchFailed` with the reason, the grant
    revoked, when anything refuses. A `slot` list takes its first free slot
    (`free_slot`) in a slot, and is dropped headless. The children its own preset turns
    on go on its mark (`ChildMark.children`), so its row records them; a fresh child one
    of them reports to takes a comms name of its own (`api.child_comms_name`), as a
    child fork does. `start` stands in for `fork.start`, `fresh_launch` for
    `api.launch`, `slots_api` for slots' API."""
    from . import api, fork

    settings = job.child
    route = str(settings.get("route") or "session")
    start_kind = str(settings.get("start") or "fork")
    if route == "subagent":
        return launch_subagent(job, brief, turns=_turns(turns))
    target = place(settings, job.harness)
    if route != "session" or target is None or start_kind not in ("fork", "fresh"):
        raise LaunchFailed(f"this launcher launches a child into a slot or headless, not "
                           f"start {start_kind}, route {route}, target "
                           f"{', '.join(map(str, settings.get('target') or ())) or 'none'}")
    with contextlib.closing(store.connect(create=False)) as conn:
        parent_row = store.get(conn, job.parent_request)
    if parent_row is None:
        raise LaunchFailed(f"the parent's launch {job.parent_request} is not in the "
                           "launch log")
    warning = (_pi_fork_warning(job, sessions=sessions)
               if job.harness == "pi" and start_kind == "fork" else None)
    if warning is not None:
        log.warning("firing.fork-cache-unmeasured invocation=%s child=%s: %s",
                    job.invocation, job.name, warning)
    rows = with_free_slot(dict(settings.get("rows") or {}), target, slots_api=slots_api)
    own_children = tuple(c for c in settings.get("children") or () if isinstance(c, Mapping))
    turns = _turns(turns)
    report = settings.get("report") or {}
    request_id = str(uuid.uuid4())
    grant = (_grant(job, parent_row, request_id, comms)
             if report.get("to") == "parent" else None)
    try:
        stamps = _duty(turns, job, grant)
        rows = {**rows, **children.tool_rows(settings, parent_row.values)}
        mark = api.ChildMark(
            of=job.parent, name=job.name, lifetime=str(settings.get("lifetime") or ""),
            session_name=children.session_name(
                job.name, str(parent_row.values.get("name") or "")),
            rows=rows, stamps=stamps, children=own_children)
        if start_kind == "fresh":
            typed = {**rows, "harness": str(rows.get("harness") or parent_row.harness),
                     "target": target, "cwd": job.cwd, "name": mark.session_name,
                     "brief": first_turn(job, brief)}
            identity, scope = (api.child_comms_name(parent_row, request_id)
                               if api.reports_to_it(own_children) else (None, None))
            if identity is not None:
                typed.update(identity=identity, scope=scope or "")
            request = api.LaunchRequest(typed=typed, cwd=job.cwd,
                                        request_id=request_id, child=mark)
            result = (fresh_launch or api.launch)(request)
        else:
            result, _ = (start or fork.start)(job.parent, target=target,
                                              request_id=request_id, child=mark,
                                              brief=brief)
    except Exception as exc:  # noqa: BLE001 -- every refusal fails this one launch
        _revoke(grant, comms)
        raise LaunchFailed(str(exc) or type(exc).__name__) from exc
    if getattr(result, "exit_code", 1) != 0:
        _end_failed_launch(result, grant, turns, comms)
        raise LaunchFailed(str(getattr(result, "reason", None)
                               or getattr(result, "line", None) or "the launch failed"))
    return Launched(str(result.request_id), getattr(result, "session_id", None), warning)


def _earlier(job: Job) -> list[store.LaunchRow]:
    from . import live

    with contextlib.closing(store.connect(create=False)) as conn:
        ids = [sid for sid, _ in store.session_ids(conn, job.parent_request)]
        rows = store.children_of(conn, [job.parent, *ids], child=job.name)
    return [r for r in rows if live.alive(r)]


def _end_earlier(turns: Any, job: Job, *, clock, sleep,
                 ending: Callable[[store.LaunchRow], Any]) -> list[store.LaunchRow]:
    """End each earlier child of the job's name for its parent (step 2) and return those
    still running after their end, which the new child must not be launched beside."""
    from . import live

    left = []
    for row in _earlier(job):
        earlier = duty_of(row, turns).get("invocation")
        if earlier and earlier != job.invocation:
            until = clock() + job.flight_s + 1
            while True:
                answer = tell(turns, job.parent, lambda s, i=earlier: s.invocation(i),
                              deadline=clock(), clock=clock, sleep=sleep)
                if not answer or answer.get("state") != "in-flight" or clock() >= until:
                    break
                sleep(STEP_S)
        said = ending(row)
        log.info("firing.ended-earlier invocation=%s earlier=%s launch=%s outcome=%s",
                 job.invocation, earlier, row.request_id, said)
        if live.alive(row):
            left.append(row)
    return left


def _takes_steer(job: Job) -> bool:
    """Whether the job's child can take a steer into its running turn: a session child on
    a harness turns can steer. Asks, and under `refire = "feed"` prompts and replies,
    reach any other child only once it has ended."""
    if str(job.child.get("route") or "session") != "session":
        return False
    rows = job.child.get("rows")
    harness = (rows.get("harness") if isinstance(rows, Mapping) else None) or job.harness
    return children.can_steer(str(harness))


def _lives_on(job: Job) -> bool:
    """Whether the job's child is a session child that lives with its parent."""
    return str(job.child.get("lifetime") or "") == WITH_PARENT \
        and str(job.child.get("route") or "session") == "session"


def _later_child(turns: Any, job: Job) -> tuple[store.LaunchRow, str] | None:
    """The running child of a with-parent job, with the session id its turns endpoint
    answers under, newest first; None when none runs or none can be reached."""
    for row in sorted(_earlier(job), key=lambda r: r.created_at or "", reverse=True):
        with contextlib.closing(store.connect(create=False)) as conn:
            known = store.session_ids(conn, row.request_id)
        sid = known[-1][0] if known else row.session_id
        if not sid:
            continue
        try:
            found = turns.find(session_id=sid)
        except Exception:  # noqa: BLE001 -- an endpoint that can't be read is gone
            found = None
        if found is not None:
            getattr(found, "close", lambda: None)()
            return row, sid
    return None


def hand_later(turns: Any, job: Job, row: store.LaunchRow, session_id: str,
               brief: str) -> Launched:
    """Hand the brief to the running with-parent child `row` as its next turn, carrying
    the job's invocation (turns' `deliver` with `invocation`) when the child reports to
    its parent, so its report duty moves to it; a child that reports to no one owes no
    report, and takes the brief under the same launcher header as its first turn. A fresh
    child's context goes ahead of it as at its first turn. Raises `LaunchFailed` with
    turns' reason."""
    reports = (job.child.get("report") or {}).get("to") == "parent"
    fresh = str(job.child.get("start") or "fork") == "fresh"
    if fresh:
        text = first_turn(job, brief)
    elif reports:
        text = brief
    else:
        text = first.text(by=BY, brief=brief) or brief
    try:
        session_obj = turns.find(session_id=session_id)
    except Exception as exc:  # noqa: BLE001 -- the hand-in's failure is the firing's end
        raise LaunchFailed(f"the running {job.name} child can't be reached: {exc}") \
            from exc
    if session_obj is None:
        raise LaunchFailed(f"the running {job.name} child's endpoint is gone")
    try:
        delivery = session_obj.deliver(text, by=BY,
                                       invocation=job.invocation if reports else None)
    except Exception as exc:  # noqa: BLE001 -- turns' refusal is the firing's end
        raise LaunchFailed(f"the running {job.name} child refused its next brief: "
                           f"{exc}") from exc
    finally:
        getattr(session_obj, "close", lambda: None)()
    log.info("firing.handed-later invocation=%s child=%s launch=%s delivery=%s",
             job.invocation, job.name, row.request_id, getattr(delivery, "id", None))
    return Launched(row.request_id, session_id)


def fire(invocation: str, *, turns: Any = None,
         launch: Callable[[Job, str], Launched] | None = None,
         ending: Callable[[store.LaunchRow], Any] | None = None,
         clock: Callable[[], float] = time.monotonic,
         sleep: Callable[[float], None] = time.sleep,
         env: Mapping[str, str] | None = None) -> int:
    """`moxi launcher fire INVOCATION`: the firing's work (above). 0 when it ran to its
    end, whatever the parent was told; 1 when its job can't be read."""
    try:
        job = read_job(invocation, env)
    except (OSError, ValueError, TypeError) as exc:
        log.error("firing.no-job invocation=%s: %s", invocation, exc)
        return 1
    turns = _turns(turns)
    if turns is None:
        log.error("firing.no-turns invocation=%s: turns can't be loaded", invocation)
        return 1
    deadline = clock() + job.launch_s
    if job.failed:
        _end_word(turns, job, LAUNCH_FAILED, job.failed, deadline=deadline, clock=clock,
                  sleep=sleep)
        return 0
    try:
        parent_obj = turns.find(session_id=job.parent)
    except Exception:  # noqa: BLE001 -- an endpoint that can't be read is gone
        parent_obj = None
    if parent_obj is None:
        log.info("firing.parent-gone invocation=%s child=%s: nothing launched", invocation,
                 job.name)
        return 0
    getattr(parent_obj, "close", lambda: None)()
    ending = ending or (lambda row: end_child(row, turns=turns))
    later = _later_child(turns, job) if _lives_on(job) else None
    left = [] if later is not None else _end_earlier(turns, job, clock=clock, sleep=sleep,
                                                     ending=ending)
    if left:
        _end_word(turns, job, LAUNCH_FAILED,
                  f"the earlier {job.name} child (launch {left[0].request_id}) could not "
                  "be ended", deadline=deadline, clock=clock, sleep=sleep)
        return 0
    child = children.Child(str(job.child.get("preset") or job.name),
                           {k: v for k, v in job.child.items()
                            if k not in ("preset", "origin")},
                           str(job.child.get("origin") or children.USER))
    feeds = job.child.get("refire") == "feed" \
        and job.child.get("lifetime") == "until-report"
    facts = children.BriefFacts(
        prompt=job.prompt, session=job.parent, harness=job.harness,
        cwd=job.cwd, child=job.name, recent_turns=recent_turns(job),
        fire_heading=(children.ASK_HEADING if job.source == "ask"
                      else children.FIRE_HEADING),
        later_ok=feeds and later is None)
    brief = children.build_brief(child, facts)
    if brief.outcome == children.DECLINED:
        _end_word(turns, job, DECLINED, None, deadline=deadline, clock=clock, sleep=sleep)
        return 0
    if brief.outcome != children.BUILT:
        _end_word(turns, job, LAUNCH_FAILED, brief.reason, deadline=deadline, clock=clock,
                  sleep=sleep)
        return 0
    brief_text = brief.text or ""
    if job.child.get("lifetime") == UNTIL_REPORT and _takes_steer(job):
        from .feed import ASK_NOTICE, FEED_NOTICE

        notice = FEED_NOTICE if feeds else ASK_NOTICE
        brief_text = f"{brief_text.rstrip()}\n\n{notice}"
    own = self_notice(job.child, job.name) if later is None else None
    if own is not None:
        brief_text = f"{brief_text.rstrip()}\n\n{own}"
    if later is not None:
        try:
            launched = hand_later(turns, job, later[0], later[1], brief_text)
        except LaunchFailed as exc:
            _end_word(turns, job, LAUNCH_FAILED, str(exc), deadline=deadline, clock=clock,
                      sleep=sleep)
            return 0
        answer = tell(turns, job.parent,
                      lambda s: s.launched(job.invocation, launched.request_id,
                                           session_id=launched.session_id),
                      deadline=deadline, clock=clock, sleep=sleep)
        log.info("firing.launched invocation=%s child=%s launch=%s answer=%s later=true",
                 invocation, job.name, launched.request_id, answer)
        return 0
    try:
        launched = (launch or (lambda j, text: launch_child(j, text, turns=turns)))(
            job, brief_text)
    except Exception as exc:  # noqa: BLE001 -- every failure is the firing's end
        _end_word(turns, job, LAUNCH_FAILED, str(exc) or type(exc).__name__,
                  deadline=deadline, clock=clock, sleep=sleep)
        return 0
    answer = tell(turns, job.parent,
                  lambda s: s.launched(job.invocation, launched.request_id,
                                       session_id=launched.session_id),
                  deadline=deadline, clock=clock, sleep=sleep)
    log.info("firing.launched invocation=%s child=%s launch=%s answer=%s", invocation,
             job.name, launched.request_id, answer)
    if launched.warning is not None and answer is not None \
            and answer.get("state") not in ("ended", "unknown"):
        _warning_word(turns, job, launched.warning, deadline=deadline, clock=clock,
                      sleep=sleep)
    if answer is None or answer.get("state") == "ended" or answer.get("state") == "unknown":
        with contextlib.closing(store.connect(create=False)) as conn:
            row = store.get(conn, launched.request_id)
        if row is not None:
            log.info("firing.ending-launched invocation=%s launch=%s outcome=%s", invocation,
                     launched.request_id, ending(row))
        return 0
    if brief.later is not None:
        _send_later(job, brief.later, children.brief_bound_s(child.settings), env)
    return 0


def _send_later(job: Job, later: Callable[[], object], bound_s: float,
                env: Mapping[str, str] | None) -> None:
    """Build the rest of the job's brief and append it to the child's feed (step 6)."""
    from . import feed

    text = children.later_text(job.name, later, bound_s)
    try:
        appended = feed.append_brief(job.parent, job.parent_request, job.name,
                                     job.invocation, text, env=env)
    except Exception as exc:  # noqa: BLE001 -- the child goes on without the rest
        log.warning("firing.later-unsent invocation=%s child=%s: %s", job.invocation,
                    job.name, exc)
        return
    log.info("firing.later invocation=%s child=%s appended=%s nothing=%s", job.invocation,
             job.name, appended, text == children.LATER_NOTHING)


def fire_one(name: str, *, prompt: str = "",
             env: Mapping[str, str] | None = None) -> str | None:
    """Fire one of this session's children by name (`moxi launcher child NAME`): mint
    its invocation, register it with this session's endpoint, and start its firing.
    An ask of a child that lives until its report goes through its feed whatever its
    `refire`: it fires only when the feed is empty and turns holds no invocation of the
    child still owing its report, and otherwise waits in the queue for the running fork.
    Returns the invocation id, or None when the ask was queued. Raises `ValueError` with
    the reason when this process
    runs in no launched session, the child is not on for it, or turns can't register
    it."""
    from . import listeners

    whole = dict(os.environ if env is None else env)
    request_id = whole.get(listeners.REQUEST_ENV)
    if not request_id:
        raise ValueError("this process runs in no launched session")
    with contextlib.closing(store.connect(create=False)) as conn:
        row = store.get(conn, request_id)
    if row is None:
        raise ValueError("this session's launch is not in the launch log")
    found = [c for c in (row.values.get("children") or [])
             if isinstance(c, Mapping) and (c.get("preset") == name or c.get("name") == name)]
    if not found:
        raise ValueError(f"child {name!r} is not on for this session")
    child = found[0]
    turns = _turns(None)
    if turns is None:
        raise ValueError("turns can't be loaded")
    session_obj = turns.find(pid=os.getpid())
    if session_obj is None or not session_obj.session_id:
        raise ValueError("this process runs in no session turns can reach")
    invocation = uuid.uuid4().hex
    flight_s = 10.0
    try:
        flight_s = float(turns.report_flight_s(whole))
    except Exception:  # noqa: BLE001 -- turns' default stands in
        pass
    launch_s = flight_s + 90.0
    child_name = str(child.get("name") or child.get("preset") or name)
    job = Job(invocation=invocation, parent=str(session_obj.session_id),
              parent_request=row.request_id, harness=row.harness,
              cwd=str(row.cwd), prompt=prompt, child=dict(child),
              launch_s=launch_s, flight_s=flight_s, source="ask")
    until_report = child.get("lifetime") == UNTIL_REPORT
    if until_report:
        from . import feed

        if not feed.submit(job, feed.ASK, env=whole):
            getattr(session_obj, "close", lambda: None)()
            note_fired(row.request_id, invocation, child_name, queued=True, env=whole)
            return None
    try:
        answer = register_firing(session_obj, job,
                                 life_s=children.report_life_s(child, row.values),
                                 keep_open=until_report)
        owed = owed_invocation(answer)
        if owed is not None:
            from . import feed

            pointed = feed.hand_back(job, owed, env=whole)
            log.info("firing.ask-queued invocation=%s child=%s owed=%s pointed=%s",
                     invocation, child_name, owed, pointed)
            note_fired(row.request_id, invocation, child_name, queued=True, env=whole)
            return None
        start(job, env=whole)
        note_fired(row.request_id, invocation, child_name, env=whole)
    except Exception:
        if until_report:
            from . import feed

            feed.reset_current(job.parent, job.name, invocation, env=whole)
        raise
    finally:
        getattr(session_obj, "close", lambda: None)()
    return invocation


def register_firing(session_obj: Any, job: Job, *, life_s: float | None,
                    keep_open: bool = False) -> dict[str, Any]:
    """Register `job`'s invocation with its parent's endpoint (`session_obj`), as a firing
    made outside a prompt, and give turns' answer (empty when there was none). With
    `keep_open`, while the child still owes a report turns registers nothing and answers
    `owed` with that invocation (`owed_invocation`); a turns whose `register_invocation`
    takes no `keep_open` (by its signature) registers as it always has. The child's
    `lost_notice`, when set, goes with it, unless that turns takes no `lost_notice`."""
    facts: dict[str, Any] = {
        "hold": "none", "lifetime": str(job.child.get("lifetime") or UNTIL_REPORT),
        "delivery": str(job.child.get("delivery") or "while-running"),
        "late_report": str(job.child.get("late_report") or "at-once"),
        "launch_s": job.launch_s, "life_s": life_s}
    if keep_open and not takes_keyword(session_obj.register_invocation, "keep_open"):
        log.info("firing.keep-open-unknown invocation=%s", job.invocation)
        keep_open = False
    if keep_open:
        facts["keep_open"] = True
    lost_notice = str(job.child.get("lost_notice") or "")
    if lost_notice and takes_keyword(session_obj.register_invocation, "lost_notice"):
        facts["lost_notice"] = lost_notice
    elif lost_notice:
        log.info("firing.lost-notice-unknown invocation=%s", job.invocation)
    answer = session_obj.register_invocation(job.invocation, job.name, **facts)
    return dict(answer) if isinstance(answer, Mapping) else {}


def takes_keyword(call: Callable[..., Any], name: str) -> bool:
    """Whether `call` takes the keyword argument `name`, by name or through `**`. A
    call whose signature can't be read is taken to take it."""
    try:
        params = inspect.signature(call).parameters.values()
    except (TypeError, ValueError):
        return True
    return any(p.kind is p.VAR_KEYWORD
               or (p.name == name and p.kind in (p.KEYWORD_ONLY, p.POSITIONAL_OR_KEYWORD))
               for p in params)


def owed_invocation(answer: Mapping[str, Any]) -> str | None:
    """The invocation still owing its report that turns names in a registration's
    `answer` (`register_firing` with `keep_open`), or None when the firing registered."""
    owed = answer.get("invocation")
    if answer.get("state") == OWED and isinstance(owed, str) and owed:
        return owed
    return None


def fired_path(request_id: str, env: Mapping[str, str] | None = None) -> Path:
    """Where a launch's firings by name are noted, `STATE/fired/<request id>.jsonl`."""
    return Layout(MODULE).state_dir(env) / FIRED / f"{request_id}.jsonl"


def note_fired(request_id: str, invocation: str, child: str, *, prompted: bool = False,
               queued: bool = False, env: Mapping[str, str] | None = None) -> None:
    """Note one firing of the launch `request_id`'s child `child`, with the time it was
    noted (`at`, Unix seconds): one by name, with `prompted` one at a prompt
    (`listen_children`), or with `queued` an ask by name queued for the running fork.
    Logged, never raises, since the firing has started or the ask is queued."""
    from moxi import files

    note: dict[str, Any] = {"invocation": invocation, "child": child, "at": time.time()}
    if prompted:
        note["prompted"] = True
    if queued:
        note["queued"] = True
    try:
        files.append_record(fired_path(request_id, env), note)
    except (OSError, ValueError) as exc:
        log.warning("firing.not-noted invocation=%s: %s", invocation, exc)


def firings(request_id: str, env: Mapping[str, str] | None = None) -> list[dict[str, Any]]:
    """Every noted firing of the launch `request_id`'s children, oldest first, each with
    `child`, `invocation`, `at` (0 when it was noted without one), `prompted` and
    `queued`."""
    out: list[dict[str, Any]] = []
    try:
        lines = fired_path(request_id, env).read_text(encoding="utf-8").splitlines()
    except OSError:
        return out
    for line in lines:
        try:
            note = json.loads(line)
        except ValueError:
            continue
        if isinstance(note, dict) and note.get("child") and note.get("invocation"):
            at = note.get("at")
            out.append({"child": str(note["child"]), "invocation": str(note["invocation"]),
                        "at": float(at) if isinstance(at, (int, float)) else 0.0,
                        "prompted": note.get("prompted") is True,
                        "queued": note.get("queued") is True})
    return out


def fired_by(request_id: str, env: Mapping[str, str] | None = None) -> dict[str, str]:
    """The newest firing by name of each child of the launch `request_id`: child name to
    invocation, in the order the children were first fired. Firings at a prompt are not
    among them; an ask queued for the running fork is."""
    out: dict[str, str] = {}
    for note in firings(request_id, env):
        if not note["prompted"]:
            out[note["child"]] = note["invocation"]
    return out


def queued_by(request_id: str, env: Mapping[str, str] | None = None) -> frozenset[str]:
    """The invocations of the launch `request_id`'s asks by name that were queued for
    the running fork (`note_fired` with `queued`), which never fired."""
    return frozenset(note["invocation"] for note in firings(request_id, env)
                     if note["queued"])


def wait_state(answer: Mapping[str, Any] | None, *, launched: bool) -> str:
    """A child's state (`WAIT_STATES`) from its invocation's state as turns answers it,
    and whether a launch of it carries that invocation."""
    state = (answer or {}).get("state")
    if state == "open":
        return "running" if launched else "fired"
    if state == "in-flight":
        return "reported"
    if state == "ended" and (answer or {}).get("end") in _REPORTED_ENDS:
        return "reported"
    return "ended"


def wait_children(*, wait_s: float = WAIT_S, env: Mapping[str, str] | None = None,
                  turns: Any = None, clock: Callable[[], float] = time.monotonic,
                  sleep: Callable[[float], None] = time.sleep
                  ) -> tuple[list[tuple[str, str]], bool]:
    """`moxi launcher child --wait`: wait until the newest firing by name of each child of
    this session's launch (`fired_by`) has reported or ended, or `wait_s` passes. Returns
    each child's name and state (`WAIT_STATES`), in firing order, and whether every one
    had reported or ended; an ask queued for the running fork is `queued` at once and not
    waited on. Its endpoint answers each invocation's state; a child is
    `running` once a launch of it carries that invocation. Raises `ValueError` with the
    reason when this process runs in no launched session turns can reach."""
    from . import listeners

    whole = dict(os.environ if env is None else env)
    request_id = whole.get(listeners.REQUEST_ENV)
    if not request_id:
        raise ValueError("this process runs in no launched session")
    turns = _turns(turns)
    if turns is None:
        raise ValueError("turns can't be loaded")
    fired = fired_by(request_id, whole)
    deadline = clock() + max(0.0, float(wait_s))
    while True:
        states = _states_now(turns, request_id, fired, queued_by(request_id, whole))
        done = all(state in ("reported", "ended", QUEUED) for _, state in states)
        if done or clock() >= deadline:
            return states, done
        sleep(min(STEP_S * 10, max(0.0, deadline - clock())))


def _states_now(turns: Any, request_id: str, fired: Mapping[str, str],
                queued: frozenset[str] = frozenset()) -> list[tuple[str, str]]:
    if not fired:
        return []
    with contextlib.closing(store.connect(create=False)) as conn:
        ids = [sid for sid, _ in store.session_ids(conn, request_id)]
        row = store.get(conn, request_id)
        if row is not None and row.session_id:
            ids.append(row.session_id)
        rows = store.children_of(conn, ids)
    launched = {str(duty_of(r, turns).get("invocation") or "") for r in rows}
    session_obj = turns.find(pid=os.getpid())
    if session_obj is None:
        raise ValueError("this process runs in no session turns can reach")
    try:
        out = []
        for child, invocation in fired.items():
            if invocation in queued:
                out.append((child, QUEUED))
                continue
            try:
                answer = session_obj.invocation(invocation)
            except Exception as exc:  # noqa: BLE001 -- an unread state is asked again
                log.info("firing.wait-unread invocation=%s: %s", invocation, exc)
                answer = {"state": "open"}
            out.append((child, wait_state(answer, launched=invocation in launched)))
        return out
    finally:
        getattr(session_obj, "close", lambda: None)()


def wait_for_report(row: store.LaunchRow, *, deadline: float, turns: Any = None,
                    clock: Callable[[], float] = time.time,
                    sleep: Callable[[float], None] = time.sleep) -> str:
    """Wait while the child launch `row`'s report is still on its way to its parent:
    ask the parent's endpoint for the child's invocation every `REPORT_POLL_S` until it
    reads ended or unknown, or `deadline` (a time on `clock`) passes. Returns why the
    wait ended: `ended`, `unknown`, `parent-gone` (no endpoint answers for the parent),
    `no-invocation` (the row holds no parent's invocation to wait on, as for a caller's
    child with no parent) or `grace-over`. Never raises."""
    duty = duty_of(row, turns)
    invocation = duty.get("invocation")
    parent = duty.get("parent") or row.child_of
    if not invocation or not parent:
        return "no-invocation"
    turns = _turns(turns)
    while True:
        try:
            session_obj = turns.find(session_id=parent)
        except Exception as exc:  # noqa: BLE001 -- an endpoint that can't be read is gone
            log.info("firing.parent-unread parent=%s: %s", parent, exc)
            session_obj = None
        if session_obj is None:
            return "parent-gone"
        try:
            state = str((session_obj.invocation(str(invocation)) or {}).get("state"))
        except Exception as exc:  # noqa: BLE001 -- asked again until the deadline
            log.info("firing.report-state-unread invocation=%s: %s", invocation, exc)
            state = ""
        finally:
            closer = getattr(session_obj, "close", None)
            if closer is not None:
                closer()
        if state in ("ended", "unknown"):
            return state
        remaining = deadline - clock()
        if remaining <= 0:
            return "grace-over"
        sleep(min(REPORT_POLL_S, remaining))


def end(request_id: str, *, report_deadline: float | None = None, turns: Any = None,
        clock: Callable[[], float] = time.time,
        sleep: Callable[[float], None] = time.sleep) -> int:
    """`moxi launcher end-child REQUEST_ID`: end one child launch (`end_child`), a
    caller's child with no parent among them. With `report_deadline` (a Unix time in
    seconds; a time on `clock`) it first waits while the child's report is on its way to
    its parent (`wait_for_report`). 0 when it ended or had nothing to end; 1 when no
    child launch has the id."""
    with contextlib.closing(store.connect(create=False)) as conn:
        row = store.get(conn, request_id)
    if row is None or not (row.child_of or row.child):
        log.error("firing.not-a-child launch=%s", request_id)
        return 1
    if report_deadline is not None:
        waited = wait_for_report(row, deadline=report_deadline, turns=turns, clock=clock,
                                 sleep=sleep)
        log.info("firing.report-waited launch=%s outcome=%s", request_id, waited)
    log.info("firing.end-child launch=%s outcome=%s", request_id, end_child(row))
    return 0


__all__ = ["BY", "DECLINED", "FIRED", "GRANTS_INTERFACE", "JOBS", "Job", "LAUNCH_FAILED", "LaunchFailed", "Launched",
           "END_GRACE_KEY", "FORCED", "HELD_STEP_S", "OWED", "QUEUED", "REPORT_POLL_S", "RUN_OPEN", "SELF_NOTICE", "STEP_S", "UNTIL_REPORT", "WAIT_S", "WAIT_STATES", "WITH_PARENT", "duty_of", "end",
           "end_child", "end_grace_s", "end_orphaned_children", "fire", "fired_by", "fired_path", "firings", "free_slot", "hand_later",
           "job_path", "context_text", "fire_one", "first_turn", "launch_child", "launch_subagent",
           "note_fired", "orphaned_children", "owed_invocation", "place",
           "process_env", "queued_by", "read_job", "register_firing", "revoke_grant", "run_log", "self_notice", "start", "start_end",
           "tell", "wait_children", "wait_for_report", "wait_state", "with_free_slot", "write_job"]
