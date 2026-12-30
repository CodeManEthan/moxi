"""A launched session's state: its relaunch, recycle, keep-warm and handoff prompt, and
whether it needs a look.

    state(session_id) -> SessionState     # any launched session, found as an act finds it
    show(session_id=None) -> Result       # moxi launcher show [SESSION_ID|REQUEST_ID] [--json]

Read from the launch log. **Its live reads are three.** An id no launch holds is asked of
turns, and its live session's `claude` process names the launch (`target.resolve`), so a
session's current id resolves before its launch has learned it. The job test of an open
run shows an open run whose job is gone as `stale`. For a launch that keeps warm, cache's
read of the session's lifetime says when a lifetime has no keep-warm window.

- `relaunch`: the open relaunch run's state (`armed`, `waiting: <word>`, `acting`,
  `stale`), or the last relaunch's outcome (the one that made this launch, when the
  launch has none of its own), with any notice that was refused and a note that was not
  taken.
- `recycle`: the options in force, the last expiry or limit run, and when the session
  was last told to recycle itself at its limit. A `relaunch` launch told at its mark
  shows it, its `warn_at` (`relaunch (2x)`); one whose session can recycle itself but
  warns at no mark shows `relaunch (armed, no warning)`: its self relaunch is accepted
  and it is never told.
- `keep_warm`: on or off (`keepwarm.on`: launched with it on; off
  wherever keep-warm can't act on this install, `keepwarm.can_act`), the open holds of
  the launch chain by name, the last run of nudges, and the last verdict.
- `handoff_before_expiry`: on where the launch took the row of that name (a launch that
  left it out holds `off`), and `prompted_at`, when the session was asked for its handoff:
  the time of the prompt whose mark stands (`handoff_prompt.prompted_at`), None before a
  prompt and again once new work has lifted the mark. `moxi launcher show` prints
  `handoff before expiry on; prompted at <time>`, without the time while there is none,
  and no line for a launch that has it off. The prompt's run is no keep-warm run: the
  `keep warm:` line never shows it.

`moxi launcher show` adds, for an ACP launch of a harness whose mode row takes fewer values
there (`compose.acp.ACP_MODE_VALUES`), the row's recorded value, its `mode_from_defaults`
mark, and whether the launch left it out (`not_applied`): a line, and `mode` in its JSON.

**`red` is true exactly when the latest ended run on the launch ended `blocked`, or in an
outcome that needs a look, and no later run on it ended well.** The outcomes that need a
look are the failed ones (`failed`, `not-exited`, `exit-pending` and an exit's
`at-dialog`, `relaunch-failed`, `first-turn-not-sent`, `gone`, `error`), `unconfirmed`
(the act may or may not have run), and a run whose note to its session was not taken
(`note-not-taken`; the run keeps its own outcome, and the note is its event). The run
that made the launch counts as the launch's first. The word shown is `blocked` or
`failed`, never `held`; `why` is the run's word and detail, and `since` when it began.

No status-line file is written: the page and its components read this.
"""

from __future__ import annotations

import os
import sqlite3
from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass, field
from typing import Any

from moxi import exit as codes
from moxi import proc, times

from . import (jobcap, keepwarm, live, notices, relaunch, selfrecycle, slots, store,
               target)
from .recycle import LOOK, cache_read

#: The outcomes, beside `blocked`, after which a launch needs a look.
FAILED = ("failed", "not-exited", "exit-pending", "at-dialog", "relaunch-failed",
          "first-turn-not-sent", "gone", "error", "unconfirmed")
#: A run whose note to its session was not taken reads as this.
NOTE_NOT_TAKEN = "note-not-taken"
#: The run modes of recycle's runs: `limit` is a compact at the context limit, which the
#: launcher no longer makes; its runs show until `records.keep_days` prunes them.
RECYCLE_MODES = ("expiry", "limit")
#: How `at limit` reads for a launch recorded with `recycle_at_limit = compact`, a value
#: that no longer acts.
RETIRED_AT_LIMIT = "compact (no longer acts)"


