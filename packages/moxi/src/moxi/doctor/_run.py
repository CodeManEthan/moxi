"""The doctor's runner: every check `moxi doctor` makes, and the command itself.

    moxi doctor [MODULE...] [--json] [--costs] [--fix]
    moxi doctor --clear MODULE KEY

`run(modules)` makes the checks in this order and returns their rows:

     1. modules: the full scan (two claimants of one name, a misnamed distribution, a
        broken announcement, a too-new `ANNOUNCES`) and each module's required modules
        that are not installed;
     2. settings: each config file against its schema, as `moxi config <m> check` reads
        it, and each key set in a file whose schema says it `needs` an absent module;
     3. extensions: each entry of a group `moxi.<m>` or `moxi.<m>.<part>` whose owner `m`
        is absent (`off`, needing `m`, when the offering module lists `m` in `OPTIONAL`);
     4. units: `moxi.units.plan` against what is written, the supervisor's state from one
        `moxi.units.status` call, each timer's switch, pause and newest run line, each active
        daemon's `HEALTH`, a `HEALTH` key that names no daemon, and each wrap the module
        holds on a foreign timer (a daemon with a `socket`: see `_daemon_seen`);
     5. stores: each declared store's existence, mode and size cap, and the core's own
        stores in the module's state directory (`runs.jsonl`, `logs/`, `doctor.json`);
     6. home: a state or cache directory still read in place under a host folder;
     7. strays: each module installed where this moxi can't see it;
     8. dependents, on module `moxi`: one `dependent <name>` row per environment the
        core's `dependents` setting registers, its Moxi code against this install's and,
        where that differs, its own `config <m> check` of this install's config files,
        and one `dependents` row per row the setting skips (`moxi.dependents`);
     9. setup versions: a module that declares a `SETUP` and whose installed version
        differs from the one its `SETUP` last ran at, with `moxi._settle.setup_command`
        as the fix;
    10. install source, on module `moxi`: the environment's source record
        (`moxi.source`), whether its sources are level with their branches, behind
        them, built from uncommitted changes, or in an update that is running or
        didn't finish; no record, no row;
    11. records left by `moxi.doctor.record`, then one `fail` row per store whose
        upgrade by loose code was refused and still matters, on the module whose code
        asked, with the refused command again and `MOXI_CHECKOUT_STORE_UPGRADE=1` as the
        fix (`refusal_rows`);
    12. placements: each placement `moxi.place` holds that is `stale`, `modified` or
        `missing` (a gone source reads "source missing: <path>"), and, on module `moxi`,
        each harness row and `skills.harnesses` name the placer skips, each row or key the
        harness table skips (`moxi.harnesses`), a row of the person's that gives no
        program and no tool mark or adds one this process's tree or start environment
        holds, and one `ok` row listing the harnesses the table knows; then a `warn` row
        for a refused `accounts` setting (`moxi.accounts`), and one for each account it
        lists whose folder is gone or can't be read (never a `fail`: a read skips it);
    13. the terminal record, on module `moxi`: whether a command typed here records the
        terminal's environment in the account's record, or what stops it, with the one
        step that fixes it (`terminal_row`);
    14. the units' PATH, on module `moxi`: who gives this home's units their PATH, the
        terminal record's PATH taken with what was left out, or why none is written
        (`units_path_row`);
    15. the time row, on module `moxi`: the zone and clock times are shown in and where
        each came from, failing on a setting that can't be used and warning on a
        fallback, an ignored `TZ` or a macOS clock forced against its locale (`time_row`);
    16. the memory cap rows, on module `moxi`: the backend this machine's caps get and
        what it measures, `memory_cap.required` and which caps are on, failing on a
        setting that can't be used; on the scope backend the `tests` group's figure and
        use, and each Moxi scope whose waiter is gone, ended with `fix=True`
        (`moxi._cap.doctor_rows`); then the memory gate's figures and last reading, and
        each present module's daemon that declares a `slice`, with it, or that this
        system's supervisor ignores it (`moxi.memgate.doctor_rows`);
    17. the disk row, on module `moxi`: the room left on the disks that hold the home
        folder and the core's data, state, cache and config roots, naming the one with
        the least, failing once that is under `disk.min_free_gib` (0, the default, sets
        no limit) or on a figure below 0, and warning on a disk it can't read
        (`disk_row`);
    18. each `moxi.doctor` extension entry's rows;
    19. each module's `DOCTOR` rows;
    20. with `costs=True`, each module's active daemons against its `BUDGETS`. On
        Windows their open handles are shown and never compared with the `fds` budget,
        a POSIX fd limit: a handle count also holds events, threads and registry keys.

Module names restrict the rows to those modules; `moxi` names the core's own rows. A
`DOCTOR` target and a `moxi.doctor` entry run in a worker thread with `DOCTOR_SECONDS`
each, a `HEALTH` target with `HEALTH_SECONDS`; one that overruns, raises or returns
another type is a `fail` row naming it, and a thread that overran is left to finish on
its own (a daemon thread, its result dropped). The rows a `DOCTOR` target or an entry gave
before it overran are kept, above its `fail` row, which says how many came.

The checks only read (the placements too: the doctor never places or removes one), with
four exceptions: the refusal rows remove each note of a refused store upgrade that no
longer needs showing (`moxi._store_claim.kept_notes`), `--costs` appends one sample per
measured daemon to `STATE/moxi/costs.jsonl`, the history its idle CPU rate is taken
against, `--fix` ends each Moxi memory scope whose waiter is gone, and the settings check
records each present module's declared keys in `STATE/moxi/keys.json`
(`moxi._keys`), so an older copy elsewhere can leave out a key it does not know.
"""

from __future__ import annotations

import os
import sys
import threading
import time
from collections.abc import Callable, Iterable, Mapping
from pathlib import Path

from . import RECORDS_FILE, Row

#: Seconds a `DOCTOR` target or a `moxi.doctor` entry gets.
DOCTOR_SECONDS = 10.0
#: Seconds a `HEALTH` target gets.
HEALTH_SECONDS = 5.0
#: The core's own extension groups, which row 3 never reports.
CORE_GROUPS = frozenset({"moxi.modules", "moxi.installs", "moxi.doctor"})
#: The gate's run lines and their cap, in a module's state directory.
RUNS_FILE = "runs.jsonl"
RUNS_CAP = 1_000_000
#: The gate's log files, in a module's state directory.
LOGS_DIR = "logs"
#: In the core's state directory: the cost samples. Each module's `SETUP` version is in
#: the settle step's file, `moxi._settle.setup_path()`.
COSTS_FILE = "costs.jsonl"
#: How old a cost sample must be to take a rate against, and the age preferred.
SAMPLE_MIN_AGE = 600.0
SAMPLE_AGE = 3600.0
#: How many interpreter starts the floor is the median of.
FLOOR_RUNS = 5

#: Whether `process_measure` counts open handles in place of open fds; tests set it.
_WINDOWS = sys.platform == "win32"

_RANK = {"ok": 0, "off": 1, "warn": 2, "fail": 3}
_SIZES = {"": 1, "K": 1024, "M": 1024 ** 2, "G": 1024 ** 3}


# -- the run -----------------------------------------------------------------------------------

def run(modules: Iterable[str] | None = None, *, costs: bool = False,
        runner=None, fix: bool = False) -> list[Row]:
    """Every check, in order, for `modules` (every module and the core when None).

    `runner` is the supervisor runner `moxi.units.status` is given (tests pass a fake).
    With `fix`, the memory cap check ends each Moxi scope whose waiter is gone.
    """
    ctx = _Context(modules, runner)
    ctx.fix = fix
    rows: list[Row] = []
    failed: list[Row] = []
    checks = [_check_modules, _check_settings, _check_extensions, _check_units,
              _check_stores, _check_home, _check_strays, _check_dependents, _check_setup,
              _check_source,
              _check_records, _check_refusals, _check_placements, _check_terminal, _check_units_path,
              _check_time, _check_memory_cap, _check_disk, _check_entries, _check_doctors]
    if costs:
        checks.append(_check_costs)
    for check in checks:
        try:
            rows += check(ctx)
        except Exception as exc:  # noqa: BLE001 - one broken check never hides the others
            name = check.__name__.removeprefix("_check_")
            failed.append(Row("moxi", f"check {name}", "fail",
                              f"the doctor's {name} check failed: {_describe(exc)}",
                              problem=f"Moxi could not complete its {name.replace('_', ' ')} check"))
    return [row for row in rows if ctx.wanted(row.module)] + failed


class _Context:
    """What the checks of one run share: the full scan, the selection, and the units'
    states once row 4 has read them."""

    def __init__(self, selected: Iterable[str] | None, runner):
        from .. import modules

        self.runner = runner
        self.selected = None if selected is None else list(dict.fromkeys(selected))
        self.scan = modules.scan()
        self.found = {found.name: found for found in self.scan}
        self.present = [found for found in self.scan
                        if found.state == modules.PRESENT and self.wanted(found.name)]
        self.states: list = []
        self.fix = False

    def wanted(self, module: str) -> bool:
        return self.selected is None or module in self.selected

    def is_present(self, name: str) -> bool:
        from .. import modules

        found = self.found.get(name)
        return found is not None and found.state == modules.PRESENT


# -- 1. modules --------------------------------------------------------------------------------

def _check_modules(ctx: _Context) -> list[Row]:
    from .. import cli, names

    rows = []
    for found in ctx.scan:
        if not ctx.wanted(found.name):
            continue
        if found.state == "present":
            rows.append(Row(found.name, "module", "ok",
                            f"present: {found.distribution} {found.version}"))
        else:
            rows.append(Row(found.name, "module", "fail", found.reason or found.state,
                            problem=f"Moxi could not load the {found.name} module"))
        if not found.distribution:
            continue
        for req in cli.requirements(found.distribution):
            dist = cli.normalize(req.name)
            module = dist.removeprefix(f"{names.HARNESS}-")
            if dist == module or not names.is_module_name(module):
                continue
            if cli._distribution(req.name) is None:
                rows.append(Row(found.name, f"requires {module}", "fail",
                                f"{found.name} requires {cli.requirement_text(req)}, "
                                "which is not installed",
                                problem=f"The {found.name} module needs {module} to be installed",
                                fix_words=f"Install the required {module} module",
                                fix_command=["moxi", "install", module]))
    if ctx.selected is not None:
        for name in ctx.selected:
            if name != names.HARNESS and name not in ctx.found:
                rows.append(Row(name, "module", "fail",
                                "not installed in this environment",
                                problem=f"The {name} module is missing from this installation",
                                **_install_fix(name)))
    return rows


def _install_fix(module: str, *, alternative: str = "") -> dict:
    """Install the missing module through a module that specifies its version, if any."""
    from .. import cli

    speakers = cli.speakers_of(module)
    if not speakers:
        command = ["moxi", "install", module]
        words = f"Install {module}"
    else:
        first = speakers[0]
        command = ["moxi", "install", first.module, "--with", module]
        ranges = ", ".join(f"{speaker.module} needs {speaker.requirement}" for speaker in speakers)
        words = f"Install {module} through {first.module} ({ranges})"
    return {"fix_words": words + alternative, "fix_command": command}


# -- 2. settings -------------------------------------------------------------------------------

