"""`moxi launcher relaunch`: exit a launched session and launch it again in its slot.

    arm_self(handoff)              # --self --handoff FILE: the session relaunches itself
    may_arm()                      # --self --dry-run: can it, and is a run open
    call_director(session, handoff)  # SESSION_ID | IDENTITY [--handoff FILE]: a director
                                     # relaunches it
    status(run)                    # --status RUN: the run and its events, exit by its end
    stop_run(run)                  # --stop RUN: stop a run's job
    from_record(run)               # --from-record RUN: launch it again from a run's record

Relaunch is offered with turns and slots installed and slots running here; the session
must be a slot launch, claimed, live, on a harness whose turns session offers `exit`.
comms is optional: without it there is no director mode, no name to wait for and no
notices. A self arm needs a launch whose session can recycle itself
(`selfrecycle.missing`): made with `recycle_at_limit = relaunch` (the row ships `off`); a
Claude slot launch; not in a scratch folder; with a handoff folder. It needs no warn-at
mark: a launch with none is never told, and its agent may still run the verb. Any other is
refused `no-self-recycle`, a dry run too, with the item it fails. A director's call and a
repair need no such launch.

`--self --dry-run` with no `--handoff` (`may_arm`) asks only whether the session can
relaunch itself and whether a run of its launch is open: it answers from `offered` and
`may_recycle` alone, as exit 0 and JSON `outcome` `dry-run` with a boolean `run_open`, or
refuses with their codes. It checks no handoff, no live subagents and no launch: the arm
checks those.

A launch that names no model comes back on the model its session last used (`pin`): the
arm and the call read it and put it in their `--json` (`model`, `model_how`), and the job
reads it again before the exit.

**The launch check.** The arm, the call and a repair check that the relaunch's own launch,
on its pin, would be accepted now (`job.launch_check`: the launch's live checks, its
composition, no credential over its settings' `apiKeyHelper`, and its harness found on
the child's `PATH`), and refuse `launch-check` with its words when it would not, the
session untouched. The session's own comms name and slot are not counted against it. A
dry run runs the check too and prints the model and the verdict. The job checks again
before the exit, and a repair before its launch.

Each verb refuses (exit 3) with nothing written until its last step, which writes the run
(`runs`, one open run per launch, so a second arm or call loses at insert, naming the
open run) with its job's name and then starts the job, `moxi-launcher-job`, as a slots
job (`relaunch-<run>`, `repair-<run>`). The job runs outside every session and does the
waiting, the exit and the respawn (`job`). A job that does not start ends the run
`not-started` (exit 1). The job is started with this process's environment less every
session's stamps; it takes nothing else of the caller's, and the new session's
environment is built from the launch row and the settings alone.

**A self arm** (in the session's own turn): the caller's session (turns walking up from
this process; an id no launch knows is the launch whose `claude` serves it,
`target.by_process`), the handoff (a regular, readable, non-empty file of at most 64 KiB,
modified after the session's current id began (`began`), so a stale one is refused; with
notes installed, in notes' handoff folder for the launch), and no live subagent (a
background shell never refuses: the exit dialog stops it). Then it prints the armed text
and the agent ends its turn, making no further tool call; the job waits for the session
to be quiet. The run records the turn the agent asked in and whether a delivery opened it
(the event `ASKED_IN`), since the job may start after that turn has ended: where none did,
or turns can't say yet, the person has `relaunch.person_s` from its end. Any later turn calls the run off, and the
agent brings its handoff up to date and arms again. The armed text names the model the session comes back on,
and the person window: for a session whose turns answer reads its code `old`
(`oldcode.session_code`), an old session's (`oldcode.person_s`), the job's own.

**A director's call** needs comms: the caller's identity, proven by its session's claim
(never a variable it sets); the target by session id (anything shaped like a UUID, found
as an act finds it, never through comms), or else by a bound comms name; the caller among
the launch's directors (`values_json`: a director named with a scope admits that
qualified name only, a plain one the name in the target launch's own scope) or among the
box's policy directors (comms' `policy_directors()`, read at the call: the names of
comms' `[policy] directors` provisioned as standing identities now, each already
qualified, a bare one the global identity, never read in the target's scope), for a
target with a comms identity whose launch didn't opt out
(`takes_policy_directors = false`). The setting is read as it is now, not as it was at the target's launch: a
relaunch is what brings the target's comms side into line with it. With cache installed,
a session whose cache is warm or fresh is refused `warm` (it can be mailed). The call
always carries a handoff, which the new session gets as its first turn, as a self
relaunch's does (`director_handoff`): `--handoff FILE`, else the seat's newest waiting
handoff written since the session began, checked as a self arm's is but against the
target's launch and session; with neither it is refused `handoff`. The quiet read must
pass now, or the call ends `held` (exit 75) with nothing written; its words name each
live subagent (`quiet.agents_words`), and say whether keep-warm is on for the session.
A call held only by Claude subagents listed `waiting` that turns did not judge is refused
instead, since trying again won't help: `old-endpoint` when the session's turns endpoint
doesn't offer the judgment (`stale-agents`), `unjudged` when it offers it but could not
run it on this list (`Agents.judged` false). An entry turns judged stale reads `idle` and
holds nothing: the call goes past it with no flag, and the run records each one it went
past as a `passed-stale` event (`quiet.passed_detail`), which `--status` lists; a self
run's job records the ones its wait went past the same way. The run records the cache
kind the call read (`first.CACHE_EVENT`), which the first turn's words come from. The
call then follows the run for `relaunch.follow_s` and prints its outcome; past that it
exits 75 naming `--status`. A relaunch that came back says the identity, the slot, the
new session, the posture, the model and whether comms has bound the name within 60 s, or
could not be read. An agent runs the call with a Bash timeout of at least
`relaunch.follow_s` plus 30 s. `--status` exits as the call would: by the run's end, 75
while it runs, and 1 for an open run whose job is gone, which no end will come to.

**Every refusal names a next step** the caller can take: never waking the session, and
never asking anyone to wake it. Where the caller can't fix it, the step is to send the
refusal as printed, with its session or run id, to the launcher's owner (whoever runs the
launcher on this machine, `OWNER`). A director's held call prints
`held: <word>: <detail>; nothing was done. Next: <step>`, the step by the hold's word and
case (`held_next`), and a run that ends `held` or `not-exited` says its next step on its
`--status` line (`run_next`). A self arm's refusals name steps the session takes itself.

**A stop** (`--stop`) sends the job of an open relaunch or repair run SIGTERM: before the
exit the run ends `stopped` and a self run's session is told by a note; from the exit on,
the stop waits until the relaunch was tried. It reads the job's process from slots and
checks it still runs; a run that is not a relaunch or repair run is refused
`not-relaunch`, one that has ended `not-open`, one whose job is gone `job-gone`, and one
whose running job this user may not signal `stop-denied`. Anyone who can run the
launcher's CLI as this user may stop a run.

**A repair** (`--from-record`) is for a run that exited its session and did not relaunch
it (`relaunch-failed`, `gone`, `exit-pending` once a person has answered the exit dialog,
or `error` after the exit, and a repair that failed so),
including a run left open by a job that died after the exit, whose job is gone. It
writes a run of its own (`mode` `repair`, `repair_of` the run) and starts the job
`repair-<run>`, which launches the row again from the record under the original run's
hold. It is refused `occupied-by-chain` when the recorded slot already runs a session of
the launch's chain.
"""

from __future__ import annotations

import os
import signal
import sqlite3
import stat
import time
from collections.abc import Callable, Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

from moxi import exit as exits
from moxi import modules, paths
from moxi import times
from moxi import store as core_store
from moxi.paths import Layout

from . import (catalog, first, handoffs, job, notices, parent_refuse, pin, quiet, recycle,
               selfrecycle, slots, store, target)
from . import oldcode
from .compose import common

#: The job script every relaunch run runs as.
JOB_SCRIPT = "moxi-launcher-job"
#: The largest handoff a self relaunch takes, in bytes.
HANDOFF_CAP = 64 * 1024
#: How often a call that follows its run reads it, in seconds.
FOLLOW_POLL_S = 1.0
#: The cache kinds of a session that can be mailed, so a director's call is refused.
REACHABLE = ("warm", "fresh")

