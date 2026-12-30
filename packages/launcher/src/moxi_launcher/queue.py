"""The run queue's verbs on jobs: add one, order or show it, replace its brief and
settings, hold and release it, take it out.

A queued job is an agent launch or a command waiting its turn. An agent job keeps a brief
(its text copied in at add, so a later edit of the file changes nothing) and the launch
settings passed beside it. A command job keeps its argv and runs it without a shell in its
folder. `add` checks
every setting before it writes anything:

- the brief: given and not empty (`no-brief`);
- the harnesses: an ordered list of names the catalog has, none twice, or `any` alone;
- each typed row (`model`, `effort`, `add_dir`, `max_budget_usd`, `run_limit_s`,
  `run_limit_calls`) by the catalog's own check of that row, on every harness the job may
  run on: each of its list, or for `any` each harness with an entry in rotation that
  takes the job's work (none checked when no entry does). A harness that lacks a row,
  refuses its value, cannot compose it at the job's target or cannot enforce its run
  limit is skipped. When every harness is skipped, the add is refused naming each;
  otherwise it is added with one warning per skipped harness. `--model` and `--preset`
  take a
  one-harness list (`needs-one-harness`);
- the build rows (`hand_in_root`, `stop_at_commit`): typed rows too, taken only by a job
  whose brief's rounds line names the role build or fix (`not-a-build-job`, naming the
  role read), the folder one that exists (`no-hand-in-root`). A run on a harness that
  doesn't offer one goes without it;
- the target: `headless` or `slot`; `terminal` is refused (`no-terminal`), since a tick
  has no terminal;
- the preset: one that exists and launches the job's harness; a rotation entry's own is
  refused (`entry-preset`), since the job-level preset would apply wherever it lands;
  one whose posture rows differ from `[defaults]` is refused (`off-posture-preset`);
- the folder: one that exists (`no-cwd`);
- who is told: where comms is installed, a configured comms queue owner, `--notify` or
  `queue.notify_default` (`no-notify`);
- a supplied declaration: accepted with a warning but not checked or kept, because the
  queue declares each run after it chooses the entry;
- a round's step (`--round`, `--step`, `--stage`; `moxi_launcher.round_step`): rounds'
  facts for it, the job's folder its worktree or the round's folder (a typed `--cwd`
  refused, `round-cwd`), held alone with `--one-per folder` for a round's own step
  unless `--one-per` is given; its work and its notify name, the round's lead, unless
  typed; and with no `--model`, its tier's model for every harness that can take the
  job's settings, else `no-tier-model` naming the tier and the first harness without one. An `--again`
  copy of a round step's job reads its step from rounds again, with the same checks; a
  command job takes none of the three flags;
- the wall clock: `--wall-clock-s`, a whole number of seconds from 60 to 86400, how long
  each of the job's runs may last before its waiter ends it; without it each run takes its
  entry's `wall_clock_s`. A job that sets a side of the pair (its `--wall-clock-s`, its
  `--run-limit-s`, or a `--preset` that sets `run_limit_s`) is refused when, on an entry
  in rotation it may run on, its bound is at or under its run limit
  (`wall-clock-under-run-limit`, naming the entry), each side its own where it sets it and
  the entry's (`wall_clock_s`, its preset's `run_limit_s`) where it does not. A job that
  sets neither side is not refused for an entry's own pair: the pick passes that entry
  over for it;
- the id: letters, digits, '.', '_' and '-', and safe as a folder name on every system:
  not all dots, not ending in a dot, not (before its first dot, in any case) a name
  Windows keeps for a device (`bad-value`); not held by a job not yet ended, in any case
  (`id-in-use`);
- a rounds fix brief: at most one job for its round and stage not yet ended
  (`fixer-in-queue`). `--handoff-of JOB` replaces a continuing fixer, or one held after a
  run, whose newest hand-off says `state: left`; the new job takes its chain, hand-off and
  waiters, and the old one ends `removed` (`not-a-handoff` when those facts do not hold).
  It takes no `--after` the same JOB (`after-its-handoff`);
- `--pre-merge`: refs that don't start with '-' (`bad-value`), and with `--cwd`, a folder
  in a git repository (`pre-merge-needs-git`; `pre-merge-git-unread` when git gives no
  answer about the folder, with why); a job with no `--cwd` runs where its preset
  resolves to, known only at the pick, where a folder outside git fails it
  `pre-merge-failed`;
- `--keep-open`: a slot run is left open after its first turn, where without it its
  waiter exits the session once that turn has ended (a headless run ends by itself);
- an entry to run on: an entry of the presets, in rotation or out of it, that takes the
  job's work on one of its harnesses (every entry, for `any`), else `no-entry-accepts`,
  naming the entries that take the work on another harness or saying none does. A
  presets file that can't be read is refused as it says. This check and the wall
  clock's read only the harnesses that can take the job's settings. When only entries out of
  rotation take it, the job is added with a warning naming them (in `--json`, the
  `warnings` list); a job's `--again` copy is checked the same way.

`--no-reuse` stores `reuse = false` in the job's settings: a queue setting like `after`,
not a launch row, so the job resolves the same rows as without it. Its runs launch fresh:
it never forks a fork base (`moxi_launcher.forkbase`), never holds for one and never
counts toward building one. `--again` copies it.

`--base FILE` stores the path of a base brief (`forkbase.BASE_BRIEF_FILE`), a queue
setting too: the job forks the base built from that file, shared with every job of its
work naming the same one, or starts fresh naming why. A file that can't be used is refused
at add (`no-base-brief`), and so is `--base` beside `--no-reuse` (`base-without-reuse`).
`--again` copies it; a `--no-reuse` given over the copy drops it, and a `--base` given
over a copied `--no-reuse` drops that.

A command job takes `--command -- ARGV`, a non-empty list of non-empty words. It takes
none of an agent launch's brief, harness, model, effort, add-dir, target, preset, budget
or declaration rows. Its work defaults to `command`, its folder defaults to where `add`
runs, and its harness store column is `command`.

`--after ID` binds at add to the job that holds that id then: the one not yet ended, else
the newest ended one. An id no job holds is kept unbound and read again at each tick.
`--again JOB` copies an ended job's brief and settings, its harness list in its order
included, and lays the flags given over them (a `--harness` given replaces the whole
list); its `after` bindings, declaration, place from `queue first` and fork-base build (a
base job's `base`) are not copied. Its urgent mark, round step, level and rank are; a copy
given a round step of its own leaves the copied level and rank behind, and a copy tied to
a build reads the build's level at the next tick.

`urgent` (`--urgent`) marks the job urgent (`queue_store.URGENT`): the pick takes it
ahead of every job of its level, rank and group that is not urgent, a job tied to a build
too. The mark comes from the add alone; nothing else sets or clears it.

ahead of every job in its group that is not urgent. The mark comes from the add alone;
nothing else sets or clears it.

Each job stands at an urgency level (`moxi_launcher.levels_read`): a job tied to a build
(its round step names a stage) at its build's, read from rounds; a job with no build at
the level `--level LEVEL` gave it (`level` and `rank` in its settings), at the plain level
without one, or while that level is no longer configured or no longer takes jobs. A
level is checked at add against rounds' levels, before anything is written: rounds there
with its levels (`level-needs-rounds`), a level it configures (`no-such-level`, naming
each with its doc), one that runs (`level-never`) and doesn't ask the operator
(`level-asks`), and none for a job tied to a build (`level-of-build`); `--rank N`, from -99
to 99 (`bad-rank`), goes only with a level, given or copied (`rank-without-level`). `add`
counts the jobs ahead of the new one as the walk does, and says when its build is parked
or its level can't be read.

`move_first` puts waiting, held or continuing jobs ahead of the other jobs of their walk
group, level and rank, in the order named (`first_rank` in their settings). With `clear`,
it puts them back in added order. It reads the levels its positions are counted by
before its write.

The order `add` counts, `show` and `replace` place and `move_first` positions by is
`queue list`'s and the pick's: the walk's merged project by project
(`queue_store.shared_order`, the projects read by `share.read`), so an urgent job, a job
put first and a job of any level but one that runs `alone` go ahead inside their own
project only.

`show` prints a job with its place in the walk and its level, the step it faults at pass
after pass (`queue_store.FAULTS`), and each run's hand-off file and its first line (or
that the run wrote none).

`hold` holds a waiting or continuing job by hand and `release` lets a held one (by hand,
or put aside by the tick) go back to what it was, its `faults` key cleared. `remove` takes out a job that has no run going; `remove --end` first ends a running
job's run (the launcher's exit for a slot, the tree ender for a headless run), and takes
the job out at once only when the run is gone by then; otherwise the job stays `running`,
marked ended by hand, holding its folder, and the run's one end settles it `removed`.
"""

from __future__ import annotations

import dataclasses
import os
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from moxi import exit as codes
from moxi import git, proc, times

from . import accounts, catalog, counting, levels_read, queue_store, quota, rotation, round_step, run_limit, share, store

#: The settings key holding the round step key `(round, stage, step, brief_sha256)` of a
#: job the tick's pull made (`moxi_launcher.round_pull`); a copy by `--again` drops it.
PULLED = "pulled"
#: What one unfinished job holds: its folder's git repository, or only its folder.
ONE_PER = ("repo", "folder")
#: The settings key of `--notify-on`, and the one value it takes.
NOTIFY_ON = "notify_on"
NOTIFY_ON_VALUES = ("failed",)
#: The settings key marking a job whose notify name `--notify` gave: its submitter named
#: itself, and hears of the job's end (`notice_needs`).
NOTIFY_GIVEN = "notify_given"
#: The settings key naming the fix job a fresh fix job replaced from its hand-off.
HANDOFF_OF = "handoff_of"
#: The settings key `queue replace --fresh` writes: how many runs the job had then. The
#: run after those starts from the brief alone, and no run of the job reads the hand-off
#: it took over (`HANDOFF_OF`) while the key stands. A replace without `--fresh` drops it.
FRESH = "fresh_after_runs"
#: The typed rows a job may set, as the launch's rows.
TYPED_ROWS = ("model", "effort", "add_dir", "max_budget_usd", "run_limit_s",
              "run_limit_calls", catalog.HAND_IN_ROOT, catalog.STOP_AT_COMMIT)
#: The typed rows only a build or fix job takes, and the roles of a brief that make one.
BUILD_ROWS = (catalog.HAND_IN_ROOT, catalog.STOP_AT_COMMIT)
BUILD_ROLES = ("build", "fix")
#: Agent-only settings refused when explicitly given to a command job, by field and flag.
COMMAND_TAKES_NO = {
    "base_brief_file": "--base",
    "brief_file": "--brief-file", "harness": "--harness", "model": "--model",
    "effort": "--effort", "add_dir": "--add-dir", "target": "--target",
    "pre_merge": "--pre-merge", "preset": "--preset", "run_limit_s": "--run-limit-s",
    "run_limit_calls": "--run-limit-calls", "max_budget_usd": "--max-budget-usd",
    "keep_open": "--keep-open", "declaration": "--declaration", "reuse": "--no-reuse",
    "handoff_of": "--handoff-of",
    "round": "--round", "step": "--step", "stage": "--stage",
    "hand_in_root": "--hand-in-root", "stop_at_commit": "--stop-at-commit",
    "counts_for": "--counts-for",
}
#: Settings an `--again` copy leaves behind: they belong to the job they were given to
#: (`base` to the fork-base build a base job ran for, the wait clocks to its waits).
NOT_COPIED = ("after", "declaration", "declared_name", "again_of", "first_rank",
              HANDOFF_OF,
              FRESH,
              "held_from", "no_entry_since", "waits_since",
              queue_store.FAULTS,
              "base",
              "check_owed",
              "drive_owed",
              "drive_owed_tried_at",
              "drive_owed_tries",
              "pulled",
              "count_apart", "count_wait")
#: Stored wait clocks that `queue show` and the queue page show as settings.
SHOWN_TIME_SETTINGS = frozenset({"no_entry_since", "waits_since"})
_ID = re.compile(r"^[A-Za-z0-9._-]+$")
#: The names Windows keeps for devices: no file or folder may be one of them, with or
#: without an extension, in any case.
DEVICE_NAMES = frozenset(["CON", "PRN", "AUX", "NUL",
                          *(f"COM{n}" for n in range(10)), *(f"LPT{n}" for n in range(10))])
_ANY = "any"
#: The warning for an obsolete declaration supplied to an agent queue job.
DECLARATION_WARNING = ("the queue declares each run for the lane that takes it; the "
                       "supplied --declaration value is not kept and stays unused")


class QueueRefused(catalog.Refused):
    """A queue verb refused, with its own short code."""

    def __init__(self, code: str, problem: str, hint: str, *, row: str | None = None,
                 exit_code: int = codes.REFUSED) -> None:
        self.code = code
        self.exit_code = exit_code
        super().__init__(row, problem, hint)


@dataclass(frozen=True)
class Said:
    """What a queue verb prints and returns: its lines, its data and its exit code."""

    lines: tuple[str, ...]
    data: Mapping[str, Any]
    exit_code: int = codes.OK


@dataclass(frozen=True)
class Asked:
    """What `queue add` is given. None (or empty) is a flag not given."""

    brief_file: str | None = None
    job_id: str | None = None
    harness: str | None = None
    model: str | None = None
    effort: str | None = None
    cwd: str | None = None
    add_dir: Sequence[str] = ()
    target: str | None = None
    work: str | None = None
    after: Sequence[str] = ()
    pre_merge: Sequence[str] = ()
    one_per: str | None = None
    chain: str | None = None
    notify: str | None = None
    #: `failed` for `--notify-on failed`: the notify name is told of a failure or a
    #: cut-off only, and a `done` end needs the tender (`notice_needs`).
    notify_on: str | None = None
    preset: str | None = None
    run_limit_s: int | None = None
    run_limit_calls: int | None = None
    max_budget_usd: float | None = None
    hand_in_root: str | None = None
    stop_at_commit: bool | None = None
    keep_open: bool | None = None
    wall_clock_s: int | None = None
    again: str | None = None
    #: The unended fix job this new fix job replaces from its `state: left` hand-off.
    handoff_of: str | None = None
    declaration: str | None = None
    #: False for `--no-reuse`: the job never forks a fork base, holds for one or counts
    #: toward building one. None leaves it on (or as `--again` copies it).
    reuse: bool | None = None
    #: `--base`: the base brief file whose base the job forks.
    base_brief_file: str | None = None
    command: bool = False
    #: `--watcher`: a command job that only waits and reads, then ends (`counting`).
    watcher: bool = False
    argv: Sequence[str] = ()
    caller_cwd: str | None = None
    by: str | None = None
    urgent: bool = False
    #: `--level` and `--rank`: the level a job with no build stands at, and its rank.
    level: str | None = None
    rank: int | None = None
    #: A round's step (`--round`, `--step`, `--stage`): the job runs in its folder, on
    #: its tier's model, with its work, telling the round's lead.
    round: str | None = None  # noqa: A003 -- the flag's own name
    step: str | None = None
    stage: str | None = None
    #: `--counts-for BUILD`: the build a job nothing else ties is counted to in usage.
    counts_for: str | None = None


