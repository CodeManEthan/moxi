"""The warn-at marks as a caller outside the session sees them, and the sweep of their files.

The listener (`moxi_usage.mark`) runs in each session's endpoint and keeps its state
there; on disk it keeps only each session's fired purposes. This module reads those:

* `mark(session_id, *, harness=None)`: the marks in force for the session's notice and
  crossing, each mark's live threshold for the session, its current context, and each
  purpose's state (`armed`, `fired` with when, or `off`), as a `MarkState`; the fired
  notices of its agents in `agents`. The marks in force are read from the live session's
  own environment through turns when turns is installed and the session is live, else
  from what the session's file recorded at its last firing, else both are off (nothing
  to read them from: no config default stands in). `marks_from` says which. A mark in
  force is a named mark or a percent mark `<n>%` (`moxi_usage.thresholds.is_mark`). Each
  threshold is the live one `session_restart_point` gives for the main session, bounded
  as the listener bounds it with the newest request's provider, so it matches what the
  listener fires on; for a model the table can't price it is the estimate, and its words
  are the purpose's `estimated`. A percent mark is n% of the window `context` gives, and
  its `estimated` holds only its own words, for a borrowed or an assumed window.
* `session_restart_point(session_id, *, agent_id=None, harness=None)`: the session's
  restart point, or one of its agents', worked out by the live calculation
  (`moxi_usage.thresholds.point`) over the reader's calls read whole from its file: every
  request on its own chain, in file order, sidechain and synthetic ones left out, as the
  listener folds them. A `SessionPoint`.
* `fired()`: every session's file of fired purposes (`Fired`).
* `sweep(*, now)`: delete fired-mark files and stop latches older than
  `marks.max_age_days` and the ceiling's agent markers older than `ceiling.max_age_days`,
  for the doctor's `marks` row.
"""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

from moxi_sessions.api import UNKNOWN

from . import harnesses
from . import mark as listener

#: Where the marks in force were read from.
FROM_SESSION = "session"
FROM_RECORD = "record"
FROM_NOTHING = "nothing"
#: Public fired-purpose names used by queue settlement.
NOTICE_PURPOSE, QUEUE_STOP_PURPOSE = "notice", "queue-stop"
#: A purpose's states.
ARMED, FIRED, OFF = "armed", "fired", "off"
#: The ceiling's markers, under usage's state directory.
CEILING_DIR = "ceiling"
_DAY = 86400.0


@dataclass(frozen=True)
class PurposeState:
    """One purpose of the main session: its mark (`off` for none), the mark's live
    threshold in tokens for the session (`UNKNOWN` with `reason` when it can't be said),
    and its state, `fired_at` set when fired. `estimated` holds the words of a threshold
    that is an estimate (`moxi_usage.estimates.words`), else None."""

    purpose: str
    mark: str
    state: str
    threshold: Any = UNKNOWN
    fired_at: float | None = None
    reason: str | None = None
    estimated: str | None = None

    def as_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {"purpose": self.purpose, "mark": self.mark,
                               "state": self.state}
        if self.threshold is UNKNOWN:
            if self.mark != OFF:
                out["unknown"] = ["threshold"]
        else:
            out["threshold"] = self.threshold
        if self.fired_at is not None:
            out["fired_at"] = self.fired_at
        if self.reason is not None:
            out["reason"] = self.reason
        if self.estimated is not None:
            out["estimated"] = self.estimated
        return out