def _check_settings(ctx: _Context) -> list[Row]:
    from .. import _keys, config, names

    targets = []
    if ctx.wanted(names.HARNESS):
        targets.append((names.HARNESS, config._core_schema, None))
    targets += [(found.name, (lambda f=found: config.schema_for(f)), found.config_check)
                for found in ctx.present]
    rows = []
    for module, schema_of, check in targets:
        try:
            schema = schema_of()
        except config.ConfigError as exc:
            rows.append(Row(module, "settings", "fail",
                            f"its settings schema cannot be read: {_problem(exc)}", exc.fix,
                            problem=f"Moxi could not read the settings definition for {module}"))
            continue
        if schema is None:
            continue
        _keys.record_keys(module, schema)
        try:
            config._check_config(module, schema, check)
            settings = config.load(module, schema)
        except config.ConfigError as exc:
            rows.append(Row(module, "settings", "fail", _problem(exc), exc.fix,
                            problem=f"Moxi could not load the settings for {module}"))
            continue
        path = settings.file
        declared = [name for name, words in settings.left_out.items()
                    if words.startswith("declared by ")]
        if declared:
            rows.append(Row(module, "settings", "warn",
                            f"{path}: {', '.join(declared)} "
                            f"{'is' if len(declared) == 1 else 'are'} left out: "
                            f"{settings.left_out[declared[0]]}",
                            problem=f"The {module} module skips settings that another installation recognizes",
                            fix_words="Compare the installations listed under dependents in the core doctor check",
                            fix_command=["moxi", "doctor", "moxi"]))
        else:
            rows.append(Row(module, "settings", "ok",
                            f"{path} reads clean" if path is not None
                            and Path(path).exists()
                            else "no config file: every key at its default"))
        for key in schema.live():
            needs = key.needs
            if (needs and not ctx.is_present(needs)
                    and settings.source(key.name) == config.FILE):
                rows.append(Row(module, f"setting {key.name}", "warn",
                                f"{key.name} is set, and it works only with {needs}, "
                                "which is not installed",
                                problem=f"A setting for {module} has no effect without the {needs} module",
                                **_install_fix(needs, alternative=(
                                    f", or remove the setting with moxi config unset {module} "
                                    f"{key.name}"
                                ))))
    return rows


def _problem(exc) -> str:
    """A `ConfigError`'s text without its fix, which the row carries apart."""
    text = str(exc)
    return text.rsplit("; fix: ", 1)[0] if exc.fix else text


# -- 3. extensions -----------------------------------------------------------------------------

def _check_extensions(ctx: _Context) -> list[Row]:
    from importlib.metadata import entry_points

    from .. import cli, modules, names

    groups = sorted(g for g in entry_points().groups if g.startswith(f"{names.HARNESS}."))
    rows = []
    for group in groups:
        if group in CORE_GROUPS or not modules._GROUP.fullmatch(group):
            continue
        owner = group.split(".")[1]
        if owner == names.HARNESS or owner in ctx.found:
            continue
        for ext in modules.extensions(group):
            offering = ctx.found.get(ext.module)
            optional = offering is not None and any(
                cli.normalize(extra) == owner for extra in offering.optional)
            label = f"extension {group} {ext.name}"
            if optional:
                rows.append(Row(ext.module, label, "off",
                                f"an optional link to {owner}, which is not installed",
                                f"moxi install {ext.module} --with {owner}", needs=owner))
            else:
                rows.append(Row(ext.module, label, "warn",
                                f"its owner {owner} is not installed, so nothing reads it",
                                problem=f"An extension from {ext.module} has no effect without the {owner} module",
                                **_install_fix(owner)))
    return rows


# -- 4. units ----------------------------------------------------------------------------------

def _check_units(ctx: _Context) -> list[Row]:
    from .. import units

    present = [found.name for found in ctx.present]
    if not present:
        return []
    wraps: dict[str, Mapping] = {}
    for module in present:
        try:
            wraps[module] = units.wraps(module)
        except Exception:  # noqa: BLE001 - the module's rows say what was read
            wraps[module] = {}
    foreign = sorted({ref for held in wraps.values() for ref in held})
    failure = None
    try:
        states = units.status(present, foreign=foreign, runner=ctx.runner)
    except Exception as exc:  # noqa: BLE001 - every unit row still shows its plan
        states, failure = [], _describe(exc)
    ctx.states = states
    by_unit = {(s.module, s.name, s.kind): s for s in states if s.module is not None}
    by_ref = {s.name: s for s in states if s.module is None}
    rows = []
    for found in ctx.present:
        module = found.name
        if failure is not None:
            rows.append(Row(module, "units", "fail",
                            f"the supervisor's state could not be read: {failure}",
                            problem=f"Moxi could not read the system's service status for {module}"))
        rows += _module_units(found, by_unit)
        for ref, wrapped in sorted(wraps[module].items()):
            rows += _wrap_rows(module, ref, wrapped, by_ref.get(ref))
    return rows


def _module_units(found, by_unit: Mapping) -> list[Row]:
    from .. import units

    module = found.name
    rows = []
    try:
        decl = units.declarations(module)
    except units.DeclarationError as exc:
        decl = None
        rows.append(Row(module, "UNITS_FROM", "fail", f"UNITS_FROM failed: {exc.text}",
                        problem=f"Moxi could not load the background jobs supplied by {module}",
                        fix_words=f"Fix {found.units_from}, then run {units.write_fix(module)}"))
    if decl is not None:
        for (kind, key), reason in sorted(decl.rejected.items()):
            if kind == "health":
                rows.append(Row(module, f"health {key}", "warn", reason,
                                problem=f"A health check for {module} names a service it does not define",
                                fix_words="Point the health check at a service the module defines in DAEMONS or UNITS_FROM"))
    try:
        changes = units.plan(module)
    except Exception as exc:  # noqa: BLE001
        rows.append(Row(module, "units", "fail", f"its units cannot be planned: "
                                                 f"{_describe(exc)}",
                        problem=f"Moxi could not plan how to install the background jobs for {module}"))
        return rows
    daemons = decl.daemons if decl is not None else found.daemons
    socket_rows = {change.name for change in changes if change.kind == "socket"}
    for change in changes:
        state = by_unit.get((module, change.name, change.kind))
        socket = (by_unit.get((module, change.name, "socket"))
                  if change.kind == "daemon" else None)
        rows.append(_unit_row(change, state, _shared_fix(found, change, changes),
                              socket=socket, socket_row=change.name in socket_rows))
        if change.kind == "timer" and change.action in ("keep", "change"):
            label = f"timer {change.name}"
            if change.switch is not None:
                rows.append(_switch_row(found, label, change.switch))
            rows += _pause_rows(module, change.name, label, state)
            rows.append(_last_row(module, label, _run_line(state, module, change.name),
                                  state.log if state is not None else None))
        # Only a running daemon's HEALTH runs, so a daemon idle under its listening socket
        # has no health row until a connection starts it.
        if (change.kind == "daemon" and state is not None and state.state == "active"
                and change.name in daemons):
            rows.append(_health_row(module, change.name, found.health.get(change.name)))
    return rows


def _shared_fix(found, change, changes) -> str | None:
    """The fix for a new or changed switched timer whose switch other units also use, when
    that switch reads on: writing its unit holds it then, so the fix turns the key off for
    the write and on again after (`moxi.units.write_fix`'s shared form). None for every
    other unit."""
    from .. import config, units
    from ..units import _apply

    if change.kind != "timer" or change.action not in ("add", "change"):
        return None
    if not _apply.sharers(change, changes):
        return None
    module, switch = found.name, change.switch
    try:
        on = bool(config.load(module, config.schema_for(found))[switch])
    except (config.ConfigError, KeyError, TypeError):
        return None
    if not on:
        return None
    return units.write_fix(module, shared=switch)


def _unit_row(change, state, install: str | None = None, *, socket=None,
              socket_row: bool = True) -> Row:
    """The row for one planned unit, with the supervisor's state folded in where a unit
    is written. A unit the plan adds, changes or removes is fixed by writing the module's
    units alone (`moxi.units.write_fix`), or by `install` when given. `socket` is a daemon's socket state, None for a daemon with
    no `socket` and for every other kind; `socket_row` is False where the plan gives the
    socket no change of its own (launchd), so its state shows in the daemon's row
    (`_daemon_seen`).

    A change whose IPv6 addresses `plan` left out keeps that note in its row, and a
    socket change names the units it drops."""
    module = change.module
    label = f"{change.kind} {change.name}"
    planned = _planned_unit(change, label, install)
    if state is None or change.action not in ("keep", "change", "remove"):
        return planned
    if change.kind == "daemon" and socket is not None:
        seen = _daemon_seen(change, state, socket, socket_row=socket_row)
    else:
        seen = _state_of(change, state)
    detail = f"{planned.detail}; {seen[1]}"
    if _RANK[seen[0]] > _RANK[planned.state]:
        return Row(module, label, seen[0], detail, problem=seen[2], **seen[3])
    return planned._replace(detail=detail)


def _planned_unit(change, label: str, shared_fix: str | None) -> Row:
    from .. import units

    module = change.module
    kind = "service" if change.kind == "daemon" else change.kind
    what = f"The {module} {change.name} {kind}"
    action, cause = change.action, change.cause
    note = _left_out(change)
    install = units.write_fix(module)
    remedy = ({"fix_words": f"Turn off the shared setting, write the jobs, then turn it back on: {shared_fix}"}
              if shared_fix else {"fix_words": f"Write the background jobs for {module}",
                                  "fix_command": install.split()})
    if action == "keep":
        return Row(module, label, "ok", "up to date" + note)
    if action == "add":
        problem = f"{what} has not been installed"
        return Row(module, label, "warn", "not installed" + note, problem=problem,
                   **remedy)
    if action == "change":
        drops = (f" (drops {', '.join(path.name for path in change.dropped)})"
                 if change.dropped else "")
        detail, fault = _stale(change)
        return Row(module, label, "warn", detail + drops + note, problem=f"{what} {fault}",
                   **remedy)
    if action == "remove":
        switched = cause == "switch"
        detail = "switched off, unit still installed" if switched else "no longer declared"
        fault = "is still installed after you turned it off" if switched else "is installed but no longer declared"
        return Row(module, label, "warn", detail, problem=f"{what} {fault}",
                   fix_words=f"Update the background jobs for {module} to remove it",
                   fix_command=install.split())
    if action == "refuse" and cause == "editable":
        return Row(module, label, "ok", "editable install: units are not written here")
    if action == "refuse" and cause == "foreign":
        file = change.foreign.name if change.foreign is not None else "its file"
        return Row(module, label, "warn", f"{file} exists and was not written by moxi",
                   problem=f"Moxi does not own the existing file for the {module} {change.name} {kind}",
                   fix_words=f"Replace the existing file when writing the background jobs for {module}",
                   fix_command=units.write_fix(module, replace=True).split())
    if action == "refuse":
        fault = {
            "command": "has a command Moxi cannot run",
            "switch": "has a setting Moxi cannot use to turn it on or off",
            "socket": "cannot listen on its configured address",
            "locator": "cannot be installed with a custom store location",
            "declaration": "has a definition Moxi cannot use",
        }.get(cause, "could not be prepared for installation")
        fix = _fix_in(change.reason)
        return Row(module, label, "fail", change.reason, problem=f"{what} {fault}",
                   fix_words=fix[:1].upper() + fix[1:] if fix else None)
    if action == "skip" and cause == "declaration":
        return Row(module, label, "fail", change.reason,
                   problem=f"Moxi left the {module} {change.name} {kind} in place because the job definitions failed to load")
    if action == "skip" and cause == "switch":
        return Row(module, label, "off", "switched off",
                   f"moxi config set {module} {change.switch} true")
    return Row(module, label, "off", change.reason)


#: The end of the note `plan` adds to each change of a daemon whose IPv6 addresses it left
#: out, after "; " and the addresses.
LEFT_OUT = "left out: no IPv6 loopback on this system"


def _left_out(change) -> str:
    """`plan`'s note on a change whose IPv6 addresses were left out, with its "; ", or
    the empty string."""
    _, sep, tail = change.reason.rpartition("; ")
    return f"; {tail}" if sep and tail.endswith(LEFT_OUT) else ""


