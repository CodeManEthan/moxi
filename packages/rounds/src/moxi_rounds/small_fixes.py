"""Small fixes: a project's list of faults too small for a round of their own, and the
group builds made of them.

A small fix is a fault with a name, the package it is in (or two), the files it is
expected to change and what is wrong, in a few lines. It has no round, stage or build of
its own: it waits on the project's list until a group takes it, one round with one build
that makes several small fixes at once, with one review and one landing.

**The list** is kept in the project's own log, beside its standing rulings, as events:
`fix.added` puts a fix on it, `fix.grouped` claims fixes for a group's round, `fix.back`
sends one of a group back to wait, and `fix.off` takes a waiting one off with the reason.
Each fix is *waiting*, *in a group* (its round named), *fixed* or *taken off*. Fixed and
"back because the group's round ended without landing" are read from the group's own
round log, so no event is written for them: the group's build finished makes its fixes
fixed, and so does its merge by the lander (`queue.landed`) with no `finish.done` after
it; the round dropped, or closed with its build unfinished, sends every one back. A build
of the group dropped while its round stays open sends back every fix it holds then, each
said to be back because its group's build was dropped; a later claim may take one of
them into another group, and a fix is in one group at a time. When the dropped stage is
commissioned again, the group holds again only those of its fixes no other group took,
and the commission names the ones it left out (`left_out_lines`). One it left out is
never the group's again, so the group's landing does not make it fixed. A fix keeps the
time it was added through every return. A name used once is never free again.

**The plan** (`plan`) is what `moxi rounds fix group` prints and what the pass makes.
A waiting fix is held, and named with why, while one of its packages has an open group
(from its claim until its build is finished, merged by the lander or dropped, or its
round has ended; from the dropped stage's commission again on), while its `--after`
build has not finished (for good, when that build can never finish), while an open build
of the project changes one of its files (read from that build's branch against its
merge base), and when it alone names more files than a group holds. The free ones are
cut into groups oldest first, ties by name: the first not placed starts a group with its
package, or its two; a group of one package takes as its second that of the oldest free
fix naming it and another; then every free fix whose packages are all the group's goes
in, oldest first, while the group stays within `small_fixes_most` fixes and
`small_fixes_files` different files, one that would go over passed over. A group is
made when it holds at least `small_fixes_least` fixes, or when its oldest has waited
`small_fixes_days` days (0: at once). One group per package at a time.

**Making a group** (`make`) runs, in this order: under the project's lock, check again
that every fix still waits and no group of its packages is open, and write `fix.grouped`
(the claim); open the round, `fixes-<package>-<n>`, in the flow `fix`; write the note,
`small-fixes.md`, in the round's folder; and commission its one stage on the branch of
the same name, in the project's own repo. A run cut off after the claim leaves a group
that is not whole, and the next run finishes it from the first step not done, with the
fixes still in it. One whose fixes were all sent back before its build was commissioned
is over: it is not built, by hand neither, and holds its packages no longer. A refusal at the opening, the
note or the commission is said, and the claim stands for the next run to finish. One
run makes a project's groups at a time.

**The refusal.** Where a project's `small_fixes` setting is `grouped`, opening a round
of it in a flow with no design step is refused unless a group opens it, `--asked`
points to where the person asked to have it now, or `--broken` names what is broken now
(`opening_unmet`). A commission goes by the project the build
is built in, whichever project's round it is made from: a round records at its opening
every project whose setting is `grouped` then, and a build in one of them is refused
while that project's setting is still `grouped` and the round's flow has no design step
(`commission_unmet`), but for a group's own stage and a round opened with `--asked` or
`--broken`. Each refusal gives the `fix add` command to use instead, and both ways past.
`--asked PTR` is for what the person asked to have now; an agent's own find goes on the
list, however small.
`--broken use|data|landings --proof PTR` is for a fix to something that is broken in
use, that loses messages or data, or that stops other builds from landing now; never
for something that may break later. Setting `small_fixes` back to `any`, or
having it `grouped` with `small_fixes_least` 1 or `small_fixes_days` 0, is for the
person at the keyboard (`rule_taken_off`, the announcement's `CONFIG_FENCE`).

**By itself.** The notice timer's pass (`pass_due`) looks at each `grouped` project's
list, makes each due group as `--open` does, and tells the project's lead which fixes
are in it, once for each round; a message that failed is tried again at the next pass. A
project on hold, one with no lead and one whose log can't be read get no group; each
error the pass stands, and each message it could not send, is one line in the timer's
log. While `notices.timer` is off no pass runs, and `moxi rounds list` and the doctor
name each due group with the command that makes it (`due_unmade`).
"""

from __future__ import annotations

import calendar
import re
import sys
import threading
import time
from collections.abc import Callable, Iterable, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, field, replace
from pathlib import Path

from moxi import files

from . import checklist as marks
from . import (ending, flows, folders, log, needs, on_hold, paths, pointers, questions,
               stepping, telling, write)
from . import settings as own
from . import state as states
from .errors import (BadArgument, Locked, NoLog, NoRound, Refused, RoundsError,
                     UnfencedTest, Unmet)

# -- names -------------------------------------------------------------------------------

#: The project setting, and its two values: `any` changes nothing, `grouped` refuses a
#: separate build for a small fix.
SETTING = "small_fixes"
ANY = "any"
GROUPED = "grouped"
#: The settings of the plan: the most files and fixes a group holds, the least it is
#: made with, and the days its oldest waits before it is made with fewer.
FILES = "small_fixes_files"
MOST = "small_fixes_most"
LEAST = "small_fixes_least"
DAYS = "small_fixes_days"

#: The event of a round's log that says the lander merged its build.
LANDED_BY_THE_LANDER = "queue.landed"

#: The events, all in the project's log.
ADDED = "fix.added"
CLAIMED = "fix.grouped"
BACK = "fix.back"
TAKEN_OFF = "fix.off"

#: The fields `round.opened` carries for this: the projects whose setting was `grouped`,
#: the names of a group's fixes, what is broken now with the proof of it, and the
#: pointer to where the person asked to have it now.
OPENED_SETTING = "small_fixes"
OPENED_GROUP = "fix_group"
OPENED_BROKEN = "broken"
OPENED_PROOF = "proof"
OPENED_ASKED = "asked"

#: What `--broken` takes: broken in use, losing messages or data, or stopping other
#: builds from landing.
BROKEN_REASONS = ("use", "data", "landings")

#: The event of a round's log that marks it, after its opening, as a fix for something
#: broken: `broken`, one of `BROKEN_REASONS`, and `proof`.
MARKED_BROKEN = "round.broken"
#: The ids of the index's item of what is broken: from the opening, or a later mark.
FROM_OPENING = "opening"
FROM_MARK = "marked"

#: The states of a fix, as data.
WAITING = "waiting"
IN_GROUP = "grouped"
FIXED = "fixed"
OFF = "off"
#: Each state in words.
STATE_WORDS = {WAITING: "waiting", IN_GROUP: "in a group", FIXED: "fixed",
               OFF: "taken off"}

#: How a group reads: claimed, its round not opened yet or opened with no build; its
#: build commissioned; its build finished or merged by the lander; ended without
#: landing; or its build dropped with its round still open, and not commissioned again.
OPEN = "open"
BUILDING = "building"
LANDED = "landed"
ENDED = "ended"
DROPPED = "dropped"

#: The flow a group's round follows, the note it carries, and the stem of its slug.
FLOW = "fix"
NOTE_FILE = "small-fixes.md"
STEM = "fixes"
#: The longest a package's part of a slug is.
PACKAGE_CHARS = 40
#: The step a fix-only flow has none of.
DESIGN = "design"

#: The folder of the locks folder that holds each project's making lock.
LOCKS_DIR = "small-fixes"
#: How long a run by hand waits for another run's making of the project's groups.
MAKE_WAIT_S = 120.0
#: The prefix of the keys the pass tells the lead under.
TELL = "small-fixes"
#: The key a `--broken` or `--asked` opening is told under, with the round.
TELL_BROKEN = "broken"

_DRIVE = re.compile(r"[A-Za-z]:")
_DAY_S = 86400


# -- the list ----------------------------------------------------------------------------

@dataclass(frozen=True)
class Fix:
    """One small fix as the list holds it now: its `name`, `packages`, `files`, `text`,
    the pointer `see` and the build `after`, when and by whom it was added, its `state`
    (one of `STATE_WORDS`), the round of its group (`round_name`) while in a group or
    once fixed, the reason it was taken off or last sent back (`reason`), and the round
    of the group whose dropped build sent it back to wait (`dropped_from`), while it
    waits."""

    name: str
    packages: tuple[str, ...]
    files: tuple[str, ...]
    text: str
    added_at: str
    added_by: str
    state: str = WAITING
    see: str | None = None
    after: str | None = None
    round_name: str | None = None
    reason: str | None = None
    dropped_from: str | None = None

    def age_s(self, now: str) -> int:
        """How long it has waited since it was added, in seconds, at `now`."""
        return max(0, _seconds(now) - _seconds(self.added_at))

    def line(self, now: str) -> str:
        """The fix in a line: its name, packages, state, age and files."""
        where = f" {self.round_name}" if self.round_name and self.state in (IN_GROUP, FIXED) else ""
        return (f"{self.name}   {', '.join(self.packages)}   "
                f"{STATE_WORDS[self.state]}{where}   {_age(self.age_s(now))}   "
                f"{', '.join(self.files)}")

    def data(self, now: str, held: str | None = None) -> dict:
        return {"name": self.name, "packages": list(self.packages),
                "files": list(self.files), "text": self.text, "see": self.see,
                "after": self.after, "state": self.state, "round": self.round_name,
                "reason": self.reason, "added_at": self.added_at,
                "added_by": self.added_by, "age_s": self.age_s(now), "held": held}


