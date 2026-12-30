"""Interface 2, 4 and 8 reads for launching round steps, pulling queued round work,
queuing a stage's check and reading whether a launch's step has its result.

- `queue_work()` lists every step across every open round whose active worker record has
  `queued` set and that `moxi rounds next` reports as ready with no waits, reading the
  launcher's queue at most once for all rounds.
- `step_launch(name, step, stage=None)` gives what a launch for one step of a round
  needs: `cwd` (the build's worktree for a stage step, the round's folder for a round's
  own step), `branch` (None for a round's own step), `tier`, `models` (the `models`
  table's model per harness for that tier, plus `default_model` when the tier names one
  model for every harness), `role`, `lead` and `work`. The `fix` step of a stage
  launches in the build's worktree as `work` `build`, its role the flow's own for `fix`,
  else `builder`.
- `check_due(name, stage)` says whether a stage's check is due to be run now, after a
  job that builds it ended: due, or the first reason it isn't (`DUE_REASONS`), and
  whether the parts of the pre-check that run before a verdict are owed now (`early`).
- `stage_build(name, stage)` reads one stage's build: its state (`STAGE_STATES`), its
  repo, that repo's `origin` URL, the round's lead and, for an open build, its
  `worktree` and `scratch` folders, reading git for that stage only.
- `launch_results(launches, since=None, steps=None)` says, for each launcher request
  id, whether the rounds step its launch claimed, or the step its job was queued for,
  records its own result and whether that result is recorded from inside the launch.

Nothing here writes: no log, no generated file, and not the index either.
"""

from __future__ import annotations

import time
from collections.abc import Mapping
from pathlib import Path

from moxi import exit as exits
from moxi import files

from . import (board, brake, builds, check_driver, check_line, check_places, checking,
               cloud_check, cloud_send, drift, flows, folders, index, leads, log, model_tiers,
               next_step, places, queue_read, questions, report_block, showing,
               step_workers, steps)
from . import settings as own
from . import state as states
from .errors import BadArgument, NoLog, Refused, RoundsError, Unmet, Unreadable
from .gitreads import Git, GitError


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

    The launcher's queue is read once for all rounds, at the first round with a step
    marked queued, and not at all with none (`queue_read.read`, its open jobs): a
    `verify-build` waits while a `fix` job of its stage is open, and a step whose own
    job is open is still given. Where the queue can't be read, no step waits on it.

    Each row is `{"round", "stage", "step", "role", "brief", "brief_sha256", "harness"}`.
    A `finish` queued with no brief adds `command`, the project's `land_command` filled
    for the build, and `tip`, its branch's tip; its `brief` is None. So does a `render`
    queued with no brief, its `command` `moxi rounds render ROUND B<n>`, given only
    while the verb is to run with no set serving the tip and, for the driver's own
    mark, while the driver queued it at that tip (`_render_row`).
    Unreadable rounds and projects with no rounds folder are skipped. Writes nothing.
    """
    settings = own.load() if settings is None else settings
    homes, _unresolved = folders.homes(settings)
    rows: list[dict] = []
    jobs_read: queue_read.Read | None = None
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
            if jobs_read is None:
                jobs_read = queue_read.read(log.stamp())
            said = next_step.read(summary.name, settings=settings, run_trial=False,
                                  jobs_read=jobs_read)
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
                if (group is None and item.step == steps.RENDER and item.brief is None
                        and item.stage is not None):
                    group = _render_ready(summary.name, item.stage, settings, jobs_read)
                if group is None:
                    continue
                row = {
                    "round": summary.name,
                    "stage": item.stage,
                    "step": item.step,
                    "role": item.role or group.get("by"),
                    "brief": _resolve_brief(item.brief, summary.log_dir),
                    "brief_sha256": item.brief_sha256,
                    "harness": item.harness,
                }
                if item.step == steps.FINISH and item.brief is None:
                    row.update(_land_row(round_state, summary.name, item.stage, settings,
                                         home.project))
                if item.step == steps.RENDER and item.brief is None:
                    command = _render_row(round_state, summary.name, item, settings)
                    if command is None:
                        continue
                    row.update(command)
                rows.append(row)
    return rows


def _render_ready(name: str, stage: str, settings, jobs_read) -> dict | None:
    """The render step's group of `stage` where it is ready with no waits though `next`
    does not list it yet, as the driver's row 7 reads it (`driving.render_groups`): the
    pictures run beside the steps before it."""
    from . import driving  # driving reads next, so it is loaded here

    found = showing.show(name, settings=settings, refresh=False)
    if found.unreadable is not None or found.state is None:
        return None
    seen = checking.seen_of(found.state, found.name, settings=settings, run_trial=False)
    for group in driving.render_groups(found, seen, jobs_read, settings=settings):
        if group["stage"] == stage and not group.get("waits"):
            return group
    return None


def _render_row(round_state: states.State, name: str, item, settings) -> dict | None:
    """A render queued with no brief: `moxi rounds render ROUND B<n>` and the build's
    `tip`, while the verb is to run there with no set serving the tip, and, where the
    driver marked it, while its newest act at that tip queued it; else None, and the
    row is not given, so the queue starts no run the driver did not start. The
    driver's mark is given only while the newest hand-in at that tip reads `state: done`
    and the build's repo still starts its pictures (`driving.starts_pictures`), and its
    command is bound to that tip (`--tip`); a person's mark runs the plain command."""
    from . import driving  # driving reads next, so it is loaded here

    build = builds.current(round_state, item.stage)
    if build is None:
        return None
    seen = checking.seen_of(round_state, name, settings=settings, run_trial=False)
    tip = getattr(seen.get(item.stage), "tip", None)
    if not tip or driving.pictures_due(round_state, build, seen) is not None:
        return None
    if item.actor != driving.ACTOR:
        return {"command": driving.render_command(name, item.stage), "tip": tip}
    if (driving.queued_line(round_state, item.stage, item.step, tip) != {"driver": True}
            or not driving.done_at_tip(round_state, item.stage, tip)
            or not driving.starts_pictures(settings, build.repo)):
        return None
    return {"command": driving.render_command(name, item.stage, tip), "tip": tip}


