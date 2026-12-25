"""`finish` in a queue project: a build joins its repo's queue, or leaves it.

In a project whose `land` is `"queue"`, `moxi rounds finish ROUND B<n>` does not merge.
`join` reads the finish gates at the branch's tip `T` as a finish does, with two
changes: gate 6 (the target) is off, since the lander's candidate holds the target by
construction, and gate 3 (the check) is met by the newest whole check at `T`, scoped or
full (`check --full`), when it passed here with the project's own command, on a lane or in
the cloud (`checking.met`), or, in a project whose builds are checked by CI
(`check_by = "ci"`), by the newest check by CI at `T` read green under the build workflows
the `ci` table names now (`ci.build_why_not`). No pre-check gate applies to a build
checked by CI or in the cloud. Gate 5 (drift) is read against the target's head now, `J`,
and not again for anything that lands after (the lander's member finish reads it against
`J` too).
A build whose finish actions are anything but one merge is refused, since the lander
only merges. Then, under the round's lock and the queue file's, it appends `join` to
the queue file and `queue.join {stage, tip: T, main: J, urgent}` to the round's log.
It reads the build's urgency level (`levels.recorded`) in that same read: a build with a
level on record joins with it, `level`, `as_set` (as recorded) and `rank`, at every
join, in the queue file and in `queue.join` alike, and with `urgent` false.

A build already waiting at `T` joins nothing new: its place is given. One waiting at an
older tip (its branch moved) is recorded `left` as moved, then joins at `T`, at the
back.

`urgent` marks the build urgent: `queue.urgent` in the round's log, with who passed it
(`by`), once for the build. No command passes it: `finish` refuses `--urgent`, since a
build's level says how urgent it is, and a mark stands only in a log from before levels,
which nothing rewrites. A build so marked joins as an urgent
member at every join, with `urgent` or without, until it lands or is dropped
(`queue_log.urgent_by`): through an ejection, a move of its branch, a split, a pause and
every finish again. An urgent member goes ahead of every member that is not urgent and is
batched only with other urgent members, even while the queue is paused. `urgent` on a
build already waiting at `T` and not urgent makes that member urgent where it stands
(`urgent` in the queue file), so it is taken ahead of every member that is not. A
build with a level on record has its place by that level alone: `urgent` on it writes
no `urgent` event and no `queue.urgent`, and a mark from before its level is not read.
A finish again of one already waiting at `T` writes nothing about its level.

`leave` takes a member out at once: `left {reason: "by hand", by}` in the queue file and
`queue.left` in the round's log. A member inside a running batch leaves too; the lander's
landing re-read finds it gone and builds the rest again without it, with a new CI run,
which `Left.rebuilds` names. A member whose batch's candidate is on the target already
has landed: `leave` refuses it, and so does `join` at a new tip. A leave the lander's
fast-forward overtakes between the read and the write is overruled by the landing,
which records the member `landed` with `left_late`. A join at a new tip it overtakes is
not: the landing records the old tip `landed`, and the member stays queued at the new
one.

Neither writes anything to git; the lander makes every merge.
"""

from __future__ import annotations

from dataclasses import dataclass

from . import (checking, cut_notices, finishing, folders, levels, queue_file, queue_log,
               write)
from . import settings as own
from .errors import BadArgument, Refused, RoundsError, Unmet
from .gitreads import Git

#: The round-log events that mirror the queue file's events about a member.
JOINED, LEFT, BATCHED = queue_log.JOINED, queue_log.LEFT, queue_log.BATCHED
LANDED, EJECTED = queue_log.LANDED, queue_log.EJECTED


@dataclass(frozen=True)
class Joined:
    """What `join` did: the round `name`, the `stage`, the tip `tip` it joined at, the
    target's head `main` then, its `position` in the queue (from 1), whether it is
    `urgent`, whether it was `already` waiting at that tip (nothing written to the queue),
    the older tip it `moved` from, when it was waiting at one, whether a member already
    waiting there was `made_urgent`, and whether the build was `marked` urgent before this
    finish."""

    name: str
    stage: str
    repo: str
    tip: str
    main: str
    position: int
    urgent: bool
    already: bool = False
    moved: str | None = None
    made_urgent: bool = False
    marked: bool = False


