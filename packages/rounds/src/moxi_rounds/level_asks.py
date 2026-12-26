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
The self-start reads `wait` as `below` (`wait_reads_below`): it is never refused and never
waits for the sake of a kind. The level line written then names the question (`asked`),
so the answer (`answered`) sets the level on every build whose newest level line still
names it: a yes the level asked, a no the level option b names, an option of a hurry
question the level it names, each with `agreed` the ruling.

**A kind's level whole.** A commission with a kind, and a release from the level that
never runs of a build with one, give the build its kind's level the same way
(`kind_placed`): a build of the round's kind takes the level `round_kind` gives, with the
ruling that agreed to it, or with the open hurry question in `asked`, whose answer then
moves it; a build of another kind takes its kind's level, unless the newest standing answer
of the operator's about that level (`answer_about`) is a no, which gives the level option b
names. Either then does what `placed` does for a level that asks.

**The round's kind.** A ruling of the round may name the kind its work goes in at
(`build_kind`). The newest such ruling that stands is the round's kind, and `round_kind`
reads it with the level that work goes in at: the kind's level, unless the operator's
newest standing word since says otherwise (a no to the level question about that level
gives the level option b names, a yes gives it back, and an answer to a hurry question
gives the level its option names), and the ruling that agreed to it. A ruling that gives
the round its kind puts what that kind asks (`round_asks`): the level question, when its
level asks and no yes to it is on record, with no stage named; and when the ruling's
words (its `said`, the ask included, or its sentence) hold one of the hurry words and the
kind's level is the plain one or a lower one, the hurry question (`HURRY`), which offers
to keep the level or take one of up to three levels above it, and recommends the highest
of those that is batched and doesn't ask.
Its `about` names the level each key gives, so the answer is read from the question's
own record and never from the config as it is later. Choosing a level that asks is the
operator's yes to it (`agreed`). One hurry question for a round while it is open.

**A kind owed.** A round that has not ended and whose plan holds a stage built here with
no build open or finished (`has_uncommissioned`: never commissioned, or its build dropped)
owes a kind while no ruling that names one stands (`owes_kind`), whether or not that kind
is still configured; the command line refuses it a plain ruling that gives none. The line
a ruling prints of the round's work (`goes_in_at`) says the level a commission with the
round's kind gives: the level `round_kind` gives; for a level that asks with no yes on
record, what its `unanswered` gives until then and the level itself once its question is
answered yes; and that the kind, or its level, is no longer configured.
"""

from __future__ import annotations

from dataclasses import dataclass

from . import (builds, checking, ending, kind_guards, levels, log, pointers, questions,
               queue_file, queue_log, stages, widening, write)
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
#: The `about` of a hurry question, before the level each key gives, `a=normal,b=priority`.
HURRY = "hurry:"
#: The tags every hurry question carries.
HURRY_TAGS = ("urgency", "hurry-ask", "kind:decision")
#: The keys of a hurry question's options: the first keeps the level, the others each
#: take a level above it, nearest first.
HURRY_KEYS = ("a", "b", "c", "d")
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
    choosing the yes of a question about it, or the option of a hurry question that
    gives it, neither replaced nor taken back."""
    asked = {question.id for question in state.questions if question.about == about(level)}
    chosen = {question.id: hurry_levels(question) for question in state.questions
              if is_hurry_question(question)}
    for ruling in reversed(state.rulings):
        if not stands(ruling):
            continue
        if ruling.rules in asked and ruling.chose == YES:
            return ruling.id
        if ruling.rules in chosen and chosen[ruling.rules].get(ruling.chose) == level:
            return ruling.id
    return None