def _daemon_seen(change, state, socket, *, socket_row: bool) -> tuple[str, str, str, dict]:
    """A daemon with a `socket`, read beside its socket's state. Like a timer between
    runs, a daemon whose socket listens is waiting, not down: its process `inactive`
    under a socket `active` is `ok`, "idle, socket listening". Every other pair reads the
    daemon by `_state_of`, so a daemon `failed` under a listening socket is still `fail`,
    and one `inactive` under a socket that isn't `active` is still `warn`.

    Where the socket has a row of its own (systemd, which plans its socket units as one
    `socket` change), its state shows there: a `failed` socket is a `fail` row naming
    each failed unit, with its `journalctl` line. Where it has none (launchd, which holds
    the sockets in the daemon's own job), its state shows here, folded in when it isn't
    `active`. On launchd that state is the job's: `active` while the label is loaded,
    since launchd then holds its sockets whether the daemon runs or not. launchd says
    nothing of a socket it could not bind, so its socket is never `failed` and no row
    reads a failed socket there. A socket daemon's label that is loaded with no pid and a
    non-zero last exit (killed, or crashed) reads `failed`, so this row is `fail`, and it
    stays so until its next connection starts it again. On Task Scheduler the socket is
    `off` (the daemon binds its own), and the daemon's row is any daemon's.

    On systemd, `moxi install` starts a socket daemon's service each time it writes it (a
    new daemon, a set that gains or loses a unit), idle or not, and stops and starts a
    running one around a changed set, so after an install the daemon can read `active`
    until it exits; on launchd it stays idle until a connection. Only an active daemon's
    `HEALTH` runs, so one idle under its socket has no health row.
    """
    if state.state == "inactive" and socket.state == "active":
        return "ok", "idle, socket listening", "", {}
    seen = _state_of(change, state)
    if socket_row or socket.state in ("active", "off", "nobackend"):
        return seen
    held = _state_of(change, socket)
    worse = held if _RANK[held[0]] > _RANK[seen[0]] else seen
    return worse[0], f"{seen[1]}; its socket: {held[1]}", worse[2], worse[3]


#: launchd's `detail` of a unit whose plist is there and whose label is not loaded.
NOT_LOADED = "not loaded"


def _state_of(change, state) -> tuple[str, str, str, dict]:
    """The supervisor's state of a written unit as a row's state, detail, problem and fix:
    `active` ok, `failed` fail, `inactive` warn (ok for a unit declared `enabled = false`),
    `missing` warn with the install line, `unknown` warn. On launchd an `inactive` unit
    whose label is not loaded (`NOT_LOADED`) is fixed by the units-only install, which
    loads a current plist launchd has not loaded (`moxi.units.write_fix`); one listed
    disabled, and every other `inactive`, gives its log. A timer's state is its schedule
    on every backend, so a timer whose last run failed is `active` here; that run shows
    only in its run-line row. A systemd socket's `failed` and `inactive` name the units
    that are so, from its `detail`, and `failed` gives its `journalctl` line."""
    what = state.state
    if what == "active":
        detail = "active"
        if state.since:
            from .. import times

            detail += " since " + times.moment(state.since)
        if state.pid and change.kind == "daemon":
            detail += f", pid {state.pid}"
        return "ok", detail, "", {}
    kind = "service" if state.kind == "daemon" else state.kind
    subject = f"The {change.module} {change.name} {kind}"
    if state.kind == "socket" and what in ("failed", "inactive") and state.detail:
        if what == "failed":
            return "fail", state.detail, f"{subject} failed", {"fix": state.log}
        if not change.enabled:
            return "ok", f"inactive: declared enabled = false ({state.detail})", "", {}
        detail = f"inactive ({state.detail})" + (
            ", not enabled" if state.enabled is False else "")
        return "warn", detail, f"{subject} is not listening", {"fix": state.log}
    if what == "failed":
        detail = "failed" + (f" ({state.detail})" if state.detail else "")
        return "fail", detail, f"{subject} failed", {"fix": state.log}
    if what == "inactive":
        if not change.enabled:
            return "ok", "inactive: declared enabled = false", "", {}
        if (state.backend == "launchd" and state.detail == NOT_LOADED
                and state.enabled is not False):
            from .. import units

            return ("warn", f"inactive ({NOT_LOADED})", f"{subject} is not loaded",
                    {"fix_words": f"Load the background jobs for {change.module} again",
                     "fix_command": units.write_fix(change.module).split()})
        detail = "inactive" + (", not enabled" if state.enabled is False else "")
        return "warn", detail, f"{subject} is inactive", {"fix": state.log}
    if what == "missing":
        return ("warn", "written, and the supervisor has not loaded it",
                f"The system has not loaded the {change.module} {change.name} {kind}",
                {"fix_words": f"Run the installation for {change.module} to load its background jobs",
                 "fix_command": ["moxi", "install", change.module]})
    if what == "unknown":
        return "warn", f"its state is unknown: {state.detail}", f"Moxi could not tell whether the {change.module} {change.name} {kind} is active", {}
    return "off", state.detail or what, "", {}


def _fix_in(reason: str) -> str | None:
    """The fix a refusal's reason carries after `fix:`, if it does."""
    _, sep, fix = reason.rpartition("; fix: ")
    return fix.strip() or None if sep else None


def _stale(change) -> tuple[str, str]:
    """The detail and the fault for a unit whose installed definition needs updating."""
    from ..units import _path

    changed = _path.path_change(change)
    if changed is not None:
        old, new = changed
        if old is not None and new is not None:
            return "PATH written from an older terminal record", "uses an older copy of your terminal's PATH"
        if new is not None:
            return "PATH not written yet", "does not yet use the PATH from your terminal"
        if old is not None:
            return f"PATH written, no longer wanted: {_path_case()}", "still sets a PATH it no longer needs"
    socket = change.entry.get("socket") if change.entry else None
    if not socket:
        return "stale", "needs to be updated"
    try:
        from .. import config, modules

        found = modules.load(change.module)
        port = config.load(change.module, config.schema_for(found))[socket["setting"]]
    except Exception:  # noqa: BLE001 - the plain word is still true
        return "stale", "needs to be updated"
    written = _written_port(change, port)
    if written is None or written == str(port):
        return "stale", "needs to be updated"
    return f"port {written} written, setting says {port}", "is still set to use the old port"


def _path_case() -> str:
    """Why a PATH line is not wanted in a unit."""
    from .. import units

    source = units.path_source()
    if source is not None and source.problem is None:
        return f"{source.source} sets PATH"
    return units.recorded_path().problem or "there is no PATH to write"


def _written_port(change, port) -> str | None:
    """The port in the unit's files where the new text has `port`: the old line that
    matches the new one with the port's digits replaced."""
    import re

    digits = str(port)
    for path, new in zip(change.paths, change.texts):
        try:
            old = path.read_bytes().decode("utf-8", errors="replace")
        except OSError:
            continue
        for old_line, new_line in zip(old.splitlines(), new.splitlines()):
            if old_line == new_line or digits not in new_line:
                continue
            pattern = re.escape(new_line).replace(digits, r"(\d+)")
            match = re.fullmatch(pattern, old_line)
            if match:
                return match.group(1)
    return None


def _switch_row(found, label: str, switch: str) -> Row:
    """A timer's (or a wrap's) switch: `ok` on, `off` with the line that turns it on."""
    from .. import config

    module = found.name
    turn_on = f"moxi config set {module} {switch} true"
    try:
        schema = config.schema_for(found)
        on = bool(config.load(module, schema)[switch]) if schema is not None else None
    except (config.ConfigError, KeyError) as exc:
        return Row(module, f"{label} switch", "fail",
                   f"its switch {switch} cannot be read: {_describe(exc)}",
                   problem=f"Moxi could not read the setting that turns this {module} job on")
    if on is None:
        return Row(module, f"{label} switch", "fail",
                   f"its switch {switch} names a setting, and {module} has no settings",
                   problem=f"This {module} job has no setting to turn it on or off")
    if on:
        return Row(module, f"{label} switch", "ok", f"{switch} is on")
    return Row(module, f"{label} switch", "off", f"{switch} is off, so its runs do nothing",
               turn_on)


def _pause_rows(module: str, name: str, label: str, state) -> list[Row]:
    """A timer's (or a wrap's) pause, as `status` read it, or from its record when no
    state was read: one row while an entry stands or the record can't be read, else
    none. A timed pause is `off`, a kept one `warn`, an unreadable record `fail`."""
    from .. import units

    if state is not None:
        pause = state.pause
    else:
        try:
            pause = units.pause_of(module, name)
        except ValueError:
            return []
    if pause is None:
        return []
    if pause.level == "fail":
        problem = f"Moxi could not read the pause record for this {module} job"
        words = f"Fix or remove {pause.file}"
    else:
        problem = f"This {module} job is paused until you resume it"
        words = None
    return [Row(module, f"{label} pause", pause.level, pause.text, problem=problem,
                fix_words=words)]


def _run_line(state, module: str, name: str) -> dict | None:
    """The newest run line of `<module>/<name>`: from the state `status` read, else from
    the gate's file."""
    if state is not None and state.last is not None:
        line = {k: v for k, v in state.last.items() if k != "supervisor"}
        return line or None
    from .. import units

    try:
        found = units.last_runs(module, name)
    except (OSError, ValueError):
        return None
    return found[-1] if found else None


def _last_row(module: str, label: str, line: Mapping | None, log: str | None) -> Row:
    """A timer's newest run line as a row."""
    name = f"{label} last run"
    if not line:
        return Row(module, name, "ok", "no run yet")
    at = line.get("at")
    if at is None:
        at = "an unknown time"
    else:
        from .. import times

        at = times.moment(at)
    result, code = line.get("result"), line.get("exit")
    job = f"The {module} {label.removeprefix('timer ')} timer" if label.startswith("timer ") else f"The timer managed by {module}"
    if result == "ran" and code == 0:
        seconds = line.get("seconds")
        took = f" in {seconds} s" if isinstance(seconds, (int, float)) else ""
        return Row(module, name, "ok", f"ran at {at}, exit 0{took}")  # noqa: MX7 -- at is shared-formatter output
    if result == "ran":
        return Row(module, name, "warn", f"ran at {at}, exit {code}", log,  # noqa: MX7 -- at is shared-formatter output
                   problem=f"{job} ran and returned an error")
    if result == "off":
        return Row(module, name, "ok", f"at {at}: switched off, so it did not run")  # noqa: MX7 -- at is shared-formatter output
    if result == "paused":
        return Row(module, name, "ok", f"at {at}: paused, so it did not run")  # noqa: MX7 -- at is shared-formatter output
    if result == "unreadable" and line.get("pause_file"):
        pause_file = line["pause_file"]
        return Row(module, name, "fail",
                   f"at {at}: its pause record {pause_file} could not be read, so it did "  # noqa: MX7 -- at is shared-formatter output
                   "not run", problem=f"{job} could not run because its pause record was unreadable",
                   fix_words=f"Fix or remove {pause_file}")
    if result == "unreadable":
        return Row(module, name, "fail",
                   f"at {at}: its config file could not be read, so it did not run",  # noqa: MX7 -- at is shared-formatter output
                   problem=f"{job} could not run because its settings were unreadable",
                   fix_words=f"Check the settings for {module}",
                   fix_command=["moxi", "config", module, "check"])
    if result == "not-started":
        return Row(module, name, "fail", f"at {at}: the command did not start", log,  # noqa: MX7 -- at is shared-formatter output
                   problem=f"{job} could not start its command")
    return Row(module, name, "warn", f"at {at}: result {result!r}, exit {code}", log,  # noqa: MX7 -- at is shared-formatter output
               problem=f"Moxi could not tell what happened in the last run of the {job.removeprefix('The ')}")


