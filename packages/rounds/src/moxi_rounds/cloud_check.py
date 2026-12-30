"""A queue project's check in a cloud session (`check_by = "cloud"`): rounds asks for the
check and reads its result; someone else runs it.

**Who does what.** rounds pushes nothing, starts nothing and calls no other module for
such a check. `moxi rounds check` records a request (`check.requested`, or where the
sender runs the check in two parts `check.split-requested`); whoever runs
the project's cloud-check lanes reads the open requests (`open_requests`, `moxi rounds
show ROUND --json`, the read API's `check_requests`), pushes one commit to the
request's branch whose parent is the tip and whose tree is the tip's, starts a cloud
session on it, and the session pushes the result file `CLOUD-CHECK.json` (`RESULT_FILE`)
on top of it. rounds then reads that file from the branch and records what it says.
Nothing rounds recorded before meant "a check asked of someone else, not yet run", so
the request is a record of its own.

**The check** (`check`), with none of `step`, `--full` and `--local`, through the write
path, the round's lock held only to read and to append:

1. Under the lock: what any run of the build's check needs (`checking`'s step 1: the
   build is open with no open finding, its worktree is here, clean and on the branch,
   the build has work, the merge-base of the tip and the target is one commit). Beside a
   newest request at the tip that rounds sent, or may have, and that has no recorded end
   (`cloud_send.sent_unended`), a worktree that holds changes not committed refuses
   neither its read nor its record, here and in step 4: the cloud checks a commit. No
   pre-check gate and no check-line ticket: nothing runs here (`moxi rounds check
   --local` runs the scoped check here instead, through `checking`'s own path). Then,
   with the lock released and before any request is made or read, the project's
   `check.pick` runs, once for each tip and merge-base (`why_here`): a build whose pick
   holds no package, more packages than `cloud_check.packages_max` or one of
   `cloud_check.not_packages` is not checked in the cloud. `check` raises `KeptHere`,
   with nothing recorded, and `checking.check` runs it as `--local` does, whatever
   `again` and `wait` are. A pick that fails says so and the check goes to the cloud, as
   it does with no pick declared, said where one of the two keys is set.
2. **Ask.** With no request of the build at the tip `T` and its merge-base `B`, or with
   `again`, it records `check.requested` with `T`, `B` and the branch (`branch_of`): the
   project's `cloud_check.branch` template filled in for the request, with `-r<n>`
   added for the `n`th request at `T` from the second on. It reads nothing and is
   pending. Without `again` it looks for a request at `T` and `B` once more under the
   lock it records with: one asked by another check meanwhile is joined, and nothing is
   recorded.
3. **Read.** Else it reads the newest request at `T` and `B`, with the round's lock
   released: the branch's head on `cloud_check.remote` (`git ls-remote`, then `git
   fetch` of that branch alone when the worktree lacks the head ls-remote named, with no
   `FETCH_HEAD` written), and the result at that commit
   (`read_result`). No branch yet, or the branch at a commit with the tip's tree and no
   result file: pending. A result counts only when its commit has one parent, that
   parent's tree is the tip's tree, the commit changes `CLOUD-CHECK.json` and nothing
   else, its message holds `[skip ci]`, and the file is a JSON object whose `tip` and
   `base` are `T` and `B`; any other head is unusable, said with why, and nothing is
   recorded. A character of the file that can't be stored is replaced (`storable`).
4. **Judge and record.** The result is the build's check: nothing after it runs what it
   skipped. So it is green (`not_green` gives no reason) when its `exit` is 0 or 1,
   `failed_ids` is empty, `packages` names at least one package, and every environment
   failure passed its rerun alone (`rerun` is `"passed"`), whatever its kind; tests
   under `flaky` don't count against it. An `exit` of 1 needs a flaky test or a
   rerun-passed environment failure to account for it, and every package must be
   `"passed"`: a package whose only failures were flaky or passed their rerun reads
   `"passed"`, so one that doesn't had a failure of another kind, and nothing in
   `flaky` or `environment_failures` makes it green. An environment failure that
   didn't pass its rerun is a test the cloud couldn't run (`not_run_there`): `moxi rounds check
   --local` runs the build's scoped check here, whose pass meets the gate. A result that
   isn't green is **unfinished** (`is_unfinished`), not red, when it says the check
   didn't run to its end: an `exit` other than 0 and 1 with no failed test named, or an
   `exit` of 0 or 1 with nothing named that failed. Under the lock again, with the tip
   still `T` and the worktree still clean (or, as step 1 says, with changes not
   committed beside a request that was sent), it appends a `check.unfinished`
   (`UNFINISHED_EVENT`: `T`, `B`, the `branch`, the `result_commit`, the file's own
   `exit`, why in a line, and the `place` and `cause`) for an unfinished one, which ends
   the request and is no run of the check; for a green or red one it appends a `check.ran` under the step `check` with
   `by = "cloud"` (`checking.BY_CLOUD`): `T`, `B`, the exit code (0 green, 1 not), the
   `branch`, the `result_commit`, the file's own `exit` (`result_exit`), its
   `failed_ids`, `flaky` and `environment_failures`. A result already recorded is not
   recorded again: the check says what it holds.
5. **Again.** After a result that is not green, a check that didn't finish, or a request
   whose lane ended with no result, `again` records a fresh request under the next `-r<n>` branch. A result
   counts for the gate only at the tip it was asked at.
6. With `wait`, a pending read is made again every `POLL_S` seconds until the result is
   there or the project's `cloud_check.wait_s` have passed since the call began. A read
   git couldn't make (`ReadFailed`) is said once and made again at the next poll; the
   last one is refused when the time runs out. The quiet gate's ticket is held for each
   read and its record, not between them, so an update of the install waits for no wait.
   A job of the launcher's queue leaves the queue's command count at the first of these
   waits (`queue_count`) and never comes back.
7. With `if_due`, given with `wait`, step 1 first looks, once, for a run of the check that
   stands at the tip, green or red and wherever it ran (`checking._stands`), or for a
   finished build, as an `if_due` check here does (`checking.NotRun`): nothing is then
   asked or read. Where none stands though the newest request has its result, that
   request is spent (`is_spent`): a green here came after it and no longer counts, so a
   new one is asked. A newest request that ended in a `check.unfinished` is said, as by
   any check, and nothing is asked.

**A request run in two parts** (`is_split`) is read in step 3 by both its parts' branches,
not its own (`cloud_split.read_pair`), and judged as a pair (`cloud_split.judge`). While
it is pending nothing is recorded. Once it is decided, under the lock again and with the
request still the newest at the tip and no outcome on record for its `branch`, one
`check.ran` (green or red) or one `check.unfinished` is appended, with the ordinary
fields, `branch` the request's own, `result_commit` a part's result that is there and
`parts` naming both (`cloud_split.outcome_parts`). No part's result is recorded by itself.

**The gate** is the one rule of the project's whole check (`checking.why_not`): the
newest whole check at the tip decides, wherever it ran, so a green recorded `by = "cloud"`
meets the check step, finish and join under either `check_by`, and a later red here ends
it. A `check.unfinished` meets nothing and takes nothing away. One of a machine
(`cut_place`) is no part of any request: it ends none and is no session's result. Where the check is not met,
`why_not` says what the cloud's part of it owes: the newest request at the tip that ended
so, a result that is not green, or one not there yet.

**Open requests** (`open_requests`): for each open build, its newest request when no
`check.ran` by the cloud and no `check.unfinished` has been recorded for that request's
branch since. A request stays open until rounds reads its result, so a lane that finished still shows its
request until the next `moxi rounds check` of the build.
"""