ARMED = ("armed {run}: this session exits once its turn has ended and nobody has used its "
         "pane for\n{person}; a turn a person opened leaves them {person} from its end. Then "
         "it comes back in\nslot {slot} with your handoff, on {model} ({how}). Any turn after "
         "this one, a background\nshell's or a subagent's notice too, calls this off: then "
         "bring your handoff up to date and\nrun this command again. `moxi launcher relaunch "
         "--status {run}` shows what it is waiting on.\nEnd your turn now and make no further "
         "tool call.")

#: What the job records as comms' state of the identity when its read failed, before
#: the reason.
UNREADABLE = "unreadable:"

#: Stands for a seam the verb looks up itself.
LOOK: Any = object()


class Refused(catalog.Refused):
    """A relaunch verb refused, with nothing written: its short `code`, words and hint."""

    def __init__(self, code: str, problem: str, hint: str, exit_code: int = exits.REFUSED):
        self.code = code
        self.exit_code = exit_code
        super().__init__(None, problem, hint)


@dataclass(frozen=True)
class Result:
    """What a verb did: the code it exits with, its lines, the run it wrote or read, and
    the JSON it prints with `--json` (`outcome` among them)."""

    exit_code: int
    lines: tuple[str, ...]
    run: store.Run | None = None
    data: Mapping[str, Any] = field(default_factory=dict)


# -- the self arm -----------------------------------------------------------------------


def arm_self(handoff: str | None, *, dry_run: bool = False,
             caller_env: Mapping[str, str] | None = None, pid: int | None = None,
             turns: Any | None = None, slots_api: Any | None = None,
             settings: Mapping[str, Any] | None = None,
             conn: sqlite3.Connection | None = None, sessions: Any = LOOK,
             check: Callable[[Any], Any] | None = None) -> Result:
    """Arm a relaunch of the session this process runs in, with `handoff` as the new
    session's first turn. Raises a refusal with nothing written. `sessions` stands in for
    sessions' API, which the model pin reads through (None: not installed), and `check`
    for the launch check (`job.launch_check`). A dry run with no `handoff` is the
    reachability probe (`may_arm`)."""
    if handoff is None:
        if not dry_run:
            raise ValueError("arm_self needs a handoff unless it is a dry run")
        return may_arm(pid=pid, turns=turns, slots_api=slots_api, conn=conn)
    env = dict(os.environ if caller_env is None else caller_env)
    current = settings if settings is not None else _settings()
    with _store(conn) as c:
        found = target.caller(pid=pid, conn=c, turns=turns, slots_api=slots_api)
        try:
            api = offered(found, slots_api)
            row, sid = found.row, found.session_id
            may_recycle(row, slots_here=lambda: True)    # `offered` asked slots already
            _no_open_run(c, row, api)
            path = check_handoff(handoff, c, row, sid, sessions=sessions, env=env)
            facts = _no_live_agents(found.session)
            number = getattr(facts, "turn_number", None)
            old = oldcode.is_old(oldcode.session_code(found.session))
            chosen = _pin(row, sid, sessions, env)
            data = {"session_id": sid, "request_id": row.request_id, "slot": row.slot,
                    "handoff": str(path), "turn_number": number,
                    "model": chosen.model, "model_how": chosen.how}
            _launch_check(row, sid, chosen, check, mode="self", handoff=str(path),
                          by=first.actor(env), env=env)
            if dry_run:
                return Result(exits.OK, (f"would arm a relaunch of session {sid} in slot "
                                         f"{row.slot}, handoff {path}",
                                         _would(chosen, whose="your")),
                              data={**data, "outcome": "dry-run", "launch_check": "passes"})
            run_id = store.new_run_id()
            run = store.insert_run(
                c, kind="relaunch", mode="self", request_id=row.request_id, session_id=sid,
                by=first.actor(env), handoff_path=str(path), slot=row.slot,
                pane_id=row.pane_id, turn_number=number,
                job=f"slots:{job.job_name('relaunch', run_id)}",
                gone=lambda j: job.gone(j, slots_api=api), run_id=run_id)
            store.add_run_event(c, run.run_id, ASKED_IN,
                                {"turn_number": number,
                                 "no_delivery": None if facts.turn is None
                                 else quiet.person_turn(facts.turn)})
            failed = start_job(c, run, "relaunch", api, env)
            if failed is not None:
                return failed
            model, how = model_words(chosen.model, chosen.how, whose="your")
            text = ARMED.format(run=run.run_id, slot=row.slot,
                                person=_span(oldcode.person_s(
                                    float(current["relaunch.person_s"]), old=old)),
                                model=model, how=how)
            return Result(exits.OK, tuple(text.splitlines()), run,
                          {**data, "run_id": run.run_id, "outcome": "armed"})
        finally:
            found.close()


def may_arm(*, pid: int | None = None, turns: Any | None = None,
            slots_api: Any | None = None,
            conn: sqlite3.Connection | None = None) -> Result:
    """Whether the session this process runs in can relaunch itself, and whether a run of
    its launch is open: `--self --dry-run` with no `--handoff`. It answers from `offered`
    and `may_recycle` alone, refusing with their codes (`not-slot`, `no-self-recycle`
    among them) and nothing written; it checks no handoff, no live subagents and no
    launch. The JSON is `outcome` `dry-run` with a boolean `run_open`, and the open run's
    `run_id` (None when none is open). A run whose job is gone counts as not open, as the
    arm counts it."""
    with _store(conn) as c:
        found = target.caller(pid=pid, conn=c, turns=turns, slots_api=slots_api)
        try:
            api = offered(found, slots_api)
            row, sid = found.row, found.session_id
            may_recycle(row, slots_here=lambda: True)    # `offered` asked slots already
            run = store.open_run(c, row.request_id)
            if run is not None and store.run_stale(run, lambda j: job.gone(j, slots_api=api)):
                run = None
            data = {"session_id": sid, "request_id": row.request_id, "slot": row.slot,
                    "outcome": "dry-run", "run_open": run is not None,
                    "run_id": None if run is None else run.run_id}
            line = (f"session {sid} can relaunch itself in slot {row.slot}; "
                    + ("no relaunch run is open" if run is None
                       else f"run {run.run_id} is open"))
            return Result(exits.OK, (line,), run, data)
        finally:
            found.close()


#: What a launch refused `no-self-recycle` does now; the hint adds what would let a
#: launch recycle itself.
SELF_RECYCLE_HINT = "finish the work and stop"


def may_recycle(row: store.LaunchRow, *, slots_here: Callable[[], bool] | None = None) -> None:
    """Refuse `no-self-recycle` unless the launch's session can recycle itself
    (`selfrecycle.missing_of_row`, the test its crossing line is told by, less the warn-at
    mark), naming the item it fails: opted out, not a Claude slot launch, slots not
    running here, a scratch folder, or no handoff folder. `slots_here` stands in for
    `catalog.slots_here`."""
    found = selfrecycle.missing_of_row(row, slots_here=slots_here)
    if found is not None:
        raise Refused("no-self-recycle", f"launch {row.request_id} {found.problem}",
                      f"{SELF_RECYCLE_HINT}; {found.hint}")


