"""Interface 2 and 4 reads for launching round steps, pulling queued round work and
queuing a stage's check.

- `queue_work()` lists every step across every open round whose active worker record has
  `queued` set and that `moxi rounds next` reports as ready with no waits.
- `step_launch(name, step, stage=None)` gives what a launch for one step of a round
  needs: `cwd` (the build's worktree for a stage step, the round's folder for a round's
  own step), `branch` (None for a round's own step), `tier`, `models` (the `models`
  table's model per harness for that tier, plus `default_model` when the tier names one
  model for every harness), `role`, `lead` and `work`.
- `check_due(name, stage)` says whether a stage's check is due to be run now, after a
  job that builds it ended: due, or the first reason it isn't (`DUE_REASONS`).

Nothing here writes: no log, no generated file, and not the index either.
"""

from __future__ import annotations

from pathlib import Path

from . import (brake, builds, check_line, checking, drift, flows, folders, index, leads,
               log, model_tiers, next_step, places, questions, report_block, showing,
               step_workers, steps)
from . import settings as own
from . import state as states
from .errors import BadArgument, NoLog, Refused, Unmet, Unreadable
from .gitreads import GitError


def _resolve_brief(stored: str | None, round_dir: Path) -> str | None:
    """Resolve a stored brief path (relative to `round_dir`, `~`-contracted, or
    absolute) to a path string usable from any working directory."""
    if stored is None:
        return None
    expanded = places.expand_home(stored)
    path = Path(expanded)
    if not path.is_absolute():
        return str(round_dir / path)
    return expanded


def queue_work(*, settings=None) -> list[dict]:
    """Every step across every open round whose active worker record has `queued` set
    and that `next_step.read` reports as ready with no waits. It runs no trial merge: a
    build's drift reads the kept trial answer only (`run_trial` false).

    Each row is `{"round", "stage", "step", "role", "brief", "brief_sha256", "harness"}`.
    Unreadable rounds and projects with no rounds folder are skipped. Writes nothing.
    """
    settings = own.load() if settings is None else settings
    homes, _unresolved = folders.homes(settings)
    rows: list[dict] = []
    for home in homes:
        for summary in index.rounds(home.project, home.rounds_dir):
            if summary.unreadable is not None or summary.status != states.OPEN:
                continue
            try:
                round_state = states.fold(
                    log.read_round(log.round_log(summary.log_dir)))
            except (NoLog, Unreadable, OSError):
                continue
            queued = step_workers.queued_steps(round_state)
            if not queued:
                continue
            said = next_step.read(summary.name, settings=settings, run_trial=False)
            if "unreadable" in said:
                continue
            ready = {
                (group["step"], group["stage"]): group
                for group in said.get("groups", ())
                if group.get("built")
                and group.get("state") == steps.READY
                and not group.get("waits")
            }
            for item in queued:
                group = ready.get((item.step, item.stage))
                if group is None:
                    continue
                rows.append({
                    "round": summary.name,
                    "stage": item.stage,
                    "step": item.step,
                    "role": item.role or group.get("by"),
                    "brief": _resolve_brief(item.brief, summary.log_dir),
                    "brief_sha256": item.brief_sha256,
                    "harness": item.harness,
                })
    return rows


def work_of(step: str, found: showing.Shown, group: dict,
            build: builds.Build | None) -> str:
    """The queue `work` label for `step` from `next`'s reads: `build` for `build`,
    `draft` for `design`, `check` for `check` and a first pass of `verify-build` or
    `verify-design`, `recheck` for a re-check of either, and the step's own name for
    every other step."""
    if step == steps.BUILD:
        return "build"
    if step == steps.DESIGN:
        return "draft"
    if step == steps.CHECK:
        return "check"
    if step == steps.VERIFIES:
        pass_ = group.get("pass")
        if pass_ == report_block.FULL:
            return "check"
        if pass_ in (report_block.RECHECK, report_block.DRIFT):
            return "recheck"
        return "recheck" if brake.had_full_pass(found.state) else "check"
    if step == steps.VERIFY_BUILD:
        if build is not None and drift.newest_verdict(found.state, build) is not None:
            return "recheck"
        return "check"
    return step


