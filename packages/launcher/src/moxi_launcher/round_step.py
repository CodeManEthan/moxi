"""A launch for a round's step: the facts rounds gives for it, laid under what is typed.

`run`, `preview` and `queue add` take `--round R --step S [--stage B<n>]`. The launcher
asks rounds (its read API, interface 2, `step_launch`) for the step's facts:

- the folder it runs in: the build's worktree for a stage's step, the round's folder for
  a round's own step. A typed place (`--cwd`, `--project`, `--scratch`, an inbox) is
  refused (`round-cwd`): the step decides where it runs;
- the model: a typed `--model` wins; else the model rounds' `models` table gives for the
  launch's harness at the step's tier (`model_for`), and a tier with none for that
  harness is refused (`no-tier-model`), naming the tier and the harness;
- for a queued job, its `work` and the round's lead, who is told of it unless
  `--notify` names another.

The launch row records `round_step = {round, stage, step, role}` in its values. The
launcher writes nothing to rounds: the brief's first command, `moxi rounds claim`, makes
the session the step's holder.

Refused: no rounds, or rounds without interface 2 (`needs-rounds`); a round, stage or
step rounds does not know, or a build not commissioned or already finished, in rounds'
own words, the first condition it names (`round-refused`); a worktree that is gone
(`no-worktree`).
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, NamedTuple

from moxi import exit as codes

from . import catalog, presets

#: The rounds read API interface that offers `step_launch` and `queue_work`.
ROUNDS_INTERFACE = 2
#: The rounds read API interface whose `stage_build` gives an open build's folders.
STAGE_BUILD_INTERFACE = 7
#: The rounds read API interface whose `make_step_scratch` gives a round's own step's
#: scratch folder, made where it is missing.
STEP_SCRATCH_INTERFACE = 8
#: The settings key and launch row value that marks a round step's job or launch.
ROUND_STEP = "round_step"
#: The settings key `queue add --counts-for` writes: the build a job no round step or
#: rounds brief line ties names for its runs' label.
COUNTS_FOR = "counts_for"
#: The part a run of a job named by `COUNTS_FOR` has in its build.
COUNTS_FOR_PART = "other"
#: The settings key holding a round step job's tier and its models, as last read.
ROUND_TIER = "round_tier"
NO_TIER_MODEL = "no-tier-model"
ROUND_CWD = "round-cwd"
#: The catalog rows that name a launch's place, each refused beside a round step.
PLACE_ROWS = presets.PLACE_ROWS

_BRIEF_FIXED_LINE = re.compile(
    r"Brief for round (?P<round>[^,]+), stage (?P<stage>[^,]+), "
    r"role (?P<role>[^;]+); lead (?P<lead>[^;]+); round folder (?P<round_dir>.+)\."
)


class StepRefused(catalog.Refused):
    """A launch for a round's step refused, with its own short code."""

    def __init__(self, code: str, problem: str, hint: str, *, row: str | None = None,
                 exit_code: int = codes.REFUSED) -> None:
        self.code = code
        self.exit_code = exit_code
        super().__init__(row, problem, hint)


@dataclass(frozen=True)
class BriefRound:
    """The round facts carried by a rounds-written brief's fixed line."""

    round: str  # noqa: A003 -- rounds' own field name
    stage: str
    role: str
    lead: str
    round_dir: str


def brief_round(brief: str) -> BriefRound | None:
    """Read the first rounds fixed line in `brief`, for queue job classification.

    The line must begin at the start of its own line and match the rounds brief format
    whole. A brief without the line answers None.
    """
    for line in brief.splitlines():
        matched = _BRIEF_FIXED_LINE.fullmatch(line)
        if matched is not None:
            return BriefRound(**matched.groupdict())
    return None


class RunLabel(NamedTuple):
    """The label a queue run gives usage at its start: its build's `group`, which reads
    `<round>:<stage>` (the round's name holds its project), and its `part` there."""

    group: str
    part: str


