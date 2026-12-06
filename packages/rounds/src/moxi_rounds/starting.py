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
import os
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from pathlib import Path

from . import (acts, commissioning, ending, flows, folders, leads, needs, places, questions,
               showing, sizing, stages, step_workers, steps, telling, verdicts, write)
from . import settings as own
from . import state as states
from .errors import (BadArgument, BadBlock, NoLog, NoRound, Refused, RoundsError,
                     UnfencedTest, Unmet)

#: The event that records what the lead gave ahead for a stage's self-start.
EVENT = "stage.start_set"
#: The round setting that turns the self-start on.
SETTING = "start_when_ready"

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
    `outcome` (`QUEUED`, `READY`, `TAKEN`, `NOT_STARTED` or `GONE`), the `lead` told
    (None when the round has none), the `step` and `code` of a refusal, the `build` id
    and the `block` and `brief` files written, and `line`, what it said."""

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
    need = f"{name}:{stage}"
    names = [one for one in _rounds(settings=settings)
             if one[0] == name or any(need in other.needs for other in one[1].state.stages)]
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
            if stage.round is not None or stages.build_of(state, stage.id) is not None:
                continue
            step = steps.one(state, steps.COMMISSION, stage.id, name=name,
                             register=shown.register)
            if step is None:
                continue
            ctx = _Context(name=name, stage=stage.id, lead=lead_name, by=by,
                           settings=settings, api=api, env=env, say=say)
            if step.state == steps.READY:
                done.append(_start(ctx, given(state, stage.id)))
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
                                        caller_=acts.NO_SESSION)
    except UnfencedTest:
        raise
    except Refused as exc:
        if _taken(ctx):
            return Start(ctx.name, ctx.stage, TAKEN,
                         f"{ctx.name} {ctx.stage} was commissioned meanwhile",
                         lead=ctx.lead)
        return _refused(ctx, COMMISSION, None, [one.reason for one in exc.unmet])
    except RoundsError as exc:
        return _refused(ctx, COMMISSION, None, [exc.reason])
    block_file = made.scratch / BLOCK_FILE
    lines = list(made.block.lines) if made.block is not None else []
    try:
        _write(block_file, "\n".join(lines) + "\n")
    except OSError as exc:
        return _refused(ctx, BRIEF, "block-unwritten",
                        [f"the commission block can't be written to {block_file}: "
                         f"{exc.strerror or exc}"], build=made.build)
    if ahead is None or not ahead.is_queued:
        line = (f"{ctx.name} {ctx.stage} is commissioned and ready to start: its "
                f"commission block is in {block_file}; start its builder, or queue it "
                f"with mark --step build --queued --brief")
        _tell(ctx, (STARTED, ctx.name, ctx.stage, made.build), line)
        return Start(ctx.name, ctx.stage, READY, line, lead=ctx.lead, build=made.build,
                     block=block_file)
    body_file = _stored(ahead.brief, made, ctx)
    try:
        body = body_file.read_text(encoding="utf-8-sig")
    except (OSError, UnicodeDecodeError) as exc:
        said = exc.strerror if isinstance(exc, OSError) else "it is not UTF-8 text"
        return _refused(ctx, BRIEF, "body-gone",
                        [f"the brief's body {body_file} can't be read: {said or exc}"],
                        build=made.build)
    brief_file = made.scratch / BRIEF_FILE
    try:
        _write(brief_file, "\n".join(lines) + "\n\n" + body)
    except OSError as exc:
        return _refused(ctx, BRIEF, "brief-unwritten",
                        [f"the brief can't be written to {brief_file}: "
                         f"{exc.strerror or exc}"], build=made.build)
    try:
        step_workers.mark(ctx.name, steps.BUILD, stage=ctx.stage, queued=True,
                          brief=brief_file, harness=ahead.harness, by=ctx.by,
                          settings=ctx.settings)
    except UnfencedTest:
        raise
    except Refused as exc:
        return _refused(ctx, MARK, None, [one.reason for one in exc.unmet],
                        build=made.build)
    except BadBlock as exc:
        return _refused(ctx, MARK, None, [exc.reason], build=made.build)
    except RoundsError as exc:
        return _refused(ctx, MARK, None, [exc.reason], build=made.build)
    line = f"{ctx.name} {ctx.stage} is commissioned and queued: brief {brief_file}"
    _tell(ctx, (STARTED, ctx.name, ctx.stage, made.build), line)
    return Start(ctx.name, ctx.stage, QUEUED, line, lead=ctx.lead, build=made.build,
                 block=block_file, brief=brief_file)


def _stored(recorded: str, made: commissioning.Commissioned, ctx: _Context) -> Path:
    """The body file as the log names it: from the round's folder when relative."""
    path = Path(places.expand_home(recorded))
    if path.is_absolute():
        return path
    project, slug = folders.split(ctx.name)
    return folders.home(project, ctx.settings).round_dir(slug) / path


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name + ".tmp")
    temp.write_text(text, encoding="utf-8")
    os.replace(temp, path)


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
           "MARK", "BLOCK_FILE", "BRIEF_FILE", "QUEUED", "READY", "TAKEN", "NOT_STARTED",
           "GONE", "Given", "SetStart", "Start", "given", "set_start", "is_on",
           "start_ready", "after_finish", "code_of"]
