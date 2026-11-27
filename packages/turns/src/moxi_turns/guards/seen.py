"""The record of the last guard table, and the stand-ins: what a hook refuses when a guard
that is on can't check a call.

Until the endpoint hands the Claude runner a table, the runner can't ask any guard, so it
refuses the calls one of three guards could refuse, but only for the guards the record
says are on. The record is `STATE/turns/guards-seen.json`:

    {"at": <seconds since the epoch>, "removal": bool, "no_nested_agents": bool,
     "ask_step": bool}

Its three facts say what is configured on, never what loaded (`facts`):

- `removal`: the removal guard (`turns.removal`) is on, by its switch or `guards.run`;
- `no_nested_agents`: the no-nested-agents guard (`turns.no-nested-agents`) is on;
- `ask_step`: a guard that is on and loaded runs at the ask step. turns ships no guard for
  a permission prompt in a bypass session; a user's own ask-step guard is what refuses
  one, so an ask-step guard stands for it.

When turns' own guards don't load and the list doesn't name one of the two, its switch,
read straight from turns' config, says whether it is on. Where what is configured can't
be told (the guard's switch doesn't read and the list doesn't name it, another module's
guards don't load, or a guard that is on didn't load so its step is unknown), the fact
keeps the last record's value, true with no record. So a
failure never turns a fact from true to false; only a guard configured off does. A config
that doesn't read writes no record, and the facts are then the last record's, all three
true with no record.

A fact is **backed** when every guard that is on and does or may stand for it loaded. A
hook applies a fact's **stand-in** exactly when the fact is true and not backed
(`stand_in`): when turns' config didn't read, or when such a guard didn't load (its
module or file didn't load, or its match doesn't compile). A stand-in is the guard's cover
rule as an entry that refuses with no judge (`stand_ins`): removal's on a shell call
whose `command` matches `REMOVAL_MATCH`, no-nested-agents' on a subagent's spawn. The ask
step's has no entry: an entry can't match an ask's permission mode, so the Claude runner
applies its own copy of that rule.

The record holds no entry's text. It is written whole through a temp file beside it, so a
reader sees the old record or the new one; when processes write it at once the last write
wins, and they read one machine's config, so they agree. The Claude endpoint writes it at
each table, a Codex host at attach and each `ready`, and the guards-only ping
(`guards_ping`) when its facts differ from the record's, each when its config read.

The runner finds the record through `MOXI_TURNS_GUARDS_SEEN`, which a launch names
(`launch_additions`), else through `guards_seen` in `endpoint.json`, which turns' setup
writes. The runner never writes it.
"""

from __future__ import annotations

import json
import logging
import time
from collections.abc import Mapping
from pathlib import Path
from typing import Any

log = logging.getLogger("moxi.turns.guards")

#: The variable a launch names the record's path in, for the runner.
GUARDS_SEEN_ENV = "MOXI_TURNS_GUARDS_SEEN"
#: The store's name in `STORES`, and its file under turns' state directory.
STORE = "guards-seen"
FILE = "guards-seen.json"
#: The record's three facts, in order.
FACTS = ("removal", "no_nested_agents", "ask_step")
#: The table ids of the two shipped guards the record names.
REMOVAL_ID = "turns.removal"
NO_NESTED_AGENTS_ID = "turns.no-nested-agents"


def record_path(env: Mapping[str, str] | None = None) -> Path:
    """`STATE/turns/guards-seen.json`, from `moxi.paths` (`env`, default the process's)."""
    from moxi.paths import Layout

    from ..config import MODULE

    return Layout(MODULE).state_dir(env) / FILE


#: A stand-in entry's id: `stand-in:<fact>`.
STAND_IN_PREFIX = "stand-in:"
#: Each fact's stand-in reason: the guard table or this guard didn't load, and what to do.
STAND_IN_REASONS = {
    "removal": "turns' guard table, or its removal guard, didn't load, so the removal guard "
               "can't check this command; nothing ran. Remove files with literal paths once "
               "guards load, or ask the person.",
    "no_nested_agents": "turns' guard table, or its no-nested-agents guard, didn't load, so "
                        "the no-nested-agents guard can't check this call; nothing ran. "
                        "Finish what you can, then report to your parent agent what else "
                        "needs doing.",
    "ask_step": "turns' guard table, or a guard that checks permission prompts, didn't load, "
                "so no guard can check this permission prompt, and in a bypass session "
                "nobody is there to answer it; it was refused. Try again once guards load, "
                "or do it another way.",
}
#: The guard each of the first two facts stands for.
FACT_IDS = {"removal": REMOVAL_ID, "no_nested_agents": NO_NESTED_AGENTS_ID}
#: The problem kinds that mean a guard that is on did not load.
_UNLOADED = ("load", "shape", "missing")
#: The problem kinds that mean a guard's switch or `sessions` answer can't be read.
_UNREAD = ("switch", "sessions")


def _shipped_steps() -> dict[str, str]:
    from . import GUARDS

    return {f"turns.{g.name}": g.step for g in GUARDS}


def _compiles(on) -> bool:
    import re

    from . import compile_match

    try:
        compile_match(on.guard)
    except re.error:
        return False
    return True


def _own_switch(gid: str, env: Mapping[str, str] | None) -> bool | None:
    """turns' own switch for shipped guard `gid`, read from turns' config in `env`; None
    when it doesn't read."""
    from . import GUARDS, read_switch
    from ..config import MODULE

    g = next((g for g in GUARDS if f"turns.{g.name}" == gid), None)
    if g is None or g.switch is None:
        return None
    value, why = read_switch(MODULE, g.switch, env=env)
    return None if why is not None else value