@dataclass(frozen=True)
class MarkState:
    """A session's marks: `purposes` (the notice, then the crossing), the context they
    are measured against (`tokens` and `model`, `UNKNOWN` when it can't be read, with
    `reason`), and `agents`, each agent's fired purposes by agent id."""

    session_id: str
    harness: str | None
    marks_from: str
    purposes: tuple[PurposeState, ...]
    tokens: Any = UNKNOWN
    model: Any = UNKNOWN
    agents: Mapping[str, Mapping[str, float]] = field(default_factory=dict)
    path: str | None = None
    reason: str | None = None

    def purpose(self, name: str) -> PurposeState:
        return next(p for p in self.purposes if p.purpose == name)

    def lines(self) -> list[str]:
        """The text form: one line for the context, one per purpose, one per agent."""
        if self.tokens is UNKNOWN:
            out = [f"context unknown: {self.reason}"]
        else:
            model = self.model if self.model is not UNKNOWN else "model unknown"
            out = [f"context {self.tokens:,} ({model})"]
        for p in self.purposes:
            if p.mark == OFF:
                out.append(f"{p.purpose}: off")
                continue
            limit = (f"{p.threshold:,}" if p.threshold is not UNKNOWN
                     else f"threshold unknown: {p.reason}")
            state = p.state if p.fired_at is None else f"fired {_moment(p.fired_at)}"
            said = f" ({p.estimated})" if p.estimated is not None else ""
            out.append(f"{p.purpose}: {p.mark} at {limit}, {state}{said}")
        for agent_id, purposes in sorted(self.agents.items()):
            for name, at in sorted(purposes.items()):
                out.append(f"agent {agent_id}: {name} fired {_moment(at)}")
        out.append(f"marks from {self.marks_from}")
        return out

    def as_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {"session_id": self.session_id, "harness": self.harness,
                               "marks_from": self.marks_from,
                               "purposes": [p.as_dict() for p in self.purposes],
                               "agents": {k: dict(v) for k, v in self.agents.items()},
                               "path": self.path}
        unknown = []
        for name in ("tokens", "model"):
            value = getattr(self, name)
            if value is UNKNOWN:
                unknown.append(name)
            else:
                out[name] = value
        if self.reason is not None:
            out["reason"] = self.reason
        if unknown:
            out["unknown"] = unknown
        return out


@dataclass(frozen=True)
class Fired:
    """One session's file of fired purposes: `readers` maps `main` or an agent id to its
    fired purposes, each `{mark, fired_at, tokens, threshold, model}`."""

    path: str
    harness: str | None
    session_id: str | None
    updated_at: float | None
    marks: Mapping[str, str]
    readers: Mapping[str, Mapping[str, Mapping[str, Any]]]

    def as_dict(self) -> dict[str, Any]:
        return {"path": self.path, "harness": self.harness, "session_id": self.session_id,
                "updated_at": self.updated_at, "marks": dict(self.marks),
                "readers": {k: dict(v) for k, v in self.readers.items()}}


@dataclass(frozen=True)
class PurposeFiring:
    """One public purpose's firing in a session; `fired_at` is None when it did not fire."""

    purpose: str
    mark: str | None = None
    fired_at: float | None = None

    def as_dict(self) -> dict[str, Any]:
        return {"purpose": self.purpose, "mark": self.mark, "fired_at": self.fired_at}


@dataclass(frozen=True)
class FiredPurposes:
    """A session's independent notice and queue-stop firings."""

    session_id: str
    harness: str | None
    purposes: tuple[PurposeFiring, PurposeFiring]

    def purpose(self, name: str) -> PurposeFiring:
        return next(purpose for purpose in self.purposes if purpose.purpose == name)

    def as_dict(self) -> dict[str, Any]:
        return {"session_id": self.session_id, "harness": self.harness,
                "purposes": [purpose.as_dict() for purpose in self.purposes]}


# --- one session's restart point ----------------------------------------------------------

