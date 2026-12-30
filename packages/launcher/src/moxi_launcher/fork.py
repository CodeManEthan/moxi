"""`moxi launcher fork`: a new session that starts from a copy of another session's
conversation.

    fork(session_id)       # fork SESSION_ID [--target headless|slot|terminal] [--slot N]

**A fork is a replay of the launch row of the session it forks** (`api.ReplayRequest`
with `fork_of`), which may be live: that is the point, and the session forked goes on as
it was. Claude Code gets `--resume <id> --fork-session` beside the session id the launcher
mints for the fork; turns' hosts get `--fork <session id>`, which forks the session
where `--resume` resumes it. What the fork copies is each catalog row's `fork` class
(`catalog.forked`): the rows that shape the request the harness sends are copied as the
parent ran them, since a fork that sends another prefix misses the parent's prompt cache;
the fork drops the parent's name, first turn and lifecycle settings. The launcher
composes the fork's own rows again. A fork made by hand takes `warn_at` and
`recycle_at_limit` from `[defaults]` when set there. Its own `--warn-at` wins. If the fork
can't relaunch itself, it leaves a default relaunch out and says why. A fork has no start
posture and no preset, and a headless fork may carry its own brief. A fork made by hand
of a session with a comms name takes a name of its own, the session's with `-fork-` and
a tag of its request id (`api._fork_name`), so the children it keeps start as in any
session; a child's fork
takes one only when a child its own preset turns on reports to it, so the report has a
name to reach. Its row records `fork_of`, the session id it
copies, which makes its launch kind `fork`.

**Its model** is the one the session forked runs, so the fork shares its prompt cache: the
row's model when the row names one, else the model pin a relaunch takes (`pin.choose`),
the model the session's transcript last used, since a session whose row names no model
may run another (after `/model`, or after a pinned relaunch). As a relaunch's, the pin is
the fork's model and a `model-pin` event on its row, never a value in the row, and when
nothing can be read the fork runs the harness's default model.

**Its environment** is built as a replay's, from the parent row's recorded base and the
launcher's settings, never from the process that asked for the fork, so the comms name
and claim socket of the session it copies never reach it. A caller of `api.fork` may add
`stamps`, variables set on the fork after the scrub. Each must be one a module owns and
lists in its `SESSION_ENV`; its own prefix (`MOXI_<MODULE>_`) says which module owns it.
The launcher's and turns' are refused, since the launch stamps those itself, and so is
comms' stamp of the operator, which no session may hold (`stamp_refusal`).

**Where it runs** is the verb's own choice, `target`: this terminal (the default), a
slot, `slot` naming one (the lowest free one when unset), or a headless Claude launch.
On Linux and macOS a fork into this terminal does not return: the process becomes the
harness.

**A Pi fork** names its parent by its absolute session file, never by id: the
`record_path` the parent's newest ready recorded for that session id
(`listen_ready.recorded_path`). Before it launches, it waits up to `PARENT_FILE_WAIT_S`
for that file to hold a readable header and at least one whole user or assistant message
(`parent_ready`, through sessions' Pi reader; a line cut mid-write is not one). With no
row-named model, its model is the parent file's newest request's, as `provider/model`
(`pi_model`); none read runs Pi's default.

It is refused, with nothing written, when:

- no launch holds the id (`not-launched`);
- the launch has no session id (`no-session-id`): a host launch made without turns'
  host never learned its session id;
- its harness is no longer one the launcher launches (`not-catalogued`);
- its harness's traits don't let the launcher fork its sessions (`catalog.traits`,
  `fork`): `plain-harness` for a plain one, whose sessions the launcher doesn't know,
  `harness-not-reached` for any other;
- it is a Codex session and turns' Codex host can't start here (`not-yet`), or the host
  found has no `--fork` (`not-yet`, naming the turns version it needs);
- a stamp is not one a module owns and lists, or is the launcher's or turns'
  (`bad-value`).
- it is a Pi session whose parent's ready recorded no session file (`no-record-file`), or
  whose file holds no conversation within `PARENT_FILE_WAIT_S` (`no-parent-file`).

The new session's id is printed once the launch knows it: at once for Claude Code, whose
id is minted, and for a host fork into a slot once its host is ready.

**A child session** is a fork a child preset fired (`firing.launch_child`): `start`
with `child`, an `api.ChildMark`, gives it the child preset's rows, its session name,
turns' report duty among its stamps, and a brief as its first turn, and its row records
`child_of`, `child` and `lifetime`, and the children its own preset turns on under
`children` in place of its parent's. A caller's child launched with no parent records
`child` alone. Either mark makes the row a child launch (`child_launch`): park leaves
it running, crash discovery settles its slot and restore drops its entry, so its slot is
never reserved for it and it is never brought back.
"""

