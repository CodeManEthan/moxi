"""One timer pass: close the install steps this environment carries, retry the lander
notices of each repo that has one owed (`_owed`) and the Landed lines, start the stages
the self-start finds ready and drive the rounds the driver's sweep finds due, make the
due groups of small fixes in each project whose `small_fixes` setting is `grouped` and
tell its lead of each, then, while `notices.tell_stalls` is true, record and tell work
that has started and then sat free, and list the stages that read ready with nobody on
them.

A stall is work that started (an open build, a recorded start whose commission is
ready, a round's own step that was claimed or whose design is frozen, or a switch the
lead owes), that nothing has in hand, and that nothing has touched for the whole set
time. The wait starts when a pass first finds it free. The queue owner is told every
stall of the pass in one message, and each round's lead is told its own, once; a lead
who is the owner is told once. A stall counts as told for each recipient apart, and
every message of a pass is written before the first is sent, so a pass that dies
part way loses none and sends none twice.

An install step is not a stall. An install that is behind keeps one wait for each
owner of its steps (the project's director, or the round's lead with none), and once
the set time has passed tells the queue owner, with that owner as a named copy, every
round and stage the install lacks and how to update it. Where comms offers the heads-up
(`telling.HEADS_UP_INTERFACE`), that tell carries `subject`: `<round> <stage> stuck at
<step>`, or `N stages stuck` for several, so comms sends one heads-up when the lead's
session is cold.

A stage that reads ready is not a stall. A stage of an open round's plan whose
commission reads ready (`steps.one`), with no build, no recorded start, no open queue
job and no hold (`on_hold.of`), keeps a `ready` row from the pass that first finds it
so until one finds it not so; a commission of it after the row's time, dropped since,
starts the row over, and a gap with no pass does not. Once it has read ready for
`defaults.ready_notice_days` (0: never), the queue owner is sent every such stage in one
list, each line naming its round's lead, and each lead the stages of its own rounds
that the owner has been told; a lead who is the owner gets the owner's list alone. A
stage is named to each recipient once for good, and each recipient gets at most one
list in `notices.READY_LIST_S`. The list's told rows are written and sent with the
stalls', under `["stalls", "ready", <told id>]`, with no heads-up.

`moxi-rounds-notices --ready-list` (`ready_list`) prints the list a pass would send now
and to whom, or else the next one and when it would go out, and writes nothing.

The launcher's queue is read once a pass, through `queue_read`, the one reader of it in
rounds, which also holds the rule that ties a job to a piece of work. A launcher that is
not installed gives no jobs; one that can't be read leaves the pass telling nothing.

**The pass's steps and its record.** A pass runs its steps in order, each guarded: the
install steps, the lander notices, the stall notices comms holds, the driver (its
self-start and its sweep, `driving.notices_pass`), the small fixes, the look for a lander
that is gone, usage's one pass over the builds landed before it (`build_usage.first_pass`,
which reads nothing once it is done; only while `notices.tell_stalls` is true, since with
it false the pass reads no round), the questions a chat app holds (`app_holds`, outside
`notices.tell_stalls`), and the stall reading. A fault in one fails the pass at that step in the
timer's record (`pass_record`, the loop `pass_record.NOTICES_LOOP`); the later steps
still run and the stalls are told. The third failed pass in a row is told once, to
comms' queue owner, or with none set to the lead of each round in the driver's due set,
and once more when the failed step goes through again (`_teller`). A pass that counted
its fault exits 0, so an alert on failed timer runs doesn't tell it again; rounds'
config or comms that can't be loaded, before the record, exits 1. Each error a step
stands is one line on stderr, the timer's log; a source record that is not done yet
(`install_steps.Close.pending`), the normal state of a source checkout, is not.

**A lander that is gone.** For each queue project (`lander.queue_repos`) the look reads
`lander.seen_running` first, and the queue file only when no lander runs. Builds wait
while `Queue.live` gives any; a member put aside is none, and a paused queue counts for
nothing. Two passes in a row (`LOOK_TELL_AT`) that find builds waiting with no lander
tell the names of the lander's own telling (`batching.pass_telling`) once, with `moxi
rounds queue --repo KEY`, which starts one; a lander that runs again, or nothing left
waiting, is told to the same names once. Each repo's count is a record of its own
(`pass_record.look_loop`). The timer starts no lander: its environment lacks what
signing and pushing may need, and on Windows what it starts ends with it.
"""

from __future__ import annotations

import argparse
import secrets
import sys
import time
from collections.abc import Mapping
from dataclasses import dataclass, field

from moxi import times

from . import (build_usage, builds, cut_notices, driving, ending, flows, folders, gitreads, landed, leads, log,
               needs, next_step, notices, on_hold, open_builds, pass_record, places,
               queue_file, queue_read, showing, small_fixes, stages, starting, steps,
               switches, telling, versions, write)
from .gitreads import Snapshots
from . import state as states
from . import settings as own
from .errors import RoundsError, UnfencedTest


def _lander_retries(*, env=None, comms=telling.LOAD, settings=None) -> None:
    root = queue_file.queue_dir("placeholder", env).parent
    if not root.is_dir():
        return
    loaded = own.load() if settings is None else settings
    api = telling.comms_api() if comms is telling.LOAD else comms
    for entry in sorted(root.iterdir(), key=lambda path: path.name):
        if not entry.is_dir():
            continue
        try:
            telling.handover(entry.name, env=env, comms=api)
            if _owed(entry.name, env=env, comms=api):
                _retry_repo(entry.name, env=env, comms=api, settings=loaded)
        except UnfencedTest:
            raise
        except Exception as exc:  # a later pass retries this repo's durable notices
            _say(f"{entry.name}: its lander notices wait for a later pass, as this one "
                 f"failed ({type(exc).__name__}: {exc})")


def _owed(repo: str, *, env=None, comms) -> bool:
    """Whether a retry of `repo`'s lander notices has anything to do, from one read of its
    queue file and one of the lander notices comms keeps for it. True when:

    - comms still has a send to try or to finish;
    - a result comms holds is not the newest queue row of its recipient (`_unwritten`);
    - an unresolved queue row with a teller key was never submitted to comms;
    - comms can't say what it keeps.

    Whether a lander runs is not asked, so one that hangs doesn't silence its notices.
    False with no comms, which leaves nothing to retry with."""
    if comms is None:
        return False
    try:
        kept = tuple(comms.told_records(telling.MODULE, prefix=("lander", repo)))
    except UnfencedTest:
        raise
    except Exception as exc:  # what comms keeps is unknown, so the retry looks for itself
        _say(f"{repo}: what comms keeps of its lander notices can't be read ({exc}); "
             "they are retried")
        return True
    if any(getattr(told, "state", "") == "trying" for told in kept):
        return True
    queue = queue_file.read(repo, env)
    if any(telling._needs_submission(row) and _has_teller_key(row)
           for row in telling.unresolved(queue)):
        return True
    newest = {str(row.get("key")): row for row in queue.told}
    return any(_unwritten(newest.get(key), result)
               for told in kept for key, result in _results(told))


def _has_teller_key(row: dict) -> bool:
    """Whether a queue row holds a teller key `Teller.retry` can submit it under."""
    key = row.get("teller_key")
    return isinstance(key, list) and all(isinstance(one, str) for one in key)


def _results(told) -> list[tuple[str, tuple[str, int, str]]]:
    """Each queue row key `Teller.reconcile` gives a settled teller record, with the
    delivery, try number and reason it writes there: one for each recipient, or the
    owner's row of a notice that resolved none. Empty for a record that names no source,
    which the retry passes over."""
    source = str((getattr(told, "fields", None) or {}).get("source_key") or "")
    if not source:
        return []
    sends = tuple(getattr(told, "sends", ()) or ())
    if not sends:
        why = getattr(told, "why", "") or "no recipient resolved"
        return [(f"{source}:owner", (telling.NOBODY, 0, why))]
    found = []
    for send in sends:
        tries = tuple(getattr(send, "tries", ()) or ())
        last = tries[-1] if tries else None
        state = str(getattr(send, "state", "unknown"))
        delivery = (telling.ERROR if getattr(last, "outcome", None) == telling.ERROR
                    else {"unknown": telling.NOT_SENT}.get(state, state))
        why = str(getattr(send, "why", "") or getattr(last, "why", "") or "")
        deliveries = getattr(send, "deliveries", {}) or {}
        found += [(f"{source}:{name}", (str(deliveries.get(name) or delivery), len(tries), why))
                  for name in tuple(getattr(send, "to", ()) or ())]
    return found


def _unwritten(newest: dict | None, result: tuple[str, int, str]) -> bool:
    """Whether the queue's newest row of a key lacks comms' `result` (delivery, try
    number, reason). A person closed a key whose newest row reads `dropped`, so there
    only a result that reached someone is lacking."""
    if newest is None:
        return True
    if newest.get("delivery") == telling.DROPPED and result[0] in (
            *telling.NOT_DELIVERED, *telling.IGNORED):
        return False
    return (newest.get("delivery"), newest.get("teller_try"), newest.get("why")) != result


def _retry_repo(repo: str, *, env=None, comms, settings) -> None:
    """Retry one repo's lander notices with the lander's own follow-up rules."""
    from . import batching

    passer = object.__new__(batching._Pass)
    passer.repo, passer.settings, passer.env = repo, settings, env
    passer.say = lambda _line: None
    passer.clock = time.time
    passer.lock_wait_s = write.WAIT_S
    passer.teller = telling.Teller(repo, env=env, comms=comms,
                                   say=lambda _line: None)
    try:
        retried = passer.teller.retry(reread=passer.reread_owner)
    except UnfencedTest:
        raise
    except Exception as exc:  # a later lander pass retries the same durable keys
        telling.Teller(repo, env=env, comms=comms, say=lambda _line: None).retry()
        _say(f"{repo}: its lander notices were retried without their follow-up rules, "
             f"as those failed ({type(exc).__name__}: {exc})")
        return
    for ended in retried:
        if ended.get("delivery") == telling.UNSENT:
            passer.tell_unsent(ended)


