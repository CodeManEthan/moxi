"""The rounds read API, interfaces 1 to 14: what the rounds on this machine say, read in
process.

A module that takes rounds as optional reaches this through the core, `available()`
first and `load()` only on yes:

    found = (moxi.modules.load("rounds", interface=2)
             if moxi.modules.available("rounds") else None)
    if found is None or not found.ok:
        ...  # the feature is off
    listing = found.api.rounds()

Interface 1 offers six calls. The first four each give the data its command prints with
`--json`, computed by the same functions:

- `rounds(project=None, status="open")`: the rounds of every project, or of one, as
  `moxi rounds list [PROJECT] [--closed] --json` gives them.
- `round_data(name)`: one round's whole state, as `moxi rounds show ROUND --json` gives it.
- `waiting()`: what waits on the operator across every project, as `moxi rounds list
  --waiting --json` gives it.
- `questions(name, view=None)`: the questions of one round or one project written
  out, as `moxi rounds list ROUND|PROJECT --questions --json` gives them.

and the last two of interface 1 have no command of their own:

- `builds(repo=None)`: the open builds of every project, or of one repo, each with its
  state read from git now.
- `operator_items()`: what waits on the operator's answer, short, with no git read: the
  open questions, the decisions put to the operator, the jobs and the switches that are
  the operator's as items, the rest as counts.

Interface 2 adds two calls for launching round steps and pulling queued round work:

- `queue_work()`: every step across every open round whose active worker record has
  `queued` set and that `moxi rounds next` reports as ready with no waits.
- `step_launch(name, step, stage=None)`: what a launch for one step of a round needs
  (`cwd`, `branch`, `tier`, `models`, `default_model`, `role`, `lead` and `work`),
  reusing `next`'s reads and tier.

Interface 3 adds one call for the core memory gate's count of running checks:

- `check_runs()`: each run that holds a place of this machine's check lock, by its run
  tag, with the peak the check line expects of it.

Interface 4 adds one call for the launcher's queue, which queues a stage's check after a
job that builds it ends:

- `check_due(name, stage)`: whether the stage's check is due to be run now, or the first
  reason it isn't, with the build's worktree, the round's lead and the branch's tip.

Interface 5 adds one call for a guard that admits work on a commissioned stage, read
inside a tool call's time bound:

- `stage_build(name, stage)`: one stage's build state (`building` and `empty` are an open
  build), the repo it builds in, that repo's `origin` URL and the round's lead, reading
  git for that one stage only.

Interface 6 adds one call for whoever runs a project's cloud-check lanes:

- `check_requests(project=None)`: each open request for a check in a cloud session
  (`check_by = "cloud"`) across every open round, or those of one project.

Interface 7 widens interface 5's call, with no new call of its own:

- `stage_build(name, stage)` also gives an open build's `worktree` and `scratch`
  folders, each None where the stage has no open build.

Interface 8 adds one call, the one call of this API that writes:

- `make_step_scratch(name, step)`: the scratch folder of a round's own step, made
  where it is missing (`step_scratch.make`). It writes only that folder and its
  marker, and no log and no index.

Interface 9 adds one call that lets several calls share their reads:

- `reading()`: a context manager. Each call reads another round's log once while the
  log is unchanged, however many of its stages' needs ask about it; calls made inside
  one `with reading():` block share those reads, and the launcher's tick runs its whole
  pass in one. A log that changes is read again, and nothing is kept past the block.

Interface 10 adds one call for the launcher's queue:

- `launch_results(launches, since=None, steps=None)`: for each launcher request id,
  the rounds step its launch claimed (or, through `steps`, the step its job was queued
  for) when that step records its own result, and the verdict recorded from inside
  that launch, or None while there is none.

Interface 11 adds two calls for whoever orders work by urgency level, such as the
launcher's queue:

- `levels()`: the configured urgency levels in order, each with its `name`, `order`,
  `runs` (`alone`, `batched` or `never`), `plain`, `asks` and `doc`.
- `build_levels(stages)`: for each `(round, stage)` of `stages`, the level its open
  build is at, in the order asked: its newest recorded level (`level`, `as_set`,
  `order`, `rank`, `configured`), or for a build marked urgent before levels the plain
  level at rank 0 with `old_urgent` true, or None for a stage whose open build has
  neither, or that has no open build. A stage with no open build that a park mark covers
  (`mark --park`, its own or its project's) gives the configured level that never runs,
  at rank 0, unless its build finished: a finished stage gives None whatever mark
  covers it, as the list leaves it out.

Interface 12 adds to interface 4's call, for a queue that waits for a build's verdict:
`check_due` may answer `check-waits-verdict`, and every answer carries `early`.

Interface 13 adds one call for whoever puts what is next in a line of its own, such as
a notice:

- `next_line(name, stage=None)`: one line of what is next for a stage of a round, or
  for the round's own step, made from `moxi rounds next`'s group of it with the
  launcher's queue read, and who must act (`none`, `operator` or `lead`).

Interface 14 adds one call for the launcher's queue, which hands rounds the jobs that
ended so its driver can take the next step of a round from the records alone:

- `drive_due(ended=())`: writes a `drive.ended` for each job that ended, with the
  `launch` of its run, hands in a build or fix job that ran, and drives its round and
  the other due ones, up to `drive.per_tick` rounds; gives for each job whether its
  round was `driven` or `put back`, and why. A claim of a build holds the driver off
  until an end with the claim's `launch` is handed over, so until the launcher hands
  ends over the driver goes no further than the first job that claimed.

A read never writes: no log, no generated file, and not the index either, the
exceptions being `make_step_scratch`, which makes a step's scratch folder and its
marker and nothing else, and `drive_due`, which is no read but the driver's wake. Where the
index is behind a log, or there is none, the read works the answer out from the log
itself and leaves the index as it found it.

A round whose log can't be read is returned as unreadable, with the file and the
line, wherever it would be one row among others; it is never left out and never given
as empty. What a command refuses, its call raises: every error is a
`moxi_rounds.errors.RoundsError`, with `reason`, `fix` and the `exit_code` the
command exits with.
"""