def check_handoff(handoff: str, conn: sqlite3.Connection, row: store.LaunchRow,
                  session_id: str | None, *, cwd: str | None = None, sessions: Any = LOOK,
                  env: Mapping[str, str] | None = None, by_director: bool = False) -> Path:
    """The handoff a relaunch carries, checked: a regular file of at most `HANDOFF_CAP`
    bytes of UTF-8 text that is not blank, modified after the session's current id began
    (`began`); with notes installed, in notes' handoff folder for the launch, and refused
    when notes gives the launch no notes directory. A relative path is read from `cwd`
    (this process's working directory by default). Returns its absolute path. `sessions`
    stands in for sessions' API (None: not installed). `by_director` words the refusals for
    a director relaunching another launch's session `session_id`."""
    path = Path(handoff).expanduser()
    if not path.is_absolute():
        path = Path(cwd or os.getcwd()) / path
    hint = ("write a handoff for it, then relaunch it again" if by_director
            else "write the handoff, then arm the relaunch again")
    try:
        info = path.stat()
    except OSError as exc:
        raise Refused("handoff", f"the handoff {path} can't be read: {exc.strerror or exc}",
                      hint) from None
    if not stat.S_ISREG(info.st_mode):
        raise Refused("handoff", f"the handoff {path} is not a regular file", hint)
    if info.st_size == 0:
        raise Refused("handoff", f"the handoff {path} is empty", hint)
    if info.st_size > HANDOFF_CAP:
        raise Refused("handoff", f"the handoff {path} is {info.st_size} bytes, past the "
                                 f"{HANDOFF_CAP} a relaunch carries",
                      "shorten it to the state of the work and its next step")
    try:
        with open(path, "rb") as fh:
            text = fh.read().decode("utf-8")
    except OSError as exc:
        raise Refused("handoff", f"the handoff {path} can't be read: "
                                 f"{exc.strerror or exc}", hint) from None
    except UnicodeDecodeError:
        raise Refused("handoff", f"the handoff {path} is not UTF-8 text", hint) from None
    if not text.strip():
        raise Refused("handoff", f"the handoff {path} is blank", hint)
    seen = began(conn, row, session_id, sessions=sessions, env=env)
    if seen and info.st_mtime <= store.parse_time(seen).timestamp():
        whose = f"session {session_id}" if by_director else "this session"
        raise Refused("handoff", f"the handoff {path} was last written before {whose} "
                                 f"began ({seen}): it is stale",
                      "write a handoff for it since it began, then relaunch it again"
                      if by_director else
                      "write this session's handoff, then arm the relaunch again")
    if modules.available("notes"):
        try:
            handoff_dir = Path(handoffs.handoff_dir_of_row(row, create=False)).resolve()
        except handoffs.NoNotesDir as exc:
            raise Refused("handoff", exc.problem, exc.hint) from None
        if path.resolve().parent != handoff_dir:
            whose = f"launch {row.request_id}'s" if by_director else "this launch's"
            raise Refused("handoff", f"the handoff {path} is not in {whose} handoff "
                                     f"folder, {handoff_dir}",
                          _handoff_dir_hint(row, by_director=by_director))
    return path


def _handoff_dir_hint(row: store.LaunchRow, *, by_director: bool) -> str:
    if not by_director:
        return "write it there (moxi launcher handoff dir prints the folder)"
    key = handoffs.key_of_row(row)
    return (f"write it there (moxi launcher handoffs --key {key} lists that folder's "
            "handoffs)" if key else "write it there")


def director_handoff(handoff: str | None, conn: sqlite3.Connection, row: store.LaunchRow,
                     session_id: str, *, sessions: Any = LOOK,
                     env: Mapping[str, str] | None = None) -> Path:
    """The handoff a director's relaunch of `session_id` carries, checked as
    `check_handoff` checks one against the target's launch `row`: `handoff` when given,
    a relative path read from this process's working directory; else the seat's newest
    waiting handoff (`handoffs.waiting`), when it was written after the session began.
    With neither, refused `handoff`, naming `moxi sessions read` when sessions is
    installed and the caller's session (`env`, else this process's) is not refused it.
    Returns its absolute path."""
    if handoff is not None:
        return check_handoff(handoff, conn, row, session_id, sessions=sessions, env=env,
                             by_director=True)
    found = _waiting_handoff(conn, row)
    if found is not None:
        seen = began(conn, row, session_id, sessions=sessions, env=env)
        try:
            written = found.path.stat().st_mtime
        except OSError:
            written = None
        if written is not None and (not seen
                                    or written > store.parse_time(seen).timestamp()):
            return check_handoff(str(found.path), conn, row, session_id, sessions=sessions,
                                 env=env, by_director=True)
    hint = "write one and pass --handoff FILE"
    if modules.available("sessions") and parent_refuse.refused(
            os.environ if env is None else env, first.SESSIONS_READ_COMMAND) is None:
        hint += f"; moxi sessions read {session_id} shows how it ended"
    raise Refused("handoff", f"session {session_id} has no handoff written since it began",
                  hint)


def prepare_outside_handoff(conn: sqlite3.Connection, row: store.LaunchRow,
                            session_id: str, *, stopped_at: str | None = None,
                            sessions: Any = LOOK,
                            env: Mapping[str, str] | None = None) -> Path | None:
    """Choose the handoff an outside relaunch carries.

    The first valid choice is the newest self run's handoff for ``session_id``, then
    the seat's waiting handoff written since the session began.  With neither, write a
    pointer handoff in the launch's handoff folder.  ``None`` means the launch has no
    handoff folder or no seat key; the outside job records ``no-handoff-folder`` before
    it acts.  Every returned path has passed :func:`check_handoff` against the old
    session and launch.
    """
    try:
        handoff_dir = handoffs.handoff_dir_of_row(row, env=env, create=True)
    except handoffs.NoNotesDir:
        return None
    key = handoffs.key_of_row(row)
    if key is None:
        return None

    newest_self = next((run for run in store.runs(conn, session_id=session_id)
                        if run.mode == "self"), None)
    if newest_self is not None and newest_self.handoff_path:
        try:
            return check_handoff(newest_self.handoff_path, conn, row, session_id,
                                 sessions=sessions, env=env, by_director=True)
        except Refused:
            pass

    waiting = handoffs.waiting(conn, handoff_dir, key)
    if waiting is not None:
        try:
            return check_handoff(str(waiting.path), conn, row, session_id,
                                 sessions=sessions, env=env, by_director=True)
        except Refused:
            pass

    began_at = began(conn, row, session_id, sessions=sessions, env=env)
    path = handoffs.write_pointer_handoff(
        handoff_dir,
        key,
        session_id,
        began_at=began_at,
        stopped_at=stopped_at or store.now(),
        sessions_installed=modules.available("sessions"),
        refuse_env=parent_refuse.launch_stamp(row.values),
    )
    return check_handoff(str(path), conn, row, session_id, sessions=sessions, env=env,
                         by_director=True)


def _waiting_handoff(conn: sqlite3.Connection, row: store.LaunchRow) -> Any | None:
    """The seat's newest waiting handoff, or None when the launch has no key or its
    folder holds none. Refused `handoff` when notes gives the launch no notes directory."""
    key = handoffs.key_of_row(row)
    if key is None:
        return None
    try:
        where = handoffs.handoff_dir_of_row(row, create=False)
    except handoffs.NoNotesDir as exc:
        raise Refused("handoff", exc.problem, exc.hint) from None
    return handoffs.waiting(conn, where, key)


def began(conn: sqlite3.Connection, row: store.LaunchRow, session_id: str | None, *,
          sessions: Any = LOOK, env: Mapping[str, str] | None = None) -> str:
    """When the session `session_id` of the launch `row` began, as the store writes a
    time: when the launch first became known by the id (`store.seen_at`); for an id it
    never learned (a session found by its process, `target.by_process`), the time of the
    first timestamped record of the id's own transcript, found through sessions as the
    model pin finds it; else when the launch was made. `sessions` stands in for sessions'
    API (None: not installed)."""
    if not session_id:
        return row.created_at
    seen = store.seen_at(conn, row.request_id, session_id)
    if seen:
        return seen
    first = _transcript_began(row, session_id, sessions,
                              os.environ if env is None else env)
    if first is None:
        return row.created_at
    from datetime import datetime, timezone

    return store.stamp(datetime.fromtimestamp(first, timezone.utc))


def _transcript_began(row: store.LaunchRow, session_id: str, sessions: Any,
                      env: Mapping[str, str]) -> float | None:
    """The time, in epoch seconds, of the first record that has one in the main transcript
    of `session_id`; None when sessions is absent or no transcript is read."""
    from . import joiner

    if sessions is LOOK:
        sessions = joiner.sessions_api()
    if sessions is None:
        return None
    try:
        found = sessions.find(row.harness, session_id,
                              root=joiner.transcripts_root(sessions, row, env))
    except Exception:  # noqa: BLE001  (a find that fails is a transcript not read)
        return None
    times = []
    for hit in found.hits:
        if hit.compressed or getattr(hit.source, "agent_id", None) is not None:
            continue
        try:
            read = sessions.records(hit.source)
        except Exception:  # noqa: BLE001  (a source that can't be read is passed over)
            continue
        try:
            for record in read:
                moment = getattr(record, "time", None)
                if isinstance(moment, (int, float)) and not isinstance(moment, bool):
                    times.append(float(moment))
                    break
        except Exception:  # noqa: BLE001  (a source that breaks mid-read is passed over)
            continue
        finally:
            close = getattr(read, "close", None)
            if close is not None:
                close()
    return min(times) if times else None


