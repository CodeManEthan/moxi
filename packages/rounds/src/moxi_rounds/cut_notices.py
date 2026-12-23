"""Who is told of a check that a place cut, in a project that names its check places
(`check_places`). Two notices, each sent once through comms' teller under the send-only
name `rounds`, by its key:

- **The build's lead** (`leads.of`), of a check that passed at a tip where an earlier run of
  it, scoped or full, gave no result for a cause that may be the build's own: any but a lane
  lost mid-run and a cloud session that sent no result or none that can be used
  (`ELSEWHERE`). A test that hangs now and then must not land unseen. Once for each build and
  tip. It holds nothing up.
- **The queue's owner** (comms' `queue_owner`), of a place that lost a check (those
  `ELSEWHERE` causes) or that a check passed over for something a person must fix: a cloud
  that can't be sent a check, and a listed lane whose machine can't be used. Once a day (UTC)
  for each project, place and cause, whichever build met it first. A place that is only busy,
  asleep or out of reach, that the build's pick rules out, or that stands behind another is
  told to nobody. With no owner named nothing is sent, and no day's key is spent.

`Notices` sends both from the round's log and what the check's `check_places.Choice` found.
A check calls it between two places and at its end; `finishing.finish` and `joining.join`
call it once the build finished or joined, so a green whose process ended before its notice
is told by whoever reads it next. Each calls it with no lock, line ticket or ticket of the
quiet gate held. What can't be read or sent is said and passed over: it never changes what a
check, a finish or a join does. The notice timer tries again what comms couldn't take
(`retry`). Where no project sets `check_places` nothing is read or sent, and with comms
missing nothing is said.
"""

from __future__ import annotations

import time
from collections.abc import Callable, Iterable, Iterator, Mapping
from typing import Any

from . import builds, check_line, check_places, checking, cloud_check, folders, leads
from . import log, telling, write
from . import settings as own
from . import state as states
from .errors import RoundsError, UnfencedTest

#: The first segment of both notices' teller keys, and the second of each.
KEY = "check-cut"
LEAD = "lead"
OWNER = "owner"
#: The causes of a cut that are its place's and not the build's: the owner's to hear.
ELSEWHERE = (cloud_check.DEAD, cloud_check.LOST, cloud_check.UNUSABLE)
#: How long a cut on record is still told to the owner, and comms tries to send a notice.
DAY_S = 86400.0


def green_after_cut(state: states.State, stage: str) -> Iterator[tuple[str, list[dict]]]:
    """Each tip of the stage's current build whose check passed (`checking.deciding`) after
    runs that gave no result for a cause the lead hears of, with those cuts, oldest first."""
    by_tip: dict[str, list[dict]] = {}
    for cut in cloud_check.cuts(state, stage):
        if cloud_check.cut_cause(cut) not in ELSEWHERE:
            by_tip.setdefault(str(cut.get("commit")), []).append(cut)
    for tip, cuts in by_tip.items():
        run = checking.deciding(state, stage, tip=tip)
        if run is not None and run.get("exit_code") == 0:
            before = [one for one in cuts if one["n"] < run["n"]]
            if before:
                yield tip, before


def lead_text(name: str, stage: str, tip: str, cuts: Iterable[Mapping]) -> str:
    """The lead's notice of `stage`'s check that passed at `tip` after `cuts`."""
    each = "; ".join(
        ("the full check on " if one.get("full") is True else "")
        + f"{check_places.named(cloud_check.cut_place(one))}: {check_places.cut_words([one])}"
        for one in cuts)
    return (f"{name} {stage}: its check passed at {tip[:12]}, but only after a run that gave "
            f"no result. {each}. A test that hangs or uses too much now and then passes when "
            "it is run again, so look at what ended that run. Nothing waits for you.")


def _cut_fix(cut: Mapping, repo: str) -> str:
    """What the owner does about a place that lost a check, by the cause of its `cut`."""
    cause = cloud_check.cut_cause(cut)
    if cause == cloud_check.LOST:
        return ("See that the machine answers and stays up: moxi machines check "
                f"{cloud_check.cut_place(cut)}")
    task = f"what the cloud task of [projects.{repo}.cloud_check] is told to do"
    if cause == cloud_check.DEAD:
        return f"Look at that session, and at {task}"
    return f"Look at what the session left on that branch, and at {task}"


def cut_text(name: str, stage: str, repo: str, cut: Mapping) -> str:
    """The owner's notice of a place of the project `repo` that lost a check."""
    place = check_places.named(cloud_check.cut_place(cut))
    return (f"A check place of {repo} lost a check: {place} gave no result to {name} {stage} "
            f"at {str(cut.get('commit'))[:12]}: {check_places.cut_words([cut])}. "
            f"{_cut_fix(cut, repo)}. Said once a day for each place and cause.")


