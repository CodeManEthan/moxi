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

**What every cloud sender shares.** A kind of send (`SendKind`) names what a sender
records, reads, counts and says: the check's is `CHECK`, which `cloud_send` sends. The
steps below take the kind as an argument, so a request is read by the records of its own
kind only: its sends (`sends`), whether one was sent and has no end (`sent_unended`),
the refusals in a row (`refused_since`), its state (`standing`), the request a booking
names (`request_numbered`) and whether nothing is going for that booking
(`idle_under_lock`). A booking that names a line of the log holding no request of its
kind is never given away. What a start's answer means (`judge`, `Answer`) and the note
that the cloud takes nothing now (`TakesNothing`) are the same for every kind.
"""

from __future__ import annotations

import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace
from pathlib import Path
from typing import TYPE_CHECKING

from . import (builds, check_line, check_places, checking, cloud_check, cloud_split, folders,
               write)
from . import settings as own
from . import state as states
from .errors import Locked, Refused, RoundsError, UnfencedTest, Unmet

if TYPE_CHECKING:
    from . import cloud_send

#: A cloud that wasn't seen to take nothing for longer than this, in seconds, begins a new
#: row of refusals: a try after the last one may take a push up to its time limit.
ROW_GAP_S = 900.0
#: How long the project's `cloud_check.wait_s` and `full_wait_s` are kept before the
#: config is read again.
SETTINGS_KEPT_S = 15.0
#: The clock, which a test that fakes it patches.
_monotonic = time.monotonic


# -- what every cloud sender shares ------------------------------------------------------------

@dataclass(frozen=True)
class SendKind:
    """What a cloud sender sends, by the names its records, settings and words use, so the
    shared steps below read a send of one kind and never another's.

    `word` names the kind in its words of advice (`checks` is its plural) and is the word
    of its ticket at the quiet gate (`quiet.enter`). `requested`, `sending` and `sent` are
    the types of its records: a request, a send about to be made, and what became of it.
    `table` is the name of its settings table and `settings_of` reads that table for a
    project with every key it leaves out as its default; `sessions_dir` is the folder, in
    rounds' state folder, of each project's count of its sessions; `command` its command,
    with `{name}` and `{stage}` in it. `result_of` gives what ended a request, None while
    it is open, and `read` reads a request's branch (`cloud_check.Read`). `also` names
    the other types of record that are a request of the kind: the check's request run in
    two parts (`cloud_check.SPLIT_REQUESTED`)."""

    word: str
    requested: str
    sending: str
    sent: str
    table: str
    sessions_dir: str
    command: str
    settings_of: Callable[[object, str], dict]
    result_of: Callable[[states.State, str, Mapping], dict | None]
    read: Callable[..., cloud_check.Read]
    also: tuple[str, ...] = ()

    @property
    def words(self) -> str:
        """The plural of `word`."""
        return f"{self.word}s"

    def command_of(self, name: str, stage: str) -> str:
        """The kind's command for the build of `stage` in the round `name`."""
        return self.command.format(name=name, stage=stage)


def _read_check(worktree: Path, request: Mapping, *, remote: str,
                within_s: float | None = None) -> cloud_check.Read:
    """What the branch of the check's `request` holds (`cloud_check.read_result`)."""
    return cloud_check.read_result(worktree, remote=remote, branch=str(request["branch"]),
                                   tip=str(request["commit"]),
                                   base=str(request["merge_base"]), within_s=within_s)


#: A build's whole check, sent by `cloud_send`.
CHECK = SendKind(word="check", requested=cloud_check.REQUESTED, sending="check.sending",
                 sent="check.sent", table="cloud_check", sessions_dir="cloud-sessions",
                 command="moxi rounds check {name} {stage}", settings_of=own.cloud_check,
                 result_of=cloud_check.result_of, read=_read_check,
                 also=(cloud_check.SPLIT_REQUESTED,))

#: What became of a send: a session started, one may have, or none did.
STARTED = "started"
UNCLEAR = "unclear"
REFUSED = "refused"
#: The states of a request.
NONE = "none"
DONE = "done"
ANSWERED = "answered"
RUNNING = "running"
DEAD = cloud_check.DEAD
UNSENT = "unsent"
#: The HTTP statuses that say to try again later.
LATER = (429, 503)
#: The most characters of git's words, or of a start's, a record keeps.
SAID_CHARS = 300