@dataclass(frozen=True)
class _HarnessCannot:
    """Why one harness cannot carry the first typed setting that rules it out."""

    row: str
    reason: str
    hint: str
    code: str
    exit_code: int


# -- add ----------------------------------------------------------------------------------


def add(asked: Asked, *, env: Mapping[str, str] | None = None, comms: Any = ...,
        notify_default: str | None = None, rounds: Any = ...,
        found_step: round_step.Step | None = None,
        step_key: Sequence[str] | None = None,
        levels: levels_read.Reader | None = None) -> Said:
    """Check `asked` and add its job, waiting. Raises a refusal with nothing written.
    `rounds` is rounds' read API (found as installed when left out); the pull passes the
    step's facts it read (`found_step`) and the step key its `added` event carries.
    `levels` reads the levels the jobs ahead are counted by and `--level` is checked
    against (made from `rounds` when left out)."""
    here = asked.caller_cwd or os.getcwd()
    conn = store.connect(env=env)
    reader = levels if levels is not None else levels_read.Reader(rounds)
    try:
        base = _again(conn, asked.again) if asked.again else None
        command = asked.command or bool(base and base.is_command)
        if asked.watcher and not command:
            raise QueueRefused("watcher-needs-command",
                               "--watcher marks a command job, and this job is no command",
                               "give --command --watcher -- ARGV", row="watcher",
                               exit_code=codes.USAGE)
        if asked.argv and not command:
            raise QueueRefused("argv-without-command", "an argv was given without --command",
                               "give --command before -- ARGV", exit_code=codes.USAGE)
        if command:
            return _add_command(conn, asked, base, here, env=env, comms=comms,
                                notify_default=notify_default, levels=reader,
                                found_step=found_step, step_key=step_key)
        if asked.handoff_of is not None and asked.handoff_of.casefold() in {
                dep.casefold() for dep in asked.after}:
            raise QueueRefused(
                "after-its-handoff", f"--after and --handoff-of both name "
                f"{asked.handoff_of}, which ends as the new job takes its place",
                f"leave --after {asked.handoff_of} out", row="after",
                exit_code=codes.USAGE)
        # An `--again` copy of a round step's job reads its step from rounds again, so its
        # folder and its tier's models are the step's now; its work and notify name are
        # the copied job's, as with any copy.
        kept_step = base.settings.get(round_step.ROUND_STEP) if base else None
        copied_step = found_step is None and not (asked.round or asked.step or asked.stage) \
            and isinstance(kept_step, Mapping)
        if found_step is None and (asked.round or asked.step or asked.stage):
            found_step = round_step.facts(asked.round, asked.step, asked.stage, api=rounds)
        elif copied_step:
            found_step = round_step.facts(kept_step.get("round"), kept_step.get("step"),
                                          kept_step.get("stage"), api=rounds)
        step_led = found_step is not None and not copied_step
        if found_step is not None and asked.cwd is not None:
            raise round_step.refuse_place("cwd")
        brief = _brief(asked.brief_file, here, base)
        settings = {k: v for k, v in (base.settings if base else {}).items()
                    if k not in NOT_COPIED}
        _counts_for(settings, asked, stepped=found_step is not None, brief=brief)
        harnesses = harness_list(asked.harness if asked.harness is not None
                                 else (base.harnesses if base else None))
        settings["harness"] = harnesses
        work = asked.work or (found_step.work if step_led else None) \
            or (base.work if base else rotation.WORKS[0])
        _name_ok("work", work)
        # A round's own step runs in the round's folder, in a notes repository every
        # round of its project shares: it holds that folder alone.
        own_step = step_led and found_step.stage is None
        laid = _lay_settings(settings, asked, harnesses=harnesses, work=work, brief=brief,
                             here=here, env=env, tier=found_step,
                             step_cwd=found_step.cwd if found_step is not None else None,
                             one_per=ONE_PER[1] if own_step else None)
        can_run_on, cannot, preset = laid.can_run_on, laid.cannot, laid.preset
        if found_step is not None:
            settings[round_step.ROUND_STEP] = found_step.mark()
            settings[round_step.ROUND_TIER] = round_step.tier_of(found_step)
        if step_key is not None:
            settings[PULLED] = list(step_key)
        settings["caller_cwd"] = here
        at_launch = []
        if preset is not None:
            at_launch = _preset_ok(preset, harnesses[0], env, target=settings["target"])
            settings["preset"] = preset
        _bound_over_run_limit(settings, can_run_on, work, env)
        notify = asked.notify or (found_step.lead if step_led else None) \
            or (base.notify if base else None) \
            or (found_step.lead if found_step is not None else None) or notify_default
        if notify is None:
            notify = _notify_default()
        _notify_ok(notify, comms)
        _notify_on(settings, asked.notify_on)
        _notify_given(settings, asked, notify, base.notify if base else None)
        _base_of(settings, asked, here)
        if base is not None:
            settings["again_of"] = base.job_id
        if asked.urgent:
            settings[queue_store.URGENT] = True
        _level_of(settings, asked, reader)
        job_id = asked.job_id or _default_id(conn, asked.brief_file, base)
        _id_ok(job_id)
        if asked.handoff_of is not None and job_id.casefold() == asked.handoff_of.casefold():
            raise QueueRefused(
                "not-a-handoff", f"the new job has the hand-off job's id {job_id}",
                f"give the new job its own id; {asked.handoff_of}'s id would clear "
                f"{asked.handoff_of}'s hand-off", row=HANDOFF_OF)
        settings["after"] = [_bind(conn, dep) for dep in asked.after]
        # A skipped harness's entry is none this job can run on.
        warnings = [*at_launch, *_skip_warnings(cannot),
                    *_entries_ok(work, can_run_on if harnesses is not None else None, env,
                                 skipped=cannot)]
        if asked.declaration is not None:
            warnings.append({"code": "declaration-not-used",
                             "said": DECLARATION_WARNING})
        job_dir = str(settings.get("cwd") or here)
        decision: dict[str, Any] = {}
        decide = _fix_add_decision(conn, asked, brief, env, decision)
        job = queue_store.add(conn, job_id=job_id, by=asked.by or _actor(env),
                              work=work, harness=harness_column(harnesses),
                              chain=asked.chain or job_id, notify=notify or None,
                              cwd=job_dir, brief=brief, settings=settings,
                              step_key=step_key, decide=decide)
        ahead = _ahead(conn, job, reader)
    finally:
        conn.close()
    urgent = ", urgent" if job.urgent else ""
    line = f"queued {job.job_id} (work {work}, {_harness_words(harnesses)}{urgent}); " \
           f"{ahead} ahead of it"
    handoff_lines = ()
    if decision:
        handoff_lines = (f"handed off from {decision['from']}: {decision['handoff']}",)
        moved = decision["moved"]
        if moved:
            handoff_lines += (f"moved after {decision['from']} to {job.job_id}: "
                              + ", ".join(moved),)
    lines = (line, *_level_lines(job, reader), *handoff_lines,
             *(f"warning: {w['said']}" for w in warnings))
    return Said(lines, {"outcome": "queued", "job": job.as_json(), "ahead": ahead,
                        "warnings": warnings})


def _fix_add_decision(conn, asked: Asked, brief: str,
                      env: Mapping[str, str] | None, result: dict[str, Any]):
    """The atomic add decision for a rounds fix brief, or None for another brief."""
    fixed = round_step.brief_round(brief)
    if fixed is None and asked.handoff_of is None:
        return None

    def decide(added: queue_store.Job,
               open_jobs: list[queue_store.Job]) -> Sequence[queue_store.AddChange]:
        if fixed is None or fixed.role != "fix":
            if asked.handoff_of is not None:
                raise QueueRefused(
                    "not-a-handoff", "the new brief is not a rounds fix brief",
                    "leave --handoff-of off", row=HANDOFF_OF)
            return ()
        matching = [job for job in open_jobs if _same_fix(job, fixed)]
        if asked.handoff_of is None:
            if matching:
                raise _fixer_in_queue(matching[0], fixed, env)
            return ()
        source = next((job for job in open_jobs
                       if job.job_id == asked.handoff_of), None)
        if source is None:
            raise QueueRefused(
                "not-a-handoff", f"job {asked.handoff_of} is unknown or has ended; "
                "there is nothing to hand off from",
                "leave --handoff-of off", row=HANDOFF_OF)
        if not _same_fix(source, fixed):
            raise QueueRefused(
                "not-a-handoff", f"job {source.job_id} is not a fix job of "
                f"{fixed.round} {fixed.stage}",
                "leave --handoff-of off", row=HANDOFF_OF)
        other = next((job for job in matching if job.seq != source.seq), None)
        if other is not None:
            raise _fixer_in_queue(other, fixed, env)
        if source.state in ("launching", "running"):
            raise QueueRefused(
                "not-a-handoff", f"job {source.job_id} is {source.state}; its run is going",
                "wait for its run to end", row=HANDOFF_OF)
        if not source.runs:
            raise QueueRefused(
                "not-a-handoff", f"job {source.job_id} has never run; it is not a hand-off",
                f"remove {source.job_id} and add the new job without --handoff-of",
                row=HANDOFF_OF)
        if source.state not in ("continuing", "held"):
            raise QueueRefused(
                "not-a-handoff", f"job {source.job_id} is {source.state}, not waiting "
                "from a finished run",
                f"remove {source.job_id} and add the new job without --handoff-of",
                row=HANDOFF_OF)
        from . import tick

        run = source.last_run or {}
        handoff = tick.handoff_path(source, run, env)
        if tick.handoff_result(source, run, env).state != "left":
            raise QueueRefused(
                "not-a-handoff", f"job {source.job_id}'s newest run left no state: left "
                "hand-off",
                f"remove {source.job_id} and add the new job without --handoff-of",
                row=HANDOFF_OF)
        kept = {**added.settings,
                HANDOFF_OF: {"id": source.job_id, "seq": source.seq,
                             "handoff": str(handoff)}}
        changes = [queue_store.AddChange(
            added.seq,
            {"chain": asked.chain or source.chain, "settings": kept})]
        moved: list[str] = []
        for waiting in open_jobs:
            if waiting.seq == source.seq:
                continue
            after = list(waiting.settings.get("after") or [])
            rebound = [_rebind_after(binding, source, added) for binding in after]
            if rebound == after:
                continue
            moved.append(waiting.job_id)
            changes.append(queue_store.AddChange(
                waiting.seq, {"settings": {**waiting.settings, "after": rebound}}))
        text = (f"queue: {source.chain}: {source.job_id} ended removed, handed off to "
                f"{added.job_id}.")
        changes.append(queue_store.AddChange(
            source.seq,
            {"state": "removed", "reason": "handed-off"},
            (queue_store.NewEvent("removed", {"reason": "handed-off",
                                               "job": added.job_id}),
             *tick.notices(conn, source, text, f"handed-off:{source.seq}",
                           needs=queue_store.NEEDS_NOTHING))))
        result["from"] = source.job_id
        result["handoff"] = str(handoff)
        result["moved"] = moved
        return changes

    return decide


def _same_fix(job: queue_store.Job, fixed: round_step.BriefRound) -> bool:
    """Whether `job` is a rounds fix job for `fixed`'s round and stage."""
    found = round_step.brief_round(job.brief)
    return (found is not None and found.role == "fix" and found.round == fixed.round
            and found.stage == fixed.stage)


def _rebind_after(binding: object, source: queue_store.Job,
                  added: queue_store.Job) -> object:
    """Move one `after` binding from a handed-off job to its replacement."""
    if not isinstance(binding, Mapping):
        return binding
    seq = binding.get("seq")
    job_id = binding.get("id")
    by_seq = seq == source.seq
    by_unbound_id = (seq is None and isinstance(job_id, str)
                     and job_id.casefold() == source.job_id.casefold())
    if not by_seq and not by_unbound_id:
        return binding
    return {"id": added.job_id, "seq": added.seq, "end": None}


def _fixer_in_queue(job: queue_store.Job, fixed: round_step.BriefRound,
                    env: Mapping[str, str] | None) -> QueueRefused:
    """The state-specific refusal for a second fix job of one build. It names
    `--handoff-of` only for a job whose newest run left a `state: left` hand-off, and
    `queue replace` for a job the queue re-queued."""
    from . import requeue, tick

    problem = (f"{fixed.round} {fixed.stage} already has a fix job not yet ended: "
               f"{job.job_id} ({job.state}); one fixer works a build at a time")
    if job.state in ("launching", "running"):
        hint = (f"{job.job_id} goes on by itself if it hands off; add a fix job for this "
                "build once it has ended")
    elif (job.state in ("continuing", "held") and job.runs
          and tick.handoff_result(job, job.last_run or {}, env).state != "left"):
        goes_on = ("goes on by itself" if job.state == "continuing" else
                   "is held after a run; release it to let it go on")
        hint = (f"{job.job_id} {goes_on}; its newest run left no state: left hand-off, "
                f"so to give the rest a fresh brief instead, remove it (moxi launcher "
                f"queue remove {job.job_id}), then add yours")
    elif job.state == "continuing":
        hint = (f"{job.job_id} goes on by itself from its hand-off; to give the rest a "
                f"fresh brief instead, hold it first (moxi launcher queue hold "
                f"{job.job_id}), then add yours with --handoff-of {job.job_id}")
    elif job.state == "held" and job.runs:
        hint = (f"{job.job_id} is held after a run; add yours with --handoff-of "
                f"{job.job_id}, or release it to let it go on")
    elif job.state == "waiting" \
            and ((job.last_run or {}).get("end") or {}).get(requeue.RUN_MARK):
        hint = (f"{job.job_id} was re-queued and runs again by itself; to give it a new "
                f"brief in its place, replace it (moxi launcher queue replace "
                f"{job.job_id} --brief-file FILE)")
    else:
        hint = (f"write one brief with every open finding (moxi rounds brief "
                f"{fixed.round} {fixed.stage} --role fix --report FILE), then queue it "
                f"in place of {job.job_id} (moxi launcher queue remove {job.job_id}); "
                f"for a split on purpose, add this group once {job.job_id} has ended")
    return QueueRefused("fixer-in-queue", problem, hint)