def _no_live_agents(session: Any) -> Any:
    """Refuse a session with a live subagent or teammate (a shell never refuses), and
    return its facts."""
    try:
        agents = session.agents()
        facts = session.facts()
    except Exception as exc:
        raise target.TurnsFailed(exc) from exc
    if not agents.complete:
        raise Refused("subagents", "the session's agent list could not be read whole, so a "
                                   "live subagent can't be ruled out",
                      "arm the relaunch again in a moment")
    live = quiet.live_agents(agents)
    if live:
        kinds = ", ".join(sorted({a.kind for a in live}))
        raise Refused("subagents", f"{len(live)} still working in this session ({kinds})",
                      "wait for them to finish, or stop them, then arm the relaunch again")
    return facts


# -- the director's call ----------------------------------------------------------------


def call_director(which: str, *, handoff: str | None = None, dry_run: bool = False,
                  follow: bool = True,
                  caller_env: Mapping[str, str] | None = None, turns: Any | None = None,
                  slots_api: Any | None = None, comms: Any = LOOK, cache: Any = LOOK,
                  settings: Mapping[str, Any] | None = None,
                  conn: sqlite3.Connection | None = None,
                  clock: Callable[[], float] = time.monotonic,
                  sleep: Callable[[float], None] = time.sleep,
                  sessions: Any = LOOK, check: Callable[[Any], Any] | None = None) -> Result:
    """Relaunch the session `which` (a session id or a bound comms name) as one of its
    directors, with `handoff` (else the seat's waiting one, `director_handoff`) as the
    new session's first turn. Raises a refusal with nothing written; a hold now is a
    result, exit 75. `sessions` stands in for sessions' API, which the model pin and the
    handoff's age read through, and `check` for the launch check (`job.launch_check`)."""
    env = dict(os.environ if caller_env is None else caller_env)
    current = settings if settings is not None else _settings()
    if comms is LOOK:
        from . import presets

        comms = presets.comms_api()
    if comms is None:
        raise Refused("no-comms", "a director's relaunch needs comms, which is not installed",
                      "relaunch your own session with --self --handoff FILE")
    caller = _caller_identity(comms, env)
    if not caller:
        raise Refused("no-identity", "this process holds no comms identity that its "
                                     "session's claim proves",
                      "run it from a session launched with a comms name")
    with _store(conn) as c:
        sid = _session_of(c, which, comms, turns)
        found = target.find(sid, conn=c, turns=turns, slots_api=slots_api)
        try:
            api = offered(found, slots_api)
            row, sid = found.row, found.session_id
            if _qualified(comms, row) == caller:
                raise Refused("self", f"session {sid} is your own",
                              "relaunch it with --self --handoff FILE")
            _check_director(comms, caller, row)
            cached = not_warm(row, sid, cache)
            _no_open_run(c, row, api)
            path = director_handoff(handoff, c, row, sid, sessions=sessions, env=env)
            from . import keepwarm

            keep_warm = keepwarm.on(c, row, sid)
            reading = quiet.read(found.session, slot=row.slot, slots_api=api,
                                 person_s=float(current["relaunch.person_s"]),
                                 keep_warm=keep_warm)
            chosen = _pin(row, sid, sessions, env)
            data = {"session_id": sid, "request_id": row.request_id, "slot": row.slot,
                    "director": caller, "handoff": str(path), "model": chosen.model,
                    "model_how": chosen.how}
            if not reading.quiet:
                _old_endpoint(found.session, sid, reading)
                hold = reading.first
                step = held_next(hold, keep_warm=keep_warm)
                return Result(exits.TEMPFAIL, (f"held: {hold}; nothing was done. Next: "
                                               f"{step}",),
                              data={**data, "outcome": "held", "word": hold.word,
                                    "detail": hold.detail, "next": step})
            _launch_check(row, sid, chosen, check, mode="director", handoff=str(path),
                          by=caller, env=env)
            if dry_run:
                return Result(exits.OK, (f"would relaunch session {sid} in slot {row.slot} "
                                         f"for {caller}, handoff {path}",
                                         _would(chosen, whose="its")),
                              data={**data, "outcome": "dry-run", "launch_check": "passes"})
            run_id = store.new_run_id()
            run = store.insert_run(
                c, kind="relaunch", mode="director", request_id=row.request_id,
                session_id=sid, by=caller, handoff_path=str(path), slot=row.slot,
                pane_id=row.pane_id, turn_number=reading.turn_number,
                job=f"slots:{job.job_name('relaunch', run_id)}",
                gone=lambda j: job.gone(j, slots_api=api), run_id=run_id)
            store.add_run_event(c, run.run_id, first.CACHE_EVENT,
                                {"kind": getattr(cached, "kind", None)})
            for entry in reading.passed_stale:
                store.add_run_event(c, run.run_id, PASSED_STALE, quiet.passed_detail(entry))
            failed = start_job(c, run, "relaunch", api, env)
            if failed is not None:
                return failed
        finally:
            found.close()
        if not follow:
            return Result(exits.OK, (f"run {run.run_id} started; moxi launcher relaunch "
                                     f"--status {run.run_id} follows it",), run,
                          {**data, "run_id": run.run_id, "outcome": "started"})
        return follow_run(c, run.run_id, float(current["relaunch.follow_s"]),
                          clock=clock, sleep=sleep)


def _caller_identity(comms: Any, env: Mapping[str, str]) -> str | None:
    try:
        return comms.caller_identity(env)
    except Exception:  # noqa: BLE001  (an identity that can't be proven is none)
        return None


def _session_of(conn: sqlite3.Connection, which: str, comms: Any, turns: Any | None) -> str:
    """`which` as a session id. Shaped like one (a UUID), it is found as an act finds it
    (`target.resolve`: the launch log, else the `claude` process serving the live session
    of that id): one neither finds is refused `not-launched`, and comms is never asked.
    Anything else is a comms identity: the live session behind it as a bound name."""
    if target.session_id_shaped(which):
        if target.resolve(conn, which, turns=turns) is None:
            raise target.NotLaunched(f"session {which} was not launched by the launcher")
        return which
    try:
        sid = comms.session_of(which)
    except Exception as exc:  # noqa: BLE001  (comms can't answer: a refusal, not a trace)
        offline = type(exc).__name__ == "DaemonOffline"
        raise Refused("comms-offline" if offline else "comms-failed",
                      f"comms could not say which session {which} is bound to: {exc}",
                      "start comms' daemon" if offline
                      else (f"check moxi doctor, then try again; if it repeats, "
                            f"{OWNER_DOCTOR}"),
                      exits.TEMPFAIL if offline else exits.ERROR) from None
    if not sid:
        raise Refused("not-bound", f"{which} is no comms name bound to a live session",
                      "give a session id, or the comms name of a live session")
    return sid


def _qualified(comms: Any, row: store.LaunchRow) -> str | None:
    if not row.identity:
        return None
    scope = row.scope or getattr(comms, "GLOBAL", "")
    try:
        return comms.qualify(row.identity, scope)
    except Exception:  # noqa: BLE001  (comms' own form unknown: the plain one)
        return f"{row.identity}@{row.scope}" if row.scope else row.identity


def _split(comms: Any, name: str) -> tuple[str, str | None]:
    try:
        return comms.split_tag(name)
    except Exception:  # noqa: BLE001  (comms' own form unknown: the plain one)
        bare, sep, scope = name.partition("@")
        return bare, scope if sep else None


def is_director(comms: Any, caller: str, named: list[str], scope: str | None = None, *,
                policy: Sequence[str] = ()) -> bool:
    """Whether the qualified identity `caller` is one of the directors `named`, or one of
    the box's policy directors `policy`: a director named with a scope admits that
    qualified name only (the global scope spelled bare, as comms spells it); a plain name
    is read in `scope`, the target launch's own (the global scope when None), and admits
    that qualified name only. `policy` names are comms' own, already qualified (a bare
    one is the global identity), and are never read in `scope`."""
    if caller in policy:
        return True
    for director in named:
        name, named_scope = _split(comms, director)
        if named_scope is None:
            named_scope = scope or getattr(comms, "GLOBAL", "global")
        try:
            qualified = comms.qualify(name, named_scope)
        except Exception:  # noqa: BLE001
            qualified = (name if named_scope == getattr(comms, "GLOBAL", "global")
                         else f"{name}@{named_scope}")
        if qualified == caller:
            return True
    return False