def _land_row(round_state: states.State, name: str, stage: str, settings,
              project: str) -> dict:
    """A finish queued with no brief: the project's `land_command` filled for the build,
    and the build's `tip` as its branch reads now (None where it can't be read)."""
    from . import driving  # driving reads next, so it is loaded here

    build = builds.current(round_state, stage)
    stored = None if build is None else checking.commission_of(
        round_state, build).get("worktree")
    worktree = places.expand_home(stored) if stored else None
    tip = None
    if build is not None:
        seen = checking.seen_of(round_state, name, settings=settings, run_trial=False)
        tip = getattr(seen.get(stage), "tip", None)
    return {"command": driving.filled_command(driving.land_command(settings, project),
                                              name=name, stage=stage, worktree=worktree),
            "tip": tip}


def work_of(step: str, found: showing.Shown, group: dict,
            build: builds.Build | None) -> str:
    """The queue `work` label for `step` from `next`'s reads: `build` for `build`,
    `draft` for `design`, `check` for `check` and a first pass of `verify-build` or
    `verify-design`, `recheck` for a re-check of either, `build` for the built-in `fix`
    (the fixer works in the build's worktree, and the launcher knows no work called
    `fix`), and the step's own name for every other step, a step of the user's own
    called `fix` included."""
    if step == steps.BUILD:
        return "build"
    if step == steps.DESIGN:
        return "draft"
    if step == steps.CHECK:
        return "check"
    if step == steps.FIX and not flows.is_user_step(
            flows.entry_of(found.state.steps, step) or {"step": step}):
        return "build"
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
CHECK_ON_LANE = "check-on-lane"
CHECK_IN_CLOUD = "check-in-cloud"
CHECK_DRIVEN = "check-driven"
CHECK_STEP_OWNED = "check-step-owned"
CHECK_WAITS_VERDICT = "check-waits-verdict"
DUE_REASONS = (BUILD_ENDED, CHECK_PASSED_AT_TIP, CHECK_FAILED_AT_TIP, CHECK_NOT_READY,
               CHECK_IN_LINE, CHECK_ON_LANE, CHECK_IN_CLOUD, CHECK_DRIVEN, CHECK_STEP_OWNED,
               CHECK_WAITS_VERDICT)
#: The reasons that say a whole check of the stage runs or waits somewhere now: once it
#: ends with no result, the check is due again.
ELSEWHERE_REASONS = (CHECK_IN_LINE, CHECK_ON_LANE, CHECK_IN_CLOUD, CHECK_DRIVEN)