@dataclass(frozen=True)
class Claim:
    """A group as its `fix.grouped` claimed it: its `round_name`, `<project>/<slug>`, its
    `packages`, `branch` and the `names` of its fixes, when it was claimed, and how it
    reads now (`outcome`: `OPEN`, `BUILDING`, `LANDED`, `ENDED` or `DROPPED`). `emptied`
    is one that ended because every fix was sent back before its build was
    commissioned."""

    round_name: str
    packages: tuple[str, ...]
    branch: str
    names: tuple[str, ...]
    at: str
    outcome: str = OPEN
    emptied: bool = False

    @property
    def slug(self) -> str:
        return self.round_name.partition("/")[2]


@dataclass(frozen=True)
class Listing:
    """A project's list: its key, every fix in the order added, and every claim."""

    project: str
    fixes: tuple[Fix, ...]
    claims: tuple[Claim, ...]

    def find(self, name: str) -> Fix | None:
        return next((one for one in self.fixes if one.name == name), None)

    def open_claims(self) -> tuple[Claim, ...]:
        return tuple(one for one in self.claims if one.outcome in (OPEN, BUILDING))

    def left_in(self, claim: Claim) -> tuple[str, ...]:
        """The names of the claim's fixes that were not sent back from it."""
        found = {one.name for one in self.fixes if one.round_name == claim.round_name}
        return tuple(name for name in claim.names if name in found)


def outcome(home: folders.Home, round_name: str) -> str:
    """How the group's round `round_name` reads from its own log: `LANDED` once a
    build of it finished or the lander merged it (`queue.landed`, with or without a
    `finish.done` after it), `ENDED` once it ended without that, `DROPPED` while the
    last build of it commissioned was dropped, `BUILDING` once a build was
    commissioned, a round whose log can't be read included, else `OPEN`, a round not
    opened yet included."""
    slug = round_name.partition("/")[2]
    try:
        events = log.read(log.round_log(home.round_dir(slug)))
    except NoLog:
        return OPEN
    except RoundsError:
        return BUILDING
    folded = states.fold(events)
    if questions.finished_stages(folded) or any(
            one.get("type") == LANDED_BY_THE_LANDER and isinstance(one.get("stage"), str)
            for one in events):
        return LANDED
    if folded.status in (states.DROPPED, states.CLOSED):
        return ENDED
    builds = [one.get("type") for one in events
              if one.get("type") in ("build.commissioned", "build.dropped")]
    if builds and builds[-1] == "build.dropped":
        return DROPPED
    return BUILDING if builds else OPEN


def _commissioned(events: Iterable[Mapping]) -> Mapping | None:
    """The first `build.commissioned` of a round's `events`, or None."""
    return next((one for one in events if one.get("type") == "build.commissioned"), None)


def fold(events: Iterable[Mapping], outcome_of: Callable[[str], str]) -> Listing:
    """The list a project's log `events` holds, each group's round read by
    `outcome_of`. A group not commissioned yet that every one of its fixes was sent back
    from reads `ENDED`. A claim takes a fix that waits, or one in another group, however
    that group reads now: a claim is written only for fixes that wait (`_claim`), so
    the other group's build was dropped when it was written. The fix is the new group's
    from then on, though the other group's stage be commissioned again and land. An
    event that names no fix the list holds, or that its fix's state does not take,
    changes nothing."""
    events = list(events)
    outcomes = {}
    for event in events:
        if event.get("type") == CLAIMED and isinstance(event.get("round"), str):
            outcomes.setdefault(event["round"], None)
    outcomes = {name: outcome_of(name) for name in outcomes}
    fixes: dict[str, Fix] = {}
    claims: list[Claim] = []

    def now_of(one: Fix) -> str:
        # In a group whose round ended or landed, a fix reads as that says.
        if one.state != IN_GROUP:
            return one.state
        return {LANDED: FIXED, ENDED: WAITING, DROPPED: WAITING}.get(
            outcomes.get(one.round_name), IN_GROUP)

    def takes(one: Fix, round_name: str) -> bool:
        # Whether a claim of `round_name` takes `one` (see the docstring).
        return now_of(one) == WAITING or (
            one.state == IN_GROUP and one.round_name != round_name)

    for event in events:
        kind = event.get("type")
        name = event.get("name")
        if kind == ADDED and isinstance(name, str) and name not in fixes:
            fixes[name] = Fix(
                name=name, packages=tuple(map(str, event.get("packages") or ())),
                files=tuple(map(str, event.get("files") or ())),
                text=str(event.get("text") or ""), added_at=str(event.get("at")),
                added_by=str(event.get("actor")), see=event.get("see"),
                after=event.get("after"))
        elif kind == CLAIMED and isinstance(event.get("round"), str):
            names = tuple(map(str, event.get("names") or ()))
            claims.append(Claim(round_name=event["round"],
                                packages=tuple(map(str, event.get("packages") or ())),
                                branch=str(event.get("branch")), names=names,
                                at=str(event.get("at")),
                                outcome=outcomes[event["round"]]))
            for one in names:
                if one in fixes and takes(fixes[one], event["round"]):
                    fixes[one] = replace(fixes[one], state=IN_GROUP,
                                         round_name=event["round"], reason=None)
        elif kind == BACK and name in fixes:
            found = fixes[name]
            if found.state == IN_GROUP and found.round_name == event.get("round"):
                fixes[name] = replace(found, state=WAITING, round_name=None,
                                      reason=event.get("reason"))
        elif kind == TAKEN_OFF and name in fixes:
            if now_of(fixes[name]) == WAITING:
                fixes[name] = replace(fixes[name], state=OFF, round_name=None,
                                      reason=event.get("reason"))
    for name, one in fixes.items():
        state = now_of(one)
        if state == WAITING and one.state == IN_GROUP and \
                outcomes.get(one.round_name) == DROPPED:
            fixes[name] = replace(one, state=WAITING, reason=(
                f"its group {one.round_name}'s build was dropped"), round_name=None,
                dropped_from=one.round_name)
        elif state == WAITING and one.state == IN_GROUP:
            fixes[name] = replace(one, state=WAITING, reason=(
                f"its group {one.round_name} ended without landing"), round_name=None)
        elif state == FIXED:
            fixes[name] = replace(one, state=FIXED)
    found = Listing(project="", fixes=tuple(fixes.values()), claims=tuple(claims))
    return replace(found, claims=tuple(
        replace(one, outcome=ENDED, emptied=True)
        if one.outcome == OPEN and not found.left_in(one) else one
        for one in found.claims))


def read(project: str, *, settings=None) -> tuple[folders.Home, Listing]:
    """The project `project` and its list, read now. Raises `Unreadable` for a project
    log that can't be read, and what `folders.home` raises."""
    settings = own.load() if settings is None else settings
    home = folders.home(project, settings)
    try:
        events = log.read(log.project_log(home.rounds_dir))
    except NoLog:
        events = []
    listing = fold(events, lambda name: outcome(home, name))
    return home, replace(listing, project=home.project)


def _listing_of(view, home: folders.Home) -> Listing:
    """The list as a write read it under the project's lock."""
    listing = fold(view.project_events, lambda name: outcome(home, name))
    return replace(listing, project=home.project)


# -- the shapes of what is given ---------------------------------------------------------

def file_of(path: object) -> str:
    """A file a fix names, as the list keeps it: relative to the repo's root, with `/`
    (a `\\` read as `/`), a `./` step dropped. Raises `BadArgument` for an empty path,
    an absolute one, one on a drive and one with a `..` or an empty step."""
    again = "give each file relative to the repo's root, as --file src/pkg/mod.py"
    if not isinstance(path, str) or not path.strip():
        raise BadArgument("--file names no file", again)
    text = path.replace("\\", "/")
    if text.startswith("/") or _DRIVE.match(text):
        raise BadArgument(f"--file {path!r} is not relative to the repo's root", again)
    parts = [one for one in text.split("/") if one != "."]
    if any(one == ".." for one in parts):
        raise BadArgument(f"--file {path!r} steps out with ..", again)
    if not parts or any(one == "" for one in parts):
        raise BadArgument(f"--file {path!r} has an empty step", again)
    return "/".join(parts)


def _packages(given: Sequence[str]) -> tuple[str, ...]:
    again = "name the package once, or two different ones: --package P [--package P]"
    found = tuple(one.strip() if isinstance(one, str) else "" for one in given or ())
    if not found or len(found) > 2:
        raise BadArgument("a small fix is in one package, or in two", again)
    if any(not one or "\n" in one for one in found):
        raise BadArgument("--package names no package", again)
    if len(set(found)) != len(found):
        raise BadArgument("--package names one package twice", again)
    return found


# -- add, off and back -------------------------------------------------------------------

@dataclass(frozen=True)
class Changed:
    """What a verb on the list wrote: the fix as it reads after it, the event written,
    and each after-append callback that raised."""

    fix: Fix
    event: dict
    failed: tuple = ()


def add_command(project: str, name: str = "NAME") -> str:
    """The `fix add` command, with the project filled in."""
    return (f"moxi rounds fix add {project} {name} --package P --file PATH "
            "--text TEXT")