def _check_director(comms: Any, caller: str, row: store.LaunchRow) -> None:
    """Refuse `not-director` unless the caller is one of the directors the launch named,
    or one of the box's policy directors that direct it now (`notices.policy_directors`,
    read at this call)."""
    if is_director(comms, caller, notices.directors(row), row.scope or None,
                   policy=notices.policy_directors(row, comms)):
        return
    raise Refused("not-director", f"{caller} is not a director of launch {row.request_id}",
                  "only a director the launch named, or a policy director in comms' "
                  "config that directs it, may relaunch it: ask one of them to relaunch "
                  f"it, and if none can, {OWNER}")


def not_warm(row: store.LaunchRow, session_id: str, cache: Any) -> Any | None:
    """With cache installed, refuse `warm` for a session whose cache is warm or fresh.
    Returns cache's read, None when cache is not installed or its read failed."""
    try:
        clock = recycle.cache_read(recycle.LOOK if cache is LOOK else cache, row,
                                   session_id, os.environ)
    except Exception:  # noqa: BLE001  (an unread cache leaves the director's call)
        return None
    if clock is not None and clock.kind in REACHABLE:
        raise Refused("warm", f"session {session_id}'s cache is {clock.kind}: it can take a "
                              "message", "mail it")
    return clock


#: The turns capability of an endpoint that judges which `waiting` subagents are stale.
STALE_AGENTS = "stale-agents"

#: The next step where the caller can't fix what refused or held: words that hold for any
#: install, naming no one.
OWNER = "send this, with its session or run id, to the launcher's owner"
#: The same, for a read that failed: `moxi doctor`'s output goes with it.
OWNER_DOCTOR = ("send this, with its session or run id and `moxi doctor`'s output, to the "
                "launcher's owner")

#: What a step for subagents that may still be working adds: either act wakes them.
NO_MESSAGE = "Don't message the session or end its shells: either wakes it"


def subagents_next(case: str | None, act: str = "relaunch") -> str:
    """The next step of a call held by subagents, by the hold's case (`quiet.INCOMPLETE`,
    `quiet.UNJUDGED`; None: judged live), where `act` is what to run again: the relaunch's
    (`HELD_NEXT`) and exit-session's (`exits.held_next`) words, kept in one place. Each
    says once not to wake the session."""
    if case == quiet.UNJUDGED:
        return (f"turns could not judge these waiting subagents, so trying again won't "
                f"help: {OWNER}. Don't wake the session or ask anyone to")
    if case == quiet.INCOMPLETE:
        return f"run the {act} again in a moment; if it repeats, {OWNER}. {NO_MESSAGE}"
    return (f"run the {act} again once they finish, or after the stale time each one "
            f"names. {NO_MESSAGE}")


#: A director's held call's next step, by the hold's word (`quiet.WORDS`) and, for
#: `subagents`, its case (`quiet.INCOMPLETE`, `quiet.UNJUDGED`; None: judged live).
HELD_NEXT: dict[Any, str] = {
    "turn": ("the session is mid-turn, so it is working, not cold: wait for the turn to "
             "end. Message it if it is warm; run the relaunch again once it is cold"),
    "subagents": subagents_next(None),
    ("subagents", quiet.INCOMPLETE): subagents_next(quiet.INCOMPLETE),
    ("subagents", quiet.UNJUDGED): subagents_next(quiet.UNJUDGED),
    "draft": (f"text sits in the session's prompt box: run the relaunch again later, and "
              f"if the draft stays, {OWNER}. Clearing a draft is not a wake"),
    "person": ("someone is using the session's pane: run the relaunch again once they've "
               "left it"),
    "unreadable": (f"run the relaunch again in a moment; if it repeats, run moxi doctor, "
                   f"then {OWNER_DOCTOR}"),
}
#: What a director's held call adds for subagents judged live where keep-warm is on: a
#: session that went cold while they still wrote is keep-warm's failure.
KEEP_WARM_NEXT = (f"; if the session went cold while one of these was still writing, "
                  f"{OWNER} too")

#: A run that ended `held` or `not-exited`: its next step by the run's word, else the
#: outcome's own.
RUN_NEXT = {
    "warm": "the session's cache is warm, so it can take a message: mail it",
    "busy-turn": HELD_NEXT["turn"],
    "busy-agents": HELD_NEXT["subagents"],
    "draft": HELD_NEXT["draft"],
    "stale-turn": "a turn ran while the run waited: run the relaunch again",
}
#: The next step of a run that ended `held` with a word `RUN_NEXT` doesn't name.
RUN_HELD_NEXT = f"run the relaunch again in a moment; if it repeats, {OWNER}"
#: The next step of a run that ended `not-exited`.
RUN_NOT_EXITED_NEXT = (f"the launcher could not exit this session: {OWNER}. Don't wake the "
                       "session or ask anyone to")


def held_next(hold: quiet.Hold, *, keep_warm: bool | None = None) -> str:
    """A director's held call's next step for `hold` (`HELD_NEXT`); for subagents judged
    live with keep-warm on, the keep-warm line too (`KEEP_WARM_NEXT`)."""
    step = HELD_NEXT.get((hold.word, hold.case)) or HELD_NEXT.get(hold.word)
    if step is None:
        return f"run the relaunch again later; if it repeats, {OWNER}"
    if hold.word == "subagents" and hold.case is None and keep_warm is True:
        step += KEEP_WARM_NEXT
    return step


def run_next(run: store.Run) -> str | None:
    """The next step of a run that ended `held` or `not-exited` (`RUN_NEXT`), else None."""
    if run.open or run.outcome not in ("held", "not-exited"):
        return None
    if run.outcome == "not-exited":
        return RUN_NOT_EXITED_NEXT
    if run.mode == "outside" and run.word == "answered":
        return None
    if run.mode == "outside" and run.word == "person":
        return HELD_NEXT["person"]
    if run.mode == "outside" and run.word == "subagents":
        return HELD_NEXT["subagents"]
    if run.mode == "outside" and run.word == "subagents-unread":
        return f"run moxi doctor, then {OWNER_DOCTOR}"
    return RUN_NEXT.get(run.word or "", RUN_HELD_NEXT)


#: The run event naming an entry turns judged stale that the relaunch went past.
PASSED_STALE = "passed-stale"
#: The run event naming the turn a self relaunch was asked in, and whether it is one no
#: delivery opened (`no_delivery`; None when turns could not say: the turn not yet tied to
#: what opened it, or none open).
ASKED_IN = "asked-in"
#: The run event of a self run's job that read a standing ask of the person's for its
#: session (`asked_at`, the ask's time in epoch seconds), once per ask it read; and the
#: one when a later read found that ask gone.
ASKED = "asked"
ASK_ENDED = "ask-ended"


def _old_endpoint(session: Any, session_id: str, reading: quiet.Reading) -> None:
    """Refuse a call held first by subagents that are all Claude subagents listed
    `waiting` that turns did not judge: `old-endpoint` on a session whose turns endpoint
    doesn't offer the judgment (`STALE_AGENTS`), `unjudged` on one whose endpoint offers it
    but could not run it on this list (`quiet.judged`). Either way it can't tell a stale
    one from a working one, so trying again won't help. Only a list read whole counts; one
    read in part keeps the held words, since the next read may pass. The launcher judges
    no entry itself."""
    hold = reading.first
    if (hold is None or hold.word != "subagents" or reading.agents is None
            or not reading.agents.complete):
        return
    live = quiet.live_agents(reading.agents)
    if not live or any(a.kind != "subagent" or a.state != "waiting" for a in live):
        return
    try:
        judges = STALE_AGENTS in session.capabilities
    except Exception:  # noqa: BLE001  (capabilities not read: the held words stand)
        return
    if judges:
        if hold.case != quiet.UNJUDGED:
            return
        waiting = len(quiet.unjudged_waiting(live))
        count = f"{waiting} waiting subagent{'s' if waiting != 1 else ''}"
        raise Refused("unjudged",
                      f"session {session_id}'s turns endpoint could not judge its {count} "
                      "(it knows no transcript for the session), so it can't tell a stale "
                      "one from a working one, and trying again won't change that",
                      f"{OWNER}; don't wake the session or ask anyone to")
    raise Refused("old-endpoint",
                  f"session {session_id}'s turns endpoint started before the stale-subagent "
                  f"judgment was installed, so it can't tell its {len(live)} waiting "
                  f"subagent{'s' if len(live) != 1 else ''} from working ones, and trying "
                  "again won't change that",
                  f"{OWNER}: reloading turns' plugin in the session gives it an endpoint "
                  "that judges, with no turn; don't wake the session or ask anyone to")


