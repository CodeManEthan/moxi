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
fixed, and the round dropped, or closed with its build unfinished, sends every one back.
A fix keeps the time it was added through every return. A name used once is never free
again.

**The plan** (`plan`) is what `moxi rounds fix group` prints and what the pass makes.
A waiting fix is held, and named with why, while one of its packages has an open group
(from its claim until its build is finished or its round has ended), while its `--after`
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
that is not whole, and the next run finishes it from the first step not done. A refusal
at the opening, the note or the commission is said, and the claim stands for the next
run to finish. One run makes a project's groups at a time.

**The refusal.** Where a project's `small_fixes` setting is `grouped`, opening a round
in a flow with no design step is refused unless a group opens it or `--broken` names
what is broken now (`opening_unmet`); a round opened while the setting was `grouped`
records it, and its commission is refused while the setting is still `grouped` and its
flow has no design step (`commission_unmet`), but for a group's own stage and a round
opened with `--broken`. Each refusal gives the `fix add` command to use instead.
`--broken use|data|landings --proof PTR` is for a fix to something that is broken in
use, that loses messages or data, or that stops other builds from landing now; never
for something that may break later.

**By itself.** The notice timer's pass (`pass_due`) looks at each `grouped` project's
list, makes each due group as `--open` does, and tells the project's lead which fixes
are in it, once for each round. A project on hold, one with no lead and one whose log
can't be read get no group.
"""

from __future__ import annotations

import calendar
import re
import threading
import time
from collections.abc import Callable, Iterable, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, field, replace
from pathlib import Path

from moxi import files

from . import (flows, folders, log, needs, on_hold, paths, pointers, questions, telling,
               write)
from . import settings as own
from . import state as states
from .errors import BadArgument, Locked, NoLog, Refused, RoundsError, UnfencedTest, Unmet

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

#: The events, all in the project's log.
ADDED = "fix.added"
CLAIMED = "fix.grouped"
BACK = "fix.back"
TAKEN_OFF = "fix.off"

#: The fields `round.opened` carries for this: the setting when it was `grouped`, the
#: names of a group's fixes, and what is broken now with the proof of it.
OPENED_SETTING = "small_fixes"
OPENED_GROUP = "fix_group"
OPENED_BROKEN = "broken"
OPENED_PROOF = "proof"

#: What `--broken` takes: broken in use, losing messages or data, or stopping other
#: builds from landing.
BROKEN_REASONS = ("use", "data", "landings")

#: The states of a fix, as data.
WAITING = "waiting"
IN_GROUP = "grouped"
FIXED = "fixed"
OFF = "off"
#: Each state in words.
STATE_WORDS = {WAITING: "waiting", IN_GROUP: "in a group", FIXED: "fixed",
               OFF: "taken off"}

#: How a group's round reads: open, its build finished, or ended without landing.
OPEN = "open"
LANDED = "landed"
ENDED = "ended"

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
#: The key a `--broken` opening is told under, with the round.
TELL_BROKEN = "broken"

_DRIVE = re.compile(r"[A-Za-z]:")
_DAY_S = 86400


# -- the list ----------------------------------------------------------------------------

@dataclass(frozen=True)
class Fix:
    """One small fix as the list holds it now: its `name`, `packages`, `files`, `text`,
    the pointer `see` and the build `after`, when and by whom it was added, its `state`
    (one of `STATE_WORDS`), the round of its group (`round_name`) while in a group or
    once fixed, and the reason it was taken off or last sent back (`reason`)."""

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
    `packages`, `branch` and the `names` of its fixes, when it was claimed, and how its
    round reads now (`outcome`: `OPEN`, `LANDED` or `ENDED`)."""

    round_name: str
    packages: tuple[str, ...]
    branch: str
    names: tuple[str, ...]
    at: str
    outcome: str = OPEN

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
        return tuple(one for one in self.claims if one.outcome == OPEN)


def outcome(home: folders.Home, round_name: str) -> str:
    """How the group's round `round_name` reads from its own log: `LANDED` once a
    build of it finished, `ENDED` once it ended without that, else `OPEN`, a round not
    opened yet and one whose log can't be read included."""
    slug = round_name.partition("/")[2]
    try:
        events = log.read(log.round_log(home.round_dir(slug)))
    except RoundsError:
        return OPEN
    folded = states.fold(events)
    if questions.finished_stages(folded):
        return LANDED
    if folded.status in (states.DROPPED, states.CLOSED):
        return ENDED
    return OPEN