from __future__ import annotations

import functools
from collections.abc import Callable, Mapping, Sequence
from contextlib import AbstractContextManager

from . import export, listing, needs, open_builds, showing, step_scratch, waits
from . import step_launch as launch_reads
from .errors import BadArgument


def _one_read[**P, R](call: Callable[P, R]) -> Callable[P, R]:
    """`call`, run inside one `needs.reading()` block of its own, or the caller's."""
    @functools.wraps(call)
    def within(*args: P.args, **kwargs: P.kwargs) -> R:
        with needs.reading():
            return call(*args, **kwargs)
    return within


def reading() -> AbstractContextManager[None]:
    """A block whose calls share their reads of other rounds (interface 9): inside it,
    each round's log a need asks about is read once while it is unchanged, and read
    again once it changes. Nothing is kept past the block."""
    return needs.reading()

#: The two listings of rounds, as `status` names them: the rounds that are open, and
#: the ones that are open no longer, however each ended.
_OPEN = "open"
_CLOSED = "closed"


@_one_read
def rounds(project: str | None = None, status: str = _OPEN) -> dict:
    """The rounds of every project, or of `project`: with `status` `"open"` the open
    ones, with `"closed"` the ones that have ended.

    Gives `{"computed", "project", "ended", "rounds", "unreadable", "no_folder"}`.
    Each of `rounds` is `{"name", "project", "folder", "status", "flow", "lead",
    "step", "counts", "standing", "ended"}`, where `lead` is the round's lead as
    `{"name", "from"}`, `from` being `"round"` for the round's own and `"project"` for
    its project's, or None with neither, and `step` is the step the round is at as
    `{"step", "stage", "state"}`, or None for a round at no step. A round whose log
    can't be read is `{"name", "project", "folder", "unreadable": {"reason", "fix"}}`;
    such a round is in both listings, since nothing says which it belongs in. `unreadable` names each project whose own log can't be
    read, and `no_folder` each project whose rounds folder can't be worked out.

    Raises `BadArgument` for any other `status`, `Refused` when `project` names a
    round, and `UnknownProject` or `NoFolder` for a project with no rounds folder.
    """
    if status not in (_OPEN, _CLOSED):
        raise BadArgument(f"{status!r} is no listing of rounds",
                          f'say status="{_OPEN}" for the open rounds or '
                          f'status="{_CLOSED}" for the ones that have ended')
    return listing.rounds(project, ended=status == _CLOSED, refresh=False).data()


