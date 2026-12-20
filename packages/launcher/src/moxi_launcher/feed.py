"""A per-parent, per-child feed into a reporting child's running turn.

The prompt listener, the by-name child command and the parent's reply listeners append
short entries under one feed lock. A detached feeder owns a second lock for its life,
steers entries into an open child, waits out an in-flight report, and starts a new firing
only after the preceding invocation has ended. Reply entries never start a child.

Every ask of a child that lives until its report goes through the feed, whatever its
`refire`. Under `refire = "replace"` the prompt listener sets the feed's current firing to
the one each prompt starts (`claim`), so an ask finds the fork the last prompt started.
An ask, and every firing the feeder makes, registers with turns' `keep_open`
(`firing.register_firing`): while an invocation of the child is `open` or `in-flight`,
turns registers nothing and ends nothing, and names that invocation, which becomes the
feed's current firing (`hand_back` for an ask), so the ask is steered into that fork or
waits out its report. No ask and no queued entry ever ends a running fork.

A firing whose brief comes in two parts appends the later part as a `brief` entry
(`append_brief`), bound to its invocation: it is appended only while that invocation is
the feed's current one, steered only into it, and dropped, never fired, once another
invocation or none is current.

A prompt the person typed, steered into a running child, asks turns to start the child's
time limit again: the feeder passes turns' `restart_limit` with it, and the entry ends
with `NEW_QUESTION`. Its entry carries the mark `own`, set where the prompt is queued. A
prompt entry without the mark (another agent's message, or one a launcher without the
mark queued) and every other kind are steered with neither, as is every entry when the
installed turns is older than `RESTART_LIMIT_INTERFACE`. A prompt that starts a new child
is that child's own task and has no such line.
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import logging
import os
import time
import uuid
from collections.abc import Callable, Mapping
from dataclasses import asdict, replace
from pathlib import Path
from typing import Any

from moxi import files, modules, paths, proc, times
from moxi.paths import Layout

from . import children
from .first import MODULE

log = logging.getLogger("moxi.launcher.feed")

FEEDS = "feeds"
PROMPT, ASK, REPLY, BRIEF = "prompt", "ask", "reply", "brief"
KINDS = (PROMPT, ASK, REPLY, BRIEF)
BY = {
    PROMPT: "launcher-prompt",
    ASK: "launcher-ask",
    REPLY: "launcher-reply",
    BRIEF: "launcher-brief",
}
HEADINGS = {
    PROMPT: "The person's next prompt:",
    ASK: "The main agent asks:",
    REPLY: "The main agent's reply:",
    BRIEF: "The rest of your brief:",
}
FEED_NOTICE = ("Later prompts from the person, replies from the main agent, and asks from "
               "the main agent will be steered into this turn under their headings.")
ASK_NOTICE = ("Asks from the main agent will be steered into this turn under the heading "
              f"\"{HEADINGS[ASK]}\".")
#: The line a prompt the person typed ends with when it is steered into a running child.
NEW_QUESTION = ("This is a new question: search for what it needs and cover it in your "
                "final report. If your report is already held, do that search and send a "
                "new report.")
#: The first turns interface whose `Session.steer` takes `restart_limit`.
RESTART_LIMIT_INTERFACE = 8
STEP_S = 1.0
STEER_WAIT_S = 5.0


def _stem(parent: str, child: str) -> str:
    return hashlib.sha256(f"{parent}\0{child}".encode("utf-8")).hexdigest()


def state_path(parent: str, child: str,
               env: Mapping[str, str] | None = None) -> Path:
    """The feed state file for `parent` and `child`. Both are hashed so neither an
    arbitrary session id nor a child name becomes a path component."""
    return Layout(MODULE).state_dir(env) / FEEDS / f"{_stem(parent, child)}.json"


def lock_path(parent: str, child: str,
              env: Mapping[str, str] | None = None) -> Path:
    return state_path(parent, child, env).with_suffix(".lock")


def feeder_lock_path(parent: str, child: str,
                     env: Mapping[str, str] | None = None) -> Path:
    return state_path(parent, child, env).with_suffix(".feeder.lock")


def _empty(parent: str, child: str, parent_request: str = "") -> dict[str, Any]:
    return {"parent": parent, "parent_request": parent_request, "child": child,
            "current": None, "current_at": None, "launch_s": None, "flight_s": None,
            "queue": []}


def _read(parent: str, child: str, env: Mapping[str, str] | None = None) -> dict[str, Any]:
    path = state_path(parent, child, env)
    try:
        found = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return _empty(parent, child)
    except (OSError, ValueError, TypeError) as exc:
        log.warning("child.feed-unreadable parent=%s child=%s: %s", parent, child, exc)
        return _empty(parent, child)
    if not isinstance(found, dict) or found.get("parent") != parent \
            or found.get("child") != child or not isinstance(found.get("queue"), list):
        log.warning("child.feed-invalid parent=%s child=%s", parent, child)
        return _empty(parent, child)
    return found


def _write(state: Mapping[str, Any], env: Mapping[str, str] | None = None) -> None:
    files.atomic_write(state_path(str(state["parent"]), str(state["child"]), env),
                       json.dumps(dict(state), separators=(",", ":")))


def _entry(kind: str, text: str, job: Any | None, at: float, *,
           invocation: str | None = None, own: bool = False) -> dict[str, Any]:
    if kind not in KINDS:
        raise ValueError(f"unknown feed entry kind {kind!r}")
    made = {"id": uuid.uuid4().hex, "kind": kind, "text": text, "at": at,
            "job": asdict(job) if job is not None else None}
    if kind == BRIEF:
        made["invocation"] = invocation
    if kind == PROMPT:
        made["own"] = own
    return made


def _feeder_running(parent: str, child: str,
                    env: Mapping[str, str] | None = None) -> bool:
    try:
        with files.lock(feeder_lock_path(parent, child, env), timeout_s=0):
            return False
    except files.LockTimeout:
        return True


def _spawn(parent: str, child: str, env: Mapping[str, str]) -> None:
    whole = _process_env(env)
    proc.spawn([str(paths.script("moxi")), "launcher", "feed-child", parent, child],
               detached=True, output=run_log(parent, child, whole), env=whole)


def run_log(parent: str, child: str,
            env: Mapping[str, str] | None = None) -> Path:
    """The feeder's log under the launcher's runs directory."""
    return Layout(MODULE).state_dir(env) / "runs" / f"feed-{_stem(parent, child)}.log"


def _process_env(env: Mapping[str, str]) -> dict[str, str]:
    from .firing import process_env

    return process_env(env)


def submit(job: Any, kind: str, *, own: bool = False,
           env: Mapping[str, str] | None = None, at: float | None = None,
           spawn: Callable[[str, str, Mapping[str, str]], None] = _spawn) -> bool:
    """Claim an empty feed for `job`'s invocation and answer true, or append `kind` and
    answer false. A false answer starts a feeder when none owns the feeder lock. `own`
    marks a prompt the person typed (turns' `own`)."""
    whole = dict(os.environ if env is None else env)
    parent, child = str(job.parent), str(job.name)
    needs_feeder = False
    with files.lock(lock_path(parent, child, whole)):
        state = _read(parent, child, whole)
        if not state.get("current") and not state["queue"]:
            state.update(parent_request=job.parent_request, current=job.invocation,
                         current_at=time.time() if at is None else at,
                         launch_s=job.launch_s, flight_s=job.flight_s)
            _write(state, whole)
            return True
        state["parent_request"] = state.get("parent_request") or job.parent_request
        state["queue"].append(_entry(kind, job.prompt, job,
                                     time.time() if at is None else at, own=own))
        needs_feeder = not _feeder_running(parent, child, whole)
        _write(state, whole)
    if needs_feeder:
        spawn(parent, child, whole)
    return False


def claim(job: Any, *, env: Mapping[str, str] | None = None, at: float | None = None,
          spawn: Callable[[str, str, Mapping[str, str]], None] = _spawn) -> None:
    """Make `job`'s invocation this feed's current firing, in place of any earlier one, as
    a prompt's firing under `refire = "replace"` does. The queue stays: entries in it go
    to the new firing. Starts a feeder when entries wait and none owns the feeder lock."""
    whole = dict(os.environ if env is None else env)
    parent, child = str(job.parent), str(job.name)
    with files.lock(lock_path(parent, child, whole)):
        state = _read(parent, child, whole)
        state.update(parent_request=job.parent_request, current=job.invocation,
                     current_at=time.time() if at is None else at,
                     launch_s=job.launch_s, flight_s=job.flight_s)
        needs_feeder = bool(state["queue"]) and not _feeder_running(parent, child, whole)
        _write(state, whole)
    if needs_feeder:
        spawn(parent, child, whole)


def hand_back(job: Any, owed: str, *, env: Mapping[str, str] | None = None,
              at: float | None = None,
              spawn: Callable[[str, str, Mapping[str, str]], None] = _spawn) -> bool:
    """Put the ask `job` at the front of the queue for the earlier invocation `owed`,
    which turns kept because its fork still owes its report, and start a feeder when
    none owns the feeder lock. While the feed's current is still `job`'s own invocation,
    `owed` becomes current in its place, with a fresh launch bound and the ask's own
    flight bound, so the feeder steers the ask into that fork or waits out its report. A
    current some other firing set (a later prompt's) is kept, and with no current the
    feeder's own registration finds the owed fork again. True when `owed` became
    current."""
    whole = dict(os.environ if env is None else env)
    parent, child = str(job.parent), str(job.name)
    now = time.time() if at is None else at
    with files.lock(lock_path(parent, child, whole)):
        state = _read(parent, child, whole)
        pointed = state.get("current") == job.invocation
        if pointed:
            state.update(current=owed, current_at=now, launch_s=job.launch_s,
                         flight_s=job.flight_s)
        state["parent_request"] = state.get("parent_request") or job.parent_request
        state["queue"].insert(0, _entry(ASK, job.prompt, job, now))
        needs_feeder = not _feeder_running(parent, child, whole)
        _write(state, whole)
    if needs_feeder:
        spawn(parent, child, whole)
    return pointed


def append_reply(parent: str, parent_request: str, child: str, text: str, *,
                 env: Mapping[str, str] | None = None, at: float | None = None,
                 spawn: Callable[[str, str, Mapping[str, str]], None] = _spawn) -> bool:
    """Append a reply only while a firing is current or another entry waits. True when
    appended; false when no fork or pending work can receive it."""
    if not text:
        return False
    whole = dict(os.environ if env is None else env)
    if not state_path(parent, child, whole).exists():
        return False
    needs_feeder = False
    with files.lock(lock_path(parent, child, whole)):
        state = _read(parent, child, whole)
        if not state.get("current") and not state["queue"]:
            return False
        state["parent_request"] = state.get("parent_request") or parent_request
        state["queue"].append(_entry(REPLY, text, None,
                                     time.time() if at is None else at))
        needs_feeder = not _feeder_running(parent, child, whole)
        _write(state, whole)
    if needs_feeder:
        spawn(parent, child, whole)
    return True


def append_brief(parent: str, parent_request: str, child: str, invocation: str,
                 text: str, *, env: Mapping[str, str] | None = None,
                 at: float | None = None,
                 spawn: Callable[[str, str, Mapping[str, str]], None] = _spawn) -> bool:
    """Append the later part of `invocation`'s brief, only while `invocation` is the
    feed's current firing, and start a feeder when none runs. True when appended; false
    when another invocation or none is current."""
    if not text:
        return False
    whole = dict(os.environ if env is None else env)
    if not state_path(parent, child, whole).exists():
        return False
    needs_feeder = False
    with files.lock(lock_path(parent, child, whole)):
        state = _read(parent, child, whole)
        if state.get("current") != invocation:
            return False
        state["parent_request"] = state.get("parent_request") or parent_request
        state["queue"].append(_entry(BRIEF, text, None, time.time() if at is None else at,
                                     invocation=invocation))
        needs_feeder = not _feeder_running(parent, child, whole)
        _write(state, whole)
    if needs_feeder:
        spawn(parent, child, whole)
    return True


def ended(parent: str, child: str, invocation: str, *,
          env: Mapping[str, str] | None = None,
          spawn: Callable[[str, str, Mapping[str, str]], None] = _spawn,
          feeder_owned: bool = False) -> bool:
    """Clear `invocation` as this feed's current firing. Start the feeder when work
    waits. False when another invocation is current."""
    whole = dict(os.environ if env is None else env)
    if not state_path(parent, child, whole).exists():
        return False
    needs_feeder = False
    with files.lock(lock_path(parent, child, whole)):
        state = _read(parent, child, whole)
        if state.get("current") != invocation:
            return False
        state.update(current=None, current_at=None, launch_s=None, flight_s=None)
        needs_feeder = bool(state["queue"]) and not feeder_owned \
            and not _feeder_running(parent, child, whole)
        _write(state, whole)
    if needs_feeder:
        spawn(parent, child, whole)
    return True


def reset_current(parent: str, child: str, invocation: str, *,
                  env: Mapping[str, str] | None = None) -> None:
    """Undo an immediate claim whose invocation could not be registered or started."""
    whole = dict(os.environ if env is None else env)
    if not state_path(parent, child, whole).exists():
        return
    with files.lock(lock_path(parent, child, whole)):
        state = _read(parent, child, whole)
        if state.get("current") == invocation:
            state.update(current=None, current_at=None, launch_s=None, flight_s=None)
            _write(state, whole)


def format_entry(entry: Mapping[str, Any], *, restart_limit: bool = False) -> str:
    """An entry as the child sees it: its exact heading, text and formatted sent time,
    then `NEW_QUESTION` when it is steered with `restart_limit`."""
    kind = str(entry.get("kind") or "")
    heading = HEADINGS[kind]
    text = f"{heading}\n{entry.get('text') or ''}\n\nSent: " \
           f"{times.moment(float(entry.get('at') or 0), show_seconds=True)}"
    return f"{text}\n\n{NEW_QUESTION}" if restart_limit else text


def _takes_restart_limit(parent: str, child: str) -> bool:
    """Whether the installed turns' `steer` takes `restart_limit`; logs why when not."""
    found = modules.load("turns", interface=RESTART_LIMIT_INTERFACE)
    if not found.ok:
        log.info("child.feed-limit-kept parent=%s child=%s: prompts don't start the "
                 "child's time limit again: %s", parent, child, found.reason)
    return found.ok


def _invocation(turns: Any, parent: str, invocation: str) -> tuple[str, dict | None]:
    session_obj = None
    try:
        session_obj = turns.find(session_id=parent)
        if session_obj is None:
            return "gone", None
        answer = session_obj.invocation(invocation)
    except Exception as exc:  # noqa: BLE001 -- a transient endpoint read is retried
        log.info("child.feed-invocation-unread parent=%s invocation=%s: %s", parent,
                 invocation, exc)
        return "unreadable", None
    finally:
        getattr(session_obj, "close", lambda: None)()
    return str((answer or {}).get("state") or "unknown"), answer


def _child_row(parent: str, parent_request: str, child: str, invocation: str,
               turns: Any):
    from . import firing, live, store

    try:
        with contextlib.closing(store.connect(create=False)) as conn:
            parent_row = store.get(conn, parent_request)
            ids = [parent]
            if parent_row is not None:
                ids += [sid for sid, _source in store.session_ids(conn, parent_request)]
            rows = store.children_of(conn, ids, child=child)
    except Exception as exc:  # noqa: BLE001 -- a later retry may read it
        log.info("child.feed-launch-unread parent=%s child=%s: %s", parent, child, exc)
        return None
    found = [row for row in rows if live.alive(row)
             and firing.duty_of(row, turns).get("invocation") == invocation]
    return max(found, key=lambda row: row.created_at or "") if found else None


def _session_of(row: Any, turns: Any):
    from . import store

    with contextlib.closing(store.connect(create=False)) as conn:
        known = store.session_ids(conn, row.request_id)
    session_id = known[-1][0] if known else row.session_id
    return turns.find(session_id=session_id) if session_id else None


def _steer(entry: Mapping[str, Any], row: Any, turns: Any, *,
           restart_limit: bool = False) -> str:
    session_obj = None
    # An older turns' `steer` has no such parameter, so it is named only when it is on.
    options = {"restart_limit": True} if restart_limit else {}
    try:
        session_obj = _session_of(row, turns)
        if session_obj is None:
            return "refused"
        delivery = session_obj.steer(format_entry(entry, restart_limit=restart_limit),
                                     by=BY[str(entry["kind"])], **options)
        while True:
            try:
                result = delivery.wait_started(STEER_WAIT_S)
                break
            except TimeoutError:
                continue
    except Exception as exc:  # noqa: BLE001 -- retry while the invocation stays open
        log.info("child.feed-steer-unread launch=%s: %s", row.request_id, exc)
        return "refused"
    finally:
        getattr(session_obj, "close", lambda: None)()
    return "started" if getattr(result, "KIND", None) == "started" else "refused"


def _same_front(state: Mapping[str, Any], entry: Mapping[str, Any]) -> bool:
    return bool(state.get("queue")) and state["queue"][0].get("id") == entry.get("id")


def _remove_front(parent: str, child: str, entry: Mapping[str, Any], env) -> bool:
    with files.lock(lock_path(parent, child, env)):
        state = _read(parent, child, env)
        if not _same_front(state, entry):
            return False
        state["queue"].pop(0)
        _write(state, env)
        return True


def _job(raw: Mapping[str, Any]):
    from .firing import Job

    data = dict(raw)
    if isinstance(data.get("recent_turns"), list):
        data["recent_turns"] = tuple(tuple(item) if isinstance(item, list) else item
                                     for item in data["recent_turns"])
    return Job(**data)


def _parent_values(parent_request: str):
    from . import store

    try:
        with contextlib.closing(store.connect(create=False)) as conn:
            row = store.get(conn, parent_request)
    except Exception as exc:  # noqa: BLE001 -- the child's own limit still bounds it
        log.info("child.feed-parent-unread request=%s: %s", parent_request, exc)
        return None
    return row.values if row is not None else None


def _fire_front(parent: str, child: str, entry: Mapping[str, Any], turns: Any, env) -> bool:
    """Fire the front entry as a new child, registered with turns' `keep_open`. True when
    it fired, or when turns named an invocation of the child still owing its report,
    which becomes current with the entry left at the front."""
    from . import firing

    raw = entry.get("job")
    if not isinstance(raw, Mapping):
        return _remove_front(parent, child, entry, env)
    job = replace(_job(raw), invocation=uuid.uuid4().hex)
    parent_obj = None
    registered = False
    try:
        parent_obj = turns.find(session_id=parent)
        if parent_obj is None:
            return False
        with files.lock(lock_path(parent, child, env)):
            state = _read(parent, child, env)
            if state.get("current") or not _same_front(state, entry):
                return False
            answer = firing.register_firing(
                parent_obj, job, keep_open=True,
                life_s=children.report_life_s(job.child,
                                              _parent_values(job.parent_request)))
            owed = firing.owed_invocation(answer)
            if owed is not None:
                state.update(current=owed, current_at=time.time(),
                             launch_s=job.launch_s, flight_s=job.flight_s)
                _write(state, env)
                log.info("child.feed-owed parent=%s child=%s invocation=%s kind=%s",
                         parent, child, owed, entry.get("kind"))
                return True
            registered = True
            state.update(current=job.invocation, current_at=time.time(),
                         launch_s=job.launch_s, flight_s=job.flight_s)
            state["queue"].pop(0)
            _write(state, env)
        firing.start(job, env=env)
        if job.source != PROMPT or job.note_prompted:
            firing.note_fired(job.parent_request, job.invocation, job.name,
                              prompted=job.source == PROMPT, env=env)
    except Exception as exc:  # noqa: BLE001 -- the entry stays for the next retry
        if registered:
            try:
                parent_obj.report_ended(job.invocation, firing.LAUNCH_FAILED,
                                        str(exc) or type(exc).__name__, by="launcher")
            except Exception as end_exc:  # noqa: BLE001 -- the queue still recovers
                log.info("child.feed-end-unread parent=%s invocation=%s: %s", parent,
                         job.invocation, end_exc)
            with files.lock(lock_path(parent, child, env)):
                state = _read(parent, child, env)
                if state.get("current") == job.invocation:
                    state.update(current=None, current_at=None, launch_s=None,
                                 flight_s=None)
                if not any(item.get("id") == entry.get("id") for item in state["queue"]):
                    state["queue"].insert(0, dict(entry))
                _write(state, env)
        log.warning("child.feed-fire-failed parent=%s child=%s: %s", parent, child, exc)
        return False
    finally:
        getattr(parent_obj, "close", lambda: None)()
    log.info("child.feed-fired parent=%s child=%s invocation=%s kind=%s", parent, child,
             job.invocation, entry.get("kind"))
    return True


def run(parent: str, child: str, *, turns: Any = None,
        env: Mapping[str, str] | None = None,
        clock: Callable[[], float] = time.time,
        sleep: Callable[[float], None] = time.sleep) -> int:
    """Run one detached feeder. A duplicate exits 0 when another process owns its lock."""
    from . import first

    whole = dict(os.environ if env is None else env)
    claim = files.lock(feeder_lock_path(parent, child, whole), timeout_s=0)
    claimed = False
    try:
        claim.__enter__()
        claimed = True
    except files.LockTimeout:
        return 0
    turns = first.turns_api(quiet=True) if turns is None else turns
    if turns is None:
        claim.__exit__(None, None, None)
        log.error("child.feed-no-turns parent=%s child=%s", parent, child)
        return 1
    takes_restart: bool | None = None  # asked once, at the first typed prompt steered
    try:
        while True:
            with files.lock(lock_path(parent, child, whole)):
                state = _read(parent, child, whole)
                if not state["queue"]:
                    # Give up the feeder claim while appends are still excluded. An
                    # appender can then either see this claim or start the next feeder,
                    # never leave work behind an obsolete claim.
                    claim.__exit__(None, None, None)
                    claimed = False
                    return 0
                entry = dict(state["queue"][0])
                current = state.get("current")
                parent_request = str(state.get("parent_request") or "")
            if entry.get("kind") == BRIEF and entry.get("invocation") != current:
                _remove_front(parent, child, entry, whole)
                log.info("child.feed-brief-dropped parent=%s child=%s invocation=%s "
                         "current=%s", parent, child, entry.get("invocation"), current)
                continue
            if not current:
                if entry.get("kind") == REPLY:
                    _remove_front(parent, child, entry, whole)
                    log.info("child.feed-reply-dropped parent=%s child=%s", parent, child)
                elif not _fire_front(parent, child, entry, turns, whole):
                    sleep(STEP_S)
                continue
            state_name, _answer = _invocation(turns, parent, str(current))
            if state_name == "open":
                row = _child_row(parent, parent_request, child, str(current), turns)
                restart_limit = False
                if row is not None and entry.get("kind") == PROMPT \
                        and entry.get("own") is True:
                    if takes_restart is None:
                        takes_restart = _takes_restart_limit(parent, child)
                    restart_limit = takes_restart
                if row is not None and _steer(entry, row, turns,
                                              restart_limit=restart_limit) == "started":
                    _remove_front(parent, child, entry, whole)
                    log.info("child.feed-steered parent=%s child=%s invocation=%s kind=%s",
                             parent, child, current, entry.get("kind"))
                    continue
                sleep(STEP_S)
                continue
            if state_name == "unknown" and state.get("current_at") is not None \
                    and state.get("launch_s") is not None \
                    and clock() >= float(state["current_at"]) + float(state["launch_s"]):
                log.warning("child.feed-registration-expired parent=%s child=%s "
                            "invocation=%s", parent, child, current)
                ended(parent, child, str(current), env=whole, feeder_owned=True)
                continue
            if state_name in ("in-flight", "unknown", "unreadable"):
                sleep(STEP_S)
                continue
            if state_name == "gone":
                log.info("child.feed-parent-gone parent=%s child=%s", parent, child)
                return 0
            ended(parent, child, str(current), env=whole, feeder_owned=True)
    finally:
        if claimed:
            claim.__exit__(None, None, None)


__all__ = [
    # keep-sorted start
    "ASK",
    "ASK_NOTICE",
    "BRIEF",
    "BY",
    "FEED_NOTICE",
    "HEADINGS",
    "KINDS",
    "NEW_QUESTION",
    "PROMPT",
    "REPLY",
    "RESTART_LIMIT_INTERFACE",
    "append_brief",
    "append_reply",
    "claim",
    "ended",
    "feeder_lock_path",
    "format_entry",
    "hand_back",
    "lock_path",
    "reset_current",
    "run",
    "run_log",
    "state_path",
    "submit",
    # keep-sorted end
]
