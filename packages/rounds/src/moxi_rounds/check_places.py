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

**A place that cut the check** (`cloud_check.cuts`, by the place, the cause, and whether
the check was the full one) is no place for it any more at that tip: it is used up
(`is_used_up`). A run ended by a signal, a lane lost mid-run and a session that gave no
result in time (`cloud_check.MAY_BE_CHANCE`) say nothing sure of the build, so a place with
one such cut is asked once more, after every other place, and is used up by the second.
`Choice.go_by` takes what the log holds. Where no place is left, `Choice.none_left` is what the command
ends with: worth running again where some place may take the check later; else refused
where the cloud needs a person; else `AllUsedUp`.

`places_left` says the same of a tip from the log and the settings, for whoever reads a
round: which places cut its check, and which fit it and are not used up. It runs no pick:
it goes by the newest one that a cut there has on record, and with none every place fits.
Such a tip may read as having a place left where the check, which runs its pick, finds
none.

**The newest cloud request** (`by_request`) comes before the places, where the cloud is
one of them. By its state (`cloud_send.standing`) the check does the first of these that
fits (`CloudStep.act`):

- `WAITS` with it: a session may be going, or the remote gives no answer and a send of
  this request is on record that wasn't refused, so a paid result may be there. With no
  such send an unread remote hides nothing, and the request reads as unsent.
- `RECORDS` what it ended with: its result, which its branch holds; or a cut, where the
  branch holds something that can't be used, or no result came in `cloud_check.wait_s`.
  The check ends with a result, and goes on after a cut.
- `ENDS`: the request has its result and a whole check on record still counts at the tip
  (`on_record`), which the command ends with, whichever run that is.
- `CLOUD_ONLY`: a person asked for a fresh session (`--again`) and it isn't sent yet, so
  no other place is weighed, whatever is on record and whatever the cloud's limits are.
- `WEIGHS` the cloud like any place, also after a request that ended with a cut. Only when it is chosen is a request sent, the unsent
  one where there is one, else a new one. Nothing is asked for or sent where a whole check
  on record still counts at the tip: the command then ends with that. A new one is made
  while the tip has fewer than `cloud_send.REQUESTS_MAX`; at that many the cloud is used
  up (`CloudStep.used_up`).
"""

from __future__ import annotations

import copy
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from . import settings as own
from . import state as states
from .errors import Refused, RoundsError, Unmet

#: The name of the setting, and of a lane's and the cloud's two limits.
CHECK_PLACES = "check_places"
PACKAGES_MAX = "packages_max"
NOT_PACKAGES = "not_packages"
#: What a check does by its newest cloud request.
CLOUD_ONLY = "cloud-only"
ENDS = "ends"
RECORDS = "records"
WAITS = "waits"
WEIGHS = "weighs"
#: The field of a request a person asked for by `--again`.
AGAIN = "again"
#: Why a place is out for the rest of a command (`Choice.drop`): for a cause that may pass,
#: for one a person must fix, or because it is used up at the tip.
MAY_PASS = "may-pass"
NEEDS_PERSON = "needs-person"
USED_UP = "used-up"
#: How many cuts with a cause of `cloud_check.MAY_BE_CHANCE` use a place up.
CHANCES = 2


@dataclass(frozen=True)
class PassedOver:
    """A `place` a check did not go to, and `why`, in words; `fix` is what a person does
    about one that can't be used until then, None for any other."""

    place: str
    why: str
    fix: str | None = None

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
        why = fix = None
        table = tables.get(place, {})
        if place == own.PLACE_CLOUD:
            if full:
                why = "a full check runs on a machine"
            elif packages is not None:
                why = cloud_check.why_here(packages, table)
        elif place != own.PLACE_HERE:
            absent = own.lane_absent(settings, place)
            if absent is not None:
                why, fix = "; ".join(one for one in absent if one), absent[1]
            elif full and _limited(table):
                why = (f"a full check picks no packages, and the lane sets "
                       f"{' and '.join(_limited(table))}")
            elif not full:
                why = why_not_lane(packages, table)
        if why is None:
            fits.append(place)
        else:
            passed_over.append(PassedOver(place, why, fix))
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