# -- status ------------------------------------------------------------------------------


def status(run_id: str, *, conn: sqlite3.Connection | None = None,
           slots_api: Any | None = None) -> Result:
    """The run and its events, the latest `wait` first, with "asked for by the person"
    beside it while the person's ask the job last read stands (`asked_at` in the JSON,
    None otherwise). It exits as a director's call
    that followed the run would: an ended run by its outcome (`outcome_result`), an open
    one 75. An open run whose job is gone (`store.run_stale`) has no end coming: it says
    so and exits 1. That run, and one ended `exit-pending`, also names the `--from-record`
    command when a repair would take it."""
    with _store(conn) as c:
        run = store.get_run(c, run_id)
        if run is None:
            raise Refused("no-run", f"there is no run {run_id}", "check the run id")
        events = store.run_events(c, run_id)
    stale = store.run_stale(run, lambda j: job.gone(j, slots_api=slots_api))
    waits = [e for e in events if e.kind == "wait"]
    latest = waits[-1] if waits else None
    asked_at = _asked_at(events) if run.open else None
    lines = [run_line(run, _ended(events))]
    repair = f"moxi launcher relaunch --from-record {run_id}"
    if stale:
        lines.append(f"the run has no end and its job {run.job or '(none)'} is not running")
        outcome, word = store.JOB_GONE
        if job.repairable(replace(run, state="ended", outcome=outcome, word=word), events):
            lines.append(f"its session was already down: {repair} tries the repair again"
                         if run.mode == "repair" else
                         f"its record shows an exit: {repair} launches the session again "
                         "once it has exited")
    elif run.outcome == "exit-pending":
        lines.append(f"the session was left at its exit dialog: {repair} launches it again "
                     "once a person has answered the dialog and the session has exited")
    asked = (f"asked for by the person at {times.moment(asked_at, show_seconds=True)}"
             if asked_at is not None else None)
    if latest is not None and not stale:
        lines.append(f"waiting on: {latest.detail.get('word')}: "
                     f"{latest.detail.get('detail')} "
                     f"(since {times.moment(latest.at, show_seconds=True)})"
                     + (f"; {asked}" if asked else ""))
    elif asked and not stale:
        lines.append(asked)
    lines += [f"{times.moment(e.at, show_seconds=True)} {e.kind}{_detail(e.detail)}"
              for e in events]
    data = {"run": run.as_json(), "outcome": run.outcome or run.state,
            "wait": None if latest is None else {"at": latest.at, **latest.detail},
            "events": [{"at": e.at, "kind": e.kind, "detail": e.detail} for e in events],
            "job_gone": stale, "asked_at": asked_at}
    code = (exits.ERROR if stale else exits.TEMPFAIL if run.open
            else outcome_result(run).exit_code)
    return Result(code, tuple(lines), run, data)


#: What a stop sends a run's job.
STOP_SIGNAL = signal.SIGTERM


def stop_run(run_id: str, *, conn: sqlite3.Connection | None = None,
             slots_api: Any | None = None,
             kill: Callable[[int, int], None] = os.kill) -> Result:
    """Send the job of the open relaunch or repair run `run_id` SIGTERM, and say what that
    does. Refused, with nothing sent: no such run (`no-run`), a run of another kind
    (`not-relaunch`), an ended run (`not-open`), a run whose job is gone or can't be
    read (`job-gone`), and a running job this user may not signal (`stop-denied`). A
    job has ended when `moxi.proc.alive` says so, even while a handle on it keeps it
    listed on Windows. A repair's session is down already, so its job only records the
    stop and ends after the launch is tried; the line says so. `kill` stands in for
    `os.kill`."""
    from moxi import proc

    with _store(conn) as c:
        run = store.get_run(c, run_id)
    if run is None:
        raise Refused("no-run", f"there is no run {run_id}", "check the run id")
    if run.kind != "relaunch":
        raise Refused("not-relaunch", f"run {run_id} is a {run.kind} run, not a relaunch "
                                      "or a repair", "only a relaunch or repair run is stopped")
    if not run.open:
        raise Refused("not-open", f"run {run_id} has ended: {run.outcome}",
                      f"moxi launcher relaunch --status {run_id} shows it")
    kind, _, name = (run.job or "").partition(":")
    api = slots_api if slots_api is not None else slots.api()
    found = None
    if kind == "slots" and name and api is not None:
        try:
            found = api.job(name)
        except Exception:  # noqa: BLE001  (a job that can't be read is not stopped)
            found = None
    pid = getattr(found, "pane_pid", None) if getattr(found, "running", False) else None
    ident = proc.identity(pid) if isinstance(pid, int) else None
    if ident is None or not proc.alive(ident):
        raise Refused("job-gone", f"run {run_id}'s job {run.job or '(none)'} is not running",
                      f"nothing was sent; moxi launcher relaunch --status {run_id} shows "
                      "the run, and --from-record repairs one that exited its session")
    try:
        kill(pid, STOP_SIGNAL)
    except ProcessLookupError:
        raise Refused("job-gone", f"run {run_id}'s job ended before the stop reached it",
                      f"moxi launcher relaunch --status {run_id} shows the run") from None
    except PermissionError:
        raise Refused("stop-denied", f"run {run_id}'s job (process {pid}) is running, but "
                                     "this user may not signal it",
                      f"nothing was sent; stop it as the user it runs as, and moxi launcher "
                      f"relaunch --status {run_id} shows the run") from None
    said = ("its session is down already, so the stop is recorded and the run ends after "
            "the launch is tried" if run.mode == "repair"
            else "it ends stopped before the exit; from the exit on, it ends after the "
                 "relaunch is tried")
    return Result(exits.OK, (f"stop sent to run {run_id}: {said}",), run,
                  {"run_id": run_id, "outcome": "stop-sent", "pid": pid})


def run_line(run: store.Run, ended: Mapping[str, Any] | None = None) -> str:
    """One line for a run: what it is, and where it stands or how it ended.

    A director or outside run that relaunched its session, with its `ended` event's
    detail, says what came back: the identity, the slot, the new session, the posture,
    the model and whether comms has bound the name or could not be read.
    """
    if run.mode in ("director", "outside") and run.outcome == "relaunched" and ended:
        return _came_back_line(run, ended)
    what = f"run {run.run_id}: {run.kind} ({run.mode}) of session {run.session_id}"
    if run.slot:
        what += f" in slot {run.slot}"
    if run.open:
        return f"{what}: {run.state}"
    said = f"{what}: {run.outcome}"
    if run.word:
        said += f" ({run.word})"
    if run.new_request_id:
        said += f", new launch {run.new_request_id}"
    if run.detail:
        said += f": {run.detail}"
    step = run_next(run)
    if step is not None:
        said += f". Next: {step}"
    return said


def _came_back_line(run: store.Run, ended: Mapping[str, Any]) -> str:
    who = ended.get("identity") or f"session {run.session_id}"
    slot = f" in slot {run.slot}" if run.slot else ""
    session = ended.get("session_id") or "not known yet"
    model, how = model_words(ended.get("model"), ended.get("model_how"), whose="its")
    said = (f"run {run.run_id}: relaunched {who}{slot} as session {session}, posture "
            f"{ended.get('posture') or 'with:' + run.actor}, model {model} ({how})")
    state = ended.get("identity_state")
    if state == "held":
        said += "; comms bound"
    elif isinstance(state, str) and state.startswith(UNREADABLE):
        said += f"; comms unreadable ({state[len(UNREADABLE):].strip() or 'no detail'})"
    elif state:
        said += "; comms not yet bound"
    if run.word:
        said += f"; flagged {run.word}"
        if run.detail:
            said += f": {run.detail}"
    if run.new_request_id:
        said += f"; new launch {run.new_request_id}"
    return said


