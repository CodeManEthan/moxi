"""The self-start: rounds commissions a stage by itself once what it waits for has
finished, and tells the round's lead.

**The switch.** `start_when_ready`, a round setting read for the round's project
(`defaults`, or the project's own table), shipped off. Where it is on it holds for every
stage of every round of the project; there is no choice per stage. A round with a go
turns it on for its own round alone where the setting stands as shipped, and nothing
is written into the project's settings for that; an `off` the person wrote, in the
project's own table or in `defaults` in the file, is honoured. The lead's name fills
in as a stage's builder only while a session of that name runs; otherwise, and with
no queued body given ahead, the stage stays uncommissioned and reads ready, nobody
on it.

**When.** After each finish of a stage (`moxi rounds finish`, and the lander's finish
of a member), for the stages of that round and of every round with a stage that needs
it (`after_finish`); and at each pass of the round notice timer, for every stage
(`start_ready`), so a stage made ready by a ruling, a verdict or a skip starts too.

**Which stages.** A stage of the plan that stands for a build, has no build open or
finished, and whose `commission` step reads ready: every stage in its `after` and every
build in its `needs` finished, no question holding it, the design verified. A stage
that waits is not touched and nothing is told; the one wait told is a need that can
never be met (`needs-gone`), once per need.

**Parked.** A parked stage (`parked`) is passed over (`PASSED_OVER`): the pass says so
and tells nobody, and a later pass starts it once the park is off. The pass reads the
park first, and `commission` reads it again under the locks its write holds, so a park
marked between the two stands. A start that was cut off is read again just before it is
taken up. Where the project's log can't be read a park may be there unseen, so nothing
of that project is started or taken up. A project with no log yet has no park.

**How**, in order, each step through the verb that owns it:

1. `commission` with the builder the lead gave ahead (`--start-builder`), else the
   round's lead (`leads.of`). Its gates stand. A stage commissioned meanwhile by hand is
   no refusal: nothing more is done or told. The kind is left to `commission`, which
   chooses it under its lock (below).
2. The commission block is written to `commission.txt` in the build's scratch folder.
   With a queued body given ahead (`--start-queued --brief FILE`), the builder's brief
   is written beside it, `brief-build.md`: the block, then the body read from its file
   now.
3. With that brief: `mark ROUND B<n> --step build --queued --brief <it>`, step_workers'
   own verb with its own sizing and refusals.
4. The round's lead is told, under the key `("started", round, stage, build)`. The line
   ends with the level the build goes in at and the words of its kind
   (`start_kinds.words`): `; it goes in at normal, WORDS`, `; it goes in at priority
   while Q1 is open, WORDS` while a question about its level is open, and with no kind
   `; it goes in at normal, the plain level, with WORDS`.

**The kind.** A self-started build gets the first kind that can be given of: the start
kind a lead set ahead for the stage, the round's kind, and the round setting
`start_kind` (shipped `work`). A kind that can't be given (not configured, with no
level, or refused by one of its guards for the stage) is passed over for the next, and
the block and the line say so; with none, the build has no kind and goes in at the plain
level. The self-start is never refused, and never waits, for the sake of a kind: a
level that asks does what its `unanswered` declares, `wait` read as `below`, with the
question on the record, so a later yes raises the build.

**A kind whose level never runs.** The stage is commissioned at that level and nothing
is queued. The block is written and the lead is told once, under the key
`("started", round, stage, build, "parked")`, that nothing builds it until a lead
releases it. `DONE_FILE` is not written, so the first pass after the release does steps
2 to 4 as for a start cut off. A pass before that says it is parked, and tells the
parked line again under the same key while the build stands at the level its commission
gave it, so a start cut off before its tell is told too.

**A start cut off.** The self-start's commission says so in its event (`self_start`),
and once the steps after it are done, told or refused, it leaves `self-start.done` in
the build's scratch folder. A later pass takes up each open build of the self-start's on
this machine that has no such file: it reads the block as the commission printed it and
does steps 2 to 4 again, queueing only where nothing marked the build for the queue
since; the lead is told once, as the keys are the same. The line is the same, read from
the log (the commission's event and the `build.level` line of its append); where a later
`build.level` line stands by then, it ends `; it stands at low now, kind work` instead.
A build given its worker by hand meanwhile is left as it is, and nothing is told.

A refusal at any step is told to the lead once per step and code, under
`("start-refused", round, stage, step, code)`; what the lead gave ahead stays, and a
refusal after step 1 leaves the stage commissioned. The code is the refusal's own word
where it has one, else a digest of its reasons.

**What the lead gives ahead.** `set_start`, from `mark ROUND B<n> --start-builder NAME`,
`--start-queued --brief FILE [--harness H[,H...]]`, `--start-kind KIND [--unblocks REF]
[--reason TEXT] [--record PTR]` and `--start-clear`, writes one `stage.start_set` that
holds the whole of it, so the newest for a stage is what stands (`given` for the builder
and the body, `start_kinds.ahead` for the kind). The body is sized now, as `mark --brief`
sizes a brief, so a body that would be refused is refused at the mark. A start kind is
held to its guards for the stage now, and to the rule on a kind at another level than the
round's kind; a level that asks puts its question at the mark, with `--record` as its
origin, or names the open one. A stage with only a start kind has no start given ahead
(`given` is None for it).

Every tell goes through comms' teller under rounds' name; without comms, nothing is
sent and the outcome is still returned and said.
"""

from __future__ import annotations

import hashlib
import re
import shlex
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from pathlib import Path

from moxi import files

from . import (acts, briefing, commissioning, ending, flows, folders, kind_guards,
               leads, level_asks, levels, needs, parked, places, pointers, questions,
               showing, sizing, stages, start_kinds, step_workers, steps, telling,
               verdicts, write)
from . import settings as own
from . import state as states
from .errors import (BadArgument, BadBlock, NoLog, NoRound, Refused, RoundsError,
                     UnfencedTest, Unmet, Unreadable)

#: The event that records what the lead gave ahead for a stage's self-start.
EVENT = start_kinds.EVENT
#: The round setting that turns the self-start on.
SETTING = "start_when_ready"
#: The driver's switch: on, the line told for a stage with no brief given ahead says what
#: the driver takes from its hand-in.
DRIVE = "drive"

#: The first word of each tell's key.
STARTED = "started"
REFUSED = "start-refused"
NEEDS_GONE = "needs-gone"
#: The last word of the key the lead is told under of a build parked by its kind.
PARKED_KEY = "parked"

#: The steps a refusal is told of.
COMMISSION = "commission"
BRIEF = "brief"
MARK = "mark"

#: The files written into the build's scratch folder.
BLOCK_FILE = "commission.txt"
BRIEF_FILE = "brief-build.md"
#: The file left in the build's scratch folder once the steps after the commission end.
DONE_FILE = "self-start.done"

#: How a line names a log that could not be read.
PROJECT_LOG = "the project's log"
ROUND_LOG = "the round's log"

#: What a start came to, in `Start.outcome`.
QUEUED = "queued"
READY = "ready"
#: The stage reads ready and nobody is on it: no session of its lead runs.
NOBODY = "nobody"
TAKEN = "taken"
NOT_STARTED = "refused"
GONE = "needs-gone"
PARKED = "parked"
#: A parked stage the pass passed over, which it did not commission.
PASSED_OVER = "passed over"


