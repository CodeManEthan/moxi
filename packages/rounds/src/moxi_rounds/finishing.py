"""`finish`: a build's last step, which puts it where it goes.

`finish(name, stage)` runs the finish of the stage's open build at `T`, the branch's
tip as read (its head, once the branch is gone), in this order:

1. Under the round's lock, read the round and evaluate every gate of `finish_gates` at
   `T`, and the scratch gate (`sweeping.scratch_gate`): no process uses the build's
   scratch folder. Refuse with every unmet one. A build already finished or dropped is
   refused before any gate: nothing is left to do, and no second `finish.done` is
   written. Where the processes can't be read, the scratch gate is not run, and
   `Finished` says so.
2. Take the repo's finish lock (`finish_lock`), recording `lock.cleared` when the take
   swapped out a dead holder.
3. Read the round, the target's head `M` and the branch's tip again. Refuse when the
   tip is no longer `T`, or when a gate another finish may have changed by moving the
   target (`UNDER_LOCK`: drift, the target, work, sharing, private files) no longer
   holds.
4. Run the repo's finish actions in order, each under its `id`, and record each one's
   result as `finish.action` before the next starts; each record takes the round's
   lock for that write only. An action whose record at `T` is `ok` or `found` is not
   run again; one recorded `failed`, or with no record, is run. An action the operator
   skipped for the stage is not run and counts as done, with no record of its own. A
   failed action is recorded `failed` and ends the verb (`ActionFailed`, exit 1);
   nothing is undone.
5. Under the round's lock, read the log again and append `finish.done` when the log
   holds none for the build and the gates read on the log (`AFTER`: verification,
   findings, the check, questions, steps of the user's own) still hold at `T`; else
   refuse with what is owed. Before that write, the install step is decided from the
   finishing environment's source record and `git diff --name-only` of the landing, or,
   in a project whose `manual_install` is set, is a manual step for every landing. It
   is appended in the same write, ahead of `finish.done`, when one is owed: a write cut
   between the two leaves the finish undone, and the retry reuses the step for that
   stage and landing, closed or not. A record or a diff that fails records the step
   with the fault instead of refusing `finish.done`. The build is
   read at `T` here, not at its branch's tip now: `T` is what the merge took, and a
   commit made on the branch while the actions ran is not part of this finish. The
   record holds when the build's first commit
   past its base was committed (`first_commit_at`), where git gives it.
   The write takes the project's log's lock too, for the render step's owed item
   (`render_step.owed_item`): the web files are read before it, from the merge
   action's `target_before` and `T`, and when the build's commission recorded a render
   judge with no command and the project's log holds no question about its repo key,
   the write appends one `question.asked` there, before `finish.done`, and
   `Finished.event` still gives `finish.done`.
   What the landed build leaves goes on the project's put-off list in that same write,
   as one item due at once (`later.landed_entries`): what its newest hand-in says is
   still owed, and the open findings its checker left for later. A build that leaves
   neither writes none, and a finish run again writes no second one. The item never
   refuses or holds the finish: if a reminder entry fails, `finish.done` is still
   appended and `Finished.later` says why.
   With the finish lock released, when a merge action is `ok` or `found`, the Landed
   line goes to every name the project's `landed_to` lists (`landed`), once per
   finish, saying what of the stage's switches is still off.
   With it released too, the build's group is closed in usage with the runs made for
   it and its result saved (`build_usage.after_write`); the merge queue's lander does
   the same once it lets go of its lock (`build_usage.after_landing`).
6. Clean up (`_clean_up`), with the finish lock released. After a merge action that is
   `ok` or `found`, and only while the branch's tip is still `T`: remove the build's
   worktree, then its scratch folder, then delete the branch with `git branch -d`,
   unless the repo's `keep_branch` is set or its worktree was kept. With no such merge
   the work is not on the target: the worktree and the branch stay, and only the scratch
   folder is removed. On every path, the build's shots, its folder in the `shots`
   store, are removed (`render_step.remove_sets`). Each removal obeys the removal rule (`removal`), and a scratch
   folder a process came to use after step 1 is not moved
   (`sweeping.remove_build_dirs`). A folder kept, or a branch git won't delete, is named
   with why in `Finished`, and the finish stands: a later sweep takes the folder once
   the rule holds and no process uses it. Each thing the cleanup leaves, a folder kept
   and the branch whenever it stays (kept by `keep_branch`, by its kept worktree, by
   git, or because no merge put the work on the target or the branch moved), is then
   recorded as a `finish.kept` event of its own (`KEPT`): what it is, where, and why in
   the words `Finished` gives. A record that can't be written leaves the finish as it
   is, and `Finished.unrecorded` says why. A sweep or a removal by hand later records
   nothing more.
7. Remove CI's own refs from the remote, those the build's check recorded pushing and
   those its repo's `ci` templates (`ref`, `full_ref`) give its branch, under the keep
   rule (`ci_refs.remove`). A ref it could not remove is named with why in `Finished`,
   and the finish stands.

**The quiet gate.** `finish` announces itself to the quiet gate before its work
(`quiet.enter`, with the install's record read at the process's start) and passes
its ticket to the commands it runs (`quiet.passing`). On a live pending or a
changed record it removes its ticket, waits until the update clears
(`quiet.wait_clear`) and starts again fresh (`quiet.restart`: `exec` on POSIX, a
child on Windows). Started nested under a live ticket (`quiet.TICKET_ENV`) it
writes no ticket and does not wait.

The finish lock is released however the verb ends once it was taken: only while it
still points at this finish's own blob. A refusal or a failed action after the verb
recorded anything (a dead holder's lock cleared, an action's result) names each thing
done and recorded, and, when a merge is on the target, that the build reads merged and
is not finished: those records stand, and a rerun goes on from them.

**The merge.** `git merge --no-ff T` in the checkout of the target: the worktree that
has the target checked out, which must hold nothing uncommitted with its `HEAD` at `M`;
or, when no worktree has it, `<worktree_dir>/<repo>/.finish-<into>`, added for the merge
and removed after it. A checkout at that place that a stopped finish left is finish's own
too: the merge is made there and it is removed after, and a merge found made is followed
by its removal. `T` is given as the commit id the gates read, so a commit made on
the branch after them is not merged; the message names the branch. Its record holds the
landing, the merge commit, and `P`, the target before it, which is `M`. A conflict is
aborted and refused with the way through: merge the target into the branch in the
build's worktree, check, and finish again; in a repo with `generated_files` the way to
merge it is `moxi rounds merge-target`. This merge never rebuilds generated files: it
lands with no CI run of its own, in whichever checkout has the target, which may be the
user's own. A merge that fails otherwise (a hook refused
it, say) is aborted too, and recorded as failed. A checkout added for the merge is
removed after it under the removal rule's no-lost-work half; one that half keeps is left
and named in the action's `kept`, which its record holds too.

**A merge found in git.** Before a merge is made, the build is read as step 3 read it:
when it is already `merged` (by a hand merge, or by a fast-forward of the target onto
its branch), the merge is not made again but recorded `found`, with the landing and
`P` that read gives: the bringing merge and its first parent for a hand merge, the tip
and the target before it for a fast-forward. A hand merge's record carries what it put
on the target, `git diff --shortstat` of its first parent and itself, for the caller to
print. That covers a merge made by hand, and one a stopped finish made and did not
record. A build merged by a landing of its own on record at another tip is refused:
recording that landing again would give the build two landings no head tells apart.

**A push** is `git push <remote>` of the target, at the landing a merge action before
it recorded, or with no merge action before it, of the build's branch at `T`; both by
commit id, so nothing the gates did not read is pushed. It runs in the repo's root. A
push of the target that git refuses passes when the remote's target already holds the
landing (another finish, or the user, pushed it and more): pushing a ref that is already
there changes nothing, so a rerun after a failed push does not fail only because the
target moved on. Nothing is forced, so the remote's target never moves back.

**A command** runs its argv, placeholders filled as for a check, with no shell, in the
build's worktree, its output going to the caller's terminal, for at most its
`timeout_s` (no limit without one). `started` is recorded before it runs, so a finish
that dies while it runs leaves a record saying so. A command whose newest record at `T`
is `started` with no result may have done its work: it is run again when its `repeat`
is set, or once when the caller passes its id as `again`, and either way the run says
why (`Action.again`); otherwise `finish` refuses, names when it started and the two ways
on, and runs nothing. `finish_actions` has the rules, which the finish step's row reads
too.
"""