def fold(events: Iterable[Mapping], outcome_of: Callable[[str], str]) -> Listing:
    """The list a project's log `events` holds, each group's round read by
    `outcome_of`. An event that names no fix the list holds, or that its fix's state
    does not take, changes nothing."""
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
        return {LANDED: FIXED, ENDED: WAITING}.get(outcomes.get(one.round_name), IN_GROUP)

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
                if one in fixes and now_of(fixes[one]) == WAITING:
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
        if state == WAITING and one.state == IN_GROUP:
            fixes[name] = replace(one, state=WAITING, reason=(
                f"its group {one.round_name} ended without landing"), round_name=None)
        elif state == FIXED:
            fixes[name] = replace(one, state=FIXED)
    return Listing(project="", fixes=tuple(fixes.values()), claims=tuple(claims))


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
    from its free fixes, each waiting fix left out with why (`held`, by name), and a
    line for each open build that could not be read (`unreadable`)."""

    project: str
    computed: str
    listing: Listing
    groups: tuple[Group, ...]
    held: Mapping[str, str] = field(default_factory=dict)
    unreadable: tuple[str, ...] = ()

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
                held=held, unreadable=tuple(unreadable))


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
            made.append(_finish(home, claim, listed, by=by, builder=builder,
                                settings=settings, claimed=False))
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
            and any(one.get("type") == "build.commissioned" for one in events))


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
    from . import acts, checklist, commissioning, opening

    round_dir = home.round_dir(claim.slug)
    lines = []
    if claimed:
        lines.append(f"grouped {', '.join(claim.names)} of {' and '.join(claim.packages)} "
                     f"into {claim.round_name}")
    else:
        lines.append(f"finishing the group {claim.round_name}: "
                     f"{', '.join(claim.names)}")
    has_list = bool(checklist.items(settings, home.project))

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
    if not any(one.get("type") == "build.commissioned" for one in events):
        try:
            made = commissioning.commission(
                claim.round_name, builder=builder, by=by, repo=home.project,
                branch=claim.branch, settings=settings, caller_=acts.NO_SESSION)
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


def _refusal(project: str, what: str, fix_line: str) -> Unmet:
    return Unmet(
        f"{project} keeps small fixes on its list (small_fixes = \"{GROUPED}\"), and "
        f"{what}; put the fix on the list, where a group build takes it: "
        f"{add_command(project)}; or, for a fix to something broken now, open it with "
        f"--broken {'|'.join(BROKEN_REASONS)} --proof PTR (broken in use, losing "
        "messages or data, or stopping other builds from landing)", fix_line)


def check_broken(broken: str | None, proof: str | None) -> None:
    """Refuse, with `BadArgument`, `--broken` without `--proof` or the other way, and a
    reason that is none of `BROKEN_REASONS`."""
    if (broken is None) != (proof is None):
        raise BadArgument("--broken and --proof go together",
                          f"give both: --broken {'|'.join(BROKEN_REASONS)} --proof PTR")
    if broken is not None and broken not in BROKEN_REASONS:
        raise BadArgument(f"--broken {broken!r} is none of {', '.join(BROKEN_REASONS)}",
                          f"give --broken {'|'.join(BROKEN_REASONS)}")


def opening_unmet(*, name: str, project: str, steps, design_after: bool, settings,
                  group: Sequence[str] | None, broken: str | None,
                  proof: str | None) -> list[Unmet]:
    """What refuses an opening of the round `name` for small fixes: `--broken` for a
    flow with a design step and a proof of no known shape; and, where the project's
    setting is `grouped`, a flow with no design step (`design_after` false: neither
    the flow nor a step up at its opening has one) opened by no group and with no
    `--broken`."""
    unmet = []
    has_design = flows.has(steps, DESIGN) or design_after
    again = f"moxi rounds open {name} --description TEXT"
    if broken is not None:
        if has_design:
            unmet.append(Unmet(
                f"--broken is for a round whose flow has no {DESIGN} step, and nothing "
                f"is held back in one that has", f"{again}, without --broken"))
        found = pointers.unmet(proof, f"{again} --broken {broken} --proof PTR",
                               names="what shows it broken")
        if found is not None:
            unmet.append(found)
        return unmet
    if group is not None or has_design or not is_grouped(settings, project):
        return unmet
    unmet.append(_refusal(project, f"a round whose flow has no {DESIGN} step is opened "
                                   "only by a group",
                          f"{add_command(project)}, then moxi rounds fix group "
                          f"{project} --open"))
    return unmet


def opened_fields(*, project: str, settings, group: Sequence[str] | None,
                  broken: str | None, proof: str | None) -> dict:
    """The fields `round.opened` carries for small fixes: the setting when it is
    `grouped`, a group's names, and `broken` with its proof."""
    fields = {}
    if is_grouped(settings, project):
        fields[OPENED_SETTING] = GROUPED
    if group is not None:
        fields[OPENED_GROUP] = list(group)
    if broken is not None:
        fields[OPENED_BROKEN] = broken
        fields[OPENED_PROOF] = proof
    return fields


def opened_event(state: states.State) -> Mapping | None:
    """The round's `round.opened`, or None."""
    for event in state.history:
        if event.get("type") == "round.opened":
            return event
    return None


def broken_of(state: states.State) -> dict | None:
    """What the round's opening says is broken now, `{"broken", "proof"}`, or None."""
    event = opened_event(state)
    if event is None or not isinstance(event.get(OPENED_BROKEN), str):
        return None
    return {"broken": event[OPENED_BROKEN], "proof": event.get(OPENED_PROOF)}


