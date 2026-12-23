"""The level a build takes when a level is set on it, and the question a level that asks
puts to the operator.

A level that declares `asks` is never given on a lead's word alone. The command that would
put a build of a round there, with no yes of the operator's on record for that round and
level (`agreed`), puts one question on the round's record (`question_entry`), or names the
one open already (`open_question`): one question for a round and level while it is open.
It carries its kind as the tag `kind:permission` and, since only the operator can weigh
holding every other batch, the reason it has no recommendation at the end of its text.
Its `about` is `level:<name>`, which is how it is found again.

Until the operator's answer is on record the build does what the level's `unanswered`
declares (`placed`): `below` takes at once the highest batched level that doesn't ask, or keeps
the build's own where that stands higher, and never lowers a place (an urgent mark from
before levels keeps its place in the merge queue, `keeps_urgent_place`); `target-red`
takes the level at once when the build's kind needs its target red and the target is red;
`reason` takes it at once when a reason is recorded with the act; `wait` takes nothing.
The level line written then names the question (`asked`), so the answer (`answered`)
sets the level on every build whose newest level line still names it: a yes the level
asked, a no the level option b names, each with `agreed` the ruling.
"""

from __future__ import annotations

from dataclasses import dataclass

from . import (builds, checking, kind_guards, levels, log, pointers, questions, queue_file,
               queue_log, write)
from . import state as states
from .corrections import stands

#: The `about` of a level question, before the level's name.
ABOUT = "level:"
#: The tags every level question carries.
TAGS = ("urgency", "level-ask", "kind:permission")
#: The options' keys: a yes, and a no that gives the build the level `below` gives.
YES, NO = "a", "b"
#: What a build does while the answer is out, as `unanswered` declares it.
BELOW, TARGET_RED, REASON, WAIT = "below", "target-red", "reason", "wait"
#: Why a level question carries no recommendation.
NO_RECOMMENDATION = ("no recommendation: only you can weigh this work against holding "
                     "every other batch's CI")


@dataclass(frozen=True)
class Placed:
    """What a level set on a build gives it: the `fields` of its `build.level` line
    (None when nothing is written, under `wait`), the `asked` level that waits for the
    operator's answer (None when none does), and `why`, how the level was reached, in
    words, for what the command prints."""

    fields: dict | None
    asked: levels.Level | None = None
    why: str | None = None


def as_set(configured: tuple[levels.Level, ...], level: levels.Level) -> dict:
    """What `level` declares now, as a level line keeps it."""
    return {"runs": level.runs, "lands_while_paused": level.lands_while_paused,
            "side": levels.side(configured, level.name)}


def about(level: str) -> str:
    return f"{ABOUT}{level}"


def open_question(state: states.State, level: str) -> states.Question | None:
    """The round's open question for `level`, or None."""
    for question in state.questions:
        if (question.about == about(level)
                and questions.current(question, state) == questions.OPEN):
            return question
    return None


def agreed(state: states.State, level: str) -> str | None:
    """The ruling that holds the operator's yes to `level` for the round: an answer
    choosing the yes of a question about it, neither replaced nor taken back."""
    asked = {question.id for question in state.questions if question.about == about(level)}
    for ruling in reversed(state.rulings):
        if ruling.rules in asked and ruling.chose == YES and stands(ruling):
            return ruling.id
    return None


def is_level_question(question: states.Question | None) -> bool:
    return question is not None and str(question.about or "").startswith(ABOUT)


def question_entry(state: states.State, *, name: str, stage: str, level: levels.Level,
                   configured: tuple[levels.Level, ...], kind: str | None,
                   origin: str, by: str, at: str | None) -> write.Entry:
    """The question the round's record takes for `level`, asked for `stage`."""
    below = levels.below(configured)
    alone = level.runs == queue_file.ALONE
    kind_said = f", kind {kind}" if kind else ""
    costs = (f"Every other batch's CI waits for each {level.name} build" if alone
             else f"{level.name}: {level.doc or 'a level that asks you first'}")
    text = (f"Should {name} run {level.name} work ({stage} now{kind_said})? {costs}, "
            f"and a yes holds for every stage of {name} at {level.name} "
            f"({NO_RECOMMENDATION}).")
    yes = (f"Yes: run it {level.name}; every other batch's CI waits for it" if alone
           else f"Yes: run it {level.name}")
    fields = {"id": questions.next_id("Q", state), "text": text, "from": origin,
              "blocks": questions.NONE, "state": questions.OPEN, "asked_by": by,
              "asked_at": at or log.stamp(),
              "options": {YES: yes, NO: f"No: give it {below.name}"},
              "tags": list(TAGS), "about": about(level.name)}
    return write.Entry("question.asked", fields, log=write.ROUND)


def origin_of(build: builds.Build, stage: str) -> str:
    """The origin of a question a mark puts with no pointer: the stage, at the newest
    commit the build's records hold, else its base."""
    commits = build.commits()
    return pointers.build_origin(stage, commits[-1] if commits else build.base)