from __future__ import annotations

import shlex
import subprocess
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field, replace
from pathlib import Path

from moxi import exit as exits
from moxi import git as core_git
from moxi import proc

from . import (build_usage, builds, checking, ci_refs, cut_notices, finish_actions,
               finish_gates, finish_lock, finished, folders, gitreads, landed, log,
               open_builds, places, questions, quiet, rebuilding, removal, render_step,
               sweeping, telling, write)
from . import later as put_off
from . import settings as own
from . import state as states
from .errors import Locked, RoundsError, Refused, UnfencedTest, Unmet
from .gitreads import Git, GitError

#: The event of one finish action's result, of a whole finish done, and of one thing a
#: finish left behind.
ACTION = finish_actions.ACTION
DONE = "finish.done"
#: The event of the question the render step's owed item opens.
QUESTION = "question.asked"
KEPT = finish_actions.KEPT
#: The states of a finish action's record: run and passed, run and failed, or a merge
#: found already on the target.
OK, FAILED, FOUND = finish_actions.OK, finish_actions.FAILED, finish_actions.FOUND
#: The state of a command's record appended before it runs.
STARTED = finish_actions.STARTED
#: The states of a record that mean the action is not run again.
SETTLED = finish_actions.SETTLED
#: Why a command that started and has no result is run again.
REPEAT, AGAIN = finish_actions.REPEAT, finish_actions.AGAIN
#: The state an action the operator skipped is given here; it is never recorded.
SKIPPED = "skipped"
#: The gates read again under the finish lock before any action is run: those another
#: finish may have changed by moving the target.
UNDER_LOCK = (finish_gates.DRIFT, finish_gates.TARGET, finish_gates.WORK,
              finish_gates.SHARING, finish_gates.PRIVATE)
#: The gates read again on the log after the actions, before `finish.done`.
AFTER = (finish_gates.VERIFIED, finish_gates.FINDINGS, finish_gates.CHECKED,
         finish_gates.QUESTIONS, finish_gates.USER_STEPS, finish_gates.DONE_WHEN)
#: The folder name, in `<worktree_dir>/<repo>`, of the checkout of a target that no
#: worktree has checked out, before the target's encoded name.
CHECKOUT_PREFIX = ".finish-"
#: How long the merge may take, hooks included, in seconds.
MERGE_TIMEOUT_S = 3600.0
#: How long a push may take, in seconds.
PUSH_TIMEOUT_S = 600.0


class ActionFailed(RoundsError):
    """A finish action failed: `id` is the action, `output` what it printed, and `done`
    what this finish did and recorded before it, a line each. Its `failed`
    record is on the log, nothing is undone, and the finish lock is released."""

    exit_code = exits.ERROR

    def __init__(self, name: str, stage: str, action_id: str, output: str, *,
                 done: tuple[str, ...] = ()):
        self.id = action_id
        self.output = output
        self.done = tuple(done)
        before = "" if not self.done else "; done before it, recorded: " + "; ".join(
            self.done)
        super().__init__(f"the finish action {action_id} of {stage} failed; it is "
                         f"recorded as failed, and nothing is undone{before}",
                         f"fix what it printed, then moxi rounds finish {name} {stage}")


@dataclass(frozen=True)
class Action:
    """One finish action as this finish recorded or passed it: its `id` and `kind`, the
    `state` recorded (`OK`, `FAILED`, `FOUND`, `STARTED`), or `ran` false when a record
    at the tip already settled it or the operator skipped it (`skipped_by`, the operator's ruling;
    `state` is then `SKIPPED`); a merge's `landing` and `target_before`; what it
    printed, or for a merge found made by hand (`hand_merge`), what that merge put on
    the target; for a merge, the checkout of the target it added and could not remove
    (`kept`), and the files of `settled_files` both sides changed, which finish's own merge
    leaves as git merged them (`not_settled`). A command's `started` record that runs it again after an earlier start
    with no result says why in `again` (`REPEAT`, `AGAIN`) and when that one started in
    `started_at`."""

    id: str
    kind: str
    state: str
    ran: bool = True
    landing: str | None = None
    target_before: str | None = None
    output: str = ""
    kept: removal.Kept | None = None
    not_settled: tuple[str, ...] = ()
    hand_merge: bool = False
    again: str | None = None
    started_at: str | None = None
    skipped_by: str | None = None


@dataclass(frozen=True)
class Finished:
    """What `finish` did: the round, the stage, the tip `T` it finished, each action,
    the dead holder's line when its lock was cleared, the `finish.done` event (None when
    the log already held one), the after-append callbacks that failed, and what the
    cleanup did: the folders it `removed`, those it `kept` with why, and the branch:
    `deleted`, or why it stayed (None when the repo keeps its branches or no merge put
    the work on the target); what became of each of CI's own `refs` the build
    pushed; `unscanned`, a line saying the scratch gate was not run, where the
    processes could not be read; `unrecorded`, why what the cleanup left could not
    be recorded as `finish.kept`, None when it was or nothing was left; `landed`, the
    names comms' record says the Landed line reached, empty when it went to none;
    `landed_unsent`, why a Landed line owed was not sent, None when it was or none was
    owed; `started`, what the self-start did after this finish's `finish.done`
    (`driving.after_finish`), one `starting.Start` per stage, empty where it is off or
    did nothing; `owed`, what the finish says of the render step's owed item
    (`render_step.owed_said`): the question it opened, the one already asking for the
    repo key, why its web files could not be read, or None; and `install`, the line
    naming the install step or why there is none, None when this call wrote no
    `finish.done`; `later`, why the item of what the landed build leaves could not be
    put on the list, None when it was or it leaves nothing."""

    name: str
    stage: str
    tip: str
    actions: tuple[Action, ...]
    cleared: str | None = None
    event: dict | None = None
    released: bool = True
    failed: tuple = field(default=())
    removed: tuple[Path, ...] = ()
    kept: tuple[removal.Kept, ...] = ()
    branch: str | None = None
    refs: tuple = ()
    unscanned: tuple[str, ...] = ()
    unrecorded: str | None = None
    landed: tuple[str, ...] = ()
    landed_unsent: str | None = None
    started: tuple = ()
    owed: str | None = None
    install: str | None = None
    later: str | None = None


