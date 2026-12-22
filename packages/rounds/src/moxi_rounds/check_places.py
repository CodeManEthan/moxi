"""Which machines a build's whole check may run on, in the order its project names them
(`check_places`): what fits the build, and each place passed over with its reason. It
reads the settings and the machines record, runs nothing and writes nothing.

A place is `settings.PLACE_HERE`, this machine, or the name of a lane the project has a
table for. `fitting` gives the places of one check:

- A lane fits a build whose pick holds no more packages than its `packages_max` (0 is no
  limit) and none of its `not_packages`. This machine has no limits. A pick of no package
  fits every place, and so does a build with no pick, or one that could not be read.
- A lane whose machine can't be used (`settings.lane_absent`) fits nothing.
- A full check picks nothing, so it goes to this machine and to the lanes that set neither
  limit; where that leaves none of the list, it runs here, in the list or not.

Where a scoped check fits no place, `none_fits` gives its refusal, naming each place and
what kept it out.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from . import settings as own
from .errors import Unmet

#: The name of the setting, and of a lane's two limits.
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
        return tuple(one for one in self.places if one != own.PLACE_HERE)

    def lines(self) -> list[str]:
        """What a check says before it asks any place: the order, then each place passed
        over with its reason, then the note on its pick."""
        found = ["the places this check may run on, in order: "
                 + (", ".join(named(one) for one in self.places) or "none")]
        found += [f"passed over {named(one.place)}: {one.why}" for one in self.passed_over]
        return found + ([self.note] if self.note is not None else [])


def named(place: str) -> str:
    """A place in words: `this machine`, or `lane <name>`."""
    return "this machine" if place == own.PLACE_HERE else f"lane {place}"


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
    """The limits a lane's table sets, by name."""
    return [key for key in (PACKAGES_MAX, NOT_PACKAGES) if table.get(key)]


def fitting(settings, repo: str, packages: Sequence[str] | None, *, full: bool = False,
            pick_failed: str | None = None) -> Fitting:
    """The places of a check of the project `repo`, which sets `check_places`: a build
    whose pick holds `packages`, None with no pick, `pick_failed` saying why when one was
    made and could not be read; with `full`, the project's full check."""
    listed = order(settings, repo) or ()
    lanes = own.project_lanes(settings, repo)
    fits: list[str] = []
    passed_over: list[PassedOver] = []
    for place in listed:
        why = None
        if place != own.PLACE_HERE:
            table = lanes.get(place, {})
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
    note = None
    if packages is None:
        limited = [one for one in listed if _limited(lanes.get(one, {}))]
        if pick_failed is not None:
            note = (f"the pick could not be read ({pick_failed}), so every place fits "
                    "this check")
        elif limited:
            note = ("this check has no pick, so the package limits of "
                    f"{', '.join(named(one) for one in limited)} turn it away from none")
    return Fitting(tuple(fits), tuple(passed_over), note)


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
