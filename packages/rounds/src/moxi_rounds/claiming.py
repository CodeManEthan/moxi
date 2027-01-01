"""`claim`: a worker records itself as working on a build or on a round's own step, in a
role.

`claim(name, stage, role=...)` names the stage's open build; a stage with none is
refused with the fix. It writes `build.claimed` under the round's lock with the build's
id, the role, the session turns found above the command and the agents gate's answer
(`acts`), a new act id, which the verb prints last (`act_line`), and `launch` (the
launcher's request id from `acts.launch_id`) when stamped, then starts the act's settler,
which settles which agent of the session ran it. A claim never refuses for want of a
session: where none is found the claim is recorded with none, and the build shows no
session for it.

`claim(..., no_session=True)` records the claim for a builder working where this
machine can't see it (a cloud session), run once by whoever starts that builder: it
records that the building began, in the role of the flow's `build` step
(`usual_time.builder_role`), with `harness` and `session` None, `sole` false and no
`launch`, looks for no session and starts no settler. A `role` other than the build
step's is refused, naming that role. Its line says it was made with no session. With
`cloud`, the link of the cloud session the build was sent to, the claim names it and
carries the launcher's request id where one is stamped, so the queue run that sent the
build releases it as it ends.

`claim_step(name, step, role=...)` claims a round's own step (`design`, `verify-design`,
`retro`, and so on) with no stage, writing `step.claimed` with the step, its role from
the flow (or `--role`), the session, `act`, `sole`, and `launch` when stamped, and
starting the same settler. After its event is written it makes the step's scratch
folder (`step_scratch`), which the claim names in its `scratch_line` before the act
line; a folder that can't be had never refuses the claim. A later claim for the same step replaces its active claim
while keeping every claim in the round's log.

**The roles** a build claim takes are the ones the round's flow gives one of a stage's
steps from `build` on (`roles`), read the way the board reads who owes a step: rounds'
own `BY` for a step a flow entry may leave unnamed (`check`), else the entry's `by`. In
the shipped flows that is `builder` (build, check, finish) and `checker` (verify-build);
a flow of the user's own adds the `by` of each step of its own. `builder` is the default.
Any other role is refused, naming the ones the flow gives.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from . import (acts, board, builds, ending, flows, folders, step_scratch, step_workers,
               steps, write)
from . import usual_time
from . import settings as own
from . import state as states
from .errors import BadArgument, NoLog, NoRound, Unmet

#: The role a claim takes when it names none.
BUILDER = "builder"
#: Sentinel meaning read `launch` from the launcher's stamp (`acts.launch_id`).
_READ_LAUNCH = object()

#: The steps of a stage that come before `build`: no claim is for them.
_BEFORE_BUILD = ("commission", "docket")
def roles(entries: Sequence[Mapping]) -> tuple[str, ...]:
    """The roles a flow whose step entries are `entries` gives one of a stage's steps
    from `build` on, in the flow's order, each once."""
    found: list[str] = []
    def add(role) -> None:
        if isinstance(role, str) and role and role not in found:
            found.append(role)

    for step, entry in steps.order(entries):
        if step in _BEFORE_BUILD or flows.STEPS.get(step) == flows.ROUND:
            continue
        add(board.by_of(steps.Step(step, steps.NOT_BUILT, entry=entry)))
    return tuple(found)


@dataclass(frozen=True)
class Claimed:
    """A build claim as recorded: the round's `name`, the `stage`, the build's id
    (`build`), the `role`, the `caller` the act found, the `act` id, the `event`
    written and the launcher's request id (`launch`) when stamped."""

    name: str
    stage: str
    build: str
    role: str
    caller: acts.Caller
    act: str
    event: dict
    launch: str | None = None
    failed: tuple = ()
    #: Whether it was made for a builder elsewhere, with no session looked for.
    no_session: bool = False

    @property
    def line(self) -> str:
        """The act's line, the last the verb prints."""
        said = f"claimed {self.stage} of {self.name} as {self.role}"
        return acts.act_line(f"{said}, with no session" if self.no_session else said,
                             self.act)


@dataclass(frozen=True)
class StepClaimed:
    """A round-step claim as recorded: the round's `name`, the `step`, the `role`,
    the `caller` the act found, the `act` id, the `event` written and the launcher's
    request id (`launch`) when stamped. `scratch` is the step's scratch folder, or
    None where it could not be had, and `scratch_line` the line that names it."""

    name: str
    step: str
    role: str
    caller: acts.Caller
    act: str
    event: dict
    launch: str | None = None
    failed: tuple = ()
    scratch: str | None = None
    scratch_line: str = ""

    @property
    def line(self) -> str:
        """The act's line, the last the verb prints."""
        return acts.act_line(f"claimed {self.step} of {self.name} as {self.role}",
                             self.act)


def open_build_id(round_state: states.State, stage: str) -> str | None:
    """The build id of the stage's open build, from its commission, or None."""
    build = builds.current(round_state, stage)
    if build is None or build.ended is not None:
        return None
    commissioned = next((one for one in round_state.history if one.get("n") == build.n),
                        None)
    value = None if commissioned is None else commissioned.get("build")
    return value if isinstance(value, str) else None


