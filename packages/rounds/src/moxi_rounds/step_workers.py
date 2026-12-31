"""Who works a step of a round or of an open build, and whether it is marked for the
run queue.

Every step has one record of who works it, and the later write wins:

- A `build` step's record is the build's `builder` field from `build.commissioned`, with
  a separate `queued` flag beside it (`build_worker`). `mark ... B<n> --step build
  --worker NAME` writes `builder` and clears `queued`; `--queued` sets `queued = true`
  and empties `builder`. `--worker none` on a build step is refused (`needs-builder`).
- Every other step (`check`, `verify-design`, `verify-build`, `design`, `retro`, user
  steps) keeps its record from `step.worker` alone (`of_round`): either `worker` set and
  `queued` false, or `queued` true and `worker` None. A later mark replaces it, and
  `--worker none` withdraws it.

With `--queued`, the step also records `{brief, brief_sha256, harness}` beside the who;
a queued `finish` takes no brief where the project sets a `land_command`, as the queue
runs that command for it.
For a stage step the brief is sized first by `sizing`'s rules (and recorded with
`brief.sized` when new); for a round's own step the brief file is read and hashed. The
`harness` text is kept as given, unsplit. A later `--worker` drops all three.

A `build` step marked `--queued` is placed first (`build_place.place`): where it goes is
read before the round's lock is taken, the week included, and in the mark's one hold of
the lock the placing is decided again from the log and recorded as `build.placed`, before
the mark. A placing that stands is kept, and one that fails places the build here: no
failure of it stops the mark. Taking the mark off a build placed in the cloud (`--worker
NAME`) gives its place back (`build_place.let_go`) after the mark is recorded, with the
round's lock still held. Its next mark places it again.
"""

from __future__ import annotations

import hashlib
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from . import (build_place, builds, ending, flows, folders, log, needs, on_hold, questions,
               sizing, stages, steps, verdicts, write)
from . import settings as own
from . import state as states
from .errors import (BadArgument, BadBlock, NoLog, NoRound, Problem, Refused, UnfencedTest,
                     Unmet, Unreadable)

#: The event that sets or clears who works a step.
EVENT = "step.worker"
#: The worker value that withdraws a non-build step's record.
NONE = "none"
#: The code in the refusal when `--worker none` is given for a build step.
NEEDS_BUILDER = "needs-builder"
#: How a refusal names a round-step brief file it could not read.
WHAT = "a brief"

#: The default role of steps whose flow entry may name none (matches `board.BY`).
_DEFAULT_ROLE = {
    steps.QUESTIONS: "operator",
    steps.RATIFY: "operator",
    steps.COMMISSION: "lead",
    steps.CHECK: "builder",
}


def role_of(flow_steps: Sequence[Mapping], step: str) -> str | None:
    """Who does `step` in a round whose recorded flow entries are `flow_steps`."""
    ordered = dict(steps.order(flow_steps))
    entry = ordered.get(step)
    return _DEFAULT_ROLE.get(step) or (entry or {}).get("by")


@dataclass(frozen=True)
class BuildWorker:
    """Who builds a build: `builder` (a name, or None when `queued` is True), `queued`,
    and when queued the `brief` as the log names it, its `brief_sha256`, and `harness`
    as given."""

    builder: str | None
    queued: bool = False
    brief: str | None = None
    brief_sha256: str | None = None
    harness: str | None = None
    actor: str | None = None
    at: str | None = None


@dataclass(frozen=True)
class StepWorker:
    """One active worker record of a step: `step`, `stage` (None for a round's own step),
    `role`, `worker` (None when `queued` is True), `queued`, and when queued `brief`,
    `brief_sha256` and `harness`."""

    step: str
    stage: str | None
    role: str | None
    worker: str | None
    queued: bool
    brief: str | None = None
    brief_sha256: str | None = None
    harness: str | None = None
    actor: str | None = None
    at: str | None = None
    n: int | None = None

    def data(self) -> dict:
        row = {"step": self.step, "stage": self.stage, "role": self.role,
               "worker": self.worker, "queued": self.queued,
               "by": self.actor, "at": self.at}
        if self.queued:
            row.update({"brief": self.brief, "brief_sha256": self.brief_sha256,
                        "harness": self.harness})
        return row