def add(project: str, name: str, *, packages: Sequence[str], files_given: Sequence[str],
        text: str, by: str, see: str | None = None, after: str | None = None,
        settings=None, at: str | None = None, wait_s: float = write.WAIT_S) -> Changed:
    """Put the small fix `name` on the list of `project`. Raises `BadArgument` for a
    name, package, file, text or `after` that can't be used, and `Refused` for a name
    the list holds already, in any state (the refusal shows that entry), and a `see`
    that is no pointer."""
    if not folders.is_slug(name):
        raise BadArgument(f"{name!r} is not a small fix's name",
                          "name it with lower-case letters, digits and -, as a round's "
                          "slug")
    packages = _packages(packages)
    kept = tuple(dict.fromkeys(file_of(one) for one in files_given or ()))
    if not kept:
        raise BadArgument("a small fix names the files it is expected to change",
                          "give each with --file PATH")
    if not isinstance(text, str) or not text.strip():
        raise BadArgument("a small fix says what is wrong", "say it with --text TEXT")
    if after is not None and not needs.is_need(after):
        raise BadArgument(f"--after {after!r} is not a build of a round",
                          "name it as <project>/<slug>:B<n>")
    settings = own.load() if settings is None else settings
    home = folders.home(project, settings)
    again = add_command(home.project)
    now = at or log.stamp()

    def new_name(view):
        found = _listing_of(view, home).find(name)
        if found is None:
            return None
        return Unmet(f"{name} is on the list of {home.project} already, and a name is "
                     f"used once: {found.line(now)}",
                     f"give the fix another name: {again}")

    def see_is_a_pointer(view):
        if see is None:
            return None
        return pointers.unmet(see, f"{again} --see PTR", names="what bears on the fix")

    def entry(view, result):
        fields = {"name": name, "packages": list(packages), "files": list(kept),
                  "text": text}
        if see is not None:
            fields["see"] = see
        if after is not None:
            fields["after"] = after
        return write.Entry(ADDED, fields, log=write.PROJECT)

    written = write.record(write.Where(home.project, home.rounds_dir), by=by,
                           gates=[new_name, see_is_a_pointer], event=entry,
                           wait_s=wait_s, at=now)
    return _changed(home, name, written)


def _changed(home: folders.Home, name: str, written) -> Changed:
    listing = fold(written.project_events, lambda one: outcome(home, one))
    return Changed(fix=listing.find(name), event=written.events[-1],
                   failed=written.failed)


def take_off(project: str, name: str, *, reason: str, by: str, settings=None,
             at: str | None = None, wait_s: float = write.WAIT_S) -> Changed:
    """Take the waiting fix `name` off the list of `project`, with the reason. Raises
    `BadArgument` for no reason and `Refused` for a fix the list does not hold, or
    one that is not waiting: one in a group is sent back first (`fix back`)."""
    if not isinstance(reason, str) or not reason.strip():
        raise BadArgument("a fix is taken off with the reason", "say it with --reason TEXT")
    settings = own.load() if settings is None else settings
    home = folders.home(project, settings)

    def waits(view):
        found = _listing_of(view, home).find(name)
        if found is None:
            return _not_listed(home.project, name)
        if found.state == WAITING:
            return None
        if found.state == IN_GROUP:
            return Unmet(f"{name} is in the group {found.round_name}; a fix in a group is sent "
                         "back to wait first",
                         f"moxi rounds fix back {home.project} {name} --reason TEXT, "
                         "then fix off")
        return Unmet(f"{name} is {STATE_WORDS[found.state]}, and only a waiting fix is "
                     "taken off", f"moxi rounds fix list {home.project}")

    written = write.record(
        write.Where(home.project, home.rounds_dir), by=by, gates=[waits],
        event=lambda view, result: write.Entry(TAKEN_OFF, {"name": name, "reason": reason},
                                               log=write.PROJECT),
        wait_s=wait_s, at=at)
    return _changed(home, name, written)


def send_back(project: str, name: str, *, reason: str, by: str, settings=None,
              at: str | None = None, wait_s: float = write.WAIT_S) -> Changed:
    """Send the fix `name` of a group of `project` back to wait, with the reason,
    before the group's build is finished. Raises `BadArgument` for no reason and
    `Refused` for a fix the list does not hold, one in no group, and one whose
    group's build has finished."""
    if not isinstance(reason, str) or not reason.strip():
        raise BadArgument("a fix is sent back with the reason", "say it with --reason TEXT")
    settings = own.load() if settings is None else settings
    home = folders.home(project, settings)
    found_round: list[str] = []

    def in_a_group(view):
        found = _listing_of(view, home).find(name)
        if found is None:
            return _not_listed(home.project, name)
        if found.state == FIXED:
            return Unmet(f"{name} is fixed: the build of its group {found.round_name} has "
                         "finished, and a fix goes back only before that",
                         f"moxi rounds fix list {home.project}")
        if found.state != IN_GROUP:
            return Unmet(f"{name} is {STATE_WORDS[found.state]}, in no group to go back "
                         "from", f"moxi rounds fix list {home.project}")
        found_round.append(found.round_name)
        return None

    written = write.record(
        write.Where(home.project, home.rounds_dir), by=by, gates=[in_a_group],
        event=lambda view, result: write.Entry(
            BACK, {"name": name, "round": found_round[-1], "reason": reason},
            log=write.PROJECT),
        wait_s=wait_s, at=at)
    return _changed(home, name, written)


def _not_listed(project: str, name: str) -> Unmet:
    return Unmet(f"the list of {project} holds no small fix {name}",
                 f"moxi rounds fix list {project}")


# -- the plan ----------------------------------------------------------------------------

@dataclass(frozen=True)
class Group:
    """A group the plan cuts: its `packages`, its `fixes` oldest first, the different
    `files` they name, whether it is `due`, and `why` it is or what it waits for. An
    `open` group was claimed already and is not whole yet."""

    packages: tuple[str, ...]
    fixes: tuple[Fix, ...]
    files: tuple[str, ...]
    due: bool
    why: str

    @property
    def names(self) -> tuple[str, ...]:
        return tuple(one.name for one in self.fixes)


@dataclass(frozen=True)
class Plan:
    """What `fix group` prints and the pass makes: the project's list, the groups cut
    from its free fixes, each waiting fix left out with why (`held`, by name), a line
    for each open build that could not be read (`unreadable`), and the open round of
    each group every fix was sent back from before its build (`emptied`)."""

    project: str
    computed: str
    listing: Listing
    groups: tuple[Group, ...]
    held: Mapping[str, str] = field(default_factory=dict)
    unreadable: tuple[str, ...] = ()
    emptied: tuple[str, ...] = ()

    @property
    def notes(self) -> tuple[str, ...]:
        """The lines said beside the plan: what could not be read, and each emptied
        group's round with the command that ends it."""
        return (*self.unreadable, *(
            f"every fix of the group {name} was sent back before its build, so it is not "
            f"built; end its round with: moxi rounds drop {name} --by WHO --record PTR"
            for name in self.emptied))

    @property
    def due(self) -> tuple[Group, ...]:
        return tuple(one for one in self.groups if one.due)


#: Reads the open builds of a project: `(round, stage, branch, changed paths)` for each
#: that could be read, and a line for each that could not.
BuildsReader = Callable[[str, object], tuple[list[tuple[str, str, str, frozenset]],
                                              list[str]]]


def open_changes(project: str, settings) -> tuple[list[tuple[str, str, str, frozenset]],
                                                  list[str]]:
    """Each open build of the project `project`, in any project's round, with the paths
    it changes: from the merge base of its head and its target to its head, read once
    here. A build whose branch has no commit of its own changes nothing; one that can't
    be read is a line of the second list."""
    from . import open_builds
    from .gitreads import Git

    found, unread = [], []
    try:
        read_now = open_builds.read(project, settings=settings)
    except RoundsError as exc:
        return [], [f"the open builds of {project} could not be read: {exc.reason}"]
    unread += list(read_now.unreadable)
    gits: dict[str, Git] = {}
    for one in read_now.builds:
        build = one.build
        if one.status is None or one.problem is not None:
            why = one.problem.reason if one.problem is not None else "no status"
            unread.append(f"the open build {one.round} {build.stage} could not be read: "
                          f"{why}")
            continue
        head = one.status.head
        if head is None:
            continue
        try:
            if build.repo not in gits:
                gits[build.repo] = Git(folders.root(build.repo)[1])
            git = gits[build.repo]
            target = one.status.target_head
            bases = git.merge_bases(head, target) if target else ()
            base = one.status.merge_base or (bases[0] if bases else build.base)
            changed = git.changed_paths(base, head) if base != head else frozenset()
        except RoundsError as exc:
            unread.append(f"the open build {one.round} {build.stage} could not be read: "
                          f"{exc.reason}")
            continue
        found.append((one.round, build.stage, build.branch, changed))
    return found, unread


def plan(project: str, *, settings=None, now: str | None = None,
         builds: BuildsReader | None = None,
         listing: tuple[folders.Home, Listing] | None = None) -> Plan:
    """The plan of the project `project`'s list at `now`: what holds each waiting fix
    and the groups its free fixes are cut into (see the module's docstring). `builds`
    reads the project's open builds (`open_changes` when left out), read only when a
    fix waits. Raises what `read` raises."""
    settings = own.load() if settings is None else settings
    now = log.stamp() if now is None else now
    home, listed = read(project, settings=settings) if listing is None else listing
    key = home.project
    cap_files = own.round_setting(settings, key, FILES)
    most = own.round_setting(settings, key, MOST)
    least = own.round_setting(settings, key, LEAST)
    days = own.round_setting(settings, key, DAYS)
    waiting = sorted((one for one in listed.fixes if one.state == WAITING),
                     key=lambda one: (one.added_at, one.name))
    held: dict[str, str] = {}
    opened_by_package: dict[str, str] = {}
    for claim in listed.open_claims():
        for package in claim.packages:
            opened_by_package.setdefault(package, claim.round_name)
    changes, unreadable = ([], [])
    if waiting:
        changes, unreadable = (builds or open_changes)(key, settings)
    for one in waiting:
        why = _held(one, opened_by_package, changes, cap_files, settings=settings,
                    project=key)
        if why is not None:
            held[one.name] = why
    free = [one for one in waiting if one.name not in held]
    groups: list[Group] = []
    placed: set[str] = set()
    taken: dict[str, int] = {}
    for first in free:
        if first.name in placed:
            continue
        busy = [package for package in first.packages if package in taken]
        if busy:
            held[first.name] = (f"the group of {busy[0]} cut here is full; it waits for "
                                "a later group")
            continue
        packages = list(first.packages)
        if len(packages) == 1:
            second = next((one for one in free if one.name not in placed
                           and len(one.packages) == 2 and packages[0] in one.packages
                           and not any(package in taken for package in one.packages)),
                          None)
            if second is not None:
                packages += [one for one in second.packages if one != packages[0]]
        members: list[Fix] = []
        files_in: dict[str, None] = {}
        for one in free:
            if one.name in placed or not set(one.packages) <= set(packages):
                continue
            more = dict.fromkeys([*files_in, *one.files])
            if len(members) + 1 > most or len(more) > cap_files:
                continue
            members.append(one)
            files_in = more
        placed.update(one.name for one in members)
        for package in packages:
            taken[package] = len(groups)
        waited = members[0].age_s(now)
        if len(members) >= least:
            due, why = True, f"{len(members)} fixes, at least {least}"
        elif waited >= days * _DAY_S:
            due, why = True, (f"its oldest has waited {_age(waited)}, {days} days or "
                              "more")
        else:
            due, why = False, (f"{len(members)} of the {least} fixes it is made with, "
                               f"or its oldest's {days} days of waiting; it has waited "
                               f"{_age(waited)}")
        groups.append(Group(packages=tuple(packages), fixes=tuple(members),
                            files=tuple(files_in), due=due, why=why))
    return Plan(project=key, computed=now, listing=listed, groups=tuple(groups),
                held=held, unreadable=tuple(unreadable), emptied=tuple(
                    one.round_name for one in listed.claims if one.emptied
                    and log.round_log(home.round_dir(one.slug)).exists()))