@dataclass(frozen=True)
class RunLine:
    """One run as the state shows it: its id, kind and mode, where it stands (`state`:
    the open run's state, `stale`, or `ended`), its outcome, word and detail, and when it
    started and last moved."""

    run_id: str
    kind: str
    mode: str
    state: str
    outcome: str | None
    word: str | None
    detail: str | None
    created_at: str
    updated_at: str

    @property
    def said(self) -> str:
        """Where the run stands, in a few words."""
        said = self.state if self.state != "ended" else (self.outcome or "ended")
        if self.word and self.word != said:
            said += f" ({self.word})"
        return said


@dataclass(frozen=True)
class RelaunchState:
    """`state` is the open relaunch run's (`armed`, `waiting: <word>`, `acting`, `stale`)
    or the last relaunch's outcome, None when there is none; `run` that run; `made_by`
    the run that made this launch; `notices_refused` the recipients of each notice that
    was refused; `note_not_taken` whether its note to the session was not taken."""

    state: str | None
    run: RunLine | None = None
    made_by: str | None = None
    notices_refused: tuple[str, ...] = ()
    note_not_taken: bool = False


@dataclass(frozen=True)
class RecycleState:
    """The options in force (`at_limit` as `RETIRED_AT_LIMIT` for a recorded `compact`);
    the last expiry or limit run; when the session was last told to recycle itself at its
    limit; and `mark`, the launch's `warn_at` where a `relaunch` launch is told at it
    (`selfrecycle.missing_of_row` with `told`), else None."""

    on_expiry: str
    at_limit: str
    last: RunLine | None = None
    told_at: str | None = None
    mark: str | None = None


@dataclass(frozen=True)
class KeepWarmState:
    """`on` (`keepwarm.on`: launched with keep-warm on, where keep-warm can act on this
    install, `keepwarm.can_act`); the open holds of the launch chain by name; `nudges`,
    the length of the last run
    of nudges; the last keep-warm run; and `window`, set to `no window: lifetime <n> s`
    when the session's cache lifetime leaves keep-warm no window."""

    on: bool
    holds: tuple[str, ...] = ()
    nudges: int = 0
    last: RunLine | None = None
    window: str | None = None

    @property
    def said(self) -> str:
        if not self.on:
            return "off"
        return f"on ({self.window})" if self.window else "on"


@dataclass(frozen=True)
class HandoffPromptState:
    """`on`: the launch took `handoff_before_expiry` (`handoff_prompt.ROW`) on; a launch
    that left it out reads off. `prompted_at`: when the prompt whose mark stands went,
    None with no standing mark."""

    on: bool
    prompted_at: str | None = None

    def said(self) -> str | None:
        """The state's line, None for a launch that has the setting off."""
        if not self.on:
            return None
        if self.prompted_at is None:
            return "handoff before expiry on"
        return f"handoff before expiry on; prompted at {times.moment(self.prompted_at)}"


@dataclass(frozen=True)
class ModeState:
    """An ACP launch's mode row as its launch recorded it: the row's name, its value,
    whether it carries the `mode_from_defaults` mark (`presets.MODE_FROM_DEFAULTS`), and
    whether the launch gave it to the host (not in `not_applied`)."""

    row: str
    value: str
    mode_from_defaults: bool
    applied: bool

    @property
    def said(self) -> str:
        words = (f"{self.row}: {self.value}; mode_from_defaults: "
                 f"{'true' if self.mode_from_defaults else 'false'}")
        return words if self.applied else f"{words}; not applied"


@dataclass(frozen=True)
class OperatorTell:
    """One direct operator tell: its key, copy state, ring answer and explanation."""

    key: tuple[str, ...]
    copy: str
    ring: str
    why: str | None = None

    @property
    def red(self) -> bool:
        return self.ring != "rung"

    @property
    def said(self) -> str:
        key = "/".join(self.key) or "unknown"
        words = f"operator: {'red, ' if self.red else ''}{key}: copy {self.copy}, ring {self.ring}"
        return f"{words} ({self.why})" if self.why else words