def run_label(job: Any) -> RunLabel | None:
    """The label of a queue run of `job`: from its round step on a stage, whose part is
    the step's role and step (`<role>/<step>`, the step alone where the step names no
    role); else from rounds' fixed brief line, whose part is the line's role; else from
    the build `queue add --counts-for` named (`COUNTS_FOR`), whose part is
    `COUNTS_FOR_PART`. None for a round's own step, which is no build's, and for a job
    with none of them."""
    mark = job.settings.get(ROUND_STEP)
    if isinstance(mark, Mapping):
        found_round, stage, step = mark.get("round"), mark.get("stage"), mark.get("step")
        if not (found_round and stage and step):
            return None
        role = mark.get("role")
        return RunLabel(f"{found_round}:{stage}", f"{role}/{step}" if role else str(step))
    fixed = brief_round(job.brief or "")
    if fixed is not None:
        return RunLabel(f"{fixed.round}:{fixed.stage}", fixed.role)
    named = job.settings.get(COUNTS_FOR)
    if isinstance(named, str) and named:
        return RunLabel(named, COUNTS_FOR_PART)
    return None


def is_build_job(job: Any) -> bool:
    """Whether `job` is a build job: an agent job whose brief's rounds line names the role
    build or fix, and that carries a `hand_in_root` of its own. The round folder the tick
    stamps by itself makes no job a build job."""
    if job.is_command or not catalog.is_set(job.settings.get(catalog.HAND_IN_ROOT)):
        return False
    found = brief_round(job.brief or "")
    return found is not None and found.role in ("build", "fix")


@dataclass(frozen=True)
class Step:
    """What rounds' `step_launch` gives for one step."""

    round: str  # noqa: A003 -- rounds' own field name
    stage: str | None
    step: str
    role: str | None
    cwd: str
    branch: str | None
    tier: str | None
    lead: str | None
    work: str
    models: Mapping[str, str] = field(default_factory=dict)
    default_model: str | None = None

    def mark(self) -> dict[str, Any]:
        """The `round_step` a launch row and a job's settings record."""
        return {"round": self.round, "stage": self.stage, "step": self.step,
                "role": self.role}

    def model_for(self, harness: str) -> str | None:
        """The tier's model for `harness`, or None when the tier names none for it."""
        return self.models.get(harness) or self.default_model

    def as_json(self) -> dict[str, Any]:
        return {"round": self.round, "stage": self.stage, "step": self.step,
                "role": self.role, "cwd": self.cwd, "branch": self.branch,
                "tier": self.tier, "lead": self.lead, "work": self.work,
                "models": dict(self.models), "default_model": self.default_model}


def from_json(found: Mapping[str, Any]) -> Step:
    """A `Step` from `step_launch`'s mapping, or from one `as_json` wrote."""
    return Step(round=str(found["round"]), stage=found.get("stage"),
                step=str(found["step"]), role=found.get("role"),
                cwd=str(found.get("cwd") or ""), branch=found.get("branch"),
                tier=found.get("tier"), lead=found.get("lead"),
                work=str(found.get("work") or found["step"]),
                models={str(k): str(v) for k, v in (found.get("models") or {}).items()},
                default_model=found.get("default_model"))


def rounds_api() -> Any | None:
    """rounds' read API at `ROUNDS_INTERFACE`, or None: rounds not installed, or loading
    without that interface."""
    from moxi import modules

    if not modules.available("rounds"):
        return None
    found = modules.load("rounds", interface=ROUNDS_INTERFACE)
    return found.api if found.ok else None


def stage_build_api() -> Any | None:
    """rounds' read API at `STAGE_BUILD_INTERFACE`, or None: rounds not installed, or
    an older rounds without that interface."""
    from moxi import modules

    if not modules.available("rounds"):
        return None
    found = modules.load("rounds", interface=STAGE_BUILD_INTERFACE)
    return found.api if found.ok else None


def step_scratch_api() -> Any | None:
    """rounds' read API at `STEP_SCRATCH_INTERFACE`, or None: rounds not installed, or
    an older rounds without that interface."""
    from moxi import modules

    if not modules.available("rounds"):
        return None
    found = modules.load("rounds", interface=STEP_SCRATCH_INTERFACE)
    return found.api if found.ok else None