def answer_about(state: states.State, level: str) -> tuple[str, str] | None:
    """The newest standing answer of the operator's about `level` for the round, as the
    ruling's id and `YES` or `NO`: a yes or a no to a question about it, or the option of
    a hurry question that gives it, a yes. None when none stands."""
    asked = {question.id for question in state.questions if question.about == about(level)}
    chosen = {question.id: hurry_levels(question) for question in state.questions
              if is_hurry_question(question)}
    for ruling in reversed(state.rulings):
        if not stands(ruling):
            continue
        if ruling.rules in asked and ruling.chose in (YES, NO):
            return str(ruling.id), str(ruling.chose)
        if ruling.rules in chosen and chosen[ruling.rules].get(ruling.chose) == level:
            return str(ruling.id), YES
    return None


def is_level_question(question: states.Question | None) -> bool:
    return question is not None and str(question.about or "").startswith(ABOUT)


def is_hurry_question(question: states.Question | None) -> bool:
    return question is not None and str(question.about or "").startswith(HURRY)


def hurry_levels(question: states.Question) -> dict[str, str]:
    """The level each key of a hurry question gives, as its `about` names them."""
    pairs = str(question.about or "")[len(HURRY):].split(",")
    return dict(pair.partition("=")[::2] for pair in pairs if "=" in pair)


def open_hurry(state: states.State) -> states.Question | None:
    """The round's open hurry question, or None."""
    for question in state.questions:
        if (is_hurry_question(question)
                and questions.current(question, state) == questions.OPEN):
            return question
    return None


def question_entry(state: states.State, *, name: str, stage: str | None,
                   level: levels.Level, configured: tuple[levels.Level, ...],
                   kind: str | None, origin: str, by: str, at: str | None,
                   qid: str | None = None) -> write.Entry:
    """The question the round's record takes for `level`, asked for `stage`, or for the
    round's work as a whole when `stage` is None. `qid` is its id when another question
    goes in the same append; the next free one otherwise."""
    below = levels.below(configured)
    alone = level.runs == queue_file.ALONE
    kind_said = ", ".join(([f"{stage} now"] if stage else [])
                          + ([f"kind {kind}"] if kind else []))
    kind_said = f" ({kind_said})" if kind_said else ""
    costs = (f"Every other batch's CI waits for each {level.name} build" if alone
             else f"{level.name}: {level.doc or 'a level that asks you first'}")
    text = (f"Should {name} run {level.name} work{kind_said}? {costs}, "
            f"and a yes holds for every stage of {name} at {level.name} "
            f"({NO_RECOMMENDATION}).")
    yes = (f"Yes: run it {level.name}; every other batch's CI waits for it" if alone
           else f"Yes: run it {level.name}")
    fields = {"id": qid or questions.next_id("Q", state), "text": text, "from": origin,
              "blocks": questions.NONE, "state": questions.OPEN, "asked_by": by,
              "asked_at": at or log.stamp(),
              "options": {YES: yes, NO: f"No: give it {below.name}"},
              "tags": list(TAGS), "about": about(level.name)}
    return write.Entry("question.asked", fields, log=write.ROUND)


def above(configured: tuple[levels.Level, ...], level: levels.Level) -> tuple[levels.Level, ...]:
    """The levels a hurry question offers above `level`: those ordered before it that
    build, nearest first, up to three."""
    found = [one for one in configured
             if one.order < level.order and one.runs != queue_file.NEVER]
    return tuple(sorted(found, key=lambda one: -one.order))[:len(HURRY_KEYS) - 1]


def _cost(level: levels.Level, name: str) -> str:
    """What taking `level` costs, in the words of what it declares."""
    said = ("through CI alone; every other batch's CI waits for it"
            if level.runs == queue_file.ALONE
            else level.doc or "taken into batches with the other builds")
    if level.asks:
        said += f"; choosing it is a yes to {level.name} for {name}"
    return said