def _start_next(name: str, stage: str, written: write.Written, *, by: str, settings,
                env) -> tuple:
    """Run the driver after a finish that appended `finish.done`: the self-start, then
    the driver's rows for each round it read (`driving.after_finish`). The finish stands
    whatever happens here: what fails is said on stderr, as the driver, and left to the
    next pass of the round notice timer and the driver's sweep."""
    if not written.events:
        return ()
    from . import driving

    try:
        return tuple(driving.after_finish(name, stage, by=by, settings=settings,
                                          env=env))
    except UnfencedTest:
        raise
    except Exception as exc:  # the notice timer's next pass starts what this one did not
        driving._say(f"{name} {stage}: the driver did not run after the finish "
                     f"({type(exc).__name__}: {driving._words(exc)}); the notice "
                     "timer's next pass takes it up")
        return ()


class Held(Locked):
    """A lock that held `finish` out before it recorded anything or ran an action:
    nothing was done, so trying again later may work (exit 75)."""

    exit_code = exits.TEMPFAIL

    @classmethod
    def of(cls, exc: Locked) -> Held:
        return cls(exc.file, exc.holder, exc.waited_s)


def finish(name: str, stage: str, *, by: str, settings=None,
           wait_s: float = write.WAIT_S, at: str | None = None, env=None,
           on_action: Callable[[Action], None] | None = None,
           again: str | None = None, source_prefix: str | None = None) -> Finished:
    """Finish a build under the quiet gate (see `_finish_gated`).

    Captures the install's record at start, announces before finishing, and on a
    live pending or a changed record removes its ticket, waits for the update to
    clear and starts again fresh (`quiet.restart`: `exec` on POSIX, a child on
    Windows, whose code this raises as `quiet.Restarted`). A finish started
    nested under a live ticket (`quiet.TICKET_ENV`) writes no ticket and does
    not wait. Once it is through, with its ticket gone, the lead is told of a check
    that passed only after a cut run, where nobody was yet (`cut_notices`)."""
    start_stamp = quiet.record_stamp()
    project, slug = folders.split(name)
    settings = own.load() if settings is None else settings
    home = folders.home(project, settings)
    full_name = f"{home.project}/{slug}"
    try:
        ticket = quiet.enter("finish", start_stamp, round_name=full_name,
                             stage=stage, env=env)
    except quiet.Blocked:
        quiet.wait_clear(env=env)
        raise quiet.Restarted(quiet.restart()) from None
    try:
        with quiet.passing(ticket):
            found = _finish_gated(name, stage, by=by, settings=settings,
                                  wait_s=wait_s, at=at, env=env,
                                  on_action=on_action, again=again,
                                  source_prefix=source_prefix)
    finally:
        if ticket is not None:
            quiet.remove(ticket.path)
    cut_notices.Notices(full_name, stage, settings=settings, wait_s=wait_s, env=env).send()
    return found


def _finish_gated(name: str, stage: str, *, by: str, settings=None,
                  wait_s: float = write.WAIT_S, at: str | None = None, env=None,
                  on_action: Callable[[Action], None] | None = None,
                  again: str | None = None, source_prefix: str | None = None) -> Finished:
    """Finish the open build of `stage` in the round `name`. `settings` is what
    `settings.load()` gives, read now when left out. `on_action` is called with each
    action this finish records, a command's `started` included, as soon as its record
    is on the log, so a caller can say what was done even when the finish is refused
    later. `again` is the id of a command that started at the tip and has no result,
    to be run once more; any other id is refused. `source_prefix` is the environment
    whose source record is read for the install step, this process's when left out.

    Raises what `folders.home` raises for a round that can't be found; `Refused` with
    every unmet gate, a held finish lock, a branch that moved, a checkout of the target
    that can't take the merge, a conflict, or gates the log no longer meets after the
    actions, its `done` naming what this finish recorded before it (empty when it
    recorded nothing); `ActionFailed` when an action failed, its `done` the same;
    `finish_lock.Busy` (a `Refused`, exit 75) for the finish lock of another finish
    running on this machine, met before this one recorded or ran anything; `Held` (exit
    75) for a round's lock held before this finish recorded anything or ran an action,
    and `Locked` (exit 3) for one held after; and `GitError` when git can't be read."""
    project, slug = folders.split(name)
    settings = own.load() if settings is None else settings
    home = folders.home(project, settings)
    name = f"{home.project}/{slug}"
    where = write.Where(home.project, home.rounds_dir, slug)
    rerun = f"moxi rounds finish {name} {stage}"

    try:
        view = write.look(where, wait_s=wait_s, env=env)
    except Locked as exc:
        raise Held.of(exc) from None
    build = open_build(view.state, name, stage, settings=settings, env=env)
    if checking.queued(settings, build.repo):
        raise Refused([Unmet(f"land is queue: finish enqueues, and {build.repo}'s "
                             "lander makes every merge",
                             f"join the queue: moxi rounds finish {name} {stage}")])
    seen = seen_now(view, name, stage, settings, run_trial=True)
    tip = seen.tip or seen.head
    # Read again at `T` after the actions only where `T` was the branch's tip: a build
    # whose branch was gone is read as gone.
    at_tip = None if seen.tip is None else {stage: tip}
    found = [one.unmet for one in gates_now(view, name, stage, seen, tip, settings)]
    actions = own.build_setting(settings, build.repo, "finish")
    if again is not None:
        found += finish_actions.again_refused(view.state, build, tip, actions, again,
                                              name=name, repo=build.repo)
    found += finish_actions.blocked(view.state, build, tip, actions, name=name,
                                    worktree_gone=seen.tree is None, again=again)
    in_use, unscanned = sweeping.scratch_gate(view.state, [build], again=rerun)
    if in_use is not None:
        found.append(in_use)
    if found:
        raise Refused(found)

    _key, root = folders.root(build.repo)
    taken = finish_lock.take(root, finish_lock.ref_of(settings, build.repo, build.target),
                             by=by, name=name, stage=stage)
    released = None
    done: list[Action] = []
    recorded: list[str] = []
    unmade: list[str] = []
    # Whether this finish wrote a record or ran an action: a lock held after that is
    # no longer a finish that did nothing.
    touched = False
    try:
        cleared = finish_lock.cleared_entry(taken)
        if cleared is not None:
            write.record(where, by=by, event=lambda _view, _result: cleared,
                         wait_s=wait_s, at=at, env=env)
            touched = True
            recorded.append("the finish lock of a holder that had ended was cleared")
        view = write.look(where, wait_s=wait_s, env=env)
        read = open_builds.of_round(name, [build.repo], settings=settings)
        seen = seen_now(view, name, stage, settings, read=read, run_trial=True)
        status = read[stage].status
        target_head = Git(root).branch(build.target)
        moved = _moved(seen, tip, name=name, stage=stage)
        unmet = moved or [one.unmet for one in gates_now(view, name, stage, seen, tip,
                                                          settings)
                          if one.number in UNDER_LOCK]
        if target_head is None:
            unmet.append(Unmet(f"the target {build.target} is no longer a branch of "
                               f"{build.repo}",
                               f"make {build.target} again, then {rerun}"))
        if unmet:
            raise Refused(unmet)

        settled = finish_actions.records(view.state, build, tip)
        passed = finish_actions.skipped(view.state, stage)
        for action in actions:
            last = settled.get(action["id"])
            if action["id"] in passed:
                done.append(Action(action["id"], action["do"], SKIPPED, ran=False,
                                   skipped_by=passed[action["id"]]))
                continue
            if last is not None and last.get("state") in SETTLED:
                done.append(Action(action["id"], action["do"], last["state"], ran=False,
                                   landing=last.get("landing"),
                                   target_before=last.get("target_before")))
                continue
            def append(result: Action) -> None:
                _record_action(where, stage, tip, result, by=by, wait_s=wait_s, at=at,
                               env=env)
                if result.state != STARTED:
                    recorded.append(_said(result))

            touched = True
            if action["do"] == own.MERGE:
                result = _found(status, root, tip, action_id=action["id"], name=name,
                                stage=stage)
                if result is not None:
                    result = _left_checkout_removed(result, root, build, settings)
                else:
                    result = _merge(root, build, tip, target_head, settings=settings,
                                    action_id=action["id"], rerun=rerun)
            elif action["do"] == own.PUSH:
                landing = next((one.landing for one in done if one.kind == own.MERGE),
                               None)
                result = _push(root, build, tip, action, landing=landing)
            else:
                why = finish_actions.run_again(action, last, again=again)
                started = Action(action["id"], own.COMMAND, STARTED, again=why,
                                 started_at=None if why is None else last.get("at"))
                append(started)
                if on_action is not None:
                    on_action(started)
                result = _command(view.state, name, build, root, tip, action)
            append(result)
            done.append(result)
            if on_action is not None:
                on_action(result)
            if result.state == FAILED:
                raise ActionFailed(name, stage, result.id, result.output,
                                   done=_acts(recorded[:-1], done, build, stage))

        item = _owed_item(view.state, build, tip, done, root)
        written, install = _record_done(
            where, name, stage, tip, at_tip, settings=settings, by=by, wait_s=wait_s,
            at=at, env=env, build=build, root=root, landed=_landed(done),
            source_prefix=source_prefix, item=item, unmade=unmade)
    except Refused as exc:
        said = _acts(recorded, done, build, stage)
        if not said or exc.done:
            raise
        raise Refused(exc.unmet, done=said) from None
    except Locked as exc:
        if touched:
            raise
        raise Held.of(exc) from None
    finally:
        released = finish_lock.release(taken)
    build_usage.after_write(name, written.events, written.round_events)
    told, unsent = _tell_landed(name, build, tip, done, settings,
                                states.fold(written.round_events))
    cleaned = _clean_up(view.state, name, build, tip, done, root, settings=settings,
                        env=env)
    left = _record_kept(where, build, tip, cleaned, by=by, wait_s=wait_s, at=at, env=env)
    refs = ci_refs.remove(written.view.state, build, settings)
    return Finished(name=name, stage=stage, tip=tip, actions=tuple(done),
                    cleared=None if taken.cleared is None else taken.cleared.shown,
                    event=_done_event(written),
                    released=released, failed=written.failed + left.failed,
                    removed=cleaned.removed, kept=cleaned.kept, branch=cleaned.branch,
                    refs=refs,
                    unscanned=tuple(dict.fromkeys(unscanned + cleaned.unscanned)),
                    unrecorded=left.unrecorded, landed=told, landed_unsent=unsent,
                    started=_start_next(name, stage, written, by=by, settings=settings,
                                        env=env),
                    owed=_owed_said(item, written), install=install,
                    later=unmade[0] if unmade else None)