@dataclass(frozen=True)
class SessionState:
    """A launched session's state. `red` says it needs a look; `word` is `blocked` or
    `failed` when it does; `why` is the run's word and detail and `since` when it began;
    `run_id` the run that made it red."""

    session_id: str
    request_id: str
    relaunch: RelaunchState
    recycle: RecycleState
    keep_warm: KeepWarmState
    red: bool
    handoff_before_expiry: HandoffPromptState = HandoffPromptState(on=False)
    operators: tuple[OperatorTell, ...] = ()
    since: str | None = None
    why: str | None = None
    word: str | None = None
    run_id: str | None = field(default=None)

    def as_json(self) -> dict[str, Any]:
        return asdict(self)

    def lines(self) -> tuple[str, ...]:
        """What `moxi launcher show` prints."""
        head = (f"session {self.session_id} (launch {self.request_id}): " if self.session_id
                else f"launch {self.request_id} (no session id): ")
        head += (f"red, {self.word} since {times.moment(self.since)}: {self.why}"
                 if self.red else "ok")
        relaunched = self.relaunch
        line = f"relaunch: {relaunched.state or 'none'}"
        run = relaunched.run
        if run is not None and run.detail and run.state == "ended":
            line += f": {run.detail}"
        if relaunched.note_not_taken:
            line += "; its note to the session was not taken"
        if relaunched.notices_refused:
            line += f"; notice refused by {', '.join(relaunched.notices_refused)}"
        recycled = self.recycle
        rec = f"recycle: on expiry {recycled.on_expiry}, at limit {recycled.at_limit}"
        if recycled.mark:
            rec += f" ({recycled.mark})"
        last = recycled.last
        if last is not None:
            rec += f"; last: {last.kind} {last.said} at {times.moment(last.updated_at)}"
        if recycled.told_at:
            rec += f"; told to recycle itself at {times.moment(recycled.told_at)}"
        warm = self.keep_warm
        kw = f"keep warm: {warm.said}"
        if warm.on:
            kw += f"; holds: {', '.join(warm.holds) or 'none'}"
            if warm.nudges:
                kw += f"; nudges in a row: {warm.nudges}"
            if warm.last is not None:
                kw += f"; last: {warm.last.said} at {times.moment(warm.last.updated_at)}"
        handoff = self.handoff_before_expiry.said()
        return (head, line, rec, kw, *((handoff,) if handoff else ()),
                *(tell.said for tell in self.operators))


# -- the read ---------------------------------------------------------------------------


def state(session_id: str, *, conn: sqlite3.Connection | None = None,
          slots_api: Any = LOOK, cache: Any = LOOK,
          caller_env: Mapping[str, str] | None = None,
          turns: Any | None = None) -> SessionState:
    """The state of the launched session or request id `session_id`, its launch found as
    an act finds it (`target.resolve_launch`): by the launch log, else by the `claude`
    process serving the live session of that id, else by request id. Raises
    `target.NotLaunched` when none finds a launch. `turns` stands in for turns' API."""
    env = dict(os.environ if caller_env is None else caller_env)
    with relaunch._store(conn) as c:
        row = target.resolve_launch(c, session_id, turns=turns)
        if row is None:
            raise target.NotLaunched()
        return of_launch(c, row, slots_api=slots_api, cache=cache, caller_env=env)