from __future__ import annotations

import dataclasses
import json
import re
import time
from collections.abc import Callable, Collection, Mapping, Sequence
from contextlib import nullcontext
from dataclasses import dataclass
from pathlib import Path

from moxi import git as core_git

from . import builds, checking, folders, gitreads, places, quiet, write
from . import settings as own
from . import state as states
from .errors import BadArgument, Refused, Unmet
from .gitreads import Git, GitError

#: The record of a request for a check in the cloud.
REQUESTED = "check.requested"
#: The record of a request for a check in the cloud run in two parts, a session each
#: (`settings.cloud_split`). Whoever asks whether a request stands reads it as one
#: (`requests`); only the sender and the read of a result know its parts.
SPLIT_REQUESTED = "check.split-requested"
#: The types of record that are a request for a check in the cloud.
REQUEST_TYPES = (REQUESTED, SPLIT_REQUESTED)
#: The record of a check that a place started and that gave no result there: a cloud
#: session's, or in a project that names its check places a machine's too.
UNFINISHED_EVENT = "check.unfinished"
#: The option of `moxi rounds check` that asks for a fresh session.
AGAIN = "--again"
#: The most characters of a session's notes a `check.unfinished` keeps.
NOTES_CHARS = 600
#: The file a cloud session writes its result to, at the root of the branch.
RESULT_FILE = "CLOUD-CHECK.json"
#: What a result commit's message must hold, so no CI runs on the branch.
SKIP_CI = "[skip ci]"
#: The rerun an environment failure must have passed for the result to be green: one
#: that failed or was not run is a test the cloud couldn't run.
RERUN_PASSED = "passed"
#: What every package of a result must be for the result to be green.
PACKAGE_PASSED = "passed"
#: The exit codes a green result may carry: 0, or 1 for flaky tests and environment
#: failures that passed their rerun alone.
GREEN_EXITS = (0, 1)
#: How long a `git ls-remote` or `git fetch` of the request's branch may take.
FETCH_TIMEOUT_S = 120
#: How often `check` with `wait` reads a pending result again, in seconds.
POLL_S = 60.0
#: What a read is: pending, unusable, or a result.
PENDING = "pending"
UNUSABLE = "unusable"
RESULT = "result"
#: What a check did besides a read: asked for a run, or read a result green, red or
#: unfinished.
ASKED = "asked"
GREEN = "green"
RED = "red"
UNFINISHED = "unfinished"
#: The causes a `check.unfinished` names beside `UNFINISHED` and `UNUSABLE`, which are a
#: session's: its session gave no result in time (`DEAD`); a machine's run was ended for
#: memory, at its time limit or by a signal, or its command asked for another try
#: (`checking.TRY_AGAIN_EXIT`); a lane gave a place and then no result (`LOST`).
COMMAND = "command"
DEAD = "dead"
KILLED = "killed"
LOST = "lost"
MEMORY = "memory"
TIME = "time"
#: The causes that say nothing sure of the build, so another try there may end well.
MAY_BE_CHANCE = (DEAD, KILLED, LOST)
#: The clock and the sleep `check` waits with; a test that fakes them patches these.
_monotonic = time.monotonic
_now = time.time
_sleep = time.sleep


# -- the requests ------------------------------------------------------------------------

def branch_of(template: str, *, name: str, stage: str, tip: str, n: int = 1) -> str:
    """The branch of the `n`th request at `tip` for `stage` of the round `name`:
    `template` with each of `settings.CLOUD_CHECK_FIELDS` filled in, the stage in lower
    case, and `-r<n>` added from the second request on."""
    project, slug = folders.split(name)
    values = {"project": project, "slug": slug, "stage": stage.lower(), "tip8": tip[:8]}
    filled = re.sub(r"\{(" + "|".join(own.CLOUD_CHECK_FIELDS) + r")\}",
                    lambda match: values[match.group(1)], template)
    return filled if n <= 1 else f"{filled}-r{n}"


def requests(state: states.State, stage: str) -> list[dict]:
    """Every request of the stage's current build, oldest first: each `check.requested`
    and each `check.split-requested` (`REQUEST_TYPES`). Every question about requests is
    asked of this list, so a split request is joined, replaced and numbered as any other."""
    build = builds.current(state, stage)
    if build is None:
        return []
    return [event for event in state.history
            if event["n"] > build.n and event["type"] in REQUEST_TYPES
            and event.get("stage") == stage]


def is_split(request: Mapping) -> bool:
    """Whether `request` is a `check.split-requested`, run in two parts."""
    return request.get("type") == SPLIT_REQUESTED


def results(state: states.State, stage: str) -> list[dict]:
    """Every `check.ran` of the stage's current build recorded `by = "cloud"`, oldest
    first."""
    return [one for one in checking.runs(state, stage, checking.CHECK)
            if one.get("by") == checking.BY_CLOUD]


def asked_at(state: states.State, stage: str, *, tip: str, base: str) -> dict | None:
    """The newest request of the stage's current build at `tip` and `base`, or None."""
    found = [one for one in requests(state, stage)
             if one.get("commit") == tip and one.get("merge_base") == base]
    return found[-1] if found else None


def cuts(state: states.State, stage: str) -> list[dict]:
    """Every `check.unfinished` of the stage's current build, of any place (`cut_place`),
    oldest first."""
    build = builds.current(state, stage)
    if build is None:
        return []
    return [event for event in state.history
            if event["n"] > build.n and event["type"] == UNFINISHED_EVENT
            and event.get("stage") == stage]


