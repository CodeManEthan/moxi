"""Which places a build's whole check may run, in the order its project names them
(`check_places`): what fits the build, and each place passed over with its reason. It
reads the settings and the machines record, runs nothing and writes nothing.

A place is `settings.PLACE_HERE`, this machine; `settings.PLACE_CLOUD`, a cloud session;
or the name of a lane the project has a table for. `fitting` gives the places of one check:

- A lane fits a build whose pick holds no more packages than its `packages_max` (0 is no
  limit) and none of its `not_packages`. This machine has no limits. A build with no pick,
  or one that could not be read, fits every place.
- The cloud's limits are the same two keys of `cloud_check` (`cloud_check.why_here`). A
  pick of no package fits every place but the cloud, whose result could not be green;
  where the list names no machine, such a build runs here.
- A lane whose machine can't be used (`settings.lane_absent`) fits nothing.
- A full check picks nothing, so it goes to this machine and to the lanes that set neither
  limit, never to the cloud; where that leaves none of the list, it runs here, in the list
  or not.

Where a scoped check fits no place, `none_fits` gives its refusal, naming each place and
what kept it out.

`Choice` is one check's way through its places: what each has said so far, which of them
the check would start at now, and what it passed over. Its `takes` is of machines alone:
the cloud has a line of its own. A lane keeps this machine, where the
project names it later, back until the lane has had its say, once in a command.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from . import settings as own
from .errors import Unmet

#: The name of the setting, and of a lane's and the cloud's two limits.
CHECK_PLACES = "check_places"
PACKAGES_MAX = "packages_max"
NOT_PACKAGES = "not_packages"


@dataclass(frozen=True)
class PassedOver:
    """A `place` a check did not go to, and `why`, in words."""

    place: str
    why: str

    def field(self) -> dict:
        """What a run's record keeps of it, in its `passed_over`."""
        return {"place": self.place, "why": self.why}


@dataclass(frozen=True)
class Fitting:
    """The places that fit one check, in the project's order (`places`); those that don't
    (`passed_over`); and what the check says of its pick (`note`), None for nothing."""

    places: tuple[str, ...]
    passed_over: tuple[PassedOver, ...] = ()
    note: str | None = None

    @property
    def lanes(self) -> tuple[str, ...]:
        """The lanes among the places, in order."""
        return tuple(one for one in self.places
                     if one not in (own.PLACE_HERE, own.PLACE_CLOUD))

    def lines(self) -> list[str]:
        """What a check says before it asks any place: the order, then each place passed
        over with its reason, then the note on its pick."""
        found = ["the places this check may run on, in order: "
                 + (", ".join(named(one) for one in self.places) or "none")]
        found += [f"passed over {named(one.place)}: {one.why}" for one in self.passed_over]
        return found + ([self.note] if self.note is not None else [])


def named(place: str) -> str:
    """A place in words: `this machine`, `the cloud`, or `lane <name>`."""
    return {own.PLACE_HERE: "this machine",
            own.PLACE_CLOUD: "the cloud"}.get(place, f"lane {place}")


def order(settings, repo: str) -> tuple[str, ...] | None:
    """The project's `check_places`, or None where it sets none."""
    found = own.build_setting(settings, repo, CHECK_PLACES)
    return None if found is None else tuple(found)


def any_order(settings) -> bool:
    """Whether any project sets `check_places`."""
    return any(table.get(CHECK_PLACES) is not None
               for table in settings["projects"].values())


def why_not_lane(packages: Sequence[str] | None, table: Mapping) -> str | None:
    """Why a build whose pick holds `packages` doesn't go to the lane whose project table
    is `table`, by its limits; None when it may. No pick (None) goes to any lane."""
    if packages is None:
        return None
    off = [one for one in packages if one in table.get(NOT_PACKAGES, ())]
    if off:
        return (f"this build's pick holds {', '.join(off)}, which the lane's "
                f"{NOT_PACKAGES} names")
    most = table.get(PACKAGES_MAX, 0)
    if most and len(packages) > most:
        return (f"this build's pick holds {len(packages)} packages, more than the lane's "
                f"{PACKAGES_MAX}, {most}")
    return None


def _limited(table: Mapping) -> list[str]:
    """The limits a lane's table, or `cloud_check`, sets, by name."""
    return [key for key in (PACKAGES_MAX, NOT_PACKAGES) if table.get(key)]