def _asked_at(events: Sequence[store.RunEvent]) -> float | None:
    """The time of the person's ask the run's job last read standing (`ASKED`), or None
    when it read none or found it ended since (`ASK_ENDED`)."""
    for event in reversed(events):
        if event.kind == ASK_ENDED:
            return None
        if event.kind == ASKED:
            at = event.detail.get("asked_at")
            return float(at) if isinstance(at, (int, float)) else None
    return None


def _ended(events: Sequence[store.RunEvent]) -> Mapping[str, Any] | None:
    """The detail of a run's last `ended` event, or None."""
    ends = [e for e in events if e.kind == "ended"]
    return ends[-1].detail if ends else None


def _detail(detail: Mapping[str, Any]) -> str:
    shown = {k: v for k, v in detail.items() if v not in (None, "") and k != "text"}
    return (" " + ", ".join(f"{k} {v}" for k, v in shown.items())) if shown else ""


def follow_run(conn: sqlite3.Connection, run_id: str, follow_s: float, *,
               clock: Callable[[], float] = time.monotonic,
               sleep: Callable[[float], None] = time.sleep) -> Result:
    """Follow a run until it ends or `follow_s` passes: its outcome (0 relaunched, 75
    held, 1 any other end), or 75 naming `--status` while it still runs."""
    deadline = clock() + follow_s
    while True:
        run = store.get_run(conn, run_id)
        if run is None:
            raise Refused("no-run", f"there is no run {run_id}", "check the run id")
        if not run.open:
            return outcome_result(run, _ended(store.run_events(conn, run_id)))
        if clock() >= deadline:
            return Result(exits.TEMPFAIL, (f"run {run_id} is still {run.state}; moxi launcher "
                                           f"relaunch --status {run_id} shows it",), run,
                          {"run_id": run_id, "outcome": run.state})
        sleep(FOLLOW_POLL_S)


def outcome_result(run: store.Run, ended: Mapping[str, Any] | None = None) -> Result:
    """An ended run as a verb's result: 0 relaunched, 75 held, 1 any other end. `ended`
    is its `ended` event's detail, for the line."""
    code = (exits.OK if run.outcome == "relaunched"
            else exits.TEMPFAIL if run.outcome == "held" else exits.ERROR)
    return Result(code, (run_line(run, ended),), run,
                  {"run_id": run.run_id, "outcome": run.outcome, "word": run.word,
                   "detail": run.detail, "new_request_id": run.new_request_id})


# -- repair -----------------------------------------------------------------------------


def _refuse_live(row: store.LaunchRow, session_id: str, turns: Any) -> None:
    """Refuse a repair of a session that is live, or whose liveness can't be read."""
    from . import resume

    api = first.turns_api(quiet=True) if turns is LOOK else turns
    live, unread = resume.liveness(row, session_id, api)
    if live is None:
        raise Refused("liveness-unread", f"whether session {session_id} is live can't be "
                                         f"read: {unread}",
                      "check `moxi doctor`, then try again; nothing was launched. If it "
                      f"repeats, {OWNER_DOCTOR}", exits.ERROR)
    if live:
        raise Refused("live", f"session {session_id} is live: the run did not take it "
                              "down", "nothing was launched; relaunch it again if it still "
                                      "needs one")


def from_record(run_id: str, *, follow: bool = True,
                caller_env: Mapping[str, str] | None = None, slots_api: Any | None = None,
                turns: Any = LOOK, settings: Mapping[str, Any] | None = None,
                conn: sqlite3.Connection | None = None,
                clock: Callable[[], float] = time.monotonic,
                sleep: Callable[[float], None] = time.sleep, sessions: Any = LOOK,
                check: Callable[[Any], Any] | None = None) -> Result:
    """Launch the session of a run that exited it and did not relaunch it, again, from
    the run's record, as the job `repair-<run>`. Raises a refusal with nothing written.

    A run still open whose job is gone is judged as ended `exc`, word `job-gone`, the
    end the repair's own insert writes for it. A run's session that is live after all (a
    refused exit, or a watch that broke while the session ran) is refused `live`, and one
    whose liveness can't be read `liveness-unread`: a repair never starts a second copy
    of the seat. Its launch, on the original run's model pin, is checked before anything
    is written, and refused `launch-check` when it would be refused. `turns` stands in
    for turns' API (None: not installed), `sessions` for sessions' and `check` for the
    launch check."""
    env = dict(os.environ if caller_env is None else caller_env)
    current = settings if settings is not None else _settings()
    with _store(conn) as c:
        run = store.get_run(c, run_id)
        if run is None:
            raise Refused("no-run", f"there is no run {run_id}", "check the run id")
        if run.kind != "relaunch":
            raise Refused("not-relaunch", f"run {run_id} is a {run.kind} run, not a relaunch",
                          "only a relaunch run is repaired")
        api = slots_api if slots_api is not None else slots.api()
        judged = run
        if run.open:
            # A run whose job is gone is judged as the repair's insert will end it.
            if not store.run_stale(run, lambda j: job.gone(j, slots_api=api)):
                raise Refused("run-open", f"run {run_id} is still {run.state}",
                              f"moxi launcher relaunch --status {run_id} follows it")
            outcome, word = store.JOB_GONE
            judged = replace(run, state="ended", outcome=outcome, word=word)
        if not job.repairable(judged, store.run_events(c, run_id)):
            raise Refused("not-repairable",
                          f"run {run_id} ended {judged.outcome}: only a run that exited its "
                          "session and did not relaunch it is repaired (relaunch-failed, "
                          "gone, exit-pending, or error after the exit)",
                          "relaunch the session again instead")
        root = job.root_run(c, run)
        for other in store.runs(c, request_id=run.request_id):
            if (other.mode == "repair" and other.outcome == "relaunched"
                    and job.root_run(c, other).run_id == root.run_id):
                raise Refused("repaired", f"run {root.run_id} was repaired already, by run "
                                          f"{other.run_id} (launch {other.new_request_id})",
                              "relaunch that launch instead")
        if api is None or not api.supported().ok:
            raise Refused("no-slots", "a repair needs slots running here", "install moxi-slots")
        row = store.get(c, run.request_id)
        if row is None:
            raise Refused("no-launch", f"the launch log holds no launch {run.request_id}",
                          "check the run id")
        _refuse_live(row, run.session_id, turns)
        chain = job.chain_of(c, row.request_id)
        recorded = root.slot or row.slot
        try:
            choice = job.choose_slot(api, recorded, root.run_id, chain)
        except api.TryAgain as exc:
            raise Refused("slots-busy", f"slots did not answer about slot {recorded}: "
                                        f"{exc}", "try again in a moment",
                          exits.TEMPFAIL) from None
        except api.SlotsError as exc:
            raise Refused("slots-failed", f"slots could not show slot {recorded}: {exc}",
                          "moxi slots list shows the slots", exits.ERROR) from None
        if choice.chain:
            raise Refused("occupied-by-chain", f"{choice.why}: the seat already runs there",
                          f"attach to slot {recorded}; nothing was launched")
        chosen = job.recorded_pin(c, root, row,
                                  sessions=job.LOOK if sessions is LOOK else sessions)
        request = job.replay_request(
            row, run_id, mode=root.mode, handoff=root.handoff_path, by=root.actor,
            slot=choice.slot, respawn=choice.respawn,
            hold=root.run_id if choice.recorded else None,
            model_pin=chosen.model if chosen.pinned else None)
        refused = (check(request) if check is not None
                   else job.launch_check(request, env=env))
        if refused is not None:
            raise Refused("launch-check", f"the repair's launch would be refused "
                                          f"({refused.code}): {refused.problem}",
                          f"{refused.hint or 'fix that'}; nothing was launched, and the "
                          "repair can be repeated")
        repair_id = store.new_run_id()
        repair = store.insert_run(
            c, kind="relaunch", mode="repair", request_id=run.request_id,
            session_id=run.session_id, by=first.actor(env),
            handoff_path=root.handoff_path, slot=recorded, pane_id=root.pane_id,
            repair_of=run.run_id, job=f"slots:{job.job_name('repair', repair_id)}",
            gone=lambda j: job.gone(j, slots_api=api), run_id=repair_id)
        failed = start_job(c, repair, "repair", api, env)
        if failed is not None:
            return failed
        if not follow:
            return Result(exits.OK, (f"repair {repair_id} of run {run_id} started; moxi "
                                     f"launcher relaunch --status {repair_id} follows it",),
                          repair, {"run_id": repair_id, "outcome": "started"})
        return follow_run(c, repair_id, float(current["relaunch.follow_s"]), clock=clock,
                          sleep=sleep)


