"""The self-start: rounds commissions a stage by itself once what it waits for has
finished, and tells the round's lead.

**The switch.** `start_when_ready`, a round setting read for the round's project
(`defaults`, or the project's own table), shipped off. Where it is on it holds for every
stage of every round of the project; there is no choice per stage.

**When.** After each finish of a stage (`moxi rounds finish`, and the lander's finish
of a member), for the stages of that round and of every round with a stage that needs
it (`after_finish`); and at each pass of the round notice timer, for every stage
(`start_ready`), so a stage made ready by a ruling, a verdict or a skip starts too.

**Which stages.** A stage of the plan that stands for a build, has no build open or
finished, and whose `commission` step reads ready: every stage in its `after` and every
build in its `needs` finished, no question holding it, the design verified. A stage
that waits is not touched and nothing is told; the one wait told is a need that can
never be met (`needs-gone`), once per need.

**On hold.** A stage on hold (`on_hold`) is passed over: the pass says so and tells
nobody, and a later pass starts it once the hold is off. The pass reads the hold first,
and `commission` reads it again under the locks its write holds, so a hold marked
between the two stands. A start that was cut off is read again just before it is taken
up. Where the project's log can't be read a hold may be there unseen, so nothing of that
project is started or taken up. A project with no log yet has no hold.

**How**, in order, each step through the verb that owns it:

1. `commission` with the builder the lead gave ahead (`--start-builder`), else the
   round's lead (`leads.of`). Its gates stand. A stage commissioned meanwhile by hand is
   no refusal: nothing more is done or told.
2. The commission block is written to `commission.txt` in the build's scratch folder.
   With a queued body given ahead (`--start-queued --brief FILE`), the builder's brief
   is written beside it, `brief-build.md`: the block, then the body read from its file
   now.
3. With that brief: `mark ROUND B<n> --step build --queued --brief <it>`, step_workers'
   own verb with its own sizing and refusals.
4. The round's lead is told, under the key `("started", round, stage, build)`.

**A start cut off.** The self-start's commission says so in its event (`self_start`),
and once the steps after it are done, told or refused, it leaves `self-start.done` in
the build's scratch folder. A later pass takes up each open build of the self-start's on
this machine that has no such file: it reads the block as the commission printed it and
does steps 2 to 4 again, queueing only where nothing marked the build for the queue
since; the lead is told once, as the keys are the same. A build given its worker by hand
meanwhile is left as it is, and nothing is told.

A refusal at any step is told to the lead once per step and code, under
`("start-refused", round, stage, step, code)`; what the lead gave ahead stays, and a
refusal after step 1 leaves the stage commissioned. The code is the refusal's own word
where it has one, else a digest of its reasons.

**What the lead gives ahead.** `set_start`, from `mark ROUND B<n> --start-builder NAME`,
`--start-queued --brief FILE [--harness H[,H...]]` and `--start-clear`, writes one
`stage.start_set` that holds the whole of it, so the newest for a stage is what stands
(`given`). The body is sized now, as `mark --brief` sizes a brief, so a body that would
be refused is refused at the mark.

Every tell goes through comms' teller under rounds' name; without comms, nothing is
sent and the outcome is still returned and said.
"""

from __future__ import annotations

import hashlib
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from pathlib import Path

from moxi import files

from . import (acts, briefing, commissioning, ending, flows, folders, leads, needs, on_hold,
               places, questions, showing, sizing, stages, step_workers, steps, telling,
               verdicts, write)
from . import settings as own
from . import state as states
from .errors import (BadArgument, BadBlock, NoLog, NoRound, Refused, RoundsError,
                     UnfencedTest, Unmet, Unreadable)

#: The event that records what the lead gave ahead for a stage's self-start.
EVENT = "stage.start_set"
#: The round setting that turns the self-start on.
SETTING = "start_when_ready"
#: The driver's switch: on, the line told for a stage with no brief given ahead says what
#: the driver takes from its hand-in.
DRIVE = "drive"

#: The first word of each tell's key.
STARTED = "started"
REFUSED = "start-refused"
NEEDS_GONE = "needs-gone"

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
TAKEN = "taken"
NOT_STARTED = "refused"
GONE = "needs-gone"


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
    after-append callback that raised with what it raised."""

    name: str
    stage: str
    given: Given | None
    event: dict
    failed: tuple = ()


@dataclass(frozen=True)
class Start:
    """What the self-start did with one stage: the round's `name`, the `stage`, its
    `outcome` (`QUEUED`, `READY`, `TAKEN`, `NOT_STARTED`, `GONE` or
    `on_hold.WORDS`), the `lead` told (None when the round has none), the `step` and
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
              harness: str | None = None, clear: bool = False, by: str, settings=None,
              wait_s: float = write.WAIT_S, at: str | None = None) -> SetStart:
    """Record what the self-start of the stage `stage_id` of the round `target` uses:
    `builder`, the name commission gets; with `queued`, the body of the builder's brief
    (`brief`) and the `harness` text; with `clear`, nothing, which takes both back. What
    is not given keeps what stood.

    Raises `BadArgument` for a mix that can't be one, `BadBlock` for a body that can't
    be read, `UnknownProject`, `NoFolder` or `NoRound` for a round that can't be found,
    and `Refused` when the round has ended, the stage is no stage of the plan, stands
    for a child round, has a build open or finished, or the body fails sizing."""
    if not isinstance(target, str) or "/" not in target:
        raise BadArgument(f"{target!r} is not a round",
                          "name the round, as <project>/<slug>")
    if not isinstance(stage_id, str) or not questions.STAGE.fullmatch(stage_id):
        raise BadArgument(f"{stage_id!r} is not a stage's id",
                          "name the stage as B<n>: mark ROUND B<n> --start-builder NAME")
    if clear and (builder is not None or queued):
        raise BadArgument("--start-clear takes back what was given, and gives nothing",
                          "give --start-clear alone")
    if not clear and builder is None and not queued:
        raise BadArgument("nothing says what the self-start uses",
                          "give --start-builder NAME, --start-queued --brief FILE, or "
                          "--start-clear")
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

    def event(view, _result):
        had = given(view.state, stage_id)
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
        return write.Entry(EVENT, fields)

    try:
        written = write.record(
            write.Where(home.project, home.rounds_dir, slug), by=by,
            gates=[ending.takes_new_work(name, "a mark"), can_start], event=event,
            wait_s=wait_s, at=at)
    except NoLog:
        raise NoRound(name) from None
    after = states.fold(written.round_events)
    return SetStart(name=name, stage=stage_id, given=given(after, stage_id),
                    event=written.events[0], failed=written.failed)