def _comms(comms, interface: int) -> tuple:
    """comms' API and its interface: loaded for `LOAD`, else `comms` at `interface`."""
    return telling.comms_at() if comms is telling.LOAD else (comms, interface)


def _retry_stalls(comms, *, env=None, now: float | None = None,
                  resend: bool = False, interface: int = telling.HEADS_UP_INTERFACE,
                  folded: notices.Book | None = None) -> list[dict]:
    """Finish teller keys already handed to comms, and, with `resend`, send again each
    told stall message comms holds nothing for. A told row that already has a sent row
    is left as it is. `folded` is the pass's book, read now when left out; each sent
    row written is folded into it."""
    if comms is None:
        return []
    try:
        comms.retry_told(telling.MODULE, prefix=("stall",))
        comms.retry_told(telling.MODULE, prefix=("stalls",))
        comms.retry_told(telling.MODULE, prefix=("lander-handover",))
        landed.retry(comms)
        cut_notices.retry(comms)
    except UnfencedTest:
        raise
    except Exception as exc:  # a later timer pass retries the same durable teller keys
        _say(f"comms can't try the round notices again yet ({type(exc).__name__}: {exc})")
    folded = notices.book(env=env) if folded is None else folded
    written = []
    for told in list(folded.told.values()):
        if told.id in folded.sent:
            continue
        held = _held_tell(comms, told.key)
        if held is None and resend:
            held = _send_told(comms, told, interface=interface)
        if held is None or _trying(held):
            continue
        event = notices.append({"event": notices.SENT, "told": told.id,
                                "delivery": _deliveries(comms, held)},
                               env=env, now=now)
        folded.add(event)
        written.append(event)
    return written


def _deliveries(comms, told) -> list[dict]:
    """One shared teller result as the rounds notice record keeps it."""
    try:
        owner = str(comms.queue_owner() or "")
    except UnfencedTest:
        raise
    except Exception as exc:
        _say(f"the queue owner can't be read ({exc}), so no delivery is marked the owner's")
        owner = ""
    rows = []
    for send in getattr(told, "sends", ()) or ():
        tries = getattr(send, "tries", ()) or ()
        last = tries[-1] if tries else None
        delivery = (telling.ERROR if getattr(last, "outcome", None) == telling.ERROR
                    else {"trying": telling.OFFLINE, "refused": telling.REFUSED,
                          "unsent": telling.UNSENT}.get(send.state, send.state))
        for name in send.to:
            rows.append({"to": name, "delivery": send.deliveries.get(name, delivery),
                         "owner": bool(owner and name == owner),
                         "why": send.why or getattr(last, "why", ""),
                         "message_id": send.message_id})
    return rows or [{"to": None, "delivery": telling.NOT_SENT, "owner": True,
                     "why": getattr(told, "why", "") or "no recipient resolved",
                     "message_id": None}]


def subject(key) -> str:
    """The heads-up subject of one stall, `key` as (round, scope, step). A whole
    round's step leaves the scope out."""
    name, scope, step = key
    where = "" if scope in (None, "", notices.WHOLE) else str(scope)
    return " ".join(one for one in (name, where) if one) + f" stuck at {step}"


def _say(line: str) -> None:
    print(f"round notices: {line}", file=sys.stderr)


def _trying(told) -> bool:
    """Whether comms still has `told` in flight, so a sent row would be early."""
    if getattr(told, "state", "") == "trying":
        return True
    return any(getattr(send, "state", "") == "trying"
               for send in (getattr(told, "sends", None) or ()))


def _held_tell(comms, key) -> object | None:
    """The teller record comms holds for `key`, or None when it holds nothing."""
    if not key:
        return None
    records = getattr(comms, "told_records", None)
    if records is None:
        return None
    try:
        found = records(telling.MODULE, prefix=tuple(key))
    except UnfencedTest:
        raise
    except Exception as exc:  # what comms holds is unknown, so the row is sent again later
        _say(f"what comms holds for the notice {list(key)} can't be read ({exc}); it is "
             "looked at again later")
        return None
    wanted = tuple(key)
    for one in found:
        if tuple(getattr(one, "key", ())) == wanted:
            return one
    return None


def _send_told(comms, told: notices.ToldRow, *, interface: int):
    """Send the message `told` already wrote, under its own key. None when comms
    raises or holds no result: no sent row is written for that. An install notice goes
    to the queue owner, with its recipient as a named copy."""
    if comms is None or not (told.recipient or told.install):
        return None
    heads = {}
    if told.heads_up and interface >= telling.HEADS_UP_INTERFACE:
        heads["heads_up"] = told.heads_up
    if told.install:
        try:
            return comms.tell(telling.MODULE, telling.SENDER, tuple(told.key),
                              [told.recipient] if told.recipient else [], told.text,
                              to_queue_owner=True, split=True, retry_reserved=True,
                              fields={"recipient": told.recipient, "told": told.id,
                                      "install": told.install}, **heads)
        except UnfencedTest:
            raise
        except Exception as exc:  # the told row stays, and the next pass sends it once
            _say(f"the install notice {told.id} can't be sent yet ({exc}); the next pass "
                 "sends it")
            return None
    fields = {"recipient": told.recipient, "told": told.id}
    if len(told.stalls) == 1:
        fields["scope"] = told.stalls[0]["scope"]
        fields["round_name"] = told.stalls[0]["name"]
        fields["step"] = told.stalls[0]["step"]
    key = tuple(told.key) or ("stalls", told.recipient, told.id)
    try:
        return comms.tell(telling.MODULE, telling.SENDER, key, [told.recipient],
                          told.text, to_queue_owner=False, split=False,
                          retry_reserved=True, fields=fields, **heads)
    except UnfencedTest:
        raise
    except Exception as exc:  # the told row stays, and the next pass sends it once
        _say(f"the notice {told.id} to {told.recipient} can't be sent yet ({exc}); the "
             "next pass sends it")
        return None


def _later(left: str, right: str) -> bool:
    """Whether `left` is after `right`. Both are event stamps. An unreadable one is
    not later."""
    then, start = notices._instant(left), notices._instant(right)
    return then is not None and start is not None and then > start


def _read_launcher(ended_since: str) -> tuple[tuple, tuple]:
    """Open and lately ended queue jobs, and running launches (`queue_read.read`).
    Empty when the launcher is not installed. Raises `RoundsError` when it is installed
    and can't be read, or is older than interface 7."""
    found = queue_read.read(ended_since, launches=True)
    if found.how == queue_read.UNREADABLE:
        raise RoundsError(f"the launcher can't be read ({found.detail})")
    return found.jobs, found.launches


def _commit_time(repo: str, branch: str) -> int | None:
    """When `branch` of `repo` was last committed, in seconds since the epoch, or
    None when the branch is absent. Raises when the repo or git can't be read."""
    _key, root = folders.root(repo)
    commit = gitreads.Git(root).branch(branch)
    if commit is None:
        return None
    return gitreads.Git(root).committed_at(commit)


def _open_job(job) -> bool:
    """Whether `job` has not ended (`queue_read.is_open`)."""
    return queue_read.is_open(job)


@dataclass
class _Piece:
    """Started work one pass can judge: `hand` is `free`, `held` (something has it,
    or it waits) or `blind` (a source it depends on can't be read)."""

    name: str
    scope: str
    step: str
    lead: str | None
    repo: str | None = None
    branch: str | None = None
    places: tuple = ()
    hand: str = "free"


def _identity(piece: _Piece) -> tuple:
    """The stall's identity. A stage's step can change and stay the same stall; a
    round's own step, and a switch, are named by the step too."""
    if piece.scope == notices.WHOLE or piece.step.startswith("switch "):
        return (piece.name, piece.scope, piece.step)
    return (piece.name, piece.scope, None)


def _row_key(row: notices.FreeRow) -> tuple:
    if row.scope == notices.WHOLE or str(row.step).startswith("switch "):
        return (row.name, row.scope, row.step)
    return (row.name, row.scope, None)


def _commission_event(state, stage_id: str) -> dict | None:
    found = None
    for event in state.history:
        if event.get("stage") != stage_id:
            continue
        if event.get("type") == "build.commissioned":
            found = event
        elif event.get("type") == "build.dropped":
            found = None
    return found


def _places_for(settings, event: dict | None, repo: str | None,
                branch: str | None) -> tuple:
    found = []
    recorded = None if event is None else event.get("worktree")
    if isinstance(recorded, str) and recorded:
        found.append(places.expand_home(recorded))
    if repo and branch:
        try:
            found.append(str(places.worktree_place(settings, repo, branch)))
        except (KeyError, TypeError, RoundsError) as exc:
            _say(f"{repo} {branch}: its worktree's place can't be worked out "
                 f"({getattr(exc, 'reason', None) or exc!r}), so a job there is not tied "
                 "to it")
    return tuple(dict.fromkeys(found))


def _lead_name(state, shown) -> str | None:
    lead = leads.of(state, getattr(shown, "project_lead", None))
    return None if lead is None else str(lead["name"])


