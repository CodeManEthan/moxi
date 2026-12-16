"""A round's own step's scratch folder: made at the first ask, named by its claim.

One folder per step of a round, at the place `places.step_scratch_place` builds beside
the builds' scratch folders, with a `.rounds-step` marker naming the round, the step,
this machine's host and the time it was written. Every run of the step uses the same
folder.

`make` reads the round and sorts the cases: `open` (the folder is there with this
step's marker, made now or before), `stage step`, `no such step`, `round ended`,
`foreign` (something is at the place without this step's marker) or `unmade` (the
folder or marker could not be written). The folder is made by writing its marker in a
temporary folder beside the place and renaming that folder to the place, so two makers
at once both read `open` and a stop part-way leaves only the temporary folder. The
temporary folder's name carries the step, this process's pid and a random part, so no
other maker takes it. A rename that fails while nothing is at the place is retried
once, then read as `unmade`, never as `foreign`. This writes no log and no index.
"""

from __future__ import annotations

import os
import secrets
from dataclasses import dataclass
from pathlib import Path

from moxi import owned

from . import flows, places, showing, steps
from . import settings as own
from . import state as states
from .errors import BadArgument

#: The folder is there with this step's marker.
OPEN = "open"
#: The step is a stage's step.
STAGE_STEP = "stage step"
#: The round's flow has no such step.
NO_SUCH_STEP = "no such step"
#: The round has ended.
ROUND_ENDED = "round ended"
#: Something is at the place without this step's marker.
FOREIGN = "foreign"
#: The folder or marker could not be written.
UNMADE = "unmade"


@dataclass(frozen=True)
class Made:
    """What making a step's scratch folder gave: the round's `name`, the `step`, the
    `state`, `why` in words, the round's folder (`round_dir`) and the scratch folder
    (`scratch`, set only when `state` is `open`)."""

    name: str
    step: str
    state: str
    why: str | None
    round_dir: str
    scratch: str | None

    def data(self) -> dict:
        return {"round": self.name, "step": self.step, "state": self.state,
                "why": self.why, "round_dir": self.round_dir,
                "scratch": self.scratch}

    @property
    def line(self) -> str:
        """The claim's line for it, printed before the act line."""
        if self.state == OPEN and self.scratch is not None:
            return f"scratch folder for {self.step}: {self.scratch}"
        return f"no scratch folder for {self.step}: {self.why}"


def make(name: str, step: str, *, settings=None, env=None) -> dict:
    """Make the scratch folder of the round's own step `step` of the round `name` where
    it is missing, and give `{"round", "step", "state", "why", "round_dir", "scratch"}`.

    Raises what `showing.show` raises for a round that can't be read. Writes no log.
    """
    if not isinstance(name, str) or not name.strip():
        raise BadArgument("nothing says which round to read",
                          "name a round as <project>/<slug>")
    if not isinstance(step, str) or not step.strip():
        raise BadArgument("nothing says which step to make a scratch folder for",
                          "name a round's own step")
    settings = own.load() if settings is None else settings
    found = showing.show(name, settings=settings, refresh=False)
    if found.unreadable is not None:
        raise found.unreadable
    return _from_shown(found, step, env=env).data()


def make_for_claim(name: str, project: str, slug: str, step: str, *,
                   round_dir: Path, env=None) -> Made:
    """Make the scratch folder of `step` for a claim that has already read the round:
    it takes the `project`, `slug` and `round_dir` the claim holds, and reads no round
    again. A folder that can't be had is `foreign` or `unmade`, never a refusal."""
    try:
        return ensure(name, project, slug, step, round_dir=str(round_dir), env=env)
    except OSError as exc:
        return Made(name, step, UNMADE, f"the folder could not be made: {exc}",
                    str(round_dir), None)