@dataclass(frozen=True)
class Given:
    """What the lead gave ahead for a stage's self-start: the `builder` commission
    gets, and the body of a queued builder's brief, `brief` as the log names it, with
    its `brief_sha256` and `harness` as given. Who gave it and when are `actor`,
    `at`."""

    stage: str
    builder: str | None = None
    brief: str | None = None
    brief_sha256: str | None = None
    harness: str | None = None
    actor: str | None = None
    at: str | None = None

    @property
    def is_queued(self) -> bool:
        """Whether a body was given, so the build is queued once commissioned."""
        return self.brief is not None


@dataclass(frozen=True)
class SetStart:
    """A stage after a mark of what its self-start uses: the `name` of its round, what stands now
    (`given`, None once cleared), and the `event` written. `failed` pairs each
    after-append callback that raised with what it raised. `kind` is the start kind that
    stands (None for none), `level` the level a self-start would give it now (None for a
    kind config no longer has), `question` the level question the mark put (`asked`
    true) or named, `agreed` the ruling that holds the operator's answer the level
    follows, and `why` how the level was reached, in words."""

    name: str
    stage: str
    given: Given | None
    event: dict
    failed: tuple = ()
    kind: start_kinds.Ahead | None = None
    level: str | None = None
    question: str | None = None
    asked: bool = False
    agreed: str | None = None
    why: str | None = None


@dataclass(frozen=True)
class Start:
    """What the self-start did with one stage: the round's `name`, the `stage`, its
    `outcome` (`QUEUED`, `READY`, `PARKED`, `TAKEN`, `NOT_STARTED`, `GONE` or
    `PASSED_OVER`), the `lead` told (None when the round has none), the `step` and
    `code` of a refusal, the `build` id and the `block` and `brief` files written, and
    `line`, what it said."""

    name: str
    stage: str
    outcome: str
    line: str
    lead: str | None = None
    step: str | None = None
    code: str | None = None
    build: str | None = None
    block: Path | None = None
    brief: Path | None = None


# -- what the lead gives ahead ------------------------------------------------------------

def given(state: states.State, stage_id: str) -> Given | None:
    """What stands for the stage's self-start: the newest `stage.start_set` of it, None
    when there is none or the newest took it back."""
    newest = None
    for event in state.history:
        if event.get("type") == EVENT and event.get("stage") == stage_id:
            newest = event
    if newest is None or not any(newest.get(key) for key in ("builder", "brief")):
        return None
    return Given(stage=stage_id, builder=newest.get("builder"), brief=newest.get("brief"),
                 brief_sha256=newest.get("brief_sha256"), harness=newest.get("harness"),
                 actor=newest.get("actor"), at=newest.get("at"))


def set_start(target: str, stage_id: str, *, builder: str | None = None,
              queued: bool = False, brief: Path | str | None = None,
              harness: str | None = None, kind: str | None = None,
              unblocks: str | None = None, reason: str | None = None,
              record: str | None = None, clear: bool = False, by: str, settings=None,
              wait_s: float = write.WAIT_S, at: str | None = None,
              env=None) -> SetStart:
    """Record what the self-start of the stage `stage_id` of the round `target` uses:
    `builder`, the name commission gets; with `queued`, the body of the builder's brief
    (`brief`) and the `harness` text; `kind`, the start kind, with what it `unblocks`,
    the lead's `reason` and the pointer `record` where that was said, which a new kind
    replaces together; with `clear`, nothing, which takes all of it back. What is not
    given keeps what stood. A start kind whose level asks the operator puts the level
    question in the same append, with `record` as its origin, or names the open one.

    Raises `BadArgument` for a mix that can't be one, `BadBlock` for a body that can't
    be read, `UnknownProject`, `NoFolder` or `NoRound` for a round that can't be found,
    and `Refused` when the round has ended, the stage is no stage of the plan, stands
    for a child round, has a build open or finished, or the body fails sizing; and for a
    start kind, when one of its guards refuses it for the stage, it is at another level
    than the round's kind with no reason, the pointer is bad, or a question is due and
    no pointer is given."""
    if not isinstance(target, str) or "/" not in target:
        raise BadArgument(f"{target!r} is not a round",
                          "name the round, as <project>/<slug>")
    if not isinstance(stage_id, str) or not questions.STAGE.fullmatch(stage_id):
        raise BadArgument(f"{stage_id!r} is not a stage's id",
                          "name the stage as B<n>: mark ROUND B<n> --start-builder NAME")
    if clear and (builder is not None or queued or kind is not None):
        raise BadArgument("--start-clear takes back what was given, and gives nothing",
                          "give --start-clear alone")
    if not clear and builder is None and not queued and kind is None:
        raise BadArgument("nothing says what the self-start uses",
                          "give --start-builder NAME, --start-queued --brief FILE, "
                          "--start-kind KIND, or --start-clear")
    with_kind = [flag for flag, value in (("--unblocks", unblocks), ("--reason", reason),
                                          ("--record", record)) if value is not None]
    if kind is None and with_kind:
        raise BadArgument(f"{', '.join(with_kind)} goes with --start-kind here",
                          f"moxi rounds mark {target} {stage_id} --start-kind KIND "
                          f"{' '.join(f'{flag} ...' for flag in with_kind)}")
    if kind is not None and (not isinstance(kind, str) or not kind.strip()):
        raise BadArgument("--start-kind names no kind",
                          "give --start-kind KIND, a configured kind")
    kind = None if kind is None else kind.strip()
    if builder is not None and (not isinstance(builder, str) or not builder.strip()):
        raise BadArgument("--start-builder names no builder", "give a name")
    if queued and (brief is None or (isinstance(brief, str) and not brief.strip())):
        raise BadArgument("--start-queued needs --brief FILE, the body of the builder's "
                          "brief", f"moxi rounds mark {target} {stage_id} --start-queued "
                                   "--brief FILE")
    if not queued and (brief is not None or harness is not None):
        raise BadArgument("--brief and --harness go with --start-queued here",
                          "leave them out, or add --start-queued")
    if harness is not None and (not isinstance(harness, str) or not harness.strip()):
        raise BadArgument("--harness names no harness",
                          "give a harness or comma-separated list, or leave it out")
    project, slug = folders.split(target)
    settings = own.load() if settings is None else settings
    home = folders.home(project, settings)
    name = f"{home.project}/{slug}"
    round_dir = home.round_dir(slug)
    limit = own.round_setting(settings, home.project, sizing.LIMIT)
    show = f"moxi rounds show {name}"
    block = sizing.read(brief) if queued else None
    again = shlex.join(["moxi", "rounds", "mark", name, stage_id, "--start-kind",
                        kind or "KIND", *(["--unblocks", unblocks] if unblocks else [])])
    again_with = again + ("" if reason is None else f" --reason {shlex.quote(reason)}")
    read: dict = {}

    def can_start(view) -> list[Unmet] | None:
        stage = stages.find(view.state, stage_id)
        if stage is None or stages.state_of(view.state, stage_id) == stages.LEFT:
            return [Unmet(f"{stage_id} is not a stage of the plan of {name}", show)]
        if stage.round is not None:
            return [Unmet(f"{stage_id} stands for the round {stage.round}, which is run "
                          "as a round of its own and has no build",
                          f"moxi rounds next {stage.round}")]
        if stages.build_of(view.state, stage_id) is not None:
            return [Unmet(f"{stage_id} has a build that is open or finished, so there is "
                          "nothing left to start", show)]
        if block is not None:
            return sizing.check_gates(view, name=name, stage_id=stage_id, block=block,
                                      limit=limit) or None
        return None

    def kind_holds(view) -> list[Unmet] | Unmet | None:
        # The start kind's guards for this stage, its level, and the question it puts.
        read.clear()
        if (kind is None or stages.find(view.state, stage_id) is None
                or stages.build_of(view.state, stage_id) is not None):
            # can_start refuses these.
            return None
        unmet = kind_guards.refusals(kind, name=name, state=view.state, stage=stage_id,
                                     unblocks=unblocks, settings=settings, env=env)
        kinds = kind_guards.configured(settings)
        known = kinds.get(kind)
        if known is not None:
            round_kind = level_asks.round_kind(
                view.state, configured=levels.configured(settings), kinds=kinds)
            other = commissioning.other_level_unmet(kind, known, round_kind, reason, again)
            if other is not None:
                unmet.append(other)
        if record is not None:
            bad = pointers.unmet(record, f"{again_with} --record PTR")
            if bad is not None:
                unmet.append(bad)
        if unmet:
            return unmet
        placed = _would_place(view.state, stage_id, kind, unblocks=unblocks,
                              reason=reason, by=by, settings=settings, env=env)
        question, put = None, None
        if placed.asked is not None:
            question = level_asks.open_question(view.state, placed.asked.name)
            if question is None and record is None:
                return Unmet(f"kind {kind} gives {placed.asked.name}, which asks the "
                             "operator first, and a stage with no build has no commit to "
                             "name, so the question needs a pointer",
                             f"{again_with} --record PTR")
            if question is None:
                put = level_asks.question_entry(
                    view.state, name=name, stage=stage_id, level=placed.asked,
                    configured=levels.configured(settings), kind=kind, origin=record,
                    by=by, at=at)
        read.update(placed=placed, question=question, put=put)
        return None

    def event(view, _result):
        had = given(view.state, stage_id)
        kept = start_kinds.ahead(view.state, stage_id)
        fields = {"stage": stage_id, "builder": None, "brief": None,
                  "brief_sha256": None, "harness": None}
        if not clear:
            if had is not None:
                fields.update(builder=had.builder, brief=had.brief,
                              brief_sha256=had.brief_sha256, harness=had.harness)
            if builder is not None:
                fields["builder"] = builder.strip()
            if block is not None:
                fields.update(brief=verdicts.path(block.file, round_dir),
                              brief_sha256=block.sha256, harness=harness)
            stands = (start_kinds.Ahead(kind, unblocks, reason, record) if kind is not None
                      else kept)
            if stands is not None:
                fields["kind"] = stands.kind
                for key in ("unblocks", "reason", "record"):
                    if getattr(stands, key) is not None:
                        fields[key] = getattr(stands, key)
        put = read.get("put")
        return [*([] if put is None else [put]), write.Entry(EVENT, fields)]

    try:
        written = write.record(
            write.Where(home.project, home.rounds_dir, slug), by=by,
            gates=[ending.takes_new_work(name, "a mark"), can_start, kind_holds],
            event=event, wait_s=wait_s, at=at)
    except NoLog:
        raise NoRound(name) from None
    after = states.fold(written.round_events)
    now = start_kinds.ahead(after, stage_id)
    placed = read.get("placed")
    if now is not None and placed is None:
        placed = _would_place(after, stage_id, now.kind, unblocks=now.unblocks,
                              reason=now.reason, by=by, settings=settings, env=env)
    fields = None if placed is None else placed.fields or {}
    question = read.get("question")
    put = read.get("put")
    return SetStart(
        name=name, stage=stage_id, given=given(after, stage_id),
        event=next(one for one in written.events if one["type"] == EVENT),
        failed=written.failed, kind=now,
        level=None if fields is None else fields.get("level"),
        question=(question.id if question is not None
                  else put.fields["id"] if put is not None else None),
        asked=put is not None,
        agreed=None if fields is None or "placed" not in read else fields.get("agreed"),
        why=None if placed is None or "placed" not in read else placed.why)