def _wrap_rows(module: str, ref: str, wrapped, state) -> list[Row]:
    """A wrap on a foreign timer, as a written timer's rows: the timer's state, its key
    and the newest run line of the wrap's record name."""
    from .. import modules

    label = f"wrap {ref}"
    timer = f"The system timer managed by {module}"
    if state is None:
        rows = [Row(module, label, "warn", "its state was not read",
                    problem=f"Moxi could not read the status of the system timer managed by {module}")]
    elif state.state == "active":
        rows = [Row(module, label, "ok", f"wraps {ref} as {module}/{wrapped.name}; "
                                         "the timer is active")]
    elif state.state == "failed":
        rows = [Row(module, label, "fail", f"{ref} failed", state.log,
                    problem=f"{timer} failed")]
    elif state.state == "missing":
        rows = [Row(module, label, "warn",
                    f"{ref} is not loaded; its drop-in is still there",
                    problem=f"{timer} is no longer loaded but still has Moxi's changes",
                    fix_words="Load the timer again, or remove the wrap with moxi.units.unwrap")]
    elif state.state == "inactive":
        rows = [Row(module, label, "warn", f"{ref} is inactive, so nothing runs it",
                    state.log, problem=f"{timer} is inactive, so nothing will run it")]
    else:
        rows = [Row(module, label, "warn", f"{ref}: {state.state} ({state.detail})",
                    problem=f"Moxi could not confirm that the system timer managed by {module} is active")]
    rows.append(_switch_row(modules.load(module), label, wrapped.key))
    rows += _pause_rows(module, wrapped.name, label, state)
    line = None
    if state is not None and state.last is not None:
        line = {k: v for k, v in state.last.items() if k != "supervisor"} or None
    else:
        line = _run_line(None, module, wrapped.name)
    rows.append(_last_row(module, label, line, state.log if state is not None else None))
    return rows


# -- HEALTH ------------------------------------------------------------------------------------

def health(module: str, daemon: str) -> Row:
    """Run daemon `daemon`'s `HEALTH` target of `module` (see `moxi.doctor.health`)."""
    from .. import modules, units

    found = modules.load(module)
    if found.state != modules.PRESENT:
        raise ValueError(f"{module} is {found.state}"
                         + (f": {found.reason}" if found.reason else ""))
    try:
        declared = units.declarations(module).daemons
    except units.DeclarationError as exc:
        if daemon not in found.daemons:
            raise ValueError(f"{module} declares no daemon {daemon!r} in DAEMONS, and its "
                             f"UNITS_FROM failed: {exc.text}") from None
        declared = found.daemons
    if daemon not in declared:
        raise ValueError(f"{module} declares no daemon {daemon!r}")
    return _health_row(module, daemon, found.health.get(daemon))


def _health_row(module: str, daemon: str, target: str | None) -> Row:
    """One daemon's `HEALTH` as the row the doctor shows, run in a worker thread."""
    label = f"daemon {daemon} health"
    if target is None:
        return Row(module, label, "ok", "no health check declared")

    def check():
        value = _load(target)()
        if not isinstance(value, Row):
            raise _WrongType(f"returned {type(value).__name__}, not a moxi.doctor.Row")
        return value

    outcome, value = _call(check, HEALTH_SECONDS, f"health {module}/{daemon}")
    if outcome != "ok":
        return Row(module, label, "fail", _failure(target, outcome, value, HEALTH_SECONDS),
                   problem=f"The health check for the {module} {daemon} service {_check_fault(outcome, value)}")
    return value._replace(module=module, name=label)


# -- 5. stores ---------------------------------------------------------------------------------

def _check_stores(ctx: _Context) -> list[Row]:
    rows = []
    for found in ctx.present:
        rows += store_rows(found)
    return rows


def store_rows(found) -> list[Row]:
    """Module `found`'s declared stores, then the core's stores in its state directory
    that exist."""
    from .. import paths

    layout = paths.Layout(found.name)
    rows = []
    for name, entry in found.stores.items():
        path = _root_dir(layout, entry["root"]) / entry["path"]
        rows.append(_store_row(found.name, f"store {name}", path, kind=entry["kind"],
                               private=entry.get("private", True),
                               lazy=entry.get("lazy", False),
                               cap=_size_cap(entry.get("retention", "keep"))))
    state = layout.state_dir()
    for name, kind, cap in ((RUNS_FILE, "jsonl", RUNS_CAP), (LOGS_DIR, "dir", None),
                            (RECORDS_FILE, "file", None)):
        path = state / name
        if os.path.lexists(path):
            rows.append(_store_row(found.name, f"store {name}", path, kind=kind,
                                   private=True, lazy=False, cap=cap))
    return rows


def _root_dir(layout, root: str) -> Path:
    return {"data": layout.data_dir, "state": layout.state_dir, "cache": layout.cache_dir,
            "runtime": layout.runtime_dir}[root]()


def _size_cap(retention) -> int | None:
    """A size retention in bytes; None for `keep` and an age."""
    if not isinstance(retention, str) or not retention or retention == "keep":
        return None
    if retention.endswith("d"):
        return None
    return _size_bytes(retention)


def _size_bytes(size: str) -> int | None:
    unit = size[-1] if size[-1:] in ("K", "M", "G") else ""
    digits = size[:-1] if unit else size
    return int(digits) * _SIZES[unit] if digits.isdigit() else None


def _store_row(module: str, label: str, path: Path, *, kind: str, private: bool,
               lazy: bool, cap: int | None) -> Row:
    import stat

    from .. import cli

    store = f"{label.removeprefix('store ')} store for {module}"
    try:
        st = os.stat(path)
    except FileNotFoundError:
        if lazy:
            return Row(module, label, "ok", f"{path}: not created yet")
        return Row(module, label, "warn", f"{path} is missing",
                   problem=f"The {store} is missing")
    except OSError as exc:
        return Row(module, label, "warn", f"{path} cannot be read: {exc}",
                   problem=f"Moxi could not check the {store}")
    size = st.st_size
    if kind == "dir" and stat.S_ISDIR(st.st_mode):
        size = _tree_size(path)
    problems, faults, words, command = [], [], None, None
    mode = stat.S_IMODE(st.st_mode)
    if private and os.name == "posix" and mode & 0o077:
        problems.append(f"others can read it (mode {mode:04o})")
        faults.append("grants access to other users")
        words = "Limit access to your account"
        command = ["chmod", "700" if stat.S_ISDIR(st.st_mode) else "600", str(path)]
    if cap is not None and size > cap:
        problems.append(f"{cli._size_text(size)} is past its cap of {cli._size_text(cap)}")
        faults.append("is over its size limit")
    if problems:
        return Row(module, label, "warn", f"{path}: " + "; ".join(problems),
                   problem=f"The {store} " + " and ".join(faults),
                   fix_words=words, fix_command=command)
    return Row(module, label, "ok", f"{path}: {cli._size_text(size)}")


def _tree_size(path: Path) -> int:
    size = 0
    for top, _, files in os.walk(path):
        for name in files:
            try:
                size += os.lstat(os.path.join(top, name)).st_size
            except OSError:
                pass
    return size


# -- 6. home, 7. strays, 8. dependents, 9. setup, 10. install source, 11. records ---------------

def _check_home(ctx: _Context) -> list[Row]:
    from .. import home, paths

    rows = []
    for found in ctx.present:
        layout = paths.Layout(found.name)
        for kind, root, where in (("state", layout.state_root(), layout.state_dir()),
                                  ("cache", layout.cache_root(), layout.cache_dir())):
            new = root / found.name
            if where == new:
                continue
            # The move refuses a link to a relative path, so its fix is the link's own.
            if home.relative_link(where):
                fix = home.link_fix(found.name, where, new)
                remedy = {"fix_words": fix[:1].upper() + fix[1:]}
            else:
                remedy = {"fix_words": f"Run the installation for {found.name} to move its {kind}",
                          "fix_command": ["moxi", "install", found.name]}
            rows.append(Row(found.name, f"home {kind}", "warn",
                            f"its {kind} is read in place under a host folder: {where}",
                            problem=f"The {found.name} {kind} folder still uses the old location",
                            **remedy))
    return rows


def _check_strays(ctx: _Context) -> list[Row]:
    from .. import strays

    return [Row(stray.module, "stray", "warn",
                f"{stray.distribution} {stray.version} is installed outside this moxi "
                f"({stray.place()}), where moxi can't see it",
                problem=f"Moxi cannot see the copy of {stray.module} installed elsewhere",
                fix_words=f"Install {stray.module} here, then remove the other copy with {stray.remove_command()}",
                fix_command=["moxi", "install", stray.module])
            for stray in strays.find()]


def _check_dependents(ctx: _Context) -> list[Row]:
    from .. import dependents, names

    return dependents.rows() if ctx.wanted(names.HARNESS) else []


def _check_setup(ctx: _Context) -> list[Row]:
    import json

    from .._settle import setup_command, setup_path

    path = setup_path()
    try:
        held = json.loads(path.read_bytes())
    except FileNotFoundError:
        return []
    except (OSError, ValueError) as exc:
        return [Row("moxi", "setup versions", "warn", f"{path} cannot be read: {exc}",
                    problem="Moxi could not read its record of completed setup runs")]
    if not isinstance(held, dict):
        return [Row("moxi", "setup versions", "warn", f"{path} is not a JSON object",
                    problem="The setup record has the wrong format")]
    rows = []
    for found in ctx.present:
        if not found.setup:
            continue  # no setup to run again, so no version of it can be stale
        entry = held.get(found.name)
        ran = entry.get("version") if isinstance(entry, dict) else entry
        if not isinstance(ran, str) or ran == found.version:
            continue
        rows.append(Row(found.name, "setup version", "warn",
                        f"{found.version} is installed, and its setup last ran at {ran}",
                        problem=f"The setup for {found.name} last ran on another version",
                        fix_words=f"Run setup for the installed version of {found.name}",
                        fix_command=setup_command(found.name).split()))
    return rows


def _check_source(ctx: _Context) -> list[Row]:
    from .. import names

    if not ctx.wanted(names.HARNESS):
        return []
    row = source_row()
    return [] if row is None else [row]


def source_row(now: float | None = None) -> Row | None:
    """The doctor's install source row, or None when this environment has no source
    record (`moxi.source`). It fails on a record that can't be read and on an update that
    stopped partway (`failed`, or `updating` for `UPDATE_STALE_S` or more), and warns while
    one runs; otherwise it is the worst source's: a warning for one git can't read, one
    behind its branch (by the commits there that touch its paths, with the record's
    `update` line as the fix) or one built from uncommitted changes, else `ok`, level."""
    from .. import names, source, times

    now = time.time() if now is None else now
    try:
        record = source.read()
    except source.SourceError as exc:
        return Row(names.HARNESS, "install source", "fail", str(exc),
                   problem="Moxi could not read the record of where it was installed from")
    if record is None:
        return None
    fix = record["update"]
    if record["state"] != source.DONE:
        since = record["since"]
        started = _parse_stamp(since)
        if record["state"] == source.FAILED or started is None \
                or now - started >= source.UPDATE_STALE_S:
            return Row(names.HARNESS, "install source", "fail",
                       f"an update started at {times.moment(since)} and didn't finish; "
                       "it may hold mixed code", fix,
                       problem="The Moxi update did not finish and may have left mixed versions")
        return Row(names.HARNESS, "install source", "warn",
                   f"an update has run since {times.moment(since)}",
                   problem="A Moxi update is still in progress")
    worst = None
    for held in record["sources"]:
        try:
            far = source.behind_of(held)
        except source.GitError as exc:
            found = (3, f"can't read {held['repo']}: {exc}",
                     "Moxi could not check for updates in the source repository", None)
        else:
            if far.count:
                age = times.duration(now - far.oldest_at)
                commits = "commit that changes" if far.count == 1 else "commits that change"
                found = (2, f"behind {held['branch']} by {far.count} {commits} its "
                            f"packages, the oldest {age} old",
                         "The source branch has updates for this Moxi installation", fix)
            elif held["dirty"]:
                found = (1, f"built from uncommitted changes in {held['root']}",
                         "This Moxi installation includes uncommitted changes", None)
            else:
                continue
        if worst is None or found[0] > worst[0]:
            worst = found
    if worst is not None:
        return Row(names.HARNESS, "install source", "warn", worst[1], worst[3],
                   problem=worst[2])
    level = "; ".join(f"level with {held['branch']} at {held['commit'][:9]}"
                      for held in record["sources"]) or "no sources"
    return Row(names.HARNESS, "install source", "ok",
               f"{level} (updated {times.moment(record['at'])})")


def _command_word(text: str) -> str:
    """`text` as one word of a command line a person pastes on this system: on Windows
    as `subprocess.list2cmdline` quotes it (double quotes, which cmd.exe and PowerShell
    both read), elsewhere by `shlex.quote`. `moxi.units._fence.Ran.command` prints a
    command by the same rule."""
    if _WINDOWS:
        import subprocess

        return subprocess.list2cmdline([text])
    import shlex

    return shlex.quote(text)