def fitting(settings, repo: str, packages: Sequence[str] | None, *, full: bool = False,
            pick_failed: str | None = None) -> Fitting:
    """The places of a check of the project `repo`, which sets `check_places`: a build
    whose pick holds `packages`, None with no pick, `pick_failed` saying why when one was
    made and could not be read; with `full`, the project's full check."""
    from . import cloud_check

    listed = order(settings, repo) or ()
    tables = {**own.project_lanes(settings, repo),
              own.PLACE_CLOUD: own.cloud_check(settings, repo)}
    fits: list[str] = []
    passed_over: list[PassedOver] = []
    for place in listed:
        why = None
        table = tables.get(place, {})
        if place == own.PLACE_CLOUD:
            if full:
                why = "a full check runs on a machine"
            elif packages is not None:
                why = cloud_check.why_here(packages, table)
        elif place != own.PLACE_HERE:
            absent = own.lane_absent(settings, place)
            if absent is not None:
                why = "; ".join(one for one in absent if one)
            elif full and _limited(table):
                why = (f"a full check picks no packages, and the lane sets "
                       f"{' and '.join(_limited(table))}")
            elif not full:
                why = why_not_lane(packages, table)
        if why is None:
            fits.append(place)
        else:
            passed_over.append(PassedOver(place, why))
    if full:
        return Fitting(tuple(fits) or (own.PLACE_HERE,), tuple(passed_over))
    if packages is not None and not packages and listed == (own.PLACE_CLOUD,):
        return Fitting((own.PLACE_HERE,), tuple(passed_over))
    note = None
    if packages is None:
        limited = [one for one in listed if _limited(tables.get(one, {}))]
        if pick_failed is not None:
            note = (f"the pick could not be read ({pick_failed}), so every place fits "
                    "this check")
        elif limited:
            note = ("this check has no pick, so the package limits of "
                    f"{', '.join(named(one) for one in limited)} turn it away from none")
    return Fitting(tuple(fits), tuple(passed_over), note)


class Choice:
    """The places of one check (`fitting`), and what each has said to it so far. This
    machine is among the places it would start at once every lane named ahead of it has had
    its say: any answer but a place, a failure to reach it, a turn that is another check's,
    or no answer by the time it had (`asked`). That is once in a command: a lane asked
    again later holds this machine back no more. A lane that is not ready is `drop`ped for
    the rest of the command."""

    def __init__(self, found: Fitting) -> None:
        self.fitting = found
        self.places = found.places
        self._why: dict[str, str] = {}
        self._had_say: set[str] = set()
        self._dropped: set[str] = set()
        self._answer_by: dict[str, float] = {}

    @property
    def here(self) -> bool:
        """Whether this machine is one of the places."""
        return own.PLACE_HERE in self.places

    def asked(self, lane: str, answer_by_s: float) -> None:
        """`lane` was asked, and has until `answer_by_s` on the caller's clock; only the
        first call for a lane counts."""
        self._answer_by.setdefault(lane, answer_by_s)

    def said(self, place: str, why: str) -> None:
        """`place` can't start the check now, and `why`: its say, with its newest reason."""
        self._had_say.add(place)
        self._why[place] = why

    def lost(self, place: str, why: str) -> None:
        """`place` offered a place the check could not take, and `why`: not its say."""
        self._why[place] = why

    def drop(self, lane: str, why: str) -> None:
        """`lane` is out for the rest of the command, and `why`."""
        self._dropped.add(lane)
        self._why[lane] = why

    def takes(self, now_s: float) -> tuple[str, ...]:
        """The machines the check would start at now, in the project's order."""
        found: list[str] = []
        held_back = False
        for place in self.places:
            if place == own.PLACE_CLOUD:
                continue
            if place == own.PLACE_HERE:
                if not held_back:
                    found.append(place)
            elif place not in self._dropped:
                found.append(place)
                if place not in self._had_say:
                    held_back |= now_s < self._answer_by.get(place, float("inf"))
        return tuple(found)

    def is_here_before(self, lane: str) -> bool:
        """Whether the project names this machine ahead of `lane`."""
        return self.here and (self.places.index(own.PLACE_HERE)
                              < self.places.index(lane))

    def passed_over(self, chosen: str | None = None) -> tuple[PassedOver, ...]:
        """Each place that did not fit, then each that gave a reason not to start the
        check, but the one `chosen`."""
        return (*self.fitting.passed_over,
                *(PassedOver(one, self._why[one]) for one in self.places
                  if one in self._why and one != chosen))

    def words(self) -> str:
        """Each place passed over with its reason, in one line."""
        return "; ".join(f"{named(one.place)}: {one.why}" for one in self.passed_over())


def none_fits(found: Fitting, *, repo: str, again: str) -> Unmet:
    """The refusal of a check that fits no place of its project's list, run again with
    `again`."""
    each = "; ".join(f"{named(one.place)}: {one.why}" for one in found.passed_over)
    return Unmet(
        f"no place in {repo}'s {CHECK_PLACES} fits this build: {each}",
        f'change those limits, or add "{own.PLACE_HERE}" to {CHECK_PLACES} in '
        f"[projects.{repo}]; or name the place yourself: {again} --local, or --lane NAME")


__all__ = [
    # keep-sorted start
    "CHECK_PLACES",
    "Choice",
    "Fitting",
    "NOT_PACKAGES",
    "PACKAGES_MAX",
    "PassedOver",
    "any_order",
    "fitting",
    "named",
    "none_fits",
    "order",
    "why_not_lane",
    # keep-sorted end
]