def _would_place(state: states.State, stage_id: str, kind: str, *,
                 unblocks: str | None, reason: str | None, by: str, settings,
                 env=None) -> level_asks.Placed | None:
    """The level a self-start would give the stage now with the kind `kind`, as
    `commission` places it, `wait` read as `below`; None for a kind config doesn't
    have."""
    kinds = start_kinds.configured_kinds(settings)
    known = None if kinds is None else kinds.get(kind)
    if known is None:
        return None
    base = {"stage": stage_id, "kind": kind, "by": by}
    for key, value in (("unblocks", unblocks), ("reason", reason)):
        if value is not None:
            base[key] = value
    return level_asks.kind_placed(
        state, stage_id, kind=known, configured=levels.configured(settings), kinds=kinds,
        rank=known.rank, base=base, reason=reason, settings=settings, env=env,
        wait_reads_below=True)


# -- the self-start -----------------------------------------------------------------------

def is_on(settings, project: str) -> bool:
    """Whether the self-start is on for the rounds whose home is `project`."""
    return own.round_setting(settings, project, SETTING) is True


def start_off_written(settings, project: str) -> bool:
    """Whether the person wrote `start_when_ready` off for `project`: in the
    project's own table, or in `defaults` in the config file, as against the
    value as shipped. A plain `false` read does not tell the two apart."""
    table = own.project_table(settings, project)
    if SETTING in table:
        return table[SETTING] is not True
    source = getattr(settings, "source", None)
    if not callable(source):
        return False
    try:
        if not own.in_file(settings, f"defaults.{SETTING}"):
            return False
    except UnfencedTest:
        raise
    except Exception:  # noqa: BLE001 -- an unread source reads as shipped
        return False
    return own.round_setting(settings, project, SETTING) is not True


def is_on_for(settings, project: str, state) -> bool:
    """Whether the self-start is on for one round: the project's switch, or the
    round's own go where the switch stands as shipped. Nothing is written into
    the project's settings for the go's turn-on."""
    if is_on(settings, project):
        return True
    if state is None or not state.started:
        return False
    return not start_off_written(settings, project)


def go_on_for(settings, project: str, state) -> bool:
    """Whether the round `state` is of has its go's own turn-on: a go on record
    and no `off` the person wrote for its project."""
    return (state is not None and bool(state.started)
            and not start_off_written(settings, project))


def go_round_on(name: str, *, settings=None) -> bool:
    """Whether the one round `name` has its go's own turn-on."""
    settings = own.load() if settings is None else settings
    try:
        shown = showing.show(name, settings=settings, refresh=False)
    except RoundsError:
        return False
    return go_on_for(settings, name.partition("/")[0], shown.state)


def round_on(name: str, *, settings=None) -> bool:
    """Whether the self-start is on for the one round `name`, go included."""
    settings = own.load() if settings is None else settings
    try:
        shown = showing.show(name, settings=settings, refresh=False)
    except RoundsError:
        return False
    if shown.state is None:
        return False
    project = name.partition("/")[0]
    return is_on_for(settings, project, shown.state)