def of_launch(conn: sqlite3.Connection, row: store.LaunchRow, *, slots_api: Any = LOOK,
              cache: Any = LOOK, caller_env: Mapping[str, str] | None = None) -> SessionState:
    """The state of the launch `row` (`newest_session_id` set when it came from
    `target.resolve` or a `target.Target`)."""
    from . import job

    env = dict(os.environ if caller_env is None else caller_env)
    api = slots.api() if slots_api is LOOK else slots_api
    gone = lambda j: job.gone(j, slots_api=api)  # noqa: E731
    own = store.runs(conn, request_id=row.request_id)
    made = store.made_by(conn, row.request_id)
    runs = own + ([made] if made is not None else [])
    lines = {r.run_id: line(r, gone) for r in runs}
    sid = row.newest_session_id or row.session_id or ""
    red = _red(conn, runs)
    return SessionState(
        session_id=sid, request_id=row.request_id,
        relaunch=_relaunch(conn, own, made, lines),
        recycle=_recycle(conn, row, own, lines),
        keep_warm=_keep_warm(conn, row, own, lines, sid, cache, env),
        handoff_before_expiry=_handoff_prompt(conn, row, sid),
        red=red is not None, since=red[1] if red else None, why=red[2] if red else None,
        word=red[0] if red else None, run_id=red[3] if red else None,
        operators=_operators(conn, runs))


def mode_of(row: store.LaunchRow) -> ModeState | None:
    """The mode row of an ACP launch whose harness takes fewer values there, as its row
    recorded it; None for any other launch."""
    from . import presets
    from .compose import acp

    if row.target != acp.TARGET or row.harness not in acp.ACP_MODE_VALUES:
        return None
    name = acp.ACP_MODE_VALUES[row.harness][0]
    left = row.values.get("not_applied") or ()
    value = row.values.get(name)
    return ModeState(name, str(value) if value is not None else "",
                     mode_from_defaults=row.values.get(presets.MODE_FROM_DEFAULTS) is True,
                     applied=name not in left)


def line(run: store.Run, gone: Any) -> RunLine:
    """`run` as the state shows it: an open run whose job is gone is `stale`."""
    shown = run.state
    if run.open and store.run_stale(run, gone):
        shown = "stale"
    return RunLine(run.run_id, run.kind, run.mode, shown, run.outcome, run.word, run.detail,
                   run.created_at, run.updated_at)


def note_not_taken(events: Sequence[store.RunEvent]) -> store.RunEvent | None:
    """The run's last `note` event when its note was tried and not taken, else None."""
    notes = [e for e in events if e.kind == "note"]
    if notes and notes[-1].detail.get("verdict") not in ("taken", notices.NOT_SENT):
        return notes[-1]
    return None


def _operators(conn: sqlite3.Connection, runs: Sequence[store.Run]) -> tuple[OperatorTell, ...]:
    """The direct operator tells on these runs, oldest first."""
    events = [event for run in runs for event in store.run_events(conn, run.run_id)
              if event.kind == "operator"]
    events.sort(key=lambda event: (event.at, event.id))
    return tuple(OperatorTell(
        key=tuple(str(word) for word in event.detail.get("key") or ()),
        copy=str(event.detail.get("copy") or "none"),
        ring=str(event.detail.get("ring") or "off"),
        why=str(event.detail["why"]) if event.detail.get("why") else None)
        for event in events)


def _red(conn: sqlite3.Connection,
         runs: Sequence[store.Run]) -> tuple[str, str, str, str] | None:
    """`(word, since, why, run id)` when the latest ended run needs a look, else None.
    `runs` come newest first."""
    ended = [r for r in runs if not r.open]
    if not ended:
        return None
    run = ended[0]
    if run.outcome == "blocked":
        return "blocked", run.created_at, _why(run.word, run.detail), run.run_id
    if run.outcome in FAILED:
        return "failed", run.updated_at, _why(run.word or run.outcome, run.detail), run.run_id
    note = note_not_taken(store.run_events(conn, run.run_id))
    if note is not None:
        said = note.detail.get("why") or note.detail.get("verdict") or ""
        return "failed", note.at, _why(NOTE_NOT_TAKEN, said), run.run_id
    return None