# -- the self-start -----------------------------------------------------------------------

def is_on(settings, project: str) -> bool:
    """Whether the self-start is on for the rounds whose home is `project`."""
    return own.round_setting(settings, project, SETTING) is True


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
        if not is_on(settings, home.project):
            continue
        for slug in folders.slugs(home.rounds_dir):
            name = f"{home.project}/{slug}"
            try:
                shown = showing.show(name, settings=settings, refresh=False)
            except RoundsError:
                continue
            if shown.state is not None and shown.state.status == states.OPEN:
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
                           settings=settings, api=api, env=env, say=say)
            built = stages.build_of(state, stage.id)
            if built is not None:
                cut_off = _cut_off(state, stage.id) if built == stages.BUILDING else None
                if cut_off is not None:
                    done.append(_resume(ctx, cut_off))
                continue
            hold = on_hold.of(state, shown.register, stage.id)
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


def _held(ctx: _Context, hold: on_hold.Hold) -> Start:
    """Say why the self-start passed over the stage, without telling anyone."""
    line = (f"{ctx.name} {ctx.stage} is {on_hold.WORDS}: "
            f"{on_hold.said(hold.data())}")
    if ctx.say is not None:
        ctx.say(line)
    return Start(ctx.name, ctx.stage, on_hold.WORDS, line, lead=ctx.lead)


def _unread(ctx: _Context, log_name: str, unreadable: Unreadable) -> Start:
    """Say that the log `log_name` could not be read for a hold, so the stage was not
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


def _start(ctx: _Context, ahead: Given | None) -> Start:
    """Commission the stage, write its block and brief, queue it where a body was given
    ahead, and tell the lead."""
    builder = (ahead.builder if ahead is not None and ahead.builder else None) or ctx.lead
    if builder is None:
        return _refused(ctx, COMMISSION, "no-builder", [
            f"{ctx.stage} has no builder: the round has no lead and none was given "
            "ahead"])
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
    return _ended(_carry(ctx, ahead, build=made.build, scratch=made.scratch, lines=lines,
                         marked=False), made.scratch)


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
    stage is on hold. The logs are read again here: a pass reads every round before it
    acts on the first, so a hold may have been marked since."""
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
    hold = on_hold.of(state, shown.register, ctx.stage)
    if hold is not None:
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
                         lines=lines, marked=bool(marks)), scratch)


def _ended(start: Start, scratch: Path) -> Start:
    """Leave `DONE_FILE` in the build's scratch folder: the steps after the commission
    ended, so no later pass takes them up. A held stage or unreadable project log has
    not ended these steps and leaves no file. A file that can't be written leaves them
    to the next pass, whose tells comms sends no second time."""
    if start.outcome == on_hold.WORDS or (start.outcome == NOT_STARTED
                                          and start.step is None):
        return start
    try:
        _write(scratch / DONE_FILE, f"{start.outcome}\n")
    except OSError:
        pass
    return start


def _carry(ctx: _Context, ahead: Given | None, *, build: str, scratch: Path,
           lines: list[str], marked: bool) -> Start:
    """Steps 2 to 4 for the build `build`: write its block and brief into `scratch`,
    queue it where a body was given ahead unless it is `marked` for the queue already,
    and tell the lead."""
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
    line = f"{ctx.name} {ctx.stage} is commissioned and queued: brief {brief_file}"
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


def _tell(ctx: _Context, key: tuple[str, ...], text: str) -> None:
    """Tell the round's lead once under `key`, and say the line. Nothing is sent
    without comms or a lead; a send that fails is retried by comms' teller."""
    if ctx.say is not None:
        ctx.say(text)
    if ctx.api is None or ctx.lead is None:
        return
    try:
        ctx.api.tell(telling.MODULE, telling.SENDER, key, [ctx.lead], text,
                     retry_reserved=True)
    except UnfencedTest:
        raise
    except Exception:  # comms' teller retries its own keys
        return


__all__ = ["EVENT", "SETTING", "STARTED", "REFUSED", "NEEDS_GONE", "COMMISSION", "BRIEF",
           "MARK", "BLOCK_FILE", "BRIEF_FILE", "DONE_FILE", "QUEUED", "READY", "TAKEN", "NOT_STARTED",
           "GONE", "Given", "SetStart", "Start", "given", "set_start", "is_on",
           "start_ready", "start_round", "after_finish", "code_of"]