#: What a queued commission records as its builder: the queue assigns the worker,
#: as `driving` names a queued step's holder.
QUEUED_BUILDER = "the queue"


def _receives(api, name: str) -> bool:
    """Whether a session of `name` runs now, by `telling.Teller.can_receive`:
    no comms, a name comms does not take, or a read that raises reads as no."""
    if api is None:
        return False
    can = getattr(api, "can_receive", None)
    if callable(can):
        try:
            return bool(can(name))
        except UnfencedTest:
            raise
        except Exception:  # noqa: BLE001 -- an unread answer reads as no
            return False
    return telling.Teller(telling.MODULE, comms=api).can_receive(name)


def has_go(name: str, *, settings=None) -> bool:
    """Whether the one round `name` has a go on record, whatever its project's
    switches say."""
    settings = own.load() if settings is None else settings
    try:
        shown = showing.show(name, settings=settings, refresh=False)
    except RoundsError:
        return False
    return shown.state is not None and bool(shown.state.started)


def start_ready(*, by: str, settings=None, comms=telling.LOAD, env=None,
                say: Callable[[str], None] | None = None,
                reader: needs.Reader | None = None) -> list[Start]:
    """Start every stage that reads ready, in every open round of every project where
    the self-start is on. `by` is who acts, each event's actor. The rest are
    `after_finish`'s. Returns what was done, one `Start` per stage acted on or told."""
    return _run(_rounds(settings=settings), by=by, settings=settings, comms=comms,
                env=env, say=say, reader=reader)


def after_finish(name: str, stage: str, *, by: str, settings=None, comms=telling.LOAD,
                 env=None, say: Callable[[str], None] | None = None,
                 reader: needs.Reader | None = None) -> list[Start]:
    """Start the stages a finish of `stage` of the round `name` may have made ready:
    the stages of that round, and of every round with a stage that needs it. `comms`
    is comms' teller (`telling.LOAD` loads it, None sends nothing), `env` the
    environment for paths, `say` a callback given each line, and `reader` answers how
    a need reads (`needs.read` when left out)."""
    # A need names the project by its key in any case, as the round's name may.
    need = f"{name}:{stage}".casefold()
    names = [one for one in _rounds(settings=settings)
             if one[0] == name or any(need == written.casefold()
                                      for other in one[1].state.stages
                                      for written in other.needs)]
    return _run(names, by=by, settings=settings, comms=comms, env=env, say=say,
                reader=reader)


def start_round(name: str, *, by: str, settings=None, comms=telling.LOAD, env=None,
                say: Callable[[str], None] | None = None,
                reader: needs.Reader | None = None) -> list[Start]:
    """Start every stage that reads ready in the open round `name` alone, where the
    self-start is on for its project. The rest are `after_finish`'s."""
    names = [one for one in _rounds(settings=settings) if one[0] == name]
    return _run(names, by=by, settings=settings, comms=comms, env=env, say=say,
                reader=reader)


def _rounds(*, settings) -> list[tuple[str, showing.Shown]]:
    """Every open round of every project where the self-start is on, as read now."""
    settings = own.load() if settings is None else settings
    found = []
    homes, _unresolved = folders.homes(settings)
    for home in homes:
        for slug in folders.slugs(home.rounds_dir):
            name = f"{home.project}/{slug}"
            try:
                shown = showing.show(name, settings=settings, refresh=False)
            except RoundsError:
                continue
            if (shown.state is not None and shown.state.status == states.OPEN
                    and is_on_for(settings, home.project, shown.state)):
                found.append((name, shown))
    return found


def _run(rounds: Iterable[tuple[str, showing.Shown]], *, by: str, settings, comms, env,
         say, reader) -> list[Start]:
    settings = own.load() if settings is None else settings
    api = telling.comms_api() if comms is telling.LOAD else comms
    done: list[Start] = []
    for name, shown in rounds:
        state = shown.state
        if not flows.has(state.steps, commissioning.BUILD):
            continue
        lead = leads.of(state, shown.project_lead)
        lead_name = None if lead is None else str(lead["name"])
        for stage in stages.in_plan(state):
            if stage.round is not None:
                continue
            ctx = _Context(name=name, stage=stage.id, lead=lead_name, by=by,
                           settings=settings, api=api, env=env, say=say, state=state,
                           project_lead=shown.project_lead)
            built = stages.build_of(state, stage.id)
            if built is not None:
                cut_off = _cut_off(state, stage.id) if built == stages.BUILDING else None
                if cut_off is not None:
                    done.append(_resume(ctx, cut_off))
                continue
            hold = parked.of(state, shown.register, stage.id)
            if hold is not None:
                done.append(_held(ctx, hold))
                continue
            step = steps.one(state, steps.COMMISSION, stage.id, name=name,
                             register=shown.register)
            if step is None:
                continue
            if step.state == steps.READY:
                done.append(_start(ctx, given(state, stage.id))
                            if shown.register_unreadable is None
                            else _unread(ctx, PROJECT_LOG, shown.register_unreadable))
            elif step.state == steps.WAITING:
                done += _gone(ctx, state, reader=reader)
    return done


# -- a stage an item names ----------------------------------------------------------------

#: How a stage named by a put-off item reads for its start, in `Planned.how`: all
#: planned; waiting only for what it comes after and needs; something else missing;
#: never to start; built already (started by hand or by an earlier start); a start that
#: was cut off and is taken up again; parked; and a log that can't be read.
ALL_PLANNED = "planned"
PLAN_WAITING = "waiting"
PLAN_MISSING = "missing"
PLAN_NEVER = "never"
PLAN_BUILT = "built"
PLAN_RESUME = "resume"
PLAN_PARKED = "parked"
PLAN_UNREAD = "unread"
#: The kinds of a commission's waits a named stage waits for without a word.
SILENT_WAITS = (steps.AFTER, needs.WAIT_KIND)


@dataclass(frozen=True)
class Missing:
    """What a named stage still needs before it can start: a `code` that stays the same
    while the same thing is missing, the `reason` in words and the command that gives
    it (`fix`)."""

    code: str
    reason: str
    fix: str


@dataclass(frozen=True)
class Planned:
    """How the stage `stage` of the round `name` reads for a start an item asked for:
    `how` (`ALL_PLANNED` or one of the PLAN_ words), the `reason` in words, what is
    `missing` for `PLAN_MISSING`, and the `hold` for `PLAN_PARKED`."""

    name: str
    stage: str
    how: str
    reason: str
    missing: tuple[Missing, ...] = ()
    hold: parked.Hold | None = None


def _launcher_installed() -> bool:
    from moxi import modules

    return modules.available("launcher")