@dataclass(frozen=True)
class MarkedStep:
    """A step after `mark`: the round's `name`, the `step` and `stage`, its `role`,
    `worker`, `queued`, `brief`, `brief_sha256` and `harness`, the `step.worker` `event`
    written, and any after-append failures."""

    name: str
    step: str
    stage: str | None
    role: str | None
    worker: str | None
    queued: bool
    brief: str | None
    brief_sha256: str | None
    harness: str | None
    event: dict
    failed: tuple[tuple[Callable, Exception], ...] = ()


class SelfStartHeld(Refused):
    """A self-start's queued mark refused by the stage's standing hold."""

    def __init__(self, unmet: Sequence[Unmet], *, hold: on_hold.Hold):
        self.hold = hold
        super().__init__(unmet)


class SelfStartProjectUnreadable(Refused):
    """A self-start's queued mark refused because its project log could not be read."""

    def __init__(self, unreadable: Unreadable):
        self.unreadable = unreadable
        super().__init__([Unmet(
            f"the project's log could not be read: {unreadable.reason}",
            unreadable.fix or "repair the project's log, then run the self-start again")])


# -- reading -----------------------------------------------------------------------------

def _str_or_none(value: object) -> str | None:
    return value if isinstance(value, str) and value else None


def build_worker(round_state: states.State, build: builds.Build) -> BuildWorker:
    """The current worker record of `build`'s `build` step: starts from its commission's
    `builder` field, updated by each later `step.worker` for `build` on `build.stage`
    before the build ended or the stage was commissioned again."""
    commissioned = next((one for one in round_state.history if one.get("n") == build.n),
                        None)
    builder = _str_or_none(None if commissioned is None else commissioned.get("builder"))
    current = BuildWorker(builder=builder, queued=False,
                          actor=None if commissioned is None else commissioned.get("actor"),
                          at=None if commissioned is None else commissioned.get("at"))
    for event in round_state.history:
        if event["n"] <= build.n:
            continue
        kind = event["type"]
        if kind == "round.dropped":
            break
        if event.get("stage") != build.stage:
            continue
        if kind in ("build.commissioned", "build.dropped", "finish.done"):
            break
        if kind == EVENT and event.get("step") == steps.BUILD:
            queued = event.get("queued") is True
            if queued:
                current = BuildWorker(
                    builder=None, queued=True,
                    brief=_str_or_none(event.get("brief")),
                    brief_sha256=_str_or_none(event.get("brief_sha256")),
                    harness=_str_or_none(event.get("harness")),
                    actor=event.get("actor"), at=event.get("at"))
            else:
                current = BuildWorker(
                    builder=_str_or_none(event.get("worker")), queued=False,
                    actor=event.get("actor"), at=event.get("at"))
    return current


def of_round(round_state: states.State) -> list[StepWorker]:
    """Every active non-build step worker record of `round_state`, in order of last
    write. A stage step's record belongs to its open build and clears when that build
    ends or is commissioned again; `--worker none` withdraws a record."""
    active: dict[tuple[str | None, str], StepWorker] = {}
    open_stages: set[str] = set()
    for event in round_state.history:
        kind = event["type"]
        stage = event.get("stage")
        if kind == "round.dropped":
            for key in [k for k in active if k[0] is not None]:
                del active[key]
            open_stages.clear()
            continue
        if kind == "build.commissioned" and isinstance(stage, str):
            for key in [k for k in active if k[0] == stage]:
                del active[key]
            open_stages.add(stage)
            continue
        if kind in ("build.dropped", "finish.done") and isinstance(stage, str):
            for key in [k for k in active if k[0] == stage]:
                del active[key]
            open_stages.discard(stage)
            continue
        if kind != EVENT:
            continue
        step = event.get("step")
        if not isinstance(step, str) or not step or step == steps.BUILD:
            continue
        stage_key = stage if isinstance(stage, str) else None
        if stage_key is not None and stage_key not in open_stages:
            continue
        key = (stage_key, step)
        queued = event.get("queued") is True
        worker = None if queued else _str_or_none(event.get("worker"))
        if not queued and worker is None:
            active.pop(key, None)
            continue
        active.pop(key, None)
        active[key] = StepWorker(
            step=step, stage=stage_key, role=_str_or_none(event.get("role")),
            worker=worker, queued=queued,
            brief=_str_or_none(event.get("brief")) if queued else None,
            brief_sha256=_str_or_none(event.get("brief_sha256")) if queued else None,
            harness=_str_or_none(event.get("harness")) if queued else None,
            actor=event.get("actor"), at=event.get("at"), n=event.get("n"))
    return list(active.values())