def check_due(name: str, stage: str, *, settings=None) -> dict:
    """Whether the check of `stage` in the round `name` is due to be run now: `due`
    true, or false with the first of `DUE_REASONS` that applies:

    - `build-ended`: the stage has no open build (never commissioned, finished, or
      ended otherwise);
    - `check-passed-at-tip`: the run that decides at the build's tip
      (`checking.deciding`) passed, and its green still counts (`checking.met`);
    - `check-failed-at-tip`: that run failed, or only runs that were cut are there
      (`run` is it, or the newest of those). In a project that names its check places the
      check goes on after a cut, so this is given only once every place that fits is used
      up at the tip (`check_places.places_left`), and `run` is the newest cut;
    - `check-not-ready`: `next` reads the stage's check step as other than ready;
    - `check-in-line`: a ticket of the machine's check line, waiting or holding a
      place, names the round, the stage and the check;
    - `check-on-lane`: such a ticket was placed on a lane (its away record) and its
      waiter lives;
    - `check-in-cloud`: the stage's open cloud request (`cloud_check.open_request`) is at
      the tip, and less than the project's `cloud_check.wait_s` has passed since it was
      asked or since its newest send that was not refused: it is asked, being sent, or
      sent with no recorded end. Past that a session is no longer waited for, and the
      check that runs next records what became of it. Where rounds starts the project's
      sessions itself (`cloud_check.start`), a request asked and never sent is no reason:
      only a check that waits sends it;
    - `check-driven`: another check of the build holds its build's lock
      (`check_driver.build_lock`): it chooses the build's place, or runs or waits at one;
    - `check-step-owned`: the stage's check step has an active worker record, a name
      or `queued`;
    - `check-waits-verdict`: the project's check table sets `wait_for_verdict` and the
      stage's verification does not count at the tip: its `verify-build` step reads
      neither done nor skipped. A flow with no such step counts as verified.

    Returns `{"round", "stage", "due", "reason", "detail", "cwd", "lead", "tip",
    "run", "early"}`: `detail` a line saying why it isn't due (None when due), `cwd` the build's
    worktree, `lead` the round's lead's name and `tip` the branch's tip, each None where
    it can't be read; `run` is the run at the tip a reason names, as `{"n", "exit",
    "log"}` (the run's event number, its exit code, None for a run ended at its time
    limit, and its output file), else None. A cut that used up the last place for another
    cause has the exit code of the check that recorded it, 1. A green here by a command the
    project no longer declares is no reason. A pass by CI is one whatever it read, and for a build
    checked by CI any pass at the tip is. `early` is true with `check-waits-verdict`
    where the table's `precheck_before_verdict` names any part, and false on every
    other answer. Takes no lock and writes nothing.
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
            "tip": None, "run": None, "early": False}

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

    left = check_places.places_left(state, stage, name=found.name, settings=settings,
                                    tip=tip)
    if left is not None and left.is_used_up:
        said["run"] = _cut_said(left.newest)
        return not_due(CHECK_FAILED_AT_TIP, left.why)
    at_tip = ([] if tip is None else
              [one for one in checking.runs(state, stage, steps.CHECK)
               if one.get("commit") == tip])
    by_ci = checking.by_ci(settings, build.repo)
    if by_ci:
        run = next((one for one in reversed(at_tip) if one.get("exit_code") == 0), None)
    else:
        run = checking.decides(at_tip, tip=tip)
    if run is None and at_tip and (
            by_ci or check_places.order(settings, build.repo) is None):
        run = at_tip[-1]
    seen = None
    if run is not None and run.get("exit_code") == 0:
        its = None
        if not by_ci and run.get("by") != checking.BY_CI:
            seen = checking.seen_of(state, found.name, settings=settings)
            its = seen.get(stage)
        # A pass by CI stands, as does one whose build or command can't be read.
        if (its is None or its.problem is not None or its.check is None
                or checking.met(state, stage, its)):
            return {**not_due(CHECK_PASSED_AT_TIP,
                              f"the check of {stage} passed at its tip {tip[:12]}"),
                    "run": _run_said(run)}
    elif run is not None:
        said["run"] = _run_said(run)
        code = run.get("exit_code")
        how = "was ended at its time limit" if code is None else f"failed (exit {code})"
        return not_due(CHECK_FAILED_AT_TIP,
                       f"the check of {stage} at its tip {tip[:12]} {how}")

    if seen is None:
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
        return not_due(*in_line)
    in_cloud = _in_cloud(state, stage, tip=tip, settings=settings, repo=build.repo)
    if in_cloud is not None:
        return not_due(CHECK_IN_CLOUD, in_cloud)
    if _driven(found.name, stage):
        return not_due(CHECK_DRIVEN,
                       f"another check of {stage} holds its build's lock: it chooses the "
                       "build's place, or runs or waits at one")

    owner = next((one for one in step_workers.of_round(state)
                  if one.step == steps.CHECK and one.stage == stage), None)
    if owner is not None:
        whose = "queued for the pull" if owner.queued else f"held by {owner.worker}"
        return not_due(CHECK_STEP_OWNED, f"the check step of {stage} is {whose}")

    table = own.build_setting(settings, build.repo, "check")
    table = table if isinstance(table, Mapping) else {}
    verified = next((one for one in every
                     if one.step == steps.VERIFY_BUILD and one.stage == stage), None)
    if (table.get("wait_for_verdict") is True and verified is not None
            and not verified.settled):
        which = "its tip" if tip is None else f"its tip {tip[:12]}"
        return {**not_due(CHECK_WAITS_VERDICT,
                          f"the check of {stage} waits for a publishable verdict at "
                          f"{which}"),
                "early": bool(table.get("precheck_before_verdict"))}
    return {**said, "due": True}


def _run_said(run: dict) -> dict:
    """A `check.ran` as `check_due` names it: its event number, exit code and output."""
    return {"n": run["n"], "exit": run.get("exit_code"), "log": _log_of(run)}


def _cut_said(cut: dict) -> dict:
    """A `check.unfinished` as `check_due` names it: with no exit code where the time limit
    ended it, else that of the check command it ended."""
    ended_by_time = cloud_check.cut_cause(cut) == cloud_check.TIME
    return {"n": cut["n"], "exit": None if ended_by_time else exits.ERROR,
            "log": _log_of(cut)}


def _log_of(run: dict) -> str | None:
    """The output file a `check.ran` names, as a path string; None when it names none."""
    output = run.get("output")
    return str(places.expand_home(output)) if isinstance(output, str) and output else None


def _in_line(name: str, stage: str, settings) -> tuple[str, str] | None:
    """The reason and a line saying a check of `stage` in the round `name` waits in the
    machine's check line or holds a place of its lock now (`check-in-line`), or was
    placed on a lane from it (`check-on-lane`); None when none does. A ticket or holder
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
            return CHECK_IN_LINE, (f"a check of {stage} holds place {k} of the machine's "
                                   "check lock")
    for ticket in check_line.away_tickets(path):
        if not ticket.dead and ours(ticket.fields):
            lane = ticket.fields.get("accepted_lane")
            where = f"the lane {lane}" if isinstance(lane, str) and lane else "a lane"
            return CHECK_ON_LANE, f"a check of {stage} was placed on {where}"
    for ticket in check_line.records(path):
        if not ticket.dead and ours(ticket.fields):
            return CHECK_IN_LINE, f"a check of {stage} waits in the machine's check line"
    return None