def _add_command(conn, asked: Asked, base: queue_store.Job | None, here: str, *,
                 env: Mapping[str, str] | None, comms: Any,
                 notify_default: str | None,
                 levels: levels_read.Reader | None = None,
                 found_step: round_step.Step | None = None,
                 step_key: Sequence[str | None] | None = None) -> Said:
    """Check and add one command job while `add` holds the store connection. The pull
    alone gives `found_step`, a round step the job carries, run in the step's folder and
    told to its lead, and `step_key`: `--round` and its kin stay refused here."""
    _command_takes(asked)
    inherited = base.command if base is not None and base.is_command else []
    argv = _argv_ok(asked.argv or inherited)
    settings = {k: v for k, v in (base.settings if base and base.is_command else {}).items()
                if k not in NOT_COPIED}
    settings.update(command=True, argv=argv, harness=["command"], target="headless")
    if found_step is not None:
        if asked.cwd is not None:
            raise round_step.refuse_place("cwd")
        settings["cwd"] = found_step.cwd
        settings[round_step.ROUND_STEP] = found_step.mark()
    if step_key is not None:
        settings[PULLED] = list(step_key)
    _lay_command(settings, asked, here)
    cwd = settings["cwd"]
    settings["caller_cwd"] = here
    notify = asked.notify or (base.notify if base else None) \
        or (found_step.lead if found_step is not None else None) or notify_default
    if notify is None:
        notify = _notify_default()
    _notify_ok(notify, comms)
    _notify_on(settings, asked.notify_on)
    _notify_given(settings, asked, notify, base.notify if base else None)
    work = asked.work or (base.work if base and base.is_command else "command")
    _name_ok("work", work)
    if base is not None:
        settings["again_of"] = base.job_id
    if asked.urgent:
        settings[queue_store.URGENT] = True
    _level_of(settings, asked, levels or levels_read.Reader(None))
    job_id = asked.job_id or _default_id(conn, None, base, fallback=argv[0])
    _name_ok("id", job_id)
    settings["after"] = [_bind(conn, dep) for dep in asked.after]
    job = queue_store.add(conn, job_id=job_id, by=asked.by or _actor(env), work=work,
                          harness="command", chain=asked.chain or job_id,
                          notify=notify or None, cwd=cwd, brief="", settings=settings,
                          step_key=step_key)
    ahead = _ahead(conn, job, levels)
    urgent = ", urgent" if job.urgent else ""
    line = f"queued {job.job_id} (work {work}, command{urgent}); {ahead} ahead of it"
    return Said((line,), {"outcome": "queued", "job": job.as_json(), "ahead": ahead,
                          "warnings": []})


@dataclass(frozen=True)
class _Laid:
    """What `_lay_settings` read on the way: the harnesses that can take the job's
    settings, those skipped and why, and the preset the job names."""

    can_run_on: list[str]
    cannot: list[tuple[str, _HarnessCannot]]
    preset: str | None


def _lay_settings(settings: dict[str, Any], asked: Asked, *,
                  harnesses: list[str] | None, work: str, brief: str, here: str,
                  env: Mapping[str, str] | None, tier: round_step.Step | None,
                  step_cwd: str | None, one_per: str | None) -> _Laid:
    """Lay an agent job's settings flags in `asked` over `settings` and check the job as
    it then stands, in `add`'s order: the typed rows, `needs-one-harness`, the target,
    the harnesses that can take the rows, the build rows, `tier`'s models, the wall
    clock, `--keep-open`, `--one-per` (`one_per` before the kept one when none is
    given), the folder (`step_cwd` over all), `--pre-merge`. `add` and `replace` share
    it; each checks its preset and wall-clock pair after it."""
    for name in TYPED_ROWS:
        value = getattr(asked, name)
        if name == "add_dir":
            value = [_absolute(p, here) for p in value] if value else None
        if name == catalog.HAND_IN_ROOT and value:
            value = _absolute(value, here)
        if value is not None:
            settings[name] = value
    preset = asked.preset if asked.preset is not None else settings.get("preset")
    for name, flag in (("model", "--model"), ("preset", "--preset")):
        if (preset if name == "preset" else settings.get(name)) and (
                harnesses is None or len(harnesses) != 1):
            raise QueueRefused("needs-one-harness", f"{flag} belongs to one harness, "
                               f"and the job names {_harness_words(harnesses)}",
                               f"give --harness with one harness beside {flag}",
                               row=name, exit_code=codes.USAGE)
    may_run_on = harnesses if harnesses is not None else _rotation_harnesses(work, env)
    target = asked.target if asked.target is not None else settings.get("target")
    settings["target"] = _target(target)
    cannot = [(harness, why) for harness in may_run_on
              if (why := _harness_cannot(harness, settings, settings["target"]))]
    can_run_on = [harness for harness in may_run_on
                  if not any(one == harness for one, _ in cannot)]
    if cannot and not can_run_on:
        code = (run_limit.UNREACHABLE
                if all(why.code == run_limit.UNREACHABLE for _, why in cannot)
                else "bad-value")
        exit_code = (cannot[0][1].exit_code
                     if all(why.exit_code == cannot[0][1].exit_code
                            for _, why in cannot) else codes.USAGE)
        raise QueueRefused(
            code,
            "no harness the job may run on can take all of its settings: "
            + "; ".join(why.reason for _, why in cannot),
            "leave out the settings those harnesses cannot take, or give --harness "
            "with one that takes them",
            row=cannot[0][1].row,
            exit_code=exit_code,
        )
    for name in TYPED_ROWS:
        if settings.get(name) is not None:
            settings[name] = check_row(can_run_on, name, settings[name],
                                       settings["target"])
    _build_rows_ok(settings, brief)
    if tier is not None:
        _tier_ok(tier, can_run_on, own_model=settings.get("model"))
    if asked.wall_clock_s is not None:
        settings["wall_clock_s"] = _wall_clock(asked.wall_clock_s)
    if asked.keep_open:
        settings["keep_open"] = True
    chosen = asked.one_per or one_per or settings.get("one_per") or ONE_PER[0]
    if chosen not in ONE_PER:
        raise QueueRefused("bad-value", f"--one-per is {chosen!r}",
                           f"give {' or '.join(ONE_PER)}", row="one_per",
                           exit_code=codes.USAGE)
    settings["one_per"] = chosen
    if step_cwd is not None:
        settings["cwd"] = _cwd_dir(step_cwd, here)
    elif asked.cwd is not None:
        settings["cwd"] = _cwd_dir(asked.cwd, here)
    elif settings.get("cwd"):
        settings["cwd"] = _cwd_dir(str(settings["cwd"]), here)
    if asked.pre_merge:
        settings["pre_merge"] = [_ref_ok(ref) for ref in asked.pre_merge]
    # A job with no --cwd runs where its preset resolves to, known only at the pick:
    # its pre-merge is checked there, and a folder outside git fails it then.
    if settings.get("pre_merge") and settings.get("cwd"):
        inside = _in_git(str(settings["cwd"]))
        if not inside.answered:
            raise QueueRefused("pre-merge-git-unread", "--pre-merge needs a folder in a "
                               f"git repository, and git gave no answer about "
                               f"{settings['cwd']}: {inside.said}",
                               "try again once git answers there, or leave --pre-merge "
                               "out", row="pre_merge")
        if not (inside.ok and inside.line == "true"):
            raise QueueRefused("pre-merge-needs-git", "--pre-merge needs a folder in a "
                               "git repository", "give --cwd in a git repository, or "
                               "leave --pre-merge out", row="pre_merge")
    return _Laid(can_run_on, cannot, preset)


def _skip_warnings(cannot: Sequence[tuple[str, _HarnessCannot]]) -> list[dict[str, Any]]:
    """One warning per harness the job will skip, and why."""
    return [
        {"code": "harness-setting-skip",
         "said": f"{why.reason}; the job will skip {harness}",
         "harness": harness,
         "row": why.row,
         "reason": why.reason}
        for harness, why in cannot
    ]


def _notify_ok(notify: str, comms: Any) -> None:
    """Refuse a job with no one to tell of its end where comms is installed and names
    no queue owner (`no-notify`)."""
    if not notify and _comms_installed(comms) and not _queue_owner(comms):
        raise QueueRefused("no-notify", "every queued job names someone to tell of its "
                           "end, and this one has no queue owner or named recipient",
                           "give --notify NAME, set queue.notify_default with moxi "
                           "config set launcher queue.notify_default NAME, or set comms "
                           "policy.queue_owner")


def _command_takes(asked: Asked) -> None:
    """Refuse an agent launch's setting given to a command job (`command-takes-no-*`)."""
    for name, flag in COMMAND_TAKES_NO.items():
        value = getattr(asked, name)
        if value is not None and value != () and value != []:
            row = name.removesuffix("_file")
            raise QueueRefused(f"command-takes-no-{row.replace('_', '-')}",
                               f"a command job takes no {flag}",
                               f"leave out {flag}; give the program and its arguments "
                               "after --", row=row, exit_code=codes.USAGE)


def _argv_ok(argv: Sequence[str]) -> list[str]:
    """A command job's argv, refused when empty or holding an empty word (`no-argv`)."""
    words = list(argv)
    if not words or not all(isinstance(word, str) and word for word in words):
        raise QueueRefused("no-argv", "a command job needs a non-empty argv",
                           "give --command -- PROGRAM [ARG ...]", row="argv",
                           exit_code=codes.USAGE)
    return words


def _lay_command(settings: dict[str, Any], asked: Asked, here: str, *,
                 keep_one_per: bool = False) -> None:
    """Lay a command job's settings flags in `asked` over `settings`: its wall clock, the
    watcher mark, `--one-per` and its folder (one that exists, `no-cwd`). `--watcher`
    drops a copied `one_per` unless `keep_one_per`."""
    if asked.wall_clock_s is not None:
        settings["wall_clock_s"] = _wall_clock(asked.wall_clock_s)
    if asked.watcher:
        # A watcher holds a folder place only with its own --one-per.
        settings[counting.WATCHER] = True
        if not keep_one_per:
            settings.pop("one_per", None)
    one_per = asked.one_per or settings.get("one_per") or (
        None if settings.get(counting.WATCHER) is True else ONE_PER[0])
    if one_per is not None and one_per not in ONE_PER:
        raise QueueRefused("bad-value", f"--one-per is {one_per!r}",
                           f"give {' or '.join(ONE_PER)}", row="one_per",
                           exit_code=codes.USAGE)
    if one_per is not None:
        settings["one_per"] = one_per
    settings["cwd"] = (_cwd_dir(asked.cwd, here) if asked.cwd is not None
                       else _cwd_dir(str(settings["cwd"]), here) if settings.get("cwd")
                       else here)


def _notify_on(settings: dict[str, Any], value: str | None) -> None:
    """Lay `--notify-on` over `settings` (an `--again` copy keeps the copied job's)."""
    if value is None:
        return
    if value not in NOTIFY_ON_VALUES:
        raise QueueRefused("bad-value", f"--notify-on is {value!r}",
                           f"give {' or '.join(NOTIFY_ON_VALUES)}", row=NOTIFY_ON,
                           exit_code=codes.USAGE)
    settings[NOTIFY_ON] = value


def _notify_given(settings: dict[str, Any], asked: Asked, notify: str,
                  kept_notify: str | None) -> None:
    """Mark `settings` `NOTIFY_GIVEN` when `--notify` is given; settings kept from a copied
    or replaced job keep its mark only while the notify name is still `kept_notify`."""
    if asked.notify:
        settings[NOTIFY_GIVEN] = True
    elif not kept_notify or notify != kept_notify:
        settings.pop(NOTIFY_GIVEN, None)


def _base_of(settings: dict[str, Any], asked: Asked, here: str) -> None:
    """Lay `--no-reuse` or `--base` over `settings`, each dropping the other an `--again`
    copy brought."""
    from . import forkbase

    if asked.base_brief_file is None:
        if asked.reuse is False:
            settings["reuse"] = False
            settings.pop(forkbase.BASE_BRIEF_FILE, None)
        return
    if asked.reuse is False:
        raise QueueRefused("base-without-reuse", "--base names a base to fork, and "
                           "--no-reuse starts every run fresh", "give one of the two",
                           exit_code=codes.USAGE)
    path = _absolute(asked.base_brief_file, here)
    try:
        forkbase.read_named(path)
    except (OSError, ValueError, store.TooLarge) as exc:
        raise QueueRefused("no-base-brief", f"the base brief {asked.base_brief_file} "
                           f"can't be used: {exc}", "give --base a UTF-8 file that says "
                           "what every job forking the base reads first") from None
    settings[forkbase.BASE_BRIEF_FILE] = path
    settings.pop("reuse", None)


def _ahead(conn, job: queue_store.Job, levels: levels_read.Reader | None = None) -> int:
    """How many jobs not yet launched are ahead of the new waiting `job` in the order
    `queue list` shows: the walk's key (`queue_store.walk_key`), held ones by the group
    they wait in, merged project by project (`queue_store.shared_order`). With no levels
    and one project, every one added before it, or, for an urgent job, every continuing
    job and every urgent one ahead of it. A job the walk passes over (parked, or its
    level unread) is not counted."""
    others = queue_store.jobs(conn, ("waiting", "held", "continuing"))
    placed = levels.place(others) if levels is not None else {}
    listed = queue_store.shared_order(others, placed,
                                      share.read(queue_store.jobs(conn)))
    before = next((n for n, other in enumerate(listed) if other.seq == job.seq),
                  len(listed))
    return sum(1 for other in listed[:before] if levels_read.walks(placed, other))


def _level_lines(job: queue_store.Job, levels: levels_read.Reader) -> tuple[str, ...]:
    """What `add` says of a new job the walk passes over: its build parked, or its
    level unread."""
    placed = levels.placed(job)
    if placed.parked and placed.build is not None:
        return (f"{job.job_id} is not picked while {placed.build[0]} {placed.build[1]} "
                f"is at level {placed.level}",)
    if not placed.read and placed.build is not None:
        return (f"{job.job_id} is not picked while the level of {placed.build[0]} "
                f"{placed.build[1]} can't be read",)
    return ()