# -- what the verbs share -------------------------------------------------------------------


def offered(found: target.Target, slots_api: Any | None = None) -> Any:
    """Refuse a target relaunch is not offered for: slots not installed or not running
    here, a launch not in a slot, a session not live, or one whose turns session offers
    no `exit`, and first a launch of a harness the launcher doesn't resume
    (`catalog.traits`, `resume`; `catalog.not_reached`). Returns slots' API."""
    if not catalog.traits(found.row.harness).resume:
        raise catalog.not_reached(found.row.harness, "relaunch")
    api = slots_api if slots_api is not None else slots.api()
    if api is None:
        raise Refused("no-slots", "relaunch needs slots, which is not installed",
                      "install moxi-slots")
    support = api.supported()
    if not support.ok:
        raise Refused("no-slots", f"relaunch needs slots, which does not run here: "
                                  f"{support.why or 'slots says so'}",
                      "relaunch runs only where slots runs, so the launcher can't "
                      f"relaunch this session here: {OWNER} rather than waking it")
    row = found.row
    if row.target != "slot" or not row.slot:
        raise Refused("not-slot", f"launch {row.request_id} runs in its {row.target}; only a "
                                  "slot launch is relaunched",
                      "launch the seat in a slot (--target slot) to relaunch it")
    if not found.live or found.session is None:
        raise Refused("not-live", f"session {found.session_id} is not live",
                      "resume it instead")
    try:
        offers = "exit" in found.session.capabilities
    except Exception as exc:
        raise target.TurnsFailed(exc) from exc
    if not offers:
        raise Refused("no-exit", f"the {row.harness} session does not offer exit through "
                                 "turns", "relaunch needs a harness turns can exit, so the "
                                          "launcher can't relaunch this session: "
                                          f"{OWNER} rather than waking it")
    return api


def _pin(row: store.LaunchRow, session_id: str, sessions: Any,
         env: Mapping[str, str]) -> pin.Pin:
    """The model a relaunch of the session would come back on, as the job reads it."""
    return pin.choose(row, session_id, sessions=pin.LOOK if sessions is LOOK else sessions,
                      env=env)


def _launch_check(row: store.LaunchRow, session_id: str, chosen: pin.Pin,
                  check: Callable[[Any], Any] | None, *, mode: str, handoff: str | None,
                  by: str, env: Mapping[str, str]) -> None:
    """Refuse `launch-check` when the relaunch's own launch, on its pin, would be
    refused now; the session's own comms name and slot are not counted against it."""
    request = job.replay_request(
        row, "check", mode=mode, handoff=handoff, by=by, slot=row.slot, hold=None,
        respawn=True, director=mode == "director",
        model_pin=chosen.model if chosen.pinned else None)
    request = replace(request, replacing=session_id)
    refused = (check(request) if check is not None
               else job.launch_check(request, env=env))
    if refused is not None:
        raise Refused("launch-check", f"the relaunch's launch would be refused "
                                      f"({refused.code}): {refused.problem}",
                      str(refused.hint or "fix that, then try again"))


def _would(chosen: pin.Pin, *, whose: str) -> str:
    """A dry run's line on the model and the launch check."""
    model, how = model_words(chosen.model, chosen.how, whose=whose)
    return f"it would come back on {model} ({how}); its launch check passes"


def model_words(model: str | None, how: str | None, *, whose: str) -> tuple[str, str]:
    """The model a relaunch comes back on and how it was chosen, in words: `pinned` is
    "pinned from <whose> transcript", `row` "the row's", `default:<reason>` "default:
    <reason>" with the harness's default model, and no `how` "not read"."""
    if how == pin.PINNED:
        return str(model), f"pinned from {whose} transcript"
    if how == pin.ROW:
        return str(model or "the row's model"), "the row's"
    if not how:
        return model or "the harness's default model", "not read"
    reason = how.partition(":")[2] if how.startswith(f"{pin.DEFAULT}:") else how
    return model or "the harness's default model", f"{pin.DEFAULT}: {reason}"


def _no_open_run(conn: sqlite3.Connection, row: store.LaunchRow, api: Any) -> None:
    """Refuse a launch with an open run whose job still runs, naming it; the insert
    itself is the rule, this says so before anything else is checked."""
    run = store.open_run(conn, row.request_id)
    if run is not None and not store.run_stale(run, lambda j: job.gone(j, slots_api=api)):
        raise store.RunOpen(run)


def job_argv(kind: str, run_id: str) -> list[str]:
    """The job's command: `moxi-launcher-job KIND RUN`, from this environment's scripts."""
    return [str(paths.script(JOB_SCRIPT)), kind, run_id]


def start_job(conn: sqlite3.Connection, run: store.Run, kind: str, api: Any,
              env: Mapping[str, str]) -> Result | None:
    """Start the run's job as a slots job, with `env` less every session's stamps, in the
    launcher's state folder. None when it started; a job that did not start ends the run
    `not-started`, and that is the result (exit 1)."""
    name = job.job_name(kind, run.run_id)
    try:
        argv = job_argv(kind, run.run_id)
        cwd = Layout(store.MODULE).state_dir(env)
        started = api.run_job(name, argv, env=common.scrub(env, modules.session_env()),
                              cwd=str(cwd))
    except FileNotFoundError as exc:
        why = str(exc)
    except api.SlotsError as exc:
        why = f"slots did not start it: {str(exc) or type(exc).__name__}"
    else:
        if started.exec in ("started", "unconfirmed"):
            return None
        why = started.exec_line or started.exec or "no verdict"
    detail = f"job {name} did not start: {why}"
    if store.end_run(conn, run.run_id, "not-started", word="not-started", detail=detail):
        store.add_run_event(conn, run.run_id, "ended", {"outcome": "not-started",
                                                        "detail": detail})
    ended = store.get_run(conn, run.run_id)
    return Result(exits.ERROR, (f"run {run.run_id} did not start: {why}",), ended,
                  {"run_id": run.run_id, "outcome": "not-started", "detail": detail})


@contextmanager
def _store(conn: sqlite3.Connection | None) -> Iterator[sqlite3.Connection]:
    if conn is not None:
        yield conn
        return
    try:
        store_conn = store.connect(create=False)
    except core_store.StoreTooNew:
        raise
    except core_store.StoreError:
        raise target.NotLaunched() from None
    try:
        yield store_conn
    finally:
        store_conn.close()


def _settings() -> Mapping[str, Any]:
    from . import settings

    return settings.current()


def _span(seconds: float) -> str:
    if seconds >= 60 and seconds % 60 == 0:
        minutes = int(seconds // 60)
        return f"{minutes} minute{'s' if minutes != 1 else ''}"
    return f"{seconds:g} seconds"


__all__ = [
    "ARMED",
    "ASKED",
    "ASK_ENDED",
    "HANDOFF_CAP",
    "JOB_SCRIPT",
    "LOOK",
    "REACHABLE",
    "Refused",
    "Result",
    "SELF_RECYCLE_HINT",
    "STALE_AGENTS",
    "UNREADABLE",
    "arm_self",
    "began",
    "call_director",
    "check_handoff",
    "director_handoff",
    "follow_run",
    "from_record",
    "is_director",
    "job_argv",
    "may_arm",
    "may_recycle",
    "model_words",
    "not_warm",
    "offered",
    "outcome_result",
    "prepare_outside_handoff",
    "run_line",
    "start_job",
    "status",
    "stop_run",
    "subagents_next",
]