def queued_steps(round_state: states.State) -> list[StepWorker]:
    """Every step of `round_state` whose active record has `queued` set: both open
    builds' `build` steps and active non-build step worker records."""
    found: list[StepWorker] = []
    if round_state.status != states.OPEN:
        return found
    for one in builds.builds(round_state):
        if one.ended is not None:
            continue
        bw = build_worker(round_state, one)
        if bw.queued:
            found.append(StepWorker(
                step=steps.BUILD, stage=one.stage,
                role=role_of(round_state.steps, steps.BUILD),
                worker=None, queued=True, brief=bw.brief,
                brief_sha256=bw.brief_sha256, harness=bw.harness,
                actor=bw.actor, at=bw.at))
    for one in of_round(round_state):
        if one.queued:
            found.append(one)
    return found


# -- marking -----------------------------------------------------------------------------

def _lands(settings, project: str) -> bool:
    """Whether `project` sets the `land_command` a queued finish with no brief runs."""
    from . import driving

    return bool(driving.land_command(settings, project))


def _read_brief(file: Path | str) -> tuple[Path, str]:
    """Read a round-step brief file as UTF-8 and return `(path, sha256)`. Raises
    `BadBlock` when the file can't be read or is not UTF-8."""
    path = Path(file)
    try:
        raw = path.read_bytes()
    except OSError as exc:
        raise BadBlock(path, WHAT, [Problem(
            None, f"it can't be read: {exc.strerror or exc}",
            "name a file that is there and that you may read")]) from None
    try:
        raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise BadBlock(path, WHAT, [Problem(
            None, "it is not UTF-8 text", "save the file as UTF-8")]) from None
    return path, hashlib.sha256(raw).hexdigest()


def _placed_ahead(round_dir: Path, stage_id: str, *, settings,
                  brief: Path | str | None) -> build_place.Ahead | None:
    """Where the build of `stage_id` would be placed, read with no lock held
    (`build_place.ahead`); None where the round or its stage can't be read now, which the
    mark then refuses or places under its lock."""
    try:
        state = needs.round_state(log.round_log(round_dir))
        stage = stages.find(state, stage_id)
        if stage is None or stage.repo is None:
            return None
        table = own.cloud_build(settings, stage.repo)
    except UnfencedTest:
        raise
    except Exception:  # noqa: BLE001 -- read again under the lock
        return None
    return build_place.ahead(state, stage, table=table, brief=brief)


def _placing(view, stage_id: str, *, name: str, read: build_place.Ahead | None,
             settings) -> write.Entry | None:
    """The `build.placed` the mark of `stage_id` writes before its own record, None where
    a placing stands. Never raises but for the test fence."""
    try:
        stage = stages.find(view.state, stage_id)
        if build_place.placed_of(view.state, stage_id) is not None:
            return None
        if stage is None or stage.repo is None:
            fields = {"stage": stage_id, "place": build_place.HERE,
                      "why": "it builds no repo of its own to send"}
            return write.Entry(build_place.PLACED, fields)
        if read is None:
            read = build_place.Ahead(
                table=own.cloud_build(settings, stage.repo), brief=None, answer=None,
                failed="where it goes could not be read before it was marked")
        fields = build_place.place(view.state, stage, name=name, read=read,
                                   settings=settings)
    except UnfencedTest:
        raise
    except Exception as exc:  # noqa: BLE001 -- a placing that fails places here
        fields = {"stage": stage_id, "place": build_place.HERE,
                  "why": f"the placing failed ({type(exc).__name__}: {exc})"}
    return None if fields is None else write.Entry(build_place.PLACED, fields)