def hurry_entry(state: states.State, *, name: str, kind: str, level: levels.Level,
                configured: tuple[levels.Level, ...], words: tuple[str, ...],
                origin: str, by: str, at: str | None,
                qid: str | None = None) -> write.Entry | None:
    """The hurry question for the round whose kind `kind` gives `level`, put by the
    ruling whose words (`said`, the ask included, or its sentence) hold `words`; None
    when no level stands above it."""
    offered = above(configured, level)
    if not offered:
        return None
    keys = dict(zip(HURRY_KEYS, (level, *offered), strict=False))
    options = {HURRY_KEYS[0]: f"Keep it {level.name}"
               + (f": {level.doc}" if level.doc else "")}
    options.update({key: f"Run it {one.name}: {_cost(one, name)}"
                    for key, one in keys.items() if one is not level})
    # The highest offered level that is batched and doesn't ask: for a kind below the
    # plain level the nearest one above may still be slow.
    best = next((key for key, one in reversed(keys.items()) if one is not level
                 and one.runs == queue_file.BATCHED and not one.asks), None)
    recommended = (f"recommended: {best}, {keys[best].name}: its words ask for haste, and "
                   f"{keys[best].name} puts the work ahead without holding anyone's CI"
                   if best is not None else
                   f"no recommendation: each level above {level.name} holds every other "
                   "batch's CI or asks you first, and only you can weigh that")
    text = (f"The ruling that starts this work says {widening.listed(words)}; kind {kind} "
            f"gives {level.name}. Should {name}'s work go first? ({recommended}.)")
    fields = {"id": qid or questions.next_id("Q", state), "text": text, "from": origin,
              "blocks": questions.NONE, "state": questions.OPEN, "asked_by": by,
              "asked_at": at or log.stamp(), "options": options,
              "tags": list(HURRY_TAGS),
              "about": HURRY + ",".join(f"{key}={one.name}" for key, one in keys.items())}
    return write.Entry("question.asked", fields, log=write.ROUND)


@dataclass(frozen=True)
class Asks:
    """What a ruling that gives the round its kind asks: the `entries` it puts, and the
    ids of the open questions it names instead of putting another (`named`)."""

    entries: tuple[write.Entry, ...] = ()
    named: tuple[str, ...] = ()

    @property
    def ids(self) -> tuple[str, ...]:
        return tuple(str(entry.fields["id"]) for entry in self.entries) + self.named


def round_asks(state: states.State, *, name: str, kind: kind_guards.Kind,
               configured: tuple[levels.Level, ...], said: str | None, text: str | None,
               hurry_words, origin: str, by: str, at: str | None) -> Asks:
    """What the ruling giving the round `name` the kind `kind` asks the operator: the
    level question when the kind's level asks and no yes to it is on record, and the
    hurry question when `said` or `text` holds one of `hurry_words` and the level is the
    plain one or a lower one. An open question of either sort is named, not put again."""
    level = next((one for one in configured if one.name == kind.level), None)
    if level is None:
        return Asks()
    entries: list[write.Entry] = []
    named: list[str] = []

    def free_id() -> str:
        taken = len(entries)
        number = int(questions.next_id("Q", state)[1:]) + taken
        return f"Q{number}"

    if level.asks and agreed(state, level.name) is None:
        found = open_question(state, level.name)
        if found is not None:
            named.append(found.id)
        else:
            entries.append(question_entry(state, name=name, stage=None, level=level,
                                          configured=configured, kind=kind.name,
                                          origin=origin, by=by, at=at, qid=free_id()))
    words = tuple(dict.fromkeys(widening.found(said, hurry_words)
                                + widening.found(text, hurry_words)))
    if words and level.order >= levels.plain(configured).order:
        found = open_hurry(state)
        if found is not None:
            named.append(found.id)
        else:
            put = hurry_entry(state, name=name, kind=kind.name, level=level,
                              configured=configured, words=words, origin=origin, by=by,
                              at=at, qid=free_id())
            if put is not None:
                entries.append(put)
    return Asks(tuple(entries), tuple(named))


