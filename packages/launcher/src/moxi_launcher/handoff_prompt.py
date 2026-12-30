"""The handoff prompt: one prompt to an idle session shortly before its prompt cache
expires, asking it to write its handoff, for a launch with `handoff_before_expiry` on.

**The minutes.** `handoff_before_expiry.minutes` says how long before expiry the prompt
goes: 5 as shipped, read as 3 to 6 (`minutes`), a number outside as the nearest.
"""

from __future__ import annotations

import math
import os
import sqlite3
import time
from collections.abc import Mapping
from itertools import count
from pathlib import Path
from typing import TYPE_CHECKING, Any

from moxi import times

from . import catalog, handoffs, store, stuck, target

if TYPE_CHECKING:
    from .recycle import Verdict

#: The launch row that turns the prompt on, and the setting holding its minutes.
ROW = "handoff_before_expiry"
MINUTES_KEY = "handoff_before_expiry.minutes"
#: The minutes as shipped, and the least and the most the setting is read as.
MINUTES_DEFAULT = 5
MINUTES_MIN = 3
MINUTES_MAX = 6

MODE = "handoff"
LIFTED = "handoff-prompt-lifted"
PROMPTED = "prompted"
PROMPT = "prompt"


def minutes(settings: Mapping[str, Any]) -> int:
    """How many minutes before expiry the prompt goes, from `settings`: the setting's
    whole number, read as the nearest of `MINUTES_MIN` to `MINUTES_MAX`; `MINUTES_DEFAULT`
    for a value that is no whole number."""
    try:
        value = settings[MINUTES_KEY]
    except KeyError:
        return MINUTES_DEFAULT
    if isinstance(value, bool) or not isinstance(value, int):
        return MINUTES_DEFAULT
    return max(MINUTES_MIN, min(MINUTES_MAX, value))


def standing_mark(conn: sqlite3.Connection, sid: str) -> store.Run | None:
    """The newest handoff run that may have sent a prompt and has yet to be lifted."""
    from . import keepwarm

    for run in store.runs(conn, session_id=sid):
        if run.kind != keepwarm.KIND or run.mode != MODE:
            continue
        if not any(event.kind == PROMPT for event in store.run_events(conn, run.run_id)):
            continue
        if (store.has_event_after(conn, sid, LIFTED, after=run.created_at)
                or store.has_resume_brief_after(conn, sid, after=run.created_at)):
            return None
        return run
    return None


def prompted_at(conn: sqlite3.Connection, sid: str) -> str | None:
    """When the prompt of the session's standing mark went (its `PROMPT` event's time);
    None with no standing mark: never prompted, or the mark was lifted since."""
    mark = standing_mark(conn, sid) if sid else None
    if mark is None:
        return None
    sent = [event.at for event in store.run_events(conn, mark.run_id) if event.kind == PROMPT]
    return sent[-1] if sent else None


def on_prompt(event: Any) -> None:
    """Lift a standing mark when the session receives work from outside the launcher."""
    from . import listeners, notices

    sid = event.session_id
    if event.event != "prompt" or event.harness != "claude" or not sid:
        return
    if not event.own:
        by = event.delivery_by
        if not by or by == store.LAUNCHER:
            return
        if by == "comms" and all(sender == notices.SENDER
                                 for sender in event.delivery_senders or ()):
            return
    if not listeners.event_env(event).get(listeners.REQUEST_ENV):
        return
    conn = listeners.open_store()
    if conn is None:
        return
    try:
        with store.writing(conn):
            row = listeners.claim(event, conn)
            if row is not None and (mark := standing_mark(conn, sid)) is not None:
                store.add_event(conn, LIFTED, {"run_id": mark.run_id},
                                request_id=row.request_id, session_id=sid)
    finally:
        conn.close()