def _standing(loaded, *, config_ok: bool, env: Mapping[str, str] | None = None
              ) -> dict[str, tuple[bool | None, bool]]:
    """Per fact, `(value, backed)` as `loaded` says it: `value` True or False when what is
    configured is known, None when it can't be told (the last record's value then
    stands). When turns' own guards didn't load and the list doesn't name one, its
    switch, read from turns' config in `env`, says whether it is on."""
    if not config_ok or loaded is None:
        return dict.fromkeys(FACTS, (None, False))
    problems = tuple(getattr(loaded, "problems", ()) or ())
    on = tuple(getattr(loaded, "on", ()) or ())
    off = {f.id: f for f in (getattr(loaded, "off", ()) or ())}
    shipped = _shipped_steps()
    from . import is_file_entry

    # A module or custom file whose guards (or one of its rows) didn't load: which of
    # its guards are on, and at which step, can't be told.
    module_failed = {p.id for p in problems if p.kind == "load" and not p.on
                     and ("." not in p.id or is_file_entry(p.id))}
    out: dict[str, tuple[bool | None, bool]] = {}
    for fact, gid in FACT_IDS.items():
        mine = [p for p in problems if p.id == gid]
        hit = next((o for o in on if o.id == gid), None)
        if hit is not None:
            out[fact] = (True, _compiles(hit))
        elif any(p.on and p.kind in _UNLOADED for p in mine):
            out[fact] = (True, False)
        elif any(p.kind in _UNREAD for p in mine):
            out[fact] = (None, False)
        elif gid.partition(".")[0] in module_failed:
            out[fact] = (_own_switch(gid, env), False)
        else:
            out[fact] = (False, True)
    asks = [o for o in on if o.guard.step == "ask"]
    unknown = bool(module_failed) or any(
        p.on and p.kind in _UNLOADED and shipped.get(p.id, "ask") == "ask" for p in problems
    ) or any(p.kind in _UNREAD and p.id in off and off[p.id].guard.step == "ask"
             for p in problems)
    backed = not unknown and all(_compiles(o) for o in asks)
    out["ask_step"] = (True if asks else None if unknown else False, backed)
    return out


def facts(loaded, last: Mapping[str, Any] | None, *, config_ok: bool,
          env: Mapping[str, str] | None = None) -> dict[str, bool]:
    """The three facts, from the loader's `Loaded` and whether turns' config read
    (`config_ok`); where what is configured can't be told, `last`'s value (a record, or
    None), true with no record. `env` is where turns' config is read when its own guards
    didn't load."""
    out = {}
    for fact, (value, _backed) in _standing(loaded, config_ok=config_ok, env=env).items():
        if value is None:
            kept = last.get(fact) if isinstance(last, Mapping) else None
            value = kept if isinstance(kept, bool) else True
        out[fact] = value
    return out


def stand_in(the_facts: Mapping[str, bool], loaded, *, config_ok: bool) -> list[str]:
    """The facts whose stand-ins apply, in `FACTS` order: those true and not backed."""
    standing = _standing(loaded, config_ok=config_ok)
    return [f for f in FACTS if the_facts.get(f) and not standing[f][1]]


def stand_ins(the_facts: Mapping[str, bool], loaded, harness: str, *,
              config_ok: bool) -> list:
    """The stand-in entries (`guards.run.Entry`) a hook on `harness` applies: one per fact
    in `stand_in` with a cover rule there, in `FACTS` order. Each refuses with no judge
    and `STAND_IN_REASONS`, at `on_error = "deny"`. The ask step's fact has none."""
    from . import GUARDS
    from .run import Entry

    by_id = {f"turns.{g.name}": g for g in GUARDS}
    out = []
    for fact in stand_in(the_facts, loaded, config_ok=config_ok):
        gid = FACT_IDS.get(fact)
        g = by_id.get(gid) if gid else None
        if g is None or not g.patterns(harness):
            continue
        out.append(Entry.of(STAND_IN_PREFIX + fact, {
            "calls": g.patterns(harness), "who": g.who, "match": g.match,
            "match_flags": g.match_flags, "judge": False, "deny": STAND_IN_REASONS[fact],
            "on_error": "deny", "deadline_ms": 1, "step": "call"}))
    return out


def write_record(the_facts: Mapping[str, bool], *, path: Path | None = None,
                 now: float | None = None) -> Path:
    """Write the record of `the_facts` (`facts`'s answer) whole, at `path` (default
    `record_path()`). Returns the path; raises `OSError` when it can't be written."""
    from moxi import files

    path = record_path() if path is None else Path(path)
    record = {"at": time.time() if now is None else now,
              **{f: bool(the_facts.get(f)) for f in FACTS}}
    files.atomic_write(path, json.dumps(record) + "\n", mode=0o644)
    return path


def read_record(path: Path | None = None) -> dict[str, Any] | None:
    """The record at `path` (default `record_path()`), or None when it is missing, not
    JSON, or lacks one of the three facts as a bool."""
    path = record_path() if path is None else Path(path)
    try:
        data = json.loads(path.read_text("utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict) or not all(isinstance(data.get(k), bool) for k in FACTS):
        return None
    return data


__all__ = ["GUARDS_SEEN_ENV", "STORE", "FILE", "FACTS", "REMOVAL_ID", "NO_NESTED_AGENTS_ID",
           "STAND_IN_PREFIX", "STAND_IN_REASONS", "FACT_IDS", "record_path", "facts",
           "stand_in", "stand_ins", "write_record", "read_record"]