def _own_started(state, step: str, *, name: str = "") -> bool:
    """Whether a round's own step has started and is not settled. `retro` is never
    asked. A frozen design starts `design` and `verify-design`; a claim starts the
    step it names. `name` is the round's, for the line of a step whose settling can't
    be read, which then reads as not settled."""
    if step == steps.RETRO:
        return False
    try:
        if steps.is_settled(state, step):
            return False
    except UnfencedTest:
        raise
    except RoundsError as exc:
        _say(f"{name}: whether {step} is settled can't be read ({exc.reason}); it reads "
             "as not settled")
    claimed = any(event.get("type") == "step.claimed" and event.get("step") == step
                  for event in state.history)
    frozen = (versions.current(state) is not None
              and step in (steps.DESIGN, steps.VERIFIES))
    return claimed or frozen


@dataclass
class _Install:
    """One install step a round owes: the switch, its round, and the step's owner."""

    switch: switches.Switch
    name: str
    owner: str


def _pieces(shown, settings) -> tuple[list[_Piece], list[_Install], bool, bool]:
    """Started work of one open round, its install steps, whether its switch steps
    could not be read, and whether its project's log could not be read. An install
    step is not a piece: it is told by its install."""
    state = shown.state
    lead = _lead_name(state, shown)
    project_blind = getattr(shown, "register_unreadable", None) is not None
    register = None if project_blind else getattr(shown, "register", None)
    found: list[_Piece] = []
    for stage in stages.in_plan(state):
        if stage.round is not None:
            continue
        piece = _stage_piece(shown, state, stage, lead, register, settings,
                             project_blind=project_blind)
        if piece is not None:
            found.append(piece)
    for entry in state.steps or ():
        step = str(entry.get("step") or "")
        if step == steps.RETRO:
            continue
        if step not in (steps.DESIGN, steps.VERIFIES) and not flows.is_user_step(entry):
            continue
        if _own_started(state, step, name=shown.name):
            found.append(_Piece(shown.name, notices.WHOLE, step, lead,
                                places=(str(shown.round_dir),)))
    if project_blind:
        return found, [], True, True
    try:
        due = next_step.switch_steps(state)
    except UnfencedTest:
        raise
    except Exception as exc:
        _say(f"{shown.name}: its switch steps can't be read ({type(exc).__name__}: {exc})")
        return found, [], True, False
    installs = []
    for one, _owed in due:
        if getattr(one, "kind", None) == switches.INSTALL:
            director = own.build_setting(settings, shown.name.split("/", 1)[0], "director")
            installs.append(_Install(one, shown.name, str(director or lead or "")))
            continue
        if one.stage and stages.build_of(state, one.stage) != stages.FINISHED:
            continue
        found.append(_Piece(shown.name, one.stage or notices.WHOLE, f"switch {one.id}",
                            lead))
    return found, installs, False, False


def _stage_piece(shown, state, stage, lead, register, settings, *,
                 project_blind: bool) -> _Piece | None:
    building = stages.build_of(state, stage.id)
    event = _commission_event(state, stage.id)
    build = builds.current(state, stage.id)
    repo = (build.repo if build is not None else stage.repo)
    branch = (build.branch if build is not None else stage.branch)
    if project_blind and building is not None:
        return _Piece(shown.name, stage.id, "", lead, repo, branch, hand="blind")
    if building == stages.FINISHED:
        return None
    started = building == stages.BUILDING
    if not started and starting.given(state, stage.id) is not None:
        commission = steps.one(state, steps.COMMISSION, stage.id, name=shown.name,
                               register=register)
        started = commission is not None and commission.state == steps.READY
    if not started:
        return None
    hand = "free"
    if (event is not None and building == stages.BUILDING
            and not places.made_here(event, unrecorded_is_here=True)):
        hand = "blind"
    elif (on_hold.of(state, register, stage.id) is not None
          or stages.waits_for(state, stage.id)
          or needs.unmet(state, stage.id)):
        hand = "held"
    return _Piece(shown.name, stage.id, "build", lead, repo, branch,
                  _places_for(settings, event, repo, branch), hand)


def _job_of(job, piece: _Piece) -> bool:
    """Whether `job` is a queue job of `piece`, by `queue_read.tied`: by the round and
    stage it records, or else by its folder being the work's place."""
    return queue_read.tied(job, name=piece.name,
                           stage=None if piece.scope == notices.WHOLE else piece.scope,
                           step=piece.step, places=piece.places)


def _apply_hand(piece: _Piece, jobs, launches, queues) -> str:
    if piece.hand != "free":
        return piece.hand
    queue = queues.get(piece.repo) if piece.repo else None
    if isinstance(queue, Exception):
        return "blind"
    for job in jobs:
        if _job_of(job, piece) and _open_job(job):
            return "held"
    for launch in launches:
        cwd = queue_read.field(launch, "cwd")
        if any(queue_read.same_place(cwd, one) for one in piece.places):
            return "held"
    if queue is not None and piece.scope != notices.WHOLE:
        member = queue.member(piece.name, piece.scope)
        if member is not None and member.state in (queue_file.QUEUED, queue_file.IN_BATCH):
            return "held"
    return "free"


def _id_values(event: dict):
    if isinstance(event.get("id"), str):
        yield event["id"]
    for one in event.get("findings") or ():
        if isinstance(one, Mapping) and isinstance(one.get("id"), str):
            yield one["id"]


def _event_names(event: dict, piece: _Piece) -> bool:
    if piece.scope == notices.WHOLE:
        kind = event.get("type")
        if kind == "step.claimed" and event.get("step") == piece.step:
            return True
        if kind == "design.frozen" and piece.step in (steps.DESIGN, steps.VERIFIES):
            return True
        if kind == "verdict.recorded" and (
                event.get("step") == piece.step
                or (piece.step in (steps.DESIGN, steps.VERIFIES)
                    and event.get("kind") == "design")):
            return True
        return False
    if event.get("stage") == piece.scope:
        return True
    if piece.scope in (event.get("stages") or ()):
        return True
    return any(isinstance(value, str) and (
        value == piece.scope or value.startswith(piece.scope + "."))
        for value in _id_values(event))


def _queue_names(event: dict, piece: _Piece) -> bool:
    if event.get("round") not in (None, piece.name):
        return False
    if piece.scope == notices.WHOLE:
        return event.get("round") == piece.name and not event.get("stage")
    return event.get("stage") == piece.scope


def _touched(piece: _Piece, state, free_at: str, jobs, queue) -> bool:
    """Whether something touched `piece` after `free_at`: a log event that names it
    (`act.agent` does not), a queue job of it that ended, or a new merge-queue row."""
    for event in state.history:
        if event.get("type") == "act.agent":
            continue
        if _later(str(event.get("at") or ""), free_at) and _event_names(event, piece):
            return True
    for job in jobs:
        if _job_of(job, piece) and not _open_job(job) and _later(
                str(queue_read.field(job, "ended_at") or ""), free_at):
            return True
    if queue is not None and not isinstance(queue, Exception):
        for event in queue.events:
            if _later(str(event.get("at") or ""), free_at) and _queue_names(event, piece):
                return True
    return False


def _park(open_rows: dict, piece: _Piece, begun: dict) -> None:
    """Keep a row just begun in this pass's open set, so it is not begun again."""
    open_rows[begun["id"]] = notices.FreeRow(
        begun["id"], piece.name, piece.scope, piece.step, begun["at"],
        str(begun.get("confirmed") or begun["at"]))


def _begin(piece: _Piece, *, env, now: float) -> dict:
    stamp = log.stamp(now)
    return notices.append({"event": notices.FREE, "id": secrets.token_hex(8),
                           "name": piece.name, "scope": piece.scope, "step": piece.step,
                           "confirmed": stamp}, env=env, now=now)


def _confirm(row: notices.FreeRow, step: str, *, env, now: float) -> dict:
    """A free row whose step changed: the new step, confirmed now. A row whose step is
    unchanged is confirmed by the pass row."""
    return notices.append({"event": notices.FREE, "id": row.id, "name": row.name,
                           "scope": row.scope, "step": step,
                           "confirmed": log.stamp(now)}, env=env, now=now)


def _end(identity: str, *, env, now: float) -> dict:
    return notices.append({"event": notices.ENDED, "id": identity}, env=env, now=now)


def _ended_since(folded: notices.Book, now: float) -> str:
    rows = list(folded.free.values())
    if not rows:
        return log.stamp(now)
    return min(row.at for row in rows)


def _load_rounds(settings) -> tuple[list, list[str], dict[str, set[str]]]:
    """Each round `showing.show` can see, a line for each project or round whose log
    could not be read, and, for each project whose rounds were listed, every round
    listed there, readable or not."""
    homes, failed = folders.homes(settings)
    problems = [f"{one.project}: {one.reason}" for one in failed]
    found = []
    listed: dict[str, set[str]] = {}
    for home in homes:
        try:
            slugs = folders.slugs(home.rounds_dir)
        except UnfencedTest:
            raise
        except RoundsError as exc:
            problems.append(f"{home.project}: {exc.reason}")
            continue
        names = listed.setdefault(home.project, set())
        for slug in slugs:
            name = f"{home.project}/{slug}"
            names.add(name)
            try:
                found.append(showing.show(name, settings=settings, refresh=False))
            except UnfencedTest:
                raise
            except RoundsError as exc:
                problems.append(f"{name}: {exc.reason}")
    return found, problems, listed


def _open_pairs(loaded) -> list[tuple[str, object]]:
    pairs = []
    for shown in loaded:
        state = getattr(shown, "state", None)
        if not isinstance(state, states.State) or getattr(shown, "unreadable", None):
            continue
        if ending.how(state) is not None or state.status != states.OPEN:
            continue
        pairs.append((shown.name, state))
    return pairs


def _jobs_of(piece: _Piece, jobs) -> list:
    return [job for job in jobs if _job_of(job, piece) and _open_job(job)]