@_one_read
def round_data(name: str) -> dict:
    """The round `name`, `<project>/<slug>`: its head (`name`, `project`, `slug`,
    `folder`, `notice`, `status`, `ended`, `description`, `lead`, `parent`,
    `inherits`, `flow`, `steps`, `step`, `close`, `skips`, `stages`, `step_workers`, `step_claims`, `versions`,
    `standing`, `trace`, `threads`, `register_unreadable`) and its records (`builds`, `waits`, `decisions`,
    `questions`, `rulings`, `verdicts`, `history`). `close` is None for a round that has ended;
    for an open one it is `{"waits"}`, what its close waits for, a line each. The
    record `waits` holds the round's waiting items, open and done, and `decisions`
    its decisions, open and ruled. `lead` is the round's lead as `rounds()` gives
    it: `{"name", "from"}`, or None.

    A round whose log can't be read is `{"name", "project", "slug", "folder",
    "notice", "unreadable": {"file", "line", "problem", "reason", "fix"}}` and nothing
    else.

    Raises `Refused` for a project's key, `BadName` or `BadArgument` for a name that
    is neither, `UnknownProject` or `NoFolder` for a project with no rounds folder,
    and `NoRound` for a round that was never opened.
    """
    return showing.data(showing.show(name, refresh=False))


@_one_read
def waiting() -> dict:
    """What waits on the operator, across every project: `{"computed", "project",
    "open", "answered", "parked", "waits", "misfiled", "decisions", "builds",
    "switches", "stuck", "unreadable", "no_folder"}`.
    `open`, `answered` and `parked` hold the questions, each as the entry a questions
    export gives it: `open` those put to the operator, each with `since`, the rulings
    made since it was asked (`{"count", "newest"}`), and `replied` where a reply of the
    operator's may answer it; `answered` the open ones marked answered, an agent's to
    word, each with its `answered` mark. `waits` each open waiting item of an open
    round, with its round, and `misfiled` those the lead marked agents' work;
    `decisions` each major decision of an open round not yet ruled, as its entry;
    `builds` each open build to look at. `switches` each open switch of an open round
    that is the operator's, as `{"round", "id", "key", "what", "how", "needs", "stage",
    "answer", "pick", "step", "due", "by", "at", "asks", "once_done"}`: `pick` is the
    lead's recommendation, `on` or `off`, None while none is on record; `asks` is `answer` for
    one that waits on the operator's on or off, due or not, `step` for a due step only
    the operator does, and `mark` when an answered-off install question only needs its
    mark; `once_done` is the command that answers it. It is read from
    the log and the core, one `moxi config <module> show --json` per module in the
    listing; a key whose install question the core reads answered is listed only when
    the operator still owes its mark.
    `stuck` holds notices about a go without a live claim and still owed to the
    operator, each as `{"round", "text", "at"}`.
    `unreadable` names each log that can't be read, whose rows are not here."""
    return listing.waiting(refresh=False).data()


@_one_read
def questions(name: str, view: str | None = None) -> dict:
    """The questions of the round or the project `name`, written out: `{"of",
    "project", "round", "view", "computed", "entries", "ratify", "covers", "later",
    "ended", "left", "unreadable"}`, the open entries first, the parked
    ones after, then a round's decisions to ratify. A question's entry carries
    `prepared`, the newest answer prepared for it with whether it is `current`, when
    one was. For a round that
    has ended, `ended` says how and `left` holds its questions whose records still
    read as open or parked: they wait for a new round and are no entries. `view` is for a round, and is
    `"docket"`, `"ratify"` (the decisions not yet ruled of its finished builds, which
    `covers` names, as the project's `ratify` setting picks them, with the major ones
    of unfinished builds in `later`), or None for both.

    A project's export names the rounds it could not read in `unreadable` and holds
    the rest. Raises `Unreadable` for a round, or a project's own log, that can't be
    read: there is then nothing to write out. Raises `BadName` or `BadArgument` for a
    name or a view that can't be used, `Refused` for a view given with a project,
    `UnknownProject` or `NoFolder` for a project with no rounds folder, and `NoRound`
    for a round that was never opened.
    """
    return export.questions_of(name, view=view).data()