from __future__ import annotations

import os
import re
import sqlite3
import time
import uuid
from collections.abc import Callable, Mapping
from typing import Any

from moxi import exit as codes
from moxi import modules as moxi_modules
from moxi import names as moxi_names

from . import catalog, first, listen_ready, pin, relaunch, store
from .target import NotLaunched

Refused = relaunch.Refused
Result = relaunch.Result
#: The targets a fork runs in.
TARGETS = ("terminal", "slot", "headless")
#: The first turns whose Codex host takes `--fork`.
CODEX_FORK_TURNS = "0.2.6"
#: The modules whose variables a fork's caller may not stamp: the launch stamps them
#: itself.
UNSTAMPED = ("launcher", "turns")
#: Variables a module lists in its `SESSION_ENV` so that every launch removes them, which
#: no caller may stamp either: name to what it is.
NEVER_STAMPED = {
    "MOXI_COMMS_OPERATOR": "the operator's own stamp, which no session holds",
}
#: The longest a Pi fork waits for its parent's session file to hold a conversation, in
#: seconds, and how often it looks.
PARENT_FILE_WAIT_S = 30.0
PARENT_FILE_STEP_S = 0.2
#: The sessions interface whose Pi reader a Pi fork reads its parent's file through.
SESSIONS_PI_INTERFACE = 8
#: The record kinds that count as a conversation in a Pi session file.
CONVERSATION_KINDS = ("message/user", "message/assistant")


def child_launch(row: store.LaunchRow | None) -> bool:
    """Whether `row` launched a child session: one of a parent (`child_of` set) or a
    caller's child with no parent (`child` alone). Either ends on its own or with its
    parent, and is never brought back."""
    return row is not None and bool(row.child_of or row.child)


def fork(session_id: str, *, target: str = "terminal", slot: int | str | None = None,
         stamps: Mapping[str, str] | None = None, request_id: str | None = None,
         brief: str | None = None, brief_file: str | None = None,
         handoff_to: str | None = None, warn_at: str | None = None,
         wall_clock_s: int | None = None,
         caller_env: Mapping[str, str] | None = None,
         launch: Callable[..., Any] | None = None,
         warn: Callable[[str], None] | None = None,
         conn: sqlite3.Connection | None = None, sessions: Any = pin.LOOK) -> Result:
    """Fork the session `session_id`, and say what the launch did: its lines and its
    data (`outcome` `forked` or `failed`, the new `session_id`, `fork_of` and the
    launch's own fields). Raises a refusal with nothing written."""
    result, parent = start(session_id, target=target, slot=slot, stamps=stamps,
                           request_id=request_id, caller_env=caller_env, launch=launch,
                           warn=warn, conn=conn, sessions=sessions, brief=brief,
                           brief_file=brief_file, handoff_to=handoff_to,
                           warn_at=warn_at, wall_clock_s=wall_clock_s)
    lines = (result.line,)
    if result.outcome is not None and result.outcome.line() != result.line:
        lines += (result.outcome.line(),)
    if result.session_id:
        lines += (f"session {result.session_id}, a fork of session {parent}",)
    return Result(result.exit_code, lines, data={
        "outcome": "forked" if result.exit_code == codes.OK else "failed",
        "state": result.state, "reason": result.reason, "request_id": result.request_id,
        "session_id": result.session_id, "fork_of": parent, "target": result.target,
        "slot": result.slot, "slot_made": bool(getattr(result, "slot_made", False)),
        "duplicate": result.duplicate})