@dataclass(frozen=True)
class RoundKind:
    """The round's kind as its rulings give it: the `kind`'s name and the `ruling` that
    gave it; the `level` its work goes in at, None when the kind or its level is no
    longer configured; the ruling that `agreed` to that level (the operator's answer
    that set it, or the operator's yes to a level that asks), None when none did; and
    `asked`, the open question whose answer would set it, None when none is open."""

    kind: str
    ruling: str
    level: str | None
    agreed: str | None = None
    asked: str | None = None


def round_kind(state: states.State, *, configured: tuple[levels.Level, ...],
               kinds: dict[str, kind_guards.Kind]) -> RoundKind | None:
    """The round's kind and the level its work goes in at; None when no ruling of the
    round that names a kind stands."""
    given = next((ruling for ruling in reversed(state.rulings)
                  if ruling.build_kind and stands(ruling)), None)
    if given is None:
        return None
    by_name = {one.name: one for one in configured}
    kind = kinds.get(given.build_kind)
    level = None if kind is None else by_name.get(kind.level)
    agreed_by = None
    if kind is not None and level is not None:
        found = {question.id: question for question in state.questions}
        since = state.rulings[state.rulings.index(given) + 1:]
        for ruling in since:
            question = found.get(ruling.rules or "")
            if question is None or ruling.chose is None or not stands(ruling):
                continue
            if is_hurry_question(question):
                chosen = by_name.get(hurry_levels(question).get(ruling.chose, ""))
                if chosen is not None:
                    level, agreed_by = chosen, ruling.id
            elif question.about == about(kind.level) and ruling.chose in (YES, NO):
                level = (by_name[kind.level] if ruling.chose == YES
                         else levels.below(configured))
                agreed_by = ruling.id
    asked = None
    if level is not None and level.asks and agreed_by is None:
        agreed_by = agreed(state, level.name)
        if agreed_by is None:
            waiting = open_question(state, level.name)
            asked = None if waiting is None else waiting.id
    if asked is None:
        waiting = open_hurry(state)
        asked = None if waiting is None else waiting.id
    return RoundKind(kind=given.build_kind, ruling=str(given.id),
                     level=None if level is None else level.name, agreed=agreed_by,
                     asked=asked)


def kind_ruling(state: states.State) -> states.Ruling | None:
    """The newest ruling of the round that names a kind for its work and stands, whether
    or not that kind is still configured; None when none does."""
    return next((ruling for ruling in reversed(state.rulings)
                 if ruling.build_kind and stands(ruling)), None)


def has_uncommissioned(state: states.State) -> bool:
    """Whether the round has not ended and its plan holds a stage built here (not one
    that stands for a child round) with no build that is open or finished: one never
    commissioned, or whose build was dropped, on hold or waiting or not."""
    if ending.how(state) is not None:
        return False
    return any(stage.round is None and stages.build_of(state, stage.id) is None
               for stage in stages.in_plan(state))


def owes_kind(state: states.State) -> bool:
    """Whether a plain ruling of the round must name the kind of its work: it has a
    stage not yet commissioned (`has_uncommissioned`) and no ruling that names a kind
    stands (`kind_ruling`). Reads the log alone, no settings."""
    return has_uncommissioned(state) and kind_ruling(state) is None


