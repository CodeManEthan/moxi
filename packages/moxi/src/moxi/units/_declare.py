"""A module's declared daemons and timers: the one read, and the checks they share.

`declarations(module)` is the only read of a module's merged declarations: `DAEMONS` and
`TIMERS` from its announcement and, when it names `UNITS_FROM`, what that target returns.
`plan`, the home move and `moxi config set`'s apply after a daemon switch all read through
it, so they never disagree on what a module declares.

The target is imported and called in a worker thread with `UNITS_FROM_SECONDS`. A target
that raises, overruns or returns anything but a table of `daemons` and `timers` raises
`DeclarationError`; a thread that overran is left to finish on its own (a daemon thread,
its result dropped). Each entry it returns is checked as an announcement's entry is, with
four forms allowed only here: `argv` in place of `command`, `cwd`, `enabled` and a timer
with no `switch`; a daemon's switch-form socket `start`, `slice` and `stop_command`, a
timer's `stop`, and a unit's `title`, `purpose` and `needed_by` need the module's
`ANNOUNCES` to read them, as in the announcement. An entry that fails, or whose name is also in `DAEMONS`
or `TIMERS`, is kept out of the merged tables and listed in `Declarations.rejected` with
the reason. So is a run-time entry that would share a systemd file name with another
unit (a daemon's socket unit for its k-th address is named for `<daemon>-<k>`): the
run-time one of the pair, or the one named `<daemon>-<k>` when both are run-time.
"""

from __future__ import annotations

import hashlib
import json
import threading
from collections.abc import Mapping
from types import MappingProxyType

from ._types import DeclarationError, Declarations

#: Seconds a `UNITS_FROM` target gets.
UNITS_FROM_SECONDS = 10.0

#: The declaration keys a switched timer's digest covers.
DIGEST_KEYS = ("command", "args", "argv", "cwd", "enabled", "every", "at", "days", "switch")

_KINDS = (("daemons", "daemon"), ("timers", "timer"))


def declarations(module: str, *, env: Mapping[str, str] | None = None) -> Declarations:
    """Module `module`'s merged declarations. Raises `DeclarationError` when its
    `UNITS_FROM` target raises, overruns or returns another type, and `ValueError` when
    the module is not present (absent or broken). `env` is accepted for the callers that
    read in another environment; the target runs in this process's own."""
    found = _found(module)
    return merge(found)


def merge(found) -> Declarations:
    """`declarations` for a module already loaded (`moxi.modules.Found`, present)."""
    module = found.name
    daemons = dict(found.daemons)
    timers = dict(found.timers)
    rejected: dict[tuple[str, str], str] = {}
    if found.units_from is not None:
        returned = call_units_from(module, found.units_from)
        from .. import modules

        declared = set(daemons) | set(timers)
        runtime: set[str] = set()
        seen: dict[str, str] = {}
        for key, kind in _KINDS:
            table = returned.get(key, {})
            for name, entry in table.items():
                where = f"UNITS_FROM ({found.units_from}) {kind} {name!r}"
                if not isinstance(name, str):
                    rejected[(kind, repr(name))] = f"{where}: a name is a string"
                    continue
                if name in declared:
                    rejected[(kind, name)] = (f"{where} has the name of a unit the "
                                              "announcement declares")
                    continue
                if name in seen:
                    rejected[(kind, name)] = (f"{where} is also returned as a "
                                              f"{seen[name]}")
                    rejected.setdefault((seen[name], name), rejected[(kind, name)])
                    (daemons if seen[name] == "daemon" else timers).pop(name, None)
                    continue
                seen[name] = kind
                try:
                    modules._unit(kind, name, entry, is_runtime=True, label=key)
                except modules._Bad as exc:
                    rejected[(kind, name)] = f"UNITS_FROM ({found.units_from}) {exc}"
                    continue
                problem = (modules.start_schema_problem(f"{key}[{name!r}]", entry,
                                                        found.announces)
                           or modules.daemon_slice_schema_problem(f"{key}[{name!r}]",
                                                                  entry, found.announces)
                           or modules.daemon_stop_command_schema_problem(
                               f"{key}[{name!r}]", entry, found.announces))
                if kind == "timer":
                    problem = modules.timer_stop_schema_problem(f"{key}[{name!r}]", entry,
                                                                found.announces)
                problem = problem or modules.words_schema_problem(
                    f"{key}[{name!r}]", kind, entry, found.announces)
                if problem:
                    rejected[(kind, name)] = f"UNITS_FROM ({found.units_from}) {problem}"
                    continue
                (daemons if kind == "daemon" else timers)[name] = modules._freeze(entry)
                runtime.add(name)
        _refuse_clashes(found, daemons, timers, runtime, rejected)
        merged_daemons = set(daemons) | {n for k, n in rejected if k == "daemon"}
        for key in sorted(found.health):
            if key not in merged_daemons:
                rejected[("health", key)] = (f"HEALTH names {key!r}, which is no daemon "
                                             "of DAEMONS or UNITS_FROM")
    return Declarations(module, MappingProxyType(daemons), MappingProxyType(timers),
                        MappingProxyType(rejected))