def _tell_landed(name: str, build: builds.Build, tip: str, done: list[Action],
                 settings, state: states.State) -> tuple[tuple[str, ...], str | None]:
    """Send the Landed line of a finish whose merge action put the build on its
    target to every `landed_to` name, saying what of its switches is still off as the
    log `state` stands after `finish.done`. The names comms' record says it reached,
    and why it was not sent when it was owed and not sent."""
    merged = next((one for one in done if one.kind == own.MERGE
                   and one.state in (OK, FOUND) and one.landing), None)
    if merged is None:
        return (), None
    to = landed.names(settings, build.repo)
    if not to:
        return (), None
    unsent: list[str] = []
    told = landed.tell(name, build.stage, tip, target=build.target,
                       commit=str(merged.landing), to=to,
                       off=landed.off_of(state, build.stage), say=unsent.append)
    return tuple(getattr(told, "reached", ()) or ()), (unsent[0] if unsent else None)


def _record_action(where: write.Where, stage: str, tip: str, result: Action, *, by: str,
                   wait_s: float, at: str | None, env) -> None:
    """Append `result` as the `finish.action` of the stage's build at `tip`, with the
    checkout it kept when it kept one."""
    fields = {"stage": stage, "tip": tip, "id": result.id, "kind": result.kind,
              "state": result.state, "landing": result.landing,
              "target_before": result.target_before}
    if result.kept is not None:
        fields["kept"] = {"where": places.contract_home(result.kept.place),
                          "why": result.kept.line()}
    write.record(where, by=by, event=lambda _view, _result: write.Entry(ACTION, fields),
                 wait_s=wait_s, at=at, env=env)


@dataclass(frozen=True)
class _Left:
    """What recording the things a cleanup left did: the after-append callbacks that
    failed, and why nothing could be recorded (None when it was, or nothing was
    left)."""

    failed: tuple = ()
    unrecorded: str | None = None


def _kept_entries(stage: str, tip: str, build: builds.Build,
                  cleaned: _Cleaned) -> list[write.Entry]:
    """A `finish.kept` entry for each thing the cleanup of `build` at `tip` left: each
    folder it kept, then the branch when it stays."""
    entries = [write.Entry(KEPT, {"stage": stage, "tip": tip, "what": one.kind,
                                  "where": places.contract_home(one.place),
                                  "why": one.line()})
               for one in cleaned.kept]
    if cleaned.branch_kept is not None:
        entries.append(write.Entry(KEPT, {"stage": stage, "tip": tip,
                                          "what": finish_actions.BRANCH,
                                          "where": build.branch,
                                          "why": cleaned.branch_kept}))
    return entries


def _record_kept(where: write.Where, build: builds.Build, tip: str, cleaned: _Cleaned, *,
                 by: str, wait_s: float, at: str | None, env) -> _Left:
    """Record each thing the cleanup left as a `finish.kept` of its own, in one write.
    The finish stands whatever happens here: a write that fails is said, not raised."""
    entries = _kept_entries(build.stage, tip, build, cleaned)
    if not entries:
        return _Left()
    try:
        written = write.record(where, by=by, event=lambda _view, _result: entries,
                               wait_s=wait_s, at=at, env=env)
    except RoundsError as exc:
        return _Left(unrecorded=f"what the finish left could not be recorded: "
                                f"{exc.reason}")
    return _Left(failed=written.failed)


def _landed(done: list[Action]) -> tuple[str, str] | None:
    """The target before the merge and the landing, from the first merge action that
    put the build on its target. None when this finish recorded no such merge."""
    found = next((one for one in done if one.kind == own.MERGE and one.state in (OK, FOUND)
                  and one.landing and one.target_before), None)
    if found is None:
        return None
    return str(found.target_before), str(found.landing)


def _done_event(written: write.Written) -> dict | None:
    """The `finish.done` this write appended, not a switch appended after it."""
    return next((event for event in written.events if event.get("type") == DONE), None)