def ask(conn: sqlite3.Connection, row: store.LaunchRow, sid: str, *, turns: Any,
        slots_api: Any, cache: Any, comms: Any, settings: Mapping[str, Any] | None,
        env: Mapping[str, str], gone: Any) -> Verdict | None:
    """The timer's first step for a launch with the row on. None lets recycling proceed."""
    from . import keepwarm, recycle

    if standing_mark(conn, sid) is not None:
        return None
    clock = recycle.cache_read(cache, row, sid, env, now=time.time(), strict=True)
    kind = getattr(clock, "kind", None) or "unknown"
    if kind == "unknown":
        return recycle.Verdict(None, kind, "the session's cache is unknown")
    if kind != "warm":
        return None
    ttl = getattr(clock, "ttl_s", None)
    if isinstance(ttl, (int, float)) and ttl <= keepwarm.SHUT_S:
        return None

    current = settings if settings is not None else recycle._settings()
    window_minutes = minutes(current)
    if shut := _window(clock, window_minutes):
        return shut
    active = store.open_run(conn, row.request_id)
    if active is not None and not store.run_stale(active, gone):
        return recycle.Verdict(None, "run-open", f"run {active.run_id} is open on the launch")
    try:
        found = target.find(sid, conn=conn, turns=turns, slots_api=slots_api)
    except catalog.Refused as exc:
        return recycle.Verdict(None, getattr(exc, "code", None) or "refused", exc.problem)
    try:
        session = found.session
        if not found.live or session is None or (found.session_id or sid) != sid:
            return recycle.Verdict(None, "not-live", f"session {sid} is not live")
        stuck_cache = stuck.LOOK if cache is recycle.LOOK else cache
        if stuck.read(conn, row, sid, cache=stuck_cache, env=env).stuck:
            return recycle.Verdict(None, "stuck", f"session {sid} is not taking input")
        reading = recycle._quiet_read(session, row, slots_api, current)
        if held := recycle._held(conn, row, MODE, reading):
            return held
        number = reading.turn_number
        if not isinstance(number, int):
            return recycle.Verdict(None, "unreadable", "turns gave no current turn number")

        ending = _ending(conn, row, sid, turns=turns, comms=comms)
        try:
            handoffs_dir = handoffs.handoff_dir_of_row(row, env=env).resolve()
        except (handoffs.NoNotesDir, OSError) as exc:
            return recycle.Verdict(None, "unreadable", str(exc))
        key = handoffs.own_key_of_row(row)
        if key is None:
            return recycle.Verdict(None, "unreadable", "the launch has no handoff name")
        try:
            run = _reserve(conn, row, sid, number, handoffs_dir, key, gone=gone)
        except store.RunOpen as exc:
            return recycle.Verdict(None, "run-open", str(exc))
        if run is None:
            return recycle.Verdict(None, "warm", "a handoff prompt was already sent or attempted")
        return _send(conn, row, run, session, window_minutes, ending, cache=cache, env=env)
    finally:
        found.close()


def _window(clock: Any, window_minutes: int) -> Verdict | None:
    from . import keepwarm, recycle

    kind = getattr(clock, "kind", None) or "unknown"
    if kind != "warm":
        return recycle.Verdict(None, kind, f"the session's cache is {kind}")
    ttl, age = getattr(clock, "ttl_s", None), getattr(clock, "age_s", None)
    if not all(isinstance(v, (int, float)) and math.isfinite(v) for v in (ttl, age)):
        return recycle.Verdict(None, "unknown", "cache gave no age or lifetime")
    if ttl <= keepwarm.SHUT_S:
        return recycle.Verdict(None, "no-window", f"no window: lifetime {ttl:g} s")
    response = getattr(clock, "response_s", None)
    if not isinstance(response, (int, float)) or not math.isfinite(response):
        return recycle.Verdict(None, "unreadable", "cache gave no length of the last response")
    if age < ttl - window_minutes * 60 or age + response >= ttl - recycle.COMPACT_SHUT_S:
        return recycle.Verdict(None, "outside", "the cache is outside the handoff prompt window")
    return None


def _ending(conn: sqlite3.Connection, row: store.LaunchRow, sid: str, *,
            turns: Any, comms: Any) -> str:
    from . import keepwarm

    command = row.values.get("recycle_on_expiry")
    if command not in ("clear", "compact"):
        return "left as it is when the cache next expires."
    names = set(store.open_holds(conn, row.request_id))
    if command == "compact":
        joined = keepwarm._joiner(turns, comms, sid)()
        names.update(joined.names)
    if names:
        return f"left as it is while this work is open: {', '.join(sorted(names))}."
    if command == "compact":
        return "compacted shortly before the cache next expires."
    return "cleared when the cache next expires."