@dataclass(frozen=True)
class SessionPoint:
    """One session's restart point, or one of its agents': `point`, the live
    calculation's `Point` over the reader's calls (None when the session or agent was not
    found or its file can't be read), `harness` the harness that held it, `path` the file
    read. `found` is false, with `reason`, when the session is in no harness asked or in
    more than one, or the agent is not among its subagents; a file that can't be read is
    found, with `reason` and no point."""

    session_id: str
    harness: str | None
    agent_id: str | None = None
    point: Any = None
    path: str | None = None
    reason: str | None = None
    found: bool = True

    def as_dict(self) -> dict[str, Any]:
        """`{harness, session, agent, path, found}` and the point's own fields (`model`,
        `context_tokens`, `calls`, `cycle`, `S`, `P`, `g`, `g_calls`, `starting_growth`,
        `w`, `r`, `n_star`, `marks`), with `reason` when there is no restart point."""
        out: dict[str, Any] = {"harness": self.harness, "session": self.session_id,
                               "agent": self.agent_id, "path": self.path,
                               "found": self.found}
        if self.point is not None:
            out.update(self.point.as_dict())
        if self.reason is not None:
            out["reason"] = self.reason
        elif self.point is not None and self.point.reason is not None:
            out["reason"] = self.point.reason
        return out

    def lines(self) -> list[str]:
        """The text of `moxi usage restart-point SESSION`: the reader and its context,
        its own numbers, then the restart interval and each mark, or why there is none."""
        from .thresholds import SETTLE_CALL, STARTING_GROWTH_TOKENS, STARTING_WEIGHT_CALLS

        who = f"session {_short(self.session_id)}"
        if self.agent_id is not None:
            who += f" agent {_short(self.agent_id)}"
        found = self.point
        if found is None:
            return [f"{who}: {self.reason}"]
        model = found.model or "model unknown"
        head = f"{who} ({self.harness}, {model})"
        if found.context:
            head += (f"   context {listener.thousands(found.context)}k, call {found.calls}, "
                     f"cycle {found.cycle}")
        out = [head]
        if found.s is not None:
            at = min(found.cycle_calls, SETTLE_CALL)
            settled = "" if found.cycle_calls >= SETTLE_CALL else ", not settled yet"
            out.append(
                f"own numbers: S {found.s:,} at call {at}{settled}, P {found.p:,.0f}, "
                f"g {found.g:,.0f} a call over {found.g_calls} calls (the starting "
                f"{STARTING_GROWTH_TOKENS:,} counts as {STARTING_WEIGHT_CALLS}), "
                f"w {_decimal(found.w)}, r {_decimal(found.r)}")
        if found.reason is not None:
            out.append(f"no restart point: {found.reason}")
            return out
        cells = [f"{name} {each.tokens:,}" for name, each in found.marks.items()]
        out.append(f"restart every {found.n_star:.1f} calls   " + "   ".join(cells))
        return out


def _short(value: str) -> str:
    shown = listener.AGENT_SHOWN
    return value[:shown] + "…" if len(value) > shown + 1 else value


def _decimal(value: float) -> str:
    return str(round(value, 3))


def _reader_calls(sessions: Any, source: Any, *, own_chain_only: bool,
                  providers: list | None = None) -> list:
    """Every call of a reader's file, in file order: each request with a context above 0,
    synthetic and carried parent requests left out, and on the main session's file
    sidechain ones too. With `providers`, the provider each call's request names, where
    one does, is appended to it."""
    from .thresholds import call_of

    calls = []
    for record in sessions.records(source, kinds=("request",)):
        if own_chain_only and record.sidechain is True or record.synthetic is True:
            continue
        if listener.carried_request(record):
            continue
        call = call_of(record)
        if call is not None:
            calls.append(call)
            provider = getattr(record, "provider", None)
            if providers is not None and isinstance(provider, str) and provider:
                providers.append(provider)
    return calls


def session_restart_point(session_id: str, *, agent_id: str | None = None,
                          harness: str | None = None,
                          env: Mapping[str, str] | None = None,
                          session_roots: Mapping[str, Any] | None = None,
                          marks: Any = None) -> SessionPoint:
    """The restart point of `session_id`, or of its agent `agent_id`, worked out from its
    own calls. `harness` is one of `HARNESSES`; None asks each, and a session
    more than one holds is not found. `marks` are the marks worked out (named marks or
    multiples `<k>x`), the three named marks when None. Raises `moxi.config.ConfigError`
    when sessions' or usage's config cannot be read."""
    return _restart_point(session_id, agent_id=agent_id, harness=harness, env=env,
                          session_roots=session_roots, marks=marks)