@dataclass(frozen=True)
class Standing:
    """Where a request stands: its `state`, the `request`, what `ended` it (`done`), what
    its branch held (`read`, None when it wasn't read), its newest send (`sending`) and the
    record of what became of it (`sent`), and for `running` and `dead` the record its time
    counts from (`since`) and how long that was ago (`passed_s`)."""

    state: str
    request: Mapping | None = None
    ended: Mapping | None = None
    read: cloud_check.Read | None = None
    sending: Mapping | None = None
    sent: Mapping | None = None
    since: Mapping | None = None
    passed_s: float = 0.0

    @property
    def session(self) -> str | None:
        """The link of the session its newest send started, or None."""
        link = None if self.sent is None else self.sent.get("session")
        return link if isinstance(link, str) and link else None


def sends(state: states.State, stage: str, request: Mapping, *,
          kind: SendKind) -> list[tuple[dict, dict | None]]:
    """Every send of `request`, a request of `kind`, on record, oldest first: each record
    of `kind.sending` with the `kind.sent` that says what became of it, None while nothing
    does. A refusal never hides a later record that a session was started, or may have
    been. A request run in two parts has no send of its own: its sends are its parts',
    those of part 1/2 and then of 2/2, so whoever asks whether it was sent asks of them."""
    if cloud_check.is_split(request) and "part" not in request:
        return [one for part in cloud_split.parts_of(request)
                for one in sends(state, stage, cloud_split.as_part(request, part), kind=kind)]
    build = builds.current(state, stage)
    if build is None:
        return []
    found: list[tuple[dict, dict | None]] = []
    for event in state.history:
        if (event["n"] <= max(build.n, request["n"]) or event.get("stage") != stage
                or event.get("branch") != request.get("branch")):
            continue
        if event["type"] == kind.sending:
            found.append((event, None))
        elif event["type"] == kind.sent and found:
            sending, sent = found[-1]
            if sent is None or (sent.get("outcome") == REFUSED
                                and event.get("outcome") != REFUSED):
                found[-1] = (sending, event)
    return found


def sent_unended(state: states.State, stage: str, request: Mapping, *,
                 kind: SendKind) -> bool:
    """Whether `request` was sent, or may have been, by the log, and has no recorded end: a
    send of it on record that was not refused, with an outcome or none yet, and nothing
    that ended it (`kind.result_of`)."""
    return kind.result_of(state, stage, request) is None and any(
        sent is None or sent.get("outcome") != REFUSED
        for _sending, sent in sends(state, stage, request, kind=kind))


def refused_since(state: states.State, stage: str, request: Mapping, *, wait_s: float,
                  kind: SendKind) -> dict | None:
    """The first of the refusals in a row that the sends of `request` end with, or None
    when its newest send was not refused. Only a refusal rounds tries again by itself
    (`retry`) counts, and one more than `wait_s` before the next is no part of the row, so
    an old refusal never cuts a new row short."""
    first = later_s = None
    for _sending, sent in reversed(sends(state, stage, request, kind=kind)):
        if sent is None or sent.get("outcome") != REFUSED or sent.get("retry") is not True:
            break
        at_s = check_line.seconds(sent.get("at"))
        if later_s is not None and at_s is not None and later_s - at_s > wait_s:
            break
        first, later_s = sent, at_s
    return first


def standing(state: states.State, stage: str, request: Mapping | None,
             read: cloud_check.Read | None, *, wait_s: float,
             passed_s: Callable[[Mapping], float], kind: SendKind) -> Standing:
    """The state of `request`, a request of `kind`, by the log folded in `state` and what
    its branch held (`read`), as `cloud_send`'s docstring says; `passed_s` gives the
    seconds since a record and `wait_s` is how long a session is waited for. With no
    request it is `none`. A request that is done needs no `read`."""
    if request is None:
        return Standing(NONE)
    ended = kind.result_of(state, stage, request)
    made = sends(state, stage, request, kind=kind)
    sending, sent = made[-1] if made else (None, None)
    base = {"request": request, "read": read, "sending": sending, "sent": sent}
    if ended is not None:
        return Standing(DONE, ended=ended, **base)
    if read is None:
        raise ValueError("a request with no result on record needs its branch read")
    if read.state == cloud_check.RESULT:
        return Standing(ANSWERED, **base)
    if read.state == cloud_check.UNUSABLE:
        return Standing(cloud_check.UNUSABLE, **base)
    # A send that started a session, or may have, whatever came after it on record.
    going = [one for one, end in made if end is not None and end.get("outcome") != REFUSED]
    if going:
        since = going[-1]
    elif read.head is None:
        return Standing(UNSENT, **base)
    elif read.head not in {one.get("push_commit") for one, _end in made}:
        since = request
    elif sent is not None:
        return Standing(UNSENT, **base)
    else:
        since = sending
    passed = passed_s(since)
    return Standing(RUNNING if passed < wait_s else DEAD, since=since, passed_s=passed,
                    **base)