def _in_cloud(state, stage: str, *, tip: str | None, settings, repo: str) -> str | None:
    """A line saying the stage's open cloud request at `tip` is asked, being sent or sent
    with no recorded end, less than the project's `cloud_check.wait_s` ago; None when
    there is none. A request asked and not sent counts only where someone else runs the
    project's sessions (`cloud_send.starts` false)."""
    request = cloud_check.open_request(state, stage)
    if tip is None or request is None or request.get("commit") != tip:
        return None
    wait_s = float(own.cloud_check(settings, repo)["wait_s"])
    made = [(sending, sent) for sending, sent in cloud_send.sends(state, stage, request)
            if sent is None or sent.get("outcome") != cloud_send.REFUSED]
    if not made and cloud_send.starts(settings, repo):
        # Rounds starts this project's sessions: a request no send went out for is sent
        # only by a check that waits for it, which the line or the build's lock shows.
        return None
    since = made[-1][0] if made else request
    at_s = check_line.seconds(since.get("at"))
    if at_s is None or time.time() - at_s >= wait_s:
        return None
    how = ("being sent" if made and made[-1][1] is None
           else "sent, with no recorded end" if made else "asked")
    return (f"a check of {stage} at its tip {tip[:12]} is {how} in a cloud session "
            f"({check_line.age(since.get('at'))} ago, waited for up to {wait_s:g} s)")