def _level_of(settings: dict[str, Any], asked: Asked, levels: levels_read.Reader) -> None:
    """Lay `--level` and `--rank` over `settings`, checked; a job tied to a build takes
    its build's level, so a copied level and rank go from it. Refuses before anything
    is written."""
    tied = levels_read.tie_of(settings) is not None
    if tied:
        if asked.level is not None or asked.rank is not None:
            raise QueueRefused("level-of-build", "a build's job takes the build's level",
                               "leave out --level and --rank", row=levels_read.LEVEL,
                               exit_code=codes.USAGE)
        settings.pop(levels_read.LEVEL, None)
        settings.pop(levels_read.RANK, None)
        return
    if asked.rank is not None and not (
            levels_read.RANK_LOW <= asked.rank <= levels_read.RANK_HIGH):
        raise QueueRefused("bad-rank", f"--rank is {asked.rank}",
                           f"give a whole number from {levels_read.RANK_LOW} to "
                           f"{levels_read.RANK_HIGH}", row=levels_read.RANK,
                           exit_code=codes.USAGE)
    if asked.level is None:
        if asked.rank is not None and not settings.get(levels_read.LEVEL):
            raise QueueRefused("rank-without-level", "--rank orders a job within its "
                               "level, and the job has none", "give --level LEVEL beside "
                               "--rank", row=levels_read.RANK, exit_code=codes.USAGE)
        if asked.rank is not None:
            settings[levels_read.RANK] = asked.rank
        return
    if not levels.has_levels:
        raise QueueRefused("level-needs-rounds", "--level needs rounds, which names the "
                           f"levels, with its read API interface "
                           f"{levels_read.LEVELS_INTERFACE}",
                           "install moxi-rounds, or a newer one", row=levels_read.LEVEL)
    try:
        configured = levels.configured()
    except Exception as exc:  # noqa: BLE001 -- rounds' own words
        raise QueueRefused("level-unread", f"rounds' levels can't be read: {exc}",
                           "moxi config rounds check", row=levels_read.LEVEL) from None
    found = next((one for one in configured if one.get("name") == asked.level), None)
    if found is None:
        listed = "; ".join(f"{one.get('name')} ({one.get('doc') or 'no doc'})"
                           for one in configured)
        raise QueueRefused("no-such-level", f"rounds configures no level named "
                           f"{asked.level!r}", f"give one of: {listed}",
                           row=levels_read.LEVEL, exit_code=codes.USAGE)
    if found.get("runs") == levels_read.NEVER:
        raise QueueRefused("level-never", f"{asked.level} is a level of a build",
                           "add the job with --round ROUND --stage B<n> --step STEP, or "
                           "hold it with moxi launcher queue hold JOB",
                           row=levels_read.LEVEL)
    if found.get("asks"):
        raise QueueRefused("level-asks", f"{asked.level} asks the operator first, so a "
                           "job takes it only through its build", "add the job with "
                           "--round ROUND --stage B<n> --step STEP, and the build is "
                           "marked instead: moxi rounds mark ROUND B<n> --level "
                           f"{asked.level} --reason TEXT, which puts the question",
                           row=levels_read.LEVEL)
    settings[levels_read.LEVEL] = asked.level
    settings[levels_read.RANK] = (asked.rank if asked.rank is not None
                                  else levels_read.own_level(settings)[1])


def _again(conn, job_id: str) -> queue_store.Job:
    found = queue_store.find(conn, job_id)
    if found is None:
        raise _no_job(job_id)
    if not found.ended:
        raise QueueRefused("not-ended", f"job {job_id} is {found.state}, not ended",
                           "--again copies a job that has ended")
    return found


def _brief(path: str | None, here: str, base: queue_store.Job | None) -> str:
    if path is None:
        if base is not None:
            return base.brief
        raise QueueRefused("no-brief", "a queued job needs a brief",
                           "give --brief-file FILE", exit_code=codes.USAGE)
    try:
        text = Path(_absolute(path, here)).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise QueueRefused("no-brief", f"the brief {path} can't be read: {exc}",
                           "give a brief file that exists") from None
    if not text.strip():
        raise QueueRefused("no-brief", f"the brief {path} is empty",
                           "write what the job is to do in it")
    return text


def harness_list(value: str | Sequence[str] | None) -> list[str] | None:
    """The harnesses a job may run on, in its order, from `--harness`'s text (`a,b`, or
    `any`) or a stored list; None for `any`. Refuses a name the catalog lacks, a name
    twice and `any` beside a name (`bad-value`)."""
    if value is None:
        return None
    names = ([n.strip() for n in value.split(",")] if isinstance(value, str)
             else [str(n) for n in value])
    if names in ([], [""], [_ANY]):
        return None
    if _ANY in names:
        raise QueueRefused("bad-value", "any stands alone: it is every rotation entry",
                           "give any, or a list of harnesses", row="harness",
                           exit_code=codes.USAGE)
    for name in names:
        if name not in catalog.HARNESSES:
            raise QueueRefused("bad-value", f"no harness the catalog has is named {name!r}",
                               f"give one or more of {', '.join(catalog.HARNESSES)}, "
                               "comma-separated, or any", row="harness",
                               exit_code=codes.USAGE)
        if names.count(name) > 1:
            raise QueueRefused("bad-value", f"the harness {name} is named twice",
                               "name each harness once, in the order you prefer them",
                               row="harness", exit_code=codes.USAGE)
    return names


def harness_column(harnesses: Sequence[str] | None) -> str:
    """The job store's `harness` column: the list comma-joined in its order, or `any`."""
    return ",".join(harnesses) if harnesses else _ANY


def command_line(argv: Sequence[str]) -> str:
    """`argv` quoted as this system's shell would read it, for display only."""
    from .cli import command_line as quoted

    return quoted(argv)


def _harness_words(harnesses: Sequence[str] | None) -> str:
    if not harnesses:
        return "any harness"
    return "harness " + ", then ".join(harnesses)


def _wall_clock(value: object) -> int:
    if not rotation.wall_clock_ok(value):
        low, high = rotation.WALL_CLOCK_S
        raise QueueRefused("bad-value", f"--wall-clock-s is {value!r}, not a whole number "
                           f"of seconds from {low} to {high}",
                           f"give --wall-clock-s {rotation.WALL_CLOCK_DEFAULT_S}",
                           row="wall_clock_s", exit_code=codes.USAGE)
    return int(value)  # type: ignore[arg-type]


def _bound_over_run_limit(settings: Mapping[str, Any], harnesses: Sequence[str] | None,
                          work: str, env: Mapping[str, str] | None) -> None:
    """Refuse a job whose wall-clock bound would cut its run limit short on an entry in
    rotation it may run on, when it sets a side of that pair itself: its own
    `wall_clock_s`, its own `run_limit_s`, or a `preset` that sets `run_limit_s`. Each
    side is the job's own where it sets it, else the entry's. With no entry to check, a
    job that sets both sides itself is checked on them alone."""
    from . import presets

    try:
        found = presets.read(env=env)
    except Exception:  # noqa: BLE001 -- a presets file add can't read: no preset limit
        found = None
    preset = settings.get("preset")
    own_limit = settings.get("run_limit_s")
    sets_side = (settings.get("wall_clock_s") is not None or own_limit is not None
                 or (isinstance(preset, str)
                     and rotation.preset_run_limit(found, preset) is not None))
    if not sets_side:
        return
    checked = False
    for item in _rotation_entries(work, env):
        if harnesses is not None and item.harness not in harnesses:
            continue
        checked = True
        bound, limit = rotation.run_pair(settings, item, found)
        if not rotation.pair_holds(bound, limit):
            raise QueueRefused("wall-clock-under-run-limit", f"on rotation entry "
                               f"{item.name}, a run's wall-clock bound of {bound} s would "
                               f"end it before its run limit of {limit} s",
                               "give a --wall-clock-s above the run limit, or a lower "
                               "--run-limit-s", row="wall_clock_s", exit_code=codes.USAGE)
    own = settings.get("wall_clock_s")
    if not checked and own is not None and own_limit is not None \
            and not rotation.pair_holds(int(own), rotation.run_limit_value(own_limit)):
        raise QueueRefused("wall-clock-under-run-limit", f"--wall-clock-s {own} would "
                           f"end each run before its --run-limit-s {own_limit}",
                           "give a --wall-clock-s above the run limit",
                           row="wall_clock_s", exit_code=codes.USAGE)


def _rotation_entries(work: str, env: Mapping[str, str] | None) -> list[rotation.Entry]:
    """The entries in rotation that take `work`, in rotation order."""
    from . import presets

    try:
        found = presets.read(env=env)
    except Exception:  # noqa: BLE001 -- a presets file add can't read: no entry
        return []
    return [item for item in rotation.entries(found)
            if item.in_rotation and item.takes(work) and item.harness in catalog.HARNESSES]


def entries_taking(found, work: str, harnesses: Sequence[str] | None
                   ) -> list[rotation.Entry]:
    """The entries of the presets `found` that take `work` on one of `harnesses` (on any
    harness the catalog has, for None), in or out of rotation, in the file's order."""
    return [item for item in rotation.entries(found)
            if item.takes(work) and item.harness in catalog.HARNESSES
            and (harnesses is None or item.harness in harnesses)]


def entry_words(items: Sequence[rotation.Entry]) -> str:
    """Entries as a notice or refusal names them: `name (harness)`, comma-joined."""
    return ", ".join(f"{item.name} ({item.harness})" for item in items)


def _entries_ok(work: str, harnesses: Sequence[str] | None,
                env: Mapping[str, str] | None, *,
                skipped: Sequence[tuple[str, _HarnessCannot]] = ()
                ) -> list[dict[str, Any]]:
    """Refuse an agent job no entry of the presets, in rotation or out of it, takes on
    one of its harnesses (`no-entry-accepts`), naming the entries that take its work on
    another harness. When only entries out of rotation take it, the job is added and
    this returns the warning that says so; else no warning. `harnesses` are those that
    can take the job's settings; the refusal names the `skipped` ones and why."""
    from . import presets

    found = presets.read(env=env)
    mine = entries_taking(found, work, harnesses)
    if not mine:
        others = entries_taking(found, work, None)
        on = _harness_words(harnesses)
        if others:
            raise QueueRefused(
                "no-entry-accepts", f"no entry takes work {work} on {on}; it is taken "
                f"by {entry_words(others)}"
                + "".join(f"; the job skips {one}: {why.reason}" for one, why in skipped),
                "give --harness with one of those entries' harnesses, or add the work to "
                "an entry's accepts in the presets file", row="work")
        if not any(item.harness in catalog.HARNESSES
                   for item in rotation.entries(found)):
            hint = "add a rotation entry that accepts the work to the presets file"
        else:
            hint = ("give a --work an entry accepts, or add the work to an entry's "
                    "accepts in the presets file")
        raise QueueRefused(
            "no-entry-accepts", f"no entry of the presets takes work {work}, on any "
            "harness", hint, row="work")
    if any(item.in_rotation for item in mine):
        return []
    said = (f"only entries out of rotation take work {work} on "
            f"{_harness_words(harnesses)}: {entry_words(mine)}; the job waits until one "
            "is put back in rotation")
    return [{"code": "only-out-of-rotation", "said": said,
             "entries": [{"name": item.name, "harness": item.harness} for item in mine]}]


def _tier_ok(found: round_step.Step, can_run_on: Sequence[str], *,
             own_model: object) -> None:
    """Refuse a round step whose tier has no model for a harness that can take the job's
    settings, naming the first; a job with its own `--model` takes that."""
    if own_model is not None:
        return
    for harness in can_run_on:
        if found.model_for(harness) is None:
            raise round_step.no_tier_model(found, harness)


def _rotation_harnesses(work: str, env: Mapping[str, str] | None) -> list[str]:
    """The harnesses an `any` job may run on: each with an entry in rotation that takes
    `work`, in rotation order, once each."""
    out: list[str] = []
    for item in _rotation_entries(work, env):
        if item.harness not in out:
            out.append(item.harness)
    return out


def _harness_cannot(harness: str, settings: Mapping[str, object],
                    target: str | None) -> _HarnessCannot | None:
    """Why `harness` cannot carry the first typed row in `settings`, or None.

    A target not known yet leaves the modes check until the queue picks an entry. Run
    limits are still checked as headless, as they were before the queue learned modes.
    """
    from . import presets

    for name in TYPED_ROWS:
        value = settings.get(name)
        if value is None:
            continue
        row = catalog.row(harness, name)
        if row is None:
            return _HarnessCannot(
                name,
                f"{harness} takes no {name}",
                f"leave out --{name.replace('_', '-')}, give --harness without "
                f"{harness}, or set the row in the entry's preset",
                "bad-value",
                codes.USAGE,
            )
        try:
            checked = row.check(value)
            if name == "max_budget_usd" and not (
                    isinstance(checked, (int, float))
                    and not isinstance(checked, bool) and checked > 0):
                raise catalog.BadValue(
                    name,
                    f"--max-budget-usd is {value!r}, not above 0",
                    "give a number of dollars above 0",
                )
            if target is not None and row.harness is not None:
                mode, _, _ = presets.mode_of(harness, target)
                catalog.fit(harness, mode, {name: checked}, chosen=(name,))
            if name in run_limit.LIMITS:
                run_limit.refuse(harness, {name: checked,
                                           "target": target or "headless"})
        except catalog.NotTaken as exc:
            return _HarnessCannot(
                name,
                f"{harness} takes no {name} in {target}",
                exc.hint,
                exc.code,
                exc.exit_code,
            )
        except catalog.Refused as exc:
            return _HarnessCannot(
                name,
                f"{harness}'s {name}: {exc.problem}",
                exc.hint,
                exc.code,
                exc.exit_code,
            )
    return None


def harness_can(harness: str, settings: Mapping[str, object],
                target: str | None) -> tuple[str, str] | None:
    """The first typed row `harness` cannot carry and why, or None."""
    cannot = _harness_cannot(harness, settings, target)
    return (cannot.row, cannot.reason) if cannot is not None else None


def check_row(harnesses: Sequence[str], name: str, value: object,
              target: str | None = None) -> object:
    """`value` checked by each harness's row, preserving the refusal's own code.

    No harness checks only the queue's positive-budget rule. A target not known yet
    leaves the modes check until the queue picks an entry.
    """
    checked = value
    for one in harnesses:
        cannot = _harness_cannot(one, {name: value}, target)
        if cannot is not None:
            raise QueueRefused(cannot.code, cannot.reason, cannot.hint, row=name,
                               exit_code=cannot.exit_code)
        row = catalog.row(one, name)
        assert row is not None
        checked = row.check(value)
    if not harnesses and name == "max_budget_usd" and not (
            isinstance(checked, (int, float)) and not isinstance(checked, bool)
            and checked > 0):
        raise QueueRefused("bad-value", f"--max-budget-usd is {value!r}, not above 0",
                           "give a number of dollars above 0", row=name,
                           exit_code=codes.USAGE)
    return checked