def cuts_at(state: states.State, stage: str, *, tip: str | None, full: bool = False
            ) -> dict[str, tuple[dict, ...]]:
    """The cuts of the stage's build at `tip` on record, oldest first, by the place each
    is of: those of its full check with `full`, else those of its other checks. A pair
    that ended because a part took no parts at the tip, or could bring nothing, is none
    (`cloud_split.counts_as_cut`): its whole check goes there as before."""
    from . import cloud_check, cloud_split

    found: dict[str, tuple[dict, ...]] = {}
    for cut in cloud_check.cuts(state, stage):
        if (tip is not None and cut.get("commit") == tip
                and (cut.get("full") is True) == full and cloud_split.counts_as_cut(cut)):
            place = cloud_check.cut_place(cut)
            found[place] = (*found.get(place, ()), cut)
    return found


def is_used_up(cuts: Sequence[Mapping]) -> bool:
    """Whether a place with these `cuts` of one check at one tip is used up: by any whose
    cause says something of the build, else by `CHANCES` of them."""
    from . import cloud_check

    return len(cuts) >= CHANCES or not all(
        cloud_check.cut_cause(one) in cloud_check.MAY_BE_CHANCE for one in cuts)


def causes(cuts: Sequence[Mapping]) -> str:
    """The cause of each of a place's `cuts`, in words: `lost, then killed`."""
    from . import cloud_check

    return ", then ".join(cloud_check.cut_cause(one) for one in cuts)


def cut_words(cuts: Sequence[Mapping]) -> str:
    """The cause of each of a place's `cuts`, and why the newest gave no result and where
    its output is."""
    newest = cuts[-1]
    where = newest.get("output") or newest.get("branch")
    return (f"{causes(cuts)} ({newest.get('why')}" + (f"; see {where}" if where else "")
            + ")")


@dataclass(frozen=True)
class PlacesLeft:
    """What a check has left of its project's places at the `tip` some of them cut it at:
    those `cuts` by place (`cuts_at`), the places that fit it (`fits`) and the project's
    whole list (`listed`), both in order. `full` says it is the full check, and `again` that
    a person's request for a fresh session (`--again`) is open there, which the check takes
    to the cloud whatever is used up."""

    tip: str
    cuts: Mapping[str, tuple[dict, ...]]
    fits: tuple[str, ...]
    listed: tuple[str, ...]
    full: bool = False
    again: bool = False

    @property
    def left(self) -> tuple[str, ...]:
        """The places the check may still go to, in order: those that fit and are not used
        up."""
        if self.again:
            return (own.PLACE_CLOUD,)
        return tuple(one for one in self.fits
                     if one not in self.cuts or not is_used_up(self.cuts[one]))

    @property
    def is_used_up(self) -> bool:
        """Whether every place that fits is used up, so a check there runs nothing."""
        return bool(self.fits) and not self.left

    @property
    def newest(self) -> dict:
        """The newest of the cuts."""
        return max((one for of_place in self.cuts.values() for one in of_place),
                   key=lambda one: one["n"])

    @property
    def said(self) -> tuple[str, ...]:
        """The places the words name: once all that fit are used up those, else each one
        that cut the check."""
        return self.fits if self.is_used_up else tuple(self.cuts)

    @property
    def causes(self) -> str:
        """Each place with its causes alone: `this machine: time; lane far: lost`."""
        return "; ".join(f"{named(one)}: {causes(self.cuts[one])}" for one in self.said)

    @property
    def why(self) -> str:
        """What happened, in a line: each place, its causes and where its output is."""
        each = "; ".join(f"{named(one)}: {cut_words(self.cuts[one])}" for one in self.said)
        return ("every place that fits the check is used up" if self.is_used_up
                else "the check gave no result") + f" at {self.tip[:12]}: {each}"

    def way_on(self, command: str) -> str:
        """How the bare check `command` goes on with the places left, or where none is, how
        a person runs it all the same."""
        if self.is_used_up:
            return ("to run it there all the same: "
                    + ", or ".join(_by_hand(command, self.listed, full=self.full)))
        if self.full:
            command += " --full"
        elif own.PLACE_CLOUD in self.listed:
            command += " --wait"
        places = ", ".join(named(one) for one in self.left)
        return f"{command} goes on" + (f" with {places}" if places else "")

    def data(self) -> dict:
        """It as a reader's data: each place that cut the check, with the causes and the
        newest cut's line in the log, why and output or branch; and the places left."""
        from . import cloud_check

        return {"commit": self.tip, "used_up": self.is_used_up, "left": list(self.left),
                "places": [{"place": place, "used_up": is_used_up(cuts),
                            "causes": [cloud_check.cut_cause(one) for one in cuts],
                            **{key: cuts[-1].get(key)
                               for key in ("n", "why", "output", "branch", "at")}}
                           for place, cuts in self.cuts.items()]}