def _why(word: str | None, detail: str | None) -> str:
    return f"{word}: {detail}" if word and detail else (word or detail or "")


def _relaunch(conn: sqlite3.Connection, own: Sequence[store.Run], made: store.Run | None,
              lines: Mapping[str, RunLine]) -> RelaunchState:
    relaunches = [r for r in own if r.kind == "relaunch"]
    run = relaunches[0] if relaunches else made
    if run is None:
        return RelaunchState(None)
    shown = lines[run.run_id]
    events = store.run_events(conn, run.run_id)
    if shown.state == "waiting":
        waits = [e for e in events if e.kind == "wait"]
        said = f"waiting: {waits[-1].detail.get('word')}" if waits else "waiting"
    elif shown.state == "ended":
        said = shown.said
    else:
        said = shown.state
    refused = tuple(", ".join(e.detail.get("to") or ()) or "?" for e in events
                    if e.kind == "notice-refused")
    return RelaunchState(said, shown, made.run_id if made is not None else None, refused,
                         note_not_taken(events) is not None)


def _recycle(conn: sqlite3.Connection, row: store.LaunchRow, own: Sequence[store.Run],
             lines: Mapping[str, RunLine]) -> RecycleState:
    values = row.values
    last = next((lines[r.run_id] for r in own if r.mode in RECYCLE_MODES), None)
    told = [e.at for e in store.events(conn, row.request_id) if e.kind == "recycle-told"]
    at_limit = str(values.get("recycle_at_limit") or "off")
    mark = None
    if at_limit == selfrecycle.RELAUNCH and _armed_untold(row):
        at_limit = ARMED_UNTOLD
    elif at_limit == selfrecycle.RELAUNCH and selfrecycle.missing_of_row(row, told=True) is None:
        mark = str(values.get(selfrecycle.WARN_AT))
    elif at_limit == "compact":
        at_limit = RETIRED_AT_LIMIT
    return RecycleState(
        on_expiry=str(values.get("recycle_on_expiry") or "off"), at_limit=at_limit,
        last=last, told_at=told[-1] if told else None, mark=mark)


#: The `at limit` of a `relaunch` launch whose session can recycle itself but warns at no
#: mark: its self relaunch is accepted, and nothing tells it when.
ARMED_UNTOLD = "relaunch (armed, no warning)"


def _armed_untold(row: store.LaunchRow) -> bool:
    """Whether the launch `row` is armed to relaunch itself and never told
    (`selfrecycle.missing_of_row` holds, but not with `told`)."""
    if selfrecycle.missing_of_row(row) is not None:
        return False
    told = selfrecycle.missing_of_row(row, told=True)
    return told is not None and told.item == selfrecycle.NO_MARK


def _keep_warm(conn: sqlite3.Connection, row: store.LaunchRow, own: Sequence[store.Run],
               lines: Mapping[str, RunLine], sid: str, cache: Any,
               env: Mapping[str, str]) -> KeepWarmState:
    from . import handoff_prompt

    # On only where keep-warm can act: a launch on an install without turns or cache is
    # nudged by nothing, whatever its row says.
    if not (keepwarm.can_act(row) and keepwarm.on(conn, row, sid)):
        return KeepWarmState(on=False)
    warm = [r for r in own if r.kind == keepwarm.KIND and r.mode != handoff_prompt.MODE]
    nudged = next((r for r in warm if r.outcome == "nudged"), None)
    nudges = (len(keepwarm.run_of_nudges(conn, row.request_id, nudged.session_id, None))
              if nudged is not None else 0)
    window = None
    if sid:
        clock = cache_read(cache, row, sid, env, store=LOOK)
        ttl = getattr(clock, "ttl_s", None) if clock is not None else None
        if keepwarm.no_window(ttl):
            window = f"no window: lifetime {ttl:g} s"
    # Holds count wherever keep-warm is on.
    holds = tuple(store.open_holds(conn, row.request_id))
    return KeepWarmState(on=True, holds=holds, nudges=nudges,
                         last=lines[warm[0].run_id] if warm else None, window=window)


