"""The cloud as one of the places a build's whole check may run, in a project whose
`check_places` names it. One `CloudPlace` goes through one check command:

1. `read` reads the newest cloud request and does what `check_places.by_request` says of
   it: it waits for a session that may be going, records what it ended with, and ends
   the command with a result. A request that ended with none is a cut (`goes_on`), and the
   check comes back to weigh its places, as it does where there is nothing to wait for.
   While the remote can't be read a result may be there, so nothing is recorded. Changes
   not committed in the build's worktree hold back neither the wait nor the record beside
   a request that was sent (`cloud_send.Checked.read_build`); once it ended with no
   result they refuse the check as the build's gates do, its cut recorded first.
2. The check then asks its places (`checking._choose`). The cloud takes checks (`is_open`)
   unless the project's note says that it takes nothing now, or an earlier check of the
   project waits for a place in it (`check_line.FOR_CLOUD`). While the cloud takes
   checks, full or not, a check that may go there polls only the machines named ahead of
   it, in the machines' line, and the first place that is free takes the check (`keeps`),
   for up to the project's `cloud_check.full_wait_s`. That time counts on this module's
   clock from the first poll at which the check stays with the cloud and can't go there
   (`note_wait`): the cloud is full, an earlier check waits for the place, or another
   check has the turn. It starts anew once the check was sent there, and once the cloud
   was seen to take nothing. Past it the check says so once and every place that fits it
   is asked, the first that is free taking it; it keeps its ticket, its place in the
   line and its mark that it waits for the cloud too, and still goes there when a place
   there is its turn. The check goes to the cloud only when no earlier check waits for
   it: where the cloud has room then, it waits for the turn as before, and a try that
   finds the turn taken, or the cloud full after all, gives the turn back at once. A
   cloud that cut the check once is not asked while another place may take it
   (`check_places.Choice.cloud_waits`).
3. Where the cloud takes nothing, `go` comes back and the check waits for its machines, its
   ticket saying that it waits for the cloud too. Once the time to try again has come, the
   cloud takes checks again: the check goes back to the machines named ahead of it, and
   with no such ticket ahead of its own and nobody sending, it tries once more: its ticket
   takes no machine during the try, and what it took before after one more refusal. With
   no machine left it does the same with a ticket that takes none, until the cloud took
   nothing for `cloud_check.wait_s` (`end_if_over`).
4. A cloud that a person must fix first, or whose requests at the tip are used, is out for
   the rest of the command.
5. A request that was sent, or isn't there to send any more, and one that a person asked
   for meanwhile (`--again`), raise `checking.ReadAgain`: the check lets go of its machines, ticket
   and lane sessions, and starts at 1 again.

A plain check, with neither `--wait` nor `--if-due` (`sends` false), never sends. Beside a
request that a session may have been started for, it ends with what one read of the
request's branch says (`read_sent`), before any lock is taken: it records a result or a
cut that the read shows, and goes on to no other place. Else, where it
would go to the cloud, it records the request, or names the one that is there, and ends.
Once it waits for its machines it stays with them, and its ticket names the cloud never,
since it could not say whether the cloud takes checks again.

The check holds its build's lock through all of it. It holds no lock, turn, ticket or lane
session while it waits for a session's result.
"""

from __future__ import annotations

import time
from collections.abc import Callable, Mapping
from dataclasses import replace
from pathlib import Path

from . import check_line, check_places, checking, cloud_check, cloud_send, write
from . import settings as own
from . import state as states
from .errors import Locked, Refused, Unmet

#: A cloud that wasn't seen to take nothing for longer than this, in seconds, begins a new
#: row of refusals: a try after the last one may take a push up to its time limit.
ROW_GAP_S = 900.0
#: How long the project's `cloud_check.wait_s` and `full_wait_s` are kept before the
#: config is read again.
SETTINGS_KEPT_S = 15.0
#: The clock, which a test that fakes it patches.
_monotonic = time.monotonic