def planned(name: str, stage_id: str, *, settings=None,
            launcher: Callable[[], bool] | None = None) -> Planned:
    """How the stage `stage_id` of the round `name` reads for a start: the round is open,
    the stage is in its plan, is no child round and has no build; it is not parked; its
    `commission` step reads ready; its builder's brief was given ahead; and a launcher is
    installed (`launcher` answers that, `moxi.modules.available` when left out). A
    commission that waits only for its `after` and `needs` reads `PLAN_WAITING`. The
    switch `start_when_ready` is not read. Raises only `UnfencedTest`."""
    settings = own.load() if settings is None else settings
    try:
        shown = showing.show(name, settings=settings, refresh=False)
    except UnfencedTest:
        raise
    except RoundsError as exc:
        return Planned(name, stage_id, PLAN_UNREAD, f"{name} can't be read: {exc.reason}")
    state = shown.state
    if state is None:
        return Planned(name, stage_id, PLAN_UNREAD, f"{name}'s log can't be read")
    if state.status != states.OPEN:
        return Planned(name, stage_id, PLAN_NEVER,
                       f"{name} has ended ({state.status}) without {stage_id}")
    stage = stages.find(state, stage_id)
    if stage is None or stages.state_of(state, stage_id) == stages.LEFT:
        return Planned(name, stage_id, PLAN_NEVER,
                       f"{stage_id} is not in the plan of {name}; "
                       f"{questions.stages_said(state)}")
    if stage.round is not None:
        return Planned(name, stage_id, PLAN_NEVER,
                       f"{stage_id} stands for the round {stage.round}, which has no build")
    built = stages.build_of(state, stage_id)
    if built is not None:
        if built == stages.BUILDING and _cut_off(state, stage_id) is not None:
            return Planned(name, stage_id, PLAN_RESUME,
                           f"{stage_id}'s start was cut off and is taken up again")
        return Planned(name, stage_id, PLAN_BUILT, f"{stage_id} of {name} has a build")
    if shown.register_unreadable is not None:
        unread = shown.register_unreadable
        return Planned(name, stage_id, PLAN_UNREAD,
                       f"{PROJECT_LOG} can't be read ({unread.file} line {unread.line} "
                       f"{unread.problem})")
    hold = parked.of(state, shown.register, stage_id)
    if hold is not None:
        return Planned(name, stage_id, PLAN_PARKED,
                       f"{stage_id} is {parked.WORDS}: {parked.said(hold.data())}",
                       hold=hold)
    missing: list[Missing] = []
    waiting: list[Unmet] = []
    step = (steps.one(state, steps.COMMISSION, stage_id, name=name,
                      register=shown.register)
            if flows.has(state.steps, commissioning.BUILD) else None)
    if step is None:
        missing.append(Missing("flow", f"the flow {state.flow} of {name} has no build",
                               f"moxi rounds mark {name} --flow NAME"))
    for one in () if step is None else step.waits:
        if one.kind in SILENT_WAITS:
            waiting.append(one)
            continue
        code = f"{one.kind or code_of([one.reason])}" + (f":{one.subject}"
                                                         if one.subject else "")
        missing.append(Missing(code, one.reason, one.fix))
    ahead = given(state, stage_id)
    if ahead is None or not ahead.is_queued:
        missing.append(Missing(BRIEF, f"no builder's brief was given ahead for {stage_id}",
                               f"moxi rounds mark {name} {stage_id} --start-queued "
                               "--brief FILE"))
    if not (_launcher_installed if launcher is None else launcher)():
        missing.append(Missing("launcher", "no launcher is installed to run the queue",
                               "install Moxi's launcher module"))
    if missing:
        return Planned(name, stage_id, PLAN_MISSING,
                       "; ".join(one.reason for one in missing), missing=tuple(missing))
    if waiting:
        return Planned(name, stage_id, PLAN_WAITING,
                       "; ".join(one.reason for one in waiting))
    return Planned(name, stage_id, ALL_PLANNED, f"{stage_id} of {name} is all planned")


def start_named(name: str, stage_id: str, *, by: str, settings=None, comms=telling.LOAD,
                env=None, say: Callable[[str], None] | None = None) -> Start:
    """Start the one stage `stage_id` of the round `name` that a put-off item names, with
    the self-start's own steps and with `start_when_ready` not read: a start cut off is
    taken up again, a stage with a build is `TAKEN`, a parked one is `PASSED_OVER` and
    tells nobody, and with the project's log unreadable nothing starts. The lead told is
    the round's. Raises `RoundsError` for a round that can't be read, and
    `UnfencedTest`."""
    settings = own.load() if settings is None else settings
    api = telling.comms_api() if comms is telling.LOAD else comms
    shown = showing.show(name, settings=settings, refresh=False)
    state = shown.state
    if state is None:
        raise shown.unreadable
    lead = leads.of(state, shown.project_lead)
    ctx = _Context(name=name, stage=stage_id, lead=None if lead is None else str(lead["name"]),
                   by=by, settings=settings, api=api, env=env, say=say, state=state,
                   project_lead=shown.project_lead)
    built = stages.build_of(state, stage_id)
    if built is not None:
        cut_off = _cut_off(state, stage_id) if built == stages.BUILDING else None
        if cut_off is not None:
            return _resume(ctx, cut_off)
        return Start(name, stage_id, TAKEN, f"{name} {stage_id} has a build already",
                     lead=ctx.lead)
    hold = parked.of(state, shown.register, stage_id)
    if hold is not None:
        return _held(ctx, hold)
    if shown.register_unreadable is not None:
        return _unread(ctx, PROJECT_LOG, shown.register_unreadable)
    return _start(ctx, given(state, stage_id))


@dataclass(frozen=True)
class _Context:
    name: str
    stage: str
    lead: str | None
    by: str
    settings: object
    api: object
    env: object
    say: Callable[[str], None] | None
    state: object = None
    project_lead: str | None = None


def _held(ctx: _Context, hold: parked.Hold) -> Start:
    """Say why the self-start passed over the stage, without telling anyone."""
    line = (f"{ctx.name} {ctx.stage} is {parked.WORDS}: "
            f"{parked.said(hold.data())}")
    if ctx.say is not None:
        ctx.say(line)
    return Start(ctx.name, ctx.stage, PASSED_OVER, line, lead=ctx.lead)


def _unread(ctx: _Context, log_name: str, unreadable: Unreadable) -> Start:
    """Say that the log `log_name` could not be read for a park, so the stage was not
    started, without telling anyone."""
    line = (f"{ctx.name} {ctx.stage} was not started: {log_name} could not be read "
            f"({unreadable.file} line {unreadable.line} {unreadable.problem})")
    if ctx.say is not None:
        ctx.say(line)
    return Start(ctx.name, ctx.stage, NOT_STARTED, line, lead=ctx.lead)


def _gone(ctx: _Context, state: states.State, *, reader) -> list[Start]:
    """Tell the lead once of each need of the stage that can never be met."""
    found = []
    for need, now in needs.unmet(state, ctx.stage, reader=reader):
        if now != needs.GONE:
            continue
        line = (f"{ctx.name} {ctx.stage} needs {need}, which left its round's plan or "
                "whose round ended, so it will never start by itself; the operator takes "
                f"the need off: moxi rounds rule {ctx.name} unafter:{ctx.stage}={need} "
                "--record PTR")
        _tell(ctx, (NEEDS_GONE, ctx.name, ctx.stage, need), line)
        found.append(Start(ctx.name, ctx.stage, GONE, line, lead=ctx.lead))
    return found


def _nobody(ctx: _Context) -> Start:
    """Leave the stage uncommissioned: it reads ready, nobody on it."""
    line = f"{ctx.name} {ctx.stage} is ready, nobody on it"
    _tell(ctx, (STARTED, ctx.name, ctx.stage, NOBODY), line)
    return Start(ctx.name, ctx.stage, NOBODY, line, lead=ctx.lead)