def _restart_point(session_id: str, *, agent_id: str | None = None,
                   harness: str | None = None, env: Mapping[str, str] | None = None,
                   session_roots: Mapping[str, Any] | None = None, marks: Any = None,
                   providers: list | None = None) -> SessionPoint:
    """`session_restart_point`, and with `providers` the providers its calls' requests
    name appended to it, in file order."""
    from moxi_sessions import api as sessions

    from . import thresholds
    from .context import HARNESSES, _agent, _source

    if harness is not None and harness not in HARNESSES:
        raise ValueError(f"{harness!r} is not a harness ({', '.join(HARNESSES)})")
    source, held_by, why = _source(
        sessions, session_id, harness, session_roots=session_roots)
    if source is None:
        return SessionPoint(session_id, None, agent_id, reason=why, found=False)
    if agent_id is not None:
        entry, why = _agent(sessions, source, agent_id)
        if entry is None:
            return SessionPoint(session_id, held_by, agent_id, reason=why, found=False)
        source = entry.source
    path = getattr(source, "path", None)
    path = str(path) if path is not None else None
    try:
        calls = _reader_calls(sessions, source, own_chain_only=agent_id is None,
                              providers=providers)
    except (sessions.Unreadable, OSError) as exc:
        return SessionPoint(session_id, held_by, agent_id, path=path,
                            reason=f"the session's records cannot be read: {exc}")
    found = thresholds.point(thresholds.fold(calls), env=env,
                             marks=thresholds.MARKS if marks is None else marks)
    return SessionPoint(session_id, held_by, agent_id, point=found, path=path)


# --- one session ------------------------------------------------------------------------

def _live_marks(session_id: str) -> dict[str, str | None] | None:
    """The session's own stamps, read from its live endpoint through turns; None when
    turns is absent, the session is not live, or its endpoint can't say."""
    from moxi import modules

    if not modules.available("turns"):
        return None
    found = modules.load("turns")
    if not found.ok or found.api is None:
        return None
    try:
        session = found.api.find(session_id=session_id)
        if session is None:
            return None
        with session:
            return session.env([listener.WARN_AT_ENV, listener.CROSSING_AT_ENV])
    except Exception:  # noqa: BLE001 - an endpoint that can't say leaves the record
        return None


def _record(session_id: str, harness: str | None,
            env: Mapping[str, str] | None) -> tuple[dict | None, str | None, str | None]:
    """The session's fired-purposes file: (document, path, harness)."""
    for name in ((harness,) if harness else harnesses.SESSIONS):
        path = listener.state_file(name, session_id, env)
        if path is None:
            continue
        doc = listener.read_record(path)
        if doc is not None:
            return doc, str(path), name
    return None, None, None


def _in_force(session_id: str, doc: dict | None,
              live: dict | None) -> tuple[str, str, str]:
    """(notice mark, crossing mark, where they came from), each mark `off` for none."""
    from .thresholds import is_mark

    if live is not None:
        notice, crossing = listener.selected(live)
        return notice or OFF, crossing or OFF, FROM_SESSION
    marks = doc.get("marks") if isinstance(doc, dict) else None
    if isinstance(marks, dict):
        notice, crossing = marks.get(listener.NOTICE), marks.get(listener.CROSSING)
        return (notice if is_mark(notice) else OFF,
                crossing if is_mark(crossing) else OFF, FROM_RECORD)
    return OFF, OFF, FROM_NOTHING