def request_numbered(state: states.State, stage: str, n: object, *,
                     kind: SendKind) -> dict | None:
    """The request of `kind` (`kind.requested`, or a type of `kind.also`) of `stage`
    numbered `n`, or None, also
    where that line of the log is a record of another kind. It may belong to an older
    build: a row names its own request, which need not be the newest of the build."""
    if isinstance(n, bool) or not isinstance(n, int):
        return None
    for event in state.history:
        if (event["n"] == n and event["type"] in (kind.requested, *kind.also)
                and event.get("stage") == stage):
            return event
    return None


def idle_under_lock(named: Mapping, *, kind: SendKind, settings, worktree: Path | None,
                    table: Callable[[], Mapping], passed_s: Callable[[Mapping], float],
                    env=None,
                    within_s: Callable[[], float | None] = lambda: None) -> bool:
    """Whether nothing is going for the request `named`, a row of the count of `kind`'s
    sessions, by `standing` of that kind, read while the caller holds the request's lock.
    True when that is `unsent`, `done` or `answered`. Anything else, a line of the log that
    is no request of `kind`, and a round, a log or a build that can't be read, leaves the
    row, as does a branch with no `worktree` to read it from. `table` gives the kind's
    settings of the project now. A read of the remote gets what `within_s` gives as it
    starts, in seconds (with None `cloud_check.FETCH_TIMEOUT_S` a call), and raises
    `cloud_check.ReadFailed` where it gets no answer in that time.

    A row of a request run in two parts names its `part`, and is judged by that part's
    branch alone (`cloud_split.as_part`), whatever its peer does or the pair came to:
    nothing is going for it once its branch holds a result, usable or not, or it is
    unsent and nothing will send it any more, since the pair is on record, a newer
    request is, or its deadline passed. An unsent part of an open pair keeps its place
    for the sender's resume, and one whose session may be going keeps it until its own
    end or its lease. A row that names a part under the line of the ordinary request a
    split was recorded over is that split's (`cloud_split.pair_over`). A row of such a
    request that names no part stays."""

    try:
        project, slug = folders.split(str(named["round"]))
        home = folders.home(project, settings)
        view = write.look(write.Where(home.project, home.rounds_dir, slug), wait_s=0, env=env)
        stage = str(named["stage"])
        request = request_numbered(view.state, stage, named["n"], kind=kind)
        if request is None:
            return False
        if not cloud_check.is_split(request) and named.get("part") in cloud_split.PARTS:
            # Booked for a pair before the split was recorded over this request.
            request = cloud_split.pair_over(view.state, stage, request) or request
        if cloud_check.is_split(request):
            return _part_idle(view.state, stage, request, named, kind=kind,
                              worktree=worktree, table=table, passed_s=passed_s,
                              within_s=within_s)
        if kind.result_of(view.state, stage, request) is None:
            if worktree is None:
                return False
            read = kind.read(worktree, request, remote=str(table()["remote"]),
                             within_s=within_s())
        else:
            read = None
        found = standing(view.state, stage, request, read, wait_s=float(table()["wait_s"]),
                         passed_s=passed_s, kind=kind)
    except UnfencedTest:
        raise
    except cloud_check.ReadFailed:
        raise
    except (RoundsError, OSError, ValueError, KeyError):
        return False
    return found.state in {UNSENT, DONE, ANSWERED}


def _part_idle(state: states.State, stage: str, request: Mapping, named: Mapping, *,
               kind: SendKind, worktree: Path | None, table: Callable[[], Mapping],
               passed_s: Callable[[Mapping], float],
               within_s: Callable[[], float | None]) -> bool:
    """Whether nothing is going for the part the row `named` names of the split
    `request`, as `idle_under_lock` says."""
    part = next((one for one in cloud_split.parts_of(request)
                 if one["part"] == named.get("part")), None)
    if part is None or worktree is None:
        return False
    read = cloud_split.read_part(worktree, request, part, remote=str(table()["remote"]),
                                 within_s=within_s(),
                                 seeds=cloud_split.seeds_of(state, request, part))
    view = cloud_split.as_part(request, part)
    found = standing(state, stage, view, read, wait_s=float(table()["wait_s"]),
                     passed_s=passed_s, kind=kind)
    if found.state in {ANSWERED, cloud_check.UNUSABLE}:
        return True
    if found.state != UNSENT:
        return False
    newest = cloud_check.requests(state, stage)
    deadline_s = check_line.seconds(request.get("deadline"))
    return (kind.result_of(state, stage, request) is not None
            or (newest[-1]["n"] if newest else None) != request["n"]
            or (deadline_s is not None and time.time() >= deadline_s))