def _mark_held_jobs(by_key, hands, jobs, folded: notices.Book, *, settled,
                    blind_names: set, env, now: float) -> list[dict]:
    """Write a job-held row the first time a stage's only open jobs are held, and
    end it when that stops, or when its round ended or is no longer listed
    (`settled` says which rounds were read). No message."""
    open_held = {(row.name, row.scope): row for row in folded.held.values()}
    still = set()
    written = []
    for key, (piece, _shown) in by_key.items():
        if piece.scope == notices.WHOLE or piece.step.startswith("switch "):
            continue
        if piece.hand == "blind" or hands.get(key) == "blind" or piece.name in blind_names:
            still.add((piece.name, piece.scope))
            continue
        own_jobs = _jobs_of(piece, jobs)
        if own_jobs and all(str(queue_read.field(job, "state") or "") == "held"
                            for job in own_jobs):
            still.add((piece.name, piece.scope))
            if (piece.name, piece.scope) not in open_held:
                written.append(notices.append(
                    {"event": notices.JOB_HELD, "id": "held-" + secrets.token_hex(8),
                     "name": piece.name, "scope": piece.scope}, env=env, now=now))
    for (name, scope), row in open_held.items():
        if name in blind_names or not settled(name):
            continue
        if (name, scope) not in still:
            written.append(_end(row.id, env=env, now=now))
    return written


def _group_for(groups, piece: _Piece) -> dict | None:
    if piece.scope == notices.WHOLE or piece.step.startswith("switch "):
        for group in groups:
            stage = group.get("stage")
            same_stage = piece.scope == notices.WHOLE or stage == piece.scope
            if group.get("step") == piece.step and same_stage:
                return group
        return None
    for group in groups:
        if group.get("stage") == piece.scope:
            return group
    return None


def _line(row: notices.FreeRow, group: dict) -> str:
    label = row.name if row.scope in (None, notices.WHOLE) else f"{row.name} {row.scope}"
    waits = group.get("waits") or ()
    situation = next((str(one.get("reason")) for one in waits if one.get("reason")), "")
    if not situation:
        situation = str(group.get("why") or group.get("state") or "work started")
    then = [str(one) for one in (group.get("then") or ()) if one]
    nxt = then[0] if then else next(
        (str(one.get("fix")) for one in waits if one.get("fix")), "")
    if not nxt:
        nxt = f"moxi rounds next {row.name}"
    return (f"- {label}: {situation}, untouched since {times.moment(row.at)}. "
            f"Next: {nxt}")


def _words(items) -> str:
    count = len(items)
    noun = "stage is" if count == 1 else "stages are"
    body = "\n".join(line for _row, _piece, _group, line in items)
    return (f"{count} {noun} stuck: work started, and no job, session or queue "
            f"has it now.\n{body}")


def _heads(items) -> str:
    if len(items) == 1:
        row = items[0][0]
        return subject((row.name, row.scope, row.step))
    return f"{len(items)} stages stuck"


@dataclass
class _Told:
    """Who has been told each free row: `to` the recipients by free id, `owner` the
    free ids the queue owner has been told."""

    to: dict[str, set[str]]
    owner: set[str]

    @classmethod
    def of(cls, folded: notices.Book) -> _Told:
        to: dict[str, set[str]] = {}
        owner: set[str] = set()
        for one in folded.told.values():
            for stall in one.stalls:
                to.setdefault(stall["free"], set()).add(one.recipient)
                if one.owner:
                    owner.add(stall["free"])
        return cls(to, owner)

    def owner_told(self, free_id: str) -> bool:
        return free_id in self.owner

    def lead_told(self, free_id: str, lead: str | None) -> bool:
        return not lead or lead in self.to.get(free_id, ())

    def all_told(self, free_id: str, lead: str | None) -> bool:
        return self.owner_told(free_id) and self.lead_told(free_id, lead)


def _owner_of(comms, what: str) -> str:
    """The queue owner, or empty, said on stderr, when none is set or it can't be read;
    `what` names what is then not told."""
    try:
        owner = str(comms.queue_owner() or "")
    except UnfencedTest:
        raise
    except Exception as exc:
        _say(f"the queue owner can't be read ({exc})")
        return ""
    if not owner:
        _say(f"no queue owner is set, so no {what} is told")
    return owner


def _stall_messages(ready, *, comms, told: _Told) -> list[dict]:
    """The told rows of this pass's stalls, not yet written. The queue owner gets every
    stall it has not been told; each lead gets its own rounds' stalls it has not been
    told, unless that lead is the owner."""
    if not ready or comms is None:
        return []
    owner = _owner_of(comms, "stall")
    if not owner:
        return []
    lines = []
    for row, piece, group in ready:
        step = str(group.get("step") or row.step)
        row = notices.FreeRow(row.id, row.name, row.scope, step, row.at, row.confirmed)
        lines.append((row, piece, group, _line(row, group)))
    by_lead: dict[str | None, list] = {}
    for item in lines:
        if not told.lead_told(item[0].id, item[1].lead):
            by_lead.setdefault(item[1].lead, []).append(item)
    messages = [(owner, [item for item in lines if not told.owner_told(item[0].id)])]
    for lead, theirs in by_lead.items():
        if lead and lead != owner:
            messages.append((lead, theirs))
    found = []
    for recipient, items in messages:
        if not items:
            continue
        stalls = [{"name": row.name, "scope": row.scope, "step": row.step,
                   "free": row.id, "since": row.at} for row, _piece, _group, _line in items]
        heads = (_heads(items) if any(piece.lead == recipient
                                      for _row, piece, _group, _line in items) else None)
        told_id = secrets.token_hex(8)
        found.append({"event": notices.TOLD, "id": told_id, "recipient": recipient,
                      "owner": recipient == owner, "text": _words(items),
                      "stalls": stalls, "key": ["stalls", recipient, told_id],
                      "heads_up": heads})
    return found


def _missing(steps_owed: list[dict]) -> str:
    """The install's steps as a notice lists them, each with its owner when they are
    not all one owner's."""
    named = len({one["owner"] for one in steps_owed}) > 1

    def owed(one) -> str:
        whose = f", owed by {one['owner']}" if named and one["owner"] else ""
        stage = f" {one['stage']}" if one["stage"] else ""
        return f"{one['round_name']}{stage} ({one['id']}{whose})"

    return ", ".join(owed(one) for one in steps_owed)


def _behind(installs: list[_Install], folded: notices.Book, settled, *, settings, env,
            now: float) -> tuple[list[dict], list[dict]]:
    """The installs that are behind: begin a wait for each install prefix, host and
    owner of a step there, end the wait of one no step is owed for any more once the
    rounds it named were read, and give the told row, not yet written, of each wait
    that has run the set time and was not told. The notice names every round and stage
    the install lacks, and how to update it."""
    by_place: dict[tuple[str, str], list[_Install]] = {}
    for one in installs:
        place = (str(one.switch.prefix or ""), str(one.switch.host or ""))
        by_place.setdefault(place, []).append(one)
    open_rows = {(row.prefix, row.host, row.owner): row for row in folded.behind.values()}
    told = {one.install for one in folded.told.values() if one.install}
    written: list[dict] = []
    messages: list[dict] = []
    current = set()
    for (prefix, host), rows in by_place.items():
        rows.sort(key=lambda one: (str(one.switch.at or ""), one.name,
                                   int(one.switch.raised or 0)))
        owners: dict[str, list[_Install]] = {}
        for one in rows:
            owners.setdefault(one.owner, []).append(one)
        for owner, theirs in owners.items():
            current.add((prefix, host, owner))
            row = open_rows.get((prefix, host, owner))
            if row is None:
                written.append(notices.append(
                    {"event": notices.BEHIND, "id": "behind-" + secrets.token_hex(8),
                     "prefix": prefix, "host": host, "owner": owner,
                     "rounds": sorted({one.name for one in theirs})}, env=env, now=now))
                continue
            minutes = own.round_setting(settings, theirs[0].name.split("/", 1)[0],
                                        "stall_notice_minutes")
            waited = notices.elapsed(row.at, now)
            if row.id in told or waited < float(minutes) * 60:
                continue
            steps_owed = [{"id": one.switch.id, "stage": one.switch.stage,
                           "round_name": one.name, "owner": one.owner} for one in rows]
            how = "; ".join(dict.fromkeys(
                str(one.switch.how or "update the install").rstrip(".") for one in rows))
            text = (f"The install at {prefix} on {host} has been behind for "
                    f"{max(int(minutes), int(waited // 60))} minutes. It does not carry: "
                    f"{_missing(steps_owed)}. {how}. Then close the steps with: "
                    "moxi rounds installed")
            told_id = secrets.token_hex(8)
            messages.append({"event": notices.TOLD, "id": told_id, "recipient": owner,
                             "owner": False, "text": text, "stalls": [],
                             "key": ["stalls", "install", told_id],
                             "heads_up": (f"install at {prefix} on {host} behind"
                                          if owner else None),
                             "install": row.id})
    for key, row in open_rows.items():
        if key not in current and all(settled(name) for name in row.rounds):
            written.append(_end(row.id, env=env, now=now))
    return written, messages


def _send_all(messages: list[dict], *, comms, interface: int, env,
              now: float) -> list[dict]:
    """Write every told row of the pass, then send each under its own key and write
    its sent row. A pass that dies part way leaves told rows the next pass sends."""
    written = [notices.append(one, env=env, now=now) for one in messages]
    sent = []
    for event in written:
        told = notices.told_row(event)
        held = _send_told(comms, told, interface=interface)
        if held is None or _trying(held):
            continue
        sent.append(notices.append(
            {"event": notices.SENT, "told": told.id,
             "delivery": _deliveries(comms, held)}, env=env, now=now))
    return written + sent


# -- the stages that read ready with nobody on them --------------------------------------