def mark(session_id: str, *, harness: str | None = None,
         env: Mapping[str, str] | None = None, live: bool = True,
         session_roots: Mapping[str, Any] | None = None) -> MarkState:
    """The main session's marks in force, their thresholds, its current context and each
    purpose's state; its agents' fired purposes. `live=False` skips asking turns for the
    session's own stamps. Raises `moxi.config.ConfigError` when a config can't be read."""
    from .context import context

    ctx = context(session_id, harness=harness, env=env,
                  session_roots=session_roots)
    held_by = ctx.harness or harness
    doc, path, file_harness = _record(session_id, held_by, env)
    held_by = held_by or file_harness
    notice, crossing, marks_from = _in_force(
        session_id, doc, _live_marks(session_id) if live else None)
    readers = doc.get("readers") if isinstance(doc, dict) else None
    readers = readers if isinstance(readers, dict) else {}
    main = readers.get(listener.MAIN_READER)
    main = main if isinstance(main, dict) else {}
    model = ctx.model
    wanted_marks = sorted({m for m in (notice, crossing) if m != OFF})
    providers: list = []
    live_point = (_restart_point(session_id, harness=held_by, env=env,
                                 session_roots=session_roots, marks=wanted_marks,
                                 providers=providers) if wanted_marks else None)
    if live_point is not None and live_point.point is not None:
        reported = ctx.window if ctx.window is not UNKNOWN else None
        listener.bound_thresholds(live_point.point, hard_mark=None,
                                  reported_window=reported,
                                  provider=providers[-1] if providers else None, env=env)
    purposes = []
    for name, wanted in ((listener.NOTICE, notice), (listener.CROSSING, crossing)):
        if wanted == OFF:
            purposes.append(PurposeState(name, OFF, OFF))
            continue
        said = None
        if live_point is None or live_point.point is None:
            limit, why = UNKNOWN, live_point.reason if live_point is not None else None
        else:
            found = live_point.point.marks[wanted]
            limit = found.tokens if found.tokens is not None else UNKNOWN
            why = found.reason
            if limit is not UNKNOWN:
                said = listener.estimate_words(live_point.point, wanted)
        rec = main.get(name)
        fired_at = (rec.get("fired_at") if isinstance(rec, dict) and rec.get("mark") == wanted
                    else None)
        fired_at = float(fired_at) if isinstance(fired_at, (int, float)) else None
        purposes.append(PurposeState(name, wanted, FIRED if fired_at is not None else ARMED,
                                     limit, fired_at, why, said))
    agents = {}
    for key, value in readers.items():
        if key == listener.MAIN_READER or not isinstance(value, dict):
            continue
        times = {name: float(rec["fired_at"]) for name, rec in value.items()
                 if isinstance(rec, dict) and isinstance(rec.get("fired_at"), (int, float))}
        if times:
            agents[key] = times
    return MarkState(session_id, held_by, marks_from, tuple(purposes), tokens=ctx.tokens,
                     model=model, agents=agents, path=path,
                     reason=ctx.reason if ctx.tokens is UNKNOWN else None)


# --- every session ----------------------------------------------------------------------

def fired(env: Mapping[str, str] | None = None) -> list[Fired]:
    """Every session's file of fired purposes, newest first."""
    marks_dir = listener.state_dir(env)
    try:
        names = sorted(n for n in os.listdir(marks_dir) if n.endswith(".json"))
    except OSError:
        return []
    out = []
    for name in names:
        path = marks_dir / name
        doc = listener.read_record(path)
        if doc is None:
            continue
        readers = doc.get("readers") if isinstance(doc.get("readers"), dict) else {}
        marks = doc.get("marks") if isinstance(doc.get("marks"), dict) else {}
        updated = doc.get("updated_at")
        out.append(Fired(str(path), doc.get("harness"), doc.get("session_id"),
                         float(updated) if isinstance(updated, (int, float)) else None,
                         marks, readers))
    out.sort(key=lambda f: -(f.updated_at or 0.0))
    return out