def _check_records(ctx: _Context) -> list[Row]:
    import json

    from .. import names, paths

    rows = []
    for module in [names.HARNESS, *(f.name for f in ctx.scan)]:
        if not ctx.wanted(module):
            continue
        path = paths._layout(module).state_dir() / RECORDS_FILE
        try:
            held = json.loads(path.read_bytes())
        except FileNotFoundError:
            continue
        except (OSError, ValueError) as exc:
            rows.append(Row(module, "records", "warn", f"{path} cannot be read: {exc}",
                            problem=f"Moxi could not read the recorded problems for {module}"))
            continue
        if not isinstance(held, dict):
            rows.append(Row(module, "records", "warn", f"{path} is not a JSON object",
                            problem=f"The file of recorded problems for {module} has the wrong format"))
            continue
        for key, record in sorted(held.items()):
            record = record if isinstance(record, dict) else {"text": str(record)}
            at = record.get("at")
            if at:
                from .. import times

                at = times.moment(at)
            rows.append(Row(module, f"record {key}", "fail",
               str(record.get("text", "")) + (f" (at {at})" if at else ""),  # noqa: MX7 -- at is shared-formatter output
                            problem=_stored_text(record.get("problem"))
                            or f"A recorded problem for {module} is still open",
                            **_record_fix(module, key, record)))
    return rows


def _record_fix(module: str, key: str, record: Mapping) -> dict:
    """A record's fix as the doctor's row gives it, ending with the command that clears
    the record. A stored value of the wrong kind is read as
    not given. A ready-made `fix` (one that is not the record's words) stays, the clear
    command after it in `_command_word`'s quoting; a fix in parts keeps its command as the
    row's `fix_command` and names the clear command in its words."""
    from ..terminal import pasted_line

    words = _stored_text(record.get("fix_words"))
    command = record.get("fix_command")
    if not (isinstance(command, list) and command
            and all(isinstance(word, str) for word in command)):
        command = None
    fix = record.get("fix")
    clear = ["moxi", "doctor", "--clear", module, key]
    if command is None and fix and fix != words:
        clear_line = f"moxi doctor --clear {module} {_command_word(key)}"
        return {"fix": f"{fix}, then: {clear_line}", "fix_words": words}
    if command is None and words is None:
        return {"fix_command": clear}
    clear_line = pasted_line(clear)
    if words is None:
        words = f"Clear this record afterwards: {clear_line}"
    else:
        words = f"{words}, then clear this record: {clear_line}"
    return {"fix_words": words, "fix_command": command}


def _stored_text(value: object) -> str | None:
    """A record's stored text, or None when it is not a non-empty string."""
    return value if isinstance(value, str) and value else None


def _check_refusals(ctx: _Context) -> list[Row]:
    return [row for row in refusal_rows() if ctx.wanted(row.module)]


def refusal_rows(now: float | None = None) -> list[Row]:
    """One `fail` row per refused store upgrade that `moxi._store_claim.kept_notes` keeps:
    the refusal's own words and when it last happened, and the refused command to run
    again with the answer set."""
    from .. import _store_claim, names, times

    rows = []
    for entry in _store_claim.kept_notes(now):
        module = entry.get("module")
        if not isinstance(module, str) or not names.is_module_name(module):
            module = names.HARNESS
        detail = f"{entry['text']} (last refused {times.moment(entry['at'])})"
        rows.append(Row(module, f"store refused {entry['path']}", "fail", detail,
                        _refusal_fix(entry),
                        problem=f"Moxi blocked an upgrade to the {module} store because it needed your approval"))
    return rows


def _refusal_fix(entry: Mapping) -> str:
    """The refused command, from the folder it ran in, with the answer set for it alone."""
    from .. import CHECKOUT_STORE_UPGRADE_ENV

    command = entry.get("command")
    cwd = entry.get("cwd")
    if (not isinstance(command, list) or not command
            or not all(isinstance(word, str) for word in command)):
        return f"run the refused command again with {CHECKOUT_STORE_UPGRADE_ENV}=1 set"
    words = " ".join(_command_word(word) for word in command)
    if _WINDOWS:  # PowerShell, which cmd.exe's quoting suits too
        line = (f"$env:{CHECKOUT_STORE_UPGRADE_ENV}='1'; & {words}; "
                f"Remove-Item Env:{CHECKOUT_STORE_UPGRADE_ENV}")
        return f"cd {_command_word(cwd)}; {line}" if isinstance(cwd, str) else line
    line = f"{CHECKOUT_STORE_UPGRADE_ENV}=1 {words}"
    return f"cd {_command_word(cwd)} && {line}" if isinstance(cwd, str) else line


# -- 12. placements -------------------------------------------------------------------------------

def _check_placements(ctx: _Context) -> list[Row]:
    from .. import names

    rows = _harness_rows() + _account_rows() if ctx.wanted(names.HARNESS) else []
    return rows + _placement_rows(ctx)


def _account_rows() -> list[Row]:
    """On module `moxi`: a `warn` row when the `accounts` setting is refused, naming why,
    and one for each account it lists whose folder is gone, is not a folder, or can't be
    read. None for the implicit accounts, or when the core config can't be read (row 2's).
    A row here is never a `fail`: a reader skips such a folder and goes on."""
    from .. import accounts, config, names, place

    try:
        settings = place._core_settings()
    except config.ConfigError:
        return []
    where = settings.file if settings.file is not None else "moxi config moxi"
    try:
        listed = accounts.configured(settings=settings)
    except config.ConfigError as exc:
        return [Row(names.HARNESS, "accounts", "warn",
                    f"the accounts setting is not read: {exc.problem}",
                    problem="Moxi could not load the configured accounts",
                    fix_words=f"{exc.fix[:1].upper()}{exc.fix[1:]} in {where}")]
    rows = []
    for account in listed:
        name = f"account {account.id}"
        fix = (f"Recreate {account.home_dir}, or edit or remove that row of accounts "
               f"in {where}")
        if account.home_dir is None:
            rows.append(Row(names.HARNESS, name, "warn",
                            f"account {account.id}'s home {account.home} can't be placed: "
                            "nothing places the home folder",
                            problem=f"Moxi could not find where to look for the {account.name} account",
                            fix_words=f"Edit that row of accounts in {where}"))
        elif not os.path.exists(account.home_dir):
            rows.append(Row(names.HARNESS, name, "warn",
                            f"account {account.id}'s folder {account.home_dir} is gone, "
                            "so it is skipped",
                            problem=f"The {account.name} account's home folder is missing",
                            fix_words=fix))
        elif not os.path.isdir(account.home_dir):
            rows.append(Row(names.HARNESS, name, "warn",
                            f"account {account.id}'s folder {account.home_dir} is not a "
                            "folder, so it is skipped",
                            problem=f"The {account.name} account has a home path that does not lead to a folder",
                            fix_words=fix))
        else:
            try:
                with os.scandir(account.home_dir) as entries:
                    next(entries, None)
            except OSError as exc:
                rows.append(Row(names.HARNESS, name, "warn",
                                f"account {account.id}'s folder {account.home_dir} can't be "
                                f"read ({exc.strerror or exc}), so it is skipped",
                                problem=f"Moxi could not read the home folder for the {account.name} account",
                                fix_words=f"Give this account read access to {account.home_dir}, or "
                                f"edit or remove that row of accounts in {where}"))
    return rows


def _harness_rows() -> list[Row]:
    """On module `moxi`: a `warn` row for each harness row the placer skips, each row or
    key the harness table skips (`moxi.harnesses.table`), each row of the person's own
    that gives no program and no tool mark, each program or tool mark a row of the
    person's adds that this process's tree or start environment holds (every command run
    here would read as that harness's), and each name in `skills.harnesses` that has no
    row; then one `ok` row listing the harnesses the table knows. A core config that
    can't be read is row 2's."""
    from .. import config, harnesses, names, place

    try:
        settings = place._core_settings()
        rows_by_name, skipped = place.harnesses(settings)
        _, unnamed = place.chosen(settings)
        known, unread = harnesses.table(settings=settings)
    except config.ConfigError:
        return []
    where = settings.file
    edit = (f"Edit or remove that row of harnesses in {where}" if where is not None
            else "Show the Moxi settings to find the agent entry, then edit or remove it")
    command = ["moxi", "config", "moxi"] if where is None else None
    rows = [Row(names.HARNESS, "harnesses", "warn", line,
                problem="Moxi skipped a row of the agent settings",
                fix_words=edit, fix_command=command)
            for line in skipped]
    rows.extend(Row(names.HARNESS, "harnesses", "warn", line,
                    problem="Moxi skipped part of the agent settings",
                    fix_words=edit, fix_command=command)
                for line in unread)
    for facts in known.values():
        if not facts.built_in and not facts.programs and not facts.tool_marks:
            rows.append(Row(names.HARNESS, "harnesses", "warn",
                            f"harnesses row {facts.name} gives no program and no tool mark, "
                            "so the agent test never names it",
                            problem=f"Moxi has no program name or tool marker to recognize {facts.display_name}",
                            fix_words=("Show the Moxi settings to find the agent entry, "
                                       "then give it a program name or tool marker"
                                       if where is None else
                                       f"Set programs or tool_marks for that agent in {where}"),
                            fix_command=command))
    rows.extend(_lock_out_rows(known, harnesses.built_in(), where))
    # chosen() says one line per name with no row, in the setting's order.
    missing = [name for name in settings["skills.harnesses"] if name not in rows_by_name]
    for name, line in zip(missing, unnamed):
        rows.append(Row(names.HARNESS, f"skills.harnesses {name}", "warn", line,
                        problem=f"Moxi cannot place skills for {name} without its agent settings",
                        fix_words=f"Remove {name} from the list of agents that get skills, "
                        f"or add its row with moxi config set moxi harnesses --add "
                        f"'{{name = \"{name}\", skills = \"...\", agents = \"...\"}}'",
                        fix_command=["moxi", "config", "set", "moxi", "skills.harnesses",
                                     "--remove", str(name)]))
    shipped = ", ".join(facts.display_name for facts in known.values() if facts.built_in)
    yours = ", ".join(facts.display_name for facts in known.values() if not facts.built_in)
    rows.append(Row(names.HARNESS, "harness table", "ok",
                    f"harnesses: {shipped}" + (f"; yours: {yours}" if yours else "")))
    return rows


def _lock_out_rows(known, shipped, where) -> list[Row]:
    """A `warn` row for each program or tool mark a person's row adds that this process's
    tree or start environment holds: every command run here then reads as that
    harness's, so the person's own pushes, timers and terminal record are refused."""
    from .. import _mark, names
    from ..terminal import _walk

    added = {}
    for name, facts in known.items():
        base = shipped.get(name)
        programs = [p for p in facts.programs if base is None or p not in base.programs]
        marks = [m for m in facts.tool_marks if base is None or m not in base.tool_marks]
        if programs or marks:
            added[name] = (facts, programs, marks)
    if not added:
        return []
    try:
        held = set(_walk.held_programs([p for _, ps, _ in added.values() for p in ps]))
    except Exception:  # noqa: BLE001 -- a process view that fails names no program
        held = set()
    in_start = set(_mark.present(_mark.start_names,
                                 [m for _, _, ms in added.values() for m in ms]))
    file = where if where is not None else "moxi config moxi"
    rows = []
    for name, (facts, programs, marks) in added.items():
        found = ([(f"program {p} is in this terminal's process tree",
                   f"Moxi treats every command in this terminal as coming from {facts.display_name}")
                  for p in programs
                  if p in held]
                 + [(f"tool mark {m} is in this command's environment",
                     f"A tool marker makes Moxi treat every command here as coming from {facts.display_name}")
                    for m in marks
                    if m in in_start])
        for why, problem in found:
            rows.append(Row(names.HARNESS, "harnesses", "warn",
                            f"harnesses row {name}: every command run here reads as "
                            f"{facts.display_name}'s ({why})",
                            problem=problem,
                            fix_words=f"If this terminal does not belong to {facts.display_name}, edit that row in {file}"))
    return rows