def start(session_id: str, *, target: str = "terminal",
          slot: int | str | None = None, stamps: Mapping[str, str] | None = None,
          request_id: str | None = None, caller_env: Mapping[str, str] | None = None,
          launch: Callable[..., Any] | None = None,
          warn: Callable[[str], None] | None = None,
          conn: sqlite3.Connection | None = None,
          sessions: Any = pin.LOOK, child: Any = None,
          brief: str | None = None, brief_file: str | None = None,
          handoff_to: str | None = None, warn_at: str | None = None,
          wall_clock_s: int | None = None) -> tuple[Any, str]:
    """Launch the fork of `session_id`; return the launch's `api.LaunchResult`, with the
    new session's id once the launch log knows it, and the id of the session forked (the
    one its launch was last known by). Raises a refusal with nothing written. `launch`
    stands in for `api.launch`, `sessions` for sessions' API, which the model pin reads
    through (None: not installed). `child` (`api.ChildMark`) makes the fork a child
    session, whose first turn is `brief`."""
    from . import api

    if target not in TARGETS:
        raise catalog.BadValue("target", f"a fork runs in this terminal, a slot or "
                                         f"headless, not {target}",
                               "fork it with --target terminal, slot or headless")
    if slot is not None and target != "slot":
        raise catalog.BadValue("slot", f"slot {slot} is named, but the fork's target is "
                                       f"{target} and only a slot launch takes a slot",
                               "fork it with --target slot, or name no slot")
    env = dict(os.environ if caller_env is None else caller_env)
    with relaunch._store(conn) as c:
        row = store.resolve(c, session_id)
        if row is None:
            raise NotLaunched()
        parent = row.newest_session_id or row.session_id
        refused = refusal(row, parent)
        if refused is not None:
            raise refused
        if target == "headless" and row.harness != "claude":
            raise api.ReuseRefused(
                "target", "a headless fork is available only for Claude Code",
                "fork it into a terminal or slot, or start fresh")
        path = None
        if row.harness == "pi":
            path = listen_ready.recorded_path(c, row.request_id, str(parent))
            if path is None:
                raise Refused("no-record-file", f"session {parent} has recorded no Pi "
                                                "session file to fork",
                              "the parent has not started a Pi session yet")
    if row.harness == "pi":
        chosen = _pi_parent(row, str(parent), path, sessions)
    else:
        chosen = pin.choose(row, parent, sessions=sessions, env=env)
    request = api.ReplayRequest(row, fork_of=parent, target=target, slot=slot,
                                model_pin=chosen.model if chosen.pinned else None,
                                stamps=dict(stamps or {}),
                                request_id=request_id or str(uuid.uuid4()),
                                actor=first.actor(env), child=child,
                                brief=brief, brief_file=brief_file,
                                handoff_to=handoff_to, warn_at=warn_at,
                                wall_clock_s=wall_clock_s)
    result = (launch or api.launch)(request, env=caller_env, warn=warn)
    if result.session_id is None and not result.duplicate:
        result = _learned(result, conn)
    return result, str(parent)


def refusal(row: store.LaunchRow, session_id: str | None) -> catalog.Refused | None:
    """The refusal a fork of `row`'s session meets, or None."""
    if row.harness not in catalog.HARNESSES:
        return Refused("not-catalogued", f"the launcher no longer launches {row.harness}",
                       f"fork it with {row.harness} itself")
    if not catalog.traits(row.harness).fork:
        return catalog.not_reached(row.harness, "fork")
    if not session_id:
        return Refused("no-session-id", f"launch {row.request_id} has no session id to "
                                        "fork",
                       f"a {row.harness} launch made without turns' host never "
                       f"learned its session id")
    return None