def fault_text(name: str, stage: str, repo: str, found: check_places.PassedOver) -> str:
    """The owner's notice of a place of the project `repo` that a person must fix."""
    return (f"A check place of {repo} needs a person: checks pass over "
            f"{check_places.named(found.place)}, {name} {stage} just now: {found.why}. "
            f"To fix it: {found.fix}. Said once a day for each place and cause.")


class Notices:
    """The two notices of one command about the build of `stage` in the round `name`.
    `say` gets a line where one could not be read or sent. `choices` are the check's places,
    as they stand when `send` is called."""

    def __init__(self, name: str, stage: str, *, settings, wait_s: float = write.WAIT_S,
                 env=None, say: Callable[[str], None] | None = None) -> None:
        self.name, self.stage, self.settings = name, stage, settings
        self.wait_s, self.env = wait_s, env
        self.say = say or (lambda _line: None)
        self.choices: tuple[check_places.Choice | None, ...] = ()
        self._comms: tuple[Any | None, int] | None = None
        #: The keys this command handed to comms, which it doesn't ask of it again.
        self._told: set[tuple[str, ...]] = set()

    def send(self) -> None:
        """Send what is owed now. The caller holds no lock and no ticket."""
        if not check_places.any_order(self.settings):
            return
        try:
            self._send()
        except UnfencedTest:
            raise
        except Exception as exc:  # noqa: BLE001  (a notice never changes what it is of)
            self.say(f"who is told of a cut check could not be told: {exc}")

    def _send(self) -> None:
        try:
            project, slug = folders.split(self.name)
            home = folders.home(project, self.settings)
        except RoundsError:  # no such round: the command it is of says so itself
            return
        state = write.look(write.Where(home.project, home.rounds_dir, slug),
                           wait_s=self.wait_s, env=self.env).state
        build = builds.current(state, self.stage)
        if build is None or check_places.order(self.settings, build.repo) is None:
            return
        name = f"{home.project}/{slug}"
        lead = leads.of(state, home.lead)
        if lead is not None:
            for tip, cuts in green_after_cut(state, self.stage):
                self._tell_lead(lead["name"], name, build, tip, cuts)
        self._tell_owner(name, build.repo, state)

    def _tell_lead(self, lead: str, name: str, build: builds.Build, tip: str,
                   cuts: list[dict]) -> None:
        self._tell((KEY, LEAD, name, self.stage, str(build.n), tip), [lead],
                   lead_text(name, self.stage, tip, cuts),
                   fields={"round_name": name, "stage": self.stage, "tip": tip},
                   heads_up=f"check of {name} {self.stage} passed after a cut run")

    def _tell_owner(self, name: str, repo: str, state: states.State) -> None:
        now_s = time.time()
        owed: dict[tuple[str, ...], str] = {}
        for cut in cloud_check.cuts(state, self.stage):
            at = str(cut.get("at"))
            at_s = check_line.seconds(at)
            cause = cloud_check.cut_cause(cut)
            if cause in ELSEWHERE and at_s is not None and now_s - at_s < DAY_S:
                owed.setdefault((KEY, OWNER, repo, cloud_check.cut_place(cut), cause,
                                 _day(at)), cut_text(name, self.stage, repo, cut))
        for choice in self.choices:
            for one in () if choice is None else choice.for_a_person():
                owed.setdefault((KEY, OWNER, repo, one.place, check_places.NEEDS_PERSON,
                                 _day(log.stamp(now_s))),
                                fault_text(name, self.stage, repo, one))
        if not owed:
            return
        comms, _interface = self._loaded()
        if comms is None or not comms.queue_owner():
            return
        for key, text in owed.items():
            self._tell(key, [], text, to_queue_owner=True, split=True,
                       fields={"repo": repo, "place": key[3], "cause": key[4]})

    def _tell(self, key: tuple[str, ...], to: list[str], text: str, *,
              heads_up: str | None = None, **options) -> None:
        if key in self._told:
            return
        comms, interface = self._loaded()
        if comms is None:
            return
        if heads_up is not None and interface >= telling.HEADS_UP_INTERFACE:
            options["heads_up"] = heads_up
        comms.tell(telling.MODULE, telling.SENDER, key, to, text, retry_reserved=True,
                   bound_s=DAY_S, **options)
        self._told.add(key)

    def _loaded(self) -> tuple[Any | None, int]:
        if self._comms is None:
            self._comms = telling.comms_at()
        return self._comms


def _day(stamp: str) -> str:
    """The UTC day of a stored stamp."""
    return stamp.partition("T")[0]


def retry(comms: Any) -> None:
    """Try again each of these notices comms couldn't take yet."""
    comms.retry_told(telling.MODULE, prefix=(KEY,))


__all__ = ["DAY_S", "ELSEWHERE", "KEY", "LEAD", "Notices", "OWNER", "cut_text",
           "fault_text", "green_after_cut", "lead_text", "retry"]