@dataclass(frozen=True)
class TakesNothing:
    """That the project's cloud takes nothing of a kind now: `why`, and the seconds until it
    is to be tried again (`left_s`)."""

    why: str
    left_s: float


@dataclass(frozen=True)
class Answer:
    """What a try ended with: the `outcome` for the record, the `session`'s link, and `why`
    in a line. Of a refusal, `later` says it is worth trying again by itself, after
    `retry_after_s` where the service said so, and `fix` what a person must do where it is
    not; `theirs` that someone else's commit was on the branch."""

    outcome: str
    session: str | None = None
    why: str | None = None
    later: bool = False
    retry_after_s: int | None = None
    fix: str | None = None
    theirs: bool = False

    @property
    def retry(self) -> bool | None:
        """Of a refusal, whether rounds tries it again by itself (true) or a person must
        fix it (false); None for any other outcome, and where someone else sent it."""
        return self.later if self.outcome == REFUSED and not self.theirs else None


def one_line(text: object) -> str:
    """`text` as one line a record can hold (`cloud_check.storable`)."""
    said = " ".join(cloud_check.storable(str(text or "")).split())
    return said if len(said) <= SAID_CHARS else said[:SAID_CHARS].rstrip() + "..."


def judge(started) -> Answer:
    """What a start's answer (`moxi_cloud.api.Started`) means. Only one that says no
    session was started is a refusal; whatever isn't known is `unclear`."""
    why = one_line(started.refused) or None
    if started.ok and started.session:
        return Answer(STARTED, session=one_line(started.session))
    if started.ready is False:
        return Answer(REFUSED, why=why, fix="fix what cloud says")
    if started.sent is False:
        return Answer(REFUSED, why=why, later=True)
    status = started.status
    if status in LATER:
        return Answer(REFUSED, why=why, later=True, retry_after_s=started.retry_after_s)
    if isinstance(status, int) and 300 <= status < 500:
        return Answer(REFUSED, why=why, fix="fix the cloud task, its URL or its token as "
                      "the answer says")
    return Answer(UNCLEAR, why=why or "the service gave no answer that names a session")


def read_sent(one: cloud_send.Checked) -> cloud_check.CloudChecked | None:
    """What a plain check ends with whose newest cloud request a session may have been
    started for and that has no recorded end: its branch is read once, and the result or the
    cut it shows recorded. None, with nothing read or recorded, for any other check. It takes
    no lock but the round's, and says a whole check on record first. Raises `Refused`
    for a build that can't be checked, and where the remote gives no answer."""
    from . import cloud_send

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
        self._found: Standing | None = None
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
        from . import cloud_send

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
            one._pause(cloud_check.POLL_S)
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
        from . import cloud_send

        if not choice.cloud or choice.cloud_waits(checking._monotonic()):
            return False
        noted = cloud_send.Sessions(self.checked.repo, self.checked.env).nothing_taken(
            wait_s=self._setting_s("wait_s"))
        if noted is None and self._until_s > _monotonic():
            noted = TakesNothing(self._why, self._until_s - _monotonic())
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
        branch, where one is recorded, does not count against it, and a request run in
        two parts needs no more room: its parts were booked their places together, and
        the sender sends a part only while its place is still its own."""
        request = None if self.step is None else self.step.request
        if request is not None and cloud_check.is_split(request):
            return True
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
        from . import cloud_send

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
        from . import cloud_send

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
        from . import cloud_send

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
            found = TakesNothing(one_line(exc), cloud_check.POLL_S)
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
        from . import cloud_send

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

    def _nothing(self, choice: check_places.Choice, found: TakesNothing) -> None:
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
    "ANSWERED",
    "Answer",
    "CHECK",
    "CloudPlace",
    "DEAD",
    "DONE",
    "LATER",
    "NONE",
    "REFUSED",
    "ROW_GAP_S",
    "RUNNING",
    "SAID_CHARS",
    "SETTINGS_KEPT_S",
    "STARTED",
    "SendKind",
    "Standing",
    "TakesNothing",
    "UNCLEAR",
    "UNSENT",
    "idle_under_lock",
    "judge",
    "one_line",
    "read_sent",
    "refused_since",
    "request_numbered",
    "sends",
    "sent_unended",
    "standing",
    # keep-sorted end
]
