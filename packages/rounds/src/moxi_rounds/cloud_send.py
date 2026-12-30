"""Sending a queue project's check to a cloud session (`cloud_check.start` set): one
waiting `moxi rounds check` pushes the tip's code, starts the project's cloud task on it,
waits for the result and records it. `cloud_check` holds the request, the read of a
result and its judgment, and `cloud_place` what every cloud sender shares: the check is
one kind of send (`cloud_place.CHECK`), and what this module records, counts, reads and
says is named by that kind.

**What is on record.** A send is written before it can matter: `check.sending`
(`SENDING`) before the push, and `check.sent` (`SENT`) after the start, with its
`outcome`: `started`, `unclear` (a session may have started) or `refused` (none did, and
its `retry` says whether rounds tries again by itself).
Both name their request by its `branch`. One request starts at most one session, so a
send that started one, or may have, is never made again for that request.

**A request's state** (`standing`) is read from the round's log, then from its branch, the
first of these that fits:

- `done`: its result is on record;
- `answered`: the branch holds a usable result, whoever pushed it and however late;
- `unusable`: the branch holds something that is neither the tip's code nor a usable
  result;
- `running`: a session may be going. A send started one or may have; or the newest send has
  no outcome and the branch is there; or the branch is there at a commit no send of this
  request pushed, so someone else sent it. And less than `cloud_check.wait_s` has passed
  since that send, or since the request where someone else sent it;
- `dead`: the same, with `wait_s` passed;
- `unsent`: anything else. Nothing was sent, the newest send was refused, or it has no
  outcome and no branch, where nothing was started, since the push comes first.

**A try** (`send_once`), with the request's lock held (`request_lock`):

1. The state is read again. A request that is no longer the newest at the tip, or is
   anything but `unsent`, is left alone.
2. The commit to push has the tip's tree and the tip as its one parent, and a message no CI
   runs on; a request sent before keeps the commit of its first send.
3. The session is counted (`Sessions`), and `check.sending` appended.
4. The commit is pushed to the request's branch, never forced, with `cloud_check.push_env`
   set for that push alone; no tag and no submodule goes with it, whatever git's config
   says. A branch already there at that commit is not pushed again.
   After a push git ended with a failure the remote says what it holds: that commit, so
   the push arrived; another commit, so someone else sent it and nothing is started; or no
   branch, so the push is made once more, and its second failure is a refusal by git or a
   hook. A push cut at `checking.PUSH_TIMEOUT_S`, or a remote that gives no answer, is
   worth trying again.
5. The log is read once more, under the round's lock (`_still_mine`): the request is still
   the newest, and its sends on record are the ones step 1 read and then this one, with no
   outcome. Else nothing is started and the state is read again. A lock that is held is
   asked for until `wait_s` has passed since this send, or since the first one of the
   refusals in a row it is in, on the monotonic clock; then the check ends with exit 75 and
   says that nothing was started. The turn and the ticket of the quiet gate are held
   meanwhile, since only this process knows that its pushed branch has no session. A
   session started late has what is left of `wait_s`, which counts from the send.
6. The cloud module starts the task `cloud_check.start` names, with the round, the stage,
   the tip, the base and the branch as its text, and `judge` reads its answer.
7. `check.sent` is appended with the outcome, and a refused session is counted no more. A
   refusal waits for a held lock as step 5 does, since without its record the pushed branch
   would be waited for as if a session were going.

**A check in two parts** (`cloud_check.split`, `cloud_split`). At the turn, an unsent
ordinary request whose build's pick holds every package of the split's `with`, never sent,
and that is not to go whole (`cloud_split.goes_whole`: at a tip where a part took no parts,
or, unless a person asked for it, right after a pair at the tip that ended unfinished),
takes two free places in one
change of the count (`Sessions.add_pair`), each row naming its part; then a
`check.split-requested` is recorded over it, under the next number at the tip, with the
pick, a `deadline` `wait_s` from now and its two parts' branches, and the rows are named
for it. With one place free, or none of that, the ordinary request is sent as above. Each
part is then sent as a request is, by its own branch (`cloud_split.as_part`): its own
`check.sending` and `check.sent`, push, last look and start of the split's `start` task,
whose text names the request's line and the part too, one part after the other and with
no wait for a result. A part that may have started a session is never sent again, and a
refused one gives back its own place. A split request stands (`_stand_pair`) as `done`
with its outcome on record, `answered` once its pair is decided (`cloud_split.judge`),
`unsent` while a part is unsent and its place is still booked for it (under the split's
line, or the ordinary request's it was recorded over), so a check started again sends that
part alone, `running` while a part may be going, and else until its deadline ends it; once
no part may bring a result any more (a refused start, or a part never sent whose place is
gone, `_part_gone`), its pair is decided at once. Asked whether it was sent, a split
request answers by its parts' sends (`cloud_place.sends`). A part whose branch holds a
result gives back its own place as soon as it is read, each place only while its row
still names that part (`Sessions.release`), and never by the pair's outcome; the bookings
that `give_away` reads judge a part by its own branch (`cloud_place.idle_under_lock`).

**What keeps a second session from starting** is the log, not the locks of the turn and the
request: those spare two processes the work, and may be lost while one holds them (their
files removed, a file system that keeps no locks). A process that starts a session has read,
after its push, that no other send came after its own; one that comes later finds that send
on record, and its branch on the remote. Where step 1 found the newest send with no outcome
and no branch, whoever made it may be in its push still, so the remote is asked again once
the new send is on record: a branch there by then is that other's, who may have started a
session, and nothing is started here.
What is left needs the round's own lock to fail too, so that two processes read and append
to the log at once: both can then pass the look of step 5 within the same moment, each
before the other's send is on record. The log and the start are two things, so no look
closes that.

It costs a start at times. With the locks of the turn and the request lost, two live checks
can each leave the start to the other: one is in its push as the other's send goes on
record, the other then finds the branch there, and the first finds the other's send after
its own. The same comes of a start that is refused once another's send is on record: that
refusal isn't recorded, and nobody tries again. No session runs then, both checks wait out
`wait_s` and end with exit 75, and the next run asks afresh, which uses one more of the
`REQUESTS_MAX` requests. A check killed between its push and its start costs the same.

**A waiting check** (`check`), after the build's gates and its pick, reads the newest
request's state and acts on it, again and again until it ends:

- none, or dead when it starts: it records a request, under the hold of the round's lock
  that saw which one was newest, and so only where no other check asked meanwhile. A dead
  one is replaced while the build has fewer than `REQUESTS_MAX` requests at the tip.
- unsent: it takes the project's turn (`turn_lock`, a line of its own, one check at a time
  in the order of their builds' levels and ranks and then the order they came, as in the
  machine's check line), waits there until fewer than `cloud_check.at_once` sessions are
  going, and tries. While the cloud is full it gives a booking away, at those polls and no
  more often than `POLL_S`, once nothing is going for the request that row names
  (`standing`, under that request's lock, tried once). It reads no remote while a place is
  free. One look reads the remote for no more than `LOOK_S` all told, and ends at the
  first read that fails: that row stays, nothing is said, and the next look starts at the
  row after it, so a row that always fails keeps no other from being looked at. A refusal worth trying
  again is, after what the service said or
  `POLL_S`, until `wait_s` has passed since the first of the refusals in a row. The check
  measures that from its own first refused send of the request on the monotonic clock, and
  counts the time before it only where the log has an earlier run's refusals in the same
  row (`refused_since`).
- running: it reads again in `POLL_S`.
- answered: it records the result (`cloud_check`).
- done or unusable: it says so and ends. With `if_due`, one found spent at the start
  (`cloud_check.is_spent`) is replaced by a new request instead.
- dead after it waited for it: it ends with exit 75, as it does when the service, the
  remote or the round's lock fail it for `wait_s` (`NoResult`), and the next run asks afresh.

**Changes not committed** in the build's worktree hold back a new request: the record of
one, the push of one that was only asked for (`check.sending`) and `--again` refuse them as
the build's gates do. Beside a request that was sent, or may have been, and has no recorded
end (`sent_unended`), they hold back neither the wait for its result nor its read nor its
record, since the cloud checks a commit; everything else the gates find still refuses.

At its first wait a check that is a job of the launcher's queue asks to leave the queue's
command count (`queue_count`), and never asks to come back.

**Asking afresh** (`Checked.again`) records one new request and ends, whatever the newest
came to, one still running included; a waiting check then sends it. Where the newest is
`unsent` or `answered` it records nothing, so asking twice asks once.

**An update of the install** (`quiet`). A check holds a ticket of the quiet gate only
while it works: for each try, for the record of a request and for the record of a result
(`at_work`). While it waits, in the line for the turn too, it holds none, so no update
waits for it, and it looks at the gate after each sleep. Once an update is pending or was
made it gives back all it holds (the turn, the request's lock, the queue's count), waits
until the update is through, and starts again fresh with the same words. It then finds the
newest request as the log and the branch have it, so nothing is asked or sent twice.

**The cloud as one of the project's places** (`check_places`, `Checked` with
`among_places`). The check goes to another place while the cloud takes nothing, so it
waits for no second try here:

- `Checked.offer` makes one try in the project's turn, or with `wait` false only where the
  turn is free now (`TurnTaken`). Where the cloud is full it gives the turn back at once
  (`NoRoom`) and waits for nothing with it held. A refusal worth trying again, whatever
  made it, and a remote that can't be read are noted for the whole project in its count
  file: why, and when to try again, after what the service said or `POLL_S`, never more
  than `wait_s`.
  The turn is given back at once, and a check that takes it before that time reads the
  note and tries nothing. A note whose time has come goes with the next change of the file.
- The note's key, `TAKES_NOTHING`, is no branch's name and its value no number, so a Moxi
  that knows no note counts the same sessions; it drops the note as it writes the file,
  and the next check then tries once more.
- Nothing is asked for or sent where a whole check that still counts is on record at the
  tip (`check_places.on_record`), unless a person asked for the request with `--again`.
  The log is read for one with each record and once more before the start; one that came
  after the push has the send recorded as refused, since no session was started.
"""

from __future__ import annotations

import functools
import json
import secrets
import shlex
import time
from collections.abc import Callable, Iterator, Mapping
from contextlib import ExitStack, contextmanager
from dataclasses import dataclass, replace
from pathlib import Path

from moxi import exit as exits
from moxi import files, modules
from moxi import git as core_git
from moxi.config import ConfigError

from . import (builds, check_line, check_places, checking, cloud_check, cloud_place,
               cloud_split, folders, gitreads, log, paths, queue_count, quiet, write)
from . import settings as own
from . import state as states
from .cloud_place import (ANSWERED, CHECK, DEAD, DONE, LATER, NONE, REFUSED, RUNNING,
                          SAID_CHARS, STARTED, UNCLEAR, UNSENT, Answer, SendKind, Standing,
                          TakesNothing, judge)
from .cloud_place import one_line as _line
from .errors import Locked, Refused, RoundsError, UnfencedTest, Unmet
from .gitreads import Git

#: The record of a send about to be made, and of what became of it.
SENDING = CHECK.sending
SENT = CHECK.sent
#: The cloud interface whose fire says what kind of answer it got.
CLOUD_INTERFACE = 3
#: The folder, in rounds' folder of lock files, of each project's locks for its sends; and
#: the folder, in rounds' state folder, of each project's count of its sessions.
LOCKS_DIR = "cloud-sends"
SESSIONS_DIR = CHECK.sessions_dir
#: The key of the count file that says why the project's cloud takes nothing, and until
#: when. Git takes no branch name with a space in it, so it is never a session's row.
TAKES_NOTHING = "takes nothing"
#: The start of the key that names the request a session's row is for: this, which holds
#: a space, plus the branch. The key is never a branch's name and its value is no number,
#: so a Moxi that knows no such key still counts the row and drops the key when it writes
#: the file. The row then counts until its time is over.
REQUEST_FOR = "request "
#: How old an untimed row must be, in seconds, before an add asks whether its stage still
#: holds its place: a row another round has just added, and not yet recorded, is kept.
UNTIMED_SWEEP_S = 600.0
#: How long a try waits for the request's lock, in seconds.
REQUEST_LOCK_S = 5.0
#: How many times a check asks for the round's lock, while it is held, to record a session
#: it started or may have.
LOCK_TRIES = 10
#: How often a waiting check reads again, in seconds.
POLL_S = cloud_check.POLL_S
#: How long one look over the bookings may spend reading the remote, in seconds: half the
#: time a check's ticket goes untouched before the machines' line calls it stale.
LOOK_S = check_line.TICKET_STALE_S / 2
#: How many requests at one tip a waiting check makes before a person asks for more.
REQUESTS_MAX = 3
#: What a waiting check waits on, in the launcher's words for a run wait.
WAITS_ON = "a cloud session"
#: The clocks and the sleep a check waits with; a test that fakes them patches these.
_monotonic = time.monotonic
_now = time.time
_sleep = time.sleep