def read_sent(one: cloud_send.Checked) -> cloud_check.CloudChecked | None:
    """What a plain check ends with whose newest cloud request a session may have been
    started for and that has no recorded end: its branch is read once, and the result or the
    cut it shows recorded. None, with nothing read or recorded, for any other check. It takes
    no lock but the round's, and says a whole check on record first. Raises `Refused`
    for a build that can't be checked, and where the remote gives no answer."""
    state = one.read_log()
    request = one.newest(state)
    if request is None or cloud_check.result_of(state, one.stage, request) is not None:
        return None
    failed = found = None
    try:
        found = one.stand(state, request)
    except cloud_check.ReadFailed as exc:
        failed = exc
    step = check_places.by_request(state, one.stage, request, found, tip=one.look.tip,
                                   run=None)
    if step.act not in (check_places.WAITS, check_places.RECORDS):
        return None
    run = check_places.on_record(state, one.stage, name=one.name, tip=one.look.tip,
                                 settings=one.settings)
    if run is not None:
        one.say(_not_run(one, run).line)
    if found is None:
        raise Refused([Unmet(
            f"{request['branch']} could not be read: {' '.join(failed.argv)}: {failed.why}",
            f"fix what git says (the remote, or its sign-in), then {one.command}")])
    if step.act == check_places.RECORDS:
        done = one._record()
        if done is not None:
            cloud_send.Sessions(one.repo, one.env, one.say).remove(done.branch)
            # Read with no gate of the build: the result is on record, and changes not
            # committed refuse no read after it.
            state = write.look(one.where, wait_s=one.lock_wait_s, env=one.env).state
            return replace(done, sends=True, left=check_places.places_left(
                state, one.stage, name=one.name, settings=one.settings, tip=done.commit))
    limit_s = float(one.table()["wait_s"])
    why = f"no result yet, {found.passed_s:.0f} s of {limit_s:g} s passed"
    return cloud_check.CloudChecked(
        **one._base(), branch=str(request["branch"]), state=cloud_check.PENDING,
        request={**request, "repo": one.repo}, read=found.read, sends=True,
        why=(why, *([f"session: {found.session}"] if found.session else [])))


def _not_run(one: cloud_send.Checked, run: Mapping) -> checking.NotRun:
    return checking.NotRun(name=one.name, stage=one.stage, step=checking.CHECK,
                           commit=one.look.tip, run=dict(run))