def _build_rows_ok(settings: Mapping[str, Any], brief: str) -> None:
    """Refuse a `BUILD_ROWS` row in `settings` unless the brief's rounds line
    (`round_step.brief_round`) names the role build or fix, and a `hand_in_root` that is
    not an existing folder."""
    given = [name for name in BUILD_ROWS if catalog.is_set(settings.get(name))]
    if not given:
        return
    line = round_step.brief_round(brief)
    if line is None or line.role not in BUILD_ROLES:
        flag = "--" + given[0].replace("_", "-")
        read = ("has no rounds line naming a role" if line is None
                else f"names role {line.role}")
        raise QueueRefused("not-a-build-job", f"{flag} belongs to a build or fix job, and "
                           f"this job's brief {read}",
                           f"leave out {flag}, or give a brief moxi rounds brief wrote for "
                           "a build or fix; to rerun a job that carries it with another "
                           "brief, add the job without --again", row=given[0])
    catalog.refuse_hand_in_root(settings)


def _target(value: str | None) -> str | None:
    if value is None:
        return None
    if value == "terminal":
        raise QueueRefused("no-terminal", "a queued job can't run in a terminal: the tick "
                           "that starts it has none", "give --target headless or slot",
                           row="target", exit_code=codes.USAGE)
    if value not in rotation.TARGETS:
        raise QueueRefused("bad-value", f"--target is {value!r}",
                           f"give {' or '.join(rotation.TARGETS)}", row="target",
                           exit_code=codes.USAGE)
    return value


def _name_ok(what: str, value: str) -> None:
    if not value or not _ID.match(value):
        raise QueueRefused("bad-value", f"the {what} {value!r} is not letters, digits, "
                           "'.', '_' and '-'", f"give another {what}", row=what,
                           exit_code=codes.USAGE)


def _id_ok(job_id: str) -> None:
    """Refuse a job id that can't name its hand-off folder on every system: besides
    letters, digits, '.', '_' and '-', no id that is all dots, ends in a dot, or is (before
    its first dot, in any case) a name Windows keeps for a device."""
    _name_ok("id", job_id)
    if job_id.endswith(".") or job_id.split(".", 1)[0].upper() in DEVICE_NAMES:
        raise QueueRefused("bad-value", f"the id {job_id!r} can't name a folder on every "
                           "system: it ends in '.' or is a name Windows keeps for a device",
                           "give another id", row="id", exit_code=codes.USAGE)


def _ref_ok(ref: str) -> str:
    if not ref or ref.startswith("-"):
        raise QueueRefused("bad-value", f"the --pre-merge ref {ref!r} is empty or starts "
                           "with '-'", "give a branch, tag or commit", row="pre_merge",
                           exit_code=codes.USAGE)
    return ref


def _absolute(path: str, here: str) -> str:
    return os.path.normpath(os.path.join(here, os.path.expanduser(path)))


def _cwd_dir(path: str, here: str) -> str:
    cwd_dir = _absolute(path, here)
    if not os.path.isdir(cwd_dir):
        raise QueueRefused("no-cwd", f"the folder {cwd_dir} does not exist",
                           "make it, or give another --cwd", row="cwd")
    return cwd_dir


def _in_git(path: str) -> git.Answer:
    """git's answer to whether `path` is inside a git worktree: `ok` with `line` `true`
    when it is."""
    return git.run(path, "rev-parse", "--is-inside-work-tree", timeout_s=10)


def _preset_ok(preset: str, harness: str | None, env: Mapping[str, str] | None, *,
               target: str | None = None) -> list[dict[str, str]]:
    """Refuse a preset that is missing, of another harness, a rotation entry's own,
    or setting posture rows other than `[defaults]` that the prompts-off grant doesn't
    cover for a launch on `target` (`rotation.ungranted_rows`; an entry's default target
    when None). Returns the warning of a settings file that is left to the launch to
    judge."""
    from . import presets

    found = presets.read(env=env)
    kind, _, name = preset.partition(".")
    if kind not in presets.KINDS or not name:
        raise QueueRefused("bad-value", f"--preset is {preset!r}",
                           "name it as seat.NAME or project.NAME", row="preset",
                           exit_code=codes.USAGE)
    held = found.table(kind).get(name)
    if held is None:
        raise QueueRefused("no-preset", f"no {kind} preset is named {name!r}",
                           "moxi launcher presets list shows them", row="preset")
    own = held.harness or found.defaults.get("harness") \
        or catalog.launcher()["harness"].default
    if harness is not None and own != harness:
        raise QueueRefused("preset-harness", f"preset {preset} launches {own}, not "
                           f"{harness}", "name a preset of the job's harness", row="preset")
    entry = next((item for item in rotation.entries(found) if item.preset == preset), None)
    if entry is not None:
        raise QueueRefused(
            "entry-preset", f"preset {preset} is rotation entry {entry.name}'s own preset",
            "a queued job's --preset applies wherever it lands; leave --preset out, so "
            "the entry that takes it supplies its own; for an --again copy, queue a new "
            "job without --again", row="preset")
    given = rotation.preset_settings(held, found.defaults, str(own))
    if given is not None and given.problem is not None:
        raise QueueRefused("settings-unread", f"preset {preset}: {given.problem}",
                           catalog.unread_hint(given.value), row="preset")
    if rotation.ungranted_rows(held, found.defaults, str(own),
                               target or rotation.TARGETS[0], env=env):
        raise off_posture(preset)
    extra = (held.values.get(catalog.EXTRA) if catalog.EXTRA in held.values
             else found.defaults.get(catalog.EXTRA))
    if extra:
        source = f"preset {preset}" if catalog.EXTRA in held.values else "[defaults]"
        try:
            catalog.refuse_passthrough(str(own), extra, source=source)
        except (catalog.PassedPrompt, catalog.UnjudgedFlag) as exc:
            raise QueueRefused(exc.code, exc.problem, exc.hint, row="preset",
                               exit_code=exc.exit_code) from None
    if given is None or given.judged:
        return []
    return [{"code": "judged-at-launch",
             "said": f"the settings file {given.value} of preset {preset} is judged at "
                     "the launch, from the launch's own folder"}]


def off_posture(preset: str) -> QueueRefused:
    return QueueRefused("off-posture-preset", f"preset {preset} sets posture rows other "
                        "than [defaults], and only a rotation entry's own preset may",
                        "leave --preset out, so the entry's own preset is used",
                        row="preset")


def _notify_default() -> str:
    from . import settings

    try:
        return str(settings.current()["queue.notify_default"] or "")
    except Exception:  # noqa: BLE001 -- settings unreadable: no default
        return ""


def _comms_installed(comms: Any) -> bool:
    if comms is ...:
        from moxi import modules

        return modules.available("comms")
    return bool(comms)


def _refuse_held(conn, declaration: str, what: str) -> None:
    """Refuse `declaration-queued` when a job not yet ended holds `declaration`: a mark
    is used once, and a queued job uses its mark on its first run."""
    for other in queue_store.jobs(conn, tuple(s for s in queue_store.STATES
                                              if s not in queue_store.ENDED)):
        if other.settings.get("declaration") == declaration:
            raise QueueRefused("declaration-queued", f"declaration {declaration} is held "
                               f"by job {other.job_id}, which has not ended",
                               f"run moxi launcher declare again for this {what}",
                               row="declaration")


def refuse_queued_declaration(declaration: str, *,
                              env: Mapping[str, str] | None = None) -> None:
    """The `run` verb's check that no job not yet ended holds `declaration`, refused as
    `declaration-queued`; a launch log not made yet holds no job."""
    from moxi import store as core_store

    try:
        conn = store.connect(env=env, create=False)
    except core_store.StoreError:
        return
    try:
        _refuse_held(conn, declaration, "launch")
    finally:
        conn.close()


def _queue_owner(comms: Any) -> str:
    """The configured comms queue owner, or empty when comms or its owner interface is
    absent or unreadable."""
    if comms is ...:
        from moxi import modules

        if not modules.available("comms"):
            return ""
        found = modules.load("comms", interface=5)
        comms = found.api if found.ok else None
    read = getattr(comms, "queue_owner", None)
    if read is None:
        return ""
    try:
        return str(read() or "")
    except Exception:  # noqa: BLE001 -- unreadable policy supplies no owner
        return ""


def _default_id(conn, brief_file: str | None, base: queue_store.Job | None, *,
                fallback: str = "job") -> str:
    """The brief's file stem (or the copied job's id without its number), then `-<n>`,
    one past the highest such id the store holds."""
    if brief_file is not None:
        stem = Path(brief_file).stem
    else:
        stem = re.sub(r"-\d+$", "", base.job_id) if base else Path(fallback).name
    stem = re.sub(r"[^A-Za-z0-9._-]+", "-", stem).strip("-.") or "job"
    if stem.split(".", 1)[0].upper() in DEVICE_NAMES:
        stem = f"job-{stem}"
    taken = 0
    for job_id in queue_store.ids_like(conn, stem):
        tail = job_id[len(stem) + 1:]
        if tail.isdigit():
            taken = max(taken, int(tail))
    return f"{stem}-{taken + 1}"


def pulled_id(conn, stem: str) -> str:
    """The id of a job the pull makes: `stem` (the round's slug, its stage and step),
    then `-<n>`, one past the highest such id the store holds."""
    return _default_id(conn, None, None, fallback=stem)


def _bind(conn, dep: str) -> dict[str, Any]:
    """One `--after` binding: the job holding `dep` now, else unbound."""
    _name_ok("--after id", dep)
    found = queue_store.find(conn, dep)
    if found is None:
        return {"id": dep, "seq": None, "end": None}
    return {"id": dep, "seq": found.seq, "end": None}


def _actor(env: Mapping[str, str] | None) -> str:
    from . import first

    return first.actor(env)


# -- replace ------------------------------------------------------------------------------


#: The states of a job `replace` gives a new brief or argv.
REPLACEABLE = ("waiting", "held", "continuing")
#: The flags `queue replace` refuses (exit 2): what each asks is not a job's setting, and
#: the hint names what does it.
REPLACE_REFUSES = {
    "--again": ("a job's copy is a new job", "moxi launcher queue add --again JOB makes "
                "a new job from an ended one"),
    "--chain": ("a job keeps its chain in its own row", "remove the job and add a new "
                "one with --chain"),
    "--declaration": ("a queued job carries no declaration", "the queue declares each run "
                      "for the lane that takes it"),
    "--handoff-of": ("a hand-off makes a new fix job", "moxi launcher queue add "
                     "--handoff-of JOB replaces a fix job from its state: left hand-off "
                     "with a new job"),
    "--id": ("a job keeps its id", "remove the job and add a new one with --id"),
    "--level": ("a build's level is not a queued job's setting", "a build's level is set "
                "in rounds, on the build itself: moxi rounds mark ROUND B<n> --level LEVEL "
                "--reason TEXT, in a rounds that offers it (an older one lacks it); a job "
                "tied to no build takes its level at add: moxi launcher queue remove JOB, "
                "then add it again with --level LEVEL; moxi launcher queue first JOB "
                "moves a queued job ahead now"),
    "--rank": ("a build's rank is not a queued job's setting", "a build's rank is set in "
               "rounds, on the build itself: moxi rounds mark ROUND B<n> --rank N --reason "
               "TEXT, in a rounds that offers it (an older one lacks it); a job tied to no "
               "build takes its rank at add: moxi launcher queue remove JOB, then add it "
               "again with --level LEVEL --rank N; moxi launcher queue first JOB moves a "
               "queued job ahead now"),
    "--urgent": ("a job keeps the urgency it was added with", "moxi launcher queue first "
                 "JOB moves a queued job ahead; moxi launcher queue add --urgent marks a "
                 "new job urgent"),
}


def refuse_replace_flags(words: Sequence[str]) -> None:
    """Refuse the first of `words` (those before `--`) that `queue replace` takes not,
    as `replace-takes-no-<flag>` (exit 2), naming what does what it asks."""
    for word in words:
        flag = word.split("=", 1)[0]
        if flag in REPLACE_REFUSES:
            problem, hint = REPLACE_REFUSES[flag]
            raise QueueRefused(f"replace-takes-no-{flag[2:]}",
                               f"queue replace takes no {flag}: {problem}", hint,
                               exit_code=codes.USAGE)


def fresh_after(settings: Mapping[str, Any]) -> int | None:
    """The number of runs a job had when it was replaced with `--fresh`, or None."""
    value = settings.get(FRESH)
    return value if isinstance(value, int) and not isinstance(value, bool) else None


@dataclass(frozen=True)
class _Replacing:
    """A replace checked and ready to write: the row as it was read, what it becomes, the
    check that reads the other jobs in the store write, and the warnings."""

    job: queue_store.Job
    brief: str
    settings: dict[str, Any]
    columns: dict[str, Any]
    decide: Any
    warnings: list[dict[str, Any]]
    brief_was: str


def replace(job_id: str, asked: Asked, *, fresh: bool = False,
            env: Mapping[str, str] | None = None, comms: Any = ...,
            levels: levels_read.Reader | None = None) -> Said:
    """Give queued job `job_id` (waiting, held or continuing) the new brief or argv and
    the settings flags in `asked`, in its own row: its place, urgency, rank, runs, state
    and waiters stay, and every setting not given. Checked as `add` checks a job, on the
    job as it would stand; a refusal writes nothing. Works under the queue's lock, waited
    for up to `tick.SETTLE_WAIT_S` (`busy`, exit 75, without it); the checks that read
    other jobs run in the store write itself. `fresh` starts the job's next run from the
    brief alone. Nobody is told. The levels its place is counted by (`levels`, the
    installed rounds' when left out) are read once the lock is let go."""
    from moxi import files

    from . import tick

    here = asked.caller_cwd or os.getcwd()
    conn = store.connect(env=env)
    try:
        try:
            with files.lock(tick.lock_path(env), timeout_s=tick.SETTLE_WAIT_S):
                planned = _plan_replace(conn, job_id, asked, here, fresh=fresh, env=env,
                                        comms=comms)
                event = queue_store.NewEvent("replaced", {
                    "by": asked.by or _actor(env), "brief_was": planned.brief_was,
                    "settings_changed": _changed(planned), "fresh": fresh})
                new = queue_store.replace(conn, planned.job, brief=planned.brief,
                                          settings=planned.settings,
                                          columns=planned.columns, event=event,
                                          decide=planned.decide)
                if new is None:
                    raise QueueRefused("busy", f"job {job_id} changed while it was "
                                       "replaced", "try again",
                                       exit_code=codes.TEMPFAIL)
                walkable = queue_store.jobs(conn, queue_store.PICKABLE)
                everyone = queue_store.jobs(conn)
                waiters = [other.job_id for other in queue_store.jobs(conn)
                           if not other.ended and other.seq != new.seq
                           and _waits_after(other, new)]
        except files.LockTimeout:
            raise QueueRefused("busy", f"the queue's lock is held (a tick or a run's "
                               f"settling); job {job_id} is left as it was",
                               "try again", exit_code=codes.TEMPFAIL) from None
    finally:
        conn.close()
    placed = (levels if levels is not None else levels_read.Reader()).place(walkable)
    position = queue_store.positions(walkable, placed, share.read(everyone)).get(new.seq)
    if position is not None:
        place = f"kept place {position}"
    elif new.seq in placed:
        place = f"no place ({placed[new.seq].reason})"
    else:
        place = "held, no place"
    line = (f"replaced {new.job_id}: {place}, chain {new.chain}, {len(waiters)} job(s) "
            "waiting after it")
    warnings = planned.warnings
    lines = (line, *(f"warning: {w['said']}" for w in warnings))
    return Said(lines, {"outcome": "replaced", "job": new.as_json(), "position": position,
                        "waiting_after": waiters, "changed": event.detail["settings_changed"],
                        "warnings": warnings})