def mark(target: str, step: str, *, stage: str | None = None,
         worker: str | None = None, queued: bool = False,
         brief: Path | str | None = None, harness: str | None = None,
         by: str, settings=None, wait_s: float = write.WAIT_S,
         at: str | None = None, self_start: bool = False) -> MarkedStep:
    """Set or clear who works `step` (on `stage` for a stage step, None for a round's own
    step) of the round `target`: either `--worker NAME|none` or `--queued --brief FILE
    [--harness H[,H...]]`. `self_start` marks the self-start's queued write, which is
    refused while the stage is on hold or the project's log cannot be read.

    A queued `finish` with no brief is taken only where the project sets a
    `land_command`, else `--queued needs --brief FILE` as for any step.

    Raises `BadArgument` for missing or conflicting arguments, `BadBlock` for a brief
    that can't be read or fails block checks, `UnknownProject`, `NoFolder` or `NoRound`
    for a round that can't be found, and `Refused` when the round has ended, the step is
    not in the round's flow, `stage` is given for a round step or left out for a stage
    step, a stage step's stage is not commissioned or already ended, `--worker none` is
    given for a build step (`needs-builder`), a stage step's brief fails sizing, or the
    self-start finds the stage on hold or the project's log unreadable.
    """
    if not isinstance(target, str) or "/" not in target:
        raise BadArgument(f"{target!r} is not a round",
                          "name the round, as <project>/<slug>")
    if not isinstance(step, str) or not step.strip():
        raise BadArgument("--step names no step", "name a step of the round's flow")
    if queued and worker is not None:
        raise BadArgument("give --worker or --queued, not both",
                          "name a worker with --worker NAME|none, or mark the step "
                          "for the queue with --queued --brief FILE")
    if not queued and worker is None:
        raise BadArgument("--step needs --worker NAME|none or --queued --brief FILE",
                          f"moxi rounds mark {target} --step {step} --worker NAME, or "
                          "--queued --brief FILE")
    # A queued finish takes no brief where the project sets a `land_command`: the queue
    # runs that command for it.
    briefless = queued and step == steps.FINISH and brief is None
    if queued:
        if not briefless and (brief is None
                              or (isinstance(brief, str) and not brief.strip())):
            raise BadArgument("--queued needs --brief FILE",
                              f"moxi rounds mark {target} "
                              + (f"{stage} " if stage else "")
                              + f"--step {step} --queued --brief FILE")
        if harness is not None and (not isinstance(harness, str) or not harness.strip()):
            raise BadArgument("--harness names no harness",
                              "give a harness or comma-separated list, or leave "
                              "--harness out")
    else:
        if brief is not None or harness is not None:
            raise BadArgument("--brief and --harness go with --queued only",
                              "leave --brief and --harness out with --worker, or use "
                              "--queued")
        if not isinstance(worker, str) or not worker.strip():
            raise BadArgument("--worker names no worker",
                              "name a worker, or say --worker none to withdraw it")
    if stage is not None and not questions.STAGE.fullmatch(stage):
        raise BadArgument(f"{stage!r} is not a stage's id", "name the stage as B<n>")

    project, slug = folders.split(target)
    settings = own.load() if settings is None else settings
    home = folders.home(project, settings)
    name = f"{home.project}/{slug}"
    round_dir = home.round_dir(slug)
    if briefless and not _lands(settings, home.project):
        raise BadArgument(f"--queued needs --brief FILE: {home.project} sets no "
                          "land_command for a queued finish to run",
                          f"moxi rounds mark {name} {stage or 'B<n>'} --step {step} "
                          f"--queued --brief FILE, or set projects.{home.project}."
                          "land_command")
    limit = own.round_setting(settings, home.project, sizing.LIMIT)
    show = f"moxi rounds show {name}"
    parsed: dict[str, object] = {}
    blocked: on_hold.Hold | None = None
    places = queued and step == steps.BUILD and stage is not None
    read = (_placed_ahead(round_dir, stage, settings=settings, brief=brief)
            if places else None)

    def gates(view):
        unmet: list[Unmet] = []
        closed = ending.takes_new_work(name, "a step worker")(view)
        if closed is not None:
            unmet.append(closed)
        ordered = dict(steps.order(view.state.steps))
        if step not in ordered:
            listed = ", ".join(ordered)
            unmet.append(Unmet(
                f"{step!r} is not a step of {name}'s flow {view.state.flow} ({listed})",
                show))
        else:
            is_stage = flows.STEPS.get(step, flows.STAGE) == flows.STAGE
            if is_stage and stage is None:
                unmet.append(Unmet(
                    f"{step} is a stage's step and needs a stage B<n>",
                    f"moxi rounds mark {name} B<n> --step {step} "
                    + ("--queued --brief FILE" if queued else f"--worker {worker}")))
            elif not is_stage and stage is not None:
                unmet.append(Unmet(
                    f"{step} is a round's own step and takes no stage ({stage})",
                    f"moxi rounds mark {name} --step {step} "
                    + ("--queued --brief FILE" if queued else f"--worker {worker}")))
            elif is_stage:
                build = builds.current(view.state, stage)
                if build is None:
                    unmet.append(Unmet(
                        f"{stage} of {name} is not commissioned",
                        f"moxi rounds next {name}"))
                elif build.ended == builds.FINISHED:
                    unmet.append(Unmet(
                        f"{stage} of {name} is already finished", show))
                elif build.ended is not None:
                    unmet.append(Unmet(
                        f"{stage} of {name} has no open build to mark",
                        f"moxi rounds next {name}"))
        if step == steps.BUILD and not queued and worker == NONE:
            unmet.append(Unmet(
                f"{NEEDS_BUILDER}: a commissioned build always has a builder",
                f"moxi rounds mark {name} {stage or 'B<n>'} --step build "
                "--worker NAME, or --queued --brief FILE"))
        if unmet:
            return unmet
        if queued and not briefless:
            if stage is not None:
                block = sizing.read(brief)
                sizing_unmet = sizing.check_gates(
                    view, name=name, stage_id=stage, block=block, limit=limit)
                if sizing_unmet:
                    return sizing_unmet
                parsed["block"] = block
            else:
                parsed["round_brief"] = _read_brief(brief)
        return None

    def self_start_clear(view):
        nonlocal blocked
        if not self_start or stage is None:
            return None
        blocked = on_hold.of(view.state, view.project_state, stage)
        if blocked is None:
            return None
        return Unmet(
            f"{stage} is {on_hold.WORDS}: {on_hold.said(blocked.data())}",
            f"moxi rounds mark {name} {stage} --release --record PTR")

    def make_events(view, _result):
        role = role_of(view.state.steps, step)
        entries: list[write.Entry] = []
        if briefless:
            fields = {"step": step, "stage": stage, "role": role, "worker": None,
                      "queued": True, "brief": None, "brief_sha256": None,
                      "harness": harness}
        elif queued:
            if stage is not None:
                block = parsed["block"]
                sized_entry = sizing.entry_for(view, stage, block, round_dir)
                if sized_entry is not None:
                    entries.append(sized_entry)
                brief_stored = verdicts.path(block.file, round_dir)
                brief_sha256 = block.sha256
            else:
                path, brief_sha256 = parsed["round_brief"]
                brief_stored = verdicts.path(path, round_dir)
            if places:
                placed = _placing(view, stage, name=name, read=read, settings=settings)
                if placed is not None:
                    entries.append(placed)
            fields = {"step": step, "stage": stage, "role": role, "worker": None,
                      "queued": True, "brief": brief_stored,
                      "brief_sha256": brief_sha256, "harness": harness}
        else:
            stored_worker = None if worker == NONE else worker
            fields = {"step": step, "stage": stage, "role": role,
                      "worker": stored_worker, "queued": False,
                      "brief": None, "brief_sha256": None, "harness": None}
        entries.append(write.Entry(EVENT, fields))
        return entries

    def release_place(written: write.Written) -> None:
        if step == steps.BUILD and not queued and stage is not None:
            build_place.let_go(written.view.state, stage)

    where = write.Where(home.project, home.rounds_dir, slug)
    try:
        written = write.record(
            where, by=by, gates=[gates, self_start_clear], event=make_events,
            after_append=release_place, with_project=self_start, wait_s=wait_s, at=at)
    except NoLog:
        raise NoRound(name) from None
    except Refused as exc:
        if blocked is not None:
            raise SelfStartHeld(exc.unmet, hold=blocked) from None
        raise
    except Unreadable as exc:
        if self_start and exc.file == where.project_log:
            raise SelfStartProjectUnreadable(exc) from None
        raise
    one = written.events[-1]
    return MarkedStep(
        name=name, step=step, stage=stage, role=one.get("role"),
        worker=one.get("worker"), queued=one.get("queued") is True,
        brief=one.get("brief"), brief_sha256=one.get("brief_sha256"),
        harness=one.get("harness"), event=one, failed=written.failed)


__all__ = ["EVENT", "NONE", "NEEDS_BUILDER", "WHAT", "BuildWorker", "StepWorker",
           "MarkedStep", "SelfStartHeld", "SelfStartProjectUnreadable", "role_of",
           "build_worker", "of_round", "queued_steps", "mark"]