@_one_read
def builds(repo: str | None = None) -> dict:
    """The open builds of every project, or with `repo` (a project's key) those that
    build in that repo, each with its state read from git now: `{"computed", "repo",
    "builds", "unreadable", "no_folder"}`.

    Each of `builds` is `{"round", "stage", "repo", "branch", "target", "base",
    "state", "by", "why", "head", "target_head", "target_before", "merge_base",
    "has_own_commits", "hand_merge", "idle", "drop_by", "shares", "problem"}`. `state`
    is `gone`, `empty`, `building`, `merged` or `unclear`, and `by` and `why` say what
    gave it.
    `head` is the build's head, `target_head` the target's, `target_before` what the
    target was when the build reached it, `merge_base` the merge base of a head off
    the target, and `hand_merge` the merge that brought a head merged by hand.
    `has_own_commits` is true for an `empty` build that holds commits of its own. `idle`
    is true for a `building` build whose head is older than its round's `idle_days`.
    `drop_by` says who may drop it: `lead` for one with no work a drop could lose, else
    `operator`, as for one that can't be read.
    `shares` holds `{"round", "stage", "relation"}` for each open build of the same
    repo and target that shares commits with it, `relation` being this build's to it:
    `inside` (its range is a strict part of the other's), `contains` (the other's is a
    strict part of its own) or `overlaps` (neither, equal ranges among them). A build that can't be read has its
    `{"reason", "fix"}` in `problem`, and None for each field of its state.
    `unreadable` names each round whose log can't be read, whose builds are not here,
    and `no_folder` each project whose rounds folder can't be worked out.

    Raises `BadArgument` for a `repo` with no name and `UnknownProject` for one the
    projects list does not hold.
    """
    return open_builds.read(repo).data()


@_one_read
def operator_items() -> dict:
    """What waits on the operator's answer across every project, read with git off: no
    git and no build listed. `{"open", "decisions", "waits",
    "unreadable", "jobs", "answered", "owed", "switches", "stuck"}`.

    `open` holds every open question and `decisions` every decision put to the operator,
    major or minor, as `waiting()` lists them. A decision not put to the operator is
    left out. Both keep `{"project", "round", "id", "text", "at"}`: `round` is the
    round, `<project>/<slug>`, or None for a question on the project's own list. Each
    open question also carries its kind, blocks, option keys and lines, current prepared
    lean, asker, origin, references (`see`, empty when none), asked time, records that
    put it to the operator, `since`
    rulings and newest unpaired `replied` mark. `jobs` holds each open waiting item only
    the operator can do (`B<n>.W<k>`), not a fix a rejected decision owes, as
    `{"holder", "id", "text", "at"}`. `switches` holds each open switch that is the
    operator's, as `waiting()` lists them, as `{"project", "round", "id", "text", "at"}`
    with the switch's fields (`key`, `what`, `how`, `needs`, `stage`, `answer`, `pick`,
    `step`, `due`, `by`, `asks`, `once_done`); its `text` is its key or what it is, then its
    `how`. A switch is read from the log and the core, one `moxi config <module> show
    --json` per module in the listing; a key whose install question the core reads
    answered is listed only when the operator still owes its mark. `answered` holds the open questions the operator
    answered and an agent owes. `owed` counts the other work agents owe: those fixes and
    the waits marked as agents' work. `waits` counts the jobs and those marked waits, so
    subtracting the jobs leaves the marked count. `unreadable` is how many logs can't be
    read, whose items are therefore not here. `stuck` holds the go notices from
    `waiting()`. Parked questions and builds are left out.

    The `questions` section of the connector's `startup` tool is built from this alone;
    the shape of that section is written in the connector's provider interface, in its
    module `moxi_connector.provider`."""
    found = listing.waiting(refresh=False, read_git=False).data()
    return {
        "open": [_open_item(entry) for entry in found["open"]],
        "decisions": [_item(entry) for entry in found["decisions"]
                      if entry.get("not_put") is None],
        "waits": sum(waits.is_job(entry["id"]) for entry in found["waits"])
                 + len(found["misfiled"]),
        "unreadable": len(found["unreadable"]),
        "jobs": [_wait_item(entry) for entry in found["waits"]
                 if waits.is_job(entry["id"])],
        "answered": [_item(entry) for entry in found["answered"]],
        "owed": (sum(not waits.is_job(entry["id"]) for entry in found["waits"])
                 + len(found["misfiled"])),
        "switches": [_switch_item(entry) for entry in found["switches"]],
        "stuck": found["stuck"],
    }