def places_left(state: states.State, stage: str, *, name: str, settings,
                tip: str | None, full: bool = False) -> PlacesLeft | None:
    """What the check of the stage's build in the round `name` has left of its project's
    places at `tip`, with `full` its full check. None where the project names none, where no
    place cut the check there, and where a whole check on record still counts there
    (`on_record`). It reads the log and the settings, and runs no pick (the module's
    docstring)."""
    from . import builds, cloud_check

    build = builds.current(state, stage)
    listed = None if build is None else order(settings, build.repo)
    if listed is None:
        return None
    cuts = cuts_at(state, stage, tip=tip, full=full)
    if not cuts or on_record(state, stage, name=name, tip=tip, settings=settings) is not None:
        return None
    newest_first = sorted((one for of_place in cuts.values() for one in of_place),
                          key=lambda one: one["n"], reverse=True)
    pick = next((one["pick"] for one in newest_first if isinstance(one.get("pick"), list)),
                None)
    asked = None if full else cloud_check.open_request(state, stage)
    again = (asked is not None and asked.get("commit") == tip
             and asked.get(AGAIN) is True and own.PLACE_CLOUD in listed)
    return PlacesLeft(tip=tip, cuts=cuts, listed=listed, full=full, again=again,
                      fits=fitting(settings, build.repo, pick, full=full).places)


def _by_hand(command: str, listed: Sequence[str], *, full: bool) -> list[str]:
    """The ways to run the bare check `command`, whose project's places are `listed`,
    whatever is used up: at a place named by hand. A lane and `--again` are named only
    where the list has one or the cloud, since the command refuses them otherwise."""
    if full:
        command += " --full"
    ways = [f"{command} --here" if full else f"{command} --local"]
    if any(one not in (own.PLACE_HERE, own.PLACE_CLOUD) for one in listed):
        ways.append(f"{command} --lane NAME")
    if own.PLACE_CLOUD in listed and not full:
        ways.append(f"{command} --again and then {command} --wait")
    return ways


class AllUsedUp(RoundsError):
    """Every place that fits a check is used up at its tip, so running it again changes
    nothing: a person looks at what ended it, or names a place."""