@dataclass(frozen=True)
class Left:
    """What `leave` did: the member that left, its tip, and the running batch it was in
    (`rebuilds`), which the lander builds again without it, None when it only waited."""

    name: str
    stage: str
    repo: str
    tip: str
    rebuilds: str | None = None
    held: bool = False


def queue_repo(name: str, stage: str, *, settings=None, wait_s: float = write.WAIT_S,
               env=None) -> str | None:
    """The repo of the stage's open build when that repo lands through its queue, else
    None (no such build, or it lands by finish)."""
    from . import builds

    settings = own.load() if settings is None else settings
    where = _where(name, settings)
    build = builds.current(write.look(where, wait_s=wait_s, env=env).state, stage)
    if build is None or not checking.queued(settings, build.repo):
        return None
    return build.repo


def join(name: str, stage: str, *, by: str, urgent: bool = False, settings=None,
         wait_s: float = write.WAIT_S, at: str | None = None, env=None) -> Joined:
    """Join the open build of `stage` in the round `name` to its repo's queue at its
    branch's tip; `urgent` marks the build urgent, as a mark from before levels stands,
    and no command passes it any more. Raises `Refused` with every gate that does not hold, a repo that does
    not land through its queue, or finish actions other than one merge. Once the build is in
    the queue, its lead is told of a check that passed only after a cut run, where nobody was
    yet (`cut_notices`)."""
    settings = own.load() if settings is None else settings
    name = _full(name, settings)
    where = _where(name, settings)
    read: dict = {}

    def gate(view):
        build = finishing.open_build(view.state, name, stage, settings=settings, env=env)
        if not checking.queued(settings, build.repo):
            return Unmet(f"{build.repo} lands each build by its own finish and has no "
                         "queue", f"moxi rounds finish {name} {stage}")
        actions = own.build_setting(settings, build.repo, "finish")
        if [one["do"] for one in actions] != [own.MERGE]:
            kinds = ", ".join(one["do"] for one in actions) or "none"
            return Unmet(f"{build.repo}'s finish actions are {kinds}, and the queue's "
                         "lander only merges",
                         f"set finish = [ {{ do = \"merge\" }} ] in [projects.{build.repo}],"
                         " or land = \"finish\"")
        seen = finishing.seen_now(view, name, stage, settings, run_trial=True)
        if seen.tip is None:
            return Unmet(f"the branch {build.branch} of {stage} is gone, and a member "
                         "joins at its branch's tip", f"moxi rounds show {name}")
        found = [one.unmet for one in finishing.gates_now(view, name, stage, seen,
                                                           seen.tip, settings)]
        if found:
            return found
        _key, root = folders.root(build.repo)
        main = Git(root).branch(build.target)
        if main is None:
            return Unmet(f"the target {build.target} is not a branch of {build.repo}",
                         f"make {build.target} again, then moxi rounds finish {name} "
                         f"{stage}")
        read.update(build=build, tip=seen.tip, main=main,
                    marked=queue_log.urgent_by(view.state, stage) is not None,
                    level=_joins_level(levels.recorded(view.state, stage)))
        return None

    def act(_view):
        build, tip = read["build"], read["tip"]
        urgent_now = (urgent or read["marked"]) and not read["level"]
        with queue_file.appending(build.repo, env) as (queue, add):
            member = queue.member(name, stage)
            if member is not None and member.state == queue_file.HELD and member.tip == tip:
                hold = next((one for one in reversed(queue.events)
                             if one.get("event") == queue_file.HOLD
                             and one.get(write.ROUND) == name and one.get("stage") == stage
                             and one.get("tip") == tip), {})
                group_id = f"{hold.get('batch')}:release:{member.line}"
                add({"event": queue_file.JOIN, write.ROUND: name, "stage": stage,
                     "tip": tip, "main": read["main"], "urgent": urgent_now, "by": by,
                     **read["level"]})
                add({"event": queue_file.RELEASED, write.ROUND: name, "stage": stage,
                     "tip": tip, "batch": hold.get("batch"), "role": "released",
                     "group_id": group_id, "why": "finished again at the same tip",
                     "by": by})
                return (queue.position(name, stage), False, None, urgent_now, True, False)
            if member is not None and member.waiting and member.tip == tip:
                if urgent_now and not member.urgent:
                    add({"event": queue_file.URGENT, write.ROUND: name, "stage": stage,
                         "tip": tip, "by": by})
                    made = queue_file.fold(build.repo, [*queue.events, {
                        "event": queue_file.URGENT, write.ROUND: name, "stage": stage,
                        "tip": tip, "by": by}])
                    return (made.position(name, stage), True, None, True, False, True)
                return (queue.position(name, stage), True, None,
                        member.old_urgent and not read["level"], False, False)
            moved = None
            if member is not None and member.waiting:
                _refuse_landed(queue, member, build.repo)
                moved = member.tip
                add({"event": queue_file.LEFT, "round": name, "stage": stage,
                     "tip": member.tip, "reason": queue_file.MOVED, "by": by})
            add({"event": queue_file.JOIN, "round": name, "stage": stage, "tip": tip,
                 "main": read["main"], "urgent": urgent_now, "by": by, **read["level"]})
            return (queue.position(name, stage), False, moved, urgent_now, False, False)

    def event(_view, result):
        _position, already, moved, urgent_now, released, _made = result
        entries = []
        if urgent and not read["marked"] and not read["level"]:
            entries.append(write.Entry(queue_log.URGENT, {"stage": stage,
                                                          "tip": read["tip"], "by": by}))
        if already:
            return entries or None
        if released:
            return [*entries, write.Entry(JOINED, {
                "stage": stage, "tip": read["tip"], "main": read["main"],
                "urgent": urgent_now, "by": by, **read["level"]}),
                    write.Entry(queue_log.RELEASED, {
                        "stage": stage, "tip": read["tip"],
                        "why": "finished again at the same tip", "by": by})]
        if moved is not None:
            entries.append(write.Entry(LEFT, {"stage": stage, "tip": moved,
                                              "reason": queue_file.MOVED, "by": by}))
        entries.append(write.Entry(JOINED, {"stage": stage, "tip": read["tip"],
                                            "main": read["main"], "urgent": urgent_now,
                                            "by": by, **read["level"]}))
        return entries

    written = write.record(where, by=by, gates=[gate], act=act, event=event,
                           wait_s=wait_s, at=at, env=env)
    position, already, moved, was_urgent, _released, made = written.result
    cut_notices.Notices(name, stage, settings=settings, wait_s=wait_s, env=env).send()
    return Joined(name=name, stage=stage, repo=read["build"].repo, tip=read["tip"],
                  main=read["main"], position=position, urgent=was_urgent,
                  already=already, moved=moved, made_urgent=made, marked=read["marked"])