def _start(ctx: _Context, ahead: Given | None) -> Start:
    """Commission the stage, write its block and brief, queue it where a body was given
    ahead, and tell who hears it. The lead's name fills in as the builder only while a
    session of that name runs; otherwise, and with no queued body given ahead, the
    stage stays uncommissioned. In a round with a go no name is used at all: a builder
    given ahead by name counts only while a session of that name runs, and then
    nothing is queued; without such a session the stage gets its written brief and
    its queue job, its commission recording `QUEUED_BUILDER` as its builder."""
    builder = ahead.builder if ahead is not None and ahead.builder else None
    has_go = ctx.state is not None and bool(getattr(ctx.state, "started", None))
    queued_ahead = ahead is not None and ahead.is_queued
    hand_named = False
    if has_go and builder is not None:
        if _receives(ctx.api, builder):
            hand_named = True
        else:
            builder = QUEUED_BUILDER
    if builder is None and has_go:
        builder = QUEUED_BUILDER
    if builder is None and not queued_ahead:
        if ctx.lead is not None and _receives(ctx.api, ctx.lead):
            builder = ctx.lead
    if builder is None:
        if queued_ahead:
            builder = (ctx.lead if not has_go and ctx.lead is not None
                       and _receives(ctx.api, ctx.lead) else QUEUED_BUILDER)
        else:
            return _nobody(ctx)
    if hand_named:
        ahead = None
    try:
        made = commissioning.commission(ctx.name, ctx.stage, builder=builder, by=ctx.by,
                                        settings=ctx.settings, env=ctx.env,
                                        caller_=acts.NO_SESSION, self_start=True)
    except UnfencedTest:
        raise
    except commissioning.SelfStartHeld as exc:
        return _held(ctx, exc.hold)
    except commissioning.SelfStartProjectUnreadable as exc:
        return _unread(ctx, PROJECT_LOG, exc.unreadable)
    except Refused as exc:
        if _taken(ctx):
            return Start(ctx.name, ctx.stage, TAKEN,
                         f"{ctx.name} {ctx.stage} was commissioned meanwhile",
                         lead=ctx.lead)
        return _refused(ctx, COMMISSION, None, [one.reason for one in exc.unmet])
    except RoundsError as exc:
        return _refused(ctx, COMMISSION, None, [exc.reason])
    lines = list(made.block.lines) if made.block is not None else []
    if _never_runs(made.event):
        kept = _parked(ctx, build=made.build, scratch=made.scratch, lines=lines,
                       commissioned=made.event)
        return kept if kept.outcome == PARKED else _ended(kept, made.scratch)
    if has_go and not hand_named and not (ahead is not None and ahead.is_queued):
        ahead = _written_brief(ctx) or ahead
    return _ended(_carry(ctx, ahead, build=made.build, scratch=made.scratch, lines=lines,
                         marked=False, goes_in=_goes_in(ctx, made.event, made.level)),
                  made.scratch)


def _design_entry(design: Path, stage_id: str) -> list[str]:
    """The lines of the design's own entry for the stage `stage_id`: its
    `[[stage]]` table in `design`, empty where the file or the entry is not there."""
    try:
        rows = design.read_text(encoding="utf-8-sig").splitlines()
    except (OSError, UnicodeDecodeError):
        return []
    for at, row in enumerate(rows):
        if row.strip() != "[[stage]]":
            continue
        entry = []
        for one in rows[at:]:
            if entry and (one.strip().startswith("[[") or one.strip() == "```"):
                break
            entry.append(one)
        if any(one.strip() == f'id = "{stage_id}"' for one in entry):
            return entry
    return []


def _design_stage(design: Path, stage_id: str):
    """The design's parsed stage `stage_id` from `design`, or None where the design
    or its entry can't be read."""
    from . import design_block

    try:
        block = design_block.read(design)
    except (RoundsError, OSError, UnicodeDecodeError, ValueError):
        return None
    return next((one for one in block.stages if one.id == stage_id), None)


def _design_prose(design: Path, stage_id: str) -> list[str]:
    """The prose of `design` for `stage_id`: the headed sections outside its data
    block that name the stage, in the design's order."""
    try:
        rows = design.read_text(encoding="utf-8-sig").splitlines()
    except (OSError, UnicodeDecodeError):
        return []
    kept: list[str] = []
    section: list[str] = []
    in_block = False

    def flush() -> None:
        if section and re.search(rf"\b{re.escape(stage_id)}\b", "\n".join(section)):
            kept.extend([*section, ""])

    for row in rows:
        if row.strip().startswith("```"):
            if in_block:
                in_block = False
            elif "toml" in row:
                in_block = True
            continue
        if in_block:
            continue
        if row.startswith("#"):
            flush()
            section = [row]
        else:
            section.append(row)
    flush()
    return kept


def _written_brief(ctx: _Context) -> Given | None:
    """The builder's brief rounds writes for the stage of a round with a go, from
    the stage and the design: its done line, its files, its repo and branch, the
    design's own entry for it and its part of the design's prose. Written into
    the round's folder, for `_carry` to mark for the queue as a brief given
    ahead is marked."""
    stage = stages.find(ctx.state, ctx.stage) if ctx.state is not None else None
    if stage is None:
        return None
    project, slug = folders.split(ctx.name)
    round_dir = folders.home(project, ctx.settings).round_dir(slug)
    design = round_dir / "design.md"
    lines = [f"# Build brief for {ctx.stage} of {ctx.name}", "",
             "Build this stage from the design's entry for it, in slices that each "
             "test and commit on their own.", "",
             "## Done when", "",
             stage.done_when or "The design names no done line for this stage.", ""]
    if stage.why:
        lines.extend([f"Why it lands on its own: {stage.why}", ""])
    lines.extend([f"Repo: {stage.repo}", f"Branch: {stage.branch}", ""])
    parsed = _design_stage(design, ctx.stage)
    if parsed is not None and parsed.files is not None:
        lines.extend([f"Files: {parsed.files} files it adds or changes, as the "
                      "design counts them.", ""])
    if parsed is not None and parsed.packages:
        lines.extend([f"Packages: {', '.join(parsed.packages)}", ""])
    if stage.slices:
        lines.extend(["Slices:", "" , *(f"- {one.get('id')}: {one.get('what')}"
                                        for one in stage.slices), ""])
    entry = _design_entry(design, ctx.stage)
    if entry:
        lines.extend(["## The stage in the design", "", "```toml", *entry, "```", ""])
    prose = _design_prose(design, ctx.stage)
    if prose:
        lines.extend(["## The design for this stage", "", *prose])
    lines.extend([
        "Read the design in the round's folder (`design.md`) for the part this "
        "stage builds, and the repo's lines for a build in its commission block "
        "above this brief.", "",
        "```toml rounds", f'stage = "{ctx.stage}"', "```", ""])
    path = round_dir / f"brief-build-{ctx.stage}.md"
    try:
        _write(path, "\n".join(lines))
    except OSError:
        return None
    return Given(stage=ctx.stage, brief=path.name)


def _never_runs(commissioned: dict) -> bool:
    """Whether the commission gave the build a level that never runs."""
    return (commissioned.get("as_set") or {}).get("runs") == parked.NEVER