def facts(round_name: str | None, step: str | None, stage: str | None = None, *,
          api: Any = ...) -> Step:
    """The facts of `step` of `round_name` (on `stage` for a stage's step), checked: its
    folder there. Raises `StepRefused`."""
    if not round_name or not step:
        raise StepRefused("needs-round-and-step", "a round step needs both --round and "
                          "--step", "give the round's name to --round and its step to "
                          "--step, and --stage for a stage's step", exit_code=codes.USAGE)
    found_api = rounds_api() if api is ... else api
    if found_api is None:
        raise StepRefused("needs-rounds", "a launch for a round's step needs rounds, "
                          f"with its read API interface {ROUNDS_INTERFACE}",
                          "install moxi-rounds, or a newer one")
    try:
        found = found_api.step_launch(round_name, step, stage)
    except Exception as exc:  # noqa: BLE001 -- rounds' refusal, in its own words
        reason, fix = _refusal_words(exc)
        raise StepRefused("round-refused", reason, fix or f"moxi rounds next {round_name}") \
            from None
    found_step = from_json(found)
    if not found_step.cwd or not Path(found_step.cwd).is_dir():
        where = f"{found_step.round} {found_step.stage}" if found_step.stage \
            else found_step.round
        raise StepRefused("no-worktree", f"the folder of {where}'s {step} step, "
                          f"{found_step.cwd or 'none'}, is gone",
                          f"moxi rounds next {found_step.round}")
    return found_step


def _refusal_words(exc: Exception) -> tuple[str, str | None]:
    """One line of rounds' refusal `exc` and its fix, if it names one: the first unmet
    condition's reason and command when it lists them (rounds' `Refused`, whose own text
    is a header and a pair of lines per condition), else its first line."""
    unmet = getattr(exc, "unmet", None)
    first = unmet[0] if isinstance(unmet, (list, tuple)) and unmet else exc
    reason = getattr(first, "reason", None) or str(exc)
    fix = getattr(first, "fix", None)
    line = next((one.strip() for one in str(reason).splitlines() if one.strip()), "")
    return line or type(exc).__name__, str(fix) if fix else None


def tier_of(found: Step) -> dict[str, Any]:
    """The `round_tier` a job keeps: the step's tier and its models."""
    return {"tier": found.tier, "models": dict(found.models),
            "default_model": found.default_model}


def job_model(settings: Mapping[str, Any], harness: str) -> str | None:
    """The tier's model for `harness` that a round step job's `settings` keep, or None:
    not a round step job, or its tier names none for `harness`."""
    kept = settings.get(ROUND_TIER)
    if not isinstance(kept, Mapping):
        return None
    models = kept.get("models") or {}
    return models.get(harness) or kept.get("default_model")


def place_typed(values: Mapping[str, object]) -> str | None:
    """The first place row `values` sets, or None."""
    return next((name for name in PLACE_ROWS if catalog.is_set(values.get(name))), None)


def refuse_place(row: str) -> StepRefused:
    return StepRefused(ROUND_CWD, f"a round step runs where its step is; --{row} names "
                       "another place", f"leave --{row} out", row=row,
                       exit_code=codes.USAGE)


def tier_model(found: Step, harness: str) -> str:
    """The tier's model for `harness`. Raises `no-tier-model` naming the tier and harness."""
    model = found.model_for(harness)
    if model is None:
        raise no_tier_model(found, harness)
    return model


def no_tier_model(found: Step, harness: str) -> StepRefused:
    return StepRefused(NO_TIER_MODEL, f"tier {found.tier or 'none'} of {found.round} has "
                       f"no model for {harness}", "add one for it to rounds' [models] "
                       "table, give --model, or name another harness", row="model")


__all__ = ["BriefRound", "COUNTS_FOR", "COUNTS_FOR_PART", "NO_TIER_MODEL", "PLACE_ROWS", "ROUNDS_INTERFACE", "ROUND_CWD",
           "ROUND_STEP", "ROUND_TIER", "RunLabel", "STAGE_BUILD_INTERFACE",
           "STEP_SCRATCH_INTERFACE", "Step", "StepRefused",
           "brief_round", "facts",
           "from_json", "is_build_job",
           "job_model", "no_tier_model", "place_typed", "refuse_place",
           "rounds_api", "run_label", "stage_build_api", "step_scratch_api", "tier_model",
           "tier_of"]