def leave(name: str, stage: str, *, by: str, settings=None,
          wait_s: float = write.WAIT_S, at: str | None = None, env=None) -> Left:
    """Take the stage's build out of its repo's queue at once. Raises `Refused` when it
    is not in the queue."""
    from . import builds

    settings = own.load() if settings is None else settings
    name = _full(name, settings)
    where = _where(name, settings)
    read: dict = {}

    def gate(view):
        build = builds.current(view.state, stage)
        if build is None or not checking.queued(settings, build.repo):
            return Unmet(f"{stage} of {name} is in no queue: it has no build in a repo "
                         "that lands through its queue", f"moxi rounds show {name}")
        member = queue_file.read(build.repo, env).member(name, stage)
        if member is None or not member.waiting:
            return Unmet(f"{stage} of {name} is not in {build.repo}'s queue",
                         f"moxi rounds queue --repo {build.repo}")
        read["build"] = build
        return None

    def act(_view):
        repo = read["build"].repo
        with queue_file.appending(repo, env) as (queue, add):
            member = queue.member(name, stage)
            if member is None or not member.waiting:
                raise Refused([Unmet(f"{stage} of {name} left {repo}'s queue meanwhile",
                                     f"moxi rounds queue --repo {repo}")])
            _refuse_landed(queue, member, repo)
            was_held = member.state == queue_file.HELD
            rebuilds = member.batch if member.state == queue_file.IN_BATCH else None
            add({"event": queue_file.LEFT, "round": name, "stage": stage,
                 "tip": member.tip, "reason": queue_file.BY_HAND, "by": by,
                 "batch": rebuilds})
            return member.tip, rebuilds, was_held

    def event(_view, result):
        tip, rebuilds, _was_held = result
        return write.Entry(LEFT, {"stage": stage, "tip": tip,
                                  "reason": queue_file.BY_HAND, "by": by,
                                  "batch": rebuilds})

    written = write.record(where, by=by, gates=[gate], act=act, event=event,
                           wait_s=wait_s, at=at, env=env)
    tip, rebuilds, was_held = written.result
    return Left(name=name, stage=stage, repo=read["build"].repo, tip=tip,
                rebuilds=rebuilds, held=was_held)