def cut_place(cut: Mapping) -> str:
    """The place a `check.unfinished` is of; one that names none is a cloud session's."""
    place = cut.get("place")
    return place if isinstance(place, str) else checking.BY_CLOUD


def cut_cause(cut: Mapping) -> str:
    """The cause a `check.unfinished` names, `UNFINISHED` for one that names none."""
    cause = cut.get("cause")
    return cause if isinstance(cause, str) else UNFINISHED


def recorded(state: states.State, stage: str) -> list[dict]:
    """Every end of a cloud request of the stage's current build on record, oldest first:
    each `check.ran` by the cloud (`results`) and each `check.unfinished` of a cloud
    session. One of a machine is none: it ended no request."""
    return sorted([*results(state, stage),
                   *(one for one in cuts(state, stage)
                     if cut_place(one) == checking.BY_CLOUD)], key=lambda one: one["n"])


def result_of(state: states.State, stage: str, request: Mapping) -> dict | None:
    """What ended `request`: the newest `check.ran` by the cloud or `check.unfinished`
    recorded for its branch after it; None while it is open."""
    found = [one for one in recorded(state, stage)
             if one["n"] > request["n"] and one.get("branch") == request.get("branch")]
    return found[-1] if found else None


def is_spent(state: states.State, stage: str, request: Mapping, *, name: str, tip: str,
             settings) -> bool:
    """Whether `request` has its result, green or red, and yet no run of the check stands
    at `tip` (`checking._stands`): a green here came after it and no longer counts. A check
    with `if_due` then asks afresh, since `check_due` reads the check as due."""
    ended = result_of(state, stage, request)
    return (ended is not None and ended["type"] == checking.RAN
            and checking._checked_already(state, stage, checking.CHECK, name=name, tip=tip,
                                          settings=settings) is None)


def unfinished(state: states.State, stage: str, *, tip: str | None = None) -> dict | None:
    """The `check.unfinished` that ended the newest request of the stage's current build,
    or with `tip` the newest one at that tip; None when it is open or ended otherwise."""
    asked = [one for one in requests(state, stage)
             if tip is None or one.get("commit") == tip]
    ended = result_of(state, stage, asked[-1]) if asked else None
    return ended if ended is not None and ended["type"] == UNFINISHED_EVENT else None


def open_request(state: states.State, stage: str) -> dict | None:
    """The stage's open request: the newest request of its current build while the
    build is open and no result has been recorded for it; else None."""
    build = builds.current(state, stage)
    found = requests(state, stage)
    if build is None or build.ended is not None or not found:
        return None
    return None if result_of(state, stage, found[-1]) is not None else found[-1]


def open_requests(state: states.State, name: str) -> list[dict]:
    """Each open request of the round `name`, by stage in the order commissioned: `{"round",
    "stage", "repo", "tip", "merge_base", "branch", "n", "at", "worktree"}`, `n` being the
    request's line in the round's log and `worktree` the build's, as a path here. A
    request run in two parts (`is_split`) also names its `parts`, whose branches its
    sessions push to: nothing is pushed to its `branch`."""
    if state.status != states.OPEN:
        return []
    found = []
    for build in builds.builds(state):
        if builds.current(state, build.stage) != build:
            continue
        request = open_request(state, build.stage)
        if request is None:
            continue
        worktree = checking.commission_of(state, build).get("worktree")
        found.append({"round": name, "stage": build.stage, "repo": build.repo,
                      "tip": request.get("commit"), "merge_base": request.get("merge_base"),
                      "branch": request.get("branch"), "n": request["n"],
                      "at": request.get("at"),
                      "worktree": (places.expand_home(worktree)
                                   if isinstance(worktree, str) else None),
                      **({"parts": request.get("parts")} if is_split(request) else {})})
    return found


def every_open_request(project: str | None = None, *, settings=None) -> dict:
    """Each open request of every open round, or of the rounds of `project` (a
    project's key): `{"requests", "unreadable"}`, `requests` each as `open_requests`
    gives it, by project and round, and `unreadable` naming each round whose log can't
    be read, whose requests are not here. Takes no lock and writes nothing.

    Raises `UnknownProject` or `NoFolder` for a `project` with no rounds folder."""
    from . import index, log
    from .errors import NoLog, Unreadable

    settings = own.load() if settings is None else settings
    homes = ([folders.home(project, settings)] if project is not None
             else folders.homes(settings)[0])
    found: list[dict] = []
    unreadable: list[str] = []
    for home in homes:
        for summary in index.rounds(home.project, home.rounds_dir):
            if summary.unreadable is not None:
                unreadable.append(summary.unreadable.reason)
                continue
            if summary.status != states.OPEN:
                continue
            try:
                state = states.fold(log.read_round(log.round_log(summary.log_dir)))
            except (NoLog, Unreadable) as exc:
                unreadable.append(exc.reason)
                continue
            found += open_requests(state, summary.name)
    return {"requests": found, "unreadable": unreadable}


# -- the gate ------------------------------------------------------------------------------

def why_not(state: states.State, stage: str, *, tip: str) -> str | None:
    """Why the stage's check is not met in the cloud at `tip`, in words; None only when
    the run that decides there (`checking.deciding`) is a green in the cloud. A run that
    decides and ran elsewhere is read by `checking.why_not`. A check that didn't run to
    its end, or gave no result for another cause, is said while no run that did is newer.
    Where the project names its check places and no run decides, the check step says what
    is left of them in its place (`check_places.places_left`)."""
    decides = checking.deciding(state, stage, tip=tip)
    if decides is not None and decides.get("exit_code") == 0 \
            and decides.get("by") == checking.BY_CLOUD:
        return None
    cut = unfinished(state, stage, tip=tip)
    if cut is not None and (decides is None or decides["n"] < cut["n"]):
        cause = cut_cause(cut)
        how = "didn't run to its end" if cause == UNFINISHED else f"gave no result, {cause}"
        return (f"the check asked at {tip[:12]} on {cut.get('branch')} {how} "
                f"({cut.get('why')}); moxi rounds check --again and then --wait asks "
                "for a fresh session, and moxi rounds check --local runs the scoped check "
                "here")
    if decides is not None:
        if decides.get("by") != checking.BY_CLOUD:
            return (f"the newest whole check at {tip[:12]} didn't run in the cloud but on "
                    + ("this machine" if (place := checking.place_of(decides))
                       == checking.HERE else str(place)))
        not_run = not_run_there(decides.get("environment_failures") or [])
        return (f"the check in the cloud at {tip[:12]} on {decides.get('branch')} was not "
                "green" + ("" if not not_run else
                           f"; {len(not_run)} of its tests couldn't run there, and "
                           "moxi rounds check --local runs the scoped check here"))
    asked = [one for one in requests(state, stage) if one.get("commit") == tip]
    found = results(state, stage)
    if found and (not asked or found[-1]["n"] > asked[-1]["n"]):
        return (f"the newest check in the cloud of {stage} was at "
                f"{str(found[-1].get('commit'))[:12]}, not at the tip {tip[:12]}")
    if asked:
        return (f"the check asked at {tip[:12]} on {asked[-1].get('branch')} has no "
                "result on record yet")
    return f"{stage} has no check in the cloud on record"