def _record_done(where: write.Where, name: str, stage: str, tip: str,
                 at_tip: Mapping[str, str] | None, *, settings, by: str, wait_s: float,
                 at: str | None, env, build: builds.Build, root: Path,
                 landed: tuple[str, str] | None,
                 source_prefix: str | None,
                 item: render_step.OwedItem | None = None,
                 unmade: list[str] | None = None
                 ) -> tuple[write.Written, str | None]:
    """Step 5: under the round's lock and the project's, append `finish.done` at `tip`
    when the log holds none for the build and the gates read on the log (`AFTER`) still
    hold there; else refuse with what is owed. `at_tip` is the tip to read the build at,
    by stage (None to read it at its branch's tip). With the owed `item`, the question
    `render_step.owed_question` gives on the project's log as this write reads it is
    appended there before `finish.done`. The install step, decided before the lock from
    `landed` (`target_before`, `landing`) and the record at `source_prefix`, or a manual
    one in a project deployed outside managed sources, is appended before `finish.done`
    in that same write when one is owed, so a write cut between them leaves the finish
    undone and its retry reuses the step, closed or not. The check never refuses the
    write. The item of what the landed build leaves is appended to the project's log
    before `finish.done` (`_left_entries`); why it could not be made goes in `unmade`.
    Before the write the project's first use of finished lines is recorded where it is
    not yet (`finished.first_use`), and after a write that finished the build a round
    that is ready with no line asks for one (`finished.ask`).
    Returns the write and the line naming the step or why there is none."""
    from . import install_steps

    before, landing = (None, None) if landed is None else landed
    unmade = [] if unmade is None else unmade
    outcome = (install_steps.manual(build.repo, stage, landing)
               if install_steps.is_manual(settings, build.repo)
               else install_steps.check(build.repo, build.target, landing, before, root,
                                        prefix=source_prefix))

    def after(view) -> list[Unmet]:
        if _ended(view.state, stage):
            return []
        now = seen_now(view, name, stage, settings, refuse=False, tips=at_tip)
        if isinstance(now, Unmet):
            return [now]
        return [one.unmet for one in gates_now(view, name, stage, now, tip, settings)
                if one.number in AFTER]

    def event(view, _result):
        if _ended(view.state, stage):
            return None
        done = write.Entry(DONE, {"stage": stage, "tip": tip,
                                  **_first_at(view.state, stage, tip)})
        entries: list[write.Entry] = []
        asked = (None if item is None else render_step.owed_question(
            view.state, view.project_state, item, name=name, by=by,
            at=log.stamp() if at is None else at))
        if asked is not None:
            entries.append(write.Entry(QUESTION, asked, log=write.PROJECT))
        unmade.clear()
        entries += _left_entries(view, name, stage, unmade)
        step = install_steps.entry(view.state, outcome, stage=stage, name=name)
        if step is not None:
            entries.append(step)
        entries.append(done)
        return entries

    home = folders.Home(where.project, where.rounds_dir)
    finished.first_use(home, by=by)
    written = write.record(where, by=by, gates=[after], event=event, wait_s=wait_s,
                           at=at, env=env, with_project=True)
    if _done_event(written) is None:
        unmade.clear()
    else:
        finished.ask(name, by=by, settings=settings, comms=telling.LOAD)
    return written, install_steps.finish_line(written.events, outcome, done=DONE)


def _left_entries(view, name: str, stage: str, unmade: list[str]) -> list[write.Entry]:
    """The entries of the item the landed build of `stage` leaves, as the write's `view`
    reads the round's log and the project's; none, with why in `unmade`, where they
    can't be made."""
    from . import findings, hand_in

    project = view.where.project

    def on_error(entry: write.Entry, exc: Exception) -> None:
        unmade.append(f"could not record {entry.type} for what {stage} leaves on the list "
                      f"of {project} ({type(exc).__name__}: {exc}). "
                      f"See moxi rounds later list {project}")

    try:
        build = builds.current(view.state, stage)
        handed = hand_in.of_build(view.state, build) if build is not None else []
        owed = str(handed[-1].get("owed") or "").strip() if handed else ""
        if owed.lower() == "none":
            owed = ""
        left = [one.key for one in (findings.of_build(view.state, build)
                                    if build is not None else ())
                if one.open and one.goes == findings.LATER]
        entries = put_off.landed_entries(put_off.fold(view.project_events), name, stage,
                                         owed=owed, left=left, machine=places.host())
        return [replace(entry, on_error=on_error) for entry in entries]
    except UnfencedTest:
        raise
    except Exception as exc:  # noqa: BLE001 -- the item never holds the finish
        unmade.append(f"what {stage} leaves could not be put on the list of "
                      f"{project} ({type(exc).__name__}: {exc}); add it: "
                      f"moxi rounds later add {name} TEXT --until WAIT")
        return []


def _owed_item(state: states.State, build: builds.Build, tip: str, done: list[Action],
               root: Path) -> render_step.OwedItem | None:
    """The render step's owed item of `build` finished at `tip`, read from the first
    merge action of `done` in state `ok` or `found`, its `target_before` the target
    before it as this finish recorded or found it on record."""
    merged = next((one for one in done if one.kind == own.MERGE
                   and one.state in (OK, FOUND)), None)
    return render_step.owed_item(state, build, Git(root), tip=tip,
                                 target_before=None if merged is None
                                 else merged.target_before)


def _owed_said(item: render_step.OwedItem | None, written: write.Written) -> str | None:
    """What the finish whose write was `written` says of its owed `item`."""
    if not written.events:
        return None
    asked = next((event for event in written.events if event.get("type") == QUESTION),
                 None)
    return render_step.owed_said(
        item, project=written.where.project, asked=asked,
        project_state=written.view.project_state)


# -- a queue member's finish -------------------------------------------------------------