def _placement_rows(ctx: _Context) -> list[Row]:
    """Each owner's placements read against the disk (`moxi.place.status`): a `warn` row for
    each that is `stale`, `modified` or `missing`, and one `ok` row per owner whose
    placements all read `ok`. A ledger that can't be read is one `fail` row, since every
    install and uninstall then fails to place or remove skills."""
    from .. import names, place

    path = place._ledger_path()
    try:
        ledger = place._read_ledger()
    except ValueError as exc:
        # The placer's text up to its advice, which the fix line gives in full.
        return [Row(names.HARNESS, "placements", "fail", str(exc).partition("; ")[0],
                    problem="Moxi cannot manage skills because their placement record has the wrong format",
                    fix_words=f"Move {path} aside, then run moxi install <module> --replace for each "
                    f"module whose skills are links: a link the placer made reads as "
                    f"unmarked without its ledger entry (a copied folder is known by its "
                    f"mark)")]
    except OSError as exc:
        return [Row(names.HARNESS, "placements", "fail", f"{path} cannot be read: {exc}",
                    problem="Moxi could not read the record of where it placed skills")]
    rows = []
    for owner in sorted(ledger):
        entries = ledger[owner].get("placed", {})
        if not entries or not ctx.wanted(owner):
            continue
        found = ctx.found.get(owner)
        bad = [placed for placed in place.status(owner) if placed.state != "ok"]
        for placed in bad:
            entry = entries.get(str(placed.path), {})
            rows.append(_placement_row(placed, entry, found, present=ctx.is_present(owner)))
        if not bad:
            count = len(entries)
            rows.append(Row(owner, "placements", "ok",
                            f"{count} placement{'s' if count != 1 else ''}, each as placed"))
    return rows


def _placement_row(placed, entry: Mapping, found, *, present: bool) -> Row:
    """One placement that isn't `ok`, as a `warn` row. Its fix is a `moxi install` line only
    when the owner is an installed module whose own package the source lies in, since only
    then is the placement one that `moxi install` makes; another owner's tool (a project
    manager placing a project's skills, say) manages the rest."""
    source = str(entry.get("source", ""))
    path = placed.path
    subject = f"The installed {placed.name} {placed.kind}"
    if placed.state == "missing":
        detail = f"{path} is gone"
        problem = f"{subject} is missing"
    elif placed.state == "stale" and not os.path.exists(source):
        detail = f"source missing: {source} (placed at {path})"
        problem = f"{subject} no longer has a source"
    elif placed.state == "stale":
        detail = (f"{path} is stale: its source {source} changed after it was copied"
                  if placed.form == "copy"
                  else f"{path} is stale: it no longer resolves to its source {source}")
        problem = (f"{subject} is out of date because its source changed"
                   if placed.form == "copy" else f"The link for {placed.name} no longer reaches its source")
    elif placed.form == "copy":
        detail = f"{path} was edited after it was copied"
        problem = f"{subject} was edited after installation"
    else:
        detail = f"{path} no longer points at its source {source}"
        problem = f"The link for {placed.name} now points somewhere else"
    from .. import place

    words, command = None, None
    if present and place.from_package(found, source):
        words = f"Run the installation for {placed.owner} to restore this {placed.kind}"
        command = ["moxi", "install", placed.owner]
        if placed.state == "modified":
            from .. import paths

            command.append("--replace")
            words = (f"Replace this {placed.kind}, moving the edited copy to "
                     f"{paths.core().data_dir() / 'displaced'}")
    return Row(placed.owner, f"placement {placed.harness} {placed.name}", "warn", detail,
               problem=problem, fix_words=words, fix_command=command)


# -- 18. moxi.doctor entries, 19. DOCTOR ----------------------------------------------------------

def _check_entries(ctx: _Context) -> list[Row]:
    from .. import modules

    rows = []
    for ext in modules.extensions("moxi.doctor"):
        rows += _rows_of(ext.target, ext.load, ext.module, f"moxi.doctor {ext.name}")
    return rows


def _check_doctors(ctx: _Context) -> list[Row]:
    rows = []
    for found in ctx.present:
        if found.doctor is not None:
            rows += doctor_rows(found)
    return rows


def doctor_rows(found) -> list[Row]:
    """Module `found`'s `DOCTOR` rows, run in a worker thread."""
    target = found.doctor
    return _rows_of(target, lambda: _load(target), found.name, "DOCTOR")


def _rows_of(target: str, load: Callable[[], Callable], module: str,
             label: str) -> list[Row]:
    """The rows a `DOCTOR` target or a `moxi.doctor` entry returns, or one `fail` row
    naming it. One that overruns keeps the rows it gave in time, with the `fail` row after
    them; a row it gives later is dropped."""
    given: list[Row] = []
    given_lock = threading.Lock()
    deadline = time.monotonic() + DOCTOR_SECONDS

    def check():
        value = load()()
        if (isinstance(value, (Row, str, bytes, Mapping))
                or not isinstance(value, Iterable)):
            raise _WrongType(f"returned {type(value).__name__}, not an iterable of "
                             "moxi.doctor.Row")
        for item in value:
            if not isinstance(item, Row):
                raise _WrongType(f"returned a {type(item).__name__} among its rows, not a "
                                 "moxi.doctor.Row")
            with given_lock:
                if time.monotonic() <= deadline:
                    given.append(item)

    outcome, value = _call(check, DOCTOR_SECONDS, f"{label} {module}", deadline=deadline)
    if outcome == "ok":
        return given
    kept = []
    failure = _failure(target, outcome, value, DOCTOR_SECONDS)
    if outcome == "overran":
        with given_lock:
            kept = list(given)
        failure += _came(len(kept))
    return [*kept, Row(module, label, "fail", failure,
                       problem=f"The doctor check for {module} {_check_fault(outcome, value)}")]


def _came(count: int) -> str:
    """What a check that overran had given, as the end of its `fail` row's detail."""
    if count == 0:
        return "; no row came in that time, so nothing it checks is shown"
    rows = "1 row" if count == 1 else f"{count} rows"
    return f"; {rows} came in that time, and the rest was not looked at"


class _WrongType(Exception):
    """A target that returned something other than what the doctor reads."""


def _call(fn: Callable[[], object], seconds: float, label: str,
          *, deadline: float | None = None) -> tuple[str, object]:
    """`fn()` in a daemon worker thread, waited on for `seconds`: `("ok", value)`,
    `("raised", exc)` or `("overran", None)`. A `deadline` bounds the wait and the
    worker's result by the same clock as the rows it gives, so one that overran has a
    clock past the `deadline`, and every row it gives from then on is late."""
    box: list[tuple[str, object]] = []
    result_lock = threading.Lock()

    def work():
        try:
            result = ("ok", fn())
        except BaseException as exc:  # the thread's whole outcome goes back to the caller
            result = ("raised", exc)
        with result_lock:
            if deadline is None or time.monotonic() <= deadline:
                box.append(result)

    thread = threading.Thread(target=work, name=f"moxi-doctor {label}", daemon=True)
    thread.start()
    if deadline is None:
        thread.join(seconds)
    else:
        # A wait can end while the clock, which moves in steps of about 16 ms on Windows,
        # still reads the deadline or just before it: wait on until it is past.
        while thread.is_alive() and (left := deadline - time.monotonic()) >= 0:
            thread.join(max(left, 0.001))
    with result_lock:
        if not box:
            return "overran", None
        return box[0]


def _failure(target: str, outcome: str, value, seconds: float) -> str:
    if outcome == "overran":
        return f"{target} did not finish in {seconds:g} s"
    if isinstance(value, _WrongType):
        return f"{target} {value}"
    return f"{target} raised {_describe(value)}"


def _check_fault(outcome: str, value) -> str:
    if outcome == "overran":
        return "did not finish in time"
    if isinstance(value, _WrongType):
        return "returned a result the doctor cannot use"
    return "stopped with an error"


def _load(target: str) -> Callable:
    """Import `package.module:function` and return the function."""
    import importlib

    module_name, _, attr = target.partition(":")
    obj = importlib.import_module(module_name)
    for part in attr.split("."):
        obj = getattr(obj, part)
    return obj


def _describe(exc: BaseException) -> str:
    lines = str(exc).strip().splitlines()
    return f"{type(exc).__name__}: {lines[0]}" if lines else type(exc).__name__


# -- 20. costs ---------------------------------------------------------------------------------

_floor: list[float] = []


def floor_ms() -> float:
    """The median wall time of `FLOOR_RUNS` starts of `python -I -c pass`, in
    milliseconds, measured once per process."""
    if not _floor:
        import statistics
        import subprocess

        times = []
        for _ in range(FLOOR_RUNS):
            start = time.perf_counter()
            subprocess.run([sys.executable, "-I", "-c", "pass"], stdin=subprocess.DEVNULL,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                           check=False, timeout=60)
            times.append(time.perf_counter() - start)
        _floor.append(statistics.median(times) * 1000)
    return _floor[0]


class Measure:
    """What one daemon costs now: CPU seconds since it started, memory plus swap in
    bytes, open fds, and its start time when known. On Windows `fds` is None and
    `handles` holds its open handles, which also count events, threads and registry
    keys; elsewhere `handles` is None."""

    __slots__ = ("cpu", "memory", "fds", "handles", "started")

    def __init__(self, cpu: float, memory: int, fds: int | None,
                 started: float | None = None, *, handles: int | None = None):
        self.cpu = cpu
        self.memory = memory
        self.fds = fds
        self.handles = handles
        self.started = started


def _check_costs(ctx: _Context) -> list[Row]:
    from .. import files, names, paths

    rows = []
    if ctx.wanted(names.HARNESS):
        rows.append(Row(names.HARNESS, "floor", "ok",
                        f"python -I -c pass starts in {floor_ms():.1f} ms (median of "
                        f"{FLOOR_RUNS})"))
    path = paths.core().state_dir() / COSTS_FILE
    try:
        samples = files.read_records(path)
    except (OSError, ValueError):
        samples = []
    now = time.time()
    taken: list[dict] = []
    for found in ctx.present:
        active = [s for s in ctx.states if s.module == found.name and s.kind == "daemon"
                  and s.state == "active"]
        if active:
            rows += _module_costs(found, active, samples, now, taken)
    for sample in taken:
        try:
            files.append_record(path, sample)
        except (OSError, ValueError):
            break
    return rows


def _module_costs(found, active: list, samples: list[dict], now: float,
                  taken: list[dict]) -> list[Row]:
    """One module's active daemons, summed, against its `BUDGETS`. Open handles get a
    row of their own, "N open handles", never compared with the `fds` budget; the `fds`
    row is left out when every measured daemon gave handles."""
    module = found.name
    rows = []
    rate = memory = fds = handles = 0
    had_fds = had_handles = False
    rated = True
    hows = set()
    for state in active:
        unit = f"{module}/{state.name}"
        got = measure(state)
        if isinstance(got, str):
            rows.append(Row(module, f"cost {state.name}", "warn",
                            f"daemon {state.name} could not be measured: {got}",
                            problem=f"Moxi could not measure the resources used by the {module} {state.name} service"))
            rated = False
            continue
        since = state.since or got.started
        one, how = idle_rate(samples, unit, got.cpu, now, since)
        taken.append({"unit": unit, "at": _stamp(now), "cpu_s": round(got.cpu, 3)})
        memory += got.memory
        if got.fds is not None:
            fds += got.fds
            had_fds = True
        if got.handles is not None:
            handles += got.handles
            had_handles = True
        if one is None:
            rated = False
        else:
            rate += one
            hows.add(how)
    budgets = found.budgets
    if rated and hows:
        how = " and ".join(sorted(hows))
        rows.append(_budget_row(module, "idle_cpu", over=rate > budgets.get("idle_cpu", 1e9),
                                measured=f"{rate * 100:.2f}% of one core, {how}",
                                budget=f"{budgets['idle_cpu'] * 100:g}%"
                                if "idle_cpu" in budgets else None))
    from .. import cli

    cap = _size_bytes(budgets["rss"]) if "rss" in budgets else None
    rows.append(_budget_row(module, "rss", over=cap is not None and memory > cap,
                            measured=f"{cli._size_text(memory)} of memory and swap",
                            budget=budgets.get("rss")))
    if had_fds or not had_handles:
        rows.append(_budget_row(module, "fds", over="fds" in budgets and fds > budgets["fds"],
                                measured=f"{fds} open files", budget=budgets.get("fds")))
    if had_handles:
        rows.append(Row(module, "cost handles", "ok", f"{handles} open handles"))
    return rows