class Choice:
    """The places of one check (`fitting`), and what each has said to it so far. This
    machine is among the places it would start at once every lane named ahead of it has had
    its say: any answer but a place, a failure to reach it, a turn that is another check's,
    or no answer by the time it had (`asked`), which `let_pass` makes its say. That is once
    in a command: a lane asked again later holds this machine back no more. A lane that is
    not ready is `drop`ped for the rest of the command. The places the log says are used up
    are out too, and one that cut the check once stands behind the others (`go_by`); such
    a cloud is asked once no other place is left, or each lane left was out of reach for
    its time (`cloud_waits`)."""

    def __init__(self, found: Fitting) -> None:
        self.fitting = found
        self.places = found.places
        self._why: dict[str, str] = {}
        self._had_say: set[str] = set()
        self._dropped: dict[str, str] = {}
        self._fix: dict[str, str] = {}
        self._used_up: dict[str, str] = {}
        self._cut_once: dict[str, str] = {}
        #: The places that cut this check once and are asked once more, after the others.
        self.once_cut: frozenset[str] = frozenset()
        self._answer_by: dict[str, float] = {}
        self._silent: dict[str, str] = {}
        self._reach_by: dict[str, float] = {}

    @property
    def here(self) -> bool:
        """Whether this machine is one of the places."""
        return own.PLACE_HERE in self.places

    @property
    def cloud(self) -> bool:
        """Whether the cloud is one of the places, and not out for the command."""
        return own.PLACE_CLOUD in self.places and own.PLACE_CLOUD not in self._dropped

    @property
    def lanes(self) -> tuple[str, ...]:
        """The lanes among the places that are not out for the command, in order."""
        return tuple(one for one in self.left
                     if one not in (own.PLACE_HERE, own.PLACE_CLOUD))

    @property
    def left(self) -> tuple[str, ...]:
        """The places that are neither used up nor out for the command, in order."""
        return tuple(one for one in self.places if one not in self._dropped)

    def go_by(self, cuts: Mapping[str, Sequence[Mapping]]) -> None:
        """Go by the `cuts` on record (`cuts_at`): the places they use up are out, and each
        other one that cut the check comes after those that did not."""
        fits = self.fitting.places
        self._used_up = {one: f"used up at this tip: {cut_words(cuts[one])}"
                         for one in fits if cuts.get(one) and is_used_up(cuts[one])}
        self._cut_once = {one: f"gave this check no result once: {cut_words(cuts[one])}"
                          for one in fits if cuts.get(one) and one not in self._used_up}
        self.once_cut = frozenset(self._cut_once)
        self.places = tuple(sorted((one for one in fits if one not in self._used_up),
                                   key=self.once_cut.__contains__))

    def before_cloud(self) -> Choice:
        """The same choice, and what it is told, with the places ahead of the cloud
        alone."""
        found = copy.copy(self)
        found.places = self.places[:self.places.index(own.PLACE_CLOUD)]
        return found

    def asked(self, lane: str, answer_by_s: float) -> None:
        """`lane` was asked, and has until `answer_by_s` on the caller's clock; only the
        first call for a lane counts, but after `asks_ended`."""
        self._answer_by.setdefault(lane, answer_by_s)

    def if_silent(self, lane: str, why: str) -> None:
        """`why` is what `lane` says where its time to answer (`asked`) runs out with no
        say (`let_pass`)."""
        self._silent[lane] = why

    def tried(self, lane: str, reach_by_s: float) -> None:
        """`lane`, which gave no answer since `reached`, is tried, and counts as out of
        reach from `reach_by_s`; only the first call since then counts."""
        self._reach_by.setdefault(lane, reach_by_s)

    def reached(self, lane: str) -> None:
        """`lane` gave an answer."""
        self._reach_by.pop(lane, None)

    def cloud_waits(self, now_s: float) -> bool:
        """Whether the cloud cut this check once and another place may still take it."""
        return own.PLACE_CLOUD in self.once_cut and any(
            self._reach_by.get(one, float("inf")) > now_s
            for one in self.left if one != own.PLACE_CLOUD)

    def asks_ended(self, now_s: float) -> None:
        """The check's asks ended at `now_s` with its wait in the line: a lane that had
        neither answered nor run out of its time by then has it anew from its next ask,
        and so has one still tried its time to be reached (`tried`)."""
        for lane, by_s in tuple(self._answer_by.items()):
            if lane not in self._had_say and by_s > now_s:
                # In place: `before_cloud` shares it.
                del self._answer_by[lane]
        for lane, by_s in tuple(self._reach_by.items()):
            if by_s > now_s:
                del self._reach_by[lane]

    def said(self, place: str, why: str) -> None:
        """`place` can't start the check now, and `why`: its say, with its newest reason."""
        self._had_say.add(place)
        self._why[place] = why

    def lost(self, place: str, why: str) -> None:
        """`place` offered a place the check could not take, and `why`: not its say."""
        self._why[place] = why

    def drop(self, place: str, why: str, *, cause: str = MAY_PASS,
             fix: str | None = None) -> None:
        """`place`, a lane or the cloud, is out for the rest of the command, and `why`:
        `MAY_PASS`, `NEEDS_PERSON`, whose `fix` a person makes, or `USED_UP`."""
        self._dropped[place] = cause
        self._why[place] = why
        if fix is not None:
            self._fix[place] = fix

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

    def let_pass(self, now_s: float) -> dict[str, str]:
        """Each lane named ahead of this machine whose time to answer (`asked`) ran out by
        `now_s` with no say, and so holds it back no more by `takes` at the same `now_s`,
        has its say first: the words `if_silent` gave it. Those lanes, each with its words,
        in order."""
        if not self.here:
            return {}
        noted: dict[str, str] = {}
        for place in self.places[:self.places.index(own.PLACE_HERE)]:
            why = self._silent.get(place)
            if (why is None or place in self._dropped or place in self._had_say
                    or now_s < self._answer_by.get(place, float("inf"))):
                continue
            self.said(place, why)
            noted[place] = why
        return noted

    def is_here_before(self, lane: str) -> bool:
        """Whether the project names this machine ahead of `lane`."""
        return self.here and (self.places.index(own.PLACE_HERE)
                              < self.places.index(lane))

    def passed_over(self, chosen: str | None = None) -> tuple[PassedOver, ...]:
        """Each place that did not fit, then each that is used up, gave a reason not to
        start the check or cut it once, but the one `chosen`."""
        why = {**self._cut_once, **self._why, **self._used_up}
        return (*self.fitting.passed_over,
                *(PassedOver(one, why[one]) for one in self.fitting.places
                  if one in why and one != chosen))

    def for_a_person(self) -> tuple[PassedOver, ...]:
        """The places that are out until a person fixes something, each with its `fix`."""
        return (*(one for one in self.fitting.passed_over if one.fix is not None),
                *(PassedOver(place, self._why[place], self._fix.get(place))
                  for place, cause in self._dropped.items() if cause == NEEDS_PERSON))

    def words(self) -> str:
        """Each place passed over with its reason, in one line."""
        return "; ".join(f"{named(one.place)}: {one.why}" for one in self.passed_over())

    def none_left(self, *, repo: str, command: str, again: str, full: bool = False
                  ) -> RoundsError:
        """What a check of the project `repo` with no place left ends with: worth running
        `again` where one of its places is out for a cause that may pass; else refused
        where one needs a person; else `AllUsedUp`, naming the setting that keeps such a
        build off each place, and the ways to run it, by the bare check `command`,
        whatever is used up. `full` says that it is the project's full check, which runs
        here where no lane takes it, whatever the list says."""
        from . import cloud_send

        reason = f"no place is left to start this check: {self.words()}"
        out = {one: self._dropped.get(one, MAY_PASS) for one in self.places}
        if MAY_PASS in out.values():
            return cloud_send.NoResult(reason, f"run the check again: {again}")
        for place, cause in out.items():
            if cause == NEEDS_PERSON:
                return Refused([Unmet(reason, self._fix.get(place, again))])
        limits = f"{PACKAGES_MAX} or {NOT_PACKAGES}"
        ruled_out = [
            f"{named(one)} by leaving it out of {CHECK_PLACES}" if one == own.PLACE_HERE
            else f"{named(one)} by cloud_check's {limits}" if one == own.PLACE_CLOUD
            else f"{named(one)} by {limits} in [projects.{repo}.lanes.{one}]"
            for one in self.fitting.places if not (full and one == own.PLACE_HERE)]
        listed = [*self.fitting.places, *(one.place for one in self.fitting.passed_over)]
        ways = _by_hand(command, listed, full=full)
        return AllUsedUp(
            f"every place that fits this check is used up at this tip: {self.words()}",
            "look at what ended it there. "
            + (f"The settings of [projects.{repo}] keep such a build off a place: "
               f"{', '.join(ruled_out)}. " if ruled_out else "")
            + f"To run it all the same, name the place: {', or '.join(ways)}")