def _driven(name: str, stage: str) -> bool:
    """Whether a check of `stage` in the round `name` holds its build's lock now. A
    missing lock file reads as free, and nothing is created."""
    project, slug = folders.split(name)
    return files.lock_held(check_driver.build_lock(project, slug, stage))


#: A stage's state as `stage_build` reads it. An open build reads as `builds.read` gives
#: it (`building`, `empty`, `gone`, `merged` or `unclear`); an ended one as `finished` or
#: `dropped`. The rest have no open build to read: `round closed` (the round is no longer
#: open), `not commissioned` (the round declares the stage and never commissioned it),
#: `no such stage` (the round neither declares nor ever commissioned it), and
#: `unreadable` (git or the projects list could not read the build).
ROUND_CLOSED = "round closed"
NOT_COMMISSIONED = "not commissioned"
NO_SUCH_STAGE = "no such stage"
UNREADABLE = "unreadable"
STAGE_STATES = (builds.BUILDING, builds.EMPTY, builds.GONE, builds.MERGED, builds.UNCLEAR,
                builds.FINISHED, builds.DROPPED, ROUND_CLOSED, NOT_COMMISSIONED,
                NO_SUCH_STAGE, UNREADABLE)
#: How long `git remote get-url origin` may take, in seconds.
ORIGIN_TIMEOUT_S = 5.0
#: The exit code of `git remote get-url` for a remote the repo doesn't have.
_NO_SUCH_REMOTE = 2


def _open_dirs(state, build) -> tuple[str | None, str | None]:
    """An open build's `worktree` and `scratch` folders with `~` expanded, each None
    when its commission records none."""
    try:
        commissioned = checking.commission_of(state, build)
    except StopIteration:
        return None, None

    def expanded(key: str) -> str | None:
        value = commissioned.get(key)
        return str(places.expand_home(value)) if isinstance(value, str) and value else None

    return expanded("worktree"), expanded("scratch")


def stage_build(name: str, stage: str, *, settings=None) -> dict:
    """One stage's build, read for that stage alone: `{"round", "stage", "state", "why",
    "repo", "branch", "origin", "origin_why", "lead", "worktree", "scratch"}`.

    `state` is one of `STAGE_STATES` and `why` says what gave it in a line. `repo` is the
    project key the stage builds in (its build's, else the round's declaration of it,
    else None) and `branch` its branch. `origin` is the URL `git remote get-url origin`
    gives in that project's root, None with `origin_why` saying why when there is no
    repo, no root, no `origin` or git can't answer; nothing here resolves an SSH host
    alias or reads the network. `lead` is the round's lead's name, the round's own else
    its project's, or None. `worktree` and `scratch` are the open build's folders with
    `~` expanded, and None where the stage has no open build.

    An open build is read in its repo's git (`builds.read`) with the landings this
    round's log records; a build whose head is on its target may then read `unclear`
    where `moxi rounds builds` would read it against every round's landings. Takes no
    lock and writes nothing.

    Raises `BadArgument` or `BadName` for invalid arguments, and `UnknownProject`,
    `NoFolder`, `NoRound` or `Unreadable` for a round that can't be read.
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
    declared = next((one for one in state.stages if one.id == stage), None)
    build = builds.current(state, stage)
    repo = build.repo if build is not None else declared.repo if declared else None
    said = {"round": found.name, "stage": stage, "state": None, "why": None,
            "repo": repo,
            "branch": build.branch if build is not None
            else declared.branch if declared else None,
            "origin": None, "origin_why": None,
            "lead": None if lead_info is None else lead_info["name"],
            "worktree": None, "scratch": None}
    said["origin"], said["origin_why"] = _origin(repo)
    if build is None:
        if declared is None:
            return {**said, "state": NO_SUCH_STAGE,
                    "why": f"{found.name} declares no stage {stage}"}
        return {**said, "state": NOT_COMMISSIONED,
                "why": f"{stage} of {found.name} was never commissioned"}
    if build.ended is not None:
        return {**said, "state": build.ended,
                "why": f"{stage} of {found.name}'s last build is {build.ended}"}
    if state.status != states.OPEN:
        return {**said, "state": ROUND_CLOSED,
                "why": f"{found.name} is {state.status}, so {stage} has no open build"}
    said["worktree"], said["scratch"] = _open_dirs(state, build)
    try:
        _key, root = folders.root(build.repo)
        status = builds.read(build, Git(root), landings=builds.landings(state))
    except RoundsError as exc:
        return {**said, "state": UNREADABLE, "why": exc.reason}
    return {**said, "state": status.state, "why": status.why}


def _origin(repo: str | None) -> tuple[str | None, str | None]:
    """The `origin` URL of project `repo`'s root, or None and why."""
    if repo is None:
        return None, "the stage names no repo"
    try:
        _key, root = folders.root(repo)
    except RoundsError as exc:
        return None, exc.reason
    answer = Git(root).answer("remote", "get-url", "origin", timeout_s=ORIGIN_TIMEOUT_S)
    url = answer.shown.strip()
    if answer.code == _NO_SUCH_REMOTE or (answer.ok and not url):
        return None, f"{root} has no origin remote"
    if not answer.ok:
        return None, f"git could not read the origin of {root}: {answer.said}"
    return url, None