@dataclass
class _Ready:
    """A stage that reads ready with nobody on it: its round (`name`), its id
    (`scope`), the round's lead, since when (its `ready` row's time, or the pass's for
    a stage with none yet) and that row's id."""

    name: str
    scope: str
    lead: str | None
    since: str
    row: str | None = None
    #: The line's commission command, as `next` prints it (`next_step.commission_command`):
    #: with the kind words, and the finished line's option where the typed command
    #: would refuse without it.
    command: str = ""
    #: The configured kinds sentence, set only when the kind words are `--kind KIND`.
    kinds: str | None = None


@dataclass
class _ReadyFound:
    """What a pass reads of the ready stages: each stage found ready with nobody on it,
    by round and stage; the rounds read, with their folded logs; why each round whose
    log or project log can't be read was not, `failed` naming the ones the stall part
    does not name itself; and the rounds that ended."""

    stages: dict[tuple[str, str], _Ready] = field(default_factory=dict)
    read: dict[str, states.State] = field(default_factory=dict)
    blind: dict[str, str] = field(default_factory=dict)
    failed: set[str] = field(default_factory=set)
    ended: set[str] = field(default_factory=set)


def _ready_in(shown, state, jobs, *, settings, stamp: str) -> list[_Ready]:
    """The stages of one open round's plan that read ready with nobody on them: none
    with a build that counts, a recorded start, a hold (`on_hold.of`) or an open queue
    job (`_job_of`). A stage that stands for a child round has no commission here, so
    `steps.one` never reads it ready."""
    lead = _lead_name(state, shown)
    register = getattr(shown, "register", None)
    on_closed = getattr(shown, "on_closed", None)
    found = []
    for stage in stages.in_plan(state):
        if (stages.build_of(state, stage.id) is not None
                or starting.given(state, stage.id) is not None
                or on_hold.of(state, register, stage.id) is not None):
            continue
        if jobs:
            piece = _Piece(shown.name, stage.id, "build", lead, stage.repo, stage.branch,
                           _places_for(settings, None, stage.repo, stage.branch))
            if any(_job_of(job, piece) and _open_job(job) for job in jobs):
                continue
        commission = steps.one(state, steps.COMMISSION, stage.id, name=shown.name,
                               register=register, on_closed=on_closed)
        if commission is None or commission.state != steps.READY:
            continue
        command, kinds = next_step.commission_command(shown.name, state,
                                                      settings=settings, stage=stage.id)
        found.append(_Ready(shown.name, stage.id, lead, stamp, command=command,
                            kinds=kinds))
    return found


def _ready_found(loaded, jobs, *, settings, now: float) -> _ReadyFound:
    """The ready stages of the loaded rounds. A round whose own log, or its project's,
    can't be read is blind: nothing of it is begun, told or ended."""
    found = _ReadyFound()
    stamp = log.stamp(now)
    for shown in loaded:
        name = getattr(shown, "name", "")
        state = getattr(shown, "state", None)
        if not isinstance(state, states.State) or getattr(shown, "unreadable", None):
            found.blind[name] = "its log can't be read"
            continue
        if ending.how(state) is not None or state.status != states.OPEN:
            found.ended.add(name)
            continue
        if getattr(shown, "register_unreadable", None) is not None:
            found.blind[name] = "its project's log can't be read"
            continue
        try:
            ready = _ready_in(shown, state, jobs, settings=settings, stamp=stamp)
        except UnfencedTest:
            raise
        except Exception as exc:
            found.blind[name] = f"its log can't be read ({exc})"
            found.failed.add(name)
            continue
        found.read[name] = state
        found.stages.update(((one.name, one.scope), one) for one in ready)
    return found


def _taken_up(state, stage_id: str, since: str) -> bool:
    """Whether the round's log has a commission of the stage after `since`."""
    return any(event.get("type") == "build.commissioned" and event.get("stage") == stage_id
               and _later(str(event.get("at") or ""), since) for event in state.history)


@dataclass
class _ReadyPlan:
    """What a pass does with the ready rows: the stages to begin a row for, the rows to
    end, and every stage that reads ready after the pass, each with its wait."""

    begin: list[_Ready] = field(default_factory=list)
    end: list[str] = field(default_factory=list)
    kept: list[_Ready] = field(default_factory=list)


def _ready_plan(found: _ReadyFound, folded: notices.Book, *, gone) -> _ReadyPlan:
    """Each open ready row goes on while its stage still reads ready; it ends when the
    stage no longer does, when its round ended or is no longer listed (`gone`), or when
    the stage was commissioned after the row's time, and a new row then begins. A row
    of a blind round, or of one not read, stays as it is."""
    plan = _ReadyPlan()
    kept: set[tuple[str, str]] = set()
    for row in sorted(folded.ready.values(), key=lambda one: (one.at, one.id)):
        key = (row.name, row.scope)
        if row.name in found.blind:
            continue
        if row.name in found.ended or gone(row.name):
            plan.end.append(row.id)
            continue
        if row.name not in found.read:
            continue
        one = found.stages.get(key)
        if one is None or key in kept or _taken_up(found.read[row.name], row.scope, row.at):
            plan.end.append(row.id)
            continue
        kept.add(key)
        plan.kept.append(_Ready(one.name, one.scope, one.lead, row.at, row.id,
                                one.command, one.kinds))
    for key, one in found.stages.items():
        if key not in kept:
            plan.begin.append(one)
            plan.kept.append(one)
    plan.kept.sort(key=lambda one: (one.since, one.name, one.scope))
    return plan


@dataclass
class _ReadyTold:
    """Who has been told each stage, by round and stage, in the ready lists: `owner`
    the stages the queue owner has, `to` each stage's recipients, and `last` when each
    recipient was last sent a list, in seconds since the epoch."""

    owner: set[tuple[str, str]]
    to: dict[tuple[str, str], set[str]]
    last: dict[str, float]

    @classmethod
    def of(cls, folded: notices.Book) -> _ReadyTold:
        told = cls(set(), {}, {})
        for one in folded.told.values():
            if one.ready:
                told.add(one.recipient, one.ready, is_owner=one.owner,
                         at=notices._instant(one.at))
        return told

    def add(self, recipient: str, stages_told, *, is_owner: bool,
            at: float | None) -> None:
        for one in stages_told:
            key = (one["name"], one["scope"])
            self.to.setdefault(key, set()).add(recipient)
            if is_owner:
                self.owner.add(key)
        if at is not None:
            self.last[recipient] = max(self.last.get(recipient, at), at)

    def open_to(self, recipient: str, now: float) -> bool:
        last = self.last.get(recipient)
        return last is None or now - last >= notices.READY_LIST_S

    def copy(self) -> _ReadyTold:
        return _ReadyTold(set(self.owner), {key: set(names) for key, names in self.to.items()},
                          dict(self.last))


def _ready_days(settings, project: str) -> int:
    return int(own.round_setting(settings, project, "ready_notice_days"))


def _due_at(one: _Ready, settings) -> float | None:
    """When the stage comes due for the list, or None while its project's days are 0."""
    days = _ready_days(settings, one.name.split("/", 1)[0])
    start = notices._instant(one.since)
    if days <= 0 or start is None:
        return None
    return start + days * 86400