def goes_in_at(state: states.State, *, configured: tuple[levels.Level, ...],
               kinds: dict[str, kind_guards.Kind]) -> str | None:
    """The line that says the level a commission with the round's kind gives its build
    (`kind_placed`), for the operator to correct in a word; None when the round has no
    kind. For a level that asks with no yes on record it says both what the build takes
    until then, as the level's `unanswered` declares it, and what it takes once its
    question (`open_question`) is answered yes; and that the kind, or its level, is no
    longer configured when it is not."""
    given = round_kind(state, configured=configured, kinds=kinds)
    if given is None:
        return None
    if given.level is None:
        return (f"goes in at: no level (kind {given.kind}, the round's kind, or its level "
                "is no longer configured); give a kind with --build-kind KIND")
    level = next(one for one in configured if one.name == given.level)
    whose = f"(kind {given.kind}, the round's kind); say another level to change it"
    if not level.asks or given.agreed is not None:
        return f"goes in at: {level.name} {whose}"
    waiting = open_question(state, level.name)
    yes = "it has a yes" if waiting is None else f"{waiting.id} is answered yes"
    how = level.unanswered or BELOW
    if how == WAIT:
        return f"goes in at: {level.name}, once {yes} {whose}"
    also = (" or while its target reads red"
            if how == TARGET_RED and kinds[given.kind].needs_target_red
            else " or when its commission gives a reason" if how == REASON else "")
    return (f"goes in at: {levels.below(configured).name}, and {level.name} once "
            f"{yes}{also} {whose}")


def origin_of(build: builds.Build, stage: str) -> str:
    """The origin of a question a mark puts with no pointer: the stage, at the newest
    commit the build's records hold, else its base."""
    commits = build.commits()
    return pointers.build_origin(stage, commits[-1] if commits else build.base)


def placed(state: states.State, stage: str, *, level: levels.Level,
           configured: tuple[levels.Level, ...], kind: kind_guards.Kind | None,
           rank: int, base: dict, reason: str | None, settings, env=None,
           rank_only: bool = False, wait_reads_below: bool = False) -> Placed:
    """The level line a level set on the stage's open build writes: `level` itself, or
    while the operator's answer to a level that asks is out, what its `unanswered`
    gives. `base` holds the line's other fields (stage, build, kind, rank, unblocks,
    reason, record, by). A mark of the rank alone (`rank_only`) keeps the build's urgent
    place where it holds one: an urgent mark with no level on record, or a level line
    that keeps it. With `wait_reads_below`, as the self-start reads it, `wait` reads as
    `below`."""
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
    if how == WAIT and wait_reads_below:
        how = BELOW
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


def kind_placed(state: states.State, stage: str, *, kind: kind_guards.Kind,
                configured: tuple[levels.Level, ...], kinds: dict[str, kind_guards.Kind],
                rank: int, base: dict, reason: str | None, settings,
                env=None, wait_reads_below: bool = False) -> Placed:
    """The level line a build of the kind `kind` takes when it is given its kind's level
    whole: by a commission with the kind, or a release from the level that never runs.
    A build of the round's kind takes the level `round_kind` gives: with the ruling that
    agreed to it, or with the open hurry question in `asked`, else as `placed` places it.
    A build of another kind takes its kind's level, unless the newest standing answer
    about a level that asks is a no: then the level option b names, agreed by that
    ruling, and no question is put. `base` holds the line's other fields, as `placed`
    takes them, and `wait_reads_below` goes to `placed`."""
    by_name = {one.name: one for one in configured}
    line = {**base, "rank": rank}
    given = round_kind(state, configured=configured, kinds=kinds)
    if given is not None and given.kind == kind.name and given.level in by_name:
        level = by_name[given.level]
        fields = {**line, "level": level.name, "as_set": as_set(configured, level)}
        if given.agreed is not None:
            return Placed({**fields, "agreed": given.agreed},
                          why=f"the round's kind {kind.name}, agreed by {given.agreed}")
        waiting = next((one for one in state.questions if one.id == given.asked), None)
        if not level.asks:
            if is_hurry_question(waiting):
                return Placed({**fields, "asked": waiting.id},
                              why="the round's kind; the answer sets its level")
            return Placed(fields)
    else:
        level = by_name[kind.level]
        answer = answer_about(state, level.name) if level.asks else None
        if answer is not None and answer[1] == NO:
            below = levels.below(configured)
            return Placed({**line, "level": below.name, "as_set": as_set(configured, below),
                           "agreed": answer[0]},
                          why=f"the operator said no to {level.name} in {answer[0]}, and "
                              "that answer holds; mark it to ask again")
    return placed(state, stage, level=level, configured=configured, kind=kind, rank=rank,
                  base=base, reason=reason, settings=settings, env=env,
                  wait_reads_below=wait_reads_below)