def _item(entry: dict) -> dict:
    """A question or decision of `waiting()` as `operator_items()` gives it."""
    holder = entry["holder"]
    project, _, slug = holder.partition("/")
    return {"project": project, "round": holder if slug else None, "id": entry["id"],
            "text": entry.get("text"), "at": entry.get("at")}


def _open_item(entry: dict) -> dict:
    """An open question with its asking context and what happened after it."""
    prepared = entry.get("prepared") or {}
    lean = prepared.get("recommend") if prepared.get("current") else None
    return {
        **_item(entry),
        "kind": "question",
        "blocks": entry.get("blocks"),
        "options": [{"key": option["key"], "line": option.get("text")}
                    for option in entry.get("options") or ()],
        "lean": lean,
        "asked_by": entry.get("by"),
        "from": entry.get("from"),
        "see": list(entry.get("see") or ()),
        "asked_at": entry.get("at"),
        "put": list(entry.get("put") or ()),
        "since": entry.get("since"),
        "replied": entry.get("replied"),
    }


def _wait_item(entry: dict) -> dict:
    """A waiting item only the operator can do."""
    return {"holder": entry["round"], "id": entry["id"], "text": entry.get("text"),
            "at": entry.get("at")}


#: The fields of a switch `operator_items()` keeps beside an item's own.
_SWITCH_FIELDS = ("key", "what", "how", "needs", "stage", "answer", "pick", "step", "due",
                  "by", "asks", "once_done")


def _switch_item(entry: dict) -> dict:
    """A switch of the operator's: an item, with the switch's fields."""
    said = entry.get("key") or entry.get("what")
    how = entry.get("how")
    return {"project": entry["round"].partition("/")[0], "round": entry["round"],
            "id": entry["id"], "text": f"{said}: {how}" if how else said,
            "at": entry.get("at"), **{key: entry.get(key) for key in _SWITCH_FIELDS}}


@_one_read
def queue_work() -> list[dict]:
    """Every step across every open round whose active worker record has `queued` set
    and that `moxi rounds next` reports as ready with no waits (interface 2).

    Each row is `{"round", "stage", "step", "role", "brief", "brief_sha256", "harness"}`,
    where `brief` is a full path to the brief file and `harness` is the harness text as
    given (or None). Writes nothing.
    """
    return launch_reads.queue_work()


@_one_read
def step_launch(name: str, step: str, stage: str | None = None) -> dict:
    """What a launch for `step` (on `stage` for a stage step, None for a round's own
    step) of the round `name` needs (interface 2).

    Returns `{"round", "stage", "step", "cwd", "branch", "tier", "models",
    "default_model", "role", "lead", "work"}`. `cwd` is the build's worktree for a
    stage step and the round's folder for a round's own step; `branch` is the build's
    branch or None; `tier` and `work` come from `next`'s reads (`build`, `draft`,
    `check`, `recheck`, or the step's own name); `models` maps each harness named for
    that tier in `[models]` to its model name, and `default_model` holds the single
    model when the tier is written as one string. Writes nothing.

    Raises `BadArgument` or `BadName` for invalid arguments, `UnknownProject`,
    `NoFolder`, `NoRound` or `Unreadable` for a round that can't be read, and `Refused`
    for a step not in the round's flow, a mismatched stage, or a stage not commissioned
    or already finished.
    """
    return launch_reads.step_launch(name, step, stage)