def recorded_file(session_id: str, *, conn: sqlite3.Connection | None = None
                  ) -> str | None:
    """The session file the launch holding `session_id` recorded for it at its newest
    ready; None when no launch holds it, none was recorded or the launch log can't be
    read."""
    try:
        with relaunch._store(conn) as c:
            row = store.resolve(c, session_id)
            return (None if row is None
                    else listen_ready.recorded_path(c, row.request_id, session_id))
    except (NotLaunched, store.Busy, sqlite3.Error):
        return None


def parent_ready(path: str, reader: Any) -> bool:
    """Whether the Pi session file `path` holds a readable header and at least one whole
    user or assistant message, read through sessions' Pi reader `reader`."""
    try:
        head, records = reader.conversation(path)
    except (OSError, ValueError):
        return False
    return head.unreadable is None and any(
        getattr(record, "raw_kind", None) in CONVERSATION_KINDS for record in records)


def wait_parent(path: str, reader: Any, *, wait_s: float = PARENT_FILE_WAIT_S,
                step_s: float = PARENT_FILE_STEP_S,
                clock: Callable[[], float] = time.monotonic,
                sleep: Callable[[float], None] = time.sleep) -> None:
    """Wait until `path` holds a conversation (`parent_ready`); past `wait_s` refuse
    `no-parent-file`."""
    deadline = clock() + wait_s
    while not parent_ready(path, reader):
        if clock() >= deadline:
            raise Refused("no-parent-file", f"the parent's session file {path} holds no "
                                            "conversation yet",
                          "fire the child once its first prompt is under way")
        sleep(step_s)


def pi_model(path: str, reader: Any) -> str | None:
    """The model of the newest request in the Pi session file `path` that names one, as
    `provider/model` when it names its provider; None when none does or it can't be
    read."""
    try:
        _head, records = reader.conversation(path)
    except (OSError, ValueError):
        return None
    for record in reversed(records):
        if getattr(record, "kind", None) != "request":
            continue
        model, provider = getattr(record, "model", None), getattr(record, "provider", None)
        if isinstance(model, str) and model:
            if isinstance(provider, str) and provider and not model.startswith(
                    f"{provider}/"):
                return f"{provider}/{model}"
            return model
    return None


def _pi_reader(sessions: Any) -> Any:
    """sessions' Pi reader: `sessions.pi` of the api given, else of the installed
    sessions' interface `SESSIONS_PI_INTERFACE`; None when it can't be had."""
    if sessions is pin.LOOK:
        if not moxi_modules.available("sessions"):
            return None
        found = moxi_modules.load("sessions", interface=SESSIONS_PI_INTERFACE)
        sessions = found.api if found.ok else None
    return getattr(sessions, "pi", None) if sessions is not None else None


def _pi_parent(row: store.LaunchRow, parent: str, path: str | None,
               sessions: Any) -> pin.Pin:
    """Wait for a Pi parent's file at `path` and choose the fork's model: the row's, else
    the file's newest (`pi_model`)."""
    assert path is not None
    reader = _pi_reader(sessions)
    if reader is None:
        raise Refused("no-parent-file", f"sessions' Pi reader is not installed, so the "
                                        f"parent's session file {path} can't be read",
                      "install moxi-sessions, then fork again")
    wait_parent(path, reader)
    named = row.values.get("model")
    if isinstance(named, str) and named:
        return pin.Pin(named, pin.ROW)
    model = pi_model(path, reader)
    if model is None:
        return pin.default(pin.NO_MODEL_LINE)
    if not pin.shaped(model):
        return pin.default(pin.BAD_ID, model)
    return pin.Pin(model, pin.PINNED, model)