def _plan_replace(conn, job_id: str, asked: Asked, here: str, *, fresh: bool,
                  env: Mapping[str, str] | None, comms: Any) -> _Replacing:
    """Read `job_id` and check its replace, writing nothing."""
    job = _found(conn, job_id)
    if job.ended:
        raise QueueRefused("job-ended", f"job {job_id} has ended ({job.state})",
                           f"moxi launcher queue add --again {job_id} makes a new job "
                           "from it")
    if job.state not in REPLACEABLE:
        raise QueueRefused("job-running", f"job {job_id} is {job.state}: its run is going",
                           f"end it first with moxi launcher queue remove --end {job_id}, "
                           "or wait for its run to end")
    if job.settings.get("base"):
        raise QueueRefused("replace-kind", f"job {job_id} builds a fork base: its brief is "
                           "part of what its base is registered under",
                           "the queue adds and ends a base's job itself; leave it be",
                           exit_code=codes.USAGE)
    if job.is_command and asked.brief_file is not None:
        raise QueueRefused("replace-kind", f"job {job_id} is a command job, and "
                           "--brief-file gives an agent job's brief",
                           "give --command -- PROGRAM [ARG ...]", row="brief",
                           exit_code=codes.USAGE)
    if not job.is_command and asked.command:
        raise QueueRefused("replace-kind", f"job {job_id} is an agent job, and --command "
                           "gives a command job's argv", "give --brief-file FILE",
                           row="argv", exit_code=codes.USAGE)
    if asked.argv and not asked.command:
        raise QueueRefused("argv-without-command", "an argv was given without --command",
                           "give --command before -- ARGV", exit_code=codes.USAGE)
    if asked.watcher and not job.is_command:
        raise QueueRefused("watcher-needs-command",
                           "--watcher marks a command job, and this job is no command",
                           "give --command --watcher -- ARGV", row="watcher",
                           exit_code=codes.USAGE)
    own = next((dep for dep in asked.after if dep.casefold() == job.job_id.casefold()),
               None)
    if own is not None:
        raise QueueRefused("after-its-own", f"--after {own} names job {job.job_id} "
                           "itself, which would wait on its own end for ever",
                           f"leave --after {own} out", row="after")
    mark = job.settings.get(round_step.ROUND_STEP)
    mark = mark if isinstance(mark, Mapping) else None
    _tie_flags_ok(job, mark, asked)
    asked = dataclasses.replace(asked, round=None, step=None, stage=None)
    if job.is_command:
        return _plan_command(conn, job, asked, here, fresh=fresh, env=env, comms=comms)
    if mark is not None and asked.cwd is not None:
        raise round_step.refuse_place("cwd")
    brief = _brief(asked.brief_file, here, None)
    warnings = _brief_tie_ok(job, mark, brief)
    settings = dict(job.settings)
    _counts_for(settings, asked, stepped=mark is not None, brief=brief)
    harnesses = harness_list(asked.harness if asked.harness is not None
                             else job.harnesses)
    settings["harness"] = harnesses
    work = asked.work or job.work
    _name_ok("work", work)
    laid = _lay_settings(settings, asked, harnesses=harnesses, work=work, brief=brief,
                         here=here, env=env, tier=_kept_tier(job, mark), step_cwd=None,
                         one_per=None)
    at_launch = []
    if laid.preset is not None:
        at_launch = _preset_ok(laid.preset, harnesses[0], env)
        settings["preset"] = laid.preset
    _bound_over_run_limit(settings, laid.can_run_on, work, env)
    notify = asked.notify or job.notify or ""
    _notify_ok(notify, comms)
    _notify_on(settings, asked.notify_on)
    _notify_given(settings, asked, notify, job.notify)
    _base_of(settings, asked, here)
    if asked.after:
        settings["after"] = [_bind(conn, dep) for dep in asked.after]
    _fresh(settings, job, fresh=fresh)
    if asked.pre_merge and job.runs:
        warnings.append({"code": "pre-merge-after-run",
                         "said": f"--pre-merge is kept, but refs are merged only before a "
                                 f"job's first run, and {job.job_id} has run"})
    warnings = [*at_launch, *_skip_warnings(laid.cannot),
                *_entries_ok(work, laid.can_run_on if harnesses is not None else None, env,
                             skipped=laid.cannot),
                *warnings]
    fixed = round_step.brief_round(brief)
    after = settings.get("after") if asked.after else None

    def decide(row: queue_store.Job, open_jobs: list[queue_store.Job]) -> None:
        if fixed is not None and fixed.role == "fix":
            matching = [other for other in open_jobs if _same_fix(other, fixed)]
            if matching:
                raise _fixer_in_queue(matching[0], fixed, env)
        if after is not None:
            _cycle_ok(row, after, open_jobs)

    first = job.brief.strip().splitlines()[0] if job.brief.strip() else ""
    return _Replacing(job, brief, settings,
                      {"harness": harness_column(harnesses), "work": work,
                       "notify": notify or None,
                       "cwd": str(settings.get("cwd") or job.cwd)},
                      decide, warnings, first)


def _plan_command(conn, job: queue_store.Job, asked: Asked, here: str, *, fresh: bool,
                  env: Mapping[str, str] | None, comms: Any) -> _Replacing:
    """Check a command job's replace, writing nothing."""
    _command_takes(asked)
    settings = dict(job.settings)
    settings["argv"] = _argv_ok(asked.argv)
    # A flag sets a setting and clears none: a job's kept --one-per stays.
    _lay_command(settings, asked, here, keep_one_per=True)
    work = asked.work or job.work
    _name_ok("work", work)
    notify = asked.notify or job.notify or ""
    _notify_ok(notify, comms)
    _notify_on(settings, asked.notify_on)
    _notify_given(settings, asked, notify, job.notify)
    after = None
    if asked.after:
        settings["after"] = after = [_bind(conn, dep) for dep in asked.after]
    _fresh(settings, job, fresh=fresh)

    def decide(row: queue_store.Job, open_jobs: list[queue_store.Job]) -> None:
        if after is not None:
            _cycle_ok(row, after, open_jobs)

    return _Replacing(job, "", settings,
                      {"work": work, "notify": notify or None, "cwd": settings["cwd"]},
                      decide, [], command_line(job.command))


def _tie_flags_ok(job: queue_store.Job, mark: Mapping[str, Any] | None,
                  asked: Asked) -> None:
    """Refuse `--round`, `--stage` or `--step` that differ from the job's round step, and
    any of them on a job with none (`replace-tie`)."""
    for name in ("round", "stage", "step"):
        given = getattr(asked, name)
        if given is None:
            continue
        if mark is None:
            raise QueueRefused("replace-tie", f"job {job.job_id} is tied to no round step, "
                               f"and --{name} {given} would tie it to one",
                               "a job keeps its build; remove it and add the new one "
                               f"with --{name}", row=name)
        if given != mark.get(name):
            raise QueueRefused("replace-tie", f"job {job.job_id} is a job of "
                               f"{_step_words(mark)}, and --{name} {given} names another",
                               "a job keeps its build; remove it and add the new one",
                               row=name)


def _brief_tie_ok(job: queue_store.Job, mark: Mapping[str, Any] | None,
                  brief: str) -> list[dict[str, Any]]:
    """Refuse a new brief whose rounds line names another round or stage than the job's
    round step, or, for a job with none, than its old brief's line (`replace-tie`).
    Returns the warning for a brief with no line where the old one had one."""
    new = round_step.brief_round(brief)
    old = round_step.brief_round(job.brief)
    if new is None:
        if old is None:
            return []
        return [{"code": "no-build-line",
                 "said": f"the new brief has no rounds line: {job.job_id} is no longer "
                         f"read as a job of {old.round} {old.stage}"}]
    if mark is not None:
        held, words = (mark.get("round"), mark.get("stage")), _step_words(mark)
    elif old is not None:
        held, words = (old.round, old.stage), f"{old.round} {old.stage}"
    else:
        return []
    if (new.round, new.stage) != held:
        raise QueueRefused("replace-tie", f"job {job.job_id} is a job of {words}, and the "
                           f"new brief's rounds line names {new.round} {new.stage}",
                           "a job keeps its build; remove it and add the new one",
                           row="brief")
    return []


#: What `--counts-for` takes: a build as `<round>:<stage>`, with no space.
_BUILD = re.compile(r"[^\s:]+:[^\s:]+")


def _counts_for(settings: dict[str, Any], asked: Asked, *, stepped: bool,
                brief: str) -> None:
    """Lay `--counts-for` over `settings`, or check the one an `--again` copy or a
    replace keeps, against the job as it now stands: refused where the value is no
    build (`bad-value`) and where the job's round step (`stepped`) or its brief's rounds
    line already ties it to its build (`counts-for-tied`). It sets the runs' label in
    usage alone: no place in the order, no tie and no round step."""
    named = asked.counts_for if asked.counts_for is not None \
        else settings.get(round_step.COUNTS_FOR)
    if named is None:
        return
    if not isinstance(named, str) or not _BUILD.fullmatch(named):
        raise QueueRefused("bad-value", f"--counts-for is {named!r}, which names no "
                           "build", "give the build as ROUND:STAGE, such as "
                           "project/round:B1", row=round_step.COUNTS_FOR,
                           exit_code=codes.USAGE)
    fixed = round_step.brief_round(brief)
    if stepped or fixed is not None:
        how = "its round step" if stepped else "its brief's rounds line"
        raise QueueRefused("counts-for-tied", f"the job is counted to its build by {how}, "
                           f"and --counts-for {named} names one for a job nothing ties",
                           "leave --counts-for out" if asked.counts_for is not None
                           else "the job copied or replaced was named with --counts-for: "
                           "add the new one without --again, or with a brief that has "
                           "no rounds line", row=round_step.COUNTS_FOR)
    settings[round_step.COUNTS_FOR] = named


def _step_words(mark: Mapping[str, Any]) -> str:
    stage = f" {mark.get('stage')}" if mark.get("stage") else ""
    return f"{mark.get('round')}{stage} step {mark.get('step')}"


def _kept_tier(job: queue_store.Job, mark: Mapping[str, Any] | None
               ) -> round_step.Step | None:
    """A round step job's step as the tier kept on it gives it, for `no-tier-model`;
    rounds is not read again."""
    tier = job.settings.get(round_step.ROUND_TIER)
    if mark is None or not isinstance(tier, Mapping):
        return None
    return round_step.Step(
        round=str(mark.get("round")), stage=mark.get("stage"), step=str(mark.get("step")),
        role=mark.get("role"), cwd=job.cwd, branch=None, tier=tier.get("tier"),
        lead=None, work=job.work,
        models={str(k): str(v) for k, v in (tier.get("models") or {}).items()},
        default_model=tier.get("default_model"))


def _fresh(settings: dict[str, Any], job: queue_store.Job, *, fresh: bool) -> None:
    """Lay `--fresh` over `settings`: the count of the job's runs, or no key without it."""
    settings.pop(FRESH, None)
    if fresh:
        settings[FRESH] = len(job.runs)


def _changed(planned: _Replacing) -> list[str]:
    """The names of the settings, and of the `work` and `notify` columns, whose value the
    replace changes; the rank is no setting it writes."""
    was, now = planned.job.settings, planned.settings
    names = sorted(name for name in {*was, *now} - {queue_store.FIRST_RANK}
                   if was.get(name) != now.get(name))
    for column in ("work", "notify"):
        if planned.columns.get(column) != getattr(planned.job, column):
            names.append(column)
    return names


def _waits_after(other: queue_store.Job, job: queue_store.Job) -> bool:
    """Whether `other` waits `--after` `job`: bound by its `seq`, or not yet bound and by
    its id."""
    for binding in other.settings.get("after") or []:
        if not isinstance(binding, Mapping) or binding.get("released"):
            continue
        seq, dep = binding.get("seq"), binding.get("id")
        if seq == job.seq or (seq is None and binding.get("end") is None
                              and isinstance(dep, str)
                              and dep.casefold() == job.job_id.casefold()):
            return True
    return False


def _cycle_ok(job: queue_store.Job, after: Sequence[Any],
              open_jobs: Sequence[queue_store.Job]) -> None:
    """Refuse new `--after` bindings of `job` that, followed through each job's own
    `after` among the jobs not ended, lead back to `job` (`after-cycle`), naming the way
    round. A wait that goes round among other jobs is walked once."""
    by_seq = {other.seq: other for other in open_jobs}

    def waited_on(binding: Any) -> queue_store.Job | None:
        if not isinstance(binding, Mapping) or binding.get("released") \
                or binding.get("end") is not None:
            return None
        seq, dep = binding.get("seq"), binding.get("id")
        if seq is not None:
            return job if seq == job.seq else by_seq.get(seq)
        if not isinstance(dep, str):
            return None
        if dep.casefold() == job.job_id.casefold():
            return job
        return next((other for other in open_jobs
                     if other.job_id.casefold() == dep.casefold()), None)

    seen: set[int] = set()
    stack = [(one, [job.job_id, one.job_id]) for one in map(waited_on, after)
             if one is not None]
    while stack:
        found, way = stack.pop()
        if found.seq == job.seq:
            raise QueueRefused("after-cycle", "the new --after jobs wait, in turn, on job "
                               f"{job.job_id}: {' -> '.join(way)}; none of them would "
                               "ever start", "leave out the --after that leads round",
                               row="after")
        if found.seq in seen:
            continue
        seen.add(found.seq)
        for binding in found.settings.get("after") or []:
            nxt = waited_on(binding)
            if nxt is not None:
                stack.append((nxt, [*way, nxt.job_id]))