# -- a request's state ---------------------------------------------------------------------

class Clock:
    """How long ago a record was made, for one process: by the wall clock when the record
    is first asked about, a time ahead of now counting as now, and on the monotonic clock
    from there, so a clock set while the process waits changes nothing."""

    def __init__(self) -> None:
        self._seen: dict[int, tuple[float, float]] = {}

    def passed_s(self, event: Mapping) -> float:
        """The seconds since `event`, a record of the round's log."""
        n = event["n"]
        if n not in self._seen:
            at_s = check_line.seconds(event.get("at"))
            passed_s = 0.0 if at_s is None else max(0.0, _now() - at_s)
            self._seen[n] = (passed_s, _monotonic())
        passed_s, joined_s = self._seen[n]
        return passed_s + (_monotonic() - joined_s)


def sends(state: states.State, stage: str, request: Mapping) -> list[tuple[dict, dict | None]]:
    """Every send of the check's `request` on record, oldest first (`cloud_place.sends`)."""
    return cloud_place.sends(state, stage, request, kind=CHECK)


def sent_unended(state: states.State, stage: str, request: Mapping) -> bool:
    """Whether the check's `request` was sent, or may have been, by the log, and has no
    recorded end (`cloud_place.sent_unended`). Changes not committed in the build's
    worktree hold back no wait for its result, nor its read or its record
    (`checking.unmet_but_changes`)."""
    return cloud_place.sent_unended(state, stage, request, kind=CHECK)


def refused_since(state: states.State, stage: str, request: Mapping, *,
                  wait_s: float) -> dict | None:
    """The first of the refusals in a row that the sends of the check's `request` end
    with, or None (`cloud_place.refused_since`)."""
    return cloud_place.refused_since(state, stage, request, wait_s=wait_s, kind=CHECK)


def standing(state: states.State, stage: str, request: Mapping | None,
             read: cloud_check.Read | None, *, wait_s: float,
             passed_s: Callable[[Mapping], float]) -> Standing:
    """The state of the check's `request`, as the module's docstring says
    (`cloud_place.standing`)."""
    return cloud_place.standing(state, stage, request, read, wait_s=wait_s,
                                passed_s=passed_s, kind=CHECK)


def _request_numbered(state: states.State, stage: str, n: object) -> dict | None:
    """The `check.requested` of `stage` numbered `n`, or None
    (`cloud_place.request_numbered`)."""
    return cloud_place.request_numbered(state, stage, n, kind=CHECK)


# -- the count of sessions -------------------------------------------------------------------

def sessions_file(repo: str, env=None, *, kind: SendKind = CHECK) -> Path:
    """The file that counts the cloud sessions of `kind` this machine started for the
    project `repo`: `STATE/rounds/<kind.sessions_dir>/<project>.json`, for the check
    `STATE/rounds/cloud-sessions/<project>.json`."""
    return paths.state_dir(env) / kind.sessions_dir / f"{repo}.json"