def stamp_refusal(stamps: Mapping[str, str]) -> catalog.BadValue | None:
    """The refusal the fork's `stamps` meet, or None. Each name must be listed in the
    `SESSION_ENV` of the module its prefix names (a key ending in `_` lists every name
    under it), that module must be present, and it must not be the launcher or turns. A
    name in `NEVER_STAMPED` is refused though its module lists it."""
    for name in sorted(stamps):
        if name in NEVER_STAMPED:
            return catalog.BadValue("stamps", f"{name} is {NEVER_STAMPED[name]}",
                                    "leave it out of the stamps")
        stamper = next((module for module in UNSTAMPED
                        if name.startswith(moxi_names.env_prefix(module))), None)
        if stamper is not None:
            return catalog.BadValue("stamps", f"{name} is {stamper}'s, which the launch "
                                              "stamps itself",
                                    "leave it out of the stamps")
        owner = _owner(name)
        if owner is None:
            return catalog.BadValue("stamps", f"{name} is no module's variable",
                                    "stamp only a variable your module lists in its "
                                    "SESSION_ENV")
        listed = moxi_modules.load(owner)
        if not listed.ok or not _lists(listed.session_env, name):
            return catalog.BadValue("stamps", f"{name} is not in {owner}'s SESSION_ENV",
                                    f"list it in {owner}'s SESSION_ENV, or leave it out "
                                    "of the stamps")
    return None


def host_refusal(harness: str) -> catalog.Refused | None:
    """The refusal a fork of a `harness` session meets for the turns installed here, or
    None: a Codex fork needs turns' Codex host to take `--fork`, which turns
    `CODEX_FORK_TURNS` added. Without turns the composer refuses the fork itself."""
    from .compose import NotYet

    if harness != "codex":
        return None
    found = moxi_modules.load("turns")
    if not found.ok or not found.version:
        return None
    if _release(found.version) >= _release(CODEX_FORK_TURNS):
        return None
    return NotYet("fork", f"turns' Codex host here is moxi-turns {found.version}, which "
                          f"has no --fork; a Codex fork needs moxi-turns "
                          f"{CODEX_FORK_TURNS} or newer",
                  f"upgrade moxi-turns to {CODEX_FORK_TURNS} or newer")


def _release(version: str) -> tuple[int, ...]:
    """The release numbers `version` starts with: (0, 2, 5) for `0.2.5.dev1`."""
    found = re.match(r"\d+(?:\.\d+)*", version)
    return tuple(int(part) for part in found.group().split(".")) if found else ()


def _owner(name: str) -> str | None:
    """The installed module whose prefix `name` carries, the longest one when two do."""
    owners = [entry.name for entry in moxi_modules.installed()
              if moxi_names.is_module_name(entry.name)
              and name.startswith(moxi_names.env_prefix(entry.name))]
    return max(owners, key=len) if owners else None


def _lists(session_env: Mapping[str, str], name: str) -> bool:
    return any(key == name or (key.endswith("_") and name.startswith(key))
               for key in session_env)


def _learned(result: Any, conn: sqlite3.Connection | None) -> Any:
    """`result` with the session id its launch has learned since it started (a host
    session's, once its host is ready), when the launch log holds one."""
    import dataclasses

    try:
        with relaunch._store(conn) as c:
            row = store.get(c, result.request_id)
    except (NotLaunched, store.Busy):
        return result
    if row is None or not row.session_id:
        return result
    return dataclasses.replace(result, session_id=row.session_id)


__all__ = ["CODEX_FORK_TURNS", "CONVERSATION_KINDS", "PARENT_FILE_STEP_S",
           "PARENT_FILE_WAIT_S", "Refused", "Result", "SESSIONS_PI_INTERFACE", "TARGETS",
           "UNSTAMPED", "child_launch", "fork", "host_refusal", "parent_ready", "pi_model",
           "recorded_file", "refusal", "stamp_refusal", "start", "wait_parent"]