def _budget_row(module: str, key: str, *, over: bool, measured: str, budget) -> Row:
    shown = f"budget {budget}" if budget is not None else "no budget"
    if over:
        resource = {"idle_cpu": "processor time while idle", "rss": "memory and swap",
                    "fds": "open files"}[key]
        return Row(module, f"cost {key}", "warn", f"{measured}, over its {shown}",
                   problem=f"The {module} services exceed their budget for {resource}")
    return Row(module, f"cost {key}", "ok", f"{measured} ({shown})")


def idle_rate(samples: Iterable[Mapping], unit: str, cpu: float, now: float,
              since: float | None) -> tuple[float | None, str]:
    """A daemon's CPU rate, in cores, and how it was taken: against the stored sample
    nearest to an hour old that is at least ten minutes old and from this run of the
    daemon, else CPU since start over uptime."""
    best = None
    for sample in samples:
        if sample.get("unit") != unit:
            continue
        at = _parse_stamp(sample.get("at"))
        then = sample.get("cpu_s")
        if at is None or not isinstance(then, (int, float)) or isinstance(then, bool):
            continue
        age = now - at
        if age < SAMPLE_MIN_AGE or then > cpu or (since is not None and at < since):
            continue
        if best is None or abs(age - SAMPLE_AGE) < abs(best[0] - SAMPLE_AGE):
            best = (age, then)
    if best is not None:
        return (cpu - best[1]) / best[0], f"over the last {round(best[0] / 60)} min"
    if since is not None and now > since:
        return cpu / (now - since), "since it started (no sample ten minutes old yet)"
    return None, "not measured"


def measure(state) -> Measure | str:
    """What the daemon `state` names costs now, or why it could not be read. On systemd
    its cgroup counts every process the unit started; elsewhere psutil counts its main
    process and that process's children."""
    if not state.pid:
        return "the supervisor gave no main process id"
    if state.backend == "systemd":
        got = cgroup_measure(state.pid)
        if got is not None:
            return got
    return process_measure(state.pid)


#: Where `cgroup_measure` reads; tests point them into their tmp.
_PROC = Path("/proc")
_CGROUP = Path("/sys/fs/cgroup")


def cgroup_measure(pid: int) -> Measure | None:
    """The cgroup (v2) of process `pid`: `cpu.stat`'s `usage_usec`, `memory.current` plus
    `memory.swap.current`, and the open files of every process in `cgroup.procs`. None
    when the cgroup cannot be read."""
    try:
        text = (_PROC / str(pid) / "cgroup").read_text()
    except OSError:
        return None
    rel = next((line[3:] for line in text.splitlines() if line.startswith("0::")), None)
    if not rel:
        return None
    group = _CGROUP / rel.strip().lstrip("/")
    try:
        usage = next(int(line.split()[1])
                     for line in (group / "cpu.stat").read_text().splitlines()
                     if line.startswith("usage_usec "))
        memory = int((group / "memory.current").read_text())
        procs = (group / "cgroup.procs").read_text().split()
    except (OSError, ValueError, StopIteration, IndexError):
        return None
    try:
        memory += int((group / "memory.swap.current").read_text())
    except (OSError, ValueError):
        pass
    fds = 0
    for proc in procs:
        try:
            fds += len(os.listdir(_PROC / proc / "fd"))
        except OSError:
            pass
    return Measure(usage / 1e6, memory, fds, _started(pid))


def process_measure(pid: int) -> Measure | str:
    """psutil over process `pid` and its children: CPU times, resident memory (and swap
    where psutil gives it) and open fds, or on Windows open handles and no fds. A process
    that has ended is not measured, even while a handle on it keeps it listed on Windows
    (`moxi.proc.alive`)."""
    import psutil

    from ..proc import ProcId, alive

    try:
        main = psutil.Process(pid)
        procs = [main, *main.children(recursive=True)]
        started = main.create_time()
    except psutil.Error as exc:
        return f"process {pid}: {_describe(exc)}"
    if not alive(ProcId(pid, started)):
        return f"process {pid}: has ended"
    cpu = 0.0
    memory = opened = 0
    for proc in procs:
        try:
            with proc.oneshot():
                times = proc.cpu_times()
                cpu += times.user + times.system
                memory += proc.memory_info().rss
                opened += proc.num_handles() if _WINDOWS else proc.num_fds()
        except psutil.Error:
            continue
        try:
            memory += getattr(proc.memory_full_info(), "swap", 0)
        except (psutil.Error, OSError):
            pass
    if _WINDOWS:
        return Measure(cpu, memory, None, started, handles=opened)
    return Measure(cpu, memory, opened, started)


def _started(pid: int) -> float | None:
    try:
        import psutil

        return psutil.Process(pid).create_time()
    except Exception:  # noqa: BLE001
        return None


def _stamp(when: float) -> str:
    return time.strftime(  # noqa: MX7 -- a stored UTC stamp
        "%Y-%m-%dT%H:%M:%SZ", time.gmtime(when))


def _parse_stamp(text) -> float | None:
    import calendar

    if not isinstance(text, str):
        return None
    try:
        return float(calendar.timegm(time.strptime(text, "%Y-%m-%dT%H:%M:%SZ")))
    except ValueError:
        return None


# -- 13-15. the terminal record, units PATH and time -------------------------------------------

def _check_time(ctx: _Context) -> list[Row]:
    from .. import names

    return [time_row()] if ctx.wanted(names.HARNESS) else []


#: How the time row words where a zone or clock came from.
_FROM = {"setting": "set in {key}", "run": "from TZ in this command's environment",
         "machine": "from the machine", "fallback": "from the machine"}


def time_row() -> Row:
    """The doctor's time row: the zone and clock times are shown in, each with where it
    came from ("America/Chicago, from the machine (/etc/localtime links to it); 12-hour,
    from the locale en_US.UTF-8 in /etc/locale.conf"). It fails on a setting that can't
    be used, and warns on a zone or clock the machine named none of, on a `TZ` this
    command couldn't use, and on a macOS clock forced against its locale's."""
    from .. import names, times

    shown = times.read()
    zone = f"{shown.zone_name}, " + _FROM[shown.zone_source].format(key=times.ZONE_KEY)
    if shown.zone_note and shown.zone_source in ("machine", "fallback"):
        zone += f" ({shown.zone_note})"
    clock = f"{shown.clock}, " + _FROM[shown.clock_source].format(key=times.CLOCK_KEY)
    if shown.clock_note and shown.clock_source in ("machine", "fallback"):
        clock = f"{shown.clock}, from {shown.clock_note}"
    detail = f"{zone}; {clock}"
    if shown.problem:
        problem = ("The configured time zone is unknown"
                   if shown.problem.startswith(f"{times.ZONE_KEY} = ")
                   else "Moxi could not read its time settings")
        return Row(names.HARNESS, "time", "fail", f"{detail}: {shown.problem}",
                   shown.fix, problem=problem)
    warnings, faults, fixes = [], [], []
    command = None
    if shown.zone_source == times.FALLBACK:
        warnings.append("a fixed offset has no daylight saving, so a time can read an hour "
                        "off for half the year")
        faults.append("the time zone lacks daylight saving rules")
        fixes.append(f"Set a named time zone with moxi config set moxi {times.ZONE_KEY} "
                     f"<name> ({times.ZONE_FIX})")
    if shown.ignored_tz is not None:
        warnings.append(f"TZ={shown.ignored_tz} in this command's environment is not a zone "
                        "the zone database knows, so the settings hold")
        faults.append("TZ names an unknown time zone")
        fixes.append("Give TZ an IANA name such as America/Chicago, or unset it")
    if shown.clock_source == times.FALLBACK:
        warnings.append("the machine names no clock, so 24-hour")
        faults.append("the system gives no clock format")
        command = ["moxi", "config", "set", "moxi", times.CLOCK_KEY, "12-hour"]
        step = "Switch Moxi to 12-hour time"
        if fixes or shown.forced is not None:
            step += " with " + " ".join(command)
        fixes.append(f"{step}, or keep 24-hour time with moxi config set moxi {times.CLOCK_KEY} 24-hour")
    if shown.forced is not None:
        forced, of_locale = shown.forced
        warnings.append(f"the system forces {forced} while its locale prefers {of_locale}")
        faults.append("the system overrides its clock format")
        command = ["moxi", "config", "set", "moxi", times.CLOCK_KEY, forced]
        step = f"Set Moxi to use the system's {forced} clock"
        if fixes:
            step += " with " + " ".join(command)
        fixes.append(step)
    if warnings:
        if len(faults) > 2:
            problem = "Moxi could not confirm the time zone or clock format for this command"
        else:
            problem = " and ".join(faults)
        return Row(names.HARNESS, "time", "warn", f"{detail}; " + "; ".join(warnings),
                   problem=problem[:1].upper() + problem[1:],
                   fix_words=", then ".join(fix[:1].lower() + fix[1:] if i else fix
                                           for i, fix in enumerate(fixes)),
                   fix_command=command if len(fixes) == 1 else None)
    return Row(names.HARNESS, "time", "ok", detail)


def _check_memory_cap(ctx: _Context) -> list[Row]:
    from .. import _cap, memgate, names

    if not ctx.wanted(names.HARNESS):
        return []
    present = [found for found in ctx.scan if ctx.is_present(found.name)]
    return [*_cap.doctor_rows(fix=ctx.fix), *memgate.doctor_rows(present)]


# -- 17. the disk ------------------------------------------------------------------------------

#: The setting the disk row reads: the room, in GiB, a disk must keep.
DISK_KEY = "disk.min_free_gib"
#: The core's roots the disk row reads after the home folder, in the order it names one
#: when several are on one disk. The runtime root is left out: it is a small disk in
#: memory on most systems, and nothing kept is saved there.
DISK_ROOTS = ("data", "state", "cache", "config")
_GIB = 1024 ** 3


def _check_disk(ctx: _Context) -> list[Row]:
    from .. import names

    return [disk_row()] if ctx.wanted(names.HARNESS) else []