def _handoff_prompt(conn: sqlite3.Connection, row: store.LaunchRow,
                    sid: str) -> HandoffPromptState:
    from . import handoff_prompt

    if row.values.get(handoff_prompt.ROW) != "on":
        return HandoffPromptState(on=False)
    return HandoffPromptState(on=True, prompted_at=handoff_prompt.prompted_at(conn, sid))


# -- the verb ---------------------------------------------------------------------------


def show(session_id: str | None = None, *, pid: int | None = None, turns: Any | None = None,
         slots_api: Any = LOOK, cache: Any = LOOK, conn: sqlite3.Connection | None = None,
         caller_env: Mapping[str, str] | None = None,
         log: proc.KillLog | None = None) -> relaunch.Result:
    """`moxi launcher show [SESSION_ID|REQUEST_ID]`: the state of the session or launch
    named, or with none, of the session this process runs in (found through turns). A
    launch with no session id is named by request id. Either is found as an act finds it,
    so a live session's current id resolves before its launch has learned it. Exits 0
    with the state, adding `process:` and JSON `end` when its process ended, and
    `memory:` with JSON `cap` and `peak_mib` when it ran under a job scope (`jobcap`),
    up to three kills at the scope's own limit from the journal (`log`),
    and the mode row of an ACP launch whose harness takes fewer values there, with JSON
    `mode` (`ModeState`, None for any other launch); raises a refusal for an id no launch
    holds."""
    env = dict(os.environ if caller_env is None else caller_env)
    with relaunch._store(conn) as c:
        if session_id is None:
            found = target.caller(pid=pid, conn=c, turns=turns,
                                  slots_api=None if slots_api is LOOK else slots_api)
            found.close()
            row = found.row
        else:
            row = target.resolve_launch(c, session_id, turns=turns)
            if row is None:
                raise target.NotLaunched()
        got = of_launch(c, row, slots_api=slots_api, cache=cache, caller_env=env)
        end = live.end_words(c, row)
        memory = jobcap.words(row)
        mode = mode_of(row)
        event = store.last_event(c, row.request_id, live.ENDED)
    until = store.parse_time(event.at if event else store.now()).timestamp()
    found = jobcap.memory_records(row, until, log=log) if row.state != "failed" else None
    if row.target == "terminal" and event is None and end and found is not None:
        end = jobcap.end_words(row, jobcap.memory_end(row, found, until, infer=True))
    killed = [kill for kill in found.kills if kill.cap == "own"][-3:] if found else []
    lines = (got.lines() + ((f"process: {end}",) if end else ())
             + ((f"memory: {memory}",) if memory else ())
             + tuple(f"memory limit: ended {k.task} at {times.moment(k.at, show_seconds=True)}"
                     for k in reversed(killed))
             + ((mode.said,) if mode is not None else ()))
    return relaunch.Result(codes.OK, lines,
                           data={**got.as_json(), "end": end,
                                 "mode": asdict(mode) if mode is not None else None,
                                 "cap": dict(jobcap.cap_of(row) or {}) or None,
                                 "peak_mib": jobcap.peak_of(row),
                                 "memory_kills": [{"at": k.at, "task": k.task}
                                                  for k in reversed(killed)],
                                 "outcome": got.word or "ok"})


__all__ = [
    # keep-sorted start
    "ARMED_UNTOLD",
    "FAILED",
    "HandoffPromptState",
    "KeepWarmState",
    "ModeState",
    "NOTE_NOT_TAKEN",
    "OperatorTell",
    "RECYCLE_MODES",
    "RETIRED_AT_LIMIT",
    "RecycleState",
    "RelaunchState",
    "RunLine",
    "SessionState",
    "line",
    "mode_of",
    "note_not_taken",
    "of_launch",
    "show",
    "state",
    # keep-sorted end
]