def _open_build(name: str, stage: str):
    """The gate that refuses a claim of a stage with no open build."""
    def open_build(view):
        if open_build_id(view.state, stage) is not None:
            return None
        return Unmet(f"{stage} of {name} has no open build to claim",
                     f"moxi rounds next {name}: commission it first, or claim the stage "
                     "whose build you work on")
    return open_build


def claim(name: str, stage: str, *, by: str, role: str | None = None,
          caller_: acts.Caller | None = None, act: str | None = None,
          launch: object = _READ_LAUNCH, settings=None,
          wait_s: float = write.WAIT_S, at: str | None = None,
          no_session: bool = False, cloud: str | None = None) -> Claimed:
    """Record that the agent running this command works on the open build of `stage`
    in the round `name`, as `role` (`builder` when None). `by` is the event's actor;
    `caller_` stands in for the session turns finds (`acts.caller`), `act` for a new
    act id, and `launch` for the launcher request id (`acts.launch_id`). Raises
    `BadArgument` for a role with no name, `Refused` for a stage with no open build or
    a role the flow gives no step from `build` on, and what `folders.home` raises for a
    round that can't be found.

    With `no_session` it records the claim for a builder elsewhere: in the role of the
    flow's `build` step (refused for another `role`), with no session, no `launch`,
    `caller_` and `launch` unread and no settler started; with `cloud` too, the session's
    link, it names that link and carries `launch` as it is read with a session."""
    if no_session:
        launch_val = None
        if cloud is not None:
            launch_val = acts.launch_id() if launch is _READ_LAUNCH else (
                launch.strip() if isinstance(launch, str) and launch.strip() else None)
        return _claim_for_elsewhere(name, stage, by=by, role=role, act=act,
                                    settings=settings, wait_s=wait_s, at=at,
                                    launch=launch_val, cloud=cloud)
    role = BUILDER if role is None else role
    if not isinstance(role, str) or not role.strip():
        raise BadArgument("--role names no role", "give one: --role builder")
    project, slug = folders.split(name)
    settings = own.load() if settings is None else settings
    home = folders.home(project, settings)
    name = f"{home.project}/{slug}"
    again = f"moxi rounds claim {name} {stage}"
    open_build = _open_build(name, stage)

    def given_role(view):
        known = roles(view.state.steps)
        if role in known:
            return None
        listed = ", ".join(known) or "none"
        return Unmet(f"{name}'s flow gives no step from build on to {role!r}; its roles "
                     f"are {listed}", f"{again} --role ROLE, ROLE one of {listed}")

    caller_ = acts.caller() if caller_ is None else caller_
    act = acts.new_act() if act is None else act
    launch_val = acts.launch_id() if launch is _READ_LAUNCH else (
        launch.strip() if isinstance(launch, str) and launch.strip() else None)

    def event(view, _result):
        fields = {
            "stage": stage, "build": open_build_id(view.state, stage), "role": role,
            "harness": caller_.harness, "session": caller_.session, "act": act,
            "sole": caller_.sole}
        if launch_val is not None:
            fields["launch"] = launch_val
        return write.Entry("build.claimed", fields)

    written = write.record(
        write.Where(home.project, home.rounds_dir, slug), by=by,
        gates=[open_build, given_role],
        event=event, wait_s=wait_s, at=at)
    one = written.events[-1]
    acts.start_settler(name=name, stage=stage, build=one["build"], act=act, verb="claim",
                       caller_=caller_)
    return Claimed(name=name, stage=stage, build=one["build"], role=role,
                   caller=caller_, act=act, event=one, launch=launch_val,
                   failed=written.failed)


def _claim_for_elsewhere(name: str, stage: str, *, by: str, role: str | None,
                         act: str | None, settings, wait_s: float,
                         at: str | None, launch: str | None = None,
                         cloud: str | None = None) -> Claimed:
    """`claim` with `no_session`: the build step's role, no session, no settler."""
    if role is not None and (not isinstance(role, str) or not role.strip()):
        raise BadArgument("--role names no role", "give the build step's role, or leave "
                          "--role out")
    project, slug = folders.split(name)
    settings = own.load() if settings is None else settings
    home = folders.home(project, settings)
    name = f"{home.project}/{slug}"
    resolved: dict[str, str] = {}
    open_build = _open_build(name, stage)

    def build_role(view):
        builder = usual_time.builder_role(view.state.steps)
        if role is None or role == builder:
            resolved["role"] = builder
            return None
        return Unmet(f"a claim with no session is the builder's, and {name}'s flow gives "
                     f"its build step to {builder!r}, not {role!r}",
                     f"moxi rounds claim {name} {stage} --no-session --role {builder}")

    act = acts.new_act() if act is None else act

    def event(view, _result):
        fields = {
            "stage": stage, "build": open_build_id(view.state, stage),
            "role": resolved["role"], "harness": None, "session": None, "act": act,
            "sole": False}
        if launch is not None:
            fields["launch"] = launch
        if cloud is not None:
            fields["cloud"] = cloud
        return write.Entry("build.claimed", fields)

    written = write.record(
        write.Where(home.project, home.rounds_dir, slug), by=by,
        gates=[open_build, build_role], event=event, wait_s=wait_s, at=at)
    one = written.events[-1]
    return Claimed(name=name, stage=stage, build=one["build"], role=one["role"],
                   caller=acts.NO_SESSION, act=act, event=one, launch=launch,
                   failed=written.failed, no_session=True)