def disk_row(*, env: Mapping[str, str] | None = None,
             usage: Callable[[str], tuple] | None = None,
             device: Callable[[str], object] | None = None) -> Row:
    """The doctor's disk row: the room left on the disk that holds the home folder
    ("81.0 GiB of 641 GiB free on the disk of your home folder; no limit is set
    (disk.min_free_gib)"), or on the one with the least room when the core's data, state,
    cache or config root is on another. It fails once that room is under
    `disk.min_free_gib`, which is no limit while it is 0, and on a figure below 0; it
    warns when a disk can't be read and no disk it could read is under the limit.

    A folder that does not exist yet is read at its nearest existing parent. `usage`
    gives a path's `(total, used, free)` in bytes, as `shutil.disk_usage` does, and
    `device` what tells its disk from another, as `os.stat`'s `st_dev` does; tests pass
    their own."""
    import shutil

    from .. import config, names, paths

    usage = usage or shutil.disk_usage
    device = device or (lambda path: os.stat(path).st_dev)
    try:
        settings = config.load(names.HARNESS, config._core_schema(), env=env)
        limit = settings[DISK_KEY]
        if limit < 0:
            raise config.ConfigError(settings.file, DISK_KEY, f"is {limit:g}, below 0",
                                     "set it to 0 or more GiB")
    except config.ConfigError as exc:
        return Row(names.HARNESS, "disk", "fail", exc.problem if exc.key else str(exc),
                   exc.fix, problem="Moxi could not use its setting for the room a disk must keep")
    layout = paths.core()
    places: list[tuple[str, Callable[[], Path]]] = [
        ("your home folder", lambda: paths.home(env))]
    for kind in DISK_ROOTS:
        places.append((f"Moxi's {kind} folder",
                       lambda kind=kind: getattr(layout, f"{kind}_root")(env)))
    disks: dict[object, tuple[int, int, str]] = {}
    unread = []
    for label, place in places:
        try:
            at = _existing(place())
            key = device(str(at))
            if key not in disks:
                read = usage(str(at))
                disks[key] = (int(read[2]), int(read[0]), label)
        except (OSError, LookupError) as exc:
            unread.append(f"{label} ({_describe(exc)})")
    problem = "Moxi could not read how much room a disk has, so it can't tell when that disk runs low"
    if not disks:
        return Row(names.HARNESS, "disk", "warn",
                   "can't read the disk of " + "; of ".join(unread), problem=problem)
    free, total, label = min(disks.values(), key=lambda disk: disk[0])
    detail = (f"{free / _GIB:.1f} GiB of {total / _GIB:.0f} GiB free on the disk of "
              f"{label}")
    if limit > 0 and free < limit * _GIB:
        return Row(names.HARNESS, "disk", "fail",
                   f"{detail}, under your limit of {limit:g} GiB",
                   problem="The disk is running out of room. When it is full, Moxi can't "
                           "save messages, records or work",
                   fix_words=f"Free some space on it, or lower {DISK_KEY}")
    detail += f"; the limit is {limit:g} GiB" if limit > 0 else f"; no limit is set ({DISK_KEY})"
    if unread:
        return Row(names.HARNESS, "disk", "warn",
                   f"{detail}; can't read the disk of " + "; of ".join(unread),
                   problem=problem)
    return Row(names.HARNESS, "disk", "ok", detail)


def _existing(path: Path) -> Path:
    """`path`, or its nearest parent that exists."""
    for one in (path, *path.parents):
        if one.exists():
            return one
    return path


def _check_terminal(ctx: _Context) -> list[Row]:
    from .. import names

    return [terminal_row()] if ctx.wanted(names.HARNESS) else []


def _check_units_path(ctx: _Context) -> list[Row]:
    from .. import names

    row = units_path_row()
    return [row] if row is not None and ctx.wanted(names.HARNESS) else []


def units_path_row() -> Row | None:
    """Who gives this home's units their PATH, or why Moxi writes none."""
    from .. import units
    from ..terminal import RECORD_COMMAND
    from ..units import _backend

    try:
        impl = _backend.implementation()
    except NotImplementedError:
        return None
    if impl is None:
        return None
    source = impl.path_source()
    if source is not None and source.problem is None:
        detail = f"left to {source.source}"
        if impl.supervisor == "systemd":
            detail += ": units start with the user manager's PATH"
        return Row("moxi", "units PATH", "ok", detail)
    if source is not None:
        return Row(
            "moxi", "units PATH", "warn",
            f"{source.problem}; units keep the PATH line they have, and a unit written "
            "new gets none, until Moxi can read it",
            problem="Moxi could not read the system settings that supply PATH to background jobs",
            fix_words=f"Make {source.file} readable",
        )
    taken = units.recorded_path()
    if taken.value is not None:
        count = len(taken.value.split(":"))
        detail = (f"written into each unit from your terminal record: {count} "
                  f"{'folder' if count == 1 else 'folders'}")
        if taken.left_out:
            detail += "; left out: " + ", ".join(
                f"{entry} ({word})" for entry, word in taken.left_out)
        return Row("moxi", "units PATH", "ok", detail)
    default = ("launchd's default PATH" if impl.name == "launchd"
               else "the user manager's PATH")
    each = f"{units.write_fix('<module>')} for each module that has units"
    fixes = {
        "record": f"Record your PATH from your own terminal, then run {each}",
        "unreadable": ("Fix the record's permissions or remove it, then type "
                       f"{RECORD_COMMAND} in your own terminal"),
        "path": ("Give your terminal a PATH of full folder paths, then type "
                 f"{RECORD_COMMAND} there, then {each}"),
    }
    problems = {
        "record": "Background jobs use the system's PATH because there is no usable terminal record",
        "unreadable": "Background jobs use the system's PATH because the terminal record is unreadable",
        "path": "Background jobs use the system's PATH because the terminal record has no usable PATH",
    }
    return Row("moxi", "units PATH", "warn",
               f"no PATH is written into units, so they start with {default}: {taken.problem}",
               problem=problems[taken.case], fix_words=fixes[taken.case],
               fix_command=RECORD_COMMAND.split() if taken.case == "record" else None)


def terminal_row(*, keyboard: bool | None = None, view=None, run=None) -> Row:
    """The doctor's terminal record row: that a command typed here records (the record
    holds this run's environment), or the first thing that stops it, each with its step.

    It reads only: it places the record, compares it with what this run would record, and
    runs the `moxi` command's keyboard test (`keyboard`, for a test) and the walk (`view` and
    `run`, as `moxi.terminal.walk` takes them). A write the `moxi` command's record step
    tried and failed in this run (`moxi.terminal.last`) is named with its error; with no
    step in this run, a record that differs is checked for whether it could be written.
    A walk that finds Moxi or an agent, or can't decide, is a `warn`; a record that can't
    be read or written is a `fail`.
    """
    from .. import paths, terminal
    from ..terminal import _lines, _record, _walk

    name = "terminal record"

    def worded(problem: str, detail: str, step: str) -> Row:
        return Row("moxi", name, "warn", detail, problem=problem,
                   fix_words=step[:1].upper() + step[1:])

    def stopped(state: str, outcome, *, problem: str) -> Row:
        # The record step's own words, "<cause>; <step>", shared with its stderr line.
        cause, _, step = _record.row(outcome).rpartition("; ")
        return Row("moxi", name, state, cause, problem=problem,
                   fix_words=step[:1].upper() + step[1:])

    try:
        record = paths.terminal_record()
    except paths.NoAnchor as exc:
        return stopped("warn", _record.Outcome(_record.NO_PLACE, None, error=exc),
                       problem="Moxi could not find where to keep the terminal record")
    if terminal.anchor_set(os.environ):
        return worded("A test setting redirects the terminal record to another location",
                      *_lines.row_anchor_set(str(record)))
    if not (_record.keyboard() if keyboard is None else keyboard):
        return worded("Moxi could not record this terminal because its input is not a terminal",
                      _lines.NO_KEYBOARD[0],
                      f"Type {terminal.RECORD_COMMAND} in your own terminal without redirecting its input")
    found = _walk.walk(view, run)
    if isinstance(found, _walk.Evidence):
        problem = ("A command run by an agent cannot update the terminal record"
                   if found.kind == "E2" else "A terminal started by Moxi cannot update the terminal record")
        detail, _ = _lines.found_words(found)
        return worded(problem, detail, f"Type {terminal.RECORD_COMMAND} in your own terminal")
    if found is not None:
        if found.kind == _walk.N2:
            problem = "Moxi could not tell whether it started this tmux session"
        elif found.reason == _walk.CUT:
            problem = "The program that started this command ended, so Moxi cannot tell if a person typed it"
        elif found.reason == _walk.ENDED:
            problem = "Moxi could not check the terminal because a parent process ended"
        else:
            problem = "Moxi could not tell whether it started this terminal"
        return stopped("warn", _record.Outcome(_record.UNDECIDED, record, found),
                       problem=problem)
    held = _record.read(record)
    if isinstance(held, _record.Unreadable):
        return Row("moxi", name, "fail",
                   f"the record at {record} can't be read ({_record._reason(held.error)})",
                   problem="Moxi could not read the terminal record",
                   fix_words=f"Fix its permissions or remove it, then type {terminal.RECORD_COMMAND} "
                   "here")
    if isinstance(held, _record.Record) and held.env == _record.of():
        return Row("moxi", name, "ok", f"the record at {record} holds this terminal's "
                   "environment, so a page compares with it")
    last = terminal.last
    if last is not None and last.kind == _record.FAILED:
        return stopped("fail", last, problem="Moxi could not write the terminal record")
    if last is None and (error := _unwritable(record)) is not None:
        return stopped("fail", _record.Outcome(_record.FAILED, record, error=error),
                       problem="Moxi cannot write the terminal record")
    return Row("moxi", name, "warn",
               f"the record at {record} doesn't hold this terminal's environment, and "
               "this run made none: it wasn't started as the moxi command",
               problem="This terminal's settings are missing from the terminal record",
               fix_words="Record your settings by typing the command in this terminal",
               fix_command=terminal.RECORD_COMMAND.split())


def _unwritable(record: Path) -> OSError | None:
    """Why `record` can't be written in place, or None: the file, when it exists, and the
    nearest folder above it that exists must be writable by this account."""
    import errno

    from .. import files

    check_dir = record.parent
    while not check_dir.exists() and check_dir.parent != check_dir:
        check_dir = check_dir.parent
    for path in ((record,) if record.exists() else ()) + (check_dir,):
        if not files.writable(path):
            return PermissionError(errno.EACCES, f"{path}: {os.strerror(errno.EACCES)}")
    return None


# -- the command -------------------------------------------------------------------------------

def main(argv: list[str]) -> int:
    """`moxi doctor`. Exit 0 when no row is `fail`, else 1; 2 for a bad argument list."""
    import argparse
    import json

    from .. import names
    from . import clear

    parser = argparse.ArgumentParser(
        prog="moxi doctor",
        description="Check this environment's modules, settings, units, stores and "
                    "records. Module names restrict the rows to those modules; `moxi` "
                    "names the core's own rows. Exits 1 when a row fails.")
    parser.add_argument("modules", nargs="*", metavar="MODULE")
    parser.add_argument("--json", action="store_true", help="print the rows as one JSON list")
    parser.add_argument("--costs", action="store_true",
                        help="also measure each module's daemons against its BUDGETS")
    parser.add_argument("--clear", nargs=2, metavar=("MODULE", "KEY"),
                        help="remove the record KEY a program left for MODULE, and exit")
    parser.add_argument("--fix", action="store_true",
                        help="end each Moxi memory scope whose waiter is gone")
    args = parser.parse_args(argv)
    if args.clear is not None:
        if args.modules or args.json or args.costs or args.fix:
            parser.error("--clear takes a module and a key and nothing else")
        module, key = args.clear
        try:
            clear(module, key)
        except ValueError as exc:
            print(f"moxi: {exc}", file=sys.stderr)
            return 2
        print(f"{module}: record {key} cleared")
        return 0
    for name in args.modules:
        if not names.is_module_name(name):
            parser.error(f"{name!r} is not a module name")
    rows = run(args.modules or None, costs=args.costs, fix=args.fix)
    if args.json:
        print(json.dumps([as_json(row) for row in rows], indent=2))
    else:
        for row in rows:
            print(line(row))
    return 1 if any(row.state == "fail" for row in rows) else 0


def as_json(row: Row) -> dict:
    """One row as `moxi doctor --json` prints it: `needs`, `problem`, `fix_words` and
    `fix_command` only on a row that carries them; `fix` always, null when there is
    none."""
    out = row._asdict()
    for name in ("needs", "problem", "fix_words", "fix_command"):
        if out[name] is None:
            del out[name]
    return out


def line(row: Row) -> str:
    """One row as `moxi doctor` prints it: state, module, name, the problem when there is
    one that is not the detail itself, the detail, then the fix."""
    problem = f"  {row.problem}" if row.problem and row.problem != row.detail else ""
    text = f"{row.state:<4}  {row.module}  {row.name}{problem}  {row.detail}"
    return text + (f"  fix: {row.fix}" if row.fix else "")


__all__ = ["DOCTOR_SECONDS", "HEALTH_SECONDS", "Measure", "run", "health", "floor_ms",
           "terminal_row",
           "measure", "cgroup_measure", "process_measure", "idle_rate", "store_rows",
           "doctor_rows", "main", "as_json", "line"]