class Sessions:
    """The cloud sessions of the project `repo` this machine has going, one row for each
    branch: when its wait ends, in seconds since the epoch. A row past that time counts for
    nothing, and none counts for longer than `wait_s` from now: a row that ends later was
    counted while the clock was ahead, or `wait_s` was longer, and is written down to that.
    A file that can't be read counts none: it is only the bound, and nothing else is
    decided by it. One that can't be written stops a send, with `NoResult`, and nothing
    else: any other change it refuses is told to `say` and passed over.

    A row counted with a request also names it (`REQUEST_FOR` plus the branch): the round,
    the stage, the request's line and a mark that changes each time the row is counted.
    `give_away` drops that row when nothing is going for the request, and only while the
    row is still the one that was read. A row that names none counts until its time.

    Beside the rows the file keeps the project's note that its cloud takes nothing
    (`TAKES_NOTHING`), which counts for nothing once its time has come and, as a row does,
    never for longer than `wait_s` from now.

    A row may also be **untimed**: added with `placed` (`add`), it holds the branch, the
    time it was added (`added_s`) and the round and stage it was added for, and no end. It
    counts in the limits of `add` and `add_pair`, in `others` and in `going` until a later
    booking of its branch gives it an end, `remove` drops it, or an add's sweep finds its
    stage no longer holds the place. Every other change keeps it as it is. A file with no
    untimed row reads and is written as it was before untimed rows were known.

    The file is `kind`'s (`sessions_file`), so each kind of send has a count of its own."""

    def __init__(self, repo: str, env=None,
                 say: Callable[[str], None] | None = None, *,
                 kind: SendKind = CHECK) -> None:
        self.repo, self.kind = repo, kind
        self.file = sessions_file(repo, env, kind=kind)
        self.say = say or (lambda _line: None)

    @staticmethod
    def _loaded(raw: bytes | None) -> dict:
        try:
            found = json.loads(raw or b"{}")
        except ValueError:
            return {}
        return found if isinstance(found, dict) else {}

    @classmethod
    def _rows(cls, raw: bytes | None) -> dict[str, float]:
        now_s = _now()
        return {branch: until_s for branch, until_s in cls._loaded(raw).items()
                if isinstance(until_s, int | float) and until_s > now_s}

    @staticmethod
    def _untimed_row(value: object) -> dict | None:
        """The untimed row `value` is, or None: when it was added, in seconds since the
        epoch, and the round and stage it was added for."""
        if not isinstance(value, dict):
            return None
        added_s, round_name, stage = value.get("added_s"), value.get("round"), value.get("stage")
        if (isinstance(added_s, bool) or not isinstance(added_s, int | float)
                or not isinstance(round_name, str) or not round_name.strip()
                or not isinstance(stage, str) or not stage.strip()):
            return None
        return {"added_s": added_s, "round": round_name, "stage": stage}

    @classmethod
    def _untimed(cls, raw: bytes | None) -> dict[str, dict]:
        """The untimed rows of `raw`, by branch. A key that is the note or names a request
        is never one."""
        found = {}
        for key, value in cls._loaded(raw).items():
            if (not isinstance(key, str) or not key or key == TAKES_NOTHING
                    or key.startswith(REQUEST_FOR)):
                continue
            row = cls._untimed_row(value)
            if row is not None:
                found[key] = row
        return found

    @classmethod
    def _noted(cls, raw: bytes | None, wait_s: float = float("inf")) -> dict:
        """The note of `raw`, `{}` with none or once its time has come, ending no more than
        `wait_s` seconds from now."""
        found = cls._loaded(raw).get(TAKES_NOTHING)
        until_s = found.get("until_s") if isinstance(found, dict) else None
        now_s = _now()
        if not isinstance(until_s, int | float) or until_s <= now_s:
            return {}
        return {"why": str(found.get("why")), "until_s": min(until_s, now_s + wait_s)}

    @staticmethod
    def _named_request(value: object) -> dict | None:
        """The request `value` names, or None when it does not: a round, a stage, the
        request's line and the mark of this counting."""
        if not isinstance(value, dict):
            return None
        round_name, stage = value.get("round"), value.get("stage")
        n, mark = value.get("n"), value.get("mark")
        if (not isinstance(round_name, str) or not round_name.strip()
                or not isinstance(stage, str) or not stage.strip()
                or isinstance(n, bool) or not isinstance(n, int)
                or not isinstance(mark, str) or not mark):
            return None
        part = value.get("part")
        return {"round": round_name, "stage": stage, "n": n, "mark": mark,
                **({"part": part} if part in cloud_split.PARTS else {})}

    @classmethod
    def _requests(cls, raw: bytes | None) -> dict[str, dict]:
        """The request each row of `raw` names, by branch. A key that is no request, or
        names none, is left out: that row counts until its time."""
        found = {}
        for key, value in cls._loaded(raw).items():
            if not isinstance(key, str) or not key.startswith(REQUEST_FOR):
                continue
            named = cls._named_request(value)
            branch = key[len(REQUEST_FOR):]
            if branch and named is not None:
                found[branch] = named
        return found

    @classmethod
    def _kept(cls, raw: bytes | None, rows: Mapping[str, float]) -> dict[str, dict]:
        """The requests of `raw` whose branches are still in `rows`."""
        return {branch: named for branch, named in cls._requests(raw).items()
                if branch in rows}

    @staticmethod
    def _stored_request(request: Mapping) -> dict:
        """The request a new counting stores, with a fresh mark."""
        n = request.get("n")
        round_name, stage = request.get("round"), request.get("stage")
        if (not isinstance(round_name, str) or not round_name.strip()
                or not isinstance(stage, str) or not stage.strip()
                or isinstance(n, bool) or not isinstance(n, int)):
            raise ValueError("a session's row names its request by round, stage and n")
        part = request.get("part")
        return {"round": round_name, "stage": stage, "n": n, "mark": secrets.token_hex(8),
                **({"part": part} if part in cloud_split.PARTS else {})}

    @staticmethod
    def _written(rows: Mapping[str, float], noted: Mapping,
                 requests: Mapping[str, Mapping],
                 untimed: Mapping[str, Mapping] | None = None) -> bytes:
        """The file of `rows`, the untimed rows `untimed` of branches no timed row has,
        the requests of `rows` and the note `noted`. With no untimed row it is the file as
        it was written before such rows were known."""
        named = {f"{REQUEST_FOR}{branch}": dict(one) for branch, one in requests.items()
                 if branch in rows}
        unended = {branch: dict(row) for branch, row in (untimed or {}).items()
                   if branch not in rows}
        return json.dumps({**rows, **unended, **named,
                           **({TAKES_NOTHING: noted} if noted else {})}).encode()

    @classmethod
    def _bounded(cls, raw: bytes | None, wait_s: float) -> dict[str, float]:
        """The rows of `raw`, none ending more than `wait_s` seconds from now."""
        latest_s = _now() + wait_s
        return {branch: min(until_s, latest_s) for branch, until_s in cls._rows(raw).items()}

    def others(self, branch: str, *, wait_s: float) -> int:
        """How many sessions are going, that of `branch` left out."""
        try:
            raw = self.file.read_bytes()
        except OSError:
            return 0
        rows = self._rows(raw)
        unended = set(self._untimed(raw)) - set(rows)
        latest_s = _now() + wait_s
        if any(until_s > latest_s for until_s in rows.values()):
            def change(raw: bytes | None) -> bytes:
                kept = self._bounded(raw, wait_s)
                return self._written(kept, self._noted(raw, wait_s), self._kept(raw, kept),
                                     self._untimed(raw))

            try:
                files.update(self.file, change)
            except OSError:
                # Not written down, such a row would hold its place for good.
                rows = {one: until_s for one, until_s in rows.items() if until_s <= latest_s}
        return len((set(rows) | unended) - {branch})

    def going(self) -> tuple[str, ...]:
        """The branches whose sessions or untimed rows count now, in order. A file that
        can't be read counts none."""
        try:
            raw = self.file.read_bytes()
        except OSError:
            return ()
        return tuple(sorted(set(self._rows(raw)) | set(self._untimed(raw))))

    def add(self, branch: str, *, wait_s: float, at_once: int,
            request: Mapping | None = None, placed: Mapping | None = None,
            gone: Callable[[Mapping], bool] | None = None) -> bool:
        """Count the session of `branch` for `wait_s` seconds, unless `at_once` others are
        going; whether it is counted now. A branch has one row at most, and its own row,
        timed or not, is taken over rather than counted. `request` names the round, the
        stage and the request's line (`n`); the row then says which request it is for,
        and a row counted again takes a new mark.

        `placed` names a round and a stage instead (`round`, `stage`): the row is then
        untimed, added now, and counts until it is given an end or dropped; the project's
        note that its cloud takes nothing (`TAKES_NOTHING`) refuses it. `gone` is the
        sweep: it is given each untimed row of another branch added `UNTIMED_SWEEP_S` or
        more ago, with the file's lock not held, and says whether its stage no longer
        holds its place. The add, in its one update of the file, drops each such row that
        is still the same row (the same branch, added at the same time) before it counts.
        A `gone` that fails keeps its row, as a refused place costs less than one given
        twice. Raises `NoResult` where the file can't be written, since a session no count
        holds has no bound."""
        added = False
        stored = None if request is None else self._stored_request(request)
        unended = None if placed is None else self._placed_row(placed)
        swept = self._swept(branch, gone)

        def change(raw: bytes | None) -> bytes:
            nonlocal added
            rows = self._bounded(raw, wait_s)
            named = self._requests(raw)
            untimed = {one: row for one, row in self._untimed(raw).items()
                       if one not in rows and swept.get(one) != row}
            rows.pop(branch, None)
            named.pop(branch, None)
            untimed.pop(branch, None)
            added = len(set(rows) | set(untimed)) < at_once and not (
                unended is not None and self._noted(raw, wait_s))
            if added and unended is not None:
                untimed[branch] = {**unended, "added_s": _now()}
            elif added:
                rows[branch] = _now() + wait_s
                if stored is not None:
                    named[branch] = stored
            return self._written(rows, self._noted(raw, wait_s), named, untimed)

        try:
            files.update(self.file, change)
        except OSError as exc:
            raise NoResult(
                f"the count of {self.repo}'s cloud sessions could not be written, so "
                f"nothing was sent: {exc}",
                f"make room or let rounds write there, then run the {self.kind.word} "
                "again") from None
        return added

    def add_pair(self, branches: list[str], *, wait_s: float, at_once: int,
                 request: Mapping) -> bool:
        """Count a session for each of the two `branches` of the parts of `request` (its
        round, stage and line `n`) in one change of the file. The other timed and untimed
        rows count toward `at_once`. When both parts fit, they take over their branches'
        rows, each naming its own `part` in the order of `cloud_split.PARTS` and keeping
        `wait_s` from now. Otherwise the file is left as it is. Raises `NoResult` as `add`
        does."""
        stored = [self._stored_request({**request, "part": part})
                  for part in cloud_split.PARTS]

        def change(raw: bytes | None) -> bytes:
            rows = self._bounded(raw, wait_s)
            named = self._requests(raw)
            untimed = self._untimed(raw)
            others = (set(rows) | set(untimed)) - set(branches)
            if len(others) + len(branches) > at_once:
                raise _Full
            for branch, one in zip(branches, stored, strict=True):
                rows[branch] = _now() + wait_s
                named[branch] = one
            return self._written(rows, self._noted(raw, wait_s), named, untimed)

        try:
            files.update(self.file, change)
        except _Full:
            return False
        except OSError as exc:
            raise NoResult(
                f"the count of {self.repo}'s cloud sessions could not be written, so "
                f"nothing was sent: {exc}",
                f"make room or let rounds write there, then run the {self.kind.word} "
                "again") from None
        return True

    def rebook(self, branches: list[str], request: Mapping) -> None:
        """Name `request` in the rows of `branches` that still count, each with its part
        and a fresh mark, their times kept. Never raises for the file: a row that names
        the request it was booked for is given away once nothing is going for that one."""
        def change(raw: bytes | None) -> bytes:
            rows, named = self._rows(raw), self._requests(raw)
            for branch, part in zip(branches, cloud_split.PARTS, strict=False):
                if branch in rows:
                    named[branch] = self._stored_request({**request, "part": part})
            return self._written(rows, self._noted(raw), named, self._untimed(raw))

        try:
            files.update(self.file, change)
        except OSError as exc:
            self.say(f"the count of {self.repo}'s cloud sessions could not be written: "
                     f"{exc}; {', '.join(branches)} count there until their wait ends")

    def holds(self, branch: str, request: Mapping) -> bool:
        """Whether `branch` has a row that counts now and names `request`, by its round,
        stage and line: the place booked for it is still its own."""
        try:
            raw = self.file.read_bytes()
        except OSError:
            return False
        named = self._requests(raw).get(branch)
        return (branch in self._rows(raw) and named is not None
                and (named["round"], named["stage"], named["n"])
                == (request.get("round"), request.get("stage"), request.get("n")))

    def release(self, branch: str, request: Mapping) -> None:
        """Count the session of `branch` no more where its row still names `request`, by
        its round, stage and line, and its part where `request` names one; a row booked
        for another since stays. Never raises for the file: a row that stays ends by
        itself."""
        def change(raw: bytes | None) -> bytes:
            rows = self._rows(raw)
            named = self._requests(raw)
            one = named.get(branch)
            if one is not None and (one["round"], one["stage"], one["n"],
                                    one.get("part")) == (
                    request.get("round"), request.get("stage"), request.get("n"),
                    request.get("part", one.get("part"))):
                rows.pop(branch, None)
                named.pop(branch, None)
            return self._written(rows, self._noted(raw), named, self._untimed(raw))

        try:
            if self.file.exists():
                files.update(self.file, change)
        except OSError as exc:
            self.say(f"the count of {self.repo}'s cloud sessions could not be written: "
                     f"{exc}; {branch} counts there until its wait ends")

    @classmethod
    def _placed_row(cls, placed: Mapping) -> dict:
        """The round and stage an untimed row is added for."""
        row = cls._untimed_row({"added_s": 0.0, "round": placed.get("round"),
                                "stage": placed.get("stage")})
        if row is None:
            raise ValueError("an untimed row names its round and stage")
        return {"round": row["round"], "stage": row["stage"]}

    def _swept(self, branch: str, gone: Callable[[Mapping], bool] | None) -> dict[str, dict]:
        """The untimed rows of other branches, `UNTIMED_SWEEP_S` old or more, that `gone`
        says hold nothing any more, as read now, by branch. Reads no row with no `gone`."""
        if gone is None:
            return {}
        try:
            raw = self.file.read_bytes()
        except OSError:
            return {}
        now_s = _now()
        found = {}
        for one, row in self._untimed(raw).items():
            if one == branch or one in self._rows(raw) or now_s - row["added_s"] < UNTIMED_SWEEP_S:
                continue
            try:
                drops = bool(gone(dict(row)))
            except UnfencedTest:
                raise
            except Exception:  # noqa: BLE001 - a log that can't be read keeps its row
                drops = False
            if drops:
                found[one] = row
        return found

    def remove(self, branch: str, *, untimed_only: bool = False) -> None:
        """Count the session of `branch` no more; with `untimed_only`, only an untimed row
        of `branch` goes, and one given an end stays. Never raises for the file: a row
        that stays ends by itself, or is swept."""
        def change(raw: bytes | None) -> bytes:
            rows = self._rows(raw)
            named = self._requests(raw)
            untimed = self._untimed(raw)
            if not untimed_only:
                rows.pop(branch, None)
                named.pop(branch, None)
            untimed.pop(branch, None)
            return self._written(rows, self._noted(raw), named, untimed)

        try:
            if self.file.exists():
                files.update(self.file, change)
        except OSError as exc:
            self.say(f"the count of {self.repo}'s cloud sessions could not be written: "
                     f"{exc}; {branch} counts there until its wait ends")

    def give_away(self, prove: Callable[[Mapping], bool], *, branch: str, at_once: int,
                  wait_s: float, after: str | None = None) -> str | None:
        """Give away each booking nothing is going for, while `branch` still has no place,
        and return the branch of the last row looked at (None for none).

        `prove` is given the request a row names and says whether nothing is going for it.
        It is not called while a place is free, nor for a row that names no request, and
        the count file's lock is not held across it. A row goes only when it is still the
        one that was read. The rows are taken in the file's order from the one after
        `after`, round to the start. Where `prove` raises `cloud_check.ReadFailed`, the
        remote gave no answer: the row stays and this ends there. Any other failure of
        `prove` leaves its row and goes on. No failure is said. Never raises for the file."""
        skipped: set[str] = set()
        looked: str | None = None
        while self.others(branch, wait_s=wait_s) >= at_once:
            try:
                raw = self.file.read_bytes()
            except OSError:
                return looked
            rows, named = self._rows(raw), self._requests(raw)
            order = list(rows)
            if after in order:
                cut = order.index(after) + 1
                order = order[cut:] + order[:cut]
            pending = [one for one in order if one in named and one not in skipped]
            if not pending:
                return looked
            booked = looked = pending[0]
            until_s, request = rows[booked], named[booked]
            try:
                goes = bool(prove(request))
            except UnfencedTest:
                raise
            except cloud_check.ReadFailed:
                return looked
            except Exception:  # noqa: BLE001 - a read that fails leaves the row
                goes = False
            if goes:
                self._drop_if_same(booked, until_s, request)
            try:
                left = self._rows(self.file.read_bytes()).get(booked)
            except OSError:
                return looked
            if left == until_s:
                skipped.add(booked)
        return looked

    def _drop_if_same(self, branch: str, until_s: float, request: Mapping) -> None:
        """Drop `branch` when its row is still `until_s` and `request`. A counting that
        landed meanwhile keeps the row."""
        def change(raw: bytes | None) -> bytes:
            rows, named = self._rows(raw), self._requests(raw)
            if rows.get(branch) == until_s and named.get(branch) == request:
                rows.pop(branch, None)
                named.pop(branch, None)
            return self._written(rows, self._noted(raw), named, self._untimed(raw))

        try:
            if self.file.exists():
                files.update(self.file, change)
        except OSError as exc:
            self.say(f"the count of {self.repo}'s cloud sessions could not be written: "
                     f"{exc}; {branch} counts there until its wait ends")

    def nothing_taken(self, *, wait_s: float) -> TakesNothing | None:
        """The project's note that its cloud takes nothing now, None with none in force. One
        that ends more than `wait_s` seconds from now is written down to that, and where it
        can't be, holds no longer."""
        try:
            raw = self.file.read_bytes()
        except OSError:
            return None
        noted = self._noted(raw)
        if not noted:
            return None
        bounded = self._noted(raw, wait_s)
        if bounded["until_s"] < noted["until_s"]:
            def change(raw: bytes | None) -> bytes:
                kept = self._bounded(raw, wait_s)
                return self._written(kept, self._noted(raw, wait_s), self._kept(raw, kept),
                                     self._untimed(raw))

            try:
                files.update(self.file, change)
            except OSError:
                return None
        return TakesNothing(bounded["why"], bounded["until_s"] - _now())

    def note_nothing_taken(self, why: str, *, after_s: float, wait_s: float) -> TakesNothing:
        """Note that the project's cloud takes nothing, and `why`, for `after_s` seconds and
        no more than `wait_s`, and return the note. Never raises for the file: where it
        can't be written, only the caller knows."""
        found = TakesNothing(why, min(after_s, wait_s))
        noted = {"why": why, "until_s": _now() + found.left_s}
        def change(raw: bytes | None) -> bytes:
            rows = self._rows(raw)
            return self._written(rows, noted, self._kept(raw, rows), self._untimed(raw))

        try:
            files.update(self.file, change)
        except OSError as exc:
            self.say(f"that {self.repo}'s cloud takes nothing now could not be written for "
                     f"its other checks: {exc}")
        return found


# -- one try ---------------------------------------------------------------------------------

def remote_head(cwd: Path, *, remote: str, branch: str) -> str | None:
    """The commit `branch` is at on `remote`, None when it isn't there. Raises
    `cloud_check.ReadFailed` when the remote gives no answer."""
    ref = f"refs/heads/{branch}"
    said = cloud_check._git(["git", "ls-remote", remote, ref], cwd)[1]
    return next((parts[0] for parts in map(str.split, said.splitlines())
                 if len(parts) == 2 and parts[1] == ref), None)