def _ready_words(items: list[_Ready], now: float) -> str:
    count = len(items)
    lines = ["1 stage is ready and nobody has started it." if count == 1
             else f"{count} stages are ready and nobody has started them."]
    for one in items:
        days = int(notices.elapsed(one.since, now) // 86400)
        lead = f"lead {one.lead}" if one.lead else "no lead"
        lines.append(f"- {one.name} {one.scope}: ready since {times.moment(one.since)} "
                     f"({days} {'day' if days == 1 else 'days'}), {lead}. Next: "
                     f"{one.command}")
    kinds = next((one.kinds for one in items if one.kinds), None)
    if kinds:
        lines.append(f"{kinds[0].upper()}{kinds[1:]}")
    lines.append("If one waits on purpose: moxi rounds mark ROUND STAGE --park --record PTR")
    return "\n".join(lines)


def _ready_told(recipient: str, items: list[_Ready], *, is_owner: bool,
                now: float) -> dict:
    told_id = secrets.token_hex(8)
    return {"event": notices.TOLD, "id": told_id, "recipient": recipient,
            "owner": is_owner, "text": _ready_words(items, now), "stalls": [],
            "ready": [{"name": one.name, "scope": one.scope, "row": one.row,
                       "since": one.since} for one in items],
            "key": ["stalls", "ready", told_id], "heads_up": None}


def _ready_untold(kept: list[_Ready], told: _ReadyTold, *, settings,
                  now: float) -> list[_Ready]:
    """The stages due by `now` that the owner, or their lead, has not been told."""
    found = []
    for one in kept:
        due = _due_at(one, settings)
        if due is None or now < due:
            continue
        key = (one.name, one.scope)
        if key not in told.owner or (one.lead and one.lead not in told.to.get(key, ())):
            found.append(one)
    return found


def _ready_messages(kept: list[_Ready], told: _ReadyTold, *, owner: str, settings,
                    now: float) -> list[dict]:
    """The told rows of the ready lists due by `now`, not yet written. The owner gets
    every due stage it has not been told; each lead gets the due stages of its rounds
    that the owner has been told, in this list or before, and it has not, unless that
    lead is the owner. A recipient sent a list less than `notices.READY_LIST_S` ago gets
    none."""
    due = _ready_untold(kept, told, settings=settings, now=now)
    if not due:
        return []
    found = []
    owner_told = set(told.owner)
    theirs = [one for one in due if (one.name, one.scope) not in told.owner]
    if theirs and told.open_to(owner, now):
        found.append(_ready_told(owner, theirs, is_owner=True, now=now))
        owner_told.update((one.name, one.scope) for one in theirs)
    by_lead: dict[str, list[_Ready]] = {}
    for one in due:
        key = (one.name, one.scope)
        if (one.lead and one.lead != owner and key in owner_told
                and one.lead not in told.to.get(key, ())):
            by_lead.setdefault(one.lead, []).append(one)
    for lead, items in by_lead.items():
        if told.open_to(lead, now):
            found.append(_ready_told(lead, items, is_owner=False, now=now))
    return found


def _tell_ready(loaded, jobs, folded: notices.Book, *, gone, settings, env, comms,
                now: float) -> tuple[list[dict], list[dict]]:
    """Begin and end this pass's ready rows, and give the told rows of the lists due
    now, not yet written. With no comms or no queue owner the rows stay and nothing is
    told."""
    found = _ready_found(loaded, jobs, settings=settings, now=now)
    for name in sorted(found.failed):
        _say(f"{name}: {found.blind[name]}")
    plan = _ready_plan(found, folded, gone=gone)
    written = [_end(one, env=env, now=now) for one in plan.end]
    for one in plan.begin:
        begun = notices.append({"event": notices.READY, "id": "ready-" + secrets.token_hex(8),
                                "name": one.name, "scope": one.scope}, env=env, now=now)
        one.row, one.since = begun["id"], begun["at"]
        written.append(begun)
    if comms is None:
        return written, []
    told = _ReadyTold.of(folded)
    if not _ready_untold(plan.kept, told, settings=settings, now=now):
        return written, []
    owner = _owner_of(comms, "ready stage")
    if not owner:
        return written, []
    return written, _ready_messages(plan.kept, told, owner=owner, settings=settings,
                                    now=now)


class _BuildsOnce:
    """Each repo's open builds, read once in a pass (`open_builds.read`), and given by
    round as `next` would read them for itself."""

    def __init__(self, settings):
        self.settings = settings
        self.heads = Snapshots()
        self.repos: dict[str, object] = {}

    def of(self, name: str, state) -> dict:
        opened = [one for one in builds.builds(state) if one.ended is None
                  and builds.current(state, one.stage) == one]
        found: dict = {}
        for repo in dict.fromkeys(one.repo for one in opened):
            if repo not in self.repos:
                try:
                    self.repos[repo] = open_builds.read(repo, settings=self.settings,
                                                        heads=self.heads)
                except RoundsError as exc:
                    _say(f"{repo}: its open builds can't be read ({exc.reason}), so the "
                         "stalls of its rounds read their steps without them")
                    self.repos[repo] = None
            listed = self.repos[repo]
            if listed is not None:
                found.update({one.build.stage: one for one in listed.builds
                              if one.round == name})
        return found


def _tell_free(loaded, *, settings, env, comms, interface: int, now: float,
               folded: notices.Book | None = None,
               listed: dict[str, set[str]] | None = None) -> list[dict]:
    """Judge the loaded rounds and tell the stalls that have waited, the installs that
    are behind and the stages that have read ready for the set days. A source that can't be read leaves the rows that depend on it,
    and is named on stderr. `folded` is the record as the pass read it, read now when
    left out; `listed` is each project's rounds as `_load_rounds` listed them, so the
    rows of a round no longer listed end."""
    written: list[dict] = []
    folded = notices.book(env=env) if folded is None else folded
    listed = {} if listed is None else listed

    def gone(name: str) -> bool:
        project = name.split("/", 1)[0]
        return project in listed and name not in listed[project]

    try:
        jobs, launches = _read_launcher(_ended_since(folded, now))
    except UnfencedTest:
        raise
    except Exception as exc:
        text = str(exc)
        _say(text if text.startswith("the launcher") else f"the launcher can't be read ({text})")
        return written
    prepared = []
    repos = set()
    for shown in loaded:
        name = getattr(shown, "name", "")
        state = getattr(shown, "state", None)
        if not isinstance(state, states.State):
            if getattr(shown, "unreadable", None) is not None or state is None:
                _say(f"{name}: its log can't be read")
                prepared.append((shown, None, [], False, False))
            continue
        if getattr(shown, "unreadable", None) is not None:
            _say(f"{name}: its log can't be read")
            prepared.append((shown, None, [], False, False))
            continue
        if ending.how(state) is not None or state.status != states.OPEN:
            prepared.append((shown, [], [], False, False))
            continue
        try:
            pieces, installs, switches_blind, project_blind = _pieces(shown, settings)
        except UnfencedTest:
            raise
        except Exception as exc:
            _say(f"{name}: its log can't be read ({exc})")
            prepared.append((shown, None, [], False, False))
            continue
        for piece in pieces:
            if piece.repo:
                repos.add(piece.repo)
        prepared.append((shown, pieces, installs, switches_blind, project_blind))
    queues = {}
    for repo in sorted(repos):
        try:
            queues[repo] = queue_file.read(repo, env)
        except UnfencedTest:
            raise
        except Exception as exc:
            queues[repo] = exc
            _say(f"{repo}: its merge queue can't be read ({exc})")
    open_rows = dict(folded.free)
    told = _Told.of(folded)
    seen: set[str] = set()
    switches_read: set[str] = set()
    ended_rounds: set[str] = set()
    blind_names: set[str] = set()
    by_key: dict[tuple, tuple] = {}
    hands: dict[tuple, str] = {}
    installs_owed: list[_Install] = []
    for shown, pieces, installs, switches_blind, project_blind in prepared:
        name = shown.name
        if pieces is None:
            blind_names.add(name)
            continue
        if not pieces and isinstance(getattr(shown, "state", None), states.State) and (
                ending.how(shown.state) is not None or shown.state.status != states.OPEN):
            ended_rounds.add(name)
            continue
        seen.add(name)
        installs_owed.extend(installs)
        if not switches_blind and not project_blind:
            switches_read.add(name)
        if project_blind:
            for row in open_rows.values():
                if row.name == name and row.scope != notices.WHOLE:
                    hands[_row_key(row)] = "blind"
        if switches_blind:
            for row in open_rows.values():
                if row.name == name and str(row.step).startswith("switch "):
                    hands[_row_key(row)] = "blind"
        for piece in pieces:
            key = _identity(piece)
            by_key[key] = (piece, shown)
            if hands.get(key) != "blind":
                hands[key] = _apply_hand(piece, jobs, launches, queues)

    def settled(name: str) -> bool:
        return name in seen or name in ended_rounds or gone(name)

    written.extend(_mark_held_jobs(
        by_key, hands, jobs, folded, settled=settled, blind_names=blind_names,
        env=env, now=now))
    confirmed_now: set[str] = set()

    def restart(row: notices.FreeRow, piece: _Piece) -> None:
        written.append(_end(row.id, env=env, now=now))
        open_rows.pop(row.id, None)
        begun = _begin(piece, env=env, now=now)
        written.append(begun)
        _park(open_rows, piece, begun)
        confirmed_now.add(begun["id"])

    candidates = []
    for row in list(open_rows.values()):
        key = _row_key(row)
        if row.name in blind_names or hands.get(key) == "blind":
            continue
        if row.name not in seen and row.name not in ended_rounds:
            if gone(row.name):
                written.append(_end(row.id, env=env, now=now))
                open_rows.pop(row.id, None)
            continue
        found = by_key.get(key)
        if row.name in ended_rounds or found is None or hands.get(key) == "held":
            written.append(_end(row.id, env=env, now=now))
            open_rows.pop(row.id, None)
            continue
        piece, shown = found
        queue = queues.get(piece.repo) if piece.repo else None
        if _touched(piece, shown.state, row.at, jobs, queue):
            if hands.get(key) == "free":
                restart(row, piece)
            else:
                written.append(_end(row.id, env=env, now=now))
                open_rows.pop(row.id, None)
            continue
        if notices.elapsed(row.confirmed, now) >= notices.CONFIRM_S:
            restart(row, piece)
            continue
        minutes = own.round_setting(settings, row.name.split("/", 1)[0],
                                    "stall_notice_minutes")
        due = (not told.all_told(row.id, piece.lead)
               and notices.elapsed(row.at, now) >= float(minutes) * 60)
        if due and piece.repo and piece.branch:
            try:
                committed = _commit_time(piece.repo, piece.branch)
            except UnfencedTest:
                raise
            except Exception as exc:
                _say(f"{piece.repo}: git can't be read ({exc})")
                continue
            if committed is not None and notices.elapsed(row.at, float(committed)) > 0:
                restart(row, piece)
                continue
        if due:
            candidates.append((row, piece, shown))
            continue
        confirmed_now.add(row.id)
    open_keys = {_row_key(row) for row in open_rows.values()}
    for key, (piece, _shown) in by_key.items():
        if hands.get(key) == "free" and key not in open_keys:
            begun = _begin(piece, env=env, now=now)
            written.append(begun)
            confirmed_now.add(begun["id"])
    by_round: dict[str, list] = {}
    for item in candidates:
        if item[0].id in open_rows:
            by_round.setdefault(item[0].name, []).append(item)
    ready = []
    builds_of = _BuildsOnce(settings)
    for name, items in by_round.items():
        shown = items[0][2]
        try:
            groups = next_step.groups_of(shown, settings=settings,
                                         read=builds_of.of(name, shown.state),
                                         run_trial=False) or ()
        except UnfencedTest:
            raise
        except Exception as exc:
            _say(f"{name}: its next step can't be read ({exc})")
            continue
        state = shown.state
        for row, piece, shown in items:
            group = _group_for(groups, piece)
            if group is None:
                written.append(_end(row.id, env=env, now=now))
                open_rows.pop(row.id, None)
                continue
            if notices.operator_wait(group, state):
                written.append(_end(row.id, env=env, now=now))
                open_rows.pop(row.id, None)
                begun = _begin(piece, env=env, now=now)
                written.append(begun)
                confirmed_now.add(begun["id"])
                continue
            step = str(group.get("step") or row.step)
            stamp = log.stamp(now)
            if step != row.step:
                confirmed = _confirm(row, step, env=env, now=now)
                written.append(confirmed)
                stamp = confirmed["confirmed"]
            confirmed_now.add(row.id)
            ready.append((notices.FreeRow(row.id, row.name, row.scope, step, row.at,
                                          stamp), piece, group))
    behind_rows, install_messages = _behind(installs_owed, folded, lambda name: (
        name in switches_read or name in ended_rounds or gone(name)),
        settings=settings, env=env, now=now)
    written.extend(behind_rows)
    ready_rows, ready_messages = _tell_ready(loaded, jobs, folded, gone=gone,
                                             settings=settings, env=env, comms=comms,
                                             now=now)
    written.extend(ready_rows)
    messages = _stall_messages(ready, comms=comms, told=told) + (
        install_messages if comms is not None else []) + ready_messages
    written.extend(_send_all(messages, comms=comms, interface=interface, env=env, now=now))
    unconfirmed = sorted(one for one in open_rows if one not in confirmed_now)
    written.append(notices.append({"event": notices.PASS, "unconfirmed": unconfirmed},
                                  env=env, now=now))
    return written


# -- the pass and its steps --------------------------------------------------------------

#: The steps of a pass, as its record (`pass_record`, the loop
#: `pass_record.NOTICES_LOOP`) names the step a pass failed at; the driver's own two,
#: `driving.SELF_START_STEP` and `driving.SWEEP_STEP`, are steps of it too.
INSTALL_STEP = "install steps"
LANDER_NOTICES_STEP = "lander notices"
DRIVER_STEP = "driver"
SMALL_FIXES_STEP = "small fixes"
LOOK_STEP = "lander look"
USAGE_PASS_STEP = "usage pass"
APP_HOLDS_STEP = "app holds"
STALLS_STEP = "stalls"
PASS_STEP = "pass"
#: The passes in a row that find builds waiting in a repo's queue, the queue not paused
#: and no lander alive, at which the lander's names are told; the step the look's own
#: record counts them at.
LOOK_TELL_AT = 2
NO_LANDER = "no lander"


@dataclass
class _Steps:
    """What one pass did of its steps: those it got through, and the first it failed at
    with its words. A step that failed in the pass is never through in it."""

    through: set[str] = field(default_factory=set)
    failed: tuple[str, str] | None = None
    broken: set[str] = field(default_factory=set)

    def run(self, step: str, work):
        """Run `work()` as `step`: its result, or None when it raised."""
        try:
            found = work()
        except UnfencedTest:
            raise
        except Exception as exc:  # noqa: BLE001 -- the pass goes on with its other steps
            self.mark(step, f"{type(exc).__name__}: {exc}")
            return None
        self.mark(step, None)
        return found

    def mark(self, step: str, words: str | None) -> None:
        """`step` went through (`words` None) or failed with `words`, said on stderr."""
        if words is None:
            if step not in self.broken:
                self.through.add(step)
            return
        _say(f"the step {step} failed: {words}; the pass goes on")
        self.broken.add(step)
        self.through.discard(step)
        if self.failed is None:
            self.failed = (step, words)


def _fails_text(record: pass_record.Record) -> str:
    when = times.near(record.since) if record.since else "an unknown time"
    return (f"the round notice timer: {record.failed} passes in a row failed, since "
            f"{when}; the newest at the step {record.step}: {record.words}. It tries "
            "again at each of its passes, every 15 minutes, and says here once when that "
            "step goes through again. moxi doctor's row notice timer shows the count, and "
            "the timer's own log the words of each pass.")


def _teller(api, *, settings, env) -> pass_record.Telling:
    """How the timer tells that its passes fail: to comms' queue owner, or, with none
    set, to the lead of each round in the driver's due set (`driving.due_leads`)."""
    return pass_record.Telling(
        "the round notice timer", api,
        leads=lambda: driving.due_leads(settings=settings, env=env),
        fix="moxi doctor's row notice timer shows the count.", say=_say,
        fails_text=_fails_text)


def _start_ready(*, settings, env, comms) -> list[tuple[str, str | None]]:
    """The driver's pass, before stalls are read, so a stage it commissions or a step
    it queues is not a stall of this pass: every stage that reads ready in a project
    where the self-start is on is started, then the driver's sweep drives its due rounds
    (`driving.notices_pass`). Gives each of the driver's steps with its fault's words,
    None where it went through."""
    return driving.notices_pass(by=telling.SENDER, settings=settings, comms=comms,
                                env=env, say=_say)


def _group_small_fixes(*, settings, env, comms, now: float) -> None:
    """The small fixes' pass: each due group of a project whose setting is `grouped`
    is made and its lead told (`small_fixes.pass_due`), each error it stands said."""
    small_fixes.pass_due(settings=settings, comms=comms, env=env, now=log.stamp(now),
                         say=_say)


def _app_holds(*, settings, env, comms) -> None:
    """The questions a chat app holds: let go of those whose quiet spell or count has
    come (`app_holds.release`), then send each putter the message it is owed
    (`app_holds.send_owed`). Runs whatever `notices.tell_stalls` says."""
    from . import app_holds

    app_holds.release(at=app_holds.AT_PASS, settings=settings, env=env, comms=comms)
    app_holds.send_owed(settings=settings, env=env, comms=comms)


def _close_installed(*, settings, opened=None) -> None:
    """Close the install steps this environment carries. `opened` is the open rounds
    already read, so the stall scan does not walk them again. Each round it skipped is
    said; a record that is not done yet (`pending`) is the normal state of a source
    checkout, and is not."""
    from . import install_steps

    kwargs = {"by": telling.SENDER, "settings": settings}
    if opened is not None:
        kwargs["opened"] = opened
    closed = install_steps.installed(**kwargs)
    for line in getattr(closed, "skipped", None) or ():
        _say(f"an install step was not closed: {line}")


def _look_for_landers(*, settings, env, comms) -> str | None:
    """The look for a lander that is gone, in each queue project (`lander.queue_repos`):
    a lander that runs ends the repo's count (`_look`); else its queue is read, and
    builds waiting in a queue that is not paused count one pass. The words of the
    look's fault where no repo's look went through and one failed, else None; a repo
    whose look fails is said and stops no other."""
    from . import lander

    faults: list[str] = []
    went = False
    for repo in lander.queue_repos(settings):
        try:
            _look(repo, settings=settings, env=env, comms=comms)
        except UnfencedTest:
            raise
        except Exception as exc:  # noqa: BLE001 -- one repo stops no other
            words = f"{repo}: {type(exc).__name__}: {exc}"
            _say(f"{repo}: whether a lander runs or builds wait can't be read "
                 f"({type(exc).__name__}: {exc})")
            faults.append(words)
        else:
            went = True
    return faults[0] if faults and not went else None


def _look(repo: str, *, settings, env, comms) -> None:
    """One repo's look: `lander.seen_running` first, and the queue file only when no
    lander runs. Two passes in a row that find builds waiting (`Queue.live`), the queue
    not paused and no lander, tell the lander's names once (`_look_telling`); a lander
    that runs again, or nothing left waiting, is told to the same names once. A paused
    queue counts for nothing."""
    from . import lander

    loop = pass_record.look_loop(repo)
    record = pass_record.read(loop, env)
    pending = record.failed or record.ended is not None or bool(record.owed)
    if lander.seen_running(repo, env):
        if pending:
            pass_record.end(loop, through={NO_LANDER}, env=env,
                            telling=_look_telling(repo, comms=comms, env=env))
        return
    queue = queue_file.read(repo, env)
    if queue.paused is not None:
        if pending:
            pass_record.end(loop, counts=False, env=env,
                            telling=_look_telling(repo, comms=comms, env=env))
        return
    waiting = queue.live()
    if waiting:
        pass_record.end(loop, env=env, telling=_look_telling(repo, comms=comms, env=env),
                        failed=(NO_LANDER, f"{len(waiting)} build(s) wait in its queue "
                                           "and no lander runs"))
    elif pending:
        pass_record.clear(loop, env=env, telling=_look_telling(repo, comms=comms, env=env))


def _look_telling(repo: str, *, comms, env) -> pass_record.Telling:
    """How the look tells a lander that is gone: to the names of the lander's own
    telling (`batching.pass_telling`: the queue owner and the project's director, else
    the leads of the waiting builds), at the `LOOK_TELL_AT`th pass, in words of its
    own."""
    import dataclasses

    from . import batching

    def fails(record: pass_record.Record) -> str:
        when = times.near(record.since) if record.since else "an unknown time"
        return (f"the lander of {repo}: builds wait in its queue and no lander runs, at "
                f"{record.failed} passes of the round notice timer in a row, since {when}"
                f" ({record.words}). A lander that was stopped, or lost at a reboot, "
                "starts again at the repo's next finish, next or queue; the timer starts "
                f"none. Start one with: moxi rounds queue --repo {repo}. This is said "
                "here once more when a lander runs again or nothing waits.")

    base = batching.pass_telling(repo, comms=comms, env=env, say=_say)
    return dataclasses.replace(
        base, tell_at=LOOK_TELL_AT, fix=f"moxi rounds queue --repo {repo} starts one.",
        fails_text=fails,
        runs_text=lambda _record: f"the lander of {repo} runs again.",
        cleared_text=lambda _record: (f"the lander of {repo}: nothing waits in its queue "
                                      "any more."))


def scan(*, settings=None, env=None, comms=telling.LOAD,
         interface: int = telling.HEADS_UP_INTERFACE, clock=time.time) -> list[dict]:
    """Run one pass: close the install steps this environment carries, retry lander
    notices, start the stages the self-start finds ready, make the due groups of small
    fixes, look for a lander that is gone, then record stalls and tell the ones that
    have been free for the set time, and the stages that have read ready with nobody on
    them for the set days. Return the notice events this pass appended. While
    `notices.tell_stalls` is false it reads no round for stalls and records none.
    `comms` is comms' API at `interface` (None for none), `LOAD` to load it. The whole
    pass reads each needed round's log once while it is unchanged, and folds the stall
    record once.

    Each step is guarded: a fault in one fails the pass at that step in the timer's
    record (`pass_record`, the loop `pass_record.NOTICES_LOOP`), is said on stderr, and
    the later steps still run; the record tells the third failed pass in a row once,
    and its end once (`_teller`). Raises only what comes before the record: rounds'
    config or comms that can't be loaded, and the test fence."""
    with needs.reading():
        return _scan(settings=settings, env=env, comms=comms, interface=interface,
                     clock=clock)


def _scan(*, settings, env, comms, interface: int, clock) -> list[dict]:
    """`scan`'s pass, inside its block."""
    settings = own.load() if settings is None else settings
    now = clock()
    api, interface = _comms(comms, interface)
    teller = _teller(api, settings=settings, env=env)
    pass_record.begin(pass_record.NOTICES_LOOP, telling=teller, env=env)
    done = _Steps()
    written: list[dict] = []
    try:
        written = _steps(done, settings=settings, env=env, api=api, interface=interface,
                         now=now)
    except UnfencedTest:
        raise
    except Exception as exc:  # noqa: BLE001 -- counted, and the next pass runs
        done.mark(PASS_STEP, f"{type(exc).__name__}: {exc}")
    else:
        done.mark(PASS_STEP, None)
    pass_record.end(pass_record.NOTICES_LOOP, failed=done.failed, through=done.through,
                    telling=teller, env=env)
    return written


def _steps(done: _Steps, *, settings, env, api, interface: int, now: float) -> list[dict]:
    """The steps of one pass, in order, each run through `done`."""
    stalls_on = bool(settings["notices.tell_stalls"])
    loaded = None
    listed: dict[str, set[str]] = {}
    if stalls_on:
        read = done.run(STALLS_STEP, lambda: _load_rounds(settings))
        if read is not None:
            loaded, problems, listed = read
            for line in problems:
                _say(line)
    opened = None if loaded is None else _open_pairs(loaded)
    done.run(INSTALL_STEP, lambda: _close_installed(settings=settings, opened=opened))
    done.run(LANDER_NOTICES_STEP,
             lambda: _lander_retries(env=env, comms=api, settings=settings))

    def retried():
        folded = notices.book(env=env) if api is not None or stalls_on else None
        return folded, _retry_stalls(api, env=env, now=now, resend=stalls_on,
                                     interface=interface, folded=folded)

    folded, written = done.run(STALLS_STEP, retried) or (None, [])
    for step, words in done.run(DRIVER_STEP, lambda: _start_ready(
            settings=settings, env=env, comms=api)) or ():
        done.mark(step, words)
    done.run(SMALL_FIXES_STEP, lambda: _group_small_fixes(settings=settings, env=env,
                                                          comms=api, now=now))
    fault = done.run(LOOK_STEP, lambda: _look_for_landers(settings=settings, env=env,
                                                          comms=api))
    if fault:
        done.mark(LOOK_STEP, fault)
    if stalls_on:
        done.run(USAGE_PASS_STEP, lambda: build_usage.first_pass(settings=settings))
    done.run(APP_HOLDS_STEP, lambda: _app_holds(settings=settings, env=env, comms=api))
    if not stalls_on or loaded is None:
        return written
    told = done.run(STALLS_STEP, lambda: _tell_free(
        loaded, settings=settings, env=env, comms=api, interface=interface, now=now,
        folded=folded, listed=listed))
    return written + (told or [])


def ready_list(*, settings=None, env=None, comms=telling.LOAD, clock=time.time,
               say=print) -> int:
    """Print, through `say`, each ready list a pass would send now: its recipient, then
    its whole text. Where none is due, print the next lists instead, each as it would
    read at the moment it would go out if nothing changes, the first in full and any
    later ones in one line with their count; a stage with no `ready` row counts as
    found now. Write nothing: no row, no message, no index, no started stage, no group
    of small fixes and no closed install step. Return 0, or 1 when the launcher can't be
    read. What can't be read is named on stderr, as a pass names it."""
    with needs.reading():
        return _ready_list(settings=settings, env=env, comms=comms, clock=clock, say=say)


def _ready_list(*, settings, env, comms, clock, say) -> int:
    """`ready_list`, inside its block."""
    settings = own.load() if settings is None else settings
    now = clock()
    if not settings["notices.tell_stalls"]:
        say("notices.tell_stalls is false: no stage is listed, told or shown as ready.")
        return 0
    if not settings["notices.timer"]:
        say("notices.timer is false: no pass runs, so nothing is sent until it is true.")
    loaded, problems, listed = _load_rounds(settings)
    for line in problems:
        _say(line)
    folded = notices.book(env=env)
    try:
        jobs, _launches = _read_launcher(_ended_since(folded, now))
    except UnfencedTest:
        raise
    except Exception as exc:
        text = str(exc)
        _say(text if text.startswith("the launcher") else f"the launcher can't be read ({text})")
        return 1
    found = _ready_found(loaded, jobs, settings=settings, now=now)
    for name, why in sorted(found.blind.items()):
        _say(f"{name}: {why}")

    def gone(name: str) -> bool:
        project = name.split("/", 1)[0]
        return project in listed and name not in listed[project]

    plan = _ready_plan(found, folded, gone=gone)
    for project in sorted({one.name.split("/", 1)[0] for one in plan.kept}):
        if _ready_days(settings, project) <= 0:
            say(f"{project}: ready_notice_days is 0, so no list names its stages.")
    api, _interface = _comms(comms, telling.HEADS_UP_INTERFACE)
    owner = ""
    if api is None:
        say("comms is not available, so nothing would be sent. The queue owner's list "
            "would read:")
    else:
        try:
            owner = str(api.queue_owner() or "")
        except UnfencedTest:
            raise
        except Exception as exc:
            _say(f"the queue owner can't be read ({exc})")
        if not owner:
            say("no queue owner is set, so nothing would be sent. The queue owner's list "
                "would read:")
    told = _ReadyTold.of(folded)

    def lists_at(at: float, told_now: _ReadyTold) -> list[dict]:
        found_now = _ready_messages(plan.kept, told_now, owner=owner, settings=settings,
                                    now=at)
        return found_now if owner else [one for one in found_now if one["owner"]]

    due = lists_at(now, told)
    if due:
        if owner:
            say("A pass now would send:")
        _say_lists(due, owner=owner, say=say)
        return 0
    later = _later_lists(plan.kept, told, settings=settings, now=now, lists_at=lists_at)
    if not later:
        say("Nothing is due now, and no stage that reads ready now would come due.")
        return 0
    first_at, first = later[0]
    say(f"Nothing is due now. The next list would go out at the first pass from "
        f"{times.moment(log.stamp(first_at))}, if nothing changes:")
    _say_lists(first, owner=owner, say=say)
    if len(later) > 1:
        count = len(later) - 1
        say(f"{count} later {'list' if count == 1 else 'lists'} would follow.")
    return 0


def _later_lists(kept: list[_Ready], told: _ReadyTold, *, settings, now: float,
                 lists_at) -> list[tuple[float, list[dict]]]:
    """Each later moment a list would go out if nothing changes, with its told rows:
    the moments a stage comes due or a recipient's day runs out, each list counted as
    told before the next is looked for."""
    told = told.copy()
    found: list[tuple[float, list[dict]]] = []
    at = now
    for _round in range(2 * len(kept) + 2):
        dues = (_due_at(one, settings) for one in kept)
        moments = sorted({*(due for due in dues if due is not None),
                          *(last + notices.READY_LIST_S for last in told.last.values())})
        nxt = None
        for moment in (one for one in moments if one > at):
            sent = lists_at(moment, told)
            if sent:
                nxt = (moment, sent)
                break
        if nxt is None:
            break
        found.append(nxt)
        at = nxt[0]
        for one in nxt[1]:
            told.add(one["recipient"], one["ready"], is_owner=one["owner"], at=at)
    return found


def _say_lists(messages: list[dict], *, owner: str, say) -> None:
    for one in messages:
        if not one["owner"]:
            who = one["recipient"]
        elif owner:
            who = f"{owner}, the queue owner"
        else:
            who = "the queue owner"
        say(f"To {who}:")
        say(one["text"])
        say("")


def main(argv: list[str] | None = None) -> int:
    """Run one timer pass; with `--ready-list`, print the ready list a pass would send
    and write nothing (`ready_list`). `argv` is the arguments, `sys.argv` when left
    out; any other argument is a usage error, exit 2."""
    parser = argparse.ArgumentParser(
        prog="moxi-rounds-notices", allow_abbrev=False,
        description="Run one round notice pass: retry notices, start ready stages, "
                    "make the due groups of small fixes, and tell stalls and the "
                    "stages ready with nobody on them.")
    parser.add_argument("--ready-list", action="store_true",
                        help="print the ready list a pass would send now, and to whom, "
                             "or the next one and when it would go out; write nothing")
    args = parser.parse_args(sys.argv[1:] if argv is None else argv)
    try:
        if args.ready_list:
            return ready_list()
        scan()
    except UnfencedTest:
        raise
    except Exception as exc:  # timer logs need a concise actionable failure
        print(f"round notices: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())


__all__ = ["main", "ready_list", "scan", "subject"]