def _held(one: Fix, opened_by_package: Mapping[str, str], changes, cap_files: int, *,
          settings, project: str) -> str | None:
    """What holds the waiting fix `one` back from a group, or None."""
    for package in one.packages:
        if package in opened_by_package:
            return (f"waits for the open group {opened_by_package[package]} of "
                    f"{package}")
    if one.after is not None:
        reads = needs.read(one.after, settings=settings)
        if reads == needs.GONE:
            return (f"waits for {one.after}, which can never finish: take the fix off "
                    f"with moxi rounds fix off {project} {one.name} --reason TEXT")
        if reads != needs.FINISHED:
            return f"waits for {one.after} to finish"
    for round_name, stage, branch, changed in changes:
        hit = [path for path in one.files if path in changed]
        if hit:
            return (f"{', '.join(hit)} {'is' if len(hit) == 1 else 'are'} changed by the "
                    f"open build {round_name} {stage} (branch {branch})")
    if len(one.files) > cap_files:
        return (f"names {len(one.files)} files, more than the {cap_files} a group "
                "holds")
    return None


# -- making a group ----------------------------------------------------------------------

@dataclass(frozen=True)
class Made:
    """One group a run claimed or finished: its claim, the lines it says, whether it
    is whole now (`whole`), whether this run claimed it (`claimed`), the commission it
    made, and the reasons the step that was refused gave (`refused`, with its `step`)."""

    claim: Claim
    lines: tuple[str, ...]
    whole: bool
    claimed: bool = False
    commissioned: object = None
    refused: tuple[str, ...] = ()
    step: str | None = None


@dataclass(frozen=True)
class Making:
    """What `make` did: each group claimed or finished, the plan it read, and `why`
    no group was made at all, None when that was not so."""

    made: tuple[Made, ...]
    plan: Plan | None = None
    why: str | None = None


def make(project: str, *, by: str, builder: str | None = None, settings=None,
         now: str | None = None, builds: BuildsReader | None = None,
         on_its_own: bool = False, wait_s: float = MAKE_WAIT_S, env=None) -> Making:
    """Make the due groups of the project `project`'s list, and finish each group a
    cut-off run left not whole. `builder` builds each group, the project's lead when
    left out, else `by`; `on_its_own` is the pass, which makes none for a project with
    no lead or on hold, and gives up at once when another run makes the project's
    groups. Raises `Refused` when the flow `fix` has a design step or no build, and
    `Locked` when another run by hand holds the project past `wait_s`."""
    settings = own.load() if settings is None else settings
    home = folders.home(project, settings)
    flow = flows.read(settings).get(FLOW)
    if flow is None or flows.has(flow, DESIGN) or not flows.has(flow, "build"):
        why = ("the config has no flow" if flow is None
               else f"the flow {FLOW} has a {DESIGN} step" if flows.has(flow, DESIGN)
               else f"the flow {FLOW} has no build step")
        raise Refused([Unmet(
            f"{why}, and a group is one round with one build in the flow {FLOW}, "
            f"which has no {DESIGN} step",
            f"give the flow {FLOW} a build step and no {DESIGN} step in rounds' config, "
            "or leave it to the built-in one")])
    if builder is None:
        builder = home.lead if home.lead is not None or on_its_own else by
    if builder is None:
        return Making(made=(), why=f"{home.project} has no lead, and the pass makes a "
                                   "group only for a project whose lead builds it")
    with _making(home.project, wait_s=0.0 if on_its_own else wait_s, env=env) as mine:
        if not mine:
            return Making(made=(), why=f"another run is making the groups of "
                                       f"{home.project}")
        return _make(home, by=by, builder=builder, settings=settings, now=now,
                     builds=builds, on_its_own=on_its_own)


def _make(home: folders.Home, *, by: str, builder: str, settings, now: str | None,
          builds: BuildsReader | None, on_its_own: bool) -> Making:
    made: list[Made] = []
    _home, listed = read(home.project, settings=settings)
    for claim in listed.open_claims():
        if not _is_whole(home, claim):
            made.append(_finish(home, replace(claim, names=listed.left_in(claim)), listed,
                                by=by, builder=builder, settings=settings,
                                claimed=False))
    planned = plan(home.project, settings=settings, now=now, builds=builds,
                   listing=read(home.project, settings=settings))
    for group in planned.due:
        try:
            claim = _claim(home, group, by=by, settings=settings, on_its_own=on_its_own)
        except Refused as exc:
            made.append(Made(claim=Claim(round_name="", packages=group.packages, branch="",
                                         names=group.names, at=""),
                             lines=tuple(f"not grouped: {one.reason}"
                                         for one in exc.unmet),
                             whole=False, refused=tuple(one.reason for one in exc.unmet),
                             step="claim"))
            continue
        _home, listed = read(home.project, settings=settings)
        made.append(_finish(home, claim, listed, by=by, builder=builder,
                            settings=settings, claimed=True))
    return Making(made=tuple(made), plan=planned)


def slug_for(home: folders.Home, packages: Sequence[str], claims: Iterable[Claim],
             branches: Iterable[str]) -> str:
    """The slug, and branch, of a new group of `packages`: `fixes-<package>-<n>`, the
    first package in lower case with every other character `-`, cut to 40 characters,
    and the lowest n from 1 that no round, no earlier claim and no branch has."""
    stem = re.sub(r"[^a-z0-9-]", "-", packages[0].lower())[:PACKAGE_CHARS]
    used = {one.slug for one in claims} | set(branches)
    n = 1
    while True:
        slug = f"{STEM}-{stem}-{n}"
        if slug not in used and not home.round_dir(slug).exists():
            return slug
        n += 1


def _claim(home: folders.Home, group: Group, *, by: str, settings,
           on_its_own: bool) -> Claim:
    """Claim `group` under the project's lock: every fix still waits, no group of its
    packages is open, its slug is no one else's, and for the pass the project is not on
    hold. Raises `Refused` when any of those does not hold."""
    from .gitreads import Git

    try:
        branches = Git(folders.root(home.project)[1]).heads()
    except RoundsError:
        branches = {}
    _home, listed = read(home.project, settings=settings)
    slug = slug_for(home, group.packages, listed.claims, branches)
    name = f"{home.project}/{slug}"

    def still_waits(view):
        listing = _listing_of(view, home)
        unmet = []
        for one in group.names:
            found = listing.find(one)
            if found is None or found.state != WAITING:
                unmet.append(Unmet(f"{one} no longer waits", f"moxi rounds fix list "
                                                             f"{home.project}"))
        for claim in listing.open_claims():
            shared = [one for one in group.packages if one in claim.packages]
            if shared:
                unmet.append(Unmet(f"the group {claim.round_name} of {shared[0]} is open",
                                   f"moxi rounds show {claim.round_name}"))
        if any(claim.slug == slug for claim in listing.claims) \
                or home.round_dir(slug).exists():
            unmet.append(Unmet(f"{slug} was taken meanwhile",
                               f"moxi rounds fix group {home.project} --open"))
        return unmet

    def not_on_hold(view):
        if not on_its_own:
            return None
        hold = on_hold.of_project(view.project_state)
        if hold is None:
            return None
        return Unmet(f"{home.project} is {on_hold.WORDS}: {on_hold.said(hold.data())}",
                     f"moxi rounds mark {home.project} --release --record PTR")

    written = write.record(
        write.Where(home.project, home.rounds_dir), by=by,
        gates=[still_waits, not_on_hold],
        event=lambda view, result: write.Entry(
            CLAIMED, {"round": name, "packages": list(group.packages), "branch": slug,
                      "names": list(group.names)}, log=write.PROJECT))
    event = written.events[-1]
    return Claim(round_name=name, packages=group.packages, branch=slug, names=group.names,
                 at=event["at"])


def _round_events(home: folders.Home, claim: Claim) -> list[dict] | None:
    try:
        return log.read(log.round_log(home.round_dir(claim.slug)))
    except NoLog:
        return None


def _is_whole(home: folders.Home, claim: Claim) -> bool:
    """Whether the claimed group's round is opened, its note written and its stage
    commissioned."""
    try:
        events = _round_events(home, claim)
    except RoundsError:
        return False
    return (events is not None and (home.round_dir(claim.slug) / NOTE_FILE).exists()
            and _commissioned(events) is not None)