@dataclass(frozen=True)
class CloudStep:
    """What a check does by its newest cloud request: the `act`, and the `request` it is
    about, for `WEIGHS` the one that is sent when the cloud is chosen, None where a new
    one is made. `run` is the whole check on record the command ends with, for `ENDS` now
    and for `WEIGHS` in place of asking or sending. `used_up` says that the cloud is no
    place for a new request at this tip."""

    act: str
    request: Mapping | None = None
    run: Mapping | None = None
    used_up: bool = False


def on_record(state: states.State, stage: str, *, name: str, tip: str,
              settings) -> dict | None:
    """The run of the whole check of the stage's build in the round `name` that is on
    record at `tip`, from any place and any time, and still counts (`checking._stands`);
    None with none, and where every run there was cut."""
    from . import builds, checking

    build = builds.current(state, stage)
    if build is None:
        return None
    at_tip = [one for one in checking.runs(state, stage, checking.CHECK)
              if one.get("commit") == tip]
    run = checking._stands(state, build, at_tip, name=name, tip=tip, settings=settings)
    return None if run is None or checking.is_cut(run) else run


def by_request(state: states.State, stage: str, request: Mapping | None, standing, *,
               tip: str, run: Mapping | None) -> CloudStep:
    """What a check of the stage's build at `tip` does by its newest cloud `request` there,
    as the module's docstring says. `standing` is where the request stands
    (`cloud_send.Standing`), None where the remote gave no answer; `run` the whole check on
    record (`on_record`)."""
    from . import cloud_check, cloud_send, checking

    unsent = CloudStep(CLOUD_ONLY, request) if request is not None and (
        request.get(AGAIN) is True) else CloudStep(WEIGHS, request, run=run)
    if standing is None:
        paid = request is not None and any(
            sent is None or sent.get("outcome") != cloud_send.REFUSED
            for _sending, sent in cloud_send.sends(state, stage, request))
        return CloudStep(WAITS, request) if paid else unsent
    if standing.state == cloud_send.RUNNING:
        return CloudStep(WAITS, request)
    if standing.state in (cloud_send.ANSWERED, cloud_check.UNUSABLE, cloud_send.DEAD):
        return CloudStep(RECORDS, request)
    if standing.state == cloud_send.UNSENT:
        return unsent
    if (standing.state == cloud_send.DONE and run is not None
            and standing.ended["type"] == checking.RAN):
        return CloudStep(ENDS, request, run=run)
    asked = [one for one in cloud_check.requests(state, stage) if one.get("commit") == tip]
    return CloudStep(WEIGHS, run=run,
                     used_up=run is None and len(asked) >= cloud_send.REQUESTS_MAX)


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
    "AGAIN",
    "AllUsedUp",
    "CHANCES",
    "CHECK_PLACES",
    "CLOUD_ONLY",
    "Choice",
    "CloudStep",
    "ENDS",
    "Fitting",
    "MAY_PASS",
    "NEEDS_PERSON",
    "NOT_PACKAGES",
    "PACKAGES_MAX",
    "PassedOver",
    "PlacesLeft",
    "RECORDS",
    "USED_UP",
    "WAITS",
    "WEIGHS",
    "any_order",
    "by_request",
    "causes",
    "cut_words",
    "cuts_at",
    "fitting",
    "is_used_up",
    "named",
    "none_fits",
    "on_record",
    "order",
    "places_left",
    "why_not_lane",
    # keep-sorted end
]