# -- the read --------------------------------------------------------------------------------

@dataclass(frozen=True)
class Read:
    """What the request's branch holds: `state` is `PENDING`, `UNUSABLE` or `RESULT`;
    `head`, the branch's head (None with no branch); `why`, what makes it pending or
    unusable; for a result, the `data` of its file."""

    state: str
    head: str | None = None
    why: tuple[str, ...] = ()
    data: Mapping | None = None


class ReadFailed(Exception):
    """git could not read the request's branch: `argv` and git's words (`why`)."""

    def __init__(self, argv: list[str], why: str):
        super().__init__(why)
        self.argv, self.why = argv, why


def _git(argv: list[str], cwd: Path, *, ok: tuple[int, ...] = (0,),
         timeout_s: float = FETCH_TIMEOUT_S) -> tuple[int, str]:
    answer = gitreads.entered(cwd, gitreads.remote(cwd, *argv[1:], timeout_s=timeout_s))
    if answer.state == core_git.TIMED_OUT:
        raise ReadFailed(argv, f"gave no answer in {timeout_s:g} s")
    if answer.state == core_git.NOT_RUN:
        raise ReadFailed(argv, f"could not run: {answer.error}")
    if answer.code not in ok:
        said = " ".join(answer.err.decode(errors="replace").split())[:300]
        raise ReadFailed(argv, said or f"exited {answer.code}")
    # A result file holds what a session wrote, UTF-8 or not.
    return answer.code, answer.shown


def storable(value):
    """`value`, read from JSON, with each character UTF-8 can't encode (a lone surrogate,
    which JSON can escape) replaced by U+FFFD in every text and key, so that it can be
    recorded and printed. Keys that would then be the same stay apart."""
    if isinstance(value, str):
        return re.sub("[\ud800-\udfff]", "\ufffd", value)
    if isinstance(value, list):
        return [storable(one) for one in value]
    if not isinstance(value, dict):
        return value
    kept: dict = {}
    for key, one in value.items():
        key = storable(key)
        while key in kept:
            key += "\ufffd"
        kept[key] = storable(one)
    return kept


def read_result(cwd: Path, *, remote: str, branch: str, tip: str, base: str,
                within_s: float | None = None) -> Read:
    """Read the result of the request at `tip` and `base` from `branch` on `remote`,
    fetched into the repo at `cwd` (a build's worktree) as `read_branch` says.
    Raises `ReadFailed` when git can't read the remote.

    With `within_s`, the read of the remote and of what it fetched shares that many
    seconds: each of its git calls gets what is left of them, never more than
    `FETCH_TIMEOUT_S`, and one that has none left, or runs out, raises `ReadFailed`."""
    read = read_branch(cwd, remote=remote, branch=branch, tip=tip, file=RESULT_FILE,
                       within_s=within_s)
    if read.data is None:
        return read
    why, data = list(read.why), read.data
    if data.get("tip") != tip:
        why.append(f"{RESULT_FILE} names the tip {str(data.get('tip'))[:12]}, not "
                   f"{tip[:12]}")
    if data.get("base") != base:
        why.append(f"{RESULT_FILE} names the base {str(data.get('base'))[:12]}, not "
                   f"{base[:12]}")
    return Read(UNUSABLE if why else RESULT, read.head, tuple(why), data)


def read_branch(cwd: Path, *, remote: str, branch: str, tip: str, file: str,
                within_s: float | None = None, seeds: Collection[str] | None = None) -> Read:
    """What `branch` on `remote` holds of a session's result in `file`, read by the one
    commit id `git ls-remote` names for it, fetched into the repo at `cwd` when the repo
    lacks it. The fetch writes no `FETCH_HEAD` and names no ref to write, so two reads in
    one repo don't see each other's fetch; a branch that moved since still brings that
    commit, as its new head's ancestor, and the next read sees the newer head. Pending
    with no branch or with
    the tip's tree and no `file`; else unusable, said with why, unless the head's one
    parent holds the tip's tree, the head changes `file` alone, its message holds `[skip
    ci]` and `file` is a JSON object, which is then the read's `data` (its state
    `RESULT` with nothing found against it, its fields not read). With `seeds`, the
    commits pushed to `branch` for the session, the head's parent must be one of them
    too: a commit with the tip's tree and another history is not what was sent. Raises
    `ReadFailed`
    when git can't read the remote, or the commit isn't in the repo after the fetch;
    `within_s` as `read_result` says."""
    ends_s = None if within_s is None else _monotonic() + within_s

    def git_(argv: list[str], *, ok: tuple[int, ...] = (0,)) -> tuple[int, str]:
        if ends_s is None:
            return _git(argv, cwd, ok=ok)
        left_s = ends_s - _monotonic()
        if left_s <= 0:
            raise ReadFailed(argv, f"had no time left of {within_s:g} s")
        return _git(argv, cwd, ok=ok, timeout_s=min(float(FETCH_TIMEOUT_S), left_s))

    ref = f"refs/heads/{branch}"
    code, out = git_(["git", "ls-remote", "--exit-code", remote, ref], ok=(0, 2))
    if code == 2:
        return Read(PENDING, why=(f"{branch} is not on {remote} yet: the check's code has "
                                  "not been pushed",))
    heads = [line.split()[0] for line in out.splitlines() if line.split()[1:] == [ref]]
    if len(heads) != 1 or not gitreads.is_id(heads[0]):
        raise ReadFailed(["git", "ls-remote", remote, ref],
                         f"named {len(heads)} heads of {ref}, not one commit")
    head = heads[0]

    def held() -> bool:
        return git_(["git", "cat-file", "-e", f"{head}^{{commit}}"], ok=(0, 1, 128))[0] == 0

    if not held():
        git_(["git", "fetch", "--no-tags", "--quiet", "--no-write-fetch-head", remote, ref])
        if not held():
            raise ReadFailed(["git", "fetch", remote, ref],
                             f"left {head[:12]}, the head {remote} named, not in the repo")
    git = Git(cwd)
    try:
        tip_tree = git.tree(tip)
        holds = git_(["git", "cat-file", "-e", f"{head}:{file}"],
                     ok=(0, 1, 128))[0] == 0
        if not holds:
            if git.tree(head) == tip_tree:
                return Read(PENDING, head, (f"{branch} holds the check's code at "
                                            f"{head[:12]} and no result yet",))
            return Read(UNUSABLE, head, (f"{branch} is at {head[:12]}, which holds neither "
                                         f"the tip's tree nor {file}",))
        why = []
        parents = git.parents(head)
        if len(parents) != 1:
            why.append(f"the result commit {head[:12]} has {len(parents)} parents, not one")
        elif git.tree(parents[0]) != tip_tree:
            why.append(f"the result commit's parent {parents[0][:12]} does not hold the "
                       f"tip's tree, so the session checked other code")
        elif seeds is not None and parents[0] not in seeds:
            why.append(f"the result commit's parent {parents[0][:12]} is not the commit "
                       f"sent to {branch}"
                       + (f" ({', '.join(sorted(one[:12] for one in seeds))})"
                          if seeds else ", where nothing sent is on record"))
        else:
            changed = sorted(git.changed_paths(parents[0], head))
            if changed != [file]:
                why.append(f"the result commit changes {', '.join(changed) or 'nothing'}, "
                           f"not {file} alone")
        message = git_(["git", "log", "-1", "--format=%B", head])[1]
        if SKIP_CI not in message:
            why.append(f"the result commit's message has no {SKIP_CI}")
        text = git_(["git", "show", f"{head}:{file}"])[1]
    except GitError as exc:
        raise ReadFailed(list(exc.argv), exc.reason) from None
    try:
        data = storable(json.loads(text))
    except (ValueError, RecursionError):
        data = None
    if not isinstance(data, dict):
        why.append(f"{file} is not a JSON object")
        return Read(UNUSABLE, head, tuple(why))
    return Read(UNUSABLE if why else RESULT, head, tuple(why), data)