def left_out_lines(round_name: str, *, settings=None) -> list[str]:
    """A line for each small fix the group's round `round_name` claimed and holds no
    longer, with where it is now, once a build of the round was dropped and its stage
    commissioned again. None for a round that is no group's, one with no build dropped,
    and one whose logs can't be read."""
    try:
        project, _slug = folders.split(round_name)
        home, listed = read(project, settings=settings)
        claim = next((one for one in reversed(listed.claims)
                      if one.round_name == round_name), None)
        if claim is None or claim.outcome != BUILDING:
            return []
        events = _round_events(home, claim) or []
    except RoundsError:
        return []
    if not any(one.get("type") == "build.dropped" for one in events):
        return []
    kept = set(listed.left_in(claim))
    lines = []
    for name in claim.names:
        found = listed.find(name)
        if name in kept or found is None:
            continue
        where = (f" {found.round_name}" if found.round_name
                 and found.state in (IN_GROUP, FIXED) else "")
        lines.append(f"small fix left out: {name}, {STATE_WORDS[found.state]}{where}")
    return lines


def description(claim: Claim) -> str:
    """A group's round's description: how many fixes, of which packages, and the
    note."""
    count = len(claim.names)
    return (f"{count} small fix{'' if count == 1 else 'es'} of "
            f"{' and '.join(claim.packages)}, grouped: each fix's text is in {NOTE_FILE} "
            "in this round's folder")


def note(claim: Claim, fixes: Sequence[Fix], *, checklist: bool) -> str:
    """The note of a group's round: each fix in full, then the `fix back` command."""
    project = claim.round_name.partition("/")[0]
    lines = [f"# Small fixes of {claim.round_name}", "",
             f"This round builds {len(claim.names)} small "
             f"fix{'' if len(claim.names) == 1 else 'es'} of "
             f"{' and '.join(claim.packages)} in one build, on the branch "
             f"{claim.branch}.", ""]
    if checklist:
        lines += [f"{project} has a checklist, and this round was opened with no item "
                  "marked. A fix an item applies to is taken out of the group with "
                  "`moxi rounds fix back` and `moxi rounds fix off`, and gets a round "
                  "with a design of its own.", ""]
    for one in fixes:
        lines += [f"## {one.name}", "",
                  f"- packages: {', '.join(one.packages)}",
                  f"- files: {', '.join(one.files)}",
                  f"- see: {one.see or 'none'}",
                  f"- after: {one.after or 'none'}", "", one.text.rstrip(), ""]
    lines += ["A fix left out of the build goes back to wait, before the finish:", "",
              f"    moxi rounds fix back {project} NAME --reason TEXT", ""]
    return "\n".join(lines)


def _finish(home: folders.Home, claim: Claim, listed: Listing, *, by: str, builder: str,
            settings, claimed: bool) -> Made:
    """Finish the claimed group from the first step not done: the opening, the note,
    the commission. A refusal stops there, and the claim stands."""
    from . import acts, commissioning, finished, opening

    round_dir = home.round_dir(claim.slug)
    lines = []
    if claimed:
        lines.append(f"grouped {', '.join(claim.names)} of {' and '.join(claim.packages)} "
                     f"into {claim.round_name}")
    else:
        lines.append(f"finishing the group {claim.round_name}: "
                     f"{', '.join(claim.names)}")
    has_list = bool(marks.items(settings, home.project))

    def stopped(step: str, exc: RoundsError) -> Made:
        reasons = (tuple(one.reason for one in exc.unmet) if isinstance(exc, Refused)
                   else (exc.reason,))
        said = [*lines, f"{step} of {claim.round_name} was refused: {'; '.join(reasons)}; "
                        "the group stands, and the next `moxi rounds fix group "
                        f"{home.project} --open` finishes it"]
        return Made(claim=claim, lines=tuple(said), whole=False, claimed=claimed,
                    refused=reasons, step=step)

    try:
        events = _round_events(home, claim)
    except RoundsError as exc:
        return stopped("the opening", exc)
    if events is None:
        try:
            opened = opening.open_round(
                claim.round_name, description=description(claim), by=by, flow=FLOW,
                checklist=() if has_list else None, settings=settings,
                group=claim.names)
        except RoundsError as exc:
            return stopped("the opening", exc)
        lines.append(f"opened {opened.name}   flow {opened.flow}")
    note_path = round_dir / NOTE_FILE
    if not note_path.exists():
        fixes = [listed.find(one) for one in claim.names]
        try:
            files.atomic_write(note_path, note(claim, [one for one in fixes if one],
                                               checklist=has_list).encode("utf-8"),
                               mode=0o644)
        except OSError as exc:
            return stopped("the note", RoundsError(f"{note_path} can't be written: {exc}"))
    lines.append(f"note: {note_path}")
    try:
        events = _round_events(home, claim) or []
    except RoundsError as exc:
        return stopped("the commission", exc)
    made = None
    if _commissioned(events) is None:
        try:
            made = commissioning.commission(
                claim.round_name, builder=builder, by=by, repo=home.project,
                branch=claim.branch, settings=settings, caller_=acts.NO_SESSION,
                finished_line=finished.QUIET)
        except RoundsError as exc:
            return stopped("the commission", exc)
        lines.append(f"commissioned {made.stage} of {claim.round_name}: branch {made.branch}, "
                     f"builder {builder}, worktree {made.worktree}")
    return Made(claim=claim, lines=tuple(lines), whole=True, claimed=claimed,
                commissioned=made)


@contextmanager
def _making(project: str, *, wait_s: float, env=None):
    """Hold the project's making lock, so one run makes its groups at a time; gives
    whether it was taken. A wait of 0 tries once."""
    path = paths.locks_dir(env) / LOCKS_DIR / f"{project}.lock"
    with _GATES_LOCK:
        gate = _GATES.setdefault(str(path), threading.Lock())
    took = gate.acquire(timeout=wait_s) if wait_s > 0 else gate.acquire(blocking=False)
    if not took:
        if wait_s > 0:
            raise Locked(path, None, wait_s)
        yield False
        return
    try:
        held = files.lock(path, timeout_s=wait_s)
        try:
            held.__enter__()
        except files.LockTimeout as exc:
            if wait_s > 0:
                raise Locked(path, exc.holder, wait_s) from None
            yield False
            return
        try:
            yield True
        finally:
            held.__exit__(None, None, None)
    finally:
        gate.release()


_GATES: dict[str, threading.Lock] = {}
_GATES_LOCK = threading.Lock()


# -- the refusal -------------------------------------------------------------------------

def is_grouped(settings, project: str) -> bool:
    """Whether the project `project`'s `small_fixes` setting is `grouped`."""
    return own.round_setting(settings, project, SETTING) == GROUPED


def rule_taken_off(now, after) -> str | None:
    """What a change of rounds' config from the settings `now` to `after` does that only
    the person at the keyboard may, for a project or in `defaults`, which every project
    with none of its own reads: it sets `small_fixes` from `grouped` back to `any`, or
    comes to `grouped` with a group made of one fix at once (`small_fixes_least` 1 or
    `small_fixes_days` 0), whichever of the keys it sets. None when it does neither. The
    announcement's `CONFIG_FENCE` names this."""
    def reads(settings, project: str | None, key: str):
        table = {} if project is None else own.project_table(settings, project)
        default = settings[f"defaults.{key}"]
        return table.get(key, default) if isinstance(table, Mapping) else default

    def alone(settings, project: str | None) -> bool:
        return reads(settings, project, SETTING) == GROUPED and (
            reads(settings, project, LEAST) == 1 or reads(settings, project, DAYS) == 0)

    names = {one.casefold(): one for settings in (after, now)
             for one in settings["projects"]}
    asked = [(names[one], names[one]) for one in sorted(names)]
    asked.append((None, "every project with no setting of its own"))
    lost = [said for one, said in asked if reads(now, one, SETTING) == GROUPED
            and reads(after, one, SETTING) == ANY]
    if lost:
        return (f"Setting {SETTING} back to \"{ANY}\", so that a small fix of "
                f"{', '.join(lost)} may have a round of its own,")
    lost = [said for one, said in asked if alone(after, one) and not alone(now, one)]
    if lost:
        return (f"Having {SETTING} \"{GROUPED}\" with {LEAST} 1 or {DAYS} 0, so that each "
                f"small fix of {', '.join(lost)} gets a group of its own at once,")
    return None


def _fix_only_flow(settings) -> str | None:
    """The flow a fix to something broken is opened in: `fix`, or where the config gave
    that one a design step or no build, the first by name with no design step and a
    build; None with none."""
    found = flows.read(settings)
    fits = [name for name in sorted(found)
            if not flows.has(found[name], DESIGN) and flows.has(found[name], "build")]
    return FLOW if FLOW in fits else next(iter(fits), None)


def takes_mark(flow: str | None, steps, settings) -> bool:
    """Whether a round that follows the flow `flow`, with the step entries `steps`, once
    open, takes the mark of a fix to something broken: a flow with a level above it
    (`stepping.next_level`), and a flow with no design step, where the mark is a way past
    the list."""
    return (not flows.has(steps, DESIGN)
            or stepping.next_level(flow, settings, steps) is not None)


def broken_options(settings, project: str, *, flow: str | None = None,
                   broken: str | None = None, asked: bool = False) -> str:
    """The options of `moxi rounds open` that take a fix to something broken past the
    list, whole: the flow (`flow`, else one with no design step), the reason and the
    proof, and `--checklist none` where the project has a checklist and the flow has no
    design step; with `asked`, those of what the person asked to have now, `--asked PTR`
    in place of the reason and the proof."""
    flow = flow or _fix_only_flow(settings) or "NAME"
    options = (f"--flow {flow} --asked PTR" if asked else
               f"--flow {flow} --broken {broken or '|'.join(BROKEN_REASONS)} --proof PTR")
    steps = flows.read(settings).get(flow)
    if steps is not None and flows.has(steps, DESIGN):
        return options
    return f"{options} --checklist none" if marks.items(settings, project) else options


