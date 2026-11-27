"""`claim`: a worker records itself as working on a build, in a role.

`claim(name, stage, role=...)` names the stage's open build; a stage with none is
refused with the fix. It writes `build.claimed` under the round's lock with the build's
id, the role, the session turns found above the command and the agents gate's answer
(`acts`), and a new act id, which the verb prints last (`act_line`), then starts the
act's settler, which settles which agent of the session ran it. A claim never refuses
for want of a session: where none is found the claim is recorded with none, and the
build shows no session for it.

**The roles** a claim takes are the ones the round's flow gives one of a stage's steps
from `build` on (`roles`), read the way the board reads who owes a step: rounds' own
`BY` for a step a flow entry may leave unnamed (`check`), else the entry's `by`. In the
shipped flows that is `builder` (build, check, finish) and `checker` (verify-build); a
flow of the user's own adds the `by` of each step of its own. `builder` is the default.
Any other role is refused, naming the ones the flow gives.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from . import acts, builds, flows, folders, write
from . import settings as own
from . import state as states
from .errors import BadArgument, Unmet

#: The role a claim takes when it names none.
BUILDER = "builder"

#: The steps of a stage that come before `build`: no claim is for them.
_BEFORE_BUILD = ("commission", "docket")
#: Who does a stage's step that a flow entry may leave unnamed, as the board reads it.
_UNNAMED = {"check": BUILDER}


def roles(entries: Sequence[Mapping]) -> tuple[str, ...]:
    """The roles a flow whose step entries are `entries` gives one of a stage's steps
    from `build` on, in the flow's order, each once."""
    found: list[str] = []
    names = flows.names(entries)

    def add(role) -> None:
        if isinstance(role, str) and role and role not in found:
            found.append(role)

    for entry in entries:
        step = str(entry.get("step"))
        if step in _BEFORE_BUILD or flows.STEPS.get(step) == flows.ROUND:
            continue
        add(entry.get("by"))
        if step == "build" and "check" not in names:
            add(_UNNAMED["check"])
    return tuple(found)


@dataclass(frozen=True)
class Claimed:
    """A claim as recorded: the round's `name`, the `stage`, the build's id (`build`),
    the `role`, the `caller` the act found, the `act` id and the `event` written."""

    name: str
    stage: str
    build: str
    role: str
    caller: acts.Caller
    act: str
    event: dict
    failed: tuple = ()

    @property
    def line(self) -> str:
        """The act's line, the last the verb prints."""
        return acts.act_line(f"claimed {self.stage} of {self.name} as {self.role}",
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


def claim(name: str, stage: str, *, by: str, role: str | None = None,
          caller_: acts.Caller | None = None, act: str | None = None, settings=None,
          wait_s: float = write.WAIT_S, at: str | None = None) -> Claimed:
    """Record that the agent running this command works on the open build of `stage`
    in the round `name`, as `role` (`builder` when None). `by` is the event's actor;
    `caller_` stands in for the session turns finds (`acts.caller`), and `act` for a
    new act id. Raises `BadArgument` for a role with no name, `Refused` for a stage
    with no open build or a role the flow gives no step from `build` on, and what
    `folders.home` raises for a round that can't be found."""
    role = BUILDER if role is None else role
    if not isinstance(role, str) or not role.strip():
        raise BadArgument("--role names no role", "give one: --role builder")
    project, slug = folders.split(name)
    settings = own.load() if settings is None else settings
    home = folders.home(project, settings)
    name = f"{home.project}/{slug}"
    again = f"moxi rounds claim {name} {stage}"

    def open_build(view):
        if open_build_id(view.state, stage) is not None:
            return None
        return Unmet(f"{stage} of {name} has no open build to claim",
                     f"moxi rounds next {name}: commission it first, or claim the stage "
                     "whose build you work on")

    def given_role(view):
        known = roles(view.state.steps)
        if role in known:
            return None
        listed = ", ".join(known) or "none"
        return Unmet(f"{name}'s flow gives no step from build on to {role!r}; its roles "
                     f"are {listed}", f"{again} --role ROLE, ROLE one of {listed}")

    caller_ = acts.caller() if caller_ is None else caller_
    act = acts.new_act() if act is None else act

    def event(view, _result):
        return write.Entry("build.claimed", {
            "stage": stage, "build": open_build_id(view.state, stage), "role": role,
            "harness": caller_.harness, "session": caller_.session, "act": act,
            "sole": caller_.sole})

    written = write.record(
        write.Where(home.project, home.rounds_dir, slug), by=by,
        gates=[open_build, given_role],
        event=event, wait_s=wait_s, at=at)
    one = written.events[-1]
    acts.start_settler(name=name, stage=stage, build=one["build"], act=act, verb="claim",
                       caller_=caller_)
    return Claimed(name=name, stage=stage, build=one["build"], role=role,
                   caller=caller_, act=act, event=one, failed=written.failed)


def started_in(caller_: acts.Caller, act: str) -> dict | None:
    """What a commission records of the session that ran it, `{harness, session, act,
    sole}`, or None when the act found no session."""
    if not caller_.has_session:
        return None
    return {"harness": caller_.harness, "session": caller_.session, "act": act,
            "sole": caller_.sole}


__all__ = ["BUILDER", "roles", "Claimed", "open_build_id", "claim", "started_in"]