def push(cwd: Path, *, remote: str, commit: str, branch: str,
         push_env: Mapping[str, str], kind: SendKind = CHECK) -> Answer | None:
    """Push `commit` to `branch` on `remote` from the repo at `cwd`, and nothing else
    whatever git's config says, never forced and through the repo's hooks, `push_env` set
    for the push alone. None when the remote's branch is at `commit`, else the refusal:
    one that ran past `checking.PUSH_TIMEOUT_S` says how to push it once by hand, naming
    the variables of `push_env` but not their values, and a hook's refusal stands first.
    Its words name `kind`'s settings table."""
    argv = ["git", "push", "--no-follow-tags", "--no-recurse-submodules", remote,
            f"{commit}:refs/heads/{branch}"]
    said = ""
    for _n in range(2):
        answer = gitreads.entered(cwd, gitreads.remote(
            cwd, *argv[1:], timeout_s=checking.PUSH_TIMEOUT_S, extra_env=push_env))
        if answer.state == core_git.TIMED_OUT:
            way = checking.by_hand(cwd, argv, env_names=list(push_env),
                                   env_from=f"{kind.table}.push_env")
            return Answer(REFUSED, why=f"{shlex.join(argv)} ran past "
                          f"{checking.PUSH_TIMEOUT_S:g} s; {way}", later=True)
        if answer.state == core_git.NOT_RUN:
            return Answer(REFUSED, why=_line(f"{shlex.join(argv)} could not run: "
                                             f"{answer.error}"),
                          fix="install git, or put it on PATH")
        if answer.ok:
            return None
        said = (_line(checking.repo_line_first(answer.err.decode(errors="replace")))
                or f"exit {answer.code}")
        try:
            head = remote_head(cwd, remote=remote, branch=branch)
        except cloud_check.ReadFailed as exc:
            return Answer(REFUSED, why=_line(f"the push never reached {remote}: {exc.why}"),
                          later=True)
        if head == commit:
            return None
        if head is not None:
            return Answer(REFUSED, why=f"{branch} is on {remote} at {head[:12]}, which "
                          "someone else pushed", theirs=True)
    return Answer(REFUSED, why=_line(f"git or a hook refused the push: {said}"),
                  fix=f"fix what git or the hook says ({kind.table}.push_env sets a "
                      "variable a hook asks for)")


def request_lock(repo: str, name: str, stage: str, env=None) -> Path:
    """The lock a send of the build's request holds, one file for each build of the project
    `repo`: only its newest request is ever sent."""
    return (paths.locks_dir(env) / LOCKS_DIR / repo / "requests" / name
            / f"{stage.lower()}.lock")


def turn_lock(repo: str, env=None) -> Path:
    """The lock of the project `repo`'s turn to send, a `check_line` of its own."""
    return paths.locks_dir(env) / LOCKS_DIR / repo / "turn.lock"


class NoResult(RoundsError):
    """A waiting check ended with no result, and running it again is worth it."""

    exit_code = exits.TEMPFAIL


class NeedsPerson(Refused):
    """The cloud can't be sent this check until a person fixes something: the cloud module,
    the push, the cloud task or its token."""


class RequestsUsed(Refused):
    """The build has as many requests at its tip as a check makes by itself."""


@contextmanager
def at_work(name: str, stage: str, stamp: quiet.RecordStamp | None,
            env=None, *, kind: SendKind = CHECK) -> Iterator[None]:
    """Hold a ticket of the quiet gate, of `kind`'s word, for the send of `stage` in the
    round `name`, passed to the commands it runs, and give it back at the end. `stamp` is
    the install's record as the process started. Raises `quiet.Blocked`, before anything
    is done, where an update is pending or was made since; inside another's live ticket it
    takes none."""
    ticket = quiet.enter(kind.word, stamp, round_name=name, stage=stage, env=env)
    try:
        with quiet.passing(ticket):
            yield
    finally:
        if ticket is not None:
            quiet.remove(ticket.path)


class _Moved(Exception):
    """The request a waiting check was about to send is not there to send any more: a newer
    one is, or it is sent, answered or done."""


class _Taken(_Moved):
    """Another process is sending the request too, and the start is left to it."""


class TurnTaken(Exception):
    """The project's turn to send isn't free now: another check has it, or waits for it."""


@dataclass(frozen=True)
class NoRoom:
    """The cloud has as many sessions going as it may. The turn was given back, and nothing
    was waited for with it held."""


class _Full(Exception):
    """As many of the project's sessions are going as it may have at once."""