def _refusal(project: str, what: str, fix_line: str, *, settings, home: str) -> Unmet:
    """The refusal of a round past the list of `project`, whose options are those of
    the round's own project, `home`."""
    return Unmet(
        f"{project} keeps small fixes on its list (small_fixes = \"{GROUPED}\"), and "
        f"{what}; put the fix on the list, where a group build takes it: "
        f"{add_command(project)}; or, for what the person asked to have now, open a "
        f"round with {broken_options(settings, home, asked=True)}; or, for a fix to "
        f"something broken now, open a round with {broken_options(settings, home)} "
        "(broken in use, losing messages or data, or stopping other builds from "
        "landing)", fix_line)


def check_broken(broken: str | None, proof: str | None,
                 asked: str | None = None) -> None:
    """Refuse, with `BadArgument`, `--broken` without `--proof` or the other way, a
    reason that is none of `BROKEN_REASONS`, and `--broken` given with `--asked`."""
    if broken is not None and asked is not None:
        raise BadArgument("--broken and --asked don't go together",
                          "give one: --asked PTR for what the person asked to have now, "
                          f"or --broken {'|'.join(BROKEN_REASONS)} --proof PTR")
    if (broken is None) != (proof is None):
        raise BadArgument("--broken and --proof go together",
                          f"give both: --broken {'|'.join(BROKEN_REASONS)} --proof PTR")
    if broken is not None and broken not in BROKEN_REASONS:
        raise BadArgument(f"--broken {broken!r} is none of {', '.join(BROKEN_REASONS)}",
                          f"give --broken {'|'.join(BROKEN_REASONS)}")


def opening_unmet(*, name: str, project: str, flow: str, steps, after: tuple[str, list],
                  settings, group: Sequence[str] | None, broken: str | None,
                  proof: str | None, asked: str | None = None,
                  go: str | None = None) -> list[Unmet]:
    """What refuses an opening of the round `name` in the flow `flow` for small fixes:
    `--broken` on a round that takes no mark (`takes_mark`) once open, its flow being
    `after`, `(name, steps)`, after any step up its checklist marks make; `--asked` for
    a flow with a design step; and a proof or a pointer of no known shape. In a
    `grouped` project it also refuses a round with no design step, group, or
    `--broken` or `--asked`. For an idea's `go`, fixes name that command and its flags.
    A go takes the project's flow."""
    unmet = []
    listed = flows.has(steps, DESIGN)
    after_flow, after_steps = after
    design_after = flows.has(after_steps, DESIGN)
    if broken is not None:
        if go is None:
            again = (f"moxi rounds open {name} --description TEXT "
                     + broken_options(settings, project, broken=broken, flow=flow))
        else:
            again = f"{go} --broken {broken} --proof PTR"
            if not listed and marks.items(settings, project):
                again += " --checklist none"
        if not takes_mark(after_flow, after_steps, settings):
            unmet.append(_no_mark(name, project, flow, after_flow, settings, broken,
                                  go=go))
        found = pointers.unmet(proof, again, names="what shows it broken")
        if found is not None:
            unmet.append(found)
        return unmet
    if asked is not None:
        again = (f"moxi rounds open {name} --description TEXT "
                 + broken_options(settings, project, asked=True,
                                  flow=None if listed else flow))
        if listed:
            unmet.append(Unmet(
                f"--asked is for a round whose flow has no {DESIGN} step, and the flow "
                f"{flow} has one; {_missing_flow(settings)}", again))
        elif design_after:
            unmet.append(Unmet(
                f"--asked is for a round whose flow has no {DESIGN} step, and the items "
                "--checklist marks step this one up to a flow with one; what is missing "
                "is --checklist none", again))
        found = pointers.unmet(asked, again)
        if found is not None:
            unmet.append(found)
        return unmet
    if group is not None or listed or design_after or not is_grouped(settings, project):
        return unmet
    unmet.append(_refusal(project, f"a round whose flow has no {DESIGN} step is opened "
                                   "only by a group (a fix built in another project's "
                                   "repo goes in a round of that project)",
                          f"{add_command(project)}, then moxi rounds fix group "
                          f"{project} --open", settings=settings, home=project))
    return unmet


def _missing_flow(settings) -> str:
    """What names the flow of a fix to something broken that a refusal gives."""
    fits = _fix_only_flow(settings)
    return ("no flow of the config is without one and has a build: give rounds' config "
            "such a flow, and name it with --flow" if fits is None
            else f"what is missing is --flow {fits}")


def _no_mark(name: str, project: str, flow: str, after_flow: str, settings,
             broken: str, *, go: str | None) -> Unmet:
    """The refusal of `--broken` on the round `name`, opened in the flow `flow`, that
    follows `after_flow` once open, a flow that takes no mark."""
    tiers = ", ".join(settings["tiers"])
    why = f"it has a {DESIGN} step and no level above it in the tiers ({tiers})"
    if after_flow != flow:
        fix = (f"{go} --broken {broken} --proof PTR --checklist none" if go is not None
               else f"moxi rounds open {name} --description TEXT "
               + broken_options(settings, project, broken=broken, flow=flow))
        return Unmet(
            f"--broken marks a round as a fix for something broken, and the items "
            f"--checklist marks step this one up to the flow {after_flow}, which takes "
            f"no such mark: {why}; what is missing is --checklist none", fix)
    if go is not None:
        return Unmet(
            f"--broken marks a round as a fix for something broken, and the flow {flow} "
            f"of {project}, which a go takes, takes no such mark: {why}; leave out "
            f"--broken and --proof, or choose a flow for {project} in rounds' config "
            f"that takes the mark, then {go} --broken {broken} --proof PTR", go)
    return Unmet(
        f"--broken marks a round as a fix for something broken, and the flow {flow} "
        f"takes no such mark: {why}; {_missing_flow(settings)}",
        f"moxi rounds open {name} --description TEXT "
        + broken_options(settings, project, broken=broken))


def opened_fields(*, settings, group: Sequence[str] | None, broken: str | None,
                  proof: str | None, asked: str | None = None) -> dict:
    """The fields `round.opened` carries for small fixes: every project whose setting is
    `grouped` now, since the round may build in any of them; a group's names; `broken`
    with its proof; and `asked`, the pointer."""
    fields = {}
    grouped = [key for key, _root in folders.roots() if is_grouped(settings, key)]
    if grouped:
        fields[OPENED_SETTING] = grouped
    if group is not None:
        fields[OPENED_GROUP] = list(group)
    if broken is not None:
        fields[OPENED_BROKEN] = broken
        fields[OPENED_PROOF] = proof
    if asked is not None:
        fields[OPENED_ASKED] = asked
    return fields


def opened_event(state: states.State) -> Mapping | None:
    """The round's `round.opened`, or None."""
    for event in state.history:
        if event.get("type") == "round.opened":
            return event
    return None


def opening_fields(state: states.State) -> Mapping | None:
    """The event that holds the small fixes' fields of the round's opening: its
    `round.opened`, or for a round begun as an idea its go, `round.started`, which
    records them at the start of work; None where neither is there yet."""
    event = opened_event(state)
    if event is not None and event.get("idea"):
        return state.started
    return event


def broken_of(state: states.State) -> dict | None:
    """What the round is marked as fixing, `{"broken", "proof"}`, at its opening or
    by a later mark (`mark_broken`), or None."""
    return _broken_and_where(state)[0]


def _broken_and_where(state: states.State) -> tuple[dict | None, str | None]:
    """What the round is marked as fixing, and where from: `FROM_OPENING` or
    `FROM_MARK`; (None, None) for a round that is not marked."""
    event = opening_fields(state)
    if event is not None and isinstance(event.get(OPENED_BROKEN), str):
        return ({"broken": event[OPENED_BROKEN], "proof": event.get(OPENED_PROOF)},
                FROM_OPENING)
    for event in state.history:
        if event.get("type") == MARKED_BROKEN and isinstance(event.get("broken"), str):
            return {"broken": event["broken"], "proof": event.get("proof")}, FROM_MARK
    return None, None


def asked_of(state: states.State) -> str | None:
    """The pointer to where the person asked to have the round now, as its opening
    recorded it, or None; a log from before `--asked` has none."""
    event = opening_fields(state)
    if event is None or not isinstance(event.get(OPENED_ASKED), str):
        return None
    return event[OPENED_ASKED]


def items(folded: states.State) -> Iterable[tuple[str, Mapping]]:
    """The index's rows for a project's own log: `(name, body)` for each small fix
    not taken off, with its state as the project's log alone knows it (`WAITING` or
    `IN_GROUP`, with its group's round name)."""
    if folded.status is not None:
        return
    listed = fold(folded.history, lambda _name: OPEN)
    for one in listed.fixes:
        if one.state == OFF:
            continue
        body: dict[str, object] = {
            "name": one.name, "packages": list(one.packages),
            "files": list(one.files), "text": one.text,
            "state": one.state, "added_at": one.added_at}
        if one.round_name is not None:
            body["round"] = one.round_name
        if one.reason is not None:
            body["reason"] = one.reason
        yield one.name, body


def broken_items(state: states.State) -> Iterable[tuple[str, Mapping]]:
    """The index's item of a round opened with `--broken`, under `opening`, or marked
    so later, under `marked`, or opened with `--asked`, under `asked`."""
    (found, where), asked = _broken_and_where(state), asked_of(state)
    return ([] if found is None else [(where, found)]) + (
        [] if asked is None else [(OPENED_ASKED, {OPENED_ASKED: asked})])


@dataclass(frozen=True)
class Marked:
    """A round marked as a fix for something broken after its opening: its `name`, the
    `event` written, and each after-append callback that raised with what it raised
    (`failed`)."""

    name: str
    event: dict
    failed: tuple[tuple[Callable, Exception], ...] = ()