def not_green(data: Mapping) -> list[str]:
    """Why the result `data` is not green, a line each; empty when it is."""
    why = []
    code = data.get("exit")
    if isinstance(code, bool) or code not in GREEN_EXITS:
        notes = data.get("notes")
        why.append(f"the check exited {code!r}"
                   + (f": {notes}" if isinstance(notes, str) and notes else ""))
    failed = data.get("failed_ids")
    if not isinstance(failed, list):
        why.append("it gives no list of failed tests (failed_ids)")
    elif failed:
        why.append(f"{len(failed)} failed: {', '.join(str(one) for one in failed)}")
    packages = data.get("packages")
    if not isinstance(packages, dict) or not packages:
        why.append("it names no package it checked")
        packages = {}
    failures = data.get("environment_failures") or []
    if not isinstance(failures, list):
        why.append("its environment_failures is not a list")
        failures = []
    passed_there = []
    for one in failures:
        rerun = one.get("rerun") if isinstance(one, dict) else None
        if rerun == RERUN_PASSED:
            passed_there.append(str(one.get("id")))
            continue
        what = one.get("id") if isinstance(one, dict) else one
        kind = one.get("kind") if isinstance(one, dict) else None
        why.append(f"the environment failure {what}"
                   + ("" if kind is None else f" ({kind})")
                   + f" did not pass its rerun (rerun {rerun or 'not given'})")
    flaky = data.get("flaky") or []
    if not isinstance(flaky, list):
        why.append("its flaky is not a list")
        flaky = []
    why.extend(f"the package {package} is {value!r}, not {PACKAGE_PASSED!r}"
               for package, value in packages.items() if value != PACKAGE_PASSED)
    if code == 1 and not flaky and not passed_there and not why:
        why.append("the check exited 1 and nothing in flaky or environment_failures "
                   "accounts for it")
    return why


def is_unfinished(data: Mapping) -> bool:
    """Whether the result `data` says the check didn't run to its end: it isn't green
    (`not_green`), names no failed test, and either its `exit` is neither 0 nor 1 (none
    given included) or it names nothing else that failed, no environment failure short
    of its rerun and no package that reads other than passed."""
    failed = data.get("failed_ids")
    if not not_green(data) or (isinstance(failed, list) and failed):
        return False
    code = data.get("exit")
    if isinstance(code, bool) or code not in GREEN_EXITS:
        return True
    packages = data.get("packages")
    if isinstance(packages, dict) and any(value != PACKAGE_PASSED
                                          for value in packages.values()):
        return False
    return not not_run_there(data.get("environment_failures"))


def why_unfinished(data: Mapping) -> str:
    """Why the result `data` is no finished check, in one line: what keeps it from green,
    and the session's own notes, at most `NOTES_CHARS` of them."""
    notes = data.get("notes")
    said = " ".join(notes.split()) if isinstance(notes, str) else ""
    if len(said) > NOTES_CHARS:
        said = said[:NOTES_CHARS].rstrip() + "..."
    why = "; ".join(not_green({key: value for key, value in data.items()
                               if key != "notes"}))
    return why + (f"; the session's notes: {said}" if said else "")


def not_run_there(failures) -> list[str]:
    """The tests the cloud couldn't run: the ids of the environment failures in
    `failures` (a result's `environment_failures`) that didn't pass their rerun."""
    if not isinstance(failures, list):
        return []
    return [str(one.get("id") if isinstance(one, dict) else one) for one in failures
            if not (isinstance(one, dict) and one.get("rerun") == RERUN_PASSED)]


# -- the check ---------------------------------------------------------------------------------

@dataclass(frozen=True)
class CloudChecked:
    """What a check in the cloud did: the round's `name`, the `stage`, the tip
    (`commit`) and its `merge_base`, the `branch` of the request it asked or read, and
    `state`: `asked` (a request was recorded now), `pending`, `unusable`, `green`, `red`
    or `unfinished`. `request` is the request read or made, `ran` the `check.ran` by the
    cloud or the `check.unfinished` for it (recorded now, or before when `already`),
    `read` what the branch held, `why` what keeps it from green or makes it pending, `waited_s` how long a `wait` read for,
    `failed` the after-append callbacks that raised, and `sends` whether rounds itself
    sends the project's checks (`cloud_check.start`), so `--wait` sends a request. `left` is
    what the check has left of the places its project names, after a cut
    (`check_places.places_left`)."""

    name: str
    stage: str
    commit: str
    merge_base: str
    branch: str
    state: str
    request: Mapping
    ran: Mapping | None = None
    read: Read | None = None
    why: tuple[str, ...] = ()
    already: bool = False
    waited_s: float = 0.0
    failed: tuple = ()
    sends: bool = False
    left: object = None

    @property
    def passed(self) -> bool:
        return self.state == GREEN


