"""Interface 2 reads for launching round steps and pulling queued round work.

- `queue_work()` lists every step across every open round whose active worker record has
  `queued` set and that `moxi rounds next` reports as ready with no waits.
- `step_launch(name, step, stage=None)` gives what a launch for one step of a round
  needs: `cwd` (the build's worktree for a stage step, the round's folder for a round's
  own step), `branch` (None for a round's own step), `tier`, `models` (the `models`
  table's model per harness for that tier, plus `default_model` when the tier names one
  model for every harness), `role`, `lead` and `work`.

Nothing here writes: no log, no generated file, and not the index either.
"""

from __future__ import annotations

from pathlib import Path

from . import (brake, builds, checking, drift, flows, folders, index, leads, log,
               model_tiers, next_step, places, questions, report_block, showing,
               step_workers, steps)
from . import settings as own
from . import state as states
from .errors import BadArgument, NoLog, Refused, Unmet, Unreadable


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


__all__ = ["queue_work", "work_of", "step_launch"]