def mark_broken(target: str, broken: str | None, proof: str | None, *, by: str,
                settings=None, wait_s: float = write.WAIT_S,
                at: str | None = None) -> Marked:
    """Mark the open round `target`, `<project>/<slug>`, as a fix for something broken,
    `broken` one of `BROKEN_REASONS`, with `proof`, the pointer that shows it; and
    return it as marked. It sends no message, and opens no way past the small fixes'
    list, which is decided at the opening and the commission (`commission_unmet`).

    Raises `BadArgument` for `broken` without `proof` or a reason that is none of the
    three, `BadName`, `UnknownProject`, `NoFolder` or `NoRound` for a round that can't
    be found, and `Refused` when the round has ended, follows a flow that takes no mark
    (`takes_mark`), is a small-fix group's, was opened with `--asked`, is marked
    already, at its opening or later, or the proof has no shape a pointer has. A
    refusal leaves the log as it was.
    """
    if not isinstance(target, str) or "/" not in target:
        raise BadArgument(f"{target!r} is not a round",
                          "name the round to mark, as <project>/<slug>")
    if broken is None:
        raise BadArgument("--proof goes with --broken",
                          f"give both: --broken {'|'.join(BROKEN_REASONS)} --proof PTR")
    check_broken(broken, proof)
    project, slug = folders.split(target)
    settings = own.load() if settings is None else settings
    home = folders.home(project, settings)
    name = f"{home.project}/{slug}"
    again = f"moxi rounds mark {name} --broken {broken} --proof PTR"
    shown = f"moxi rounds show {name}"

    def takes_the_mark(view):
        state = view.state
        if takes_mark(state.flow, state.steps, settings):
            return None
        tiers = ", ".join(settings["tiers"])
        return Unmet(f"{name} follows the flow {state.flow}, which takes no mark of a fix "
                     f"for something broken: it has a {DESIGN} step and no level above "
                     f"it in the tiers ({tiers})", shown)

    def no_group_and_not_asked(view):
        event = opening_fields(view.state) or {}
        if isinstance(event.get(OPENED_GROUP), list):
            return Unmet(f"{name} is a small-fix group's round, and a group's fixes are "
                         "no fix of something broken", shown)
        if isinstance(event.get(OPENED_ASKED), str):
            return Unmet(f"{name} was opened with --asked, for what the person asked to "
                         "have now, and that is no fix of something broken", shown)
        return None

    def not_marked(view):
        found, where = _broken_and_where(view.state)
        if found is None:
            return None
        said = "at its opening" if where == FROM_OPENING else "already"
        return Unmet(f"{name} was marked {said} ({broken_line(found)}), and a round is "
                     "marked once", shown)

    def proof_is_a_pointer(view):
        return pointers.unmet(proof, again, names="what shows it broken")

    def marked(view, result):
        return write.Entry(MARKED_BROKEN, {"broken": broken, "proof": proof})

    try:
        written = write.record(
            write.Where(home.project, home.rounds_dir, slug), by=by,
            gates=[ending.takes_new_work(name, "a mark of a fix for something broken"),
                   takes_the_mark, no_group_and_not_asked, not_marked,
                   proof_is_a_pointer],
            event=marked, wait_s=wait_s, at=at)
    except NoLog:
        raise NoRound(name) from None
    return Marked(name=name, event=written.events[0], failed=written.failed)


def broken_line(found: Mapping | None) -> str | None:
    """`broken: data, proof PTR`, or None."""
    if not found:
        return None
    return f"broken: {found.get('broken')}, proof {found.get('proof')}"


def asked_line(asked: str | None) -> str | None:
    """`asked for now, record PTR`, or None."""
    return None if asked is None else f"asked for now, record {asked}"


def _emptied(project: str, round_name: str, settings) -> bool:
    """Whether the group's round `round_name` of `project` is over because every fix of
    it was sent back before its build was commissioned."""
    listed = read(project, settings=settings)[1]
    return any(one.emptied and one.round_name == round_name for one in listed.claims)


def commission_unmet(state: states.State, *, name: str, project: str, repo: str | None,
                     stage_id: str | None, settings) -> Unmet | None:
    """What refuses a commission, in the round `name` of the project `project`, read as
    `state`, of a build in the project `repo`. Whatever the setting: the round is a
    group's, and every fix was sent back from it before it had a build. Else, that
    project's setting is `grouped` now and was when the round was opened, the flow the
    round follows now has no design step, its opening carries neither `--asked` nor a
    `--broken` that told the project's lead (`_told`), and it is no group's round, or is
    a group's and this is not its one stage in its own project. None otherwise, and with
    no `repo` known. A round begun as an idea is read by its go (`opening_fields`)."""
    event = opening_fields(state)
    if event is not None and isinstance(event.get(OPENED_GROUP), list) and _emptied(
            project, name, settings):
        return Unmet("every small fix of this group was sent back, so it has nothing to "
                     "build", f"moxi rounds drop {name} --by lead --record PTR")
    if repo is None or not is_grouped(settings, repo):
        return None
    recorded = None if event is None else event.get(OPENED_SETTING)
    if not isinstance(recorded, list) or repo.casefold() not in {
            str(one).casefold() for one in recorded}:
        return None
    if flows.has(state.steps, DESIGN) or isinstance(event.get(OPENED_ASKED), str) \
            or (isinstance(event.get(OPENED_BROKEN), str) and _told(state, event)):
        return None
    if isinstance(event.get(OPENED_GROUP), list):
        ids = [one.id for one in state.stages]
        if repo.casefold() == project.casefold() and (
                ids == [stage_id] if stage_id is not None else not ids):
            return None
        return _refusal(repo, "a group's round builds its one stage, in its own project",
                        add_command(repo), settings=settings, home=project)
    return _refusal(repo, f"a round whose flow has no {DESIGN} step is built there only "
                          "by a group", add_command(repo), settings=settings, home=project)


def _told(state: states.State, event: Mapping) -> bool:
    """Whether the opening `event` of the round read as `state` went past the list, and so
    told the project's lead of its `--broken`: the flow it followed once open has no
    design step. That flow's steps are those of the step up its checklist marks made, the
    `flow.changed` with `marked`, else the opening's own. Steps of no known shape are
    taken as told, as every opening with `--broken` was before a flow with a design step
    took it."""
    steps = event.get("steps")
    for one in state.history:
        if one.get("type") == "flow.changed" and "marked" in one:
            steps = one.get("steps", steps)
            break
    return not isinstance(steps, list) or not flows.has(steps, DESIGN)


# -- telling -----------------------------------------------------------------------------

def tell(api, lead: str | None, key: tuple[str, ...], text: str) -> str | None:
    """Tell `lead` `text` once under `key`, through comms' teller; None when it was
    sent, else why nobody was told."""
    if api is None:
        return "comms is not installed"
    if lead is None:
        return "the project has no lead"
    try:
        api.tell(telling.MODULE, telling.SENDER, key, [lead], text, retry_reserved=True)
    except UnfencedTest:
        raise
    except Exception as exc:  # the opening stands; the line says nobody was told
        return f"the send failed: {exc or type(exc).__name__}"
    return None


def tell_broken(name: str, broken: str, proof: str, *, lead: str | None,
                comms=telling.LOAD) -> str | None:
    """Tell the project's lead of a round opened with `--broken`, once for the round;
    None when told, else why nobody was."""
    api = telling.comms_api() if comms is telling.LOAD else comms
    text = (f"{name} was opened past the small fixes' list: broken {broken}, proof "
            f"{proof}. Read it with: moxi rounds show {name}")
    return tell(api, lead, (TELL_BROKEN, name), text)


def tell_asked(name: str, asked: str, *, lead: str | None,
               comms=telling.LOAD) -> str | None:
    """Tell the project's lead of a round opened with `--asked`, once for the round,
    under the key of `--broken`; None when told, else why nobody was."""
    api = telling.comms_api() if comms is telling.LOAD else comms
    text = (f"{name} was opened past the small fixes' list: asked for now, record "
            f"{asked}. Read it with: moxi rounds show {name}")
    return tell(api, lead, (TELL_BROKEN, name), text)


# -- the pass ----------------------------------------------------------------------------

def pass_due(*, settings=None, comms=None, now: str | None = None, env=None,
             builds: BuildsReader | None = None,
             say: Callable[[str], None] | None = None) -> list[Made]:
    """The notice timer's part: in each project whose setting is `grouped`, make the due
    groups and finish the ones not whole, and tell the project's lead of each group
    made whole, and of each refusal, once; a message that failed at an earlier pass is
    tried again. A project on hold, with no lead, or whose log can't be read gets none; a
    failure in one project stops no other. Each error it stands, and each message that
    could not be sent, is one line given to `say` (stderr when left out)."""
    settings = own.load() if settings is None else settings
    say = say or _say
    homes = [home for home in folders.homes(settings)[0]
             if is_grouped(settings, home.project)]
    if homes:
        _retry_told(comms, say=say)
    found: list[Made] = []
    for home in homes:
        try:
            if home.lead is None or not _takes_groups(home, settings):
                continue
            done = make(home.project, by=telling.SENDER, builder=home.lead,
                        settings=settings, now=now, builds=builds, on_its_own=True,
                        env=env)
            found += done.made
            for one in done.made:
                if one.claim.round_name and not one.whole:
                    _said(say, home.project, _tell_refused(comms, home.lead, one),
                          sent=comms is not None)
            _tell_whole(comms, home, settings=settings, say=say)
        except UnfencedTest:
            raise
        except Exception as exc:  # a project whose list can't be read is left to the next pass
            say(f"{home.project}: its small fixes are left to the next pass "
                f"({type(exc).__name__}: {getattr(exc, 'reason', None) or exc})")
            continue
    return found


def _say(line: str) -> None:
    print(f"rounds small fixes: {line}", file=sys.stderr)


def _said(say: Callable[[str], None], project: str, why: str | None, *,
          sent: bool) -> None:
    """Say why a message of the small fixes of `project` was not sent, where comms was
    there to send it."""
    if why is not None and sent:
        say(f"{project}: a message of its small fixes was not sent: {why}")