@_one_read
def check_due(name: str, stage: str) -> dict:
    """Whether the check of `stage` in the round `name` is due to be run now (interface
    4), as `moxi rounds next` and the check's own records read it.

    Returns `{"round", "stage", "due", "reason", "detail", "cwd", "lead", "tip",
    "run", "early"}`. With `due` false, `reason` is the first that applies of, in this order,
    `build-ended` (no open build), `check-passed-at-tip`, `check-failed-at-tip` (a run
    at the tip failed and none passed there), `check-not-ready` (`next` reads the check
    step as other than ready), `check-in-line` (a check of the stage waits in the
    machine's check line or holds a place of its lock), `check-on-lane` (a check of the
    stage placed on a lane from that line, while its waiter lives), `check-in-cloud` (the
    stage's cloud request at the tip is asked, being sent or sent with no recorded end,
    less than the project's `cloud_check.wait_s` ago), `check-driven` (another check of
    the build holds its build's lock), `check-step-owned` (the
    check step has a worker record, a name or `queued`) and, from interface 12,
    `check-waits-verdict` (the project's check table sets `wait_for_verdict` and the
    stage's verification does not count at the tip), and `detail` says it in a line; both are None when due. `cwd` is the build's worktree, `lead` the round's
    lead's name and `tip` the branch's tip, each None where it can't be read. `run` is
    `{"n", "exit", "log"}` for the run a `-at-tip` reason names (its event number, exit
    code, None when it was ended at its time limit, and output file), else None.
    `early` (interface 12) is true with `check-waits-verdict` where the table's
    `precheck_before_verdict` names any part, and false on every other answer. Takes
    no lock and writes nothing.

    Raises `BadArgument` or `BadName` for invalid arguments, and `UnknownProject`,
    `NoFolder`, `NoRound` or `Unreadable` for a round that can't be read.
    """
    return launch_reads.check_due(name, stage)


@_one_read
def next_line(name: str, stage: str | None = None) -> dict:
    """One line of what is next for `stage` of the round `name`, or with `stage` None for
    the round's own step it is at (interface 13), made from `moxi rounds next`'s group of
    it, with the launcher's queue read once.

    Returns `{"line", "step", "state", "needs", "driver"}`. `line` is one line, such as
    `next: B3 verify-build ready: job x-1 running` or `next: B3 check waiting: <why>`,
    with an unread queue said at its end; `next: the round is closed` for a round that
    ended, `next: B3 left the plan` for a stage out of the plan, `next: B3 finished` for
    a finished stage with no switch due. `step` and `state` are the group's, None where
    the line names no step. `needs` says who must act: `none` only where an open queue
    job carries the step (one waiting behind another counts) or the stage is finished
    with nothing due; `operator` for a question or switch that is the operator's;
    `lead` for everything else, a queue that can't be read included. `driver` is true
    where the driver queued the step at the build's tip and no job carries it yet, which
    makes `needs` `none`; where a job's end at that tip spent the driver's key, the line
    says so and how to free it. Runs no trial merge and writes nothing.

    Raises `BadArgument` or `BadName` for invalid arguments, and `UnknownProject`,
    `NoFolder`, `NoRound` or `Unreadable` for a round that can't be read.
    """
    from . import next_step

    return next_step.next_line(name, stage)


