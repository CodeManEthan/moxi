"""The run queue's rotation entries: which harnesses take queued work, and on what terms.

A rotation entry is a `[rotation.NAME]` table of the launcher's `presets.toml`, beside
the seats, the project presets and `[defaults]`:

    [rotation.codex]
    preset = "project.codex-queue"   # the preset each run on this entry starts from
    off_posture = true               # the preset's posture rows differ from [defaults]
    max_running = 1
    accepts = ["build", "check", "recheck", "draft", "bookkeeping", "trial", "command"]

    [rotation.codex.limit]           # the limit rule: its keys and shape are usage's
    plan = "codex"                    # optional: read another harness's plan
    marks = [{ window = "5h", percent = 90 }, { window = "7d", percent = 97 }]
    wrap_marks = [{ window = "5h", percent = 92 }]

The keys (`KEYS`): `harness` (default the entry's name), `usage_account` (an optional
usage account id of that harness), `in_rotation` (true), `preset`
(`seat.NAME` or `project.NAME`), `off_posture` (false), `max_running` (1 to 20, default
1), `accepts` (the work names it is given; every work when absent), `target` (`headless`
or `slot`, default `headless`), `wall_clock_s` (how long one run on the entry may last
from its harness's start before its waiter ends it, in seconds, 60 to 86400, default 14400;
every queued run has a bound, and a job's `--wall-clock-s` replaces it) and `limit` (the
limit rule, passed to usage unchanged; none means always room) and `fork_base` (a list of
fork-base tables, below; none means the entry builds no base). The entries' order is the
file's: a job naming no harness goes to the first that can take it. Moxi ships no entry.

A fork base is a Claude session that has done the reading every job of one kind of work
in one repository shares; a job of that work then forks it instead of starting fresh.
Each `[[rotation.NAME.fork_base]]` table (`FORK_BASE_KEYS`) names `work` (a work the
entry accepts), `repo` (a folder in the repository; the base runs there), `ref` (the ref
whose commit the base read, resolved in `repo`), `brief_file` (the base's own reading
brief), `inputs` (the files it reads), optional `model` (the model the base runs on) and
`builds_per_day` (how many bases the table may build in any 24 hours, 1 to 96, default
8). A table has no count of jobs and no age: a
table written for an older launcher may still set `min_jobs` or `max_age_s`
(`IGNORED_FORK_BASE_KEYS`), each warned as ignored (`fork-base-ignored`) whatever its
value, and neither is kept or used. Only an in-rotation Claude entry with the `headless`
target takes one. Tables for one repository and work may name different models; a model
value may appear only once, with a missing model counting as a value.
`moxi_launcher.forkbase` builds and serves the bases.

`check(presets)` checks every entry and `check_entry` one; each problem is a
`presets.Problem` whose `where` is `rotation.NAME`. An entry with an error gets no work;
a fork-base table whose files or ref can't be read now is a warning, and its jobs start
fresh naming why.
`save` and `remove` write one entry through the presets file's locked writer, keeping
every other byte; `moxi launcher presets set|remove rotation NAME` runs them.

"""

from __future__ import annotations

import dataclasses
import tomllib
import os
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from types import MappingProxyType

from moxi import files, git, harnesses as harness_table
from moxi.config import ConfigError

from . import accounts, catalog, presets, room
from .catalog import BadValue, Refused
from .children import KeySpec
from .presets import ERROR, WARNING, Problem

#: The work names Moxi ships; any other name is the person's own.
WORKS = ("build", "check", "recheck", "draft", "bookkeeping", "trial", "command")
#: Keys an older launcher's fork-base table took, accepted now and ignored with a warning.
IGNORED_FORK_BASE_KEYS = ("max_age_s", "min_jobs")
#: The warning code of an ignored fork-base key.
IGNORED = "fork-base-ignored"
#: The bounds and default of a fork-base table's `builds_per_day`.
BUILDS_PER_DAY = (1, 96)
BUILDS_PER_DAY_DEFAULT = 8
#: How long a fork-base table's `ref` may take to resolve, in seconds.
REF_WAIT_S = 10.0
#: The warning code of a fork-base table's `repo`, `brief_file` or input that can't be
#: read now.
UNREADABLE = "fork-base-unreadable"
#: The targets a queued run may take.
TARGETS = ("headless", "slot")
MAX_RUNNING = (1, 20)
#: The bounds of a queued run's wall clock, in seconds, and an entry's default.
WALL_CLOCK_S = (60, 86400)
WALL_CLOCK_DEFAULT_S = 14400
#: A fork-base table's keys.
FORK_BASE_KEYS: Mapping[str, KeySpec] = MappingProxyType({
    "work": KeySpec("string", "", doc="The work the base serves, one the entry accepts.",
                    examples=WORKS),
    "repo": KeySpec("path", "", doc="The absolute path of a folder in the repository; the "
                    "base runs there.", examples=("/home/you/src/project",)),
    "ref": KeySpec("string", "", doc="The ref whose commit the base read, resolved in "
                   "repo.", examples=("refs/heads/main",)),
    "brief_file": KeySpec("path", "", doc="The absolute path of the base's own reading "
                          "brief.", examples=("/home/you/briefs/base.md",)),
    "inputs": KeySpec("list", [], doc="The absolute paths of the files the base reads.",
                      items="file", examples=("/home/you/src/project/README.md",)),
    "model": KeySpec("string", "", doc="The model the base runs on, which the harness's "
                     "model row checks; the harness's own when unset."),
    "builds_per_day": KeySpec("int", BUILDS_PER_DAY_DEFAULT, low=BUILDS_PER_DAY[0],
                              high=BUILDS_PER_DAY[1], doc="How many bases the table may "
                              "build in any 24 hours."),
})
#: The keys of a limit rule the launcher writes; their meaning and checks are usage's.
LIMIT_KEYS: Mapping[str, KeySpec] = MappingProxyType({
    "marks": KeySpec("list", [], doc="Room marks, each a table of a window and a percent "
                     "or a pace; a job waits while a window is past one.", items="mark",
                     examples=('{ window = "5h", percent = 90 }',)),
    "min_usage_points_left": KeySpec("float", None, low=0, high=100, doc="The usage "
                                     "points of 100 a window must keep after the job; no "
                                     "floor when unset."),
    "plan": KeySpec("enum", "", doc="The harness whose plan readings the rule reads; the "
                    "entry's harness when unset; its values are those usage reads."),
    "when_unknown": KeySpec("enum", "wait", ("wait", "go"), doc="What a job does when a "
                            "mark's window can't be told."),
    "when_usage_points_unknown": KeySpec("enum", "wait", ("wait", "go"), doc="What a job "
                                         "does when the floor of usage points can't be "
                                         "told."),
    "wrap_marks": KeySpec("list", [], doc="Marks past which a running job is told to wrap "
                          "up.", items="mark",
                          examples=('{ window = "5h", percent = 92 }',)),
})


