"""What `moxi rounds queue` says of a repo's queue, as lines: whether a lander runs, the
critical hold while it is on, the member it is for and where that member is, and each
batch it lets finish first, with its estimated CI left and when it is ended if still
running (`hold_lines`), a pause, its reason and what still lands meanwhile
(`still_lands`), a wait on something outside the queue, each running batch and its
CI reading, the batch below a stacked batch, the stack's count when members wait at its
cap, what keeps members from a batch beside a hunt and whether urgent ones stack on the
beside batch (`beside_line`), or the CI run it waits on to end,
each member still in the queue in the order it is taken, with its level (`member_line`),
each build marked urgent before levels that is out of it (ejected or left) and each one
out of it whose level now stands it before the plain level (as `level_of` reads its
round), the target's last full run
(and, where a batch was read by it, the candidate's ref), the newest landing and its
candidate's run (a carried landing names the head it was carried onto), a running
batch whose carry's check runs (`carry check at` the merge, onto its head, for how long,
and the check's log; started by a lander that has ended when none runs), one whose carry a
process of an ended check holds (`carry held`), a running batch that has been carried and not yet landed
(`carrying onto` that head), a running batch whose local check waits for its place or runs
(`local check waiting or running`, for how long, and `local.log`; started by a lander
that has ended when none runs), a full run still running at the newest head read, and the
messages the lander could not send.
After the target's last full run it names each test on the rolling flake list.
`count_lines` gives the lines `moxi rounds queue` prints after those: the builds of the
repo not completed, started or not, with their rounds; the started ones by step; and
those new, landed and dropped since a time, with whose the builds started since are
(`build_count`).

Everything said is read from the queue file (`queue_file.read`), and the lander's count
of failed passes from its record (`pass_record`), named after a pause; nothing is
written.

**Levels.** A member's level and rank are the member's own, as the queue file holds
them, since that is what the lander acts on; the queue file holds no kind, so its kind
is the round's, and only where the round's level line names the member's level. A plain
member (`levels.is_plain`) says nothing of its level, a member marked urgent before
levels says `urgent (by NAME)`, any other says its level in `levels.words`, a member at
the level that never runs adds `not taken until released`, and one in a running batch
built while it stood at another level says the level the batch keeps until it ends.
`data` gives the same as data for `moxi rounds queue --json`: the critical hold, the
members in the queue's order and the builds out of it that the lines list.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import TYPE_CHECKING

from moxi import times

from . import (critical_hold, levels, pass_record, queue_file, queue_log, retesting, telling,
               write)

if TYPE_CHECKING:
    from . import build_count

#: How many of the messages that reached no name are listed, newest last.
UNDELIVERED_SHOWN = 5
#: How many logs that can't be read `count_lines` names, one a line, before it counts
#: the rest.
UNREAD_SHOWN = 3
#: What a member's line says of a member at the level that never runs, out of a batch.
NOT_TAKEN = "not taken until released"

#: What `level_of(name, stage)` gives of a member's round: None when it can't be read,
#: else `{"open", "level", "kind", "rank", "as_set", "old_urgent", "record"}`
#: (`build_count.level_of`).
LevelOf = Callable[[str, str], "dict | None"]


def lines(queue: queue_file.Queue, *, lander_runs: bool,
          started: str | None = None, batches_at_once: int = 1,
          now_s: float | None = None,
          level_of: LevelOf | None = None,
          passes: pass_record.Record | None = None) -> list[str]:
    """The lines for `queue`. `lander_runs` says whether a lander holds the repo's lock,
    `started` how one was started by this command, None when none was, and `now_s` the
    clock used for the seven-day flake list. None reads the clock now. `passes` is the
    lander's record of failed passes (`pass_record`), named after a pause while its
    count is above 0.
    `level_of(name, stage)` gives what the member's round says of the stage's open
    build (`LevelOf`): a member's kind, and whether a build out of the queue is still
    marked urgent or now stands before the plain level. With none, no member has a kind,
    an ejected or left member marked urgent before levels is listed, and no other one."""
    if now_s is None:
        import time

        now_s = time.time()
    said = [f"queue of {queue.repo}"]
    if started is not None:
        said.append(f"lander: started ({started}), since a member waits and none ran")  # noqa: MX7 -- started is the service action's words
    else:
        said.append("lander: running" if lander_runs else "lander: none running")
    said.extend(hold_lines(queue, now_s))
    if queue.paused is not None:
        said.append(f"paused: {queue.paused}")
        lands = still_lands(queue)
        said.append(f"  fix: moxi rounds queue --repo {queue.repo} --resume, once that is "
                    "dealt with" + ("" if lands is None else f"; {lands} still land meanwhile"))
    if passes is not None and passes.failing:
        said.append(f"failing: the lander's {passes.line()}")
        if passes.nobody:
            said.append("  nobody is named to hear of it: set comms' policy.queue_owner "
                        f"or rounds' projects.{queue.repo}.director")
    if queue.waiting_on is not None:
        said.append(f"waiting: {queue.waiting_on.get('reason')}")
    if queue.keyring_wait is not None:
        said.append(f"waiting: {queue.keyring_wait['reason']}")
    said.extend(move_lines(queue))
    for running in queue.running_batches():
        read = next((one for one in reversed(running.runs) if one.get("kind") == "read"),
                    None)
        run = read or {}
        reading = run.get("reading") or "not read yet"
        url = f"   {run['url']}" if run.get("url") else ""
        pending = _running(run)
        if pending is not None:
            reading = pending
        carrying = _carrying(queue.repo, running, now_s,
                             lander_runs=lander_runs or started is not None)
        stacked = _stacked(queue, running)
        local = _local_check(queue.repo, running, now_s,
                             lander_runs=lander_runs or started is not None)
        said.append(f"batch {running.id} on {running.main[:12]}: {len(running.members)} "
                    f"member(s), CI {reading}{stacked}{carrying}{local}{url}")
    running = queue.running_batches()
    checking = batches_at_once > 1 and any(_carry_checked(one) for one in running)
    counted = ([one for one in running if queue_file.deciding_jobs_run(one)] if checking
               else running)
    if (queue.waiting() and len(counted) >= batches_at_once
            and not any(one.source for one in running) and not queue.regrouped()):
        counts = ("batches whose deciding jobs run while a carry's check runs" if checking
                  else "batches running")
        said.append(f"stack: {len(counted)}/{batches_at_once} {counts}; members "
                    "wait at batches_at_once")
    beside = beside_line(queue, batches_at_once=batches_at_once)
    if beside is not None:
        said.append(beside)
    members = queue.queued()
    if not members:
        said.append("members: none waiting")
    plain = _plain_name(queue)
    for position, member in enumerate(members, start=1):
        said.append(f"  {position}. "
                    f"{member_line(queue, member, _facts(level_of, member), plain)}")
    urgent_out, ahead = out_of_queue(queue, level_of)
    if urgent_out:
        said.append("urgent, out of the queue:")
    for member, _facts_now in urgent_out:
        said.append(f"  {member.name} {member.stage} at {member.tip[:12]}, "
                    f"{member.state}: {member.reason}; {queue_log.STAYS_URGENT}")
    if ahead:
        said.append("ahead of the plain level, out of the queue:")
    for member, facts in ahead:
        said.append(f"  {member.name} {member.stage} at {member.tip[:12]}, "
                    f"{member.state}: {member.reason}; it keeps "
                    f"{levels.facts_words(facts, plain())} when it is finished again")
    holds = queue.held()
    if holds:
        said.append("held aside:")
    for member in holds:
        why = member.reason or "comparison did not prove the failure new"
        said.append(f"  {member.name} {member.stage} at {member.tip[:12]}: {why}; "
                    "other builds keep landing")
        said.append(f"    retry: moxi rounds finish {member.name} {member.stage}")
        said.append(f"    leave: moxi rounds finish {member.name} {member.stage} --leave")
    if queue.mains:
        last = queue.mains[-1]
        said.append(f"main's last full run: {last['event']} at "
                    f"{str(last.get('head'))[:12]}, run {last.get('run')}"
                    + candidates_run(queue, last))
    for flaky in retesting.flake_list(queue.events, now_s):
        said.append(f"flaky at main: {flaky['key']}, excused {flaky['count']} times in "
                    f"the last seven days, newest {times.moment(flaky['newest'])} "
                    f"(batch {flaky['batch']}); off the list {times.moment(flaky['off_s'])} "
                    "unless excused again")
    landing = landing_line(queue)
    if landing is not None:
        said.append(landing)
    head_read = next((one for one in reversed(queue.head_runs)
                      if one.get("kind") == "read"), None)
    if (head_read is not None and _running(head_read) is not None
            and queue.main_at(str(head_read.get("head"))) is None):
        said.append(f"main's full run at {str(head_read.get('head'))[:12]}: "
                    f"{_running(head_read)}")
    spell = spell_line(queue)
    if spell is not None:
        said.append(spell)
    for one in queue.head_runs:
        if one.get("kind") == "gave up" and one.get("ref"):
            said.append(f"main's full run at {str(one.get('head'))[:12]} never started: "
                        f"{one.get('ref')} was pushed twice")
        elif one.get("kind") == "gave up" and one.get("why") == "no ref":
            what = ("was cancelled" if one.get("reading") == "cancelled" else
                    "never showed")
            said.append(f"main's full run at {str(one.get('head'))[:12]} {what}, "
                        "and the ci setting names no ref to push it to")
    return said + told_lines(queue)


def still_lands(queue: queue_file.Queue) -> str | None:
    """What the lander still takes while `queue` is paused, in words, as the pause's
    notice and the `paused:` lines say it: `builds at critical` for each configured level
    that declares `lands_while_paused` (`critical or hotfix` for two), with queued builds
    named when their saved eligibility differs. Last come those in the old urgent place
    (`queue_file.URGENT_BAND`), which the lander can take while paused. None when nothing
    does."""
    names = [level.name for level in queue.level_table() if level.lands_while_paused]
    added = []
    excepted = []
    old = False
    for member in queue.queued():
        band = member.band
        if band == queue_file.URGENT_BAND:
            old = True
            continue
        takes = band != queue_file.NEVER_BAND and member.lands_while_paused
        named = member.level in names
        if takes and not named:
            added.append(f"{member.name} {member.stage}")
        elif named and not takes:
            excepted.append(f"{member.name} {member.stage}")

    said = []
    if names:
        which = names[0] if len(names) == 1 else f"{', '.join(names[:-1])} or {names[-1]}"
        clause = f"builds at {which}"
        if excepted:
            clause += f" (not {', '.join(excepted)}, set before the levels changed)"
        said.append(clause)
    if added:
        builds = "those" if said else "builds"
        said.append(f"{builds} set to land while paused before the levels changed "
                    f"({', '.join(added)})")
    if old:
        builds = "those" if said else "builds"
        said.append(f"{builds} marked urgent before levels")
    return " and ".join(said) if said else None


def _plain_name(queue: queue_file.Queue) -> Callable[[], str]:
    """The plain level's name, read from the queue's levels (rounds' config) the first
    time a line needs to name it, and never otherwise."""
    found: list[str] = []

    def name() -> str:
        if not found:
            found.append(levels.plain(queue.level_table()).name)
        return found[0]

    return name


def _facts(level_of: LevelOf | None, member: queue_file.Member) -> dict | None:
    return None if level_of is None else level_of(member.name, member.stage)


def member_kind(member: queue_file.Member, facts: dict | None) -> str | None:
    """A member's kind: its round's, where the round's level line names the member's
    level; None where the round can't be read or names another level."""
    if facts is None or member.level is None or facts.get("level") != member.level:
        return None
    return facts.get("kind")


def _same_level(one: str | None, other: str | None, plain: Callable[[], str]) -> bool:
    """Whether two recorded level names are the same level, None being the plain one."""
    return one == other or (one or plain()) == (other or plain())


def member_line(queue: queue_file.Queue, member: queue_file.Member, facts: dict | None,
                plain: Callable[[], str]) -> str:
    """A member's line after its position: the build and its tip, then its level as the
    member holds it (nothing for a plain member, `urgent (by NAME)` for one marked
    urgent before levels, else `levels.words`, with `not taken until released` at the
    level that never runs), the running batch it is in, with the level that batch was
    built at where that is another, and its lock waits. `facts` is what its round says
    (`LevelOf`), for its kind; `plain` gives the plain level's name."""
    level = ""
    if member.old_urgent:
        level = f", urgent (by {member.urgent_by or member.by})"
    elif not levels.is_plain(member.level, member.as_set, member.rank):
        level = ", " + levels.words(member.level, member_kind(member, facts), member.rank)
    where = ""
    if member.state == queue_file.IN_BATCH:
        where = f", in batch {member.batch}"
        if not _same_level(member.batch_level, member.level, plain):
            where += f" at {member.batch_level or plain()} until it ends"
    elif member.level is not None and member.runs == queue_file.NEVER:
        level += f": {NOT_TAKEN}"
    waits = _lock_waits(queue, member)
    waiting = "" if not waits else ", " + "; ".join(waits)
    return f"{member.name} {member.stage} at {member.tip[:12]}{level}{where}{waiting}"


def out_of_queue(queue: queue_file.Queue, level_of: LevelOf | None
                 ) -> tuple[list[tuple[queue_file.Member, dict | None]],
                            list[tuple[queue_file.Member, dict]]]:
    """The members ejected or left that the lines list out of the queue, each with what
    its round says (`LevelOf`): those marked urgent before levels whose build is still
    marked urgent (with no `level_of`, every one that the queue file marks so); then
    those whose build is still open and whose level now, from the round, stands before
    the plain level (its `as_set`'s `side`), none with no `level_of`. A member whose
    round can't be read is in neither."""
    ended = [one for one in queue.members.values()
             if one.state in (queue_file.EJECTED, queue_file.LEFT)]
    urgent: list[tuple[queue_file.Member, dict | None]] = []
    ahead: list[tuple[queue_file.Member, dict]] = []
    for member in ended:
        facts = _facts(level_of, member)
        if level_of is None:
            if member.old_urgent:
                urgent.append((member, None))
            continue
        if facts is None or not facts.get("open"):
            continue
        if member.old_urgent and facts.get("old_urgent"):
            urgent.append((member, facts))
        elif (facts.get("level") is not None
              and facts["as_set"].get("side") == levels.BEFORE):
            ahead.append((member, facts))
    return urgent, ahead


def data(queue: queue_file.Queue, now_s: float, *,
         level_of: LevelOf | None = None) -> dict:
    """The queue's levels as data, for `moxi rounds queue --json`: `hold`, the critical
    hold (None while it is off; else its member's `round` and `stage`, the running
    `batch` it is in, None while it waits, and each batch it lets finish first, with
    its CI left as recorded less the time since, `left_s`, and `until`); `members`, in
    the queue's order, each with its level as the member holds it, its kind as the
    lines read it and the level its running batch was built at (`batch_level`); and
    `out`, the builds out of the queue that the lines list, each with its level now as
    its round says it. When GitHub CI is waiting for the desktop keyring,
    `keyring_wait` gives the reason and the unlock hint."""
    found = queue.critical_hold()
    hold = None
    if found is not None:
        opened = critical_hold.open_hold(queue)
        finishing = []
        for batch in queue.running_batches():
            record = critical_hold.decision(batch, opened)
            if record is None or record.get("decision") != critical_hold.FINISH:
                continue
            since = max(0.0, now_s - float(record.get("at_s") or now_s))
            finishing.append({"batch": batch.id,
                              "left_s": max(0.0, float(record.get("left_s") or 0) - since),
                              "until": record.get("until")})
        hold = {"round": found.member.name, "stage": found.member.stage,
                "batch": None if found.batch is None else found.batch.id,
                "finishing": finishing}
    members = [{"position": position, "round": member.name, "stage": member.stage,
                "tip": member.tip, "state": member.state, "batch": member.batch,
                "level": member.level,
                "kind": member_kind(member, _facts(level_of, member)),
                "rank": member.rank, "runs": member.runs,
                "old_urgent": member.old_urgent, "batch_level": member.batch_level}
               for position, member in enumerate(queue.queued(), start=1)]
    urgent, ahead = out_of_queue(queue, level_of)
    out = [{"round": member.name, "stage": member.stage, "tip": member.tip,
            "state": member.state, "reason": member.reason,
            "level": None if facts is None or facts.get("old_urgent") else facts["level"],
            "kind": None if facts is None or facts.get("old_urgent") else facts["kind"],
            "rank": 0 if facts is None or facts.get("old_urgent") else facts["rank"],
            "old_urgent": facts is None or bool(facts.get("old_urgent"))}
           for member, facts in [*urgent, *ahead]]
    shown = {"hold": hold, "members": members, "out": out}
    if queue.keyring_wait is not None:
        shown["keyring_wait"] = queue.keyring_wait["reason"]
    return shown


def hold_lines(queue: queue_file.Queue, now_s: float) -> list[str]:
    """While the critical hold is on (`queue_file.Queue.critical_hold`), the line that
    names the member it is for and where it is, then one for each running batch the
    open hold lets finish first: its CI left as recorded less the time since, in whole
    minutes, and when it is ended if still running. None while the hold is off."""
    found = queue.critical_hold()
    if found is None:
        return []
    where = "waiting" if found.batch is None else f"in batch {found.batch.id}"
    said = [f"critical hold: {found.member.name} {found.member.stage} ({where}); "
            "other batches wait"]
    hold = critical_hold.open_hold(queue)
    for batch in queue.running_batches():
        record = critical_hold.decision(batch, hold)
        if record is None or record.get("decision") != critical_hold.FINISH:
            continue
        since = max(0.0, now_s - float(record.get("at_s") or now_s))
        left = max(0.0, float(record.get("left_s") or 0) - since)
        said.append(f"batch {batch.id} finishing first: about {round(left / 60)} min "
                    f"left, ended at {times.clock(record.get('until'))} if still running")
    return said


def move_lines(queue: queue_file.Queue) -> list[str]:
    """The queued-job move waits, open route, in-flight move and completed moves."""
    waits: list[dict] = []
    moves: list[dict] = []
    cancels: dict[str, dict] = {}
    routes: dict[str, dict] = {}
    owed: set[tuple[str, str]] = set()
    for event in queue.events:
        move_id = event.get("move")
        if not move_id:
            continue
        if event.get("event") == queue_file.CANCEL and event.get("purpose") == "move":
            cancels[str(move_id)] = event
            continue
        if event.get("event") != queue_file.RUN:
            continue
        kind = event.get("kind")
        if kind == "move wait":
            waits.append(event)
            if event.get("state") == "label under full":
                owed.update((str(one[0]), str(one[1]))
                            for one in event.get("job_keys") or ())
        elif kind == "move route" and event.get("code") == 0:
            routes[str(move_id)] = event
        elif kind == "move unroute" and event.get("code") == 0:
            routes.pop(str(move_id), None)
        elif kind == "move":
            moves.append(event)
    found: list[str] = []
    for route in routes.values():
        found.append(f"queued-job route left on since {times.moment(route.get('at'))}: "
                     f"{_move_place(route)}")
    completed = {str(one.get("move")) for one in moves}
    for move_id, cancel in cancels.items():
        if move_id not in completed:
            jobs = ", ".join(str(one.get("name")) for one in cancel.get("jobs") or ())
            found.append(f"queued-job move in flight: {_move_place(cancel)}, "
                         f"{cancel.get('state')}, {jobs or 'jobs unknown'}")
    for wait in waits:
        jobs = ", ".join(str(one.get("name")) for one in wait.get("jobs") or ())
        count = wait.get("label_count")
        found.append(f"queued-job move wait: {_move_place(wait)}, "
                     f"{jobs or 'jobs unreadable'}: {wait.get('state')}"
                     + ("" if count is None else f" ({count} on the label)"))
    if owed:
        found.append(f"queued-job waits owed after the switch: {len(owed)}")
    for move in moves:
        length = max(0.0, float(move.get("window_end_s") or 0)
                     - float(move.get("window_start_s") or 0))
        jobs = ", ".join(str(one.get("name")) for one in move.get("jobs") or ())
        found.append(f"queued-job move: {_move_place(move)}, {jobs or 'jobs unknown'}: "
                     f"{move.get('state')}, route window {times.duration(length)}")
    return found


def _move_place(event: dict) -> str:
    """The candidate or target named by a move record."""
    if event.get("batch") is not None:
        return f"batch {event.get('batch')}"
    return f"target at {str(event.get('head'))[:12]}"


def beside_line(queue: queue_file.Queue, *, batches_at_once: int = 1) -> str | None:
    """While members wait and a hunt runs, what keeps the lander from building them a
    batch beside it: two or more hunts running, or a running tree with no halving that
    holds the beside place. For a beside tree whose newest running batch is no source
    group, it says urgent members stack on it, with the tree's count against
    `batches_at_once`, or wait at that cap, and that the others wait until it ends. None
    when nothing waits, no hunt runs, or a beside batch may start."""
    if not queue.waiting():
        return None
    trees = queue.trees()
    hunts = trees.hunts()
    if not hunts or trees.beside_open():
        return None
    if len(hunts) >= 2:
        return (f"beside: {len(hunts)} hunts running ({', '.join(one.id for one in hunts)}); "
                "members wait until one ends")
    holder = trees.beside_holder()
    if holder is None:
        return None
    tree = trees.beside_tree()
    if tree and tree[-1].source is None:
        said = (f"beside: batch {holder.id}'s tree holds the beside place, "
                f"{len(tree)}/{batches_at_once} batches running; ")
        if len(tree) < batches_at_once:
            return said + "urgent members stack on it, the others wait until it ends"
        return said + "urgent members wait at batches_at_once, the others until it ends"
    return (f"beside: batch {holder.id}'s tree holds the beside place; members wait until "
            "it ends")


def candidates_run(queue: queue_file.Queue, main: dict) -> str:
    """Where the `red` or `green` event `main` names a run a batch was read by, the
    words that say so, with the ref the batch was pushed to; else nothing."""
    batch_id = next((queue.candidate_runs[str(one)] for one in main.get("run") or ()
                     if str(one) in queue.candidate_runs), None)
    if batch_id is None:
        return ""
    batch = queue.batch(batch_id)
    pushed = next((one for one in (batch.runs if batch is not None else [])
                   if one.get("kind") == "pushed" and one.get("ref")), None)
    where = (pushed or {}).get("ref") or (batch.branch if batch is not None else batch_id)
    return f", the candidate's run on {where}"


def landing_line(queue: queue_file.Queue) -> str | None:
    """The newest landing and the candidate's run it landed on: its batch's newest
    read that reads green, or, for a landing past the target's own failures, its newest
    read; with that read's workflows and the job each of their jobs stands for. None
    before any landing."""
    landed = next((one for one in reversed(queue.events)
                   if one.get("event") == queue_file.LANDED and one.get("batch")), None)
    if landed is None:
        return None
    batch = queue.batch(str(landed["batch"]))
    reads = [one for one in (batch.runs if batch is not None else [])
             if one.get("kind") == queue_file.READ_KIND]
    read = next((one for one in reversed(reads) if one.get("reading") == "green"),
                reads[-1] if reads else {})
    flows = read.get("workflows") or []
    paths = ", ".join(str(one.get("path")) for one in flows)
    stands = ", ".join(f"{job} stands for {stood}" for one in flows
                       for job, stood in (one.get("stands_for") or {}).items())
    named = "; ".join(part for part in (paths, stands) if part)
    runs = ", ".join(map(str, read.get("runs") or [])) or "unknown"
    carried = landed.get("carried") or {}
    onto = (f", carried onto {str(carried.get('onto') or '')[:12]}"
            if carried.get("onto") else "")
    return (f"last landing: {landed.get('round')} {landed.get('stage')} at "
            f"{str(landed.get('landing') or '')[:12]}{onto}, on its candidate's run {runs}"
            + (f" ({named})" if named else ""))


def _stacked(queue: queue_file.Queue, running: queue_file.Batch) -> str:
    """What a stacked batch's line says of the batch below: `on` its id, or `on` its
    id's merge when the batch was built on that batch's merge onto the target or onto
    the place before it, not on its candidate."""
    if running.on is None:
        return ""
    below = queue.batch(running.on)
    if below is not None and below.candidate is not None and running.main != below.candidate:
        return f", on {running.on}'s merge"
    return f", on {running.on}"


def _newest_carry(running: queue_file.Batch) -> dict | None:
    """`running`'s newest record of its carry: a `carry`, a check's start or end, or a
    `carry wait`; None with none."""
    return next((one for one in reversed(running.runs)
                 if one.get("kind") in ("carry", "carry check", "carry check ended",
                                        "carry wait")), None)


def _carry_checked(running: queue_file.Batch) -> bool:
    """Whether `running`'s newest carry record is the start of its carry's check."""
    newest = _newest_carry(running)
    return newest is not None and newest.get("kind") == "carry check"


def _carrying(repo: str, running: queue_file.Batch, now_s: float, *,
              lander_runs: bool) -> str:
    """What a running batch's line says of its carry: a check started with no end after
    it (`carry check`) is in flight while a lander runs, with its log, and with none
    running was started by a lander that has ended; a check whose end left a process
    that could not be ended (`carry check ended` with `left`) holds the carry; else a
    carry that passed is `carrying onto` its head."""
    newest = _newest_carry(running)
    kind = None if newest is None else newest.get("kind")
    if newest is not None and kind == "carry check":
        log = queue_file.queue_dir(repo) / "carry.log"
        took = times.duration(start=newest.get("at"), end=now_s)
        return (f", carry check at {str(newest.get('commit') or '')[:12]} onto "
                f"{str(newest.get('onto') or '')[:12]} "
                + (f"running for {took}" if lander_runs else
                   f"started {took} ago by a lander that has ended")
                + f" ({log})")
    if newest is not None and kind == "carry check ended" and newest.get("left"):
        return (f", carry held: pid {', '.join(map(str, newest['left']))} of the check at "
                f"{str(newest.get('commit') or '')[:12]} still runs")
    carry = next((one for one in reversed(running.runs)
                  if one.get("kind") == "carry" and one.get("carried")), None)
    return (f", carrying onto {str(carry.get('onto') or '')[:12]}"
            if carry is not None else "")


def _local_check(repo: str, running: queue_file.Batch, now_s: float, *,
                 lander_runs: bool) -> str:
    """What a running batch's line says of its local check while a start (`local check`)
    is its newest local record: it waits for its place or runs, for how long, with its
    log, while a lander runs, and with none running was started by a lander that has
    ended. Nothing once its result, a stalled line or its end is on record."""
    newest = next((one for one in reversed(running.runs)
                   if one.get("kind") in ("local", "local wait", "local check",
                                          "local check ended")), None)
    if newest is None or newest.get("kind") != "local check":
        return ""
    log = queue_file.queue_dir(repo) / "local.log"
    took = times.duration(start=newest.get("at"), end=now_s)
    return (", local check " + (f"waiting or running for {took}" if lander_runs else
                                f"started {took} ago by a lander that has ended")
            + f" ({log})")


def _running(read: dict) -> str | None:
    """What a read event still waits for, and since when."""
    since = f", since {times.moment(read.get('at'))}"
    if read.get("waiting"):
        jobs = ", ".join(map(str, read["waiting"]))
        return f"waiting for gating jobs {jobs}{since}"  # noqa: MX7 -- times.moment above
    if read.get("cancelling"):
        runs = ", ".join(map(str, read["cancelling"]))
        return f"waiting for cancellation of run {runs}{since}"  # noqa: MX7 -- times.moment above
    if read.get("running"):
        runs = ", ".join(map(str, read["running"]))
        return f"still running: run {runs}{since}"  # noqa: MX7 -- times.moment above
    return None


def spell_line(queue: queue_file.Queue) -> str | None:
    """The red spell main is in, as `queue` and `next` say it: since which head, the
    commit it was last read at and how many landings came after that read unread, and
    who owns the fix; and, when comms read no running session for the owner nor for the
    director, that the notice waits. None when main's last full run read is not red."""
    red = queue.mains[-1] if queue.mains else None
    if red is None or red.get("event") != queue_file.RED:
        return None
    unread = _landed_after(queue, red)
    since = (f"{str(red.get('since') or red.get('head'))[:12]} (last read at "  # noqa: MX7 -- since is a commit
             f"{str(red.get('head'))[:12]}, {unread} landing{'' if unread == 1 else 's'} "
             "after it unread)")
    owner = red.get("owner")
    notice = next((one for one in reversed(queue.told)
                   if one.get("about") == "director"
                   and str(one.get("key", "")).startswith(f"red:{red.get('since')}")), None)  # noqa: MX7 -- since is part of a message key
    if notice is not None and notice.get("director_state") not in (None, "held"):
        return (f"main red since {since}; {owner or 'no owner'} and {notice.get('to')} "  # noqa: MX7 -- since is commit text
                "have no running session; the notice waits")
    if notice is not None and notice.get("delivery") == telling.NOBODY:
        return (f"main red since {since}; {owner or 'no owner'} has no running session "  # noqa: MX7 -- since is commit text
                "and no director is set")
    if owner:
        return f"main red since {since}: {owner} owns the fix"  # noqa: MX7 -- since is commit text
    return f"main red since {since}: no landing with a lead owns it; the director gives it"  # noqa: MX7 -- since is commit text


def _landed_after(queue: queue_file.Queue, read: dict) -> int:
    """How many landings the queue file records after the full run read `read`."""
    position = next((index for index, one in enumerate(queue.events) if one is read),
                    len(queue.events))
    return sum(1 for one in queue.events[position + 1:]
               if one.get("event") == queue_file.LANDED and one.get("landing"))


def told_lines(queue: queue_file.Queue) -> list[str]:
    """The full unresolved notice source set, newest entries bounded for display."""
    found = telling.unresolved(queue)
    nobody = [one for one in found if one.get("delivery") == telling.NOBODY
              and not one.get("member")]
    messages: dict[tuple, list[dict]] = {}
    for one in found:
        if one.get("delivery") != telling.NOBODY:
            messages.setdefault(telling.message_of(one), []).append(one)
    said = []
    if nobody:
        said.append(f"director: {nobody[-1].get('why')}; {len(nobody)} notice(s) about "
                    "the queue went to nobody")
    if messages:
        said.append(f"unresolved notices: {len(messages)}")
    for sends in list(messages.values())[-UNDELIVERED_SHOWN:]:
        said.append(f"  {sends[0].get('about')}: " + "; ".join(map(_send, sends)))
        if path := sends[0].get("notice_file"):
            said.append(f"    full notice: {path}")
        said += [f"    fix: {fix}" for fix in dict.fromkeys(
            fix for fix in map(_fix, sends) if fix is not None)]
    return said


def _lock_waits(queue: queue_file.Queue, member: queue_file.Member) -> list[str]:
    """The active read and write lock waits shown on one member's queue line."""
    newest: dict[str, dict] = {}
    for event in queue.events:
        if (event.get("event") == queue_file.LOCK_WAIT
                and event.get(write.ROUND) == member.name
                and event.get("stage") == member.stage
                and event.get("tip") == member.tip
                and event.get("action") in ("read", "write")):
            newest[str(event["action"])] = event
    found = []
    for action in ("read", "write"):
        event = newest.get(action)
        if event is None or event.get("state") != "waiting":
            continue
        holder = (f"pid {event['holder']}" if event.get("holder")
                  else "another process")
        since = event.get("since") or event.get("at") or "an unknown time"
        found.append(f"{action} lock wait since {since}: {event.get('file')} ({holder})")  # noqa: MX7 -- since is a recorded timestamp
    return found


def _send(record: dict) -> str:
    """One send of an undelivered message: the name, what became of it and why."""
    state = ("tried again each pass" if record.get("delivery") == telling.OFFLINE
             else record.get("delivery"))
    why = f" ({record['why']})" if record.get("why") else ""
    return f"{record.get('to')}: {state}{why}"


def _fix(record: dict) -> str | None:
    """What fixes the cause of an undelivered send, None where nothing is to be done or
    nothing is known."""
    why = str(record.get("why") or "")
    member = record.get("member") or []
    if why.startswith("credential"):
        return "the lander holds no comms token: moxi doctor comms"
    if why.startswith("never-bound") and member:
        project = str(member[0]).split("/", 1)[0]
        return (f"name a lead who can receive: moxi rounds mark {member[0]} --lead NAME, "
                f"or moxi projects set {project} --lead NAME")
    return None


def count_lines(found: build_count.Count) -> list[str]:
    """The lines of `found`, one repo's figures: the builds not completed, in how many
    rounds, started and not; the started ones by step; those new, landed and dropped
    since its time, with the sum that bridges the two, or `these don't add up`; whose
    the builds started since are; and each log that can't be read, at most
    `UNREAD_SHOWN` of them and then how many more."""
    # Imported here: what the count reads imports `next_step`, which imports this module.
    from . import build_count

    total, rounds = found.not_completed, found.rounds
    new, landed, dropped = len(found.new), len(found.landed), len(found.dropped)
    bridge = (f"{found.not_completed_at_since} + {new} - {landed} - {dropped} = {total}"  # noqa: MX7 -- a sum of counts, not a time
              if found.adds_up else "these don't add up")
    shown = times.near(found.since.timestamp(), now=found.now.timestamp(), say_today=True)
    begun = found.started
    said = [f"not completed: {total} build{'' if total == 1 else 's'} in {rounds} "
            f"round{'' if rounds == 1 else 's'}: {begun} started, "
            f"{len(found.not_started)} not started",
            "started: " + ", ".join(f"{len(found.steps[step])} {step}"
                                    for step in build_count.STEPS),
            f"since {shown}: {new} new, {landed} landed, {dropped} dropped ({bridge})"]
    if found.started_since:
        by = ", ".join(f"{name} {many}" for name, many in found.started_by())
        fixing = found.started_in_fix_rounds
        said.append(f"  started since: {len(found.started_since)}, by {by}" + (
            f"; {fixing} of them in rounds that only fix" if fixing else ""))
    said += [one.line() for one in found.unread[:UNREAD_SHOWN]]
    rest = len(found.unread) - UNREAD_SHOWN
    if rest > 0:
        said.append(f"not counted: {rest} more {'log' if rest == 1 else 'logs'} that "
                    "can't be read")
    return said


__all__ = ["NOT_TAKEN", "UNDELIVERED_SHOWN", "LevelOf", "lines", "beside_line",
           "candidates_run", "count_lines", "data", "hold_lines", "landing_line",
           "member_kind", "member_line", "out_of_queue", "spell_line", "still_lands",
           "told_lines"]