def finish_member(name: str, stage: str, *, tip: str, by: str, settings,
                  wait_s: float = write.WAIT_S, at: str | None = None,
                  env=None, source_prefix: str | None = None) -> Finished | None:
    """Finish a queue member whose merge the lander put on its target, reading the build
    at its joined tip `tip` and not at its branch's tip now. It runs under the finish
    lock the lander already holds, so it takes none: a take here would be refused by
    the lander, the live holder. `source_prefix` is the environment whose source record
    is read for the install step, this process's when left out.

    The merge is not made but found (`_found`): the member's own `--no-ff` merge in the
    candidate is its landing, with the target before it as `target_before`, and is
    recorded `found` unless a record at `tip` already settles it. Then `finish.done` is
    appended at `tip` when the gates read on the log still hold there (`_record_done`),
    and the worktree, scratch folder, branch and CI's refs are cleaned up as a finish
    cleans them, what the cleanup left recorded as `finish.kept`. A commit made on the
    branch after the lander's re-read leaves the branch and its folders in place and
    does not refuse the record. A gate that turned
    since the re-read is refused after the merge's record, so the build reads merged
    and not finished, as after a finish refused after its merge.

    Each step is skipped when it was done, so a lander killed midway runs this again:
    None when the build has ended already. Raises `Refused` when the build at `tip` is
    not on its target, or with the gates that no longer hold."""
    project, slug = folders.split(name)
    home = folders.home(project, settings)
    name = f"{home.project}/{slug}"
    where = write.Where(home.project, home.rounds_dir, slug)
    view = write.look(where, wait_s=wait_s, env=env)
    build = builds.current(view.state, stage)
    if build is None or build.ended is not None:
        return None
    _key, root = folders.root(build.repo)
    at_tip = {stage: tip}
    read = open_builds.of_round(name, [build.repo], settings=settings, tips=at_tip)
    if stage not in read:
        raise Refused([Unmet(f"{stage}'s build can't be read in {build.repo}",
                             f"moxi rounds show {name}")])
    settled = finish_actions.records(view.state, build, tip)
    done: list[Action] = []
    for action in own.build_setting(settings, build.repo, "finish"):
        last = settled.get(action["id"])
        if last is not None and last.get("state") in SETTLED:
            done.append(Action(action["id"], action["do"], last["state"], ran=False,
                               landing=last.get("landing"),
                               target_before=last.get("target_before")))
            continue
        result = (_found(read[stage].status, root, tip, action_id=action["id"],
                         name=name, stage=stage)
                  if action["do"] == own.MERGE else None)
        if result is None:
            raise Refused([Unmet(
                f"{stage} at {tip[:12]} is not on {build.target}, so the lander has "
                f"nothing of its {action['do']} to record",
                f"moxi rounds queue --repo {build.repo}")])
        _record_action(where, stage, tip, result, by=by, wait_s=wait_s, at=at, env=env)
        done.append(result)
    item = _owed_item(view.state, build, tip, done, root)
    unmade: list[str] = []
    written, install = _record_done(
        where, name, stage, tip, at_tip, settings=settings, by=by, wait_s=wait_s, at=at,
        env=env, build=build, root=root, landed=_landed(done),
        source_prefix=source_prefix, item=item, unmade=unmade)
    cleaned = _clean_up(view.state, name, build, tip, done, root, settings=settings,
                        env=env)
    left = _record_kept(where, build, tip, cleaned, by=by, wait_s=wait_s, at=at, env=env)
    refs = ci_refs.remove(written.view.state, build, settings)
    return Finished(name=name, stage=stage, tip=tip, actions=tuple(done),
                    event=_done_event(written),
                    failed=written.failed + left.failed, removed=cleaned.removed,
                    kept=cleaned.kept, branch=cleaned.branch, refs=refs,
                    unscanned=cleaned.unscanned, unrecorded=left.unrecorded,
                    started=_start_next(name, stage, written, by=by, settings=settings,
                                        env=env),
                    owed=_owed_said(item, written), install=install,
                    later=unmade[0] if unmade else None)


def _acts(recorded: list[str], done: list[Action], build: builds.Build,
         stage: str) -> tuple[str, ...]:
    """What a finish stopped before `finish.done` did and recorded, a line each: the
    `recorded` lines of this run, then, when a merge of this run or one before it is on
    the target, that the build reads merged and is not finished."""
    merged = next((one for one in done if one.kind == own.MERGE
                   and one.state in (OK, FOUND)), None)
    if merged is None:
        return tuple(recorded)
    return (*recorded, f"{stage} reads merged, not finished: its merge "
            f"{str(merged.landing)[:12]} is on {build.target}")


def _said(result: Action) -> str:
    landed = ("" if result.landing is None
              else f", {result.landing[:12]} on the target")
    return f"{result.id} ({result.kind}): {result.state}{landed}"


# -- the cleanup -------------------------------------------------------------------------

def _clean_up(state: states.State, name: str, build: builds.Build, tip: str,
              done: list[Action], root: Path, *, settings, env) -> _Cleaned:
    """Step 6: remove what the finish of `build` at `tip` leaves, under the removal
    rule, and give what was done; `branch` is said on the result, and `branch_kept`
    says why the branch stays whenever it does. The build's shots go whatever became
    of the merge, since the build has ended either way. Nothing here undoes the
    finish."""
    cleaned = _clean_dirs(state, name, build, tip, done, root, settings=settings, env=env)
    project, slug = folders.split(name)
    removed, kept = render_step.remove_sets(project, slug, build.stage, env=env)
    return replace(cleaned, removed=cleaned.removed + removed, kept=cleaned.kept + kept)


def _clean_dirs(state: states.State, name: str, build: builds.Build, tip: str,
                done: list[Action], root: Path, *, settings, env) -> _Cleaned:
    """`_clean_up`'s worktree, scratch folder and branch."""
    commissioned = checking.commission_of(state, build)
    merged = any(one.kind == own.MERGE and one.state in (OK, FOUND) for one in done)
    recorded = {kind: Path(places.expand_home(commissioned[kind]))
                for kind in (removal.WORKTREE, removal.SCRATCH) if commissioned.get(kind)}
    there = {kind: place for kind, place in recorded.items() if place.is_dir()}
    if not merged:
        cleaned, unread = sweeping.remove_build_dirs(
            name, commissioned, (removal.SCRATCH,), stage=build.stage,
            settings=settings, env=env, after_gate=True)
        branch = _is_branch(root, build.branch)
        stays_why = _no_merge_why(worktree=removal.WORKTREE in there, branch=branch)
        stays = tuple(removal.Kept(there[kind], "no merge", stays_why, kind=kind)
                      for kind in there if kind == removal.WORKTREE)
        return _Cleaned(cleaned.removed, stays + cleaned.kept, unscanned=unread,
                        branch_kept=stays_why if branch else None)
    try:
        now = Git(root).branch(build.branch)
        why = (f"the branch {build.branch} is gone" if now is None else
               f"the branch {build.branch} moved to {now[:12]} after the finish at "
               f"{tip[:12]}")
    except GitError as exc:
        now, why = None, f"the branch {build.branch} can't be read: {exc.reason}"
    if now != tip:
        stays_why = f"{why}, so its folders and the branch stay"
        return _Cleaned(kept=tuple(removal.Kept(place, "tip", stays_why, kind=kind)
                                   for kind, place in there.items()),
                        branch_kept=None if now is None else stays_why)
    keep_branch = own.build_setting(settings, build.repo, "keep_branch")
    cleaned, unread = sweeping.remove_build_dirs(
        name, commissioned, stage=build.stage, settings=settings, env=env,
        deletes=None if keep_branch else build.branch, after_gate=True)
    if keep_branch:
        return _Cleaned(cleaned.removed, cleaned.kept, unscanned=unread,
                        branch_kept=KEEP_BRANCH)
    if any(one.kind == removal.WORKTREE for one in cleaned.kept):
        return _kept_branch(cleaned, "its worktree was kept, and git deletes no branch a "
                            "worktree has checked out", unread)
    try:
        Git(root)._run("branch", "-d", build.branch)
    except GitError as exc:
        return _kept_branch(cleaned, exc.reason, unread)
    return _Cleaned(cleaned.removed, cleaned.kept, "deleted", unread)


#: Why a branch stays in a repo whose `keep_branch` is set.
KEEP_BRANCH = "the repo's keep_branch setting keeps it"


def _kept_branch(cleaned: removal.Removed, why: str, unread: tuple[str, ...]) -> _Cleaned:
    return _Cleaned(cleaned.removed, cleaned.kept, f"kept: {why}", unread, branch_kept=why)


def _no_merge_why(*, worktree: bool, branch: bool) -> str:
    """Why what a finish with no merge leaves stays, naming only what is there: the
    worktree, the branch, or both."""
    stays = [one for one, there in (("the worktree", worktree), ("the branch", branch))
             if there]
    return (f"no merge action put the work on the target, so {' and '.join(stays)} "
            f"{'stay' if len(stays) > 1 else 'stays'}")


def _is_branch(root: Path, branch: str) -> bool:
    """Whether `branch` is a branch of the repo at `root`; False where git can't say."""
    try:
        return Git(root).branch(branch) is not None
    except GitError:
        return False