def _from_shown(found: showing.Shown, step: str, *, env=None) -> Made:
    name, state = found.name, found.state
    round_dir = str(found.round_dir)
    if state is None:
        return Made(name, step, NO_SUCH_STEP, f"{name} can't be read", round_dir, None)
    ordered = dict(steps.order(state.steps))
    if step not in ordered:
        listed = ", ".join(ordered) or "none"
        return Made(name, step, NO_SUCH_STEP,
                    f"{step!r} is not a step of {name}'s flow {state.flow} "
                    f"({listed})", round_dir, None)
    if flows.STEPS.get(step) != flows.ROUND:
        return Made(name, step, STAGE_STEP,
                    f"{step} is a stage's step, and a stage's build has its own "
                    f"scratch folder", round_dir, None)
    if state.ended is not None or state.status != states.OPEN:
        return Made(name, step, ROUND_ENDED, f"{name} has ended", round_dir, None)
    return ensure(name, found.project, found.slug, step, round_dir=round_dir, env=env)


def ensure(name: str, project: str, slug: str, step: str, *, round_dir: str,
           env=None) -> Made:
    """Make the folder at the step's place where it is missing, for the round `name`
    (`<project>/<slug>`) and its step `step`: `open`, `foreign` or `unmade`."""
    place = places.step_scratch_place(project, slug, step, env)
    found = _at_place(place, name, step)
    if found is not None:
        return Made(name, step, found[0], found[1], round_dir,
                    str(place) if found[0] == OPEN else None)
    why = _make_at(place, name, step)
    if why is None:
        return Made(name, step, OPEN, None, round_dir, str(place))
    found = _at_place(place, name, step)
    if found is not None and found[0] == OPEN:
        return Made(name, step, OPEN, None, round_dir, str(place))
    if not os.path.lexists(place):
        return Made(name, step, UNMADE, why, round_dir, None)
    state, reason = found if found is not None else (
        FOREIGN, f"something is at {place} without this step's marker")
    return Made(name, step, state, reason, round_dir, None)


def _at_place(place: Path, name: str, step: str) -> tuple[str, str | None] | None:
    """What is at `place` for this step: (`open`, None) when its marker names this round
    and step, (`foreign`, why) when something else is there, or None when nothing is."""
    if not os.path.lexists(place):
        return None
    if place.is_symlink() or not place.is_dir():
        return FOREIGN, f"{place} is not a folder rounds made for this step"
    marker = places.read_step_marker(place / places.STEP_MARKER)
    if marker is None:
        return FOREIGN, f"{place} holds no marker of this step, so rounds can't tell " \
                        f"it made it"
    if not marker.names(round=name, step=step):
        return FOREIGN, f"its marker names {marker.round} {marker.step}, not this step"
    return OPEN, None


def _temporary(place: Path, step: str) -> Path:
    """A temporary folder beside `place` that no other maker takes: the step, this
    process's pid and a random part."""
    return place.parent / f"{place.name}.tmp-{step}-{os.getpid()}-{secrets.token_hex(4)}"


def _make_at(place: Path, name: str, step: str) -> str | None:
    """Make the folder at `place` with its marker: None when it is there, else why it
    could not be made. A failed rename with nothing at the place is retried once."""
    why: str | None = None
    for _attempt in range(2):
        temp = _temporary(place, step)
        try:
            place.parent.mkdir(parents=True, exist_ok=True)
            os.mkdir(temp)
            places.write_step_marker(
                temp / places.STEP_MARKER, places.step_marker(round=name, step=step))
        except OSError as exc:
            owned.delete(temp)
            return f"the folder at {place} could not be made: {exc}"
        if os.path.lexists(place):
            owned.delete(temp)
            return f"something is at {place} without this step's marker"
        try:
            os.rename(temp, place)
            return None
        except OSError as exc:
            why = f"the folder at {place} could not be made: {exc}"
            owned.delete(temp)
            if os.path.lexists(place):
                return why
    return why


__all__ = ["FOREIGN", "NO_SUCH_STEP", "OPEN", "ROUND_ENDED", "STAGE_STEP", "UNMADE",
           "Made", "ensure", "make", "make_for_claim"]