def broken_items(state: states.State) -> Iterable[tuple[str, Mapping]]:
    """The index's item of a round opened with `--broken`."""
    found = broken_of(state)
    return [] if found is None else [("opening", found)]


def broken_line(found: Mapping | None) -> str | None:
    """`broken: data, proof PTR`, or None."""
    if not found:
        return None
    return f"broken: {found.get('broken')}, proof {found.get('proof')}"


def commission_unmet(state: states.State, *, project: str, stage_id: str | None,
                     settings) -> Unmet | None:
    """What refuses a commission in the round `state`: the project's setting is
    `grouped` now, the round's opening recorded it, the flow it follows now has no
    design step, its opening carries no `--broken`, and it is no group's round, or is
    a group's and this is not its one stage. None otherwise."""
    if not is_grouped(settings, project):
        return None
    event = opened_event(state)
    if event is None or event.get(OPENED_SETTING) != GROUPED:
        return None
    if flows.has(state.steps, DESIGN) or isinstance(event.get(OPENED_BROKEN), str):
        return None
    ids = [one.id for one in state.stages]
    if isinstance(event.get(OPENED_GROUP), list):
        if (stage_id is None and not ids) or (stage_id is not None and ids == [stage_id]):
            return None
        return _refusal(project, "a group's round builds its one stage",
                        add_command(project))
    return _refusal(project, f"a round whose flow has no {DESIGN} step is built only "
                             "by a group", add_command(project))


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


# -- the pass ----------------------------------------------------------------------------

def pass_due(*, settings=None, comms=None, now: str | None = None, env=None,
             builds: BuildsReader | None = None) -> list[Made]:
    """The notice timer's part: in each project whose setting is `grouped`, make the due
    groups and finish the ones not whole, and tell the project's lead of each group
    made whole, and of each refusal, once. A project on hold, with no lead, or whose log
    can't be read gets none; a failure in one project stops no other."""
    settings = own.load() if settings is None else settings
    found: list[Made] = []
    for home in folders.homes(settings)[0]:
        try:
            if not is_grouped(settings, home.project) or home.lead is None:
                continue
            try:
                events = log.read(log.project_log(home.rounds_dir))
            except NoLog:
                continue
            if not any(one.get("type") == ADDED for one in events):
                continue
            if on_hold.of_project(states.fold(events)) is not None:
                continue
            done = make(home.project, by=telling.SENDER, builder=home.lead,
                        settings=settings, now=now, builds=builds, on_its_own=True,
                        env=env)
        except UnfencedTest:
            raise
        except Exception:  # a project whose list can't be read is left to the next pass
            continue
        for one in done.made:
            _tell_made(comms, home.lead, one)
            found.append(one)
    return found


def _tell_made(api, lead: str, one: Made) -> None:
    if not one.claim.round_name:
        return
    if one.whole:
        text = (f"{one.claim.round_name} groups the small fixes {', '.join(one.claim.names)} "
                f"of {' and '.join(one.claim.packages)}, commissioned on the branch "
                f"{one.claim.branch}; each fix's text is in {NOTE_FILE} in its folder. "
                f"Read it with: moxi rounds next {one.claim.round_name}")
        tell(api, lead, (TELL, one.claim.round_name), text)
        return
    from . import starting

    text = (f"the group {one.claim.round_name} of the small fixes "
            f"{', '.join(one.claim.names)} is not whole: {one.step} was refused: "
            f"{'; '.join(one.refused)}. The next pass, or moxi rounds fix group "
            f"{one.claim.round_name.partition('/')[0]} --open, finishes it")
    tell(api, lead, (TELL, one.claim.round_name, "refused", starting.code_of(list(one.refused))),
         text)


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
            held = plan_.held.get(one.name)
            if held is not None:
                lines.append(f"    held: {held}")
    grouped = [one for one in fixes if one.state == IN_GROUP]
    if grouped:
        lines.append("in a group:")
        lines += [f"  {one.line(now)}" for one in grouped]
    if not waiting and not grouped:
        lines.append(f"no small fix of {plan_.project} waits or is in a group")
    lines += [f"note: {one}" for one in plan_.unreadable]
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
    lines += [f"note: {one}" for one in plan_.unreadable]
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
           "CLAIMED", "BACK", "TAKEN_OFF", "BROKEN_REASONS", "WAITING", "IN_GROUP", "FIXED",
           "OFF", "FLOW", "NOTE_FILE", "Fix", "Claim", "Listing", "Changed", "Group",
           "Plan", "Made", "Making", "add", "take_off", "send_back", "read", "fold",
           "outcome", "plan", "make", "pass_due", "opening_unmet", "opened_fields",
           "commission_unmet", "broken_of", "broken_items", "broken_line",
           "tell_broken", "list_as_text", "list_data", "plan_as_text", "preview_slugs",
           "add_command", "file_of", "check_broken", "is_grouped"]