def step_launch(name: str, step: str, stage: str | None = None, *,
                settings=None) -> dict:
    """What a launch for `step` (on `stage` for a stage step, None for a round's own
    step) of the round `name` needs, reusing `next`'s reads and tier.

    Returns `{"round", "stage", "step", "cwd", "branch", "tier", "models",
    "default_model", "role", "lead", "work"}`. Writes nothing.
    """
    if not isinstance(name, str) or not name.strip():
        raise BadArgument("nothing says which round to read",
                          "name a round as <project>/<slug>")
    if not isinstance(step, str) or not step.strip():
        raise BadArgument("nothing says which step to launch",
                          "name a step of the round's flow")
    if stage is not None and (not isinstance(stage, str)
                              or not questions.STAGE.fullmatch(stage)):
        raise BadArgument(f"{stage!r} is not a stage's id", "name the stage as B<n>")
    settings = own.load() if settings is None else settings
    found = showing.show(name, settings=settings, refresh=False)
    if found.unreadable is not None:
        raise found.unreadable
    show = f"moxi rounds show {found.name}"
    ordered = dict(steps.order(found.state.steps))
    if step not in ordered:
        listed = ", ".join(ordered)
        raise Refused([Unmet(
            f"{step!r} is not a step of {found.name}'s flow {found.state.flow} "
            f"({listed})", show)])
    is_stage = flows.STEPS.get(step, flows.STAGE) == flows.STAGE
    if is_stage and stage is None:
        raise Refused([Unmet(
            f"{step} is a stage's step and needs a stage B<n>",
            f"name a stage B<n> for {step} of {found.name}")])
    if not is_stage and stage is not None:
        raise Refused([Unmet(
            f"{step} is a round's own step and takes no stage ({stage})",
            f"leave stage out for {step} of {found.name}")])
    if is_stage:
        build = builds.current(found.state, stage)
        if build is None:
            raise Refused([Unmet(f"{stage} of {found.name} is not commissioned",
                                 f"moxi rounds next {found.name}")])
        if build.ended == builds.FINISHED:
            raise Refused([Unmet(f"{stage} of {found.name} is already finished", show)])
        if build.ended is not None:
            raise Refused([Unmet(f"{stage} of {found.name} has no open build",
                                 f"moxi rounds next {found.name}")])
        commissioned = checking.commission_of(found.state, build)
        cwd = str(places.expand_home(commissioned.get("worktree")))
        branch: str | None = build.branch
    else:
        build = None
        cwd = str(found.round_dir)
        branch = None

    seen = checking.seen_of(found.state, found.name, settings=settings)
    every = steps.of(found.state, name=found.name, on_closed=found.on_closed,
                     register=found.register, seen=seen)
    matched = next((one for one in every if one.step == step and one.stage == stage),
                   None)
    if matched is None:
        where = f"{found.name} {stage}" if stage else found.name
        raise Refused([Unmet(f"{where} has no {step} step to launch",
                             f"moxi rounds next {found.name}")])
    group = next_step.group(found, matched, settings["models"], seen, fill=True,
                            count_numbers=False)
    tier = group["tier"]
    if step == steps.VERIFIES and tier is None:
        pass_ = (report_block.RECHECK if brake.had_full_pass(found.state)
                 else report_block.FULL)
        tier = model_tiers.held_to(found.state.steps, steps.VERIFIES, pass_)
    pairs = model_tiers.models_of(settings["models"], tier)
    models_by_harness = {harness: model for harness, model in pairs
                         if harness is not None}
    default_model = next((model for harness, model in pairs if harness is None), None)
    role = step_workers.role_of(found.state.steps, step)
    lead_info = leads.of(found.state, found.project_lead)
    lead_name = None if lead_info is None else lead_info["name"]
    work = work_of(step, found, group, build)
    return {
        "round": found.name,
        "stage": stage,
        "step": step,
        "cwd": cwd,
        "branch": branch,
        "tier": tier,
        "models": models_by_harness,
        "default_model": default_model,
        "role": role,
        "lead": lead_name,
        "work": work,
    }


#: Why `check_due` reads a stage's check as not due, in the order they are read; the
#: first that applies is given.
BUILD_ENDED = "build-ended"
CHECK_PASSED_AT_TIP = "check-passed-at-tip"
CHECK_FAILED_AT_TIP = "check-failed-at-tip"
CHECK_NOT_READY = "check-not-ready"
CHECK_IN_LINE = "check-in-line"
CHECK_STEP_OWNED = "check-step-owned"
DUE_REASONS = (BUILD_ENDED, CHECK_PASSED_AT_TIP, CHECK_FAILED_AT_TIP, CHECK_NOT_READY,
               CHECK_IN_LINE, CHECK_STEP_OWNED)