class _ReadRefused(Refused):
    """A check refused because git could not read the request's branch, which a `wait`
    reads again; `repo` is the build's project."""

    def __init__(self, unmet, *, repo: str):
        super().__init__(unmet)
        self.repo = repo


class KeptHere(Exception):
    """A build that is checked on this machine and not in the cloud, by its pick: `why`,
    in words."""

    def __init__(self, why: str):
        super().__init__(why)
        self.why = why


def why_here(packages: Sequence[str], table: Mapping) -> str | None:
    """Why a build whose pick holds `packages` is checked on this machine, by the
    project's `cloud_check` `table`; None when it goes to the cloud. A pick of no package
    stays here whatever the table says: a result that names no package is never green."""
    if not packages:
        return "this build's pick holds no package, which no check in the cloud can pass"
    named = [one for one in packages if one in table["not_packages"]]
    if named:
        return (f"this build's pick holds {', '.join(named)}, which "
                "cloud_check.not_packages names")
    most = table["packages_max"]
    if most and len(packages) > most:
        return (f"this build's pick holds {len(packages)} packages, more than "
                f"cloud_check.packages_max, {most}")
    return None


def _refuse_kept(look, *, settings, say: Callable[[str], None] | None,
                 limits: bool = True) -> list[str] | None:
    """Run the pick of the build read in `look` and raise `KeptHere` when it keeps the
    build on this machine, else return the packages it printed (None where it printed
    none); say why nothing was read of it when a pick failed, or when a key needs one and
    the project declares none. With `limits` false the project's `packages_max` and
    `not_packages` keep no build here."""
    table = own.cloud_check(settings, look.build.repo)
    if not limits:
        table = {**table, "packages_max": 0, "not_packages": []}
    packages, _pick_dir, why = checking.run_pick(look, settings=settings)
    if packages is not None:
        here = why_here(packages, table)
        if here is not None:
            raise KeptHere(here)
        return packages
    if say is None:
        return None
    if why is not None:
        say(f"the pick could not be read ({why}), so this build is checked in the cloud "
            "whatever it touches")
    elif table["packages_max"] or table["not_packages"]:
        say("the project's check declares no pick, so cloud_check's packages_max and "
            "not_packages keep no build here")
    return None


@dataclass
class _Found:
    look: object = None
    request: dict | None = None
    recorded: dict | None = None
    #: Whether the newest request the gate read was sent, or may have been, and has no
    #: recorded end (`cloud_send.sent_unended`): changes not committed then refuse nothing.
    sent: bool = False


def check(name: str, stage: str, *, by: str, settings, home: folders.Home, slug: str,
          again: bool = False, wait: bool = False, if_due: bool = False,
          wait_s: float = write.WAIT_S,
          at: str | None = None, env=None,
          say: Callable[[str], None] | None = None,
          quiet_gate: quiet.Gate | None = None) -> CloudChecked:
    """Ask for, or read, the check in the cloud of the build of `stage` in the round
    `name` (`<project>/<slug>`, its project's `home` given), as the module's docstring
    says. `again` records a fresh request; `wait` reads a pending result again every
    `POLL_S` seconds up to the project's `cloud_check.wait_s`, saying each wait to
    `say`, and reads again a branch git couldn't read, saying the first such failure.
    `if_due` yields at the start to a run on record at the tip. `wait_s` is how long to
    wait for the round's lock. `quiet_gate` holds its ticket for each ask or read with its
    record, and none between them, where it is looked at after each pause; None where the
    caller holds a ticket itself.

    Raises `quiet.Blocked`, with no ticket left, where that gate says an update of the
    install is pending or was made; once the request of `again` is on record it names
    `AGAIN` as done, so the check that starts again waits for that request.
    Raises `checking._AlreadyChecked`, with nothing recorded, when `if_due` finds one.
    Raises `KeptHere`, with nothing recorded, for a build its pick keeps on this machine;
    and `Refused` with every condition of the build that does not hold, with a tip
    or worktree that changed during the read, and with a branch git can't read (with
    `wait`, still can't read when the time runs out), in which case nothing is
    recorded."""
    from . import cloud_send, queue_count

    started = _monotonic()
    again_now = again
    look_first = if_due
    picked: set[tuple[str, str]] = set()
    said_failed = left_count = False
    count = queue_count.found(env, wait=wait, say=say)

    def pause() -> None:
        nonlocal left_count
        if count is not None and not left_count:
            count.leave(cloud_send.WAITS_ON)
            left_count = True
        _sleep(POLL_S)
        if quiet_gate is not None:
            quiet_gate.look()

    try:
        while True:
            try:
                with nullcontext() if quiet_gate is None else quiet_gate.at_work():
                    done = _once(name, stage, by=by, settings=settings, home=home, slug=slug,
                                 again=again_now, wait_s=wait_s, at=at, env=env, say=say,
                                 picked=picked, if_due=look_first)
            except _ReadRefused as exc:
                waited_s = _monotonic() - started
                limit_s = float(own.cloud_check(settings, exc.repo)["wait_s"])
                if not wait or waited_s + POLL_S > limit_s:
                    raise
                if say is not None and not said_failed:
                    say(f"{exc.unmet[0].reason}; reading it again every {POLL_S:g} s until "
                        f"{limit_s:g} s have passed")
                said_failed = True
                look_first = False
                pause()
                continue
            again_now = look_first = False
            waited_s = _monotonic() - started
            limit_s = float(own.cloud_check(settings, str(done.request["repo"]))["wait_s"])
            if not wait or done.state not in (ASKED, PENDING) or waited_s + POLL_S > limit_s:
                return dataclasses.replace(done, waited_s=waited_s)
            if say is not None:
                said = done.why[0] if done.why else PENDING
                say(f"{said}; reading {done.branch} again in {POLL_S:g} s ({waited_s:.0f} s "
                    f"of {limit_s:g} s waited)")
            pause()
    except quiet.Blocked:
        if again and not again_now:
            raise quiet.Blocked(done=[AGAIN]) from None
        raise
    finally:
        if count is not None:
            count.end()