class Checked:
    """A check of one build of the project `repo` in the cloud that sends it: the build's
    round `name` and `stage`, and what its steps share. The tip and merge-base it first
    reads are the ones it checks to its end, and `stamp` is the install's record as its
    process started. With `among_places` the cloud is one of the places the project names
    (`check_places`): a whole check on record keeps it from asking or sending, and `offer`
    is how it sends. `on_look` is called with no argument wherever it looks at the quiet
    gate, so at each poll of every wait; what it raises ends the wait, all it held given
    back. Its ticket in the line for the turn carries its build's level and rank, as
    `level` (`checking._LevelWatch`) reads them, and moves with them while it waits; with
    no `level` it stands at the plain level. With `first` it goes ahead of every other
    check that waits for the turn at its level and rank. What it sends, records, reads
    and says is named by `kind`, the check's."""

    #: What this sends (`cloud_place.SendKind`).
    kind: SendKind = CHECK

    def __init__(self, name: str, stage: str, *, repo: str, by: str, settings,
                 home: folders.Home, slug: str, stamp: quiet.RecordStamp | None,
                 wait_s: float = write.WAIT_S, at: str | None = None, env=None,
                 say: Callable[[str], None] | None = None,
                 count: queue_count.Count | None = None, among_places: bool = False,
                 on_look: Callable[[], None] | None = None, first: bool = False,
                 level: checking._LevelWatch | None = None) -> None:
        self.name, self.stage, self.repo, self.by = name, stage, repo, by
        self.first, self.level = first, level
        self.among_places, self.on_look = among_places, on_look
        self.count, self.stamp = count, stamp
        self.settings, self.env, self.at = settings, env, at
        self.lock_wait_s = wait_s
        self.where = write.Where(home.project, home.rounds_dir, slug)
        self.say = say or (lambda _line: None)
        self.command = self.kind.command_of(name, stage)
        self.clock = Clock()
        self.look = None
        self._unread: str | None = None
        #: The requests this check sent or waited for, by their line in the log, and the
        #: standing of the last it waited for; what was said, and the last words said of a
        #: wait for the turn.
        self._mine: set[int] = set()
        self._joined: Standing | None = None
        #: The request `begin` found spent (`cloud_check.is_spent`), by its line in the log.
        self._spent: int | None = None
        #: When the newest send went on record, on the monotonic clock; and the request whose
        #: sends are refused, by its line in the log, and when its row of refusals began.
        self._sent_s = 0.0
        self._refused: tuple[int, float] | None = None
        self._said: set[object] = set()
        self._waiting_words: str | None = None
        #: When this check last looked for a booking nothing is going for, and the branch
        #: of the row that look ended at.
        self._gave_s: float | None = None
        self._gave_at: str | None = None
        #: What the record of a cut says of the check's pick (`checking._pick_fields`),
        #: empty until the check has read one; and the packages the pick printed as
        #: `begin` ran it, None where it ran none.
        self.pick: Mapping = {}
        self._picked: list[str] | None = None
        #: The parts of the split request last read (`_stand_pair`), by its line: each
        #: part as `cloud_split.as_part` gives it, with where it stands.
        self._parts: tuple[int, list[tuple[dict, Standing]]] | None = None

    # -- the install ---------------------------------------------------------------------

    def _at_work(self):
        return at_work(self.name, self.stage, self.stamp, self.env, kind=self.kind)

    def _look_at_gate(self) -> None:
        """Raise `quiet.Blocked` where an update of the install is pending or was made, once
        `on_look` was called."""
        if self.on_look is not None:
            self.on_look()
        quiet.look(self.stamp, env=self.env)

    # -- what is read ------------------------------------------------------------------

    def table(self) -> dict:
        """The project's settings of `kind` (for the check `cloud_check`) as rounds' config
        file gives it now; as last read while the file can't be."""
        file = getattr(self.settings, "file", None)
        if file is not None:
            try:
                self.settings = own.load(path=file)
                self._unread = None
            except ConfigError as exc:
                if str(exc) != self._unread:
                    self.say(f"{exc}; going on with the settings read before")
                self._unread = str(exc)
        return self.kind.settings_of(self.settings, self.repo)

    def read_build(self, view, *, if_due: bool = False, asks: bool = False) -> None:
        """Read the build under the gates every check of it has, and keep it. Raises
        `Refused` with each that does not hold, and when the tip or the merge-base is no
        longer the one this check first read; with `if_due`, `checking._AlreadyChecked`
        first where a run of the check is on record at the tip. Changes not committed in
        the worktree refuse nothing where the newest request at the tip and merge-base read
        now was sent, or may have been, and has no recorded end (`sent_unended`): the wait
        for its result, its read and its record go on. `asks`, for a read that asks for a
        request or sends one, refuses them whatever that request says."""
        look = checking.look_build(view, name=self.name, stage=self.stage,
                                   settings=self.settings, again=self.command)
        if if_due:
            already = checking._checked_already(view.state, self.stage, checking.CHECK,
                                                name=self.name, tip=look.tip,
                                                settings=self.settings)
            if already is not None:
                raise checking._AlreadyChecked(already)
        unmet = look.unmet
        if unmet and not asks and look.tip is not None and look.merge_base is not None:
            newest = cloud_check.asked_at(view.state, self.stage, tip=look.tip,
                                          base=look.merge_base)
            if newest is not None and sent_unended(view.state, self.stage, newest):
                unmet = checking.unmet_but_changes(look)
        if unmet:
            raise Refused(unmet)
        if self.look is not None and (look.tip, look.merge_base) != (
                self.look.tip, self.look.merge_base):
            raise Refused([Unmet(
                f"the build moved from {self.look.tip[:12]} (base "
                f"{self.look.merge_base[:12]}) to {look.tip[:12]} (base "
                f"{look.merge_base[:12]}) while its check was in the cloud, so nothing is "
                "recorded", f"{self.command} --wait checks it as it is now")])
        self.look = look

    def newest(self, state: states.State) -> dict | None:
        """The newest request at this check's tip and merge-base."""
        return cloud_check.asked_at(state, self.stage, tip=self.look.tip,
                                    base=self.look.merge_base)

    def see(self) -> tuple[Standing, states.State]:
        """Where the newest request stands now, and the round's state it was read from:
        the log under the round's lock, then the request's branch with no lock held."""
        state = self.read_log()
        return self.stand(state, self.newest(state)), state

    def read_log(self, *, if_due: bool = False) -> states.State:
        """The round's state, read under its lock, and the build with it (`read_build`)."""
        view = write.look(self.where, wait_s=self.lock_wait_s, env=self.env)
        self.read_build(view, if_due=if_due)
        newest = self.newest(view.state)
        if self._joined is not None and (
                newest is None or newest["n"] != self._joined.request["n"]):
            # What it waited on is replaced, also where the newer one can't be read now.
            self._joined = None
        return view.state

    def stand(self, state: states.State, request: Mapping | None) -> Standing:
        """Where `request` stands by `state` and its branch, read now; a request run in two
        parts by both its parts' branches (`_stand_pair`)."""
        table = self.table()
        if request is not None and cloud_check.is_split(request):
            return self._stand_pair(state, request, table)
        read = None
        if request is not None and self.kind.result_of(state, self.stage, request) is None:
            read = cloud_check.read_result(
                self.look.worktree, remote=str(table["remote"]),
                branch=str(request["branch"]), tip=self.look.tip, base=self.look.merge_base)
        return cloud_place.standing(state, self.stage, request, read,
                                    wait_s=float(table["wait_s"]),
                                    passed_s=self.clock.passed_s, kind=self.kind)

    def _stand_pair(self, state: states.State, request: Mapping, table: Mapping
                    ) -> Standing:
        """Where the split `request` stands: `done` with its outcome on record; `answered`
        once its pair is decided (`cloud_split.read_pair`, a part that can bring nothing
        any more `gone`, `_part_gone`), which `_record` then records; else `unsent` while
        a part is unsent and the place booked for it is still its own, `running` while a
        part's session may be going, and with neither until its deadline ends it (`dead`
        only for one with no deadline, `wait_s` after it). A part whose branch holds a
        result, usable or not, gives back its own place at once, whatever its peer does
        or the pair came to; a part whose session may be going keeps its own."""
        ended = self.kind.result_of(state, self.stage, request)
        if ended is not None:
            return Standing(DONE, request=request, ended=ended)
        wait_s = float(table["wait_s"])
        counted = Sessions(self.repo, self.env, self.say, kind=self.kind)
        pair = cloud_split.read_pair(self.look.worktree, state, request,
                                     remote=str(table["remote"]), now_s=cloud_check._now(),
                                     gone=self._part_gone)
        parts = []
        for part in cloud_split.parts_of(request):
            view = cloud_split.as_part(request, part)
            found = cloud_place.standing(state, self.stage, view, pair.reads[part["part"]],
                                         wait_s=wait_s, passed_s=self.clock.passed_s,
                                         kind=self.kind)
            if found.state in (ANSWERED, cloud_check.UNUSABLE):
                counted.release(view["branch"], self._booked(state, request, part))
            parts.append((view, found))
        self._parts = (request["n"], parts)
        if pair.state != cloud_check.PENDING:
            return Standing(ANSWERED, request=request)
        if any(found.state == UNSENT and self._holds(counted, state, request, view)
               for view, found in parts):
            return Standing(UNSENT, request=request)
        going = [found for _view, found in parts if found.state == RUNNING]
        if going:
            return replace(going[0], request=request, read=None)
        # The pair's deadline ends it, unfinished, by its read; one with no deadline that
        # can be read ends by the time since the request.
        passed = self.clock.passed_s(request)
        dead = passed >= wait_s and check_line.seconds(request.get("deadline")) is None
        return Standing(DEAD if dead else RUNNING, request=request, since=request,
                        passed_s=passed)

    def _booked(self, state: states.State, request: Mapping, part: Mapping) -> dict:
        """The row `part` of the split `request` was booked under: the request's own line,
        or that of the ordinary request it was recorded over where the row still names
        that one (`cloud_split.replaced`), its part named."""
        mine = {"round": self.name, "stage": self.stage, "n": request["n"],
                "part": str(part["part"])}
        earlier = cloud_split.replaced(state, self.stage, request)
        counted = Sessions(self.repo, self.env, kind=self.kind)
        if earlier is not None and not counted.holds(str(part["branch"]), mine) \
                and counted.holds(str(part["branch"]), {**mine, "n": earlier["n"]}):
            return {**mine, "n": earlier["n"]}
        return mine

    def _holds(self, counted: Sessions, state: states.State, request: Mapping,
               view: Mapping) -> bool:
        """Whether the place booked for the part `view` of the split `request` is still
        its own (`_booked`); one still under the line of the ordinary request it was
        recorded over is named the split request's now (`Sessions.rebook`)."""
        part = {"part": view["part"], "branch": view["branch"]}
        booked = self._booked(state, request, part)
        if not counted.holds(str(view["branch"]), booked):
            return False
        if booked["n"] != request["n"]:
            counted.rebook([str(one["branch"]) for one in cloud_split.parts_of(request)],
                           {"round": self.name, "stage": self.stage, "n": request["n"]})
        return True

    def _part_gone(self, state: states.State, request: Mapping, part: Mapping,
                   read: cloud_check.Read) -> str | None:
        """Why `part` of the split `request`, whose branch holds no result (`read`), can
        bring none any more: its start was refused (`cloud_split.refused`), or it was
        never sent and the place booked for it is no longer its own. None while it may:
        a part that started, or may have, is waited for."""
        said = cloud_split.refused(state, request, part, read)
        if said:
            return said
        view = cloud_split.as_part(request, part)
        if cloud_place.sends(state, self.stage, view, kind=self.kind):
            return None
        counted = Sessions(self.repo, self.env, kind=self.kind)
        if self._holds(counted, state, request, view):
            return None
        return "it was never sent and the place booked for it is no longer its own"

    def cloud(self):
        """The cloud module's API. Raises `NeedsPerson` where it is missing or gives no
        answer a send can be judged by."""
        found = modules.load("cloud", interface=CLOUD_INTERFACE)
        if found.ok:
            return found.api
        # An update half done can leave a module that doesn't load.
        self._look_at_gate()
        raise NeedsPerson([Unmet(
            f"{self.kind.table}.start has rounds start the {self.kind.word}'s session "
            "through the cloud module, which it can't use here "
            f"({found.reason or found.state}), so nothing was pushed", f"moxi install cloud, or update it, then {self.command} --wait")])

    # -- one try -----------------------------------------------------------------------

    @contextmanager
    def _request_held(self) -> Iterator[None]:
        lock_path = request_lock(self.repo, self.name, self.stage, self.env)
        held = files.lock(lock_path, timeout_s=REQUEST_LOCK_S)
        try:
            held.__enter__()
        except files.LockTimeout as exc:
            raise Locked(lock_path, exc.holder, REQUEST_LOCK_S) from None
        try:
            yield
        finally:
            held.__exit__(None, None, None)

    def _commit(self, state: states.State, request: Mapping) -> str:
        """The commit a send of `request` pushes: that of its first send where the repo
        still has it, else a new one with the tip's tree."""
        git = Git(self.look.worktree)
        tip = self.look.tip
        for sending, _sent in cloud_place.sends(state, self.stage, request, kind=self.kind):
            commit = str(sending.get("push_commit"))
            if cloud_check._git(["git", "cat-file", "-e", f"{commit}^{{commit}}"],
                                self.look.worktree, ok=(0, 1, 128))[0] == 0:
                return commit
        argv = ["git", "commit-tree", git.tree(tip), "-p", tip, "-m",
                f"cloud check of {tip} {cloud_check.SKIP_CI}"]
        try:
            return cloud_check._git(argv, self.look.worktree)[1].strip()
        except cloud_check.ReadFailed as exc:
            raise Refused([Unmet(f"the commit to push could not be made, so nothing was "
                                 f"pushed: {exc.why}",
                                 f"fix what git says, then {self.command} --wait")]) from None

    def _still_mine(self, state: states.State, request: Mapping, made: list) -> None:
        """Raise `_Moved` where `request` is no longer the newest or its result is on
        record, and `_Taken` where its sends on record are not `made`."""
        newest = self.newest(state)
        if (newest is None or newest["n"] != request["n"]
                or self.kind.result_of(state, self.stage, newest) is not None):
            raise _Moved
        if cloud_place.sends(state, self.stage, request, kind=self.kind) != made:
            raise _Taken

    def _needs_none(self, state: states.State, request: Mapping | None) -> bool:
        """Whether no session is to be started for `request`, a new one where it is None:
        the cloud is one of the project's places, a whole check on record still counts at
        the tip, and nobody asked for a fresh session."""
        return (self.among_places
                and (request is None or request.get(check_places.AGAIN) is not True)
                and check_places.on_record(state, self.stage, name=self.name,
                                           tip=self.look.tip,
                                           settings=self.settings) is not None)

    def _record_sending(self, request: Mapping, before: list, commit: str) -> dict:
        """Append the `check.sending` of `request` and return it. Raises what `_still_mine`
        does where its sends on record are not `before` any more, and `_Moved` where it
        needs no session."""
        fields = {"stage": self.stage, "commit": self.look.tip,
                  "merge_base": self.look.merge_base, "branch": request["branch"],
                  "push_commit": commit}

        def gate(view):
            self.read_build(view, asks=True)

        def event(view, _result):
            self._still_mine(view.state, request, before)
            if self._needs_none(view.state, request):
                raise _Moved
            return write.Entry(self.kind.sending, fields)

        return write.record(self.where, by=self.by, gates=[gate], event=event,
                            wait_s=self.lock_wait_s, at=self.at, env=self.env).events[0]

    def _gives_up_s(self, request: Mapping, wait_s: float) -> float:
        """When a check that started nothing stops asking for the round's lock, on the
        monotonic clock: `wait_s` after its send of `request`, or after the first one of the
        row of refusals that send is in."""
        in_row = self._refused is not None and self._refused[0] == request["n"]
        return (self._refused[1] if in_row else self._sent_s) + wait_s

    def _once_unlocked(self, act: Callable[[], object], *, words: str, nothing: str,
                      ends_s: float) -> object:
        """What `act`, which takes the round's lock, returns, asked for again and again
        while the lock is held, saying `words` with each new reason. `NoResult`, which says
        `nothing`, once `ends_s` has come on the monotonic clock."""
        said = None
        while True:
            try:
                return act()
            except Locked as exc:
                self._leave_count()
                if _monotonic() >= ends_s:
                    raise NoResult(f"{nothing}: {exc.reason}",
                                   f"{self.command} --wait tries again") from None
                if exc.reason != said:
                    self.say(f"{exc.reason}; {words}")
                    said = exc.reason

    def _look_before_start(self, request: Mapping, made: list, *, ends_s: float) -> bool:
        """The last look before a session is started: raise what `_still_mine` does unless
        this process's send, the last of `made`, is the newest on record; else whether the
        request still needs a session. A round's lock that is held is asked for until
        `ends_s`, then `NoResult`: nothing was started, and no other process can know it."""
        view = self._once_unlocked(
            lambda: write.look(self.where, wait_s=self.lock_wait_s, env=self.env),
            words=f"the {self.kind.word} is pushed and not started yet",
            nothing=f"the {self.kind.word} was pushed and no session was started",
            ends_s=ends_s)
        self._still_mine(view.state, request, made)
        return not self._needs_none(view.state, request)

    def _record_sent(self, sending: Mapping, answer: Answer, *, ends_s: float) -> None:
        """Append what became of the send `sending`. No gate holds it back, and a round's
        lock that is held is waited for again and again: what was started must be said, in
        `LOCK_TRIES` tries, and that nothing was, until `ends_s`, then `NoResult`. A
        refusal is not recorded, and `_Taken` raised, once another send came after this
        one, since it would read as that one's."""
        fields = {key: sending[key] for key in ("stage", "commit", "merge_base", "branch",
                                                "push_commit")}
        entry = write.Entry(self.kind.sent, {**fields, "outcome": answer.outcome,
                                   "session": answer.session, "why": answer.why,
                                   "retry": answer.retry})

        def event(view, _result):
            if answer.outcome == REFUSED and cloud_place.sends(view.state, self.stage,
                                                               sending, kind=self.kind):
                raise _Taken
            return entry

        def append():
            write.record(self.where, by=self.by, event=event, wait_s=self.lock_wait_s,
                         at=self.at, env=self.env)

        if answer.retry is not None:
            self._once_unlocked(
                append, words="that the start was refused is not on record yet",
                nothing=f"no session was started ({answer.why}), which could not be recorded",
                ends_s=ends_s)
            return
        for n in range(LOCK_TRIES):
            try:
                append()
                return
            except Locked as exc:
                self.say(f"{exc.reason}; what became of the send is not on record yet"
                         + (f" (session {answer.session})" if answer.session else ""))
                if n + 1 == LOCK_TRIES:
                    raise

    def _start(self, api, task: str, branch: str, request: Mapping | None = None
               ) -> Answer:
        """Start the cloud task `task` on `branch`. Whatever goes wrong here is `unclear`:
        only an answer that says so means that no session was started. A part of a split
        `request` (`cloud_split.as_part`) also names the request's line and its part."""
        part = None if request is None else request.get("part")
        text = "\n".join((f"round: {self.name}", f"stage: {self.stage}",
                          f"tip: {self.look.tip}", f"base: {self.look.merge_base}",
                          *((f"request: {request['n']}", f"part: {part}") if part else ()),
                          f"branch: {branch}"))
        try:
            return judge(api.fire(task, text))
        except UnfencedTest:
            raise
        except Exception as exc:
            return Answer(UNCLEAR, why=_line(f"the start failed: {exc}"))

    def send_once(self, request: Mapping) -> Answer:
        """Make one try to send `request`, as the module's docstring says, and return what
        became of it. Raises `_Moved` where it is not there to send, `_Full` where the
        project has as many sessions going as it may, `NoResult` where nothing was started
        and the round's lock stayed held, and `quiet.Blocked`, with nothing done, for an
        update of the install. A request that turns out to need no session after its push
        has its send recorded as refused, then raises `_Moved`."""
        with self._at_work(), self._request_held():
            found, state = self.see()
            if found.state != UNSENT or found.request["n"] != request["n"]:
                raise _Moved
            table = self.table()
            task, remote = str(table["start"]), str(table["remote"])
            if not task:
                raise NeedsPerson([Unmet(f"{self.kind.table}.start names no cloud task any "
                                         "more, so nothing was pushed", "name one, or have "
                                         f"the project's own lane run the {self.kind.word}")])
            api = self.cloud()
            counted = Sessions(self.repo, self.env, self.say, kind=self.kind)
            if cloud_check.is_split(request):
                return self._send_parts(state, request, table, api, counted)
            pair = self._as_pair(state, request, table, counted)
            if pair is not None:
                return self._send_parts(*pair, table, api, counted)
            # A branch that is there is at a commit of this request's own, or it would not
            # read as unsent.
            commit = found.read.head or self._commit(state, request)
            branch = str(request["branch"])
            if not counted.add(branch, wait_s=float(table["wait_s"]),
                               at_once=int(table["at_once"]),
                               request={"round": self.name, "stage": self.stage,
                                        "n": request["n"]}):
                raise _Full
            before = cloud_place.sends(state, self.stage, request, kind=self.kind)
            # Until the start is asked for, whatever ends this try leaves nothing going,
            # unless another process is sending the request too.
            going = needs_none = False
            try:
                sending = self._record_sending(request, before, commit)
                self._sent_s = _monotonic()
                ends_s = self._gives_up_s(request, float(table["wait_s"]))
                if (before and before[-1][1] is None and remote_head(
                        self.look.worktree, remote=remote, branch=branch) is not None):
                    raise _Taken
                answer = (None if found.read.head == commit else
                          push(self.look.worktree, remote=remote, commit=commit,
                               branch=branch, push_env=table["push_env"], kind=self.kind))
                if answer is None and not self._look_before_start(
                        request, [*before, (sending, None)], ends_s=ends_s):
                    needs_none = True
                    answer = Answer(REFUSED, why="a whole check at the tip is on record, so "
                                    "no session is needed", later=True)
                if answer is None:
                    # Nothing slow may come between that look and the start.
                    going = True
                    self._mine.add(request["n"])
                    answer = self._start(api, task, branch)
                    going = answer.outcome != REFUSED
                self._record_sent(sending, answer, ends_s=ends_s)
                if needs_none:
                    raise _Moved
            except _Taken:
                going = True
                raise
            finally:
                if not going:
                    counted.remove(branch)
            return answer

    # -- a check in two parts ----------------------------------------------------------

    def _pick_now(self) -> list | None:
        """The packages the build's pick printed, as `begin` or the project's places read
        them; None where no pick ran."""
        picked = self._picked if self._picked is not None else self.pick.get("pick")
        return list(picked) if isinstance(picked, list | tuple) else None

    def _as_pair(self, state: states.State, request: Mapping, table: Mapping,
                 counted: Sessions) -> tuple[states.State, dict] | None:
        """Send the unsent ordinary `request` in two parts where the project's
        `cloud_check.split` takes the build's pick (`cloud_split.takes`), it was never
        sent, the request at the tip just before it is no pair that ended unfinished, and
        two places are free: both booked in one change of the count (`Sessions.add_pair`),
        then a `check.split-requested` recorded over it, under the next number at the tip,
        with the same mark of a person's asking. The round's state after that record and
        the split request, or None, with nothing booked or recorded, for the ordinary
        send. The request's lock is held."""
        split = own.cloud_split(self.settings, self.repo)
        if (split is None or not cloud_split.takes(split, self._pick_now())
                or cloud_place.sends(state, self.stage, request, kind=self.kind)
                or cloud_split.goes_whole(state, self.stage, request)):
            return None
        wait_s = float(table["wait_s"])

        def branch_at(view_state: states.State) -> str:
            return cloud_check.branch_of(str(table["branch"]), name=self.name,
                                         stage=self.stage, tip=self.look.tip,
                                         n=1 + len(self._at_tip(view_state)))

        branch = branch_at(state)
        parts = cloud_split.part_branches(branch)
        branches = [one["branch"] for one in parts]
        if not counted.add_pair(branches, wait_s=wait_s, at_once=int(table["at_once"]),
                                request={"round": self.name, "stage": self.stage,
                                         "n": request["n"]}):
            return None

        def gate(view):
            self.read_build(view, asks=True)

        def event(view, _result):
            self._still_mine(view.state, request, [])
            if self._needs_none(view.state, request) or branch_at(view.state) != branch:
                raise _Moved
            return write.Entry(cloud_check.SPLIT_REQUESTED, {
                "stage": self.stage, "commit": self.look.tip,
                "merge_base": self.look.merge_base, "branch": branch,
                "format": cloud_split.FORMAT, "pick": self._pick_now(),
                "deadline": log.stamp(_now() + wait_s), "parts": parts,
                **({check_places.AGAIN: True}
                   if request.get(check_places.AGAIN) is True else {})})

        written = None
        try:
            written = write.record(self.where, by=self.by, gates=[gate], event=event,
                                   wait_s=self.lock_wait_s, at=self.at, env=self.env)
        finally:
            if written is None:
                self._unbook_unless_split(request, branches)
        asked = written.events[0]
        counted.rebook(branches, {"round": self.name, "stage": self.stage, "n": asked["n"]})
        self.say(f"sending the check in two parts, to {branches[0]} and {branches[1]}")
        return states.fold(list(written.round_events)), asked

    def _unbook_unless_split(self, request: Mapping, branches: list[str]) -> None:
        """After a record of the split over the ordinary `request` that gave nothing
        back: give back the places of `branches`, booked under `request`, unless the round's
        log holds the split all the same (`cloud_split.pair_over`), whose places they then
        are (`Sessions.rebook`). A log that can't be read gives them back."""
        counted = Sessions(self.repo, self.env, self.say, kind=self.kind)
        booked = {"round": self.name, "stage": self.stage, "n": request["n"]}
        split = None
        try:
            view = write.look(self.where, wait_s=self.lock_wait_s, env=self.env)
            split = cloud_split.pair_over(view.state, self.stage, request, branches[0])
        except UnfencedTest:
            raise
        except (RoundsError, OSError, ValueError):
            split = None
        if split is not None:
            counted.rebook(branches, {**booked, "n": split["n"]})
            return
        for branch, part in zip(branches, cloud_split.PARTS, strict=False):
            counted.release(branch, {**booked, "part": part})

    def _send_parts(self, state: states.State, request: Mapping, table: Mapping, api,
                    counted: Sessions) -> Answer:
        """Send each part of the split `request` that is unsent and whose place is still
        its own, one after the other with no wait for a result, and return what became of
        them: a start, or one that may have been, before a refusal. A part that is sent,
        or may have been, is never sent again; a refused one gives back its own place."""
        split = own.cloud_split(self.settings, self.repo) or {}
        task = str(split.get("start") or "")
        if not task:
            raise NeedsPerson([Unmet(f"{self.kind.table}.split.start names no cloud task "
                                     "any more, so nothing was pushed", "name one, or take "
                                     f"the split out of {self.kind.table}")])
        if self._parts is not None and self._parts[0] == request["n"]:
            parts = self._parts[1]
        else:
            parts = [(cloud_split.as_part(request, one),
                      Standing(UNSENT, read=cloud_check.Read(cloud_check.PENDING)))
                     for one in cloud_split.parts_of(request)]
        answers = [self._send_part(state, view, found, table, api, task, counted)
                   for view, found in parts
                   if found.state == UNSENT and self._holds(counted, state, request, view)]
        if not answers:
            raise _Moved
        return next((one for one in answers if one.outcome != REFUSED), answers[-1])

    def _send_part(self, state: states.State, view: dict, found: Standing, table: Mapping,
                   api, task: str, counted: Sessions) -> Answer:
        """One try to send the part `view` (`cloud_split.as_part`), as `send_once` sends a
        request, its place booked already."""
        remote, branch = str(table["remote"]), str(view["branch"])
        head = None if found.read is None else found.read.head
        commit = head or self._commit(state, view)
        before = cloud_place.sends(state, self.stage, view, kind=self.kind)
        going = needs_none = False
        try:
            sending = self._record_sending(view, before, commit)
            self._sent_s = _monotonic()
            ends_s = self._gives_up_s(view, float(table["wait_s"]))
            if (before and before[-1][1] is None and remote_head(
                    self.look.worktree, remote=remote, branch=branch) is not None):
                raise _Taken
            answer = (None if head == commit else
                      push(self.look.worktree, remote=remote, commit=commit, branch=branch,
                           push_env=table["push_env"], kind=self.kind))
            if answer is None and not self._look_before_start(
                    view, [*before, (sending, None)], ends_s=ends_s):
                needs_none = True
                answer = Answer(REFUSED, why="a whole check at the tip is on record, so "
                                "no session is needed", later=True)
            if answer is None:
                going = True
                self._mine.add(view["n"])
                answer = self._start(api, task, branch, view)
                going = answer.outcome != REFUSED
            self._record_sent(sending, answer, ends_s=ends_s)
            if needs_none:
                raise _Moved
        except _Taken:
            going = True
            raise
        finally:
            if not going:
                counted.release(branch, {"round": self.name, "stage": self.stage,
                                         "n": view["n"], "part": view["part"]})
        return answer

    # -- the requests ------------------------------------------------------------------

    def begin(self, *, if_due: bool = False, limits: bool = True,
              asks: bool = False) -> None:
        """Read the build and its pick, before anything is asked. Raises what `read_build`
        does, with `asks` as it says, and `cloud_check.KeptHere` for a build its pick keeps
        on this machine, with `limits` false only one that no check in the cloud can pass.
        With `if_due` it notes a newest request that is spent, which `_pass` asks anew."""
        view = write.look(self.where, wait_s=self.lock_wait_s, env=self.env)
        self.read_build(view, if_due=if_due, asks=asks)
        self._picked = cloud_check._refuse_kept(self.look, settings=self.settings,
                                                say=self.say, limits=limits)
        newest = self.newest(view.state) if if_due else None
        if newest is not None and cloud_check.is_spent(
                view.state, self.stage, newest, name=self.name, tip=self.look.tip,
                settings=self.settings):
            self._spent = newest["n"]

    def _at_tip(self, state: states.State) -> list[dict]:
        return [one for one in cloud_check.requests(state, self.stage)
                if one.get("commit") == self.look.tip]

    def ask(self, found: Standing, *, most: int | None = None,
            again: bool = False) -> dict | None:
        """Record a new request after `found`, the newest one's standing, and return it.
        None, with nothing recorded, where a newer request or a result of that one is there
        by the hold of the round's lock that would record it, or no session is needed
        (`_needs_none`). With `most`, `RequestsUsed` where
        the build has that many requests at the tip. `again` marks the request as one a
        person asked for (`check_places.AGAIN`)."""
        seen = None if found.request is None else found.request["n"]

        def gate(view):
            self.read_build(view, asks=True)

        def event(view, _result):
            newest = self.newest(view.state)
            if (None if newest is None else newest["n"]) != seen:
                return None
            if (found.state != DONE and newest is not None
                    and self.kind.result_of(view.state, self.stage, newest) is not None):
                return None
            if self._needs_none(view.state, None):
                return None
            asked = self._at_tip(view.state)
            if most is not None and len(asked) >= most:
                raise RequestsUsed([self._used_up(view.state, asked)])
            branch = cloud_check.branch_of(
                str(self.kind.settings_of(self.settings, self.repo)["branch"]), name=self.name,
                stage=self.stage, tip=self.look.tip, n=1 + len(asked))
            return write.Entry(self.kind.requested, {
                "stage": self.stage, "commit": self.look.tip,
                "merge_base": self.look.merge_base, "branch": branch,
                **({check_places.AGAIN: True} if again else {})})

        with self._at_work():
            written = write.record(self.where, by=self.by, gates=[gate], event=event,
                                   wait_s=self.lock_wait_s, at=self.at, env=self.env)
        return written.events[0] if written.events else None

    def _used_up(self, state: states.State, asked: list[dict]) -> Unmet:
        links = []
        for request in asked:
            made = [sent for _sending, sent in cloud_place.sends(state, self.stage, request,
                                                                 kind=self.kind)
                    if sent is not None and sent.get("session")]
            links.append(f"{request.get('branch')}: "
                         + (str(made[-1]["session"]) if made else "no link on record"))
        return Unmet(
            f"{len(asked)} requests at {self.look.tip[:12]} are used and the newest gave no "
            f"result in time ({'; '.join(links)})",
            f"look at those sessions, then {self.command} --again and {self.command} --wait "
            f"for one more, or {self.command} --local to run it here")

    # -- the turn ----------------------------------------------------------------------

    def _pause(self, wait_s: float) -> None:
        """Wait `wait_s` seconds, out of the launcher's command count, then look at the
        quiet gate before anything is read."""
        self._leave_count()
        _sleep(wait_s)
        self._look_at_gate()

    def _leave_count(self) -> None:
        """Leave the launcher's command count, once; a check that may still run on a
        machine keeps its count, to come back into."""
        if self.count is not None and self.among_places:
            if not self.count.left:
                self.count.leave(WAITS_ON)
        elif self.count is not None:
            self.count.leave(WAITS_ON)
            self.count = None

    def _still_unsent(self, request: Mapping) -> None:
        """Raise `_Moved` where `request` is not there to send any more. A read that fails
        now says nothing: the try reads it again."""
        try:
            found, _state = self.see()
        except (Locked, cloud_check.ReadFailed):
            return
        if found.state != UNSENT or found.request["n"] != request["n"]:
            raise _Moved

    def _at_limit(self, branch: str) -> bool:
        """Whether as many of the project's other sessions are going as it may have."""
        table = self.table()
        return Sessions(self.repo, self.env, kind=self.kind).others(
            branch, wait_s=float(table["wait_s"])) >= int(table["at_once"])

    def _give_idle_bookings(self, branch: str) -> None:
        """Give away a booking nothing is going for, while `branch` has no place, and no
        more often than `POLL_S`. A place that is free is not looked at. The look reads
        the remote for no more than `LOOK_S` all told and ends at the first read that
        fails, so the polls of the check's machines and its ticket wait for no longer.
        The next look starts at the row after the one this ended at."""
        now_s = _monotonic()
        if self._gave_s is not None and now_s - self._gave_s < POLL_S:
            return
        self._gave_s = now_s
        ends_s = now_s + LOOK_S
        table = self.table()
        self._gave_at = Sessions(self.repo, self.env, self.say, kind=self.kind).give_away(
            lambda named: self._booking_is_idle(named, ends_s=ends_s), branch=branch,
            at_once=int(table["at_once"]), wait_s=float(table["wait_s"]),
            after=self._gave_at) or self._gave_at

    def _booking_is_idle(self, named: Mapping, *, ends_s: float | None = None) -> bool:
        """Whether nothing is going for the request `named`. The request's lock is tried
        once and held across the read; held, or a read that fails, the row stays and this
        says nothing. A read of the remote gets what is left until `ends_s` on the
        monotonic clock, and raises `cloud_check.ReadFailed` where it gets no answer."""
        lock_path = request_lock(self.repo, str(named["round"]), str(named["stage"]),
                                 self.env)
        try:
            with files.lock(lock_path, timeout_s=0):
                return self._idle_under_lock(named, ends_s=ends_s)
        except files.LockTimeout:
            return False
        except OSError:
            return False

    def _idle_under_lock(self, named: Mapping, *, ends_s: float | None = None) -> bool:
        """Whether nothing is going for the request `named`, which this check's hold of its
        lock covers, judged as a request of this check's `kind` and of no other
        (`cloud_place.idle_under_lock`). A remote that gives no answer by `ends_s` (or
        within `cloud_check.FETCH_TIMEOUT_S` a call, without it) raises
        `cloud_check.ReadFailed`."""
        return cloud_place.idle_under_lock(
            named, kind=self.kind, settings=self.settings,
            worktree=None if self.look is None else self.look.worktree, table=self.table,
            passed_s=self.clock.passed_s, env=self.env,
            within_s=lambda: None if ends_s is None else max(0.0, ends_s - _monotonic()))

    def _say_waiting(self, branch: str, ahead: int) -> None:
        table = self.table()
        most = int(table["at_once"])
        going = Sessions(self.repo, self.env, kind=self.kind).others(
            branch, wait_s=float(table["wait_s"]))
        noun = self.kind.word if ahead == 1 else self.kind.words
        words = (f"waiting to send: {going} of {self.repo}'s cloud sessions going, at most "
                 f"{most} at once; {ahead} {noun} ahead")
        if words != self._waiting_words:
            self.say(words)
            self._waiting_words = words

    def _in_line(self, request: Mapping, lock_path: Path) -> Callable[[Path], None]:
        """What a check in the line for the turn does at each poll of it: it looks at the
        quiet gate, and every `POLL_S` it says how it stands and reads whether its request
        is still there to send."""
        last_s: float | None = None

        def poll(ticket_path: Path) -> None:
            nonlocal last_s
            self._look_at_gate()
            now_s = _monotonic()
            if last_s is not None and now_s - last_s < POLL_S:
                return
            self._leave_count()
            if last_s is not None:
                self._still_unsent(request)
            last_s = now_s
            mine = check_line.ticket_at(ticket_path)
            waiting = [one for one in check_line.tickets(lock_path)
                       if mine is not None and not one.dead
                       and check_line.order(one) < check_line.order(mine)]
            held = check_line.holder(lock_path) is not None
            self._say_waiting(str(request["branch"]), len(waiting) + held)

        return poll

    def send(self, request: Mapping) -> None:
        """Send `request` in the project's turn, trying again while that is worth it.
        Returns once a session was started, or may have been, or the request is not there
        to send any more. Raises `Refused` for a send a person must fix, and `NoResult`
        where the line stalled or the refusals went on for `wait_s`."""
        try:
            with self._turn(request):
                while (answer := self._try_in_turn(request)) is not None:
                    assert isinstance(answer, Answer)
                    self._wait_to_try(request, answer)
        except _Moved:
            return

    def offer(self, request: Mapping, *, wait: bool = True
              ) -> TakesNothing | NoRoom | None:
        """Offer `request` to the cloud once, in the project's turn: what keeps the cloud
        from taking any check now, noted for the project's other checks too, and the turn
        given back; `NoRoom` where it has as many sessions going as it may, the turn given
        back at once; or None once a session was started, or may have been, or the request
        is not there to send any more. A note in force is returned with nothing tried. With
        `wait` false, `TurnTaken` where the turn isn't free now. A full cloud is never
        waited for with the turn held. Raises `NeedsPerson` for a send a person must fix,
        `NoResult` where the line stalled or nothing was started and the round's lock stayed
        held, and `Locked` where a lock was held before anything was sent."""
        counted = Sessions(self.repo, self.env, self.say, kind=self.kind)
        try:
            with self._turn(request, wait=wait):
                found = counted.nothing_taken(wait_s=float(self.table()["wait_s"]))
                if found is not None:
                    return found
                after_s = None
                try:
                    answer = self._try_in_turn(request, wait_for_room=False)
                    if answer is None or isinstance(answer, NoRoom):
                        return answer
                    why, after_s = str(answer.why), answer.retry_after_s
                except cloud_check.ReadFailed as exc:
                    why = _line(f"{' '.join(exc.argv)}: {exc.why}")
                return counted.note_nothing_taken(
                    why, after_s=float(after_s or POLL_S),
                    wait_s=float(self.table()["wait_s"]))
        except _Moved:
            return None

    @contextmanager
    def _turn(self, request: Mapping, *, wait: bool = True) -> Iterator[None]:
        """Hold the project's turn to send for the block. `NoResult` where its line stalled,
        and with `wait` false `TurnTaken` where the turn isn't free now. The ticket names
        the build's level and rank as read now, and while it waits it is moved with them,
        or leaves the line while the build is parked, as a ticket of the check line does
        (`checking._LevelWatch.poll`)."""
        lock_path = turn_lock(self.repo, self.env)
        fields = {**check_line.me(), "round": self.name, "stage": self.stage,
                  "step": "send", "repo": self.repo}
        on_poll = self._in_line(request, lock_path)
        ticket_tag = check_line.new_tag()
        if self.level is not None:
            fields |= self.level.fields_now(wait=wait, look=self.on_look,
                                            before_waiting=self._leave_count)
            on_poll = functools.partial(self.level.poll, lock_path, on_poll,
                                        look=self.on_look, before_leaving=self._leave_count,
                                        tag=ticket_tag)
        if self.first:
            fields |= {"priority": check_line.above_all(lock_path), "priority_by": self.by}
        with ExitStack() as held:
            try:
                held.enter_context(check_line.slot(lock_path, fields, wait=wait,
                                                   on_poll=on_poll, ticket_tag=ticket_tag))
            except check_line.NotFree as exc:
                if not exc.timed_out:
                    raise TurnTaken from None
                raise NoResult(
                    f"the line of {self.repo}'s {self.kind.words} waiting to be sent has not "
                    "moved for "
                    f"{check_line.STALL_S / 3600:g} hours",
                    f"{self.command} --wait") from None
            yield

    def _try_in_turn(self, request: Mapping, *, wait_for_room: bool = True
                     ) -> Answer | NoRoom | None:
        """Wait, with the turn held, until the project may have one more session, then try
        once. While it is at the limit it gives away a booking nothing is going for, at
        each poll, and never waits holding a place that is free. With `wait_for_room`
        false, a cloud that is still full after that one look returns `NoRoom` and the
        turn is given back, with no wait. Returns the refusal that is worth trying again,
        None once there is nothing left to send, and `NeedsPerson` for one a person must
        fix."""
        branch = str(request["branch"])
        # A split request's places are booked already.
        split = cloud_check.is_split(request)
        while True:
            while not split and self._at_limit(branch):
                self._give_idle_bookings(branch)
                if not self._at_limit(branch):
                    break
                if not wait_for_room:
                    return NoRoom()
                self._say_waiting(branch, 0)
                self._pause(POLL_S)
                self._still_unsent(request)
            try:
                answer = self.send_once(request)
            except _Full:
                if not wait_for_room:
                    return NoRoom()
                continue
            if answer.outcome != REFUSED or answer.theirs:
                return None
            if not answer.later:
                raise NeedsPerson([Unmet(f"the {self.kind.word} was not sent to the cloud: "
                                         f"{answer.why}",
                                         f"{answer.fix}, then {self.command} --wait")])
            return answer

    def _row_began_s(self, request: Mapping, wait_s: float) -> float:
        """When the row of refusals `request` is in began, on the monotonic clock: at this
        check's own first refused send, or as long before it as an earlier run's in the same
        row (`refused_since`). Read from the log once, so what the later ones' times say never
        starts the row again."""
        if self._refused is None or self._refused[0] != request["n"]:
            view = write.look(self.where, wait_s=self.lock_wait_s, env=self.env)
            first = cloud_place.refused_since(view.state, self.stage, request, wait_s=wait_s,
                                              kind=self.kind)
            passed_s = 0.0 if first is None else self.clock.passed_s(first)
            self._refused = (request["n"], min(self._sent_s, _monotonic() - passed_s))
        return self._refused[1]

    def _wait_to_try(self, request: Mapping, answer: Answer) -> None:
        """Wait after a refusal worth trying again, reading the request at each `POLL_S`."""
        wait_s = float(self.table()["wait_s"])
        now_s = _monotonic()
        ends_s = self._row_began_s(request, wait_s) + wait_s
        if ends_s <= now_s:
            raise NoResult(f"the {self.kind.word} could not be sent for {wait_s:g} s: "
                           f"{answer.why}",
                           f"{self.command} --wait tries again")
        until_s = min(ends_s, now_s + float(answer.retry_after_s or POLL_S))
        self.say(f"not sent: {answer.why}; trying again in {until_s - now_s:.0f} s")
        while (left_s := until_s - _monotonic()) > 0:
            self._pause(min(left_s, POLL_S))
            self._still_unsent(request)

    # -- the wait ----------------------------------------------------------------------

    def wait(self, *, if_due: bool = False) -> cloud_check.CloudChecked:
        """Do what a waiting check does, as the module's docstring says, to its end."""
        started_s = _monotonic()
        failing_s: float | None = None
        begun = False
        while True:
            try:
                if not begun:
                    self.begin(if_due=if_due)
                    begun = True
                done = self._pass()
                failing_s = None
            except (Locked, cloud_check.ReadFailed, cloud_check._ReadRefused) as exc:
                failing_s = _monotonic() if failing_s is None else failing_s
                self._go_on_past(exc, _monotonic() - failing_s)
                continue
            if done is not None:
                return replace(done, waited_s=_monotonic() - started_s)

    def _go_on_past(self, exc: Exception, failing_s: float) -> None:
        """Wait after a round's lock that is held, or a remote that can't be read, which
        failed for `failing_s` seconds now. `NoResult` once that, or the wait for the
        session this check waits on, is `wait_s`. Where the cloud is one of the project's
        places, once it is `wait_s` and the session was waited for that long again: a
        result may be there that no read could give."""
        wait_s = float(self.table()["wait_s"])
        why = _line(f"{' '.join(exc.argv)}: {exc.why}"
                    if isinstance(exc, cloud_check.ReadFailed) else exc)
        since = None if self._joined is None else self._joined.since
        waited_s = None if since is None else self.clock.passed_s(since)
        over = (failing_s >= wait_s and (waited_s is None or waited_s >= 2 * wait_s)
                if self.among_places else
                failing_s >= wait_s or (waited_s is not None and waited_s >= wait_s))
        if over:
            raise NoResult(f"no result could be read in {wait_s:g} s: {why}",
                           f"{self.command} --wait tries again")
        if why not in self._said:
            self._said.add(why)
            self.say(f"{why}; trying again every {POLL_S:g} s")
        self._pause(POLL_S)

    def _pass(self) -> cloud_check.CloudChecked | None:
        """Read the newest request's state and act on it once; what the check ended with,
        or None to go on."""
        found, _state = self.see()
        if found.state != RUNNING:
            self._joined = None
        if found.state == RUNNING:
            self._join(found)
            self._pause(POLL_S)
        elif found.state in (NONE, DEAD):
            if found.state == DEAD and found.request["n"] in self._mine:
                raise self.no_result_in_time(found)
            self.cloud()
            self.ask(found, most=REQUESTS_MAX if found.state == DEAD else None)
        elif found.state == UNSENT:
            self.cloud()
            self.send(found.request)
        elif found.state == ANSWERED:
            return self._record()
        elif found.state == DONE and found.request["n"] == self._spent:
            self.cloud()
            self.ask(found)
        else:
            return self._ended(found)
        return None

    def no_result_in_time(self, found: Standing) -> NoResult:
        """What a check ends with that waited for the session of a dead request in vain."""
        return NoResult(f"no result on {found.request['branch']} in {found.passed_s:.0f} s"
                        + (f" (session {found.session})" if found.session else ""),
                        f"{self.command} --wait asks for a fresh session")

    def wait_on(self, state: states.State, request: Mapping) -> None:
        """Wait for `request`, whose branch gave no answer and which `state` says was sent,
        by the time of its newest send that was not refused."""
        since = [sent or sending for sending, sent in cloud_place.sends(
                     state, self.stage, request, kind=self.kind)
                 if sent is None or sent.get("outcome") != REFUSED][-1]
        self._joined = Standing(RUNNING, request=request, since=since)

    def _join(self, found: Standing) -> None:
        self._joined = found
        self._mine.add(found.request["n"])
        what = (found.request["n"], found.session)
        if what in self._said:
            return
        self._said.add(what)
        who = f"session: {found.session}; " if found.session else ""
        self.say(f"{who}waiting for the result on {found.request['branch']}, read every "
                 f"{POLL_S:g} s ({found.passed_s:.0f} s of "
                 f"{float(self.table()['wait_s']):g} s passed)")

    def _base(self) -> dict:
        return {"name": self.name, "stage": self.stage, "commit": self.look.tip,
                "merge_base": self.look.merge_base}

    def _ended(self, found: Standing) -> cloud_check.CloudChecked:
        """What a check that found its request `done` or `unusable` ends with."""
        request = {**found.request, "repo": self.repo}
        branch = str(request["branch"])
        if found.ended is not None:
            return cloud_check._from_ran(self._base(), branch, request, found.ended,
                                         already=True)
        return cloud_check.CloudChecked(**self._base(), branch=branch, state=found.state,
                                        request=request, read=found.read,
                                        why=found.read.why)

    def _cut(self, state: states.State, request: Mapping, read: cloud_check.Read
             ) -> tuple[str, str] | None:
        """The cause and why of a request that its branch `read` shows ended with no result
        that can be used, None for one that may still get one."""
        wait_s = float(self.table()["wait_s"])
        found = cloud_place.standing(state, self.stage, request, read, wait_s=wait_s,
                                     passed_s=self.clock.passed_s, kind=self.kind)
        who = f" (session {found.session})" if found.session else ""
        if found.state == cloud_check.UNUSABLE:
            return found.state, f"{'; '.join(read.why) or 'its branch is not a result'}{who}"
        if found.state == DEAD:
            return found.state, f"no result in {wait_s:g} s{who}"
        return None

    def _record(self) -> cloud_check.CloudChecked | None:
        """Read the result again and record it, or where the cloud is one of the project's
        places that the request ended without one (`_cut`); None where there was nothing to
        record."""
        at = (self.look.tip, self.look.merge_base)
        with self._at_work():
            done = cloud_check._once(
                self.name, self.stage, by=self.by, settings=self.settings,
                home=folders.Home(self.where.project, self.where.rounds_dir),
                slug=self.where.slug, again=False, wait_s=self.lock_wait_s, at=self.at,
                env=self.env, say=self.say, picked={at}, if_due=False, pinned=at,
                cut=self._cut if self.among_places else None, pick=self.pick,
                gone=self._part_gone)
        # A pair's outcome gives back no place: each part's own end does (`_stand_pair`,
        # `_send_part`, the sweep), and its lease.
        return done if done.ran is not None else None

    # -- asking afresh -----------------------------------------------------------------

    def again(self, *, listed: bool = False) -> cloud_check.CloudChecked:
        """Record one new request and end, whatever the newest one came to, for a person
        who wants a fresh session. Records nothing where a request is there that a waiting
        check would send (`unsent`) or record (`answered`), nor where another check asked
        or recorded a result meanwhile, and says so.

        With `listed`, for a project that names the cloud among its places
        (`check_places`), the request is marked as asked for by a person, and the cloud's
        limits don't keep the build from it. An unsent request without the mark is only
        weighed there, and may never be sent, so a new one is recorded over it. A project
        whose check may go in two parts (`cloud_check.split`) marks it too, so that a
        person's request after a pair that ended unfinished may split again
        (`cloud_split.goes_whole`)."""
        self.begin(limits=not listed, asks=True)
        marks = listed or own.cloud_split(self.settings, self.repo) is not None

        def is_there(found: Standing) -> bool:
            return found.state == ANSWERED or found.state == UNSENT and (
                not listed or found.request.get(check_places.AGAIN) is True)

        try:
            found, _state = self.see()
            while not is_there(found):
                asked = self.ask(found, again=marks)
                if asked is not None:
                    return cloud_check.CloudChecked(
                        **self._base(), branch=str(asked["branch"]), state=cloud_check.ASKED,
                        request={**asked, "repo": self.repo})
                found, _state = self.see()
                if not listed or found.state != UNSENT:
                    break
        except cloud_check.ReadFailed as exc:
            raise Refused([Unmet(
                f"the newest request's branch could not be read: {' '.join(exc.argv)}: "
                f"{exc.why}, so no other was asked for", "fix what git says (the remote, or "
                f"its sign-in), then {self.command} --again")]) from None
        if found.state in (DONE, cloud_check.UNUSABLE):
            return self._ended(found)
        n = found.request["n"]
        why = {UNSENT: f"request {n} is asked for already and not sent yet",
               ANSWERED: f"the result of request {n} is there already and not on record yet",
               }.get(found.state, f"request {n} was asked for by another check meanwhile")
        return cloud_check.CloudChecked(
            **self._base(), branch=str(found.request["branch"]), state=cloud_check.PENDING,
            request={**found.request, "repo": self.repo}, read=found.read,
            why=(f"{why}, so no other was asked for",))