def _reserve(conn: sqlite3.Connection, row: store.LaunchRow, sid: str, number: int,
             handoffs_dir: Path, key: str, *, gone: Any) -> store.Run | None:
    """Reserve a free path in the launch log, including paths that are not yet files."""
    from . import exits, keepwarm

    with store.writing(conn):
        if standing_mark(conn, sid) is not None:
            return None
        date = times.day(store.now())
        reserved = {os.path.normcase(path)
                    for path in store.run_handoff_paths(conn, kind=keepwarm.KIND, mode=MODE)}
        for index in count(1):
            path = handoffs_dir / handoffs.file_name(key, date, index)
            if not (os.path.normcase(str(path)) in reserved or path.exists() or path.is_symlink()):
                break
        return store.insert_run(
            conn, kind=keepwarm.KIND, mode=MODE, request_id=row.request_id, session_id=sid,
            by=store.LAUNCHER, state="acting", slot=row.slot, pane_id=row.pane_id,
            turn_number=number, job=exits.own_job(), handoff_path=str(path), gone=gone)


def _send(conn: sqlite3.Connection, row: store.LaunchRow, run: store.Run, session: Any,
          window_minutes: int, ending: str, *, cache: Any, env: Mapping[str, str]) -> Verdict:
    from . import recycle

    try:
        again = session.facts()
        if getattr(again, "stale", False):
            return recycle.end(conn, run, recycle.Verdict(None, "unreadable",
                                                          "the turn read was stale"))
        if again.turn_open or again.turn_number != run.turn_number:
            return recycle.end(conn, run, recycle.Verdict(None, "busy", "a turn started meanwhile"))
        clock = recycle.cache_read(cache, row, run.session_id, env, now=time.time(), strict=True)
        if shut := _window(clock, window_minutes):
            return recycle.end(conn, run, shut)
        remaining_minutes = round((clock.ttl_s - clock.age_s - clock.response_s) / 60)
        text = _text(remaining_minutes, run.handoff_path, ending)
        with store.writing(conn):
            if not store.advance_run(conn, run.run_id, "acting", leaving=("acting",)):
                return recycle.Verdict(None, "ended-under",
                                       f"run {run.run_id} was ended before it acted")
            store.add_run_event(conn, run.run_id, PROMPT)
        verdict, refused = _deliver(session, run, text)
        if refused:
            store.drop_run(conn, run.run_id)
            return verdict
        return recycle.end(conn, run, verdict)
    except BaseException as exc:  # a run never stays open on a fault
        return recycle._faulted(conn, run, exc)


def _deliver(session: Any, run: store.Run, text: str) -> tuple[Verdict, bool]:
    from . import keepwarm, recycle

    try:
        delivery = session.deliver(text, only_if_idle=True, if_turn_number=run.turn_number,
                                  refuse_draft=True, ref=f"launcher-handoff-prompt:{run.run_id}")
        result = delivery.wait_started(keepwarm.NUDGE_WAIT_S)
    except Exception as exc:  # noqa: BLE001  (delivery may have reached turns)
        return recycle.Verdict("unconfirmed", "lost", str(exc) or type(exc).__name__), False
    if result.KIND == "started":
        return recycle.Verdict(PROMPTED), False
    reason = getattr(result, "reason", None)
    if result.KIND != "refused":
        return recycle.Verdict("unconfirmed", "lost", str(reason or result.KIND)), False
    outcome = None
    if reason in keepwarm.BLOCKED_REFUSALS:
        outcome = "blocked"
    elif reason not in keepwarm.QUIET_REFUSALS:
        outcome = "failed"
    return recycle.Verdict(outcome, reason, f"turns refused the handoff prompt: {reason}"), True


def _text(remaining_minutes: int, path: str | None, ending: str) -> str:
    return (
        "Handoff prompt from launcher\n"
        f"This session is idle and its prompt cache expires in about {remaining_minutes} minutes. "
        f"This prompt comes once. If no new work comes, the session is {ending}\n"
        "Write a handoff for whoever continues this work: what was asked, what is done, "
        "what is left, what was decided, what is still open, and the files that matter.\n"
        f"Write it as a new file: {path}\n"
        "Its first line is: About this session: <one line on what this session was about>\n"
        "If you already wrote one and nothing has changed since, leave it. "
        "If nothing is left to hand over, write none.\n"
        "Start no new work. End your turn with one line saying which you did.")


__all__ = [
    # keep-sorted start
    "LIFTED",
    "MINUTES_DEFAULT",
    "MINUTES_KEY",
    "MINUTES_MAX",
    "MINUTES_MIN",
    "MODE",
    "PROMPT",
    "PROMPTED",
    "ROW",
    "ask",
    "minutes",
    "on_prompt",
    "prompted_at",
    "standing_mark",
    # keep-sorted end
]