def _takes_groups(home: folders.Home, settings) -> bool:
    """Whether groups are made for the project: its setting is `grouped`, its list holds
    a fix and it is not on hold. Raises `Unreadable` for a log that can't be read."""
    if not is_grouped(settings, home.project):
        return False
    try:
        events = log.read(log.project_log(home.rounds_dir))
    except NoLog:
        return False
    return (any(one.get("type") == ADDED for one in events)
            and on_hold.of_project(states.fold(events)) is None)


def _retry_told(api, *, say: Callable[[str], None] = lambda _line: None) -> None:
    """Have comms' teller try again each message of the small fixes it recorded and
    could not send; an error is said, and the next pass tries the same keys."""
    if api is None:
        return
    try:
        for word in (TELL, TELL_BROKEN):
            api.retry_told(telling.MODULE, prefix=(word,))
    except UnfencedTest:
        raise
    except Exception as exc:  # the next pass tries the same keys
        say(f"the small fixes' messages can't be tried again yet ({exc})")
        return


def _tell_whole(api, home: folders.Home, *, settings,
                say: Callable[[str], None] = lambda _line: None) -> None:
    """Tell the lead of each group a pass commissioned whose build is still open. comms'
    teller sends a key once, so this sends only what no earlier pass could hand over: a
    pass that ended before its message, or whose message raised. A group whose round's
    log can't be read, and a message not sent, are said."""
    _home, listed = read(home.project, settings=settings)
    for claim in listed.claims:
        if claim.outcome != BUILDING:
            continue
        try:
            made = _commissioned(_round_events(home, claim) or ())
        except RoundsError as exc:  # tried again once the log reads
            say(f"{claim.round_name}: the group's log can't be read, so its lead is told "
                f"at a later pass ({exc.reason})")
            continue
        if made is None or made.get("actor") != telling.SENDER:
            continue
        why = tell(api, home.lead, (TELL, claim.round_name),
             f"{claim.round_name} groups the small fixes "
             f"{', '.join(listed.left_in(claim) or claim.names)} of "
             f"{' and '.join(claim.packages)}, commissioned on the branch "
             f"{claim.branch}; each fix's text is in {NOTE_FILE} in its folder. Read it "
             f"with: moxi rounds next {claim.round_name}")
        _said(say, home.project, why, sent=api is not None)


def _tell_refused(api, lead: str, one: Made) -> str | None:
    from . import starting

    text = (f"the group {one.claim.round_name} of the small fixes "
            f"{', '.join(one.claim.names)} is not whole: {one.step} was refused: "
            f"{'; '.join(one.refused)}. The next pass, or moxi rounds fix group "
            f"{one.claim.round_name.partition('/')[0]} --open, finishes it")
    return tell(api, lead, (TELL, one.claim.round_name, "refused",
                            starting.code_of(list(one.refused))), text)


# -- with the pass off ---------------------------------------------------------------------

@dataclass(frozen=True)
class Unmade:
    """A project with groups due that nothing makes by itself, since `notices.timer` is
    off: its key and the due `groups`."""

    project: str
    groups: tuple[Group, ...]

    @property
    def command(self) -> str:
        """The command that makes them."""
        return f"moxi rounds fix group {self.project} --open"

    @property
    def said(self) -> str:
        count = len(self.groups)
        held = "; ".join(f"{', '.join(one.names)} of {' and '.join(one.packages)}"
                         for one in self.groups)
        return (f"{count} group{'' if count == 1 else 's'} of small fixes "
                f"{'is' if count == 1 else 'are'} due ({held}), and with notices.timer "
                f"off nothing makes {'it' if count == 1 else 'them'} by itself")

    @property
    def line(self) -> str:
        return f"{self.project}: {self.said}; make it with: {self.command}"


def due_unmade(project: str | None = None, *, settings=None, now: str | None = None,
               builds: BuildsReader | None = None) -> list[Unmade]:
    """Each project, or `project` alone, that has a group due while `notices.timer` is
    off, so that no pass makes it. Empty while the timer is on. A project whose setting
    is not `grouped`, one on hold and one whose log can't be read are left out. Reads
    only."""
    settings = own.load() if settings is None else settings
    if settings["notices.timer"]:
        return []
    found = []
    for home in folders.homes(settings)[0]:
        if project is not None and home.project.casefold() != project.casefold():
            continue
        try:
            if not _takes_groups(home, settings):
                continue
            due = plan(home.project, settings=settings, now=now, builds=builds).due
        except RoundsError:  # the log's own row and line say what is wrong with it
            continue
        if due:
            found.append(Unmade(home.project, due))
    return found


# -- words -------------------------------------------------------------------------------

def _seconds(stamp: str) -> int:
    try:
        return calendar.timegm(time.strptime(stamp, "%Y-%m-%dT%H:%M:%SZ"))
    except (TypeError, ValueError):
        return 0


def _age(seconds: int) -> str:
    days, rest = divmod(int(seconds), _DAY_S)
    if days:
        return f"{days} day{'' if days == 1 else 's'}"
    hours = rest // 3600
    if hours:
        return f"{hours} hour{'' if hours == 1 else 's'}"
    return f"{rest // 60} min"


def list_as_text(plan_: Plan) -> str:
    """The list as lines: the waiting fixes by package, oldest first, each with its
    age, files and what holds it, then those in a group, then the count fixed and
    taken off. Ends in a line break."""
    now = plan_.computed
    fixes = plan_.listing.fixes
    waiting = sorted((one for one in fixes if one.state == WAITING),
                     key=lambda one: (one.added_at, one.name))
    lines = []
    by_package: dict[str, list[Fix]] = {}
    for one in waiting:
        by_package.setdefault(one.packages[0], []).append(one)
    for package in sorted(by_package):
        lines.append(f"{package}:")
        for one in by_package[package]:
            lines.append(f"  {one.line(now)}")
            if one.dropped_from is not None:
                lines.append(f"    back: {one.reason}")
            held = plan_.held.get(one.name)
            if held is not None:
                lines.append(f"    held: {held}")
    grouped = [one for one in fixes if one.state == IN_GROUP]
    if grouped:
        lines.append("in a group:")
        lines += [f"  {one.line(now)}" for one in grouped]
    if not waiting and not grouped:
        lines.append(f"no small fix of {plan_.project} waits or is in a group")
    lines += [f"note: {one}" for one in plan_.notes]
    fixed = sum(1 for one in fixes if one.state == FIXED)
    off = sum(1 for one in fixes if one.state == OFF)
    lines.append(f"fixed: {fixed}   taken off: {off}")
    return "\n".join(lines) + "\n"


def list_data(plan_: Plan) -> dict:
    """The list as data: every fix of all four states, each with what holds it."""
    return {"project": plan_.project, "computed": plan_.computed,
            "fixes": [one.data(plan_.computed, plan_.held.get(one.name))
                      for one in plan_.listing.fixes]}


def plan_as_text(plan_: Plan, *, slugs: Mapping[int, str] | None = None) -> str:
    """The groups the plan would make, and each waiting fix it leaves out, with why."""
    lines = []
    for position, group in enumerate(plan_.groups):
        state = "due" if group.due else "not due"
        lines.append(f"group of {' and '.join(group.packages)}: {len(group.fixes)} "
                     f"fix{'' if len(group.fixes) == 1 else 'es'}, "
                     f"{len(group.files)} file{'' if len(group.files) == 1 else 's'}, "
                     f"{state}: {group.why}")
        if slugs and position in slugs and group.due:
            lines.append(f"  would open {plan_.project}/{slugs[position]} on the branch "
                         f"{slugs[position]}")
        lines += [f"  {one.line(plan_.computed)}" for one in group.fixes]
    for claim in plan_.listing.open_claims():
        lines.append(f"open group {claim.round_name}: {', '.join(claim.names)}")
    left = [(name, why) for name, why in plan_.held.items()]
    if left:
        lines.append("left waiting:")
        lines += [f"  {name}: {why}" for name, why in left]
    lines += [f"note: {one}" for one in plan_.notes]
    if not plan_.groups and not left:
        lines.append(f"no small fix of {plan_.project} waits")
    return "\n".join(lines) + "\n"


def preview_slugs(plan_: Plan, *, settings=None) -> dict[int, str]:
    """The slug each due group of the plan would be opened under, read now and
    written nowhere."""
    from .gitreads import Git

    settings = own.load() if settings is None else settings
    home = folders.home(plan_.project, settings)
    try:
        branches = set(Git(folders.root(home.project)[1]).heads())
    except RoundsError:
        branches = set()
    found: dict[int, str] = {}
    claims = list(plan_.listing.claims)
    for position, group in enumerate(plan_.groups):
        if not group.due:
            continue
        slug = slug_for(home, group.packages, claims, branches)
        found[position] = slug
        branches.add(slug)
    return found


__all__ = ["SETTING", "ANY", "GROUPED", "FILES", "MOST", "LEAST", "DAYS", "ADDED",
           "CLAIMED", "BACK", "TAKEN_OFF", "BROKEN_REASONS", "MARKED_BROKEN", "FROM_OPENING",
           "FROM_MARK", "WAITING", "IN_GROUP", "FIXED",
           "OFF", "FLOW", "NOTE_FILE", "Fix", "Claim", "Listing", "Changed", "Group",
           "Plan", "Made", "Making", "add", "take_off", "send_back", "read", "fold",
           "outcome", "plan", "make", "pass_due", "due_unmade", "rule_taken_off",
           "broken_options", "takes_mark", "opening_unmet", "opened_fields",
           "opening_fields", "Marked", "mark_broken",
           "commission_unmet", "broken_of", "asked_of", "items", "broken_items", "broken_line",
           "asked_line", "tell_broken", "tell_asked", "list_as_text", "list_data", "plan_as_text", "preview_slugs",
           "add_command", "file_of", "check_broken", "is_grouped"]