@dataclass(frozen=True)
class _Cleaned:
    """What the cleanup did: the folders `removed` and `kept`, what became of the
    branch as said (`branch`), the lines saying the scratch gate was not run, and
    `branch_kept`, why the branch stays, None when it was deleted or is gone."""

    removed: tuple[Path, ...] = ()
    kept: tuple[removal.Kept, ...] = ()
    branch: str | None = None
    unscanned: tuple[str, ...] = ()
    branch_kept: str | None = None


# -- reading the build -------------------------------------------------------------------

def open_build(state: states.State, name: str, stage: str, *, settings=None,
               env=None) -> builds.Build:
    build = builds.current(state, stage)
    if state.status != states.OPEN:
        raise Refused([Unmet(f"the round {name} is {state.status}: it finishes no build",
                             f"moxi rounds show {name}")])
    if build is None:
        from . import commissioning

        settings = own.load() if settings is None else settings
        raise Refused([Unmet(
            f"{stage} has no build in {name}, so nothing is finished",
            commissioning.with_kind(
                f"moxi rounds commission {name} {stage} --builder NAME",
                state, settings=settings, stage=stage, env=env))])
    if build.ended is not None:
        raise Refused([Unmet(f"{stage}'s build is {build.ended}: nothing is left to do, "
                             "and no second finish is recorded",
                             f"moxi rounds show {name}")])
    return build


def _first_at(state: states.State, stage: str, tip: str) -> dict:
    """`finish.done`'s `first_commit_at` for the stage's build at `tip`, where git gives
    it."""
    build = builds.current(state, stage)
    try:
        _key, root = folders.root(build.repo) if build is not None else (None, None)
    except RoundsError:
        return {}
    first = (None if root is None
             else checking.first_commit_at(Git(root), build.base, tip))
    return {} if first is None else {"first_commit_at": first}


def _ended(state: states.State, stage: str) -> bool:
    build = builds.current(state, stage)
    return build is not None and build.ended is not None


def seen_now(view, name: str, stage: str, settings, *, refuse: bool = True,
             tips: Mapping[str, str] | None = None, read=None, run_trial: bool = False):
    """What git and the settings say now of the stage's build, at the tip `tips` gives
    it, else at its branch's tip now; `read` is the round's open builds as
    `open_builds.of_round` read them, read here when left out. With `run_trial` the
    drift's trial merge is run, as a reader that decides the drift gate runs it
    (`checking.seen_of`). With `refuse` false, the problem that kept it from being read
    is given back as an `Unmet` instead of raised."""
    seen = checking.seen_of(view.state, name, settings=settings, tips=tips,
                            read=read, run_trial=run_trial).get(stage)
    problem = (Unmet(f"{stage}'s build can't be read", f"moxi rounds show {name}")
               if seen is None else seen.problem)
    if problem is None:
        return seen
    if not refuse:
        return problem
    raise Refused([problem])


def gates_now(view, name: str, stage: str, seen, tip: str, settings) -> tuple:
    return finish_gates.unmet(
        view.state, stage, seen=seen, tip=tip, name=name, register=view.project_state,
        on_closed=lambda round_name: questions.is_closed(round_name, settings))


def _moved(seen, tip: str, *, name: str, stage: str) -> list[Unmet]:
    if seen.tip is None or seen.tip == tip:
        return []
    return [Unmet(f"{stage}'s branch moved from {tip[:12]} to {seen.tip[:12]} since its "
                  "gates were read", f"moxi rounds finish {name} {stage}")]


# -- a merge found in git ----------------------------------------------------------------

def _found(status: builds.Status, root: Path, tip: str, *, action_id: str, name: str,
           stage: str) -> Action | None:
    """The merge action recorded `found` when the build, as `status` read it, is already
    merged into its target; None when it is not, and the merge is to be made."""
    if status.state != builds.MERGED:
        return None
    if status.by == builds.HAND_MERGE:
        merge = str(status.hand_merge)
        return Action(action_id, own.MERGE, FOUND, landing=merge,
                      target_before=status.target_before,
                      output=MergeGit(root).shortstat(f"{merge}^1", merge),
                      hand_merge=True)
    if status.by == builds.FAST_FORWARD:
        return Action(action_id, own.MERGE, FOUND, landing=tip,
                      target_before=status.target_before)
    raise Refused([Unmet(
        f"{stage}'s build is on its target by a merge of its own finish at another tip, "
        f"and its branch is now at {tip[:12]}, which holds nothing more; recording that "
        "merge again would leave the build's landings telling no head apart",
        f"move {stage}'s branch back to the tip its finish merged, then moxi rounds "
        f"finish {name} {stage}")])


# -- a push and a command ----------------------------------------------------------------

def _push(root: Path, build: builds.Build, tip: str, action: Mapping, *,
          landing: str | None) -> Action:
    """Push the target at `landing` when a merge action came before, else the build's
    branch at `tip`. A push of the target git refuses passes when the remote's target
    already holds the landing: it is there or moved on past it, and the push would have
    changed nothing. git never moves the remote's target back, since nothing is forced.
    A push that ran past `PUSH_TIMEOUT_S` says how to push it once by hand."""
    remote = str(action["remote"])
    ref = (f"{landing}:refs/heads/{build.target}" if landing is not None
           else f"{tip}:refs/heads/{build.branch}")
    answer = gitreads.remote(root, "push", remote, ref, timeout_s=PUSH_TIMEOUT_S)
    said = gitreads.told(answer, "push")
    if answer.state == core_git.TIMED_OUT:
        said = f"{said}; {checking.by_hand(root, ['git', 'push', remote, ref])}"
    if answer.ok or landing is None:
        return Action(action["id"], own.PUSH, OK if answer.ok else FAILED,
                      output=said)
    there = _remote_holds(root, remote, build.target, landing)
    if there is None:
        return Action(action["id"], own.PUSH, FAILED, output=said)
    return Action(action["id"], own.PUSH, OK,
                  output=f"{remote}'s {build.target} is at {there[:12]}, which holds "
                         f"{landing[:12]} already: nothing was pushed")


def _remote_holds(root: Path, remote: str, target: str, landing: str) -> str | None:
    """The commit `remote`'s branch `target` is at when it holds `landing` (is it, or
    has it as an ancestor); None when it does not, or can't be read. A head this repo
    lacks is fetched so its history can be read. The fetch writes no FETCH_HEAD and
    names no ref to write, but git still refreshes the remote-tracking branch
    `refs/remotes/<remote>/<target>` from it, as a push that succeeds does; it changes
    no other ref."""
    ref = f"refs/heads/{target}"
    listed = gitreads.remote(root, "ls-remote", remote, ref, timeout_s=PUSH_TIMEOUT_S)
    heads = [line.split()[0] for line in listed.shown.splitlines()
             if listed.ok and line.split()[1:] == [ref]]
    if len(heads) != 1 or not gitreads.is_id(heads[0]):
        return None
    head = heads[0]
    git = Git(root)
    try:
        if not git.present([head]):
            gitreads.remote(root, "fetch", "--quiet", "--no-tags", "--no-write-fetch-head",
                            remote, ref, timeout_s=PUSH_TIMEOUT_S)
            if not git.present([head]):
                return None
        return head if git.is_ancestor(landing, head) else None
    except GitError:
        return None