class CloudPlace:
    """The cloud as a place of the check that `checked` sends (`cloud_send.Checked`, made
    `among_places`), whose machine ticket stands in the line at `lock_path`. `sends` says
    whether it may send, `standing` what its ticket adds of its run, `level` its build's
    level as its ticket carries it (`checking._LevelWatch`, None for none), and with
    `if_due` it yields at the start to a run on record at the tip. `goes_on` is called with
    what `read` recorded, or found recorded, of a request that ended with no result."""

    def __init__(self, checked: cloud_send.Checked, *, lock_path: Path, sends: bool,
                 if_due: bool = False, standing: Mapping | None = None,
                 level: checking._LevelWatch | None = None,
                 goes_on: Callable[[cloud_check.CloudChecked], None] = lambda _done: None
                 ) -> None:
        self.checked, self.lock_path, self.sends = checked, lock_path, sends
        self.standing, self.level = dict(standing or {}), level
        self._goes_on = goes_on
        #: The choice of the cloud alone, for the request a person asked for that has this
        #: line in the log.
        self._only: tuple[int, check_places.Choice] | None = None
        #: What the newest request says of the check, and the standing it was read from.
        self.step: check_places.CloudStep | None = None
        self._found: cloud_send.Standing | None = None
        self._if_due = if_due
        self._began_s = _monotonic()
        #: Why the cloud took nothing at this check's last try, and until when that holds
        #: here, also where the project's note could not be written.
        self._why, self._until_s = "", 0.0
        #: Whether it was seen to take nothing at the last look, when that row of refusals
        #: began and when it was seen last.
        self.takes_nothing = False
        self._row_s = self._seen_s = float("-inf")
        #: The project's `cloud_check` table as last read, and when.
        self._table: tuple[Mapping, float] | None = None
        self._said: set[str] = set()
        #: When this check began to stay with the cloud and could not go there, on this
        #: module's clock; and, once that lasted `full_wait_s`, the cloud's reason in the
        #: choice from then on, the machines named after it being asked too (`keeps`).
        self._kept_s: float | None = None
        self._full_why: str | None = None

    # -- the newest request ----------------------------------------------------------------

    def read(self) -> cloud_check.CloudChecked | None:
        """Go by the newest cloud request until the places are to be weighed (None), or the
        command ends with what this gives. Raises `checking._AlreadyChecked` for a whole
        check on record that the command ends with, and what a waiting check raises."""
        failing_s: float | None = None
        while True:
            try:
                done = self._read_once()
                failing_s = None
            except checking.ReadAgain:
                continue
            except (Locked, cloud_check.ReadFailed, cloud_check._ReadRefused) as exc:
                failing_s = _monotonic() if failing_s is None else failing_s
                self.checked._go_on_past(exc, _monotonic() - failing_s)
                continue
            if done is not None:
                done = self._ended(done)
                if done.state != cloud_check.UNFINISHED:
                    return done
                self._goes_on(done)
                continue
            if self.step is not None and self.step.act in (check_places.WEIGHS,
                                                           check_places.CLOUD_ONLY):
                return None

    def _ended(self, done: cloud_check.CloudChecked) -> cloud_check.CloudChecked:
        if done.ran is not None:
            # A result on record ends its session, whoever recorded it.
            cloud_send.Sessions(self.checked.repo, self.checked.env,
                                self.checked.say).remove(done.branch)
        return replace(done, sends=True, waited_s=_monotonic() - self._began_s)

    def _read_once(self) -> cloud_check.CloudChecked | None:
        """Read the newest request and act on it once; what the command ends with, or
        None, `step` saying what comes next."""
        one = self.checked
        self.step = None
        state = one.read_log(if_due=self._if_due)
        self._if_due = False
        request = one.newest(state)
        failed = found = None
        try:
            found = one.stand(state, request)
        except cloud_check.ReadFailed as exc:
            failed = exc
        run = check_places.on_record(state, one.stage, name=one.name, tip=one.look.tip,
                                     settings=one.settings)
        step = check_places.by_request(
            state, one.stage, request, found, tip=one.look.tip, run=run)
        if step.act == check_places.WAITS:
            if found is None:
                one.wait_on(state, request)
                raise failed
            one._join(found)
            one._pause(cloud_send.POLL_S)
            return None
        one._joined = None
        if step.act == check_places.RECORDS:
            return one._record()
        if step.act == check_places.ENDS:
            if found.ended["n"] != step.run["n"]:
                raise self._already(step.run)
            return one._ended(found)
        self.step, self._found = step, found
        return None

    def _already(self, run: Mapping) -> checking._AlreadyChecked:
        return checking._AlreadyChecked(_not_run(self.checked, run))

    def watch(self, state: states.State) -> None:
        """At a poll of a wait, from the round's `state`: raise `ReadAgain` where a person
        asked for a fresh session (`--again`) since the newest request was read."""
        if self.checked.look is None:
            return
        newest = self.checked.newest(state)
        seen = None if self.step is None or self.step.request is None else (
            self.step.request["n"])
        if (self.step is not None and newest is not None
                and newest.get(check_places.AGAIN) is True and newest["n"] != seen):
            raise checking.ReadAgain

    # -- the choice ------------------------------------------------------------------------

    def among(self, choice: check_places.Choice, state: states.State
              ) -> check_places.Choice:
        """The places the check may go to by what the newest request says: the cloud alone
        for a fresh session a person asked for; else `choice`, the cloud out of it where the
        tip's requests are used up."""
        if self.step.act == check_places.CLOUD_ONLY:
            n = self.step.request["n"]
            if self._only is None or self._only[0] != n:
                self._only = n, check_places.Choice(
                    check_places.Fitting((own.PLACE_CLOUD,)))
            return self._only[1]
        if self.step.used_up and choice.cloud:
            used = self.checked._used_up(state, self.checked._at_tip(state))
            choice.drop(own.PLACE_CLOUD, used.reason, cause=check_places.USED_UP)
        return choice

    def goes_first(self, choice: check_places.Choice) -> bool:
        """Whether a check with no ticket yet goes to the cloud once the machines named
        ahead of it were asked: the cloud takes checks. A plain check that no machine fits
        goes there anyway, since it only asks."""
        if not choice.cloud:
            return False
        return self.is_open(choice) or (not self.sends
                                        and not choice.takes(checking._monotonic()))

    def is_open(self, choice: check_places.Choice, ticket: Path | None = None) -> bool:
        """Whether the cloud takes checks and this one, whose line ticket is `ticket`, is
        the next to go there; else `choice` gets why not, said once for each reason."""
        if not choice.cloud or choice.cloud_waits(checking._monotonic()):
            return False
        noted = cloud_send.Sessions(self.checked.repo, self.checked.env).nothing_taken(
            wait_s=self._setting_s("wait_s"))
        if noted is None and self._until_s > _monotonic():
            noted = cloud_send.TakesNothing(self._why, self._until_s - _monotonic())
        self.takes_nothing = noted is not None
        if noted is not None:
            self._nothing(choice, noted)
            return False
        standing = {**self.standing, **({} if self.level is None else self.level.fields())}
        if check_line.ahead_for_cloud(self.lock_path, self.checked.repo, ticket,
                                      standing=standing) is not None:
            self._not_now(choice, "an earlier check waits for it to take checks again")
            return False
        return True

    def has_room(self) -> bool:
        """Whether the project may have one more session going now. The request's own
        branch, where one is recorded, does not count against it."""
        request = None if self.step is None else self.step.request
        branch = "" if request is None else str(request.get("branch") or "")
        return not self.checked._at_limit(branch)

    def stays(self, choice: check_places.Choice) -> bool:
        """Whether this check stays with the cloud, full or not: it may send, and the cloud
        takes checks, is not out and has not cut it once."""
        return (self.sends and choice.cloud and not self.takes_nothing
                and not choice.cloud_waits(checking._monotonic()))

    def keeps(self, choice: check_places.Choice) -> bool:
        """Whether the cloud still takes this check, full or not, so only the machines
        named ahead of it are asked: also while it is full, while the place that frees
        goes to an earlier check that waits for it, and while another check has the
        project's turn, until that has lasted `cloud_check.full_wait_s` (`note_wait`). A
        cloud that takes nothing, one that is out, or one that cut this check once does
        not keep it, nor one that had no place for it for that long: the machines named
        after it are asked, and the first place that is free takes the check. A plain
        check that only asks (`sends` false) is never kept."""
        return self.stays(choice) and self._full_why is None

    def note_wait(self, choice: check_places.Choice) -> None:
        """At a poll of the wait in the machines' line, after the check was offered to the
        cloud where it was next (`is_next`) and is still here: count how long it has stayed
        with the cloud (`stays`) and could not go there. Once that is the project's
        `cloud_check.full_wait_s`, read again as `wait_s` is, it says so once, and the
        cloud keeps it no longer (`keeps`); from then on the cloud's reason in `choice`
        says so. The time starts anew once the check was sent to the cloud, and once the
        cloud was seen to take nothing. A list with no machine after the cloud counts
        nothing."""
        left = choice.left
        if not self.stays(choice) or own.PLACE_CLOUD not in left or not left[
                left.index(own.PLACE_CLOUD) + 1:]:
            # With no machine named after the cloud there is nothing more to ask.
            return
        now_s = _monotonic()
        if self._kept_s is None:
            self._kept_s = now_s
        limit_s = self._setting_s("full_wait_s")
        if self._full_why is not None or now_s - self._kept_s < limit_s:
            return
        self._full_why = f"it had no place for this check for {limit_s:g} s"
        choice.said(own.PLACE_CLOUD, self._full_why)
        self.checked.say(f"{check_places.named(own.PLACE_CLOUD)} has had no place for this "
                         f"check for {limit_s:g} s, so the machines named after it are "
                         "asked too")

    def _wait_anew(self) -> None:
        """The time `note_wait` counts starts again at the next poll it counts."""
        self._kept_s = self._full_why = None

    def going(self) -> tuple[str, ...]:
        """The branches whose sessions count now, in order."""
        return cloud_send.Sessions(self.checked.repo, self.checked.env).going()

    def note_full(self, ticket: Path) -> None:
        """The cloud is full: give an idle booking away, no more often than
        `cloud_send.POLL_S`, and say how the cloud stands, once per change. A place that
        is free is not looked at."""
        request = None if self.step is None else self.step.request
        branch = "" if request is None else str(request.get("branch") or "")
        self.checked._give_idle_bookings(branch)
        self.checked._say_waiting(branch, self._ahead(ticket))

    def _ahead(self, ticket: Path) -> int:
        """How many live checks of this project wait for the cloud ahead of `ticket`."""
        now_s = time.time()
        every = check_line.tickets(self.lock_path)
        mine = next((one for one in every if one.path == ticket), None)
        if mine is None:
            return 0
        return sum(1 for one in every
                   if one.fields.get(check_line.FOR_CLOUD) is True
                   and one.fields.get("repo") == self.checked.repo
                   and check_line.order(one) < check_line.order(mine)
                   and not one.dead and not one.stale(now_s))

    def is_next(self, choice: check_places.Choice, ticket: Path) -> bool:
        """Whether a check that waits for its machines tries the cloud now: it may send,
        the cloud is open to it and has room, and nobody has the project's turn or waits
        for it."""
        if not self.sends or not self.is_open(choice, ticket) or not self.has_room():
            return False
        turn = cloud_send.turn_lock(self.checked.repo, self.checked.env)
        return check_line.holder(turn) is None and all(
            one.dead for one in check_line.tickets(turn))

    def go(self, choice: check_places.Choice, ticket: Path, *, wait: bool,
           tag: str | None = None) -> None:
        """Send the check to the cloud, its `ticket` taking no machine meanwhile, while it
        is the wait's own by its tag `tag` (`check_line.own_ticket`). Returns
        where the cloud takes nothing now, where it is full (`NoRoom`, and nothing was
        recorded unless a place had looked free), with `wait` false where another check
        has the turn, or where the cloud is out for the rest of the command
        (`Choice.drop`). Raises `ReadAgain` once the request is to be read again, or ended
        with a request a plain check recorded; `checking._AlreadyChecked` where a whole
        check is on record, with nothing asked or sent; and what `cloud_send.Checked.offer`
        raises."""
        if self.step.run is not None:
            raise self._already(self.step.run)
        if self.sends and not self.has_room():
            return
        check_line.rewrite_takes(self.lock_path, ticket, (), tag=tag)
        one = self.checked
        try:
            if self.sends:
                one.cloud()
            request = self.step.request
            made = request is None
            if made:
                if self.sends and not self.has_room():
                    return
                request = one.ask(self._found, most=cloud_send.REQUESTS_MAX)
                if request is None:
                    raise checking.ReadAgain
                self.step = check_places.CloudStep(self.step.act, request)
            if not self.sends:
                raise checking.ReadAgain(self._asked(request, made=made))
            found = one.offer(request, wait=wait)
        except cloud_send.TurnTaken:
            self._not_now(choice, "another check of the project is being sent to it")
            return
        except (cloud_send.NeedsPerson, cloud_send.RequestsUsed) as exc:
            [unmet] = exc.unmet
            choice.drop(own.PLACE_CLOUD, unmet.reason, fix=unmet.fix,
                        cause=(check_places.USED_UP
                               if isinstance(exc, cloud_send.RequestsUsed)
                               else check_places.NEEDS_PERSON))
            one.say(f"passed over {check_places.named(own.PLACE_CLOUD)}: {unmet.reason}")
            return
        except (Locked, cloud_check.ReadFailed) as exc:
            found = cloud_send.TakesNothing(cloud_send._line(exc), cloud_send.POLL_S)
        if isinstance(found, cloud_send.NoRoom):
            return
        if found is None:
            self._wait_anew()
            raise checking.ReadAgain
        self._why, self._until_s = found.why, _monotonic() + found.left_s
        self.takes_nothing = True
        check_line.rewrite_takes(self.lock_path, ticket, (), for_cloud=self.sends, tag=tag)
        self._nothing(choice, found)

    def _asked(self, request: Mapping, *, made: bool) -> cloud_check.CloudChecked:
        """What a plain check ends with that chose the cloud: its request, `made` now or
        there before."""
        one = self.checked
        return self._ended(cloud_check.CloudChecked(
            **one._base(), branch=str(request["branch"]),
            state=cloud_check.ASKED if made else cloud_check.PENDING,
            request={**request, "repo": one.repo},
            why=() if made else (f"request {request['n']} is asked for already and not "
                                 "sent yet",)))

    def end_if_over(self) -> None:
        """For a check with no machine left: raise `cloud_send.NoResult` once the cloud took
        nothing for the project's `cloud_check.wait_s`."""
        wait_s = self._setting_s("wait_s")
        if self.takes_nothing and _monotonic() - self._row_s >= wait_s:
            raise cloud_send.NoResult(
                f"the cloud took nothing for {wait_s:g} s, and no other place is left to "
                f"start this check: {self._why}",
                f"{self.checked.command} --wait tries again")

    # -- what it keeps ---------------------------------------------------------------------

    def _setting_s(self, key: str) -> float:
        """The project's `cloud_check.<key>`, a number of seconds, read again once it was
        kept for `SETTINGS_KEPT_S`."""
        now_s = _monotonic()
        if self._table is None or now_s - self._table[1] >= SETTINGS_KEPT_S:
            self._table = self.checked.table(), now_s
        return float(self._table[0][key])

    def _nothing(self, choice: check_places.Choice, found: cloud_send.TakesNothing) -> None:
        self._wait_anew()
        now_s = _monotonic()
        if now_s - self._seen_s > ROW_GAP_S:
            self._row_s = now_s
        self._seen_s, self._why = now_s, found.why
        self._not_now(choice, f"it takes nothing now: {found.why}",
                      f"; to be tried again in {found.left_s:.0f} s")

    def _not_now(self, choice: check_places.Choice, why: str, more: str = "") -> None:
        choice.said(own.PLACE_CLOUD, why if self._full_why is None else self._full_why)
        if why not in self._said:
            self._said.add(why)
            self.checked.say(f"passed over {check_places.named(own.PLACE_CLOUD)} for now: "
                             f"{why}{more}")


__all__ = [
    # keep-sorted start
    "CloudPlace",
    "ROW_GAP_S",
    "SETTINGS_KEPT_S",
    "read_sent",
    # keep-sorted end
]