def _once(name: str, stage: str, *, by: str, settings, home: folders.Home, slug: str,
          again: bool, wait_s: float, at: str | None, env, say,
          picked: set[tuple[str, str]], if_due: bool,
          pinned: tuple[str, str] | None = None,
          cut: Callable[[states.State, Mapping, Read], tuple[str, str] | None] | None = None,
          pick: Mapping | None = None, gone: Callable | None = None) -> CloudChecked:
    """One pass of `check`: ask, or read once. `picked` holds each tip and merge-base
    whose pick was read and sends the build to the cloud; this pass adds its own. With
    `if_due` it raises `checking._AlreadyChecked` for a run on record at the tip. With
    `pinned`, a tip and its merge-base, it asks for nothing: it reads the newest request
    there, and refuses a build that is no longer there or has none. `cut` says of a read
    with no result, by the round's state and the request, with which cause and why the
    request ended with none; it is then recorded so, by the read it was judged by. `pick`
    is what a cut's record says of the check's pick (`checking._pick_fields`). `gone` says
    of a part of a pair with no result why it can bring none (`cloud_split.read_pair`;
    by the round's log alone without it). Changes not
    committed in the worktree refuse neither the read nor the record beside a newest
    request that was sent, or may have been, and has no recorded end
    (`cloud_send.sent_unended`); they refuse a request asked for here."""
    from . import cloud_send, cloud_split

    where = write.Where(home.project, home.rounds_dir, slug)
    command = f"moxi rounds check {name} {stage}"
    found = _Found()

    def newest(state, look):
        request = asked_at(state, stage, tip=look.tip, base=look.merge_base)
        if if_due and request is not None and is_spent(
                state, stage, request, name=name, tip=look.tip, settings=settings):
            return None
        return request

    def gate(view):
        look = checking.look_build(view, name=name, stage=stage, settings=settings,
                                   again=command)
        found.look = look
        if if_due:
            already = checking._checked_already(view.state, stage, checking.CHECK,
                                                name=name, tip=look.tip,
                                                settings=settings)
            if already is not None:
                raise checking._AlreadyChecked(already)
        unmet = look.unmet
        found.sent = False
        if not again and look.tip is not None and look.merge_base is not None:
            asked = newest(view.state, look)
            found.sent = asked is not None and cloud_send.sent_unended(view.state, stage,
                                                                       asked)
            if found.sent:
                unmet = checking.unmet_but_changes(look)
        if unmet or look.tip is None or look.merge_base is None:
            return unmet
        if not again:
            found.request = newest(view.state, look)
        if pinned is not None and (found.request is None or
                                   pinned != (look.tip, look.merge_base)):
            return Unmet(f"the build is no longer at {pinned[0][:12]} with a check asked "
                         "there, so nothing is recorded", command)
        if found.request is not None:
            found.recorded = result_of(view.state, stage, found.request)
        return None

    def act(view):
        look = found.look
        if (look.tip, look.merge_base) not in picked:
            _refuse_kept(look, settings=settings, say=say)
            picked.add((look.tip, look.merge_base))
        if found.request is None or found.recorded is not None:
            return None
        table = own.cloud_check(settings, look.build.repo)
        try:
            if is_split(found.request):
                return cloud_split.read_pair(look.worktree, view.state, found.request,
                                             remote=str(table["remote"]), now_s=_now(),
                                             gone=gone or cloud_split.refused)
            return read_result(look.worktree, remote=str(table["remote"]),
                               branch=str(found.request["branch"]), tip=look.tip,
                               base=look.merge_base)
        except ReadFailed as exc:
            raise _ReadRefused([Unmet(
                f"{found.request['branch']} could not be read: {' '.join(exc.argv)}: "
                f"{exc.why}", "fix what git says (the remote, or its sign-in), then "
                f"{command}")], repo=str(look.build.repo)) from None

    def event(view, read: Read | None):
        look = found.look
        moved = checking.moved_since(look, name=name, stage=stage, again=command,
                                     changes=not found.sent)
        if moved:
            raise Refused(moved)
        fields = {"stage": stage, "commit": look.tip, "merge_base": look.merge_base}
        if found.request is None and not again:
            # Another check may have asked while the pick ran: this one joins its request.
            found.request = newest(view.state, look)
            if found.request is not None:
                found.recorded = result_of(view.state, stage, found.request)
                return None
        if found.request is None:
            table = own.cloud_check(settings, look.build.repo)
            n = 1 + len([one for one in requests(view.state, stage)
                         if one.get("commit") == look.tip])
            branch = branch_of(str(table["branch"]), name=name, stage=stage, tip=look.tip,
                               n=n)
            return write.Entry(REQUESTED, {**fields, "branch": branch})
        if read is None:
            return None
        branch = found.request.get("branch")
        if isinstance(read, cloud_split.Pair):
            return _pair_entry(view.state, stage, found, read, fields=fields, look=look,
                               pick=pick)
        if read.state != RESULT:
            ended = None if cut is None else cut(view.state, found.request, read)
            if ended is None:
                return None
            # Another check may have recorded the end since this one read the round.
            found.recorded = result_of(view.state, stage, found.request)
            if found.recorded is not None:
                return None
            return write.Entry(UNFINISHED_EVENT, {
                **fields, "place": checking.BY_CLOUD, "cause": ended[0], "branch": branch,
                "result_commit": read.head if read.state == UNUSABLE else None,
                "result_exit": None, "why": ended[1], **(pick or {})})
        found.recorded = next((one for one in recorded(view.state, stage)
                               if one.get("result_commit") == read.head
                               and one.get("branch") == branch), None)
        if found.recorded is not None:
            return None
        data = read.data or {}
        if is_unfinished(data):
            return write.Entry(UNFINISHED_EVENT, {
                **fields, "place": checking.BY_CLOUD, "cause": UNFINISHED,
                "branch": branch, "result_commit": read.head,
                "result_exit": data.get("exit"), "why": why_unfinished(data),
                **(pick or {})})
        return write.Entry(checking.RAN, {
            **fields, "step": checking.CHECK, "by": checking.BY_CLOUD,
            "place": checking.BY_CLOUD,
            "exit_code": 1 if not_green(data) else 0, "branch": branch,
            "result_commit": read.head, "result_exit": data.get("exit"),
            "packages": data.get("packages") if isinstance(data.get("packages"), dict)
            else {},
            "failed_ids": _listed(data.get("failed_ids")),
            "flaky": _listed(data.get("flaky")),
            "environment_failures": _listed(data.get("environment_failures")),
            **checking.first_at(look)})

    written = write.record(where, by=by, gates=[gate], act=act, event=event,
                           long_act=True, wait_s=wait_s, at=at, env=env)
    look = found.look
    base = {"name": name, "stage": stage, "commit": look.tip, "merge_base": look.merge_base,
            "failed": written.failed}
    if found.request is None:
        request = written.events[-1]
        return CloudChecked(**base, branch=request["branch"], state=ASKED,
                            request={**request, "repo": look.build.repo},
                            why=(f"asked: {request['branch']} waits for a cloud-check "
                                 "lane to push the tip and run it",))
    request = {**found.request, "repo": look.build.repo}
    branch = str(found.request["branch"])
    read: Read | None = written.result
    if isinstance(read, cloud_split.Pair):
        if found.recorded is not None:
            return _from_ran(base, branch, request, found.recorded, already=True)
        ran = next((one for one in written.events
                    if one["type"] in (checking.RAN, UNFINISHED_EVENT)), None)
        if ran is None:
            return CloudChecked(**base, branch=branch, state=PENDING, request=request,
                                why=read.why)
        return _from_ran(base, branch, request, ran)
    if found.recorded is not None:
        return _from_ran(base, branch, request, found.recorded, already=True, read=read)
    if read is None:
        return CloudChecked(**base, branch=branch, state=PENDING, request=request,
                            why=(f"{branch} was asked for by another check meanwhile and "
                                 "is not read yet",))
    ran = next((one for one in written.events
                if one["type"] in (checking.RAN, UNFINISHED_EVENT)), None)
    if ran is None:
        return CloudChecked(**base, branch=branch, state=read.state, request=request,
                            read=read, why=read.why)
    return _from_ran(base, branch, request, ran, read=read)