def fired_purposes(session_id: str, *, harness: str | None = None,
                   env: Mapping[str, str] | None = None) -> FiredPurposes:
    """The session's notice and queue-stop purposes, read independently from their
    records. A self-relaunch stop is not a queue stop. Nothing is created or changed."""
    doc, _path, file_harness = _record(session_id, harness, env)
    held_by = harness or file_harness
    readers = doc.get("readers") if isinstance(doc, dict) else None
    readers = readers if isinstance(readers, dict) else {}
    main = readers.get(listener.MAIN_READER)
    main = main if isinstance(main, dict) else {}
    notice_record = main.get(listener.NOTICE)
    notice_record = notice_record if isinstance(notice_record, dict) else {}
    notice_at = notice_record.get("fired_at")
    notice_at = float(notice_at) if isinstance(notice_at, (int, float)) else None
    notice_mark = notice_record.get("mark")
    notice_mark = notice_mark if isinstance(notice_mark, str) else None

    from . import stop

    stop_record = None
    for name in ((held_by,) if held_by else harnesses.SESSIONS):
        path = stop.latch_file(name, session_id, env)
        found = stop.read_latch(path) if path is not None else None
        if found is not None:
            stop_record, held_by = found, name
            break
    queue_at = queue_mark = None
    if isinstance(stop_record, dict) and stop_record.get("purpose") == stop.QUEUE:
        value = stop_record.get("fired_at")
        queue_at = float(value) if isinstance(value, (int, float)) else None
        value = stop_record.get("mark")
        queue_mark = value if isinstance(value, str) else None
    return FiredPurposes(session_id, held_by, (
        PurposeFiring(NOTICE_PURPOSE, notice_mark, notice_at),
        PurposeFiring(QUEUE_STOP_PURPOSE, queue_mark, queue_at),
    ))


def session_readers() -> tuple[str, ...]:
    """The harnesses whose session context, restart point and fired purposes usage reads."""
    return harnesses.SESSIONS


@dataclass(frozen=True)
class Swept:
    """What one sweep deleted, and the fired-mark files it kept: `marks` fired-mark files,
    `ceiling` agents' ceiling markers, `stops` stop latches."""

    marks: int = 0
    ceiling: int = 0
    kept: int = 0
    problems: tuple[str, ...] = ()
    stops: int = 0


def sweep(*, now: float, marks_days: float, ceiling_days: float,
          env: Mapping[str, str] | None = None) -> Swept:
    """Delete the fired-mark files and the stop latches (and their lock files) last
    changed more than `marks_days` days before `now`, and each agent's ceiling markers,
    `ceiling/<session>/<agent>/`, last changed more than `ceiling_days` before it; a
    session directory left empty goes too. Never raises: a file that can't be deleted is
    named in `problems`."""
    problems: list[str] = []
    swept_marks = kept = swept_ceiling = 0
    marks_dir = listener.state_dir(env)
    try:
        names = os.listdir(marks_dir)
    except FileNotFoundError:
        names = []
    except OSError as exc:
        names = []
        problems.append(f"{marks_dir}: {exc}")
    oldest = now - marks_days * _DAY
    for name in names:
        path = os.path.join(marks_dir, name)
        try:
            st = os.lstat(path)
            if st.st_mtime < oldest:
                os.remove(path)
                swept_marks += name.endswith(".json")
            elif name.endswith(".json"):
                kept += 1
        except FileNotFoundError:
            continue
        except OSError as exc:
            problems.append(f"{path}: {exc}")
    from .ceiling import sweep as sweep_ceiling

    swept_ceiling, more = sweep_ceiling(now=now, max_age_days=ceiling_days, env=env)
    problems.extend(more)
    from .stop import sweep as sweep_stops

    swept_stops, more = sweep_stops(now=now, max_age_days=marks_days, env=env)
    problems.extend(more)
    return Swept(swept_marks, swept_ceiling, kept, tuple(problems), swept_stops)


def _moment(epoch: float) -> str:
    from moxi import times

    return times.moment(epoch)


__all__ = [
    "ARMED",
    "FIRED",
    "FROM_NOTHING",
    "FROM_RECORD",
    "FROM_SESSION",
    "Fired",
    "FiredPurposes",
    "MarkState",
    "NOTICE_PURPOSE",
    "OFF",
    "PurposeFiring",
    "PurposeState",
    "QUEUE_STOP_PURPOSE",
    "SessionPoint",
    "Swept",
    "fired",
    "fired_purposes",
    "mark",
    "session_readers",
    "session_restart_point",
    "sweep",
]