def starts(settings, repo: str) -> bool:
    """Whether rounds starts the project `repo`'s cloud checks itself."""
    return bool(own.cloud_check(settings, repo)["start"])


def past_lock(where: write.Where, stage: str, *, settings, wait_s: float,
              say: Callable[[str], None], env=None,
              look: Callable[[], None] | None = None) -> write.View:
    """What `write.look` reads of the round `where`, asked again every `POLL_S` while the
    round's lock is held, where rounds starts the cloud checks of the project `stage` is
    built in: for that project's `wait_s`, then `NoResult`. For any other a held lock
    raises `Locked` at once. `look` is called after each pause (`quiet.Gate.look`), and
    what it raises ends the wait."""
    began_s = _monotonic()
    said = False
    while True:
        try:
            return write.look(where, wait_s=wait_s, env=env)
        except Locked as exc:
            repo = _repo_unlocked(where, stage)
            if not (repo is not None and checking.by_cloud(settings, repo)
                    and starts(settings, repo)):
                raise
            if _monotonic() - began_s >= float(own.cloud_check(settings, repo)["wait_s"]):
                raise NoResult(exc.reason, "run the check again") from None
            if not said:
                say(f"{exc.reason}; trying again every {POLL_S:g} s")
                said = True
        _sleep(POLL_S)
        if look is not None:
            look()