def _kind_words(ctx: _Context, commissioned: dict) -> str | None:
    """The words of the build's kind as the lead is told them. A lead that is the
    build's builder, as with no builder given ahead, can't change its level, so then the
    mark names who runs it."""
    builder = commissioned.get("builder")
    return start_kinds.words(ctx.name, ctx.stage, kind=commissioned.get("kind"),
                             came_from=commissioned.get("kind_from"),
                             passed_over=commissioned.get("passed_over") or (),
                             builder=builder if builder and builder == ctx.lead else None)


def _goes_in(ctx: _Context, commissioned: dict, line: dict | None,
             now: dict | None = None) -> str:
    """The end of the line told: the level the build went in at and the words of its
    kind, from its commission and the `build.level` line of its append; with `now`, a
    later level line, the level it stands at. Empty for a build with no kind and no
    words, as with no kinds configured."""
    if now is not None:
        kind = f", kind {now['kind']}" if now.get("kind") else ""
        return f"; it stands at {now.get('level')} now{kind}"
    words = _kind_words(ctx, commissioned)
    if commissioned.get("kind") is None:
        if words is None:
            return ""
        plain = levels.plain(levels.configured(ctx.settings)).name
        return f"; it goes in at {plain}, the plain level, with {words}"
    line = line or {}
    level = line.get("level") or commissioned.get("level")
    said = words or f"kind {commissioned['kind']}"
    if line.get("asked"):
        return f"; it goes in at {level} while {line['asked']} is open, {said}"
    return f"; it goes in at {level}, {said}"


def _parked(ctx: _Context, *, build: str, scratch: Path, lines: list[str],
            commissioned: dict) -> Start:
    """Write the block of a build its kind parked and tell the lead once that nothing
    builds it until a lead releases it; nothing is queued."""
    block_file = scratch / BLOCK_FILE
    try:
        _write(block_file, "\n".join(lines) + "\n")
    except OSError as exc:
        return _refused(ctx, BRIEF, "block-unwritten",
                        [f"the commission block can't be written to {block_file}: "
                         f"{exc.strerror or exc}"], build=build)
    words = _kind_words(ctx, commissioned)
    line = (f"{ctx.name} {ctx.stage} is commissioned and parked: its commission block is "
            f"in {block_file}, and nothing builds it until a lead releases it"
            + ("" if words is None else f"; {words}"))
    _tell(ctx, (STARTED, ctx.name, ctx.stage, build, PARKED_KEY), line)
    return Start(ctx.name, ctx.stage, PARKED, line, lead=ctx.lead, build=build,
                 block=block_file)


def _append_line(state: states.State, commissioned: dict) -> dict | None:
    """The `build.level` line the commission's append wrote after it, or None."""
    return next((event for event in state.history
                 if event.get("type") == levels.LEVEL and event["n"] == commissioned["n"] + 1
                 and event.get("stage") == commissioned.get("stage")
                 and event.get("build") == commissioned.get("build")), None)


def _cut_off(state: states.State, stage_id: str) -> dict | None:
    """The open build's commission when the self-start made it here and the steps after
    it never ended: no `DONE_FILE` in its scratch folder, which is still there."""
    found = None
    for event in state.history:
        if event.get("type") == "build.commissioned" and event.get("stage") == stage_id:
            found = event
    if found is None or found.get("self_start") is not True \
            or not places.made_here(found, unrecorded_is_here=False):
        return None
    scratch = Path(places.expand_home(found["scratch"]))
    if not scratch.is_dir() or (scratch / DONE_FILE).exists():
        return None
    return found


def _resume(ctx: _Context, commissioned: dict) -> Start:
    """Do again the steps after a self-start's commission that were cut off, unless the
    stage is parked. The logs are read again here: a pass reads every round before it
    acts on the first, so a park may have been marked since."""
    scratch = Path(places.expand_home(commissioned["scratch"]))
    build = commissioned.get("build")
    try:
        shown = showing.show(ctx.name, settings=ctx.settings, refresh=False)
    except UnfencedTest:
        raise
    except RoundsError as exc:
        return _refused(ctx, BRIEF, "round-unread", [exc.reason], build=build)
    if shown.state is None:
        return _unread(ctx, ROUND_LOG, shown.unreadable)
    state = shown.state
    first = _append_line(state, commissioned)
    newest = levels.recorded(state, ctx.stage)
    later = None if newest is None or (first is not None and newest["n"] == first["n"]) \
        else newest
    hold = parked.of(state, shown.register, ctx.stage)
    if hold is not None:
        if hold.whose == parked.LEVEL and _never_runs(commissioned) and later is None:
            # Parked by the level its commission gave it: the tell may have been cut off.
            _tell_parked_again(ctx, commissioned, scratch=scratch, build=build)
        return _held(ctx, hold)
    if shown.register_unreadable is not None:
        return _unread(ctx, PROJECT_LOG, shown.register_unreadable)
    try:
        lines = briefing.block_lines(ctx.name, ctx.stage, settings=ctx.settings)
    except UnfencedTest:
        raise
    except RoundsError as exc:
        return _ended(_refused(ctx, BRIEF, "block-unread", [exc.reason], build=build),
                      scratch)
    marks = [event for event in state.history
             if event.get("type") == step_workers.EVENT and event.get("stage") == ctx.stage
             and event.get("step") == steps.BUILD and event["n"] > commissioned["n"]]
    if marks and not marks[-1].get("queued"):
        # Someone gave the build its worker by hand since: it is theirs now.
        return _ended(Start(ctx.name, ctx.stage, TAKEN,
                            f"{ctx.name} {ctx.stage} was given its builder meanwhile",
                            lead=ctx.lead, build=build), scratch)
    return _ended(_carry(ctx, given(state, ctx.stage), build=build, scratch=scratch,
                         lines=lines, marked=bool(marks),
                         goes_in=_goes_in(ctx, commissioned, first, later)), scratch)


def _tell_parked_again(ctx: _Context, commissioned: dict, *, scratch: Path,
                       build: str | None) -> None:
    """Write the block of a build its kind parked and tell the parked line again, under
    the same key: comms sends it once. Nothing is told where the block can't be read."""
    try:
        lines = briefing.block_lines(ctx.name, ctx.stage, settings=ctx.settings)
    except UnfencedTest:
        raise
    except RoundsError:
        return
    _parked(ctx, build=build, scratch=scratch, lines=lines, commissioned=commissioned)


def _ended(start: Start, scratch: Path) -> Start:
    """Leave `DONE_FILE` in the build's scratch folder: the steps after the commission
    ended, so no later pass takes them up. A stage passed over or an unreadable project
    log has not ended these steps and leaves no file. A file that can't be written leaves them
    to the next pass, whose tells comms sends no second time."""
    if start.outcome == PASSED_OVER or (start.outcome == NOT_STARTED
                                          and start.step is None):
        return start
    try:
        _write(scratch / DONE_FILE, f"{start.outcome}\n")
    except OSError:
        pass
    return start