def claim_step(name: str, step: str, *, by: str, role: str | None = None,
               caller_: acts.Caller | None = None, act: str | None = None,
               launch: object = _READ_LAUNCH, settings=None,
               wait_s: float = write.WAIT_S, at: str | None = None) -> StepClaimed:
    """Record that the agent running this command works on the round's own step `step`
    of the round `name`, as `role` (the step's role in the flow when None).

    Records `step.claimed` with `{step, role, harness, session, act, sole}` plus
    `launch` when the launcher's request-id stamp is set, and starts the act's settler.
    A later claim for the same step replaces the active claim while keeping every claim
    in the round's log.
    """
    if not isinstance(name, str) or "/" not in name:
        raise BadArgument(f"{name!r} is not a round",
                          "name the round, as <project>/<slug>")
    if not isinstance(step, str) or not step.strip():
        raise BadArgument("--step names no step", "name a round's own step")
    if role is not None and (not isinstance(role, str) or not role.strip()):
        raise BadArgument("--role names no role", "give a role, or leave --role out")
    project, slug = folders.split(name)
    settings = own.load() if settings is None else settings
    home = folders.home(project, settings)
    name = f"{home.project}/{slug}"
    show = f"moxi rounds show {name}"
    resolved: dict[str, str] = {}

    def gates(view):
        unmet = []
        closed = ending.takes_new_work(name, "a claim")(view)
        if closed is not None:
            unmet.append(closed)
        ordered = dict(steps.order(view.state.steps))
        round_steps = [one for one in ordered if flows.STEPS.get(one) == flows.ROUND]
        if step not in ordered:
            listed = ", ".join(round_steps) or "none"
            unmet.append(Unmet(
                f"{step!r} is not a step of {name}'s flow {view.state.flow}; its round "
                f"steps are {listed}", show))
        elif flows.STEPS.get(step) != flows.ROUND:
            unmet.append(Unmet(
                f"{step} is a stage's step; claim the stage's open build instead",
                f"moxi rounds claim {name} B<n>"
                + (f" --role {role}" if role else "")))
        else:
            expected = step_workers.role_of(view.state.steps, step)
            chosen = expected if role is None else role
            if chosen is None:
                unmet.append(Unmet(
                    f"{step} of {name}'s flow names no role",
                    f"moxi rounds claim {name} --step {step} --role ROLE"))
            elif expected is not None and chosen != expected:
                unmet.append(Unmet(
                    f"{name}'s flow gives {step} to {expected!r}, not {chosen!r}",
                    f"moxi rounds claim {name} --step {step} --role {expected}"))
            else:
                resolved["role"] = chosen
        return unmet or None

    caller_ = acts.caller() if caller_ is None else caller_
    act = acts.new_act() if act is None else act
    launch_val = acts.launch_id() if launch is _READ_LAUNCH else (
        launch.strip() if isinstance(launch, str) and launch.strip() else None)

    def event(view, _result):
        fields = {
            "step": step, "role": resolved["role"],
            "harness": caller_.harness, "session": caller_.session,
            "act": act, "sole": caller_.sole}
        if launch_val is not None:
            fields["launch"] = launch_val
        return write.Entry("step.claimed", fields)

    try:
        written = write.record(
            write.Where(home.project, home.rounds_dir, slug), by=by,
            gates=[gates], event=event, wait_s=wait_s, at=at)
    except NoLog:
        raise NoRound(name) from None
    one = written.events[-1]
    made = step_scratch.make_for_claim(name, home.project, slug, step,
                                       round_dir=home.round_dir(slug))
    acts.start_settler(name=name, stage=None, build=None, step=step, act=act,
                       verb="claim", caller_=caller_)
    return StepClaimed(name=name, step=step, role=resolved["role"], caller=caller_,
                       act=act, event=one, launch=launch_val, failed=written.failed,
                       scratch=made.scratch, scratch_line=made.line)


def started_in(caller_: acts.Caller, act: str) -> dict | None:
    """What a commission records of the session that ran it, `{harness, session, act,
    sole}`, or None when the act found no session."""
    if not caller_.has_session:
        return None
    return {"harness": caller_.harness, "session": caller_.session, "act": act,
            "sole": caller_.sole}


__all__ = ["BUILDER", "roles", "Claimed", "StepClaimed", "open_build_id", "claim",
           "claim_step", "started_in"]