def check_due(name: str, stage: str, *, settings=None) -> dict:
    """Whether the check of `stage` in the round `name` is due to be run now: `due`
    true, or false with the first of `DUE_REASONS` that applies:

    - `build-ended`: the stage has no open build (never commissioned, finished, or
      ended otherwise);
    - `check-passed-at-tip`: a run of the check passed at the build's tip;
    - `check-failed-at-tip`: a run of the check at the tip failed, and none passed
      there (`run` is the newest that failed);
    - `check-not-ready`: `next` reads the stage's check step as other than ready;
    - `check-in-line`: a ticket of the machine's check line, waiting or holding a
      place, names the round, the stage and the check;
    - `check-step-owned`: the stage's check step has an active worker record, a name
      or `queued`.

    Returns `{"round", "stage", "due", "reason", "detail", "cwd", "lead", "tip",
    "run"}`: `detail` a line saying why it isn't due (None when due), `cwd` the build's
    worktree, `lead` the round's lead's name and `tip` the branch's tip, each None where
    it can't be read; `run` is the run at the tip a reason names, as `{"n", "exit",
    "log"}` (the run's event number, its exit code, None for a run ended at its time
    limit, and its output file), else None. Takes no lock and writes nothing.
    """
    if not isinstance(name, str) or not name.strip():
        raise BadArgument("nothing says which round to read",
                          "name a round as <project>/<slug>")
    if not isinstance(stage, str) or not questions.STAGE.fullmatch(stage):
        raise BadArgument(f"{stage!r} is not a stage's id", "name the stage as B<n>")
    settings = own.load() if settings is None else settings
    found = showing.show(name, settings=settings, refresh=False)
    if found.unreadable is not None:
        raise found.unreadable
    state = found.state
    lead_info = leads.of(state, found.project_lead)
    said = {"round": found.name, "stage": stage, "due": False, "reason": None,
            "detail": None, "cwd": None,
            "lead": None if lead_info is None else lead_info["name"],
            "tip": None, "run": None}

    def not_due(reason: str, detail: str) -> dict:
        return {**said, "reason": reason, "detail": detail}

    build = builds.current(state, stage)
    if build is None or build.ended is not None or state.status != states.OPEN:
        how = ("was never commissioned" if build is None
               else f"has no open build: its last one is {build.ended}"
               if build.ended is not None else "is in a round that has ended")
        return not_due(BUILD_ENDED, f"{stage} of {found.name} {how}")
    worktree = places.expand_home(checking.commission_of(state, build).get("worktree"))
    said["cwd"] = str(worktree)
    try:
        said["tip"] = checking.read_tip(Path(worktree), build.branch).tip
    except (GitError, OSError):
        pass
    tip = said["tip"]

    at_tip = ([] if tip is None else
              [one for one in checking.runs(state, stage, steps.CHECK)
               if one.get("commit") == tip])
    passed = [one for one in at_tip if one.get("exit_code") == 0]
    if passed or at_tip:
        run = (passed or at_tip)[-1]
        said["run"] = {"n": run["n"], "exit": run.get("exit_code"),
                       "log": _log_of(run)}
        if passed:
            return not_due(CHECK_PASSED_AT_TIP,
                           f"the check of {stage} passed at its tip {tip[:12]}")
        code = run.get("exit_code")
        how = "was ended at its time limit" if code is None else f"failed (exit {code})"
        return not_due(CHECK_FAILED_AT_TIP,
                       f"the check of {stage} at its tip {tip[:12]} {how}")

    seen = checking.seen_of(state, found.name, settings=settings)
    every = steps.of(state, name=found.name, on_closed=found.on_closed,
                     register=found.register, seen=seen)
    matched = next((one for one in every
                    if one.step == steps.CHECK and one.stage == stage), None)
    if matched is None:
        return not_due(CHECK_NOT_READY,
                       f"{found.name}'s flow has no check step for {stage}")
    group = next_step.group(found, matched, settings["models"], seen, fill=False,
                            count_numbers=False)
    if group["state"] != steps.READY or group["waits"]:
        waits = "; ".join(one["reason"] for one in group["waits"])
        return not_due(CHECK_NOT_READY,
                       f"the check step of {stage} is {group['state']}"
                       + (f": {waits}" if waits else ""))

    in_line = _in_line(found.name, stage, settings)
    if in_line is not None:
        return not_due(CHECK_IN_LINE, in_line)

    owner = next((one for one in step_workers.of_round(state)
                  if one.step == steps.CHECK and one.stage == stage), None)
    if owner is not None:
        whose = "queued for the pull" if owner.queued else f"held by {owner.worker}"
        return not_due(CHECK_STEP_OWNED, f"the check step of {stage} is {whose}")
    return {**said, "due": True}


def _log_of(run: dict) -> str | None:
    """The output file a `check.ran` names, as a path string; None when it names none."""
    output = run.get("output")
    return str(places.expand_home(output)) if isinstance(output, str) and output else None


def _in_line(name: str, stage: str, settings) -> str | None:
    """A line saying a check of `stage` in the round `name` waits in the machine's check
    line or holds a place of its lock now; None when none does. A ticket or holder
    record counts while its process lives, and a holder's run while it still runs after
    its rounds process is gone."""
    path = checking.lock_file()

    def ours(fields) -> bool:
        return (fields.get("round") == name and fields.get("stage") == stage
                and fields.get("step", steps.CHECK) == steps.CHECK)

    at_once = checking.lock_limits(settings).at_once
    for k in check_line.places(path, at_once):
        place = check_line.slot_path(path, k)
        record = check_line.holder(place) or check_line.orphan(place)
        if record is not None and ours(record):
            return f"a check of {stage} holds place {k} of the machine's check lock"
    for ticket in check_line.records(path):
        if not ticket.dead and ours(ticket.fields):
            return f"a check of {stage} waits in the machine's check line"
    return None


__all__ = ["DUE_REASONS", "check_due", "queue_work", "work_of", "step_launch"]