# -- order, show, hold, release, remove ---------------------------------------------------


def _no_job(job_id: str) -> QueueRefused:
    return QueueRefused("no-job", f"no queued job has the id {job_id}",
                        "moxi launcher queue list shows them")


def _found(conn, job_id: str) -> queue_store.Job:
    found = queue_store.find(conn, job_id)
    if found is None:
        raise _no_job(job_id)
    return found


def move_first(job_ids: Sequence[str], *, clear: bool = False,
               env: Mapping[str, str] | None = None,
               levels: levels_read.Reader | None = None) -> Said:
    """Move the jobs named to the front of their walk groups, within their project,
    level and rank, or clear their ranks. The levels the positions are counted by (`levels`, the
    installed rounds' when left out) and the jobs' projects (`share.read`) are read
    before the write."""
    conn = store.connect(env=env)
    try:
        reader = levels if levels is not None else levels_read.Reader()
        placed = reader.place(queue_store.jobs(conn, queue_store.PICKABLE))
        try:
            ranked = queue_store.write_first_ranks(conn, job_ids, clear=clear,
                                                   levels=placed,
                                                   projects=share.read(
                                                       queue_store.jobs(conn)))
        except queue_store.FirstRefused as exc:
            raise QueueRefused(exc.code, exc.problem, exc.hint,
                               exit_code=exc.exit_code) from None
    finally:
        conn.close()

    def item(r: queue_store.Ranked) -> dict[str, Any]:
        return {"job_id": r.job.job_id, "state": r.job.state,
                "first_rank": r.job.first_rank, "position": r.position,
                "walked": r.walked, "changed": r.changed}

    if clear:
        lines = tuple(
            (f"{r.job.job_id} back in added order (position {r.position} of {r.walked})"
             if r.changed and r.position is not None else
             f"{r.job.job_id} back in added order ({r.job.state}, no position)"
             if r.changed else
             f"{r.job.job_id} was not moved first: left in added order")
            for r in ranked)
        return Said(lines, {"outcome": "first-cleared",
                            "jobs": [item(r) for r in ranked]})
    words = []
    for r in ranked:
        where = (f"position {r.position} of {r.walked}" if r.position is not None
                 else f"{r.job.state}, no position")
        words.append(f"{r.job.job_id} ({where})")
    return Said(("moved first: " + ", ".join(words),),
                {"outcome": "moved-first", "jobs": [item(r) for r in ranked]})


def show(job_id: str | None = None, *, seq: int | None = None,
         env: Mapping[str, str] | None = None,
         levels: levels_read.Reader | None = None) -> Said:
    """One job: its settings, state, why it waits, its level, its runs and its events.
    When `seq` is given, looks up that exact row (even an older ended row whose id was
    reused). The levels (`levels`, the installed rounds' when left out) are read once
    the launch log is closed."""
    from moxi import store as core_store

    label = job_id or (str(seq) if seq is not None else "")
    try:
        conn = store.connect(env=env, create=False)
    except core_store.StoreError as exc:
        if isinstance(exc, core_store.StoreTooNew):
            raise
        raise _no_job(label) from exc
    try:
        if seq is not None:
            job = queue_store.get(conn, seq)
            if job is None:
                raise _no_job(label)
        else:
            job = _found(conn, job_id or "")
        events = queue_store.events(conn, job.seq)
        walkable = queue_store.jobs(conn, ("waiting", "held", "continuing"))
        projects = share.read(queue_store.jobs(conn))
        later = any(other.seq > job.seq and other.job_id.casefold() == job.job_id.casefold()
                    for other in queue_store.jobs(conn))
        run_rows: dict[str, store.LaunchRow | None] = {}
        for run in job.runs:
            req = run.get("request_id")
            if isinstance(req, str) and req:
                run_rows[req] = store.get(conn, req)
    finally:
        conn.close()
    placed = (levels if levels is not None else levels_read.Reader()).place(walkable)
    walked = queue_store.positions(walkable, placed, projects)
    handoffs = [handoff_shown(job, run, given_on=later) for run in job.runs]
    by_hand = job.state == "running" and (job.last_run or {}).get("ended_by_hand")
    reason = "ended by hand; its session still runs" if by_hand else job.reason
    kind = "command" if job.is_command else _harness_words(job.harnesses)
    lines = [f"{job.job_id}  {job.state}" + (f"  ({reason})" if reason else ""),
             f"  work {job.work}, {kind}, chain {job.chain}, "
             f"notify {job.notify or '-'}",
             f"  folder {job.cwd}, added {times.moment(job.created_at, show_seconds=True)} by {job.actor}"]
    position = walked.get(job.seq)
    stands = placed.get(job.seq, levels_read.PLAIN)
    passed_over = job.state in queue_store.PICKABLE and not stands.walks
    if passed_over:
        order = f"  order: {stands.reason}, no position"
    elif job.state in queue_store.PICKABLE:
        order = f"  order: position {position} of {len(walked)}"
    elif job.state == "held":
        order = "  order: held, no position"
    else:
        order = None
    if order is not None:
        order += ", urgent" if job.urgent else ""
        order += (f", moved first ({_nth(job, walkable)})" if job.first_rank is not None
                  else ", added order")
        lines.append(order)
        level_line = _level_line(job, stands)
        if level_line is not None:
            lines.append(level_line)
    if job.is_command:
        lines.append("  argv: " + command_line(job.command))
    count_words = counting.words(job)
    if count_words:
        lines.append(f"  count: {count_words}")
    fault_words = faults_words(job)
    if fault_words is not None:
        lines.append(f"  faults: {fault_words}")
    shown = {k: v for k, v in job.settings.items()
             if v not in (None, [], "") and k not in ("caller_cwd", "harness",
                                                      "first_rank", "wall_clock_s",
                                                      queue_store.URGENT,
                                                      levels_read.LEVEL,
                                                      levels_read.RANK,
                                                      "command", "argv",
                                                      "target", "cwd",
                                                      queue_store.FAULTS,
                                                      *queue_store.COUNT_KEYS,
                                                      counting.WATCHER)}
    shown_settings = [(k, _shown_setting(k, v)) for k, v in sorted(shown.items())]
    if shown_settings:
        lines.append("  settings: " + ", ".join(f"{k} {v}" for k, v in shown_settings))
    own = job.settings.get("wall_clock_s")
    wall_clock_note = (f"{own} s, the job's own" if own is not None else
                       "queue.command_wall_clock_s" if job.is_command else
                       "its entry's wall_clock_s")
    lines.append(f"  wall clock: {wall_clock_note}")
    from . import tick

    made = [] if job.is_command else tick.job_commits(job.runs)
    # The runs whose commits git gave no answer for: the count leaves them out.
    not_known = [] if job.is_command else [
        run.get("n") or n for n, run in enumerate(job.runs, 1)
        if tick.left_unread(run, "commits")]
    if not job.is_command and (not_known or any("commits" in run for run in job.runs)):
        lines.append(f"  commits: {len(made)}"
                     + (f" ({', '.join(oid[:12] for oid in made)})" if made else "")
                     + (f"; not known for run {', '.join(str(n) for n in not_known)}: "
                        "git gave no answer" if not_known else ""))
    run_details: list[dict[str, Any]] = []
    for run, handoff in zip(job.runs, handoffs):
        lines.append("  run " + ", ".join(f"{k} {_word(v)}" for k, v in run.items()
                                          if v not in (None, "") and k not in BOUND_KEYS
                                          and k not in MARK_KEYS))
        bwords = bound_words(run) if run.get("bound_s") is not None else None
        if bwords is not None:
            lines.append("    " + bwords)
        marks = marks_words(run)
        if marks is not None:
            lines.append("    " + marks)
        end = run.get("end") or {}
        exit_status = None
        if end:
            if end.get("status") is not None:
                exit_status = f"exit {end['status']}"
            elif end.get("signal") is not None:
                exit_status = f"signal {end['signal']}"
            elif end.get("outcome") is not None:
                exit_status = str(end["outcome"])
            elif job.is_command:
                exit_status = "unknown"
        if job.is_command and end:
            lines.append(f"    exit status: {exit_status}")
        if job.is_command and run.get("log"):
            lines.append(f"    run log: {run['log']}")
        handoff_note = None
        if not job.is_command:
            if handoff["first_line"] is not None:
                handoff_note = (None if handoff["first_line"]
                                else "written, its first line empty")
                lines.append(f"    hand-off {handoff['path']}: "
                             + (handoff["first_line"] or "written, its first line empty"))
            elif later:
                handoff_note = "its id was given to a later job, whose files these are"
                lines.append(f"    hand-off {handoff['path']}: {handoff_note}")
            else:
                handoff_note = "none written"
                lines.append(f"    hand-off {handoff['path']}: none written")
        req = run.get("request_id")
        launch_row = run_rows.get(req) if isinstance(req, str) else None
        row_values = (launch_row.values if (launch_row is not None
                      and isinstance(launch_row.values, Mapping)) else {})
        run_model = row_values.get("model") or job.settings.get("model")
        run_details.append({
            "n": run.get("n"),
            "request_id": req if isinstance(req, str) else None,
            "session_id": launch_row.session_id if launch_row is not None else None,
            "entry": run.get("entry"),
            "harness": (launch_row.harness if launch_row is not None else None) or run.get("harness"),
            "model": str(run_model) if isinstance(run_model, str) and run_model else None,
            "target": launch_row.target if launch_row is not None else run.get("target"),
            "bound_s": run.get("bound_s"),
            "bound_from": run.get("bound_from"),
            "ends_by": str(run["ends_by"]) if run.get("ends_by") else None,
            "bound_words": bwords,
            "outcome": str(end["outcome"]) if end.get("outcome") is not None else None,
            "end_reason": str(end["reason"]) if end.get("reason") is not None else None,
            "exit_status": exit_status,
            "ended_by_hand": bool(run.get("ended_by_hand")),
            "run_log": str(run["log"]) if run.get("log") else None,
            "handoff_path": None if job.is_command else handoff["path"],
            "handoff_first_line": None if job.is_command else handoff["first_line"],
            "handoff_note": handoff_note,
            "marks": marks,
            "marks_missing": run.get("marks_missing"),
            "commits": list(run.get("commits") or []),
            "git_unread": run.get("git_unread"),
        })
    lines.append("  events:")
    event_lines = [queue_store.event_line(event) for event in events]
    lines += ["    " + line for line in event_lines]
    if not job.is_command:
        first_line = job.brief.strip().splitlines()[0] if job.brief.strip() else ""
        lines.append(f"  brief: {first_line}")
    data = {"outcome": "shown", "job": job.as_json(), "position": position,
            "walked": len(walked), "moved_first": job.first_rank is not None,
            "urgent": job.urgent,
            "reason": stands.reason if passed_over else reason,
            "level": stands.level, "rank": stands.rank, "level_read": stands.read,
            "wall_clock_note": wall_clock_note,
            "shown_settings": [{"name": k, "value": v} for k, v in shown_settings],
            "run_details": run_details,
            "commits": made,
            "commits_not_known": not_known,
            "events": [{**event.as_json(), "line": line}
                       for event, line in zip(events, event_lines)],
            "handoffs": [] if job.is_command else handoffs}
    return Said(tuple(lines), data)