def _repo_unlocked(where: write.Where, stage: str) -> str | None:
    """The repo of the current build of `stage`, read with no lock held, for a choice that
    comes before the lock is had; the round's own project where the log can't be read so,
    None where the stage has no build."""
    try:
        build = builds.current(states.fold(log.read_round(where.round_log)), stage)
    except RoundsError:
        return where.project
    return None if build is None else build.repo


def check(name: str, stage: str, *, repo: str, by: str, settings, home: folders.Home, slug: str,
          stamp: quiet.RecordStamp | None, wait: bool, again: bool = False,
          if_due: bool = False, listed: bool = False, wait_s: float = write.WAIT_S,
          at: str | None = None, env=None, say: Callable[[str], None] | None = None,
          first: bool = False, level: checking._LevelWatch | None = None
          ) -> cloud_check.CloudChecked:
    """Check the build of `stage` in the round `name`, of the project `repo`, in a cloud
    session. With `wait`, send it and wait for the result, as the module's docstring says;
    `if_due` yields at the start to a run on record at the tip. Without it nothing is sent:
    `again` asks for a fresh session and ends (`Checked.again`, which `listed` is for), and
    with neither the check
    asks or reads once (`cloud_check.check`). `stamp` is the install's record as the
    process started (`quiet.record_stamp`), and `wait_s` is how long each write waits for
    the round's lock. A check that waits for the turn to send carries the build's `level`
    and with `first` goes ahead of the others of its level (`Checked`).

    Raises `quiet.Blocked`, with all it held given back, where an update of the install is
    pending or was made: its caller waits until the update is through and starts this
    process again (`quiet.restarts`).

    Raises `checking._AlreadyChecked` where `if_due` finds a run, `cloud_check.KeptHere`
    for a build its pick keeps on this machine, `Refused` for a gate, a send a person must
    fix or requests used up, and `NoResult` for an end worth running again."""
    count = queue_count.found(env, wait=wait, say=say)
    options = {"by": by, "settings": settings, "home": home, "slug": slug,
               "wait_s": wait_s, "at": at, "env": env, "say": say}
    try:
        if wait or again:
            one = Checked(name, stage, repo=repo, stamp=stamp, count=count, first=first,
                          level=level, **options)
            done = one.wait(if_due=if_due) if wait else one.again(listed=listed)
        else:
            with at_work(name, stage, stamp, env):
                done = cloud_check.check(name, stage, **options)
        return replace(done, sends=True)
    finally:
        if count is not None:
            count.end()


__all__ = ["ANSWERED", "Answer", "Checked", "CLOUD_INTERFACE", "Clock", "DEAD", "DONE",
           "NONE", "NoResult", "NoRoom", "POLL_S", "REFUSED", "REQUEST_FOR", "REQUESTS_MAX",
           "RUNNING", "SENDING", "SENT", "STARTED", "Sessions", "Standing", "TAKES_NOTHING",
           "TakesNothing",
           "TurnTaken", "UNCLEAR", "UNSENT", "UNTIMED_SWEEP_S", "at_work", "check", "judge",
           "past_lock", "push", "refused_since", "remote_head", "request_lock", "sends",
           "sent_unended", "sessions_file", "standing", "starts", "turn_lock"]