def _keeps_urgent_place(state: states.State, stage: str, record: dict | None) -> bool:
    """Whether the stage's build holds the urgent place in the merge queue: an urgent mark
    and no level on record, or a level line whose `as_set` keeps it."""
    if record is None:
        return queue_log.urgent_by(state, stage) is not None
    return (record.get("as_set") or {}).get("keeps_urgent_place") is True


def move_waiting(name: str, line: dict, *, repo: str, by: str, settings,
                 configured: tuple[levels.Level, ...], env=None,
                 reconcile_park: bool = False) -> str | None:
    """Move the stage's member waiting in `repo`'s merge queue to the level `line` sets,
    with a queue `level` event, and say what the queue does with it; None for a repo
    that lands by finish or a build not waiting in its queue. With `reconcile_park`,
    only repair a mismatch involving the level that never runs."""
    if not checking.queued(settings, repo):
        return None
    stage = line["stage"]
    with queue_file.appending(repo, env) as (queue, add):
        member = queue.member(name, stage)
        if member is None or not member.waiting:
            return None
        if reconcile_park:
            current = (member.level, member.as_set, member.rank)
            wanted = (line["level"], line["as_set"], line["rank"])
            if current == wanted or queue_file.NEVER not in (
                    member.runs, line["as_set"].get("runs")):
                return None
        kept = member.batch_level or levels.plain(configured).name
        add({"event": queue_file.LEVEL, write.ROUND: name, "stage": stage,
             "level": line["level"], "as_set": line["as_set"], "rank": line["rank"],
             "by": by})
        if member.state == queue_file.IN_BATCH:
            return f"merge queue: in batch {member.batch} at {kept} until it ends"
        if line["level"] is None:
            return "merge queue: restored its unmarked level"
        return f"merge queue: moved at once to {line['level']}"


def answer_level(question: states.Question, chose: str | None,
                 configured: tuple[levels.Level, ...]) -> levels.Level | None:
    """The level a choice gives: the level asked on a yes, `below` on a no, or the
    level a hurry option names. None for other choices or a missing level."""
    if is_hurry_question(question):
        name = hurry_levels(question).get(chose or "")
        return next((one for one in configured if one.name == name), None)
    elif is_level_question(question) and chose in (YES, NO):
        name = str(question.about)[len(ABOUT):]
    else:
        return None
    given = next((one for one in configured if one.name == name), None)
    return levels.below(configured) if given is not None and chose == NO else given


def answered(state: states.State, question: states.Question, chose: str | None, *,
             ruling_id: str, record: str | None, by: str,
             configured: tuple[levels.Level, ...]) -> list[dict]:
    """The level an answer gives (`answer_level`) for each open build whose newest
    level line names the question as `asked`, agreed by the ruling."""
    given = answer_level(question, chose, configured)
    if given is None:
        return []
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
    "Asks",
    "HURRY",
    "HURRY_KEYS",
    "HURRY_TAGS",
    "NO",
    "NO_RECOMMENDATION",
    "Placed",
    "RoundKind",
    "TAGS",
    "YES",
    "about",
    "above",
    "agreed",
    "answer_about",
    "answer_level",
    "answered",
    "as_set",
    "goes_in_at",
    "has_uncommissioned",
    "hurry_entry",
    "hurry_levels",
    "is_hurry_question",
    "is_level_question",
    "kind_placed",
    "kind_ruling",
    "move_waiting",
    "open_hurry",
    "open_question",
    "origin_of",
    "owes_kind",
    "placed",
    "question_entry",
    "round_asks",
    "round_kind",
    # keep-sorted end
]