def _carry(ctx: _Context, ahead: Given | None, *, build: str, scratch: Path,
           lines: list[str], marked: bool, goes_in: str = "") -> Start:
    """Steps 2 to 4 for the build `build`: write its block and brief into `scratch`,
    queue it where a body was given ahead unless it is `marked` for the queue already,
    and tell the lead, the line ending with `goes_in` (`_goes_in`)."""
    block_file = scratch / BLOCK_FILE
    try:
        _write(block_file, "\n".join(lines) + "\n")
    except OSError as exc:
        return _refused(ctx, BRIEF, "block-unwritten",
                        [f"the commission block can't be written to {block_file}: "
                         f"{exc.strerror or exc}"], build=build)
    if ahead is None or not ahead.is_queued:
        line = (f"{ctx.name} {ctx.stage} is commissioned and ready to start: its "
                f"commission block is in {block_file}; start its builder, or queue it "
                f"with mark --step build --queued --brief")
        if own.round_setting(ctx.settings, ctx.name.partition("/")[0], DRIVE) is True:
            line = (f"{ctx.name} {ctx.stage} is commissioned and ready to build: its "
                    f"commission block is in {block_file}; the driver writes no build "
                    "brief. Write its slices and queue it with mark --step build "
                    "--queued --brief F, or start its builder (and claim it); the driver "
                    "takes it from its hand-in: first verification, fixes, re-checks, "
                    "landing")
        line += goes_in
        _tell(ctx, (STARTED, ctx.name, ctx.stage, build), line)
        return Start(ctx.name, ctx.stage, READY, line, lead=ctx.lead, build=build,
                     block=block_file)
    body_file = _stored(ahead.brief, ctx)
    try:
        body = body_file.read_text(encoding="utf-8-sig")
    except (OSError, UnicodeDecodeError) as exc:
        said = exc.strerror if isinstance(exc, OSError) else "it is not UTF-8 text"
        return _refused(ctx, BRIEF, "body-gone",
                        [f"the brief's body {body_file} can't be read: {said or exc}"],
                        build=build)
    brief_file = scratch / BRIEF_FILE
    try:
        _write(brief_file, "\n".join(lines) + "\n\n" + body)
    except OSError as exc:
        return _refused(ctx, BRIEF, "brief-unwritten",
                        [f"the brief can't be written to {brief_file}: "
                         f"{exc.strerror or exc}"], build=build)
    try:
        if not marked:
            step_workers.mark(ctx.name, steps.BUILD, stage=ctx.stage, queued=True,
                              brief=brief_file, harness=ahead.harness, by=ctx.by,
                              settings=ctx.settings, self_start=True)
    except UnfencedTest:
        raise
    except step_workers.SelfStartHeld as exc:
        return _held(ctx, exc.hold)
    except step_workers.SelfStartProjectUnreadable as exc:
        return _unread(ctx, PROJECT_LOG, exc.unreadable)
    except Refused as exc:
        return _refused(ctx, MARK, None, [one.reason for one in exc.unmet],
                        build=build)
    except BadBlock as exc:
        return _refused(ctx, MARK, None, [exc.reason], build=build)
    except RoundsError as exc:
        return _refused(ctx, MARK, None, [exc.reason], build=build)
    line = f"{ctx.name} {ctx.stage} is commissioned and queued: brief {brief_file}{goes_in}"
    _tell(ctx, (STARTED, ctx.name, ctx.stage, build), line)
    return Start(ctx.name, ctx.stage, QUEUED, line, lead=ctx.lead, build=build,
                 block=block_file, brief=brief_file)


def _stored(recorded: str, ctx: _Context) -> Path:
    """The body file as the log names it: from the round's folder when relative."""
    path = Path(places.expand_home(recorded))
    if path.is_absolute():
        return path
    project, slug = folders.split(ctx.name)
    return folders.home(project, ctx.settings).round_dir(slug) / path


def _write(path: Path, text: str) -> None:
    files.atomic_write(path, text)


def _taken(ctx: _Context) -> bool:
    """Whether the stage has a build now: one commissioned meanwhile by hand."""
    try:
        shown = showing.show(ctx.name, settings=ctx.settings, refresh=False)
    except RoundsError:
        return False
    return shown.state is not None and stages.build_of(shown.state, ctx.stage) is not None


def code_of(reasons: list[str]) -> str:
    """A refusal's code: the word before the first reason's colon where it starts with
    one (`needs-builder: ...`), else a digest of every reason, so the same refusal
    reads the same code."""
    first = reasons[0] if reasons else ""
    word, colon, _rest = first.partition(":")
    if colon and word and " " not in word:
        return word
    return hashlib.sha256("\n".join(reasons).encode("utf-8")).hexdigest()[:12]


def _refused(ctx: _Context, step: str, code: str | None, reasons: list[str], *,
             build: str | None = None) -> Start:
    code = code_of(reasons) if code is None else code
    stands = (" The stage stays commissioned; write its brief and queue it, or start "
              "its builder." if build is not None else "")
    line = (f"{ctx.name} {ctx.stage} could not be started by itself: {step} was refused: "
            f"{'; '.join(reasons)}.{stands} Read it with: moxi rounds next {ctx.name}")
    _tell(ctx, (REFUSED, ctx.name, ctx.stage, step, code), line)
    return Start(ctx.name, ctx.stage, NOT_STARTED, line, lead=ctx.lead, step=step,
                 code=code, build=build)


def _recipient(ctx: _Context) -> str | None:
    """Who hears a tell, by the order `go_look._names` walks: the session that
    gave the go, the round's lead, the project's lead, comms' queue owner; the
    first whose session runs now. Nobody with no session is told."""
    if ctx.api is None:
        return None
    candidates: list[str] = []
    state = ctx.state
    if state is not None and getattr(state, "started", None):
        try:
            from . import go_look

            candidates = go_look._names(ctx.api, state, ctx.project_lead)
        except UnfencedTest:
            raise
        except Exception:  # noqa: BLE001 -- comms without the order reads as the lead
            candidates = []
    if not candidates:
        candidates = [one for one in (ctx.lead, ctx.project_lead) if one]
    for name in dict.fromkeys(candidates):
        if _receives(ctx.api, str(name)):
            return str(name)
    return None


def _tell(ctx: _Context, key: tuple[str, ...], text: str) -> None:
    """Tell who hears it once under `key`, and say the line. Nothing is sent
    without comms or to a name whose session does not run; a send that fails
    is retried by comms' teller."""
    if ctx.say is not None:
        ctx.say(text)
    if ctx.api is None:
        return
    to = _recipient(ctx)
    if to is None:
        return
    try:
        ctx.api.tell(telling.MODULE, telling.SENDER, key, [to], text,
                     retry_reserved=True)
    except UnfencedTest:
        raise
    except Exception:  # comms' teller retries its own keys
        return


__all__ = ["EVENT", "SETTING", "STARTED", "REFUSED", "NEEDS_GONE", "PARKED_KEY",
           "COMMISSION", "BRIEF",
           "MARK", "BLOCK_FILE", "BRIEF_FILE", "DONE_FILE", "QUEUED", "READY", "NOBODY",
           "TAKEN", "NOT_STARTED",
           "GONE", "PARKED", "PASSED_OVER", "Given", "SetStart", "Start", "given", "set_start",
           "is_on", "is_on_for", "round_on", "go_on_for", "go_round_on",
           "start_off_written", "has_go", "QUEUED_BUILDER",
           "start_ready", "start_round", "after_finish", "code_of",
           "ALL_PLANNED", "PLAN_WAITING", "PLAN_MISSING", "PLAN_NEVER", "PLAN_BUILT",
           "PLAN_RESUME", "PLAN_PARKED", "PLAN_UNREAD", "SILENT_WAITS", "Missing",
           "Planned", "planned", "start_named"]