def _joins_level(record: dict | None) -> dict:
    """What a join carries of the build's level on record (`levels.recorded`): its
    `level`, its `as_set` as recorded and its `rank`; nothing for a build with none."""
    if record is None:
        return {}
    rank = record.get("rank", 0)
    return {"level": record.get("level"), "as_set": dict(record.get("as_set") or {}),
            "rank": rank if isinstance(rank, int) and not isinstance(rank, bool) else 0}


def still_urgent(name: str, stage: str, *, settings=None, env=None) -> bool:
    """Whether the stage's current build in the round `name` is marked urgent
    (`queue_log.urgent_by`); False when the round can't be read."""
    settings = own.load() if settings is None else settings
    try:
        view = write.look(_where(name, settings), env=env)
    except RoundsError:
        return False
    return queue_log.urgent_by(view.state, stage) is not None


def _refuse_landed(queue: queue_file.Queue, member: queue_file.Member, repo: str) -> None:
    """Raise `Refused` when the member's batch's candidate is on its target already: the
    member has landed, and the lander is recording it."""
    batch = None if member.state != queue_file.IN_BATCH else queue.batch(str(member.batch))
    if batch is None or batch.candidate is None or batch.target is None:
        return
    _key, root = folders.root(repo)
    git = Git(root)
    head = git.branch(batch.target)
    if head is None or not git.present([batch.candidate]) \
            or not git.is_ancestor(batch.candidate, head):
        return
    raise Refused([Unmet(
        f"{member.stage} of {member.name} has landed on {batch.target} in batch "
        f"{batch.id}, and the lander is recording it", f"moxi rounds queue --repo {repo}")])


def _full(name: str, settings) -> str:
    project, slug = folders.split(name)
    return f"{folders.home(project, settings).project}/{slug}"


def _where(name: str, settings) -> write.Where:
    project, slug = folders.split(name)
    home = folders.home(project, settings)
    return write.Where(home.project, home.rounds_dir, slug)


def refuse_flags(*, leave_: bool, repo: str | None, name: str, stage: str) -> None:
    """Refuse `--leave` for a build whose repo has no queue (`repo` None)."""
    if repo is None and leave_:
        raise BadArgument("--leave is for a build in a repo that lands through its "
                          f"queue, and {stage} of {name} lands by its own finish",
                          f"moxi rounds finish {name} {stage}")


__all__ = ["JOINED", "LEFT", "BATCHED", "LANDED", "EJECTED", "Joined", "Left",
           "queue_repo", "join", "leave", "still_urgent", "refuse_flags"]