def _pair_entry(state: states.State, stage: str, found: _Found, pair, *, fields: dict,
                look, pick: Mapping | None) -> write.Entry | None:
    """The one outcome of the split request `found.request` that `pair` decides
    (`cloud_split.judge`), to append under the round's lock: none while it is pending,
    where the request is no longer the newest at the tip, or where its outcome is on
    record already (`found.recorded` then names it). `check.ran` for a green or red pair,
    `check.unfinished` else, each with the ordinary fields and `parts`."""
    from . import cloud_split

    request = found.request
    newest = asked_at(state, stage, tip=look.tip, base=look.merge_base)
    if pair.state == PENDING or newest is None or newest["n"] != request["n"]:
        return None
    found.recorded = result_of(state, stage, request)
    if found.recorded is not None:
        return None
    parts = cloud_split.outcome_parts(pair, request)
    branch = request.get("branch")
    data = pair.data or {}
    if pair.state == UNFINISHED:
        return write.Entry(UNFINISHED_EVENT, {
            **fields, "place": checking.BY_CLOUD, "cause": pair.cause, "branch": branch,
            "result_commit": pair.result_commit, "result_exit": data.get("exit"),
            "why": "; ".join(pair.why), "parts": parts, **(pick or {})})
    return write.Entry(checking.RAN, {
        **fields, "step": checking.CHECK, "by": checking.BY_CLOUD,
        "place": checking.BY_CLOUD,
        "exit_code": 0 if pair.state == GREEN else 1, "branch": branch,
        "result_commit": pair.result_commit, "result_exit": data.get("exit"),
        "packages": data.get("packages") if isinstance(data.get("packages"), dict) else {},
        "failed_ids": _listed(data.get("failed_ids")),
        "flaky": _listed(data.get("flaky")),
        "environment_failures": _listed(data.get("environment_failures")),
        "parts": parts, **checking.first_at(look)})


def _from_ran(base: dict, branch: str, request: Mapping, ran: Mapping, *,
              already: bool = False, read: Read | None = None) -> CloudChecked:
    """What a check did that found, or recorded, the result `ran` for its request: a
    `check.ran` by the cloud or a `check.unfinished`."""
    if ran["type"] == UNFINISHED_EVENT:
        return CloudChecked(**base, branch=branch, state=UNFINISHED, request=request,
                            ran=ran, read=read, why=(str(ran.get("why")),),
                            already=already)
    green = ran.get("exit_code") == 0
    why = () if green else tuple(not_green({
        "exit": ran.get("result_exit"), "failed_ids": ran.get("failed_ids") or [],
        "packages": ran.get("packages") or {}, "flaky": ran.get("flaky") or [],
        "environment_failures": ran.get("environment_failures") or []}))
    return CloudChecked(**base, branch=branch, state=GREEN if green else RED,
                        request=request, ran=ran, read=read, why=why, already=already)


def _listed(value) -> list:
    return list(value) if isinstance(value, list) else []


def refuse_elsewhere(*, urgent: bool, lane: str | None, listed: bool = False) -> None:
    """Refuse `urgent` (the verb's `--here`, or `--urgent`) and `lane` for a check in the
    cloud, which runs nowhere here; with `listed` the cloud is one of the places its
    project names (`check_places`)."""
    if listed and urgent:
        raise BadArgument("this build's check may run in a cloud session, so it takes no "
                          "--here (or --urgent)", "leave it out, or give --local in its "
                          "place, which runs the check on this machine")
    if urgent or lane is not None:
        raise BadArgument("this build's check runs in a cloud session, so it takes no "
                          "--here (or --urgent) or --lane", "leave them out, or give "
                          "--local too, to run the check outside the cloud")


__all__ = ["REQUESTED", "REQUEST_TYPES", "SPLIT_REQUESTED", "UNFINISHED_EVENT", "AGAIN", "NOTES_CHARS", "RESULT_FILE", "SKIP_CI", "RERUN_PASSED", "GREEN_EXITS",
           "FETCH_TIMEOUT_S", "POLL_S", "PENDING", "UNUSABLE", "RESULT", "ASKED", "GREEN",
           "RED", "UNFINISHED", "COMMAND", "DEAD", "KILLED", "LOST", "MAY_BE_CHANCE", "MEMORY", "TIME",
           "cuts", "cut_cause", "cut_place", "branch_of", "is_split", "requests", "results",
           "asked_at",
           "recorded", "result_of", "is_spent", "unfinished",
           "open_request", "open_requests", "every_open_request", "why_not", "Read",
           "ReadFailed", "read_branch", "read_result", "not_green", "is_unfinished", "why_unfinished",
           "not_run_there", "KeptHere", "why_here", "CloudChecked",
           "check", "refuse_elsewhere", "storable"]
