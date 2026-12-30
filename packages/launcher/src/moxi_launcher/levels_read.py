"""Where each queued job stands by urgency level: read from rounds, once per round.

rounds' read API at interface 11 gives the levels `[levels]` configures (`levels()`) and,
for each `(round, stage)`, the level its open build is at (`build_levels()`). A job is
tied to a build by the round and stage of the `round_step` its settings hold; a
`round_step` with no stage ties to nothing. A tied job stands at its build's level and
rank: the plain level at rank 0 for a build with no level (or one marked urgent before
levels), and parked while the level its build was given runs `never`, read from what the
level declared then (`as_set`), never from the config. A job with no tie stands at the
level `queue add --level` gave it, at the plain level while that level is no longer
configured or now runs `never`, and at the plain level without one. A job stands
`alone` while its level runs `alone`: a tied job's as its build's level declared it then,
an untied job's as its own level is configured.

`Reader` reads `levels()` once, the first time a job needs it, and each round once with
every stage asked of it then, keeping each answer for its own life; a stage asked later
of a round already read is read on its own. Each job's answer is a `Placed`, its order
relative to the plain level (0 for plain, so a job nobody read anything for is at 0).
Without rounds, or with one that offers no levels, every job is at 0, rank 0. When
`levels()` can't be read, every tied job is unread and the rest stand as without rounds;
when a round can't be read, its jobs are unread. Each cause is kept in `Reader.unread`,
keyed by the round (or `levels`) and the error's class name.

Nothing here reads a level's name to decide anything: the order, `runs`, `asks` and
`plain` a level declares decide.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Any

from . import round_step

#: rounds' read API interface that offers `levels()` and `build_levels()`.
LEVELS_INTERFACE = 11
#: The settings keys of a job's own level and rank (`queue add --level`, `--rank`).
LEVEL = "level"
RANK = "rank"
#: The ranks a level takes, lowest and highest.
RANK_LOW, RANK_HIGH = -99, 99
#: What a level declares in `runs` for a level that never runs, and for one that runs
#: alone.
NEVER = "never"
ALONE = "alone"
#: The key of the cause for `levels()` itself.
LEVELS_CAUSE = "levels"


@dataclass(frozen=True)
class Placed:
    """Where one job stands: `level` the name the walk uses (None where none is read),
    `order` relative to the plain level, `rank` within it, whether its build's level
    runs `never` (`parked`), whether its level runs `alone` (`alone`) and whether it
    could be read (`read`). `build` is the `(round, stage)` a tied job is tied to; `own`
    says the level is the job's own, from its add; `note` says why a job's own level is
    not the one it stands at."""

    level: str | None = None
    order: float = 0
    rank: int = 0
    parked: bool = False
    read: bool = True
    is_plain: bool = True
    build: tuple[str, str] | None = None
    own: bool = False
    note: str | None = None
    alone: bool = False

    @property
    def walks(self) -> bool:
        """Whether the walk takes the job: read, and not parked."""
        return self.read and not self.parked

    @property
    def said(self) -> str | None:
        """The level as a row names it, `critical/2`; None for the plain level at rank 0,
        for a parked or unread job, and where no level is read."""
        if self.level is None or not self.walks or (self.is_plain and self.rank == 0):
            return None
        return self.level + (f"/{self.rank}" if self.rank else "")

    @property
    def reason(self) -> str | None:
        """Why the walk passes the job over: its build's parked level, or its level
        unread; None for a job the walk takes."""
        where = f"{self.build[0]} {self.build[1]}" if self.build else "its build"
        if not self.read:
            return f"level unread: {where}"
        if self.parked:
            return f"{where} is at level {self.level}"
        return None


#: Where a job stands that nothing read anything for.
PLAIN = Placed()


@dataclass(frozen=True)
class Unread:
    """One cause of jobs left unread: the round (None for `levels()`), the error's class
    name and its words."""

    key: str
    round_name: str | None
    kind: str
    words: str


def offers(api: Any) -> bool:
    """Whether `api` offers both of rounds' level calls."""
    return api is not None and callable(getattr(api, "levels", None)) \
        and callable(getattr(api, "build_levels", None))


def installed_api() -> Any | None:
    """rounds' read API as installed, when it offers `LEVELS_INTERFACE`; else None."""
    from moxi import modules

    api = round_step.rounds_api()
    if not offers(api):
        return None
    found = modules.load("rounds", interface=LEVELS_INTERFACE)
    return api if found.ok else None


def tie(job: Any) -> tuple[str, str] | None:
    """The `(round, stage)` of the build `job` is tied to, or None."""
    return tie_of(job.settings)


def tie_of(settings: Mapping[str, Any]) -> tuple[str, str] | None:
    """The `(round, stage)` of the build a job's `settings` tie it to, or None."""
    mark = settings.get(round_step.ROUND_STEP)
    if not isinstance(mark, Mapping):
        return None
    name, stage = mark.get("round"), mark.get("stage")
    if isinstance(name, str) and name and isinstance(stage, str) and stage:
        return name, stage
    return None


def own_level(settings: Mapping[str, Any]) -> tuple[str | None, int]:
    """A job's own level and rank as its settings keep them."""
    name = settings.get(LEVEL)
    rank = settings.get(RANK)
    return (name if isinstance(name, str) and name else None,
            rank if isinstance(rank, int) and not isinstance(rank, bool) else 0)