def drive_due(ended: Sequence[Mapping] = ()) -> list[dict]:
    """The driver's wake from the launcher's queue (interface 14). `ended` holds the
    queue jobs that ended since the last call, each `{"round", "stage", "step", "job",
    "state", "run", "launch", "handoff", "started"}`, `launch` the launcher's request id
    of the run that ended: rounds writes each one's `drive.ended` (with `launch`), hands
    in a build or fix job that ran from its `handoff` file, and drives its round; then
    it drives the other due rounds (the sweep's of every open round with a switch on
    included), up to `drive.per_tick` rounds in all.

    A claim of a build since its commission holds the driver off until the queue run
    that made it ends: a `drive.ended` of its stage written after the claim, with the
    claim's `launch`, lets it go. A claim or an end with no `launch` matches nothing, so
    a claim by hand holds. Until the launcher calls this at each job's end, no end is
    handed over, and the driver goes no further than the first job that claimed.

    Returns, for each job, `{"job", "run", "round", "answer", "reason"}`: `answer` is
    `driven` where its round's drive ran to its end in this call, else `put back`, with
    `reason` `lock` (another process drives it), `per-tick`, or the error, and the round
    stays due. Writes the round logs and the due set; with every switch off it drives
    nothing."""
    from . import driving

    return driving.drive_due(ended)


@_one_read
def levels() -> list[dict]:
    """The urgency levels `[levels]` configures, in order (interface 11): each
    `{"name", "order", "runs", "plain", "asks", "doc"}`. Takes no lock and writes
    nothing. Raises `moxi.config.ConfigError` for a config that can't be read."""
    from . import levels as level_reads

    return [one.row() for one in level_reads.configured()]


@_one_read
def build_levels(stages) -> list[dict | None]:
    """For each `(round, stage)` of `stages`, the level its open build is at, in the
    order asked (interface 11). A build is open from its commission until it lands or
    ends, in a round that is open. Each answer is None for a stage with no open build, or
    whose open build has neither a level on record nor an urgent mark, apart from a
    stage with no open build that a park mark covers, which is at the level that never
    runs, rank 0, unless its build finished, which is None whatever mark covers it; else
    `{"level", "as_set", "order", "rank", "configured", "old_urgent"}`. `as_set` is what
    the level declared when it was set (`runs`, `lands_while_paused`, and `side`:
    `before`, `plain` or `after` the plain level), which every reader takes over the
    config. `order` is the level's configured order while its name is still configured
    on that side, else the edge of the side next to the plain level, `configured` false.
    A build marked urgent and with no level on record is at the plain level, rank 0,
    `old_urgent` true. Takes no lock and writes nothing.

    Raises `BadName`, `UnknownProject`, `NoFolder`, `NoRound` or `Unreadable` for a
    round that can't be read, and `Unreadable` for its project's log where a stage with
    no open build, no finished build and no mark of its own is asked."""
    from . import levels as level_reads

    return level_reads.build_levels([(name, stage) for name, stage in stages])


@_one_read
def stage_build(name: str, stage: str) -> dict:
    """One stage of the round `name`, read for that stage alone (interface 5).

    Returns `{"round", "stage", "state", "why", "repo", "branch", "origin", "origin_why",
    "lead", "worktree", "scratch"}`. `state` is `building` or `empty` for an open build
    git reads so; `gone`,
    `merged` or `unclear` for an open build git reads otherwise; `finished` or `dropped`
    for an ended one; `round closed`, `not commissioned` or `no such stage` where there
    is no open build; and `unreadable` where git or the projects list could not read it.
    `why` says what gave it. `repo` is the project key the stage builds in and `branch`
    its branch, None where neither its build nor the round's plan names them. `origin`
    is the URL `git remote get-url origin` gives in that project's root, or None with
    `origin_why`; no SSH host alias is resolved. `lead` is the round's lead's name, the
    round's own else its project's, or None. `worktree` and `scratch` are the open
    build's folders with `~` expanded (interface 7), each None where the stage has no
    open build. Takes no lock and writes nothing.

    Raises `BadArgument` or `BadName` for invalid arguments, and `UnknownProject`,
    `NoFolder`, `NoRound` or `Unreadable` for a round that can't be read.
    """
    return launch_reads.stage_build(name, stage)