def _command(state: states.State, name: str, build: builds.Build, root: Path, tip: str,
             action: Mapping) -> Action:
    """Run a command action in the build's worktree, its output the caller's own."""
    commissioned = checking.commission_of(state, build)
    worktree = Path(places.expand_home(commissioned.get("worktree")))
    argv = checking.fill(action["argv"], checking.values(name, build, root=root, tip=tip))
    timeout_s = action.get("timeout_s")
    try:
        done = proc.run(argv, timeout_s=timeout_s, env=gitreads.git_env(),
                        cwd=worktree, capture=False)
    except subprocess.TimeoutExpired:
        return Action(action["id"], own.COMMAND, FAILED,
                      output=f"{shlex.join(argv)} ran past {timeout_s:g} seconds")
    except OSError as exc:
        return Action(action["id"], own.COMMAND, FAILED,
                      output=f"{shlex.join(argv)} could not be started: {exc}")
    if done.returncode == 0:
        return Action(action["id"], own.COMMAND, OK)
    return Action(action["id"], own.COMMAND, FAILED,
                  output=f"{shlex.join(argv)} exited {done.returncode}")


# -- the merge ---------------------------------------------------------------------------

def _own_checkout(build: builds.Build, settings) -> Path:
    """Where finish adds a checkout of the build's target that no worktree has."""
    return (places.worktree_dir(settings) / build.repo
            / f"{CHECKOUT_PREFIX}{places.encode(build.target)}")


def _is_own(place: Path, build: builds.Build, settings) -> bool:
    return place.resolve() == _own_checkout(build, settings).resolve()


def _merge(root: Path, build: builds.Build, tip: str, target_head: str, *, settings,
           action_id: str, rerun: str) -> Action:
    git = MergeGit(root)
    place = git.checkout_of(build.target)
    # A checkout of the target at finish's own place is finish's own, though a stopped
    # finish left it: it is merged in and removed after, as one added now would be.
    has_merge_target = own.has_merge_target(settings, build.repo)
    settled_files = own.settled_files(settings, build.repo)
    if place is not None and not _is_own(place, build, settings):
        return _merge_at(place, build, tip, target_head, action_id=action_id,
                         rerun=rerun, has_merge_target=has_merge_target,
                         settled_files=settled_files)
    if place is None:
        place = _own_checkout(build, settings)
        git.add_checkout(place, build.target)
    try:
        made = _merge_at(place, build, tip, target_head, action_id=action_id,
                         rerun=rerun, has_merge_target=has_merge_target,
                         settled_files=settled_files)
    finally:
        # The checkout made for the merge goes only when it holds nothing a removal
        # would lose; the merge it made stands either way.
        kept = removal.checkout_removal(root, place, settings=settings, repo=build.repo)
    return made if kept is None else replace(made, kept=kept)


def _merge_at(place: Path, build: builds.Build, tip: str, target_head: str, *,
              action_id: str, rerun: str, has_merge_target: bool,
              settled_files: dict | None) -> Action:
    there = MergeGit(place)
    unmet = []
    if there.has_changes():
        unmet.append(Unmet(f"the checkout of {build.target} at {place} holds "
                           "uncommitted changes, so the merge can't be made there",
                           f"commit or remove them, then {rerun}"))
    head = there.head()
    if head != target_head:
        unmet.append(Unmet(f"the checkout of {build.target} at {place} is at "
                           f"{str(head)[:12]}, not the target's head "
                           f"{target_head[:12]}",
                           f"bring that checkout to {build.target}, then {rerun}"))
    if unmet:
        raise Refused(unmet)
    code, output = there.merge(tip, f"Merge branch '{build.branch}'")
    conflicts = code != 0 and there.conflicts()
    if code != 0 and there.merging():
        # A merge stopped by a conflict or by a hook is taken back whole, so the
        # target's checkout is as it was.
        there.abort()
    if conflicts:
        way = rebuilding.merge_way(build.target, has_merge_target=has_merge_target)
        raise Refused([Unmet(
            f"merging {build.branch} at {tip[:12]} into {build.target} conflicts; "
            "the merge was aborted",
            f"{way}, run moxi rounds check, then {rerun}")])
    if code != 0:
        return Action(action_id, own.MERGE, FAILED, output=output)
    landing = there.head()
    return Action(action_id, own.MERGE, OK, landing=landing,
                  target_before=target_head, output=output,
                  not_settled=tuple(rebuilding.paths_to_settle(
                      there, settled_files, target=target_head, tip=tip)))


def _left_checkout_removed(found: Action, root: Path, build: builds.Build,
                           settings) -> Action:
    """`found` once the checkout of the target at finish's own place, which a stopped
    finish left and may have merged in, is removed under the no-lost-work rule; one that
    rule keeps is named in `kept`."""
    place = MergeGit(root).checkout_of(build.target)
    if place is None or not _is_own(place, build, settings):
        return found
    kept = removal.checkout_removal(root, place, settings=settings, repo=build.repo)
    return found if kept is None else replace(found, kept=kept)


class MergeGit(Git):
    """The git calls of the merge action, in the repo or worktree at `root`."""

    def checkout_of(self, branch: str) -> Path | None:
        """The worktree that has `branch` checked out, or None."""
        _, out = self._run("worktree", "list", "--porcelain")
        place = None
        for line in out.splitlines():
            if line.startswith("worktree "):
                place = Path(line[len("worktree "):])
            elif line == f"branch refs/heads/{branch}" and place is not None:
                return place
        return None

    def add_checkout(self, place: Path, branch: str) -> None:
        self._run("worktree", "add", "--quiet", str(place), branch)

    def head(self) -> str | None:
        return self._commit("HEAD")

    def conflicts(self) -> bool:
        """Whether the work tree holds paths a merge left unmerged."""
        _, out = self._run("diff", "--name-only", "--diff-filter=U")
        return bool(out.strip())

    def merging(self) -> bool:
        code, _ = self._run("rev-parse", "--verify", "--quiet", "MERGE_HEAD", ok=(0, 1))
        return code == 0

    def shortstat(self, start: str, end: str) -> str:
        """What `git diff --shortstat` says of `start` to `end`, one line."""
        _, out = self._run("diff", "--shortstat", start, end)
        return out.strip()

    def abort(self) -> None:
        self._run("merge", "--abort")

    def merge(self, tip: str, message: str) -> tuple[int, str]:
        """Merge the commit `tip` with a merge commit whose message is `message`: the
        exit code and what git printed, or 124 for one that ran past its time limit."""
        return gitreads.make_commit(self.root, "the merge", "merge", "--no-ff", "--no-edit",
                                    "-m", message, tip, timeout_s=MERGE_TIMEOUT_S)

    def start_merge(self, tip: str) -> tuple[int, str]:
        """Merge the commit `tip` into the index and the work tree and stop before the
        commit, the merge left under way: the exit code and what git printed, or 124 for
        one that ran past its time limit."""
        return gitreads.make_commit(self.root, "the merge", "merge", "--no-ff",
                                    "--no-commit", tip, timeout_s=MERGE_TIMEOUT_S)


__all__ = ["ACTION", "DONE", "QUESTION", "KEPT", "KEEP_BRANCH", "OK", "FAILED", "FOUND", "STARTED",
           "SETTLED", "REPEAT", "AGAIN", "SKIPPED", "UNDER_LOCK",
           "AFTER", "CHECKOUT_PREFIX", "MERGE_TIMEOUT_S", "PUSH_TIMEOUT_S", "ActionFailed",
           "Action", "Finished", "Held", "finish", "finish_member", "open_build", "seen_now",
           "gates_now", "MergeGit"]