class Reader:
    """One read of the levels, for a tick's pass or one command. `api` is rounds' read
    API (None: none); left out, the installed one (`installed_api`), loaded when a job
    first needs it."""

    def __init__(self, api: Any = ...) -> None:
        self._api = api
        self._configured: list[dict[str, Any]] | None = None
        self._configured_error: Unread | None = None
        self._error: Exception | None = None
        self._stages: dict[tuple[str, str], Any] = {}
        self._failed: dict[str, Unread] = {}
        #: Each cause met, by its key.
        self.unread: dict[str, Unread] = {}

    @property
    def api(self) -> Any | None:
        """rounds' read API when it offers the levels, else None."""
        if self._api is ...:
            self._api = installed_api()
        return self._api if offers(self._api) else None

    @property
    def has_levels(self) -> bool:
        """Whether rounds offers levels at all."""
        return self.api is not None

    def configured(self) -> list[dict[str, Any]]:
        """The configured levels in order, read once. Raises what `levels()` raised, or
        `ValueError` for a list with no plain level."""
        if self.api is None:
            return []
        if self._configured is None and self._configured_error is None:
            try:
                found = [dict(one) for one in self.api.levels()]
                if not any(one.get("plain") for one in found):
                    raise ValueError("rounds configures no plain level")
                self._configured = found
            except Exception as exc:  # noqa: BLE001 -- unread: kept as its cause
                self._configured_error = _cause(LEVELS_CAUSE, None, exc)
                self._error = exc
        if self._error is not None:
            raise self._error
        return list(self._configured or [])

    def place(self, jobs: Iterable[Any]) -> dict[int, Placed]:
        """Each of `jobs` by its `seq`, where it stands. Reads each round not yet read
        once, with every stage of it the jobs ask."""
        found = list(jobs)
        ties = {job.seq: tie(job) for job in found}
        needs = any(ties.values()) or any(own_level(job.settings)[0] for job in found)
        if not needs or self.api is None:
            return {job.seq: PLAIN for job in found}
        levels = self._levels()
        if levels is not None:
            self._read_stages([one for one in ties.values() if one is not None])
        return {job.seq: self._one(job, ties[job.seq], levels) for job in found}

    def placed(self, job: Any) -> Placed:
        """Where one job stands."""
        return self.place([job])[job.seq]

    # -- reading -------------------------------------------------------------------------

    def _levels(self) -> list[dict[str, Any]] | None:
        try:
            return self.configured()
        except Exception:  # noqa: BLE001 -- unread: kept as its cause
            cause = self._configured_error
            if cause is not None:
                self.unread.setdefault(cause.key, cause)
            return None

    def _read_stages(self, wanted: list[tuple[str, str]]) -> None:
        by_round: dict[str, list[str]] = {}
        for name, stage in wanted:
            if name in self._failed or (name, stage) in self._stages:
                continue
            stages = by_round.setdefault(name, [])
            if stage not in stages:
                stages.append(stage)
        for name, stages in by_round.items():
            try:
                answers = list(self.api.build_levels([(name, stage) for stage in stages]))
                if len(answers) != len(stages):
                    raise ValueError(f"rounds gave {len(answers)} answers for "
                                     f"{len(stages)} stages")
            except Exception as exc:  # noqa: BLE001 -- the round's jobs stay unread
                self._failed[name] = _cause(name, name, exc)
                continue
            for stage, answer in zip(stages, answers):
                self._stages[(name, stage)] = answer

    def _one(self, job: Any, build: tuple[str, str] | None,
             levels: list[dict[str, Any]] | None) -> Placed:
        if build is None:
            return self._untied(job, levels)
        if levels is None:
            return Placed(read=False, build=build)
        failed = self._failed.get(build[0])
        if failed is not None:
            self.unread.setdefault(failed.key, failed)
            return Placed(read=False, build=build)
        middle = next(one for one in levels if one.get("plain"))
        answer = self._stages.get(build)
        if not isinstance(answer, Mapping):
            return Placed(level=str(middle["name"]), build=build)
        as_set = answer.get("as_set") or {}
        name = str(answer.get("level") or middle["name"])
        rank = answer.get("rank")
        order = answer.get("order")
        relative = (order - middle["order"]
                    if isinstance(order, (int, float)) and not isinstance(order, bool) else 0)
        return Placed(level=name, order=relative,
                      rank=rank if isinstance(rank, int) and not isinstance(rank, bool) else 0,
                      parked=isinstance(as_set, Mapping) and as_set.get("runs") == NEVER,
                      is_plain=name == middle["name"] and relative == 0, build=build,
                      alone=isinstance(as_set, Mapping) and as_set.get("runs") == ALONE)

    def _untied(self, job: Any, levels: list[dict[str, Any]] | None) -> Placed:
        name, rank = own_level(job.settings)
        if name is None or levels is None:
            return PLAIN
        middle = next(one for one in levels if one.get("plain"))
        level = next((one for one in levels if one.get("name") == name), None)
        if level is None or level.get("runs") == NEVER:
            why = ("is no longer configured" if level is None else "no longer takes jobs")
            return Placed(level=str(middle["name"]), own=True, note=f"{name} {why}")
        return Placed(level=name, order=level["order"] - middle["order"], rank=rank,
                      is_plain=bool(level.get("plain")), own=True,
                      alone=level.get("runs") == ALONE)


def _cause(key: str, name: str | None, exc: BaseException) -> Unread:
    kind = type(exc).__name__
    return Unread(key=f"{key}:{kind}", round_name=name, kind=kind,
                  words=str(exc) or kind)


def walks(levels: Mapping[int, Placed] | None, job: Any) -> bool:
    """Whether the walk takes `job` by `levels` (every job, without them)."""
    found = (levels or {}).get(job.seq)
    return found is None or found.walks


__all__ = ["ALONE", "LEVEL", "LEVELS_CAUSE", "LEVELS_INTERFACE", "NEVER", "PLAIN", "Placed",
           "RANK", "RANK_HIGH", "RANK_LOW", "Reader", "Unread", "installed_api", "offers",
           "own_level", "tie", "tie_of", "walks"]