def plan_values(check_rule: Callable[[str, Mapping[str, object]], list[str]] | None = None
                ) -> tuple[tuple[str, ...] | None, str | None]:
    """The harnesses a limit rule's `plan` takes, and None, or None and why there is no
    list: usage's check (`room.rule_checker` when `check_rule` is None) asked once for
    each harness of the catalog with `{"plan": HARNESS}`. Never raises: usage missing,
    slow or failing gives no list."""
    if check_rule is None:
        check_rule = room.rule_checker()
    taken: list[str] = []
    for harness in catalog.HARNESSES:
        try:
            if not check_rule(harness, {"plan": harness}):
                taken.append(harness)
        except room.UsageMissing:
            return None, "needs usage, which is not installed"
        except Exception as exc:  # noqa: BLE001 -- the list is only shown, never needed
            return None, f"usage's check did not answer: {exc or type(exc).__name__}"
    return tuple(taken), None


#: A rotation entry's keys.
KEYS: Mapping[str, KeySpec] = MappingProxyType({
    "harness": KeySpec("enum", "", catalog.HARNESSES, doc="The harness the entry's runs "
                       "start; the entry's name when unset."),
    "usage_account": KeySpec("string", "", doc="A usage account id of that harness; none "
                             "when unset.", look_up="moxi usage accounts"),
    "in_rotation": KeySpec("bool", default=True, doc="Whether the entry takes queued work."),
    "preset": KeySpec("string", "", doc="The preset each run on the entry starts from, "
                      "seat.NAME or project.NAME.", examples=("seat.NAME", "project.NAME"),
                      look_up="moxi launcher presets list"),
    "off_posture": KeySpec("bool", default=False, doc="Says that the preset's posture rows differ "
                           "from [defaults]."),
    "max_running": KeySpec("int", 1, low=MAX_RUNNING[0], high=MAX_RUNNING[1],
                           doc="How many of the entry's runs may run at once."),
    "accepts": KeySpec("list", None, doc="The work names the entry is given; every work "
                       "when unset.", items="work", examples=WORKS),
    "target": KeySpec("enum", "headless", TARGETS, doc="Where a queued run starts."),
    "wall_clock_s": KeySpec("int", WALL_CLOCK_DEFAULT_S, low=WALL_CLOCK_S[0],
                            high=WALL_CLOCK_S[1], doc="Seconds one run may last from its "
                            "harness's start before its waiter ends it; a job's "
                            "--wall-clock-s replaces it."),
    "limit": KeySpec("table", None, doc="The limit rule, passed to usage unchanged; none "
                     "means always room.", keys=LIMIT_KEYS),
    "fork_base": KeySpec("table", None, doc="Fork-base tables, each a "
                         "[[rotation.NAME.fork_base]]; none builds no base.",
                         items="fork-base table", keys=FORK_BASE_KEYS),
})
@dataclass(frozen=True)
class ForkBase:
    """One fork-base table of an entry, each key's default filled in. Values are taken as
    they are; `check_entry` says what is wrong with them."""

    work: str
    repo: str
    ref: str
    brief_file: str
    inputs: tuple[str, ...]
    model: str | None = None
    builds_per_day: int = BUILDS_PER_DAY_DEFAULT

    def as_json(self) -> dict:
        return {"work": self.work, "repo": self.repo, "ref": self.ref,
                "brief_file": self.brief_file, "inputs": list(self.inputs),
                "model": self.model,
                "builds_per_day": self.builds_per_day}