def _refuse_clashes(found, daemons: dict, timers: dict, runtime: set[str],
                    rejected: dict) -> None:
    """Keep out the run-time entry of each pair whose systemd files would share a name
    (`moxi.modules.stem_clashes`): the run-time one when the other is the
    announcement's, the one named `<daemon>-<k>` when both are run-time. One pair at a
    time, so an entry kept out takes its own pairs with it."""
    from .. import modules

    while True:
        for daemon, kind, other in modules.stem_clashes(daemons, timers):
            if daemon in runtime or other in runtime:
                break
        else:
            return
        if other in runtime:
            drop, drop_kind = other, kind
        else:
            drop, drop_kind = daemon, "daemon"
        (daemons if drop_kind == "daemon" else timers).pop(drop)
        runtime.discard(drop)
        rejected[(drop_kind, drop)] = (f"UNITS_FROM ({found.units_from}) "
                                       + modules.clash_line(daemon, kind, other))


def call_units_from(module: str, target: str) -> Mapping:
    """Import and call `target` in a worker thread; the table it returned, or
    `DeclarationError`."""
    box: list = []

    def run():
        try:
            box.append(("ok", _call(target)))
        except BaseException as exc:  # the thread's whole outcome goes back to the caller
            box.append(("raised", exc))

    seconds = UNITS_FROM_SECONDS
    thread = threading.Thread(target=run, name=f"moxi-units-from-{module}", daemon=True)
    thread.start()
    thread.join(seconds)
    if not box:
        raise DeclarationError(module, f"did not finish in {seconds:g} s")
    outcome, value = box[0]
    if outcome == "raised":
        text = str(value).strip().splitlines()
        raise DeclarationError(module, f"{type(value).__name__}: {text[0]}" if text
                               else type(value).__name__)
    if not isinstance(value, Mapping):
        raise DeclarationError(module, f"returned {type(value).__name__}, not a table of "
                                       "daemons and timers")
    extra = sorted(str(k) for k in value if k not in ("daemons", "timers"))
    if extra:
        raise DeclarationError(module, f"returned the key {extra[0]!r}; the keys are "
                                       "daemons and timers")
    for key, _ in _KINDS:
        if key in value and not isinstance(value[key], Mapping):
            raise DeclarationError(module, f"returned {key} as "
                                           f"{type(value[key]).__name__}, not a table")
    return value


def _call(target: str):
    import importlib

    module_name, _, fn = target.partition(":")
    return getattr(importlib.import_module(module_name), fn)()


def _found(module: str):
    from .. import modules

    found = modules.load(module)
    if found.state != modules.PRESENT:
        raise ValueError(f"{module} is {found.state}" + (f": {found.reason}"
                                                         if found.reason else ""))
    return found


# -- digests ---------------------------------------------------------------------------------

def digest(entry: Mapping) -> str:
    """A timer declaration's digest: the sha256 of the canonical JSON of the keys in
    `DIGEST_KEYS` the entry sets (a key it leaves out is left out)."""
    body = {k: _plain(entry[k]) for k in DIGEST_KEYS if k in entry}
    text = json.dumps(body, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _plain(value):
    if isinstance(value, Mapping):
        return {k: _plain(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_plain(v) for v in value]
    return value


# -- switches --------------------------------------------------------------------------------

def switch_value(module: str, schema, key: str, env: Mapping[str, str] | None) -> bool:
    """A switch's value as `moxi.config` reads it. Raises `moxi.config.ConfigError`."""
    from .. import config

    return bool(config.load(module, schema, env=env)[key])


def is_switch_of(key: str, switch: str) -> bool:
    """True when setting `key` (as `moxi config set` names it) sets `switch`: the same
    name, or `key` is the switch table that `switch` is an entry of."""
    return switch == key or switch.rpartition(".")[0] == key
