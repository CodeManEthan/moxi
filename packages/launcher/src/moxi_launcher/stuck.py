"""Recognising a launched session that has stopped taking input.

An unanswered input is an expiry clear that ended unconfirmed, a relaunch exit that
found no dialog, or a dialog it could not answer, and did not exit (``not-exited`` at
``no-dialog`` or ``dialog-unmatched``), or a self relaunch's note that was lost or
unconfirmed.  Two unanswered inputs after the newest model request of the session or
one of its subagents mark the session stuck.

The count is a read over the launch chain and cache's ``last_requests`` API.  A read
that cannot rule out a model request answers unknown and changes nothing.  The mark is
one ``stuck`` event on the run that reached the threshold.  Its pane evidence is kept
only after secrets has redacted it.
"""

from __future__ import annotations

import os
import sqlite3
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from typing import Any, Mapping, Sequence

from moxi import modules, times

from . import notices, store

STUCK_AT = 2
PANE_ROWS = 60
LOOK = object()
UNSCANNED = "[REDACTED:unscanned]"
UNCONFIRMED = frozenset({"timeout", "unanswered"})
NOTE_UNANSWERED = frozenset({"lost", "unconfirmed"})
NO_DIALOG = "no-dialog"
DIALOG_UNMATCHED = "dialog-unmatched"
#: The words of a relaunch ended ``not-exited`` that count as an unanswered input.
EXIT_UNANSWERED = frozenset({DIALOG_UNMATCHED, NO_DIALOG})
KIND = "stuck"


@dataclass(frozen=True)
class Input:
    """One unanswered input: its kind, run, time and result word."""

    kind: str
    run_id: str
    at: str
    word: str


@dataclass(frozen=True)
class Reading:
    """The count read: ``read`` with inputs, or ``unknown`` with its reason."""

    kind: str
    inputs: tuple[Input, ...] = ()
    newest_request_at: float | None = None
    reason: str | None = None

    @property
    def count(self) -> int:
        return len(self.inputs)

    @property
    def stuck(self) -> bool:
        return self.kind == "read" and self.count >= STUCK_AT


def read(conn: sqlite3.Connection, row: store.LaunchRow, session_id: str, *,
         cache: Any = LOOK, now: float | None = None,
         env: Mapping[str, str] | None = None) -> Reading:
    """Read the unanswered inputs of ``session_id`` after its newest model request.

    ``unknown`` when cache is absent, older than ``last_requests``, or its read is not
    ``read``.  No caller acts on an unknown reading.  A session whose host reports its
    cache (OpenCode's) is read with the database the host reports, ``cache_source``; a
    Codex session with its launch's sessions directory (``recycle.codex_sessions`` over
    ``env``, this process's environment by default).
    """
    api = _cache_api() if cache is LOOK else cache
    last_requests = getattr(api, "last_requests", None)
    if not callable(last_requests):
        return Reading("unknown", reason="cache offers no last_requests read")
    options: dict[str, Any] = {}
    if now is not None:
        options["now"] = now
    # Imported here because recycle owns this root lookup and imports stuck for its
    # expiry hook.
    from . import recycle

    root = recycle.claude_projects(api, row)
    if root is not None:
        options["projects_root"] = root
    if recycle.CACHE_ROOTS.get(row.harness) == "host":
        source = recycle.host_report(session_id).get("cache_source")
        if source is not None:
            options["cache_source"] = source
    elif recycle.CACHE_ROOTS.get(row.harness) == "cache_source":
        options["cache_source"] = recycle.codex_sessions(
            row, os.environ if env is None else env)
    try:
        requests = last_requests(row.harness, session_id, **options)
    except Exception as exc:  # noqa: BLE001 -- an unread request history acts on nothing
        return Reading("unknown", reason=f"the requests read failed ({_words(exc)})")
    if getattr(requests, "kind", None) != "read":
        reason = getattr(requests, "reason", None) or getattr(requests, "code", None)
        return Reading("unknown", reason=str(reason or "the requests are unknown"))
    newest = getattr(requests, "newest_at", None)
    inputs = tuple(item for item in _inputs(conn, row, session_id)
                   if newest is None or _epoch(item.at) > newest)
    return Reading("read", inputs=inputs, newest_request_at=newest)