def placed(state: states.State, stage: str, *, level: levels.Level,
           configured: tuple[levels.Level, ...], kind: kind_guards.Kind | None,
           rank: int, base: dict, reason: str | None, settings, env=None,
           rank_only: bool = False) -> Placed:
    """The level line a level set on the stage's open build writes: `level` itself, or
    while the operator's answer to a level that asks is out, what its `unanswered`
    gives. `base` holds the line's other fields (stage, build, kind, rank, unblocks,
    reason, record, by). A mark of the rank alone (`rank_only`) keeps the build's urgent
    place where it holds one: an urgent mark with no level on record, or a level line
    that keeps it."""
    record = levels.recorded(state, stage)
    line = {**base, "rank": rank}
    if not level.asks or (record is not None and record.get("level") == level.name):
        fields = {**line, "level": level.name, "as_set": as_set(configured, level)}
        if rank_only and _keeps_urgent_place(state, stage, record):
            fields["as_set"]["keeps_urgent_place"] = True
        return Placed(fields)
    yes = agreed(state, level.name)
    if yes is not None:
        return Placed({**line, "level": level.name, "as_set": as_set(configured, level),
                       "agreed": yes}, why=f"agreed by {yes}")
    how = level.unanswered or BELOW
    if how == TARGET_RED and kind is not None and kind.needs_target_red and (
            kind_guards.target_red(kind, kind_guards._repo(state, stage),
                                   settings=settings, env=env) is None):
        return Placed({**line, "level": level.name, "as_set": as_set(configured, level)},
                      asked=level, why="its target is red")
    if how == REASON and reason is not None and str(reason).strip():
        return Placed({**line, "level": level.name, "as_set": as_set(configured, level)},
                      asked=level, why="a reason is recorded with it")
    if how == WAIT:
        return Placed(None, asked=level,
                      why="it waits for the answer; after a yes, mark it again")
    below = levels.below(configured)
    if record is not None:
        kept = levels.placed(configured, record)
        if kept["order"] < below.order:
            return Placed({**line, "level": record.get("level"),
                           "as_set": dict(record.get("as_set") or {})}, asked=level,
                          why=f"it keeps {record.get('level')}, above {below.name}")
    fields = {**line, "level": below.name, "as_set": as_set(configured, below)}
    if record is None and queue_log.urgent_by(state, stage) is not None:
        fields["as_set"]["keeps_urgent_place"] = True
    return Placed(fields, asked=level,
                  why=f"until the operator answers it goes in at {below.name}")


def _keeps_urgent_place(state: states.State, stage: str, record: dict | None) -> bool:
    """Whether the stage's build holds the urgent place in the merge queue: an urgent mark
    and no level on record, or a level line whose `as_set` keeps it."""
    if record is None:
        return queue_log.urgent_by(state, stage) is not None
    return (record.get("as_set") or {}).get("keeps_urgent_place") is True


def move_waiting(name: str, line: dict, *, repo: str, by: str, settings,
                 configured: tuple[levels.Level, ...], env=None) -> str | None:
    """Move the stage's member waiting in `repo`'s merge queue to the level `line` sets,
    with a queue `level` event, and say what the queue does with it; None for a repo
    that lands by finish or a build not waiting in its queue."""
    if not checking.queued(settings, repo):
        return None
    stage = line["stage"]
    with queue_file.appending(repo, env) as (queue, add):
        member = queue.member(name, stage)
        if member is None or not member.waiting:
            return None
        kept = member.batch_level or levels.plain(configured).name
        add({"event": queue_file.LEVEL, write.ROUND: name, "stage": stage,
             "level": line["level"], "as_set": line["as_set"], "rank": line["rank"],
             "by": by})
        if member.state == queue_file.IN_BATCH:
            return f"merge queue: in batch {member.batch} at {kept} until it ends"
        return f"merge queue: moved at once to {line['level']}"


def answered(state: states.State, question: states.Question, chose: str | None, *,
             ruling_id: str, record: str | None, by: str,
             configured: tuple[levels.Level, ...]) -> list[dict]:
    """The level lines an answer to a level question writes: for every open build whose
    newest level line names the question as `asked`, the level asked on a yes and the
    level `below` gives on a no, each agreed by the ruling. Nothing for any other
    answer, or a level no longer configured."""
    if not is_level_question(question) or chose not in (YES, NO):
        return []
    name = str(question.about)[len(ABOUT):]
    level = next((one for one in configured if one.name == name), None)
    if level is None:
        return []
    given = level if chose == YES else levels.below(configured)
    lines = []
    for stage in dict.fromkeys(one.stage for one in builds.builds(state)):
        newest = levels.recorded(state, stage)
        if newest is None or newest.get("asked") != question.id:
            continue
        line = {key: newest[key] for key in ("stage", "build", "kind", "unblocks")
                if newest.get(key) is not None}
        line.update(level=given.name, as_set=as_set(configured, given),
                    rank=newest.get("rank", 0), agreed=ruling_id, by=by)
        if record is not None:
            line["record"] = record
        lines.append(line)
    return lines


__all__ = [
    # keep-sorted start
    "ABOUT",
    "NO",
    "NO_RECOMMENDATION",
    "Placed",
    "TAGS",
    "YES",
    "about",
    "agreed",
    "answered",
    "as_set",
    "is_level_question",
    "move_waiting",
    "open_question",
    "origin_of",
    "placed",
    "question_entry",
    # keep-sorted end
]