@_one_read
def make_step_scratch(name: str, step: str) -> dict:
    """The scratch folder of the round's own step `step` of the round `name`, made
    where it is missing (interface 8).

    Returns `{"round", "step", "state", "why", "round_dir", "scratch"}`: `state` is
    `open` (the folder is there with this step's marker, made now or before), `stage
    step`, `no such step`, `round ended`, `foreign` (something is at the place without
    this step's marker) or `unmade` (the folder or marker could not be written).
    `round_dir` is the round's folder, and `scratch` is set only when `open`. This is
    the one call of this API that writes: only the folder and its marker, and no log
    and no index.

    Raises `BadArgument` or `BadName` for invalid arguments, and `UnknownProject`,
    `NoFolder`, `NoRound` or `Unreadable` for a round that can't be read.
    """
    return step_scratch.make(name, step)


def launch_results(launches, since: str | None = None, steps=None) -> dict:
    """For each launcher request id in `launches`, the step its launch claimed and the
    result recorded from inside it (interface 10): `{id: {"round", "step", "stage",
    "claimed": {"n", "at"} | None, "result": {"kind", "pass", "verdict", "report", "n",
    "at"} | None}}`.

    Only a claim of a step that records its own result is answered: verify-design,
    verify-build, ratify, retro or a report step of the round's flow. `since` widens the
    read to rounds that ended at or after it. `steps` maps an id to the `round_step` mark
    its job was queued with; an id there that no claim names is answered with `claimed`
    and `result` None when the mark's step records its own result. Rounds that can't be
    read are skipped; it takes no lock and writes nothing.
    """
    return launch_reads.launch_results(launches, since, steps)


@_one_read
def check_requests(project: str | None = None) -> dict:
    """Each open request for a check in a cloud session (interface 6), across every
    open round or those of `project`: `{"requests", "unreadable"}`. Each request is
    `{"round", "stage", "repo", "tip", "merge_base", "branch", "n", "at", "worktree"}`:
    the newest request of an open build whose result `moxi rounds check` has not
    recorded yet, one that says the check didn't finish included, `n` its line in the
    round's log and `worktree` the build's. `unreadable` names each round whose log can't
    be read. Takes no lock, reads no git and writes nothing.

    Raises `UnknownProject` or `NoFolder` for a `project` with no rounds folder.
    """
    from . import cloud_check

    return cloud_check.every_open_request(project)


@_one_read
def check_runs() -> list[dict]:
    """Each run that holds a place of this machine's check lock and still lives (interface
    3): a place whose holder record names a live rounds process (`check_line.holder`), or
    whose rounds process is gone while its run still runs (`check_line.orphan`), as the
    doctor's check lock row reads them. A record that names no run tag is left out.

    Each row is `{"check_lock", "run_tag", "expect_mib", "orphan"}`: the place's number,
    the run's `MOXI_RUN_TAG`, and the peak the check line expects of the run in MiB, by
    the rule it keeps room for a held run to grow by (`check_line.held_expect_mib`): the
    record's `expect_mib`, else its declared `memory_mib`, else `check_lock.need_mib` when
    above 0, else None. Settings
    that can't be read count as none set. Reads files only, takes no lock and writes
    nothing.
    """
    from moxi import config

    from . import check_line, checking
    from . import settings as own

    try:
        settings = own.load()
    except config.ConfigError:
        settings = {}
    limits = checking.lock_limits(settings)
    path = checking.lock_file()
    found = []
    for k in check_line.places(path, limits.at_once):
        place = check_line.slot_path(path, k)
        record, orphan = check_line.holder(place), False
        if record is None:
            record = check_line.orphan(place)
            orphan = record is not None
        tag = None if record is None else record.get("run_tag")
        if not isinstance(tag, str) or not tag:
            continue
        expect = check_line.held_expect_mib(check_line.Held(k, record, orphan=orphan),
                                            limits.need_mib)
        found.append({"check_lock": k, "run_tag": tag, "expect_mib": expect,
                      "orphan": orphan})
    return found


__all__ = [
    "build_levels",
    "builds",
    "check_due",
    "check_requests",
    "check_runs",
    "drive_due",
    "launch_results",
    "levels",
    "make_step_scratch",
    "next_line",
    "operator_items",
    "questions",
    "queue_work",
    "reading",
    "round_data",
    "rounds",
    "stage_build",
    "step_launch",
    "waiting",
]