def _whole(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def fork_base(values: Mapping[str, object]) -> ForkBase:
    """A fork-base table as a `ForkBase`, each key's default filled in."""
    get = values.get
    inputs = get("inputs")
    return ForkBase(
        work=str(get("work") or ""), repo=str(get("repo") or ""), ref=str(get("ref") or ""),
        brief_file=str(get("brief_file") or ""),
        inputs=tuple(str(p) for p in inputs) if isinstance(inputs, list) else (),
        model=get("model") if isinstance(get("model"), str) and get("model") else None,
        builds_per_day=get("builds_per_day") if _whole(get("builds_per_day"))
        else BUILDS_PER_DAY_DEFAULT)


@dataclass(frozen=True)
class Entry:
    """One rotation entry as the file writes it, with each key's default filled in."""

    name: str
    harness: str
    usage_account: str | None
    in_rotation: bool
    preset: str | None
    off_posture: bool
    max_running: int
    accepts: tuple[str, ...] | None
    target: str
    limit: Mapping[str, object] | None
    values: Mapping[str, object]
    wall_clock_s: int = WALL_CLOCK_DEFAULT_S
    fork_bases: tuple[ForkBase, ...] = ()

    @property
    def where(self) -> str:
        return f"rotation.{self.name}"

    @property
    def has_rule(self) -> bool:
        """Whether the limit is a rule: it has marks, wrap marks or a usage-point floor.
        No rule is room."""
        from . import room

        return room.has_rule(self.limit)

    def takes(self, work: str) -> bool:
        return self.accepts is None or work in self.accepts

    def fork_bases_for(self, work: str) -> tuple[ForkBase, ...]:
        """The entry's fork-base tables for `work`, in file order."""
        return tuple(b for b in self.fork_bases if b.work == work)

    def as_json(self) -> dict:
        return {"name": self.name, "harness": self.harness,
                "usage_account": self.usage_account, "in_rotation": self.in_rotation,
                "preset": self.preset, "off_posture": self.off_posture,
                "max_running": self.max_running,
                "accepts": list(self.accepts) if self.accepts is not None else None,
                "target": self.target, "wall_clock_s": self.wall_clock_s,
                "limit": dict(self.limit) if self.limit is not None else None,
                "fork_base": [b.as_json() for b in self.fork_bases]}


def entry(name: str, values: Mapping[str, object]) -> Entry:
    """An entry from its table, each key's default filled in. Values are taken as they
    are; `check_entry` says what is wrong with them."""
    get = values.get
    accepts = get("accepts")
    limit = get("limit")
    bases = get("fork_base")
    return Entry(name=name, harness=str(get("harness") or name),
                 usage_account=(get("usage_account")
                                if isinstance(get("usage_account"), str) else None),
                 in_rotation=get("in_rotation", True) is not False,
                 preset=get("preset") if isinstance(get("preset"), str) else None,
                 off_posture=get("off_posture") is True,
                 max_running=get("max_running") if isinstance(get("max_running"), int)
                 and not isinstance(get("max_running"), bool) else 1,
                 accepts=tuple(accepts) if isinstance(accepts, list) else None,
                 target=get("target") if get("target") in TARGETS else "headless",
                 limit=MappingProxyType(dict(limit)) if isinstance(limit, Mapping) else None,
                 values=values,
                 wall_clock_s=get("wall_clock_s") if wall_clock_ok(get("wall_clock_s"))
                 else WALL_CLOCK_DEFAULT_S,
                 fork_bases=tuple(fork_base(b) for b in bases if isinstance(b, Mapping))
                 if isinstance(bases, list) else ())


def wall_clock_ok(value: object) -> bool:
    """Whether `value` is a wall-clock bound: a whole number of seconds in range."""
    low, high = WALL_CLOCK_S
    return isinstance(value, int) and not isinstance(value, bool) and low <= value <= high


def entries(found: presets.Presets) -> list[Entry]:
    """Every entry, in the file's order."""
    return [entry(name, values) for name, values in found.rotation.items()]


# -- checking ---------------------------------------------------------------------------


Checker = Callable[[str, Mapping[str, object]], list[str]]
AccountChecker = Callable[[str, str | None], list[str]]


def check(found: presets.Presets | None = None, *, env: Mapping[str, str] | None = None,
          check_rule: Checker | None = None,
          check_account: AccountChecker | None = None,
          available: Callable[[str], bool] | None = None) -> list[Problem]:
    """Every entry's problems, in file order. `check_rule` is usage's check of a limit
    rule, `check_rule(harness, rule) -> list[str]`; None leaves the rule unchecked."""
    found = found if found is not None else presets.read(env=env)
    out: list[Problem] = []
    for item in entries(found):
        out += check_entry(item, found, check_rule=check_rule,
                           check_account=check_account, available=available, env=env)
    return out


def check_entry(item: Entry, found: presets.Presets, *,
                check_rule: Checker | None = None,
                check_account: AccountChecker | None = None,
                available: Callable[[str], bool] | None = None,
                env: Mapping[str, str] | None = None) -> list[Problem]:
    """One entry's problems: an unknown key, a harness the catalog lacks
    (`unknown-harness`), a preset that is missing or of another harness, a preset whose
    posture rows differ from `[defaults]` without
    `off_posture`, but for a row the prompts-off grant covers (`ungranted_rows`;
    `off-posture-preset`), one whose settings can't be read, which no launch
    of it takes (`settings-unread`), a value of the wrong type or out of range, and
    what `check_rule` says of the limit rule. A `check_rule` that raises `LookupError`
    (usage missing) gives the warning `usage-missing`, any other raise `usage-error`.
    `wrap_marks` whose steer can't reach the entry's runs (`steer_unreachable`) give the
    warning `wrap-unreachable`; a preset run limit the entry's bound would cut short, the
    warning `wall-clock-under-run-limit`; a preset run limit nothing would enforce at
    the entry's harness and target, the error `run-limit-unreachable`
    (`run_limit_unreachable`). Each fork-base table is checked by
    `fork_base_problems`. `available` says which modules are here."""
    where, values = item.where, item.values
    out: list[Problem] = []

    def bad(key: str | None, problem: str, hint: str, code: str = "bad-value",
            level: str = ERROR) -> None:
        out.append(Problem(where, key, problem, hint, code, level))

    for key in values:
        if key not in KEYS:
            bad(key, f"{key} is not a rotation entry's key",
                f"the keys are {', '.join(KEYS)}", "unknown-key")
    harness = values.get("harness", item.name)
    if not isinstance(harness, str) or harness not in catalog.HARNESSES:
        bad("harness" if "harness" in values else None,
            f"no harness the catalog has is named {harness!r}",
            f"name one of {', '.join(catalog.HARNESSES)} with harness = ...",
            "unknown-harness")
        harness = None
    if "usage_account" in values and (
            not isinstance(values["usage_account"], str)
            or not values["usage_account"].strip()):
        bad("usage_account", f"usage_account is {values['usage_account']!r}, not an "
            "account id", "write a non-empty usage account id")
    elif harness is not None and accounts.configured(harness, env):
        ids = [account.id for account in accounts.configured(harness, env)]
        if item.usage_account is not None and item.usage_account not in ids:
            bad("usage_account", f"usage_account names {item.usage_account!r}, not a "
                f"listed {harness} account", f"use one of {', '.join(ids)}",
                "usage-account")
    elif harness is not None and check_account is not None:
        try:
            account_problems = check_account(harness, item.usage_account)
        except LookupError as exc:
            bad("usage_account", f"the usage account can't be read: {exc}",
                "install moxi-usage or remove usage_account", "usage-missing")
            account_problems = []
        except Exception as exc:  # noqa: BLE001 -- usage's failure, said
            bad("usage_account", f"usage could not check the account: {exc}",
                "correct usage's account configuration", "usage-account")
            account_problems = []
        for problem in account_problems:
            bad("usage_account", problem, "correct the entry's usage_account",
                "usage-account")
    for key in ("in_rotation", "off_posture"):
        if key in values and not isinstance(values[key], bool):
            bad(key, f"{key} is {values[key]!r}, not true or false", f"write {key} = true")
    if "max_running" in values:
        value = values["max_running"]
        low, high = MAX_RUNNING
        if not isinstance(value, int) or isinstance(value, bool) or not low <= value <= high:
            bad("max_running", f"max_running is {value!r}, not a whole number from {low} "
                f"to {high}", f"write max_running = {low}")
    if "wall_clock_s" in values and not wall_clock_ok(values["wall_clock_s"]):
        low, high = WALL_CLOCK_S
        bad("wall_clock_s", f"wall_clock_s is {values['wall_clock_s']!r}, not a whole "
            f"number of seconds from {low} to {high}",
            f"write wall_clock_s = {WALL_CLOCK_DEFAULT_S}")
    if "accepts" in values:
        value = values["accepts"]
        if (not isinstance(value, list) or not value
                or not all(isinstance(w, str) and w.strip() for w in value)):
            bad("accepts", f"accepts is {value!r}, not a list of work names",
                f"write accepts = [\"{WORKS[1]}\", \"{WORKS[2]}\"]; the names Moxi ships "
                f"are {', '.join(WORKS)}")
    if "target" in values and values["target"] not in TARGETS:
        bad("target", f"target is {values['target']!r}",
            f"a queued run's target is {' or '.join(TARGETS)}")
    if "preset" in values:
        out += _preset_problems(item, found, harness, env=env)
        if harness is not None and item.usage_account and accounts.configured(harness, env):
            kind, _, name = str(item.preset).partition(".")
            held = found.table(kind).get(name) if kind in presets.KINDS else None
            if held is not None:
                pinned = accounts.pin_id({**found.defaults, **held.values}, harness, env)
                if pinned is not None and pinned != item.usage_account:
                    bad("usage_account", f"usage_account names {item.usage_account}, but "
                        f"preset {item.preset} pins {pinned}",
                        "make the rotation entry and its preset name the same account, "
                        "or keep one of the pins", "account-conflict")
    limit_s = run_limit_of(item, found)
    if limit_s is not None and item.wall_clock_s <= limit_s:
        bad("wall_clock_s", f"wall_clock_s {item.wall_clock_s} would end each run before "
            f"the run limit its preset sets, run_limit_s {limit_s}",
            "write a wall_clock_s above the run limit; until then a job that sets no "
            "--wall-clock-s, --run-limit-s or --preset of its own is passed over on it",
            "wall-clock-under-run-limit", WARNING)
    if harness is not None:
        why = run_limit_unreachable(item, found, harness)
        if why:
            bad("preset", why, "leave run_limit_s and run_limit_calls out of the preset "
                "this entry runs from, or give the entry a harness and target where turns "
                "judges its calls", "run-limit-unreachable")
    if harness is not None and isinstance(values.get("limit"), Mapping) \
            and values["limit"].get("wrap_marks"):
        why = steer_unreachable(harness, item.target, available=available)
        if why:
            bad("limit.wrap_marks", f"limit.wrap_marks can't reach this entry's runs: {why}",
                "its runs get no wrap-up steer, and run until they end or reach "
                "wall_clock_s", "wrap-unreachable", WARNING)
    if "limit" in values:
        limit = values["limit"]
        if not isinstance(limit, Mapping):
            bad("limit", f"limit is {limit!r}, not a table",
                f"write it as [rotation.{item.name}.limit] with plan, marks, "
                "wrap_marks, when_unknown, min_usage_points_left and "
                "when_usage_points_unknown")
        else:
            for key in limit:
                if key not in LIMIT_KEYS:
                    bad(f"limit.{key}", f"limit.{key} is not a limit rule's key",
                        f"a rule's keys are {', '.join(LIMIT_KEYS)}", "unknown-key")
            plan = limit.get("plan")
            if isinstance(plan, str) and harness is not None and plan != harness:
                shown = harness_table.display_name(harness)
                bad("limit.plan",
                    f"limit.plan reads {plan}'s plan for {shown}; this is correct only "
                    f"when {shown} spends the same account's plan, and Moxi cannot "
                    f"inspect {shown}'s sign-in",
                    f"sign {shown} in to the account whose {plan} plan this rule reads; "
                    "another account, an API key or another provider spends a different "
                    "limit", "plan-account-unchecked", WARNING)
            if check_rule is not None and harness is not None and item.has_rule:
                try:
                    found_problems = check_rule(harness, dict(limit))
                except LookupError as exc:
                    bad("limit", f"the limit rule can't be read: {exc}",
                        "install moxi-usage; until then the entry has no room",
                        "usage-missing", WARNING)
                    found_problems = []
                except Exception as exc:  # noqa: BLE001 -- usage's failure, said
                    bad("limit", f"usage could not check the limit rule: {exc}",
                        "until it can, the entry has no room", "usage-error", WARNING)
                    found_problems = []
                for problem in found_problems:
                    bad("limit", problem, "correct the rule; usage reads each harness's "
                        "windows", "bad-rule")
    if "fork_base" in values:
        out += fork_base_problems(item, harness)
    return out


def steer_unreachable(harness: str, target: str, *,
                      available: Callable[[str], bool] | None = None) -> str | None:
    """Why a wrap-up steer can't reach a queued run of `harness` on `target` here, or None
    when turns can reach it: turns reaches no session of a harness whose traits say so
    (`catalog.traits`, `turns` of `none`); without turns nothing is reached; and a
    headless Codex run is reached only under turns' Codex host, which needs turns' codex
    extra and no reason from turns that it can't start on this system
    (`presets.codex_host_refusal`); beside a turns too old to give such a reason, a
    headless run also needs Unix sockets in Python (`presets.headless_without_sockets`),
    which `presets.mode_of` and the composer ask too."""
    if catalog.traits(harness).turns == "none":
        return f"turns reaches no {harness} session"
    if not presets._avail(available)("turns"):
        return "turns is not installed"
    reason = presets.codex_host_refusal() if harness == "codex" else None
    if reason is not None:
        return (f"turns' Codex host can't start here ({reason}), so a "
                + ("headless Codex run is codex exec" if target == "headless"
                   else "Codex run is not under turns"))
    if harness == "codex" and not presets._host_installed():
        return ("turns' Codex host can't start here (turns lacks its codex extra), so a "
                + ("headless Codex run is codex exec" if target == "headless"
                   else "Codex run is not under turns"))
    if harness == "codex" and target == "headless" and presets.headless_without_sockets():
        return ("turns' Codex host can't run a headless launch here (this system has no "
                "Unix sockets for it), so a headless Codex run is codex exec")
    return None


def fork_base_problems(item: Entry, harness: str | None) -> list[Problem]:
    """The problems of `item`'s fork-base tables. Errors, which refuse the entry: not a
    list of tables, an unknown key, an entry that is not an in-rotation Claude entry with
    the headless target (`fork-base-entry`), a work the entry does not accept, a `repo`,
    `brief_file` or input that is not an absolute path, a `ref` that is no ref's name, a
    number out of range, a model the harness refuses, and a second table for one
    repository, work and model (`fork-base-twice`). Warnings, which leave the entry its
    work and send the table's
    jobs fresh naming why: a `repo`, `brief_file` or input that is not a readable folder
    or file now (`fork-base-unreadable`), and a `ref` that does not resolve in `repo` now
    (`fork-base-ref`). A warning that changes nothing: `min_jobs` or `max_age_s` is
    ignored (`fork-base-ignored`)."""
    where, value = item.where, item.values.get("fork_base")
    out: list[Problem] = []
    if not isinstance(value, list) or not all(isinstance(b, Mapping) for b in value):
        return [Problem(where, "fork_base", f"fork_base is {value!r}, not a list of tables",
                        f"write each as [[rotation.{item.name}.fork_base]]")]
    if harness != "claude" or not item.in_rotation or item.target != "headless":
        out.append(Problem(where, "fork_base", "only an in-rotation Claude entry with the "
                           "headless target takes a fork base",
                           "move the table to such an entry, or remove it",
                           "fork-base-entry"))
    seen: dict[tuple[str, str, str | None], int] = {}
    for n, table in enumerate(value):
        def bad(key: str, problem: str, hint: str, code: str = "bad-value",
                n: int = n, level: str = ERROR) -> None:
            out.append(Problem(where, f"fork_base[{n}].{key}", problem, hint, code,
                               level))

        def gone(key: str, problem: str, hint: str, code: str = UNREADABLE) -> None:
            bad(key, problem + "; the table's jobs start fresh until it is",
                hint, code, level=WARNING)

        for key in table:
            if key in IGNORED_FORK_BASE_KEYS:
                bad(key, f"{key} is ignored: a fork base has no count of jobs and no age, "
                    "and only a warm cache reading lets a base be forked",
                    f"remove {key}", IGNORED, level=WARNING)
            elif key not in FORK_BASE_KEYS:
                bad(key, f"{key} is not a fork-base table's key",
                    f"the keys are {', '.join(FORK_BASE_KEYS)}", "unknown-key")
        work = table.get("work")
        if not isinstance(work, str) or not work.strip():
            bad("work", f"work is {work!r}", "name the work the base serves")
        elif not item.takes(work):
            bad("work", f"the entry does not accept the work {work!r}",
                "add it to the entry's accepts", "fork-base-work")
        repo = table.get("repo")
        repo_ok = False
        if not _absolute(repo):
            bad("repo", f"repo is {repo!r}, not a folder's absolute path",
                "name a worktree of the repository the base reads")
        elif not (os.path.isdir(repo) and os.access(repo, os.R_OK)):
            gone("repo", f"repo {repo} is not a readable folder",
                 "name a worktree of the repository the base reads")
        else:
            repo_ok = True
        brief_file = table.get("brief_file")
        if not _absolute(brief_file):
            bad("brief_file", f"brief_file is {brief_file!r}, not a file's absolute path",
                "name the base's own brief")
        elif not _readable_file(brief_file):
            gone("brief_file", f"brief_file {brief_file} is not a readable file",
                 "name the base's own brief")
        inputs = table.get("inputs", [])
        if not isinstance(inputs, list):
            bad("inputs", f"inputs is {inputs!r}, not a list of files",
                "write inputs = [\"/absolute/file\"]")
        else:
            for path in inputs:
                if not _absolute(path):
                    bad("inputs", f"input {path!r} is not a file's absolute path",
                        "name each file the base reads by its absolute path")
                elif not _readable_file(path):
                    gone("inputs", f"input {path} is not a readable file",
                         "name each file the base reads by its absolute path")
        ref = table.get("ref")
        if not isinstance(ref, str) or not ref.strip() or ref.startswith("-"):
            bad("ref", f"ref is {ref!r}", "name a ref such as refs/heads/main")
        elif repo_ok and ref_commit(str(repo), ref) is None:
            gone("ref", f"ref {ref} does not name a commit in {repo}",
                 "name a ref the repository has", "fork-base-ref")
        low, high = BUILDS_PER_DAY
        if "builds_per_day" in table and (not _whole(table["builds_per_day"])
                                          or not low <= table["builds_per_day"] <= high):
            bad("builds_per_day", f"builds_per_day is {table['builds_per_day']!r}, not a "
                f"whole number from {low} to {high}",
                f"write builds_per_day = {BUILDS_PER_DAY_DEFAULT}")
        model = table.get("model")
        if "model" in table:
            row = catalog.row(str(harness), "model") if harness is not None else None
            try:
                if row is None:
                    raise BadValue("model", f"model is not a {harness} row",
                                   "leave model out")
                row.check(model)
            except Refused as exc:
                bad("model", exc.problem, exc.hint, exc.code)
        if repo_ok and isinstance(work, str):
            from . import forkbase

            key = (work, forkbase.common_dir(str(repo)) or os.path.realpath(str(repo)),
                   model if isinstance(model, str) and model else None)
            if key in seen:
                model_words = (f" and model {model!r}" if model is not None
                               else " with no model")
                bad("model", f"tables {seen[key]} and {n} both serve work {work!r} in one "
                    f"repository{model_words}",
                    "keep one table per repository, work and model",
                    "fork-base-twice")
            seen.setdefault(key, n)
    return out


def _absolute(path: object) -> bool:
    return isinstance(path, str) and os.path.isabs(path)


def _readable_file(path: object) -> bool:
    return isinstance(path, str) and os.path.isabs(path) and os.path.isfile(path) \
        and os.access(path, os.R_OK)


def ref_commit(repo: str, ref: str) -> str | None:
    """The commit `ref` names in the repository at `repo`, or None."""
    if ref.startswith("-"):
        return None
    found = git.run(repo, "rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}",
                    timeout_s=REF_WAIT_S)
    return found.shown.strip() or None if found.ok else None


def preset_run_limits(found: presets.Presets | None,
                      preset: str | None) -> dict[str, object]:
    """The run-limit rows and identity a launch starting from `preset` gets: the
    preset's own, else `[defaults]`'s."""
    if found is None:
        return {}
    names = ("run_limit_s", "run_limit_calls", "identity")
    out = {k: found.defaults[k] for k in names if k in found.defaults}
    kind, _, name = (preset or "").partition(".")
    held = found.table(kind).get(name) if kind in presets.KINDS and name else None
    if held is not None:
        out.update({k: held.values[k] for k in names if k in held.values})
    return out


def run_limit_unreachable(item: Entry, found: presets.Presets | None,
                          harness: str) -> str | None:
    """Why the run limit a run on `item` gets from its preset would not be enforced at
    the entry's harness and target, or None (no limit, or one turns judges)."""
    from . import run_limit

    rows = preset_run_limits(found, item.preset)
    try:
        if not run_limit.is_limited(rows):
            return None
    except (TypeError, ValueError):
        return None
    why = run_limit.unreachable(harness, {**rows, "target": item.target})
    if why is None:
        return None
    return (f"the run limit its preset sets would not be enforced on this entry's "
            f"runs: {why}")


def run_limit_of(item: Entry, found: presets.Presets) -> int | None:
    """The run limit, `run_limit_s`, a run on `item` gets from its own preset, else from
    `[defaults]`; None when neither sets a whole number above 0."""
    return preset_run_limit(found, item.preset)


def preset_run_limit(found: presets.Presets | None, preset: str | None) -> int | None:
    """The run limit, `run_limit_s`, a launch starting from `preset` (`seat.NAME` or
    `project.NAME`, or None for no preset) gets: the preset's own, else `[defaults]`'s;
    None when neither sets a whole number above 0 (0 is no limit)."""
    if found is None:
        return None
    value = found.defaults.get("run_limit_s")
    kind, _, name = (preset or "").partition(".")
    held = found.table(kind).get(name) if kind in presets.KINDS and name else None
    if held is not None and "run_limit_s" in held.values:
        value = held.values["run_limit_s"]
    return run_limit_value(value)


def run_limit_value(value: object) -> int | None:
    """A `run_limit_s` value as a limit: the whole number above 0, else None (0 is no
    limit)."""
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        return None
    return value


def run_pair(settings: Mapping[str, object], item: Entry,
             found: presets.Presets | None) -> tuple[int, int | None]:
    """The wall-clock bound and the run limit a run of a job with `settings` on `item`
    runs under, in seconds: the job's own `wall_clock_s`, else the entry's; the job's own
    `run_limit_s`, else that of the preset the run starts from (the job's `preset`, else
    the entry's), else `[defaults]`'s. The limit is None when nothing sets one above 0."""
    own = settings.get("wall_clock_s")
    bound = int(own) if wall_clock_ok(own) else item.wall_clock_s  # type: ignore[arg-type]
    if "run_limit_s" in settings and settings["run_limit_s"] is not None:
        return bound, run_limit_value(settings["run_limit_s"])
    preset = settings.get("preset") or item.preset
    return bound, preset_run_limit(found, preset if isinstance(preset, str) else None)


def pair_holds(bound_s: int, limit_s: int | None) -> bool:
    """Whether a wall-clock bound leaves a run its run limit: no limit, or a bound above
    it. A bound at or under the limit would end the run before turns refused anything."""
    return limit_s is None or bound_s > limit_s


def _preset_problems(item: Entry, found: presets.Presets, harness: str | None, *,
                     env: Mapping[str, str] | None = None) -> list[Problem]:
    where, value = item.where, item.values["preset"]
    kind, _, name = value.partition(".") if isinstance(value, str) else ("", "", "")
    if kind not in presets.KINDS or not name:
        return [Problem(where, "preset", f"preset is {value!r}",
                        "name it as seat.NAME or project.NAME")]
    held = found.table(kind).get(name)
    if held is None:
        return [Problem(where, "preset", f"no {kind} preset is named {name!r}",
                        "moxi launcher presets list shows them", "no-preset")]
    own = held.harness or found.defaults.get("harness") \
        or catalog.launcher()["harness"].default
    if harness is not None and own != harness:
        return [Problem(where, "preset", f"preset {value} launches {own}, not {harness}",
                        "name a preset of the entry's harness", "preset-harness")]
    given = preset_settings(held, found.defaults, harness or str(own))
    if given is not None and given.problem is not None:
        return [Problem(where, "preset", f"preset {value}: {given.problem}",
                        catalog.unread_hint(given.value), "settings-unread")]
    off = ungranted_rows(held, found.defaults, harness or str(own), item.target, env=env)
    if off and not item.off_posture:
        return [Problem(where, "preset", f"preset {value} sets posture row(s) "
                        f"{', '.join(off)} other than [defaults]",
                        "set off_posture = true on the entry to let its own preset do so",
                        "off-posture-preset")]
    return []


def off_posture_rows(preset: presets.Preset, defaults: Mapping[str, object],
                     harness: str) -> list[str]:
    """The rows of `preset` a launch would need `off_posture` for: each posture row set
    to a value other than its effective default (the `[defaults]` value, else the
    catalog's), and the row that gives the launch's settings, the preset's or else
    `[defaults]`', when they hold a key that is off posture. There is no launch yet, so a
    settings file the check can't place or find is left to the launch
    (`catalog.read_settings`), and is not among them."""
    out = []
    for key, value in preset.values.items():
        try:
            row = catalog.row(harness, key)
        except ValueError:
            row = None
        if row is not None and presets.row_off_posture(
                harness, row, value, defaults.get(key, row.default)):
            out.append(key)
    given = preset_settings(preset, defaults, harness)
    if given is not None and given.off_posture:
        out.append(given.row)
    return out


def ungranted_rows(preset: presets.Preset, defaults: Mapping[str, object], harness: str,
                   target: str, *, env: Mapping[str, str] | None = None) -> list[str]:
    """`off_posture_rows` of `preset`, less the mode row the prompts-off grant lets a
    queued launch of it on `target` set (`presets.no_ask_row`), judged on this machine as
    the launch's own posture check judges it: a queued launch is never the page's, and
    the row's value is the preset's (`presets.prompts_off_refusal`). The grant covers only
    an `acp` launch, so on the queue's own targets every row stays."""
    rows = off_posture_rows(preset, defaults, harness)
    row = presets.no_ask_row(harness, {**preset.values, "target": target})
    if row in rows and presets.prompts_off_refusal(
            harness, row, {row: presets.PRESET}, from_page=False, env=env) is None:
        rows.remove(row)
    return rows


def preset_settings(preset: presets.Preset, defaults: Mapping[str, object],
                    harness: str) -> catalog.Settings | None:
    """The settings a launch of `preset` would give, the preset's or else `[defaults]`',
    judged with no launch yet (`catalog.read_settings`). None when it gives none, gives
    them twice (which the launch refuses), or its harness's are not judged by key."""
    if harness not in catalog.POSTURE_SETTINGS:
        return None
    try:
        return catalog.read_settings(harness, {**defaults, **preset.values}, cwd=None)
    except catalog.Refused:
        return None


# -- writing ----------------------------------------------------------------------------


def parse_value(key: str, text: str) -> object:
    """A `KEY=VALUE` word's value as its key's type: a bool, an int, a list (a TOML list,
    or words split at commas), a string, or a limit key as TOML (`limit.marks='[...]'`)."""
    if key in ("in_rotation", "off_posture"):
        word = text.strip().lower()
        if word in ("true", "yes", "1"):
            return True
        if word in ("false", "no", "0"):
            return False
        raise BadValue(key, f"{key} takes true or false, not {text!r}", f"give {key}=true")
    if key in ("max_running", "wall_clock_s"):
        try:
            return int(text)
        except ValueError:
            raise BadValue(key, f"{key} takes a whole number, not {text!r}",
                           f"give {key}={1 if key == 'max_running' else WALL_CLOCK_DEFAULT_S}"
                           ) from None
    if key == "accepts":
        if text.lstrip().startswith("["):
            return _toml(key, text)
        return [word.strip() for word in text.split(",") if word.strip()]
    if key.startswith("limit."):
        inner = key.split(".", 1)[1]
        if (inner in ("plan", "when_unknown", "when_usage_points_unknown")
                and not text.lstrip().startswith('"')):
            return text.strip()
        return _toml(key, text)
    if key == "fork_base":
        raise BadValue(key, "fork_base is a list of tables",
                       "write each as [[rotation.NAME.fork_base]] in presets.toml")
    if key == "limit":
        raise BadValue(key, "limit is set one key at a time",
                       "give limit.plan=HARNESS, limit.marks='[...]', "
                       "limit.wrap_marks='[...]', limit.when_unknown=wait|go, "
                       "limit.min_usage_points_left=POINTS or "
                       "limit.when_usage_points_unknown=wait|go")
    return text


def _toml(key: str, text: str) -> object:
    try:
        return tomllib.loads(f"v = {text}")["v"]
    except tomllib.TOMLDecodeError as exc:
        raise BadValue(key, f"{key} is not a TOML value: {exc}",
                       "give a TOML list such as '[{ window = \"5h\", percent = 90 }]'") \
            from None


@dataclass(frozen=True)
class Listing:
    """What a change of the rotation entries did to the lists of agents and setups
    (`presets.Presets.is_listed`): the setups it took off them and those it listed again,
    each `seat.NAME` or `project.NAME`, in the file's order."""

    unlisted: tuple[str, ...] = ()
    listed_again: tuple[str, ...] = ()

    def lines(self) -> list[str]:
        """One line for each setup, as the commands that set and remove an entry print it:
        what left the lists, with the command that keeps it there, then what came back."""
        out = []
        for where in self.unlisted:
            kind, _, name = where.partition(".")
            out.append(f"{where} is no longer listed on Home, in the launch box or in All "
                       f"agents: a lane uses it. To keep it there: moxi launcher presets set "
                       f"{kind} {name} {presets.LISTED}=true")
        out += [f"{where} is listed again on Home, in the launch box and in All agents: no "
                "lane uses it now" for where in self.listed_again]
        return out


def listing(found: presets.Presets,
            rotation_after: Mapping[str, Mapping[str, object]]) -> Listing:
    """What the file `found` would do to the lists with `rotation_after` as its rotation
    entries in place of its own: each of its setups listed before and not after, and each
    listed after and not before."""
    after = dataclasses.replace(found, rotation=MappingProxyType(dict(rotation_after)))
    every = found.all()
    return Listing(
        tuple(one.where for one in every if found.is_listed(one.kind, one.name)
              and not after.is_listed(one.kind, one.name)),
        tuple(one.where for one in every if not found.is_listed(one.kind, one.name)
              and after.is_listed(one.kind, one.name)))


@dataclass(frozen=True)
class Saved:
    """A saved entry: whether the file changed, the warnings it meets, whether it was made,
    and what the save did to the lists (`Listing`)."""

    entry: Entry
    changed: bool
    warnings: tuple[Problem, ...] = ()
    is_new: bool = False
    listing: Listing = Listing()


@dataclass(frozen=True)
class Removed:
    """A removed entry as it was, and what its removal did to the lists (`Listing`)."""

    entry: Entry
    listing: Listing = Listing()


def save(name: str, values: Mapping[str, object], cleared: Sequence[str] = (), *,
         env: Mapping[str, str] | None = None, check_rule: Checker | None = None,
         check_account: AccountChecker | None = None,
         available: Callable[[str], bool] | None = None) -> Saved:
    """Write `[rotation.NAME]`: the keys in `values` set (a `limit.KEY` sets that key of
    the limit rule), those in `cleared` removed, every other byte of the file kept; the
    entry is made when the file lacks it. The new entry is checked as `check_entry`
    checks it; an error refuses the save (`presets.Unsaved`) with nothing written. Its
    `listing` names the setups the save took off the lists and those it listed again."""
    if not presets._NAME.fullmatch(name):
        raise BadValue(None, f"{name!r} is not an entry name",
                       "use letters, digits, '.', '_' and '-'")
    for key in [*values, *cleared]:
        top = key.split(".", 1)[0]
        if top not in KEYS:
            raise BadValue(key, f"{key} is not a rotation entry's key",
                           f"the keys are {', '.join(KEYS)}")
    file = presets.path(env)
    kept: list = []
    try:
        with files.edit_toml(file) as doc:
            found = presets.read(file, env=env)
            held = found.rotation.get(name)
            new = {k: v for k, v in (held or {}).items()}
            limit = dict(new.get("limit") or {}) if isinstance(new.get("limit"),
                                                               Mapping) else None
            typed: dict[str, object] = {}
            for key, value in values.items():
                if key.startswith("limit."):
                    limit = dict(limit or {})
                    limit[key.split(".", 1)[1]] = value
                else:
                    typed[key] = value
            gone = []
            for key in cleared:
                if key.startswith("limit.") and limit is not None:
                    limit.pop(key.split(".", 1)[1], None)
                else:
                    gone.append(key)
            if limit is not None and (limit or "limit" in new):
                if limit:
                    typed["limit"] = limit
                else:
                    gone.append("limit")
            new.update(typed)
            for key in gone:
                new.pop(key, None)
            item = entry(name, MappingProxyType(new))
            problems = check_entry(item, found, check_rule=check_rule,
                                   check_account=check_account, available=available)
            if any(p.level == ERROR for p in problems):
                raise presets.Unsaved(problems)
            kept[:] = [item, problems, held is None,
                       listing(found, {**found.rotation, name: new})]
            if held is not None and dict(held) == new:
                raise presets._Unchanged
            if held is not None:
                presets._edit_table(doc, "rotation", name, name, held,
                                    {k: _inline(v) for k, v in typed.items()},
                                    [k for k in gone if k in held])
            else:
                presets._add_table(doc, "rotation", name, None,
                                   {k: _inline(v) for k, v in typed.items()}, [])
    except presets._Unchanged:
        return Saved(kept[0], changed=False, warnings=tuple(kept[1]))
    except files.LockTimeout as exc:
        raise presets.PresetsBusy(exc.holder) from None
    except ValueError as exc:
        if isinstance(exc, (Refused, ConfigError)):
            raise
        raise ConfigError(file, None, f"is not valid TOML ({exc})",
                          "correct the file's TOML syntax") from None
    return Saved(kept[0], changed=True, warnings=tuple(kept[1]), is_new=kept[2],
                 listing=kept[3])


def _inline(value: object) -> object:
    """A limit rule as one inline table, so it stays on the entry's own lines."""
    if isinstance(value, Mapping):
        return files.toml_item(_plain(value), inline=True)
    return value


def _plain(value: object) -> object:
    if isinstance(value, Mapping):
        return {k: _plain(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_plain(v) for v in value]
    return value


def remove(name: str, *, env: Mapping[str, str] | None = None) -> Removed:
    """Take `[rotation.NAME]` out of the file whole, keeping every other byte, and say
    what it was and which setups its removal listed again."""
    file = presets.path(env)
    try:
        with files.edit_toml(file) as doc:
            found = presets.read(file, env=env)
            held = found.rotation.get(name)
            if held is None:
                raise NoEntry(name)
            presets._drop_table(doc, "rotation", name)
    except files.LockTimeout as exc:
        raise presets.PresetsBusy(exc.holder) from None
    return Removed(entry(name, held), listing(found, {key: values for key, values
                                                    in found.rotation.items()
                                                    if key != name}))


class NoEntry(Refused):
    code = "no-entry"

    def __init__(self, name: str) -> None:
        super().__init__(None, f"no rotation entry is named {name!r}",
                         "moxi launcher presets list shows the entries")


def line(item: Entry, problems: Sequence[Problem] = ()) -> str:
    """One entry as `presets list` prints it."""
    state = "in rotation" if item.in_rotation else "out of rotation"
    if any(p.level == ERROR for p in problems):
        state = "refused: " + next(p for p in problems if p.level == ERROR).code
    accepts = ",".join(item.accepts) if item.accepts is not None else "any work"
    rule = "rule" if item.has_rule else "no rule"
    return (f"{item.where:<28} {item.harness:<8} {state}; {item.target}, max "
            f"{item.max_running}, {accepts}, {rule}, wall clock {item.wall_clock_s} s, preset {item.preset or '-'}")


__all__ = [
    "BUILDS_PER_DAY",
    "BUILDS_PER_DAY_DEFAULT",
    "Entry",
    "FORK_BASE_KEYS",
    "ForkBase",
    "IGNORED",
    "IGNORED_FORK_BASE_KEYS",
    "KEYS",
    "LIMIT_KEYS",
    "Listing",
    "MAX_RUNNING",
    "NoEntry",
    "REF_WAIT_S",
    "Removed",
    "Saved",
    "TARGETS",
    "UNREADABLE",
    "WALL_CLOCK_DEFAULT_S",
    "WALL_CLOCK_S",
    "WARNING",
    "WORKS",
    "check",
    "check_entry",
    "entries",
    "entry",
    "fork_base",
    "fork_base_problems",
    "line",
    "listing",
    "off_posture_rows",
    "pair_holds",
    "parse_value",
    "plan_values",
    "preset_run_limit",
    "preset_run_limits",
    "preset_settings",
    "ref_commit",
    "remove",
    "run_limit_of",
    "run_limit_unreachable",
    "run_limit_value",
    "run_pair",
    "save",
    "steer_unreachable",
    "ungranted_rows",
    "wall_clock_ok",
]