def after(conn: sqlite3.Connection, row: store.LaunchRow, session_id: str, run_id: str,
          *, cache: Any = LOOK, slots_api: Any = LOOK, secrets_api: Any = LOOK,
          comms: Any = LOOK,
          current: Mapping[str, Any] | None = None,
          env: Mapping[str, str] | None = None, now: float | None = None) -> Reading:
    """Check after an input's run ended, mark a newly stuck stretch, and tell when on.

    The check is idempotent for one stretch.  Its event is written before either tell,
    so a failed tell never writes a second stuck mark on a retry. ``env`` is the
    caller's environment, read as ``read`` reads it.
    """
    found = read(conn, row, session_id, cache=cache, now=now, env=env)
    if not found.stuck or _marked(conn, row, session_id, found.newest_request_at):
        return found
    detail = {
        "count": found.count,
        "inputs": [asdict(item) for item in found.inputs],
        "newest_request_at": found.newest_request_at,
        "pane": _pane(row, slots_api, secrets_api),
    }
    store.add_run_event(conn, run_id, KIND, detail)
    setting = str((current if current is not None else _settings())["relaunch.stuck"])
    if setting != "off":
        _tell(conn, row, session_id, run_id, found, setting, comms=comms,
              current=current)
    if setting == "restart":
        from . import job, outside

        outside.restart(conn, row, session_id, reading=found,
                        cache=job.LOOK if cache is LOOK else cache,
                        slots_api=job.LOOK if slots_api is LOOK else slots_api,
                        comms=job.LOOK if comms is LOOK else comms,
                        current=current, env=env, now=now)
    return found


def run_has_input(run: store.Run, events: Sequence[store.RunEvent]) -> bool:
    """Whether an ended relaunch run carries an unanswered input."""
    if run.kind != "relaunch" or run.open:
        return False
    if run.outcome == "not-exited" and run.word in EXIT_UNANSWERED:
        return True
    return run.mode == "self" and any(
        event.kind == "note" and event.detail.get("verdict") in NOTE_UNANSWERED
        for event in events)


def _inputs(conn: sqlite3.Connection, row: store.LaunchRow,
            session_id: str) -> list[Input]:
    chain = store.chain(conn, row.request_id)
    marks: list[tuple[str, int, Input]] = []
    for request_id in chain:
        for run in store.runs(conn, request_id=request_id):
            if run.session_id != session_id or run.open:
                continue
            events = store.run_events(conn, run.run_id)
            if (run.kind == "clear" and run.mode == "expiry"
                    and run.outcome == "unconfirmed" and run.word in UNCONFIRMED):
                event = next((event for event in events if event.kind == "clear"), None)
                if event is not None:
                    marks.append((event.at, event.id,
                                  Input("clear", run.run_id, event.at, run.word)))
            if run.kind != "relaunch":
                continue
            if run.outcome == "not-exited" and run.word in EXIT_UNANSWERED:
                event = next((event for event in events if event.kind == "exit"), None)
                if event is not None:
                    marks.append((event.at, event.id,
                                  Input("exit", run.run_id, event.at, run.word)))
            if run.mode == "self":
                for event in events:
                    verdict = str(event.detail.get("verdict") or "")
                    if event.kind == "note" and verdict in NOTE_UNANSWERED:
                        marks.append((event.at, event.id,
                                      Input("note", run.run_id, event.at, verdict)))
    marks.sort(key=lambda item: (item[0], item[1]))
    return [item for _at, _event_id, item in marks]


def _marked(conn: sqlite3.Connection, row: store.LaunchRow, session_id: str,
            newest_request_at: float | None) -> bool:
    marks = conn.execute(
        "WITH RECURSIVE chain(id) AS (SELECT ? UNION "
        "SELECT CASE n.k WHEN 0 THEN l.relaunch_of ELSE l.resume_of END "
        "FROM launches l JOIN chain c ON l.request_id = c.id "
        "CROSS JOIN (SELECT 0 AS k UNION ALL SELECT 1) n "
        "WHERE (CASE n.k WHEN 0 THEN l.relaunch_of ELSE l.resume_of END) IS NOT NULL) "
        "SELECT e.at FROM chain c JOIN runs r ON r.request_id = c.id "
        "JOIN run_events e ON e.run_id = r.run_id "
        "WHERE r.session_id = ? AND e.kind = ?",
        (row.request_id, session_id, KIND))
    return any(newest_request_at is None or _epoch(at) > newest_request_at
               for (at,) in marks)