# -- a launch's result -------------------------------------------------------------------

#: The steps that record their own result in a verdict, besides the report steps of a
#: round's own flow (`checking.verdict_steps`).
RESULT_STEPS = (steps.VERIFIES, steps.VERIFY_BUILD, steps.RATIFY, steps.RETRO)


def _records_result(step: object, state: states.State | None) -> bool:
    """Whether `step` records its own result in a verdict, in the round whose state is
    `state` (None when it wasn't read: the fixed steps alone then count)."""
    if step in RESULT_STEPS:
        return True
    return state is not None and step in checking.verdict_steps(state)


def _seconds(at: object) -> float | None:
    """`at`, ISO 8601 text, as epoch seconds; None when it doesn't read as one."""
    from datetime import datetime, timezone

    if not isinstance(at, str):
        return None
    try:
        found = datetime.fromisoformat(at.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    if found.tzinfo is None:
        found = found.replace(tzinfo=timezone.utc)
    return found.timestamp()


def _in_reach(summary, since: float | None) -> bool:
    """Whether the round `summary` is read for a launch's result: open, or ended at or
    after `since` (any ended round when `since` is None or its time can't be read)."""
    if summary.status == states.OPEN:
        return True
    if since is None:
        return True
    ended = _seconds((summary.ended or {}).get("at"))
    return ended is None or ended >= since


def _claimed_steps(event: dict, state: states.State) -> tuple[str | None, list[str]]:
    """The stage and the steps a claim event is for that record their own result: a
    step claim's step; a build claim's stage, with each stage step of the flow its role
    does (a checker's build claim is for verify-build, never verify-design)."""
    if event.get("type") == "step.claimed":
        step = event.get("step")
        return None, ([step] if _records_result(step, state) else [])
    role = event.get("role")
    found = [step for step, entry in steps.order(state.steps)
             if flows.STEPS.get(step, flows.STAGE) == flows.STAGE
             and board.by_of(steps.Step(step, steps.NOT_BUILT, entry=entry)) == role
             and _records_result(step, state)]
    return event.get("stage"), found


def _result_of(verdict: dict) -> dict:
    return {"kind": verdict.get("kind"), "pass": verdict.get("pass"),
            "verdict": verdict.get("verdict"), "report": verdict.get("report"),
            "n": verdict.get("n"), "at": verdict.get("at")}


def _answers(name: str, events: list[dict], asked: set[str]) -> dict[str, dict]:
    """What the round `name`, whose log holds `events`, answers for the asked ids."""
    state: states.State | None = None
    found: dict[str, dict] = {}
    for position, event in enumerate(events):
        if event.get("type") not in ("step.claimed", "build.claimed"):
            continue
        launch = event.get("launch")
        if launch not in asked:
            continue
        if found.get(launch, {}).get("result") is not None:
            continue
        if state is None:
            state = states.fold(events)
        stage, wanted = _claimed_steps(event, state)
        if not wanted:
            continue
        result = None
        step = wanted[0]
        for later in events[position + 1:]:
            if later.get("type") != "verdict.recorded" or later.get("launch") != launch:
                continue
            made, made_stage = board.event_step(later)
            if made in wanted and (stage is None or made_stage == stage):
                step, result = made, _result_of(later)
                break
        if launch in found and result is None:
            continue
        found[launch] = {"round": name, "step": step, "stage": stage,
                         "claimed": {"n": event.get("n"), "at": event.get("at")},
                         "result": result}
    return found


def launch_results(launches, since=None, steps=None, *, settings=None) -> dict:
    """For each launcher request id in `launches`, whether the rounds step its launch
    claimed has its result recorded from inside that launch.

    It reads the log of every round open now, and of every round that ended at or after
    `since` (an ISO 8601 time; every ended round when None). A log whose bytes hold none
    of the asked ids is skipped before it is parsed. An id is answered when a claim
    (`step.claimed`, or `build.claimed` for a stage's step whose flow `by` is the claim's
    role) stamped with it is of a step that records its own result: verify-design,
    verify-build (any pass), ratify, retro, or a report step of the round's flow. Its
    answer is `{"round", "step", "stage", "claimed": {"n", "at"}, "result"}`, `result`
    being `{"kind", "pass", "verdict", "report", "n", "at"}` of the first verdict stamped
    with the id and recorded after the claim for that claim's step, or None when there
    is none.

    `steps` maps an asked id to the `round_step` mark (`{"round", "stage", "step"}`) its
    job was queued with: an id there that no claim names is answered with `claimed` None
    when the mark's step records its own result, and not at all otherwise. Its `result`
    is the first verdict of the mark's round for the mark's step and stage that is
    stamped with this very id, as a run that recorded its verdict without claiming the
    step leaves it; never one stamped with another id or with none. None when there is
    none.

    A round that can't be read is skipped. It takes no lock, writes nothing and starts
    no process.
    """
    asked = {str(one) for one in launches if isinstance(one, str) and one}
    marks = {key: value for key, value in (steps or {}).items()
             if isinstance(key, str) and isinstance(value, dict)}
    asked |= set(marks)
    if not asked:
        return {}
    settings = own.load() if settings is None else settings
    since_s = _seconds(since)
    needles = [one.encode("utf-8") for one in asked]
    homes, _unresolved = folders.homes(settings)
    found: dict[str, dict] = {}
    states_of: dict[str, states.State | None] = {}
    events_of: dict[str, list[dict]] = {}
    marked_rounds = {str(mark.get("round")) for mark in marks.values()}
    for home in homes:
        for summary in index.rounds(home.project, home.rounds_dir):
            if summary.unreadable is not None:
                continue
            wanted = summary.name in marked_rounds
            if not wanted and not _in_reach(summary, since_s):
                continue
            path = log.round_log(summary.log_dir)
            try:
                data = path.read_bytes()
            except OSError:
                continue
            holds = any(needle in data for needle in needles)
            if not holds and not wanted:
                continue
            try:
                events = log.parse_round(path, data)
            except (NoLog, Unreadable, OSError):
                continue
            if wanted:
                states_of[summary.name] = states.fold(events)
                events_of[summary.name] = events
            if holds:
                for launch, answer in _answers(summary.name, events, asked).items():
                    if found.get(launch, {}).get("result") is None:
                        found[launch] = answer
    for launch, mark in marks.items():
        if launch in found:
            continue
        name = str(mark.get("round"))
        if _records_result(mark.get("step"), states_of.get(name)):
            found[launch] = {"round": name, "step": mark.get("step"),
                             "stage": mark.get("stage"), "claimed": None,
                             "result": _unclaimed_result(events_of.get(name, []), launch,
                                                         mark)}
    return found


def _unclaimed_result(events: list[dict], launch: str, mark: Mapping) -> dict | None:
    """The result of the first verdict in `events` stamped with `launch` for the step and
    stage of `mark`; None when there is none. A step of the round has no stage, so the
    mark's stage doesn't count for it."""
    for event in events:
        if event.get("type") != "verdict.recorded" or event.get("launch") != launch:
            continue
        made, made_stage = board.event_step(event)
        if made == mark.get("step") and (made_stage is None
                                         or made_stage == mark.get("stage")):
            return _result_of(event)
    return None


__all__ = ["DUE_REASONS", "ELSEWHERE_REASONS", "NOT_COMMISSIONED", "NO_SUCH_STAGE", "RESULT_STEPS",
           "ROUND_CLOSED", "STAGE_STATES", "UNREADABLE", "check_due", "launch_results",
           "queue_work", "stage_build", "work_of", "step_launch"]