def _nth(job: queue_store.Job, others: Sequence[queue_store.Job]) -> str:
    """Where `job` stands among the jobs moved first that have not started, by their
    `first_rank`: `1st`, `2nd`, `11th`."""
    rank = job.first_rank
    n = 1 + sum(1 for other in others if other.seq != job.seq
                and other.first_rank is not None and rank is not None
                and other.first_rank < rank)
    suffix = ("th" if 10 <= n % 100 <= 20
              else {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th"))
    return f"{n}{suffix}"


def _level_line(job: queue_store.Job, stands: levels_read.Placed) -> str | None:
    """`show`'s line for the level a job stands at; None where there is nothing to say:
    no level read, or a build's job at the plain level, rank 0."""
    if stands.build is not None:
        where = f"build {stands.build[0]} {stands.build[1]}"
        if not stands.read:
            return f"  level: unread ({where})"
        if stands.is_plain and stands.rank == 0 and not stands.parked:
            return None
        return f"  level: {stands.level}, rank {stands.rank} ({where})"
    name, rank = levels_read.own_level(job.settings)
    if name is None:
        return None
    if not stands.own:
        return f"  level: {name}, rank {rank} (from the add; rounds' levels not read)"
    note = f"; {stands.note}" if stands.note else ""
    return (f"  level: {stands.level}, rank {stands.rank} (from the add; not tied to a "
            f"build{note})")


#: The keys of a run that hold its context marks, shown on their own line.
MARK_KEYS = ("marks", "marks_missing")


def marks_words(run: Mapping[str, Any]) -> str | None:
    """A run's context marks as `queue show` gives them: the marks it was given, or the
    known gap that left it unmarked; None for a run no marks were meant for."""
    marks = run.get("marks")
    if isinstance(marks, Mapping):
        return (f"marks: notice at {marks.get('warn_at')}, queue stop at "  # noqa: MX7 -- a context mark, not a time
                f"{marks.get('stop_at')}")  # noqa: MX7 -- a context mark, not a time
    if run.get("marks_missing"):
        return f"marks: none, a known unbounded-run gap: {run['marks_missing']}"
    return None


#: How much of a hand-off's first line `queue show` prints.
HANDOFF_LINE_CHARS = 200


def handoff_shown(job: queue_store.Job, run: Mapping[str, Any], *,
                  given_on: bool = False) -> dict[str, Any]:
    """A run's hand-off as `queue show` gives it: its run number, its file's path, and
    the file's first line (None when the run wrote none, or when `given_on`: a later job
    holds the id, so the file at that path is not this job's)."""
    from . import tick

    path = tick.handoff_path(job, run)
    first_line = None
    if not given_on:
        try:
            with path.open(encoding="utf-8-sig", errors="replace") as handoff_fh:
                first_line = handoff_fh.readline().strip()[:HANDOFF_LINE_CHARS]
        except OSError:
            first_line = None
    return {"run": run.get("n"), "path": str(path), "first_line": first_line}


#: The keys of a run that hold its wall-clock bound: seconds, `job` or `entry`, and when
#: it ends by.
BOUND_KEYS = ("bound_s", "bound_from", "ends_by")


def bound_words(run: Mapping[str, Any]) -> str:
    """A run's wall-clock bound as `queue show` prints it."""
    end = run.get("end") or {}
    words = (f"wall clock {run['bound_s']} s from its {run.get('bound_from') or 'entry'}"
             + (f", ends by {times.moment(run['ends_by'], show_seconds=True)}"
                if run.get("ends_by") else ""))
    if end.get("reason") == "wall-clock":
        words += "; cut-off (wall-clock)"
    return words


def _word(value: object) -> str:
    if isinstance(value, list):
        return "[" + ", ".join(_word(v) for v in value) + "]"
    if isinstance(value, Mapping):
        return "{" + ", ".join(f"{k} {_word(v)}" for k, v in value.items()
                               if v is not None) + "}"
    return str(value)


def faults_words(job: queue_store.Job) -> str | None:
    """The words of `job`'s `queue_store.FAULTS` key, or None with none: the passes in a
    row it faulted at its step, since when, the words, and whether another job went
    through that step in the streak."""
    found = job.settings.get(queue_store.FAULTS)
    if not isinstance(found, Mapping):
        return None
    passes = found.get("passes")
    since = found.get("since")
    words = (f"{passes} pass{'' if passes == 1 else 'es'} in a row at {found.get('step')}"
             + (f" since {times.moment(since, show_seconds=True)}" if since else "")
             + f": {found.get('words')}")
    return words + ("; another job went through that step" if found.get("others_through")
                    else "; no other job went through that step")


def _shown_setting(name: str, value: object) -> str:
    if name in SHOWN_TIME_SETTINGS:
        return times.moment(value, show_seconds=True)
    return _word(value)


def hold(job_id: str, *, reason: str | None = None,
         env: Mapping[str, str] | None = None, teller: Any = ...) -> Said:
    """Hold a waiting or continuing job by hand."""
    from . import tick

    conn = store.connect(env=env)
    try:
        job = _found(conn, job_id)
        if job.state not in queue_store.PICKABLE:
            raise QueueRefused("not-waiting", f"job {job_id} is {job.state}; only a "
                               "waiting or continuing job is held",
                               "moxi launcher queue show " + job_id)
        why = reason or "held by hand"
        hold_number = 1 + sum(event.kind == "held"
                              for event in queue_store.events(conn, job.seq))
        text = f"queue: {job.chain}: {job.job_id} held by hand: {why}."
        new = queue_store.update(
            conn, job.seq, expect=queue_store.PICKABLE, state="held", reason=why,
            settings=lambda now: {**now, "held_from": job.state},
            events=[queue_store.NewEvent("held", {"reason": why, "from": job.state,
                                                   "hold": hold_number}),
                    *tick.notices(conn, job, text,
                                  f"held:{job.seq}:{hold_number}",
                                  needs=queue_store.NEEDS_NOTHING)])
        if new is not None:
            tick.tell_notices(conn, tick._teller(teller), retry=False, seq=new.seq)
    finally:
        conn.close()
    if new is None:
        raise QueueRefused("busy", f"job {job_id} changed while it was held",
                           "try again", exit_code=codes.TEMPFAIL)
    return Said((f"held {job_id}: {why}",), {"outcome": "held", "job": new.as_json()})


def release(job_id: str, *, env: Mapping[str, str] | None = None) -> Said:
    """Let a held job go back to what it was, or a job waiting re-queued for its time
    (`queue_store.REQUEUE_AT`) go at the next tick."""
    conn = store.connect(env=env)
    try:
        job = _found(conn, job_id)
        if job.state == "waiting" and job.settings.get(queue_store.REQUEUE_AT):
            new = queue_store.update(
                conn, job.seq, expect=("waiting",), reason=None,
                settings=lambda now: {k: v for k, v in now.items()
                                      if k != queue_store.REQUEUE_AT},
                events=[queue_store.NewEvent("released", {"to": "waiting",
                                                          "cleared": "requeue_at"})])
            if new is None:
                raise QueueRefused("busy", f"job {job_id} changed while it was released",
                                   "try again", exit_code=codes.TEMPFAIL)
            return Said((f"released {job_id}: waiting, its re-queue wait cleared",),
                        {"outcome": "released", "job": new.as_json()})
        if job.state != "held":
            raise QueueRefused("not-held", f"job {job_id} is {job.state}, not held",
                               "moxi launcher queue show " + job_id)
        back = job.settings.get("held_from") or "waiting"
        new = queue_store.update(conn, job.seq, expect=("held",), state=back, reason=None,
                                 settings=lambda now: {k: v for k, v in now.items()
                                                       if k not in ("held_from",
                                                                    queue_store.FAULTS)},
                                 events=[queue_store.NewEvent("released", {"to": back})])
    finally:
        conn.close()
    if new is None:
        raise QueueRefused("busy", f"job {job_id} changed while it was released",
                           "try again", exit_code=codes.TEMPFAIL)
    return Said((f"released {job_id}: {back}",),
                {"outcome": "released", "job": new.as_json()})


def release_room(entry: str, *, env: Mapping[str, str] | None = None) -> Said:
    """Clear the active quota-card hold recorded for rotation `entry`."""
    from moxi import accounts as core_accounts

    from . import presets

    found = presets.read(env=env)
    item = next((one for one in rotation.entries(found) if one.name == entry), None)
    if item is None:
        raise QueueRefused("no-entry", f"no rotation entry is named {entry}",
                           "moxi launcher queue list")
    effective = dict(found.defaults)
    if item.preset:
        kind, _, name = item.preset.partition(".")
        held_preset = (found.table(kind).get(name)
                       if kind in presets.KINDS and name else None)
        if held_preset is not None:
            effective.update(held_preset.values)
    account_id = accounts.pin_id(effective, item.harness, env) or item.usage_account
    if account_id is None:
        default = core_accounts.default(item.harness, env)
        account_id = default.id if default is not None else accounts.UNLISTED
    conn = store.connect(env=env)
    try:
        held = quota.hold(conn, item.harness, account_id)
        if held is None or held.event.job_seq is None:
            raise QueueRefused(
                "no-quota-card", f"{entry} has no active quota-card hold",
                "moxi launcher queue list")
        job = queue_store.get(conn, held.event.job_seq)
        if job is None:
            raise QueueRefused(
                "no-quota-card", f"{entry} has no active quota-card hold",
                "moxi launcher queue list")
        detail = {
            "entry": entry,
            "harness": held.event.detail.get("harness"),
            "quota_event": held.event.id,
            "usage_account": held.event.detail.get("usage_account"),
        }
        changed = queue_store.add_event(
            conn, job, quota.CLEARED_EVENT, detail,
            once_key=f"{quota.CLEARED_EVENT}:{held.event.id}")
    finally:
        conn.close()
    if not changed:
        raise QueueRefused("no-quota-card", f"{entry}'s quota-card hold is already clear",
                           "moxi launcher queue list")
    return Said((f"released room for {entry}: quota-card hold cleared",),
                {"entry": entry, "outcome": "room-released"})


def remove(job_id: str, *, end: bool = False,
           env: Mapping[str, str] | None = None) -> Said:
    """Take a job out: one with no run going, or with `end` a running one, whose run is
    ended first."""
    from . import tick

    conn = store.connect(env=env)
    try:
        job = _found(conn, job_id)
        if job.ended:
            raise QueueRefused("ended", f"job {job_id} has already ended ({job.state})",
                               "nothing to take out")
        lines: list[str] = []
        detail: dict[str, Any] = {"by": "hand"}
        if job.state in ("launching", "running"):
            if not end:
                raise QueueRefused("running", f"job {job_id} is {job.state}",
                                   "end its run first with moxi launcher exit-session, or "
                                   f"moxi launcher queue remove {job_id} --end")
            how = end_run(conn, job, env=env)
            lines.append(f"ended {job_id}'s run: {how}")
            detail["ended"] = how
            if run_still_runs(conn, job):
                # The job keeps its folder until the run is really gone; its one end
                # settles it removed.
                new = queue_store.update(
                    conn, job.seq, expect=("launching", "running"),
                    events=[queue_store.NewEvent("end-asked", detail)]) or job
                lines.append(f"{job_id} stays running until its run ends (ended by hand; "
                             "its session still runs); it is removed then")
                return Said(tuple(lines), {"outcome": "ending", "job": new.as_json()})
        text = f"queue: {job.chain}: {job.job_id} ended removed."
        usage_ended = _usage_ended(conn, job, env=env) if "ended" in detail else None
        new = queue_store.update(conn, job.seq, expect=tuple(
            s for s in queue_store.STATES if s not in queue_store.ENDED),
            state="removed", reason="removed by hand",
            **({"runs": usage_ended} if usage_ended is not None else {}),
            events=[queue_store.NewEvent("removed", detail),
                    *tick.notices(conn, job, text, f"removed:{job.seq}",
                                  needs=queue_store.NEEDS_NOTHING)])
        if new is None and "ended" in detail:
            new = _settled_by_hand(conn, job)
    finally:
        conn.close()
    if new is None:
        raise QueueRefused("busy", f"job {job_id} ended while it was taken out",
                           "moxi launcher queue show " + job_id, exit_code=codes.TEMPFAIL)
    lines.append(f"removed {job_id}")
    return Said(tuple(lines), {"outcome": "removed", "job": new.as_json()})


def _usage_ended(conn, job: queue_store.Job, *,
                 env: Mapping[str, str] | None = None) -> list[dict[str, Any]] | None:
    """The runs of `job`, whose run `remove` ended, with its last run's usage record
    ended `removed` as a run's settling ends it, so its tokens are read like any other
    run's; a fault of usage is kept on the run as `usage_error`. None where there is
    nothing to end: the job has moved on, its last run began no usage record or its
    record has ended, or usage is not installed."""
    import time

    from . import usage_client

    now = queue_store.get(conn, job.seq)
    if now is None or now.ended or not now.runs:
        return None
    runs = [dict(run) for run in now.runs]
    run = runs[-1]
    handle = run.get("usage_job")
    if not isinstance(handle, Mapping) or run.get("usage_result") is not None:
        return None
    usage_api = usage_client.api()
    if usage_api is None:
        return None
    request_id = run.get("request_id") or now.request_id
    row = store.get(conn, request_id) if request_id else None
    try:
        run["usage_result"] = usage_client.finish(
            usage_api, handle, time.time(), "removed",
            row.session_id if row is not None else None, env=env)
        run.pop("usage_error", None)
    except Exception as exc:  # noqa: BLE001 -- usage owns this boundary; the remove goes on
        run["usage_error"] = str(exc) or type(exc).__name__
    return runs


def _settled_by_hand(conn, job: queue_store.Job) -> queue_store.Job | None:
    """`job` as its run's settling left it, when that settling read the run as ended by
    hand: a run `remove` ended can be settled `removed` by its waiter before `remove`
    writes, and that end is the one asked for. None for any other end."""
    now = queue_store.get(conn, job.seq)
    if now is None or now.state != "removed":
        return None
    run, was = now.last_run or {}, job.last_run or {}
    if not run.get("ended_by_hand") or run.get("request_id") != was.get("request_id"):
        return None
    return now


def run_still_runs(conn, job: queue_store.Job) -> bool:
    """Whether `job`'s last run's harness still runs."""
    from . import live

    run = job.last_run or {}
    request_id = run.get("request_id") or job.request_id
    row = store.get(conn, request_id) if request_id else None
    return row is not None and live.alive(row)


def end_run(conn, job: queue_store.Job, *, env: Mapping[str, str] | None = None) -> str:
    """End a running job's run, and say how: a slot by the launcher's exit, a headless
    run by the tree ender. The run is marked as ended by hand first, so its settling
    reads `removed`. The mark is written only while the job is still `launching` or
    `running`, read and written at once, so an end its waiter settled meanwhile is kept;
    then nothing is ended."""
    run = job.last_run or {}
    request_id = run.get("request_id") or job.request_id
    if job.runs and queue_store.mark_last_run(conn, job.seq, expect=("launching", "running"),
                                              ended_by_hand=True) is None:
        return "its run had already ended"
    if not request_id:
        return "no run to end"
    row = store.get(conn, request_id)
    if row is None:
        return "its launch is not recorded"
    return end_launch(row, env=env)


def end_launch(row: store.LaunchRow, *, env: Mapping[str, str] | None = None) -> str:
    """End launch `row`'s run, and say how: a slot by the launcher's exit, a headless run
    by the tree ender."""
    from . import api

    if row.target == "slot" and row.session_id:
        try:
            result = api.exit_session(row.session_id, env=env)
        except catalog.Refused as exc:
            return f"not exited: {exc.problem}"
        return str(result.data.get("outcome", "asked"))
    return end_tree(row)


#: How long a headless run's tree has between TERM and KILL, in seconds.
KILL_GRACE_S = 2.0


def end_tree(row: store.LaunchRow) -> str:
    """End a headless launch's whole process tree with the core's tree ender, and say
    how: `ended`, `gone` (no process of it runs, or its pid now names another process,
    which is left alone) or `failed: <why>`. Never raises."""
    if row.pid is None or row.pid_started is None:
        return "gone"
    root = proc.ProcId(int(row.pid), float(row.pid_started))
    if not proc.alive(root):
        return "gone"
    try:
        proc.end_tree(root, grace_s=KILL_GRACE_S)
    except Exception as exc:  # noqa: BLE001 - an end that failed is said, not raised
        return f"failed: {exc}"
    return "ended" if not proc.alive(root) else "failed: it still runs"


__all__ = ["BOUND_KEYS", "COMMAND_TAKES_NO", "DEVICE_NAMES", "HANDOFF_OF", "KILL_GRACE_S", "NOT_COPIED", "ONE_PER", "TYPED_ROWS", "Asked",
           "FRESH",
           "HANDOFF_LINE_CHARS",
           "MARK_KEYS",
           "PULLED",
           "QueueRefused",
           "REPLACEABLE",
           "REPLACE_REFUSES",
           "Said",
           "add", "bound_words", "check_row", "command_line", "end_launch", "end_run", "end_tree",
           "entries_taking",
           "entry_words",
           "faults_words",
           "fresh_after",
           "harness_column", "harness_list",
           "marks_words",
           "pulled_id",
           "refuse_queued_declaration",
           "refuse_replace_flags",
           "replace",
           "handoff_shown", "hold", "move_first", "off_posture", "release", "release_room", "remove", "run_still_runs",
           "show"]