def _pane(row: store.LaunchRow, slots_api: Any, secrets_api: Any) -> dict[str, Any]:
    if row.target != "slot" or not row.slot:
        return {"state": "not-kept", "why": "the launch has no slot pane"}
    api = _slots_api() if slots_api is LOOK else slots_api
    capture = getattr(api, "capture", None)
    if not callable(capture):
        return {"state": "not-kept", "why": "slots offers no pane capture"}
    try:
        found = capture(row.slot)
    except Exception as exc:  # noqa: BLE001 -- an unread pane is evidence not kept
        return {"state": "not-kept", "why": f"the pane could not be captured ({_words(exc)})"}
    text = getattr(found, "text", None)
    if not text:
        return {"state": "not-kept",
                "why": str(getattr(found, "why", None) or "the pane has no text")}
    secrets = _secrets_api() if secrets_api is LOOK else secrets_api
    redact = getattr(secrets, "chat_redact", None)
    if not callable(redact):
        return {"state": "not-kept", "why": "secrets offers no chat redaction"}
    try:
        redacted = redact(str(text))
    except Exception as exc:  # noqa: BLE001 -- unredacted pane text is never kept
        return {"state": "not-kept", "why": f"the pane could not be redacted ({_words(exc)})"}
    if redacted == UNSCANNED:
        return {"state": "not-kept", "why": "the pane came back unscanned"}
    rows = redacted.splitlines()[-PANE_ROWS:]
    return {"state": "kept", "rows": rows}


def _tell(conn: sqlite3.Connection, row: store.LaunchRow, session_id: str, run_id: str,
          reading: Reading, setting: str, *, comms: Any,
          current: Mapping[str, Any] | None) -> None:
    run = store.get_run(conn, run_id)
    if run is None:
        return
    api = _comms_api() if comms is LOOK else comms
    body = text(row, session_id, reading, setting)
    key = (KIND, row.request_id, session_id)
    fallback = str((current if current is not None else _settings())["relaunch.fallback"] or "")
    notices.notify(conn, run, row, KIND, comms=api, fallback=fallback,
                   body=body, ring=True, operator_fallback=False)
    notices.tell_operator(conn, run, KIND, key, body, ring_line(row), comms=api, ring=True)


def text(row: store.LaunchRow, session_id: str, reading: Reading, setting: str) -> str:
    """The stuck notice's words."""
    first, second = reading.inputs[0], reading.inputs[1]
    identity = row.identity or "unnamed"
    slot = f", slot {row.slot}" if row.slot else ""
    newest = (times.moment(datetime.fromtimestamp(reading.newest_request_at,
                                                   timezone.utc).isoformat())
              if reading.newest_request_at is not None else "the session began")
    ending = ("Nothing was done to it. "
              if setting == "tell" else
              "The launcher is closing it and relaunching it from its handoff now. "
              "You will hear again only if that is held or does not come up. ")
    look = (f"To look: attach to slot {row.slot}, or " if row.slot else "To look: ")
    return (f"Moxi launcher: session {session_id} ({identity}{slot}) has stopped taking "
            f"input. The launcher's {first.kind} at {_clock(first.at)} and {second.kind} "
            f"at {_clock(second.at)} were not answered, and it has made no request since "
            f"{newest}. {ending}{look}run moxi launcher show {session_id}.")


def ring_line(row: store.LaunchRow) -> str:
    """The one line the operator's ring carries for a stuck session."""
    identity = row.identity or "an unnamed session"
    slot = f" in slot {row.slot}" if row.slot else ""
    line = f"Moxi launcher: {identity}{slot} stopped taking input; details in your comms mail"
    return line[:120]


def _clock(at: str) -> str:
    return times.clock(_epoch(at))


def _epoch(at: str) -> float:
    return store.parse_time(at).timestamp()


def _cache_api() -> Any | None:
    if not modules.available("cache"):
        return None
    found = modules.load("cache", interface=1)
    return found.api if found.ok else None


def _slots_api() -> Any | None:
    if not modules.available("slots"):
        return None
    found = modules.load("slots", interface=1)
    return found.api if found.ok else None


def _comms_api() -> Any | None:
    if not modules.available("comms"):
        return None
    found = modules.load("comms", interface=7)
    return found.api if found.ok else None


def _secrets_api() -> Any | None:
    if not modules.available("secrets"):
        return None
    found = modules.load("secrets", interface=1)
    return found.api if found.ok else None


def _settings() -> Mapping[str, Any]:
    from . import settings

    return settings.current()


def _words(exc: BaseException) -> str:
    return str(exc) or type(exc).__name__


__all__ = [
    # keep-sorted start
    "DIALOG_UNMATCHED",
    "EXIT_UNANSWERED",
    "Input",
    "KIND",
    "LOOK",
    "NOTE_UNANSWERED",
    "NO_DIALOG",
    "PANE_ROWS",
    "Reading",
    "STUCK_AT",
    "UNSCANNED",
    "after",
    "read",
    "ring_line",
    "run_has_input",
    "text",
    # keep-sorted end
]
