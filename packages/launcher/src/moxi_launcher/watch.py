"""The launcher's watch: a pass every five minutes, apart from the queue's tick, that tells
when the queue stops, when a round's lead goes cold with work out, when keep-warm can't
read a session's cache, when a launch's session runs on a model usage can't price, and
when a launch's session is 10 points past this machine's safety limit on context.

    declared()          the watch's timer, as the run-time declaration `UNITS_FROM` names
    run(dry_run=...)    one pass (`moxi-launcher-watch`, `moxi launcher watch`)
    stop_reading(...)   whether the queue has stopped, from run lines and the tick stamp

**The timer has no switch.** `watch`, `moxi-launcher-watch` every 5 minutes, is declared
at run time with no switch, so the core's gate runs it with no `--if`: a launcher config
the gate can't read stops the queue's timer (its run lines read `unreadable`) and not
this one. Each pass reads its settings itself:

- with the config readable, it copies `watch.queue_stop`, `watch.enabled`, the
  thresholds, `watch.queue_stop_to`, and the relaunch settings into its record.
  `watch.queue_stop` (shipped on) alone decides the queue-stop check, and
  `watch.enabled` (shipped off) the cold-lead check; with either off it skips its
  check, and it still checks stale and overdue outside relaunches when
  `relaunch.stuck = restart`;
- with the config unreadable (it won't parse, can't be read, or holds a value of the
  wrong type), it acts on the settings it copied at its last good read; a copy an
  older watch made, with no `watch.queue_stop`, reads it on. With none, or with both
  checks and stuck-session restart off, it still checks unread keep-warm caches,
  unknown models and safety limits, and does none of the settings-driven work.

**The queue stop.** The watch never takes the queue's lock. It reads the gate's run lines
of `launcher/queue` (`moxi.units.last_runs`) and the stamp a tick that took the lock
writes (`tick_stamp.read_stamp`, which doesn't import the tick, so a tick module that
won't import leaves the readings standing), and the first of these readings that holds is
a stop:

1. `no-tick`: the newest run line ended more than `watch.queue_stop_minutes` ago (a tick
   hung, or none ran);
2. `failing`: the newest `watch.queue_failed_runs` lines each have result `unreadable` or
   `not-started`, or a non-zero exit; or the newest line ran while the launcher's config
   doesn't read with its schema (a value of the wrong type passes the gate, which reads
   only the switch, but the tick reads the whole file as the watch does, takes the queue
   as off and launches nothing); or the newest line ran and the stamp, within
   `watch.queue_stop_minutes`, counts at least `watch.queue_failed_runs` failed passes
   in a row (`stamp_fault`): a tick that fails its pass exits 0 while
   `watch.queue_stop` is on, so only its stamp says so. The words name the first
   fault's step and words, and when the failed passes still launched jobs they say the
   ticks fail at that step and the rest goes on (`going`), not that the queue stopped.
   Such a stop is anchored at the first failed pass;
3. `lock-held`: the newest line ran, but the stamp is older than
   `watch.queue_stop_minutes` (a tick or a waiter holds the lock);
4. `switched-off`: the newest line is `off`, after the watch has seen the queue run
   (`queue_seen_on`, set by a pass whose newest line is `ran`).

**The lock's holder.** A `no-tick` or `lock-held` reading is then read against the pid
the queue's lock file holds (`tick_stamp.lock_holder`) and that process as psutil reads
it on each system: its start time and its CPU time, kept in the record as `holder`.
While it is alive and has used at least `HUNG_CPU_S` of CPU since the pass before (or
this is the first pass to see it), the reading is `tick-running`, anchored at the
holder's start, and its words name the pid, the start and the CPU used: a slow tick,
not a stuck lock. Alive with no CPU since the pass before, it stays `lock-held` and its
words say the holder looks hung. A pid that is gone (its holder died holding the lock,
which the system freed with it) is said too, and so is a pid that now names a process
started after the lock file was written: that process can't be the holder that wrote
the pid, so the pid was reused and the lock is free. An open `tick-running` stop is
replaced, and told, when the reading turns to another code.

With no run line at all nothing reads as a stop, and reading 3 needs a stamp. A `paused`
line (the queue's pause record holds its runs, `moxi services pause`) is no failure and
no stop; but while a stop is open and told, a newest `paused` line leaves it open and
tells no clear, since the queue doesn't run again while it is held. `unreadable` lines
that name a `pause_file` blame the pause record, not the config. A stop is
told once under `("queue-stop", <code>, <anchor>)`, the anchor being the newest good run
line before it (the stamp's time for `lock-held`), in one tell to the queue owner and each
name in `watch.queue_stop_to`; comms tells a name that is both once. With no queue owner
(comms' `queue_owner()` reads empty, or comms has no owner route) and no
`watch.queue_stop_to`, it goes to the notify names of the jobs that wait or hold a lane,
each once (`stop_names`), and with none of those to nobody. The names it went to are kept
with the stop. The stop stays open, whichever reading holds, until none does: then one
clear line goes to the same names, under `("queue-runs", <code>, <anchor>)`.

**The cold lead.** With rounds installed, each launch running now whose comms name leads
an open round (rounds' `rounds()`, each round's lead as rounds resolves it) is read: cache's
read of its session (`recycle.cache_read`) must be `cold`, past its expiry by
`watch.cold_notice_minutes`, and keep-warm's signal on values read now
(`keepwarm.signal_now`, with the directed join made when no subagent is at work) must find
work out: subagents at work, agents it directs at work, or open holds. Both hold: the lead
is told once per cold spell, under `("cold-lead", <request id>, <session id>, <its last
request>)`, with comms' heads-up where comms offers it (interface 6). A plain harness's
session (cache reads none) and a lead started by hand (no launch) are never read. This
half reads the launch log through the modules the tick shares; when it fails (one of them
won't import), the pass says so, keeps the spells it had, and the queue's half stands; the
pass still writes its record, then exits non-zero, so its own run line reads as failed.

**An unread keep-warm cache.** Every pass also reads the newest session of each live
launch keep-warm is on for, at the time of that read. A request stamped after the pass
began, and not after the read, is not a future stamp; a clock that stepped back still
is. An unknown read, or cache's API not loading, records an unread spell. The first
pass of a spell tells nobody; a later pass that still can't read the session tells it
once, through `keepwarm.unread`. A successful read closes the spell. A Codex
session is read with a read-only drift store, as the keep-warm ask reads it, so a model
on a measured row reads warm or cold here too. A plain harness and a launch keep-warm is
off for are not read. A dry run says the tells the fault would make
(`keepwarm.unread_tells`).

**An unknown model.** Every pass also asks usage (interface 18, `session_estimates`)
which models each live launch's newest session was told have estimated marks, read under
the launch's own environment (`api.launch_env`) and its harness, whether keep-warm is on
for it or not. Each such model is told once per launch and model, under
`("unknown-model", <request id>, <model>)`, to the launch's directors, the policy's
(never the launch itself) and `relaunch.fallback` (`keepwarm.unread_recipients`); with
none of them, to the operator's comms copy without a ring (interface 7; with an older
comms, to nobody). A model the table prices by the time of the pass is not told, and nor
is a session usage records no estimate for. Each pass that isn't a dry run first retries
the kept `unknown-model` tells (`retry_told`), whatever the settings; one whose model
usage no longer lists for the session it names is ended unsent and never told, and one
usage can't be asked about is sent. Without comms a pass tells and keeps nothing, so the
tell goes out once comms is there; without usage at interface 18 nothing is read. A launch
that can't be read is one line of the pass's output; it changes neither the exit nor the
record. A dry run says each tell comms' teller doesn't already hold.

**The real numbers.** Once a pass that isn't a dry run has let its lock go, it hands the
models it found with estimated marks to usage's `fetch_unknown_prices` (interface 22),
which, with usage's `prices.fetch_unknown` on, fetches the price table for them at most
once a day per model, outside every hook, session and the watch's lock, so a slow fetch
holds up no other pass. The pass's output has one line when usage fetched, failed or
refused the table, and none when it had nothing to do. Without usage at interface 22, or
with no model found, nothing is fetched. A dry run fetches nothing.

**A context safety limit.** Every pass also asks usage (interface 21, `session_safety`)
how full each live launch's newest session is against the safety limit its launch
stamped (`MOXI_USAGE_SAFETY_AT`, which the launcher stamps on every launch while the
limit is on), read as the unknown model is, whether keep-warm is on for it or not. A
session at or past the limit plus 10 (usage's `LEAD_POINTS`) is told once per launch,
session and rise, under `("context-safety", <request id>, <session id>, <rise>)`, the rise being
usage's: the time the session's safety was last armed, else its fold's cycle. It goes to
whoever leads the launch (`safety_recipients`): for a queued run, found by its request
id among its job's runs (`queue_store.of_request`), the name its job notifies alone;
for any other launch, a run its job's runs don't hold (one that relaunched itself inside
a queued run), and a job whose notify name is empty, names the run itself or is no comms
name, keep-warm's recipients; with none, the operator's comms copy without a ring. The
text says whether the session itself was told in this rise. Each pass that isn't a dry
run first retries the kept `context-safety` tells; one usage reads under the mark again
or on another rise is ended unsent, and one it can't read is sent. A launch whose
session can't be sized is one line of the pass's output, and nothing is kept. Without
usage at interface 21 nothing is read.

comms is looked up once a pass, at the newest of its interfaces 7 through 4, whatever the
watch's settings, and handed to each check.

**The record.** `watch.json` beside the launch log: the settings copied, `queue_seen_on`,
the open stop and the open cold spells, each with its key and whether it was told. It is
rebuildable: a lost or unreadable record only starts the watch over. A pass holds
`watch.lock`, so a pass by hand never runs beside the timer's. Every tell goes through
comms' teller under the launcher's send-only name `console`, keyed, so a pass that stops
after a send and before its record sends nothing twice. Without comms each tell is printed
as what would be told, and kept as told. At `PASS_TIMEOUT_S` the process reports the
timeout and exits, including in a dry run. The next pass reads the last complete record.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from moxi import exit as codes
from moxi import files, times

from . import pass_deadline

MODULE = "launcher"
#: The launcher's send-only comms name, which every tell goes under.
SENDER = "console"
TIMER = "watch"
FILE = "watch.json"
LOCK = "watch.lock"
VERSION = 1
#: Stands for "look the API up" where a caller may also pass one, or None for none.
LOOK = object()

#: The watch's timer, as `declared` gives it.
EVERY = "5m"
COMMAND = "moxi-launcher-watch"
PASS_TIMEOUT_S = 45.0

#: comms' interfaces: the teller, the queue owner route, and the heads-up.
TELLER_INTERFACE = 4
OWNER_INTERFACE = 5
HEADS_UP_INTERFACE = 6
OPERATOR_INTERFACE = 7
#: rounds' interface with `rounds()`.
ROUNDS_INTERFACE = 1
#: usage's interface with `session_estimates`.
USAGE_INTERFACE = 18
#: usage's interface with `fetch_unknown_prices`.
FETCH_USAGE_INTERFACE = 22
#: What usage's fetch answers when there is nothing to say of it.
QUIET_FETCHES = ("off", "nothing", "not-due")

#: Each setting the watch reads, with its bounds and default; `enabled` and
#: `queue_stop_to` besides.
STOP_MINUTES = (3, 1440)
STOP_MINUTES_DEFAULT = 10
FAILED_RUNS = (1, 60)
FAILED_RUNS_DEFAULT = 3
COLD_MINUTES = (0, 1440)
COLD_MINUTES_DEFAULT = 10
#: How many of the queue's newest run lines a pass reads.
RUN_LINES = 240

#: The teller keys' first segments.
STOP_KEY = "queue-stop"
RUNS_KEY = "queue-runs"
COLD_KEY = "cold-lead"
UNKNOWN_KEY = "unknown-model"
SAFETY_KEY = "context-safety"
#: The rise a tell is keyed on when usage gives the session past the limit none.
UNREAD_RISE = "unread"
#: The readings, in the order they are read.
NO_TICK, FAILING, LOCK_HELD, SWITCHED_OFF = "no-tick", "failing", "lock-held", "switched-off"
#: A `no-tick` or `lock-held` reading while the lock's holder is alive and using CPU.
TICK_RUNNING = "tick-running"
READINGS = (NO_TICK, FAILING, LOCK_HELD, SWITCHED_OFF, TICK_RUNNING)
#: The least CPU, in seconds, a holder uses between two passes to read as running.
HUNG_CPU_S = 1.0
#: Run line results that are a failed tick whatever their exit.
FAILED_RESULTS = ("unreadable", "not-started")
#: The run line's result for a tick its pause record held (`moxi.run.PAUSED`).
PAUSED = "paused"
#: The subject comms' heads-up carries for a cold lead.
COLD_SUBJECT = "session went cold with work out"


class WatchBusy(Exception):
    """Another watch pass holds the lock."""

    exit_code = codes.TEMPFAIL

    def __init__(self, holder: int | None):
        who = f"pid {holder}" if holder else "another process"
        super().__init__(f"another watch pass is running ({who})")
        self.holder = holder


# -- the timer ---------------------------------------------------------------------------


def declared() -> dict[str, dict[str, dict[str, object]]]:
    """The launcher's unswitched timers as a run-time declaration: `watch` and `scratch`,
    neither behind a switch, so a launcher config the gate can't read doesn't stop
    either."""
    from . import scratch

    return {"timers": {
        TIMER: {"command": COMMAND, "every": EVERY,
                "doc": "tell when the queue stops, a round's lead goes cold with work "
                       "out, keep-warm can't read a session's cache, or a launch runs on "
                       "a model usage can't price",
                "title": "Launcher watch",
                "purpose": "Tells someone when the run queue stops, a round's lead goes cold with "
                           "work out, keep-warm can't read a session, or a launch's model "
                           "can't be priced."},
        **scratch.declared()["timers"],
    }}


# -- settings ----------------------------------------------------------------------------


@dataclass(frozen=True)
class Settings:
    """What the watch acts on, read from the config or copied at its last good read."""

    enabled: bool = False
    queue_stop: bool = True
    queue_stop_minutes: int = STOP_MINUTES_DEFAULT
    queue_failed_runs: int = FAILED_RUNS_DEFAULT
    cold_notice_minutes: int = COLD_MINUTES_DEFAULT
    queue_stop_to: tuple[str, ...] = ()
    relaunch_fallback: str = ""
    relaunch_stuck: str = "off"

    def as_dict(self) -> dict[str, Any]:
        return {"enabled": self.enabled, "queue_stop": self.queue_stop,
                "queue_stop_minutes": self.queue_stop_minutes,
                "queue_failed_runs": self.queue_failed_runs,
                "cold_notice_minutes": self.cold_notice_minutes,
                "queue_stop_to": list(self.queue_stop_to),
                "relaunch_fallback": self.relaunch_fallback,
                "relaunch_stuck": self.relaunch_stuck}


def _clamp(value: object, bounds: tuple[int, int], default: int) -> int:
    if isinstance(value, bool):
        return default
    try:
        number = int(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return default
    return max(bounds[0], min(bounds[1], number))


def settings_of(found: Mapping[str, Any]) -> Settings:
    """The watch's settings from the launcher's (`watch.*` keys), or from a record's copy
    (bare names); a number outside its bounds is read as the nearer end, and a copy with
    no `queue_stop` reads it as shipped, on."""
    def get(key: str) -> Any:
        for name in (f"watch.{key}", key):
            try:
                value = found[name]
            except (KeyError, TypeError):
                continue
            if value is not None:
                return value
        return None

    def relaunch(key: str) -> Any:
        for name in (f"relaunch.{key}", f"relaunch_{key}"):
            try:
                value = found[name]
            except (KeyError, TypeError):
                continue
            if value is not None:
                return value
        return None

    names = get("queue_stop_to")
    fallback = relaunch("fallback")
    stuck_setting = relaunch("stuck")
    return Settings(
        enabled=get("enabled") is True,
        queue_stop=get("queue_stop") is not False,
        queue_stop_minutes=_clamp(get("queue_stop_minutes"), STOP_MINUTES,
                                  STOP_MINUTES_DEFAULT),
        queue_failed_runs=_clamp(get("queue_failed_runs"), FAILED_RUNS,
                                 FAILED_RUNS_DEFAULT),
        cold_notice_minutes=_clamp(get("cold_notice_minutes"), COLD_MINUTES,
                                   COLD_MINUTES_DEFAULT),
        queue_stop_to=tuple(dict.fromkeys(str(n) for n in names if str(n).strip()))
        if isinstance(names, (list, tuple)) else (),
        relaunch_fallback=str(fallback or ""),
        relaunch_stuck=str(stuck_setting or "off"))


def read_settings(env: Mapping[str, str] | None = None) -> Settings:
    """The watch's settings from the launcher's config. Raises `moxi.config.ConfigError`
    when the file can't be read or holds a value of the wrong type."""
    from moxi.config import load

    from . import settings

    return settings_of(load(settings.MODULE, settings.schema(), env=env))


# -- the record --------------------------------------------------------------------------


@dataclass(frozen=True)
class Stop:
    """The open stop: its reading, its anchor and when it stopped (`at`), its key,
    whether its ticks still launched (`going`), whether it was told, and who: the names
    (`to`, None for a stop an older watch kept, whose end goes to the names set now) and
    whether the queue owner was asked (`owner`). Its end goes to the same."""

    code: str
    anchor: str
    at: str
    words: str
    told: bool = False
    going: bool = False
    to: tuple[str, ...] | None = None
    owner: bool = True

    @property
    def key(self) -> tuple[str, str, str]:
        return (STOP_KEY, self.code, self.anchor)

    def as_dict(self) -> dict[str, Any]:
        return {"code": self.code, "anchor": self.anchor, "at": self.at,
                "words": self.words, "key": list(self.key), "told": self.told,
                "going": self.going, "to": None if self.to is None else list(self.to),
                "owner": self.owner}


@dataclass(frozen=True)
class Spell:
    """One open cold spell of a lead's launched session: its lead, launch and session,
    its last request and when the cache went cold (ISO 8601 UTC), and whether it was
    told."""

    lead: str
    request_id: str
    session_id: str
    last_request: str
    since: str
    told: bool = False

    @property
    def key(self) -> tuple[str, str, str, str]:
        return (COLD_KEY, self.request_id, self.session_id, self.last_request)

    def as_dict(self) -> dict[str, Any]:
        return {"lead": self.lead, "request_id": self.request_id,
                "session_id": self.session_id, "last_request": self.last_request,
                "since": self.since, "key": list(self.key), "told": self.told}


@dataclass(frozen=True)
class Holder:
    """The queue lock's holder as a pass read it: its pid, start time and CPU seconds
    (user and system), and when the pass read them (epoch seconds)."""

    pid: int
    started: float
    cpu_s: float
    seen: float

    def as_dict(self) -> dict[str, Any]:
        return {"pid": self.pid, "started": self.started, "cpu_s": self.cpu_s,
                "seen": self.seen}


@dataclass(frozen=True)
class Record:
    """`watch.json`: the settings copied (None before a good read), `queue_seen_on`, the
    open stop, the open cold spells, and the lock's holder as the last pass read it."""

    settings: Settings | None = None
    queue_seen_on: bool = False
    stop: Stop | None = None
    cold: tuple[Spell, ...] = ()
    holder: Holder | None = None

    def as_dict(self) -> dict[str, Any]:
        return {"v": VERSION,
                "settings": None if self.settings is None else self.settings.as_dict(),
                "queue_seen_on": self.queue_seen_on,
                "stop": None if self.stop is None else self.stop.as_dict(),
                "cold": [spell.as_dict() for spell in self.cold],
                "holder": None if self.holder is None else self.holder.as_dict()}


def path(env: Mapping[str, str] | None = None) -> Path:
    """`watch.json` beside the launch log."""
    from . import tick_stamp

    return tick_stamp.state_dir(env) / FILE


def lock_path(env: Mapping[str, str] | None = None) -> Path:
    """The lock a pass holds, beside the record."""
    from . import tick_stamp

    return tick_stamp.state_dir(env) / LOCK


def read_record(env: Mapping[str, str] | None = None) -> Record:
    """The record; an empty one when the file is absent. Raises `ValueError` (or
    `KeyError`, `TypeError`) for a file that doesn't read as this version's record."""
    try:
        raw = path(env).read_text(encoding="utf-8")
    except FileNotFoundError:
        return Record()
    value = json.loads(raw)
    if not isinstance(value, dict) or value.get("v") != VERSION:
        raise ValueError("watch.json has a shape this launcher can't read")
    copied = value.get("settings")
    stop = value.get("stop")
    held = value.get("holder")
    return Record(
        holder=Holder(int(held["pid"]), float(held["started"]), float(held["cpu_s"]),
                      float(held["seen"])) if isinstance(held, dict) else None,
        settings=settings_of(copied) if isinstance(copied, dict) else None,
        queue_seen_on=value.get("queue_seen_on") is True,
        stop=None if stop is None else Stop(
            code=str(stop["code"]), anchor=str(stop["anchor"]), at=str(stop["at"]),
            words=str(stop.get("words") or ""), told=stop.get("told") is True,
            going=stop.get("going") is True,
            to=tuple(str(n) for n in stop["to"]) if isinstance(stop.get("to"), list)
            else None, owner=stop.get("owner") is not False),
        cold=tuple(Spell(lead=str(s["lead"]), request_id=str(s["request_id"]),
                         session_id=str(s["session_id"]),
                         last_request=str(s["last_request"]), since=str(s["since"]),
                         told=s.get("told") is True)
                   for s in value.get("cold") or ()))


def _write_record(record: Record, env: Mapping[str, str] | None) -> None:
    files.atomic_write(path(env), json.dumps(record.as_dict(), indent=2) + "\n")


# -- times -------------------------------------------------------------------------------


def iso(epoch: float) -> str:
    """Epoch seconds as ISO 8601 UTC, to the millisecond, with `Z`."""
    moment = datetime.fromtimestamp(epoch, timezone.utc)
    return moment.isoformat(timespec="milliseconds").replace("+00:00", "Z")


def epoch(text: object) -> float | None:
    """ISO 8601 text as epoch seconds; None for anything else."""
    if not isinstance(text, str):
        return None
    try:
        moment = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment.timestamp()


# -- the queue stop ----------------------------------------------------------------------


@dataclass(frozen=True)
class Reading:
    """A stop the run lines and the stamp read: its code (`READINGS`), its words, when it
    stopped (`at`, ISO 8601 UTC) and its anchor, the newest good line before it (the
    first failed pass, for one the stamp counts), and whether the failed ticks still
    launched jobs (`going`): then they fail at a step and the rest goes on."""

    code: str
    words: str
    at: str
    anchor: str
    going: bool = False


def _ended(line: Mapping[str, Any]) -> float | None:
    start = epoch(line.get("at"))
    if start is None:
        return None
    seconds = line.get("seconds")
    return start + (float(seconds) if isinstance(seconds, (int, float))
                    and not isinstance(seconds, bool) else 0.0)


def _good(line: Mapping[str, Any]) -> bool:
    return line.get("result") == "ran" and line.get("exit") == 0


def _failed(line: Mapping[str, Any]) -> bool:
    return (line.get("result") in FAILED_RESULTS
            or (isinstance(line.get("exit"), int) and line.get("exit") != 0))


def _newest_good(lines: Sequence[Mapping[str, Any]], before: int) -> str | None:
    """The `at` of the newest good line among `lines[:before]`."""
    for line in reversed(lines[:before]):
        if _good(line):
            return str(line.get("at"))
    return None


def stamp_fault(stamp: Mapping[str, Any] | None) -> dict[str, Any] | None:
    """The failed passes a tick's stamp counts: `failed_passes` (1 or more), the first
    fault's `step` and `words`, `launched` (the jobs the passes in a row launched; a stamp
    that doesn't count them gives its own pass's) and `since` (the first failed pass's
    time, else the stamp's). None for no stamp, or one of a pass that didn't fail."""
    if stamp is None or stamp.get("outcome") != "raised":
        return None
    count = stamp.get("failed_passes")
    if not isinstance(count, int) or isinstance(count, bool) or count < 1:
        return None
    launched = stamp.get("launched_in_row", stamp.get("launched"))
    if not isinstance(launched, int) or isinstance(launched, bool) or launched < 0:
        launched = 0
    return {"failed_passes": count, "step": str(stamp.get("step") or "tick"),
            "words": str(stamp.get("words") or ""), "launched": launched,
            "since": str(stamp.get("since") or stamp.get("at"))}


def failed_ticks(lines: Sequence[Mapping[str, Any]],
                 stamp: Mapping[str, Any] | None) -> dict[str, Any] | None:
    """How the queue's newest ticks fail, from the first failed one: `count` in a row (the
    larger of the failed run lines at the end of `lines` and the stamp's
    `failed_passes`), the stamp's `step` and `words` (with only the run lines to tell it,
    `step` None and `words` the newest line's result and exit), `launched` (the jobs the
    failed passes still launched) and `since` (ISO 8601 UTC). None when the newest tick
    got through. `lines` are the run lines, oldest first; `stamp` the tick's stamp."""
    lines = [line for line in lines if _ended(line) is not None]
    in_row = 0
    for line in reversed(lines):
        if not _failed(line):
            break
        in_row += 1
    fault = stamp_fault(stamp)
    if fault is None and in_row == 0:
        return None
    if fault is not None:
        return {"count": max(in_row, fault["failed_passes"]), "step": fault["step"],
                "words": fault["words"], "launched": fault["launched"],
                "since": fault["since"]}
    newest = lines[-1]
    return {"count": in_row, "step": None,
            "words": f"{newest.get('result')}, exit {newest.get('exit')}", "launched": 0,
            "since": str(lines[-in_row].get("at"))}


def _fault_words(fault: Mapping[str, Any]) -> str:
    words = f" at {fault['step']}"
    return f"{words}: {fault['words']}" if fault["words"] else words


def stop_reading(lines: Sequence[Mapping[str, Any]], stamp: Mapping[str, Any] | None, *,
                 now: float, stop_minutes: int, failed_runs: int, seen_on: bool,
                 config_broken: bool = False) -> Reading | None:
    """The first reading of the module docstring's four that holds, or None. `lines` are
    the queue's run lines, oldest first; `stamp` the tick's stamp (None when there is
    none); `now` epoch seconds; `seen_on` whether the watch has seen the queue run;
    `config_broken` whether the launcher's config failed the read the tick makes."""
    lines = [line for line in lines if _ended(line) is not None]
    if not lines:
        return None
    bound_s = stop_minutes * 60
    newest = lines[-1]
    ended = _ended(newest)
    assert ended is not None
    if now - ended > bound_s:
        at = iso(ended)
        return Reading(NO_TICK, f"no tick has finished since {times.near(ended)} (one may "
                       "be hung, or none ran)", at,
                       _newest_good(lines, len(lines)) or at)
    fault = stamp_fault(stamp)
    tail = lines[-failed_runs:]
    if len(tail) == failed_runs and all(_failed(line) for line in tail):
        first = len(lines) - failed_runs
        at = str(tail[0].get("at"))
        anchor = _newest_good(lines, first) or at
        n = failed_runs
        pause_file = newest.get("pause_file")
        if all(line.get("result") == "unreadable" for line in tail) and pause_file:
            words = (f"the queue's last {n} ticks couldn't read its pause record "
                     f"{pause_file}; the operator runs `moxi services resume "
                     f"{MODULE}/queue` at their own terminal, which empties it")
        elif all(line.get("result") == "unreadable" for line in tail):
            words = (f"the queue's last {n} ticks couldn't read the launcher's config; fix "
                     "the file (moxi doctor launcher names the error)")
        else:
            words = (f"the queue's last {n} ticks failed ({newest.get('result')}, exit "
                     f"{newest.get('exit')})")
            if fault is not None:
                words += _fault_words(fault)
        return Reading(FAILING, words, at, anchor,
                       going=fault is not None and fault["launched"] > 0)
    if config_broken and newest.get("result") == "ran":
        at = str(newest.get("at"))
        return Reading(FAILING, "the queue's ticks can't read the launcher's config, so "
                       "they launch nothing; fix the file (moxi doctor launcher names the "
                       "error)", at, _newest_good(lines, len(lines) - 1) or at)
    if newest.get("result") == "ran" and stamp is not None:
        stamped = epoch(stamp.get("at"))
        if (fault is not None and fault["failed_passes"] >= failed_runs
                and stamped is not None and now - stamped <= bound_s):
            n, since = fault["failed_passes"], fault["since"]
            words = f"the queue's last {n} ticks failed{_fault_words(fault)}"
            if fault["launched"] > 0:
                words += f"; they still launched {fault['launched']} job(s)"
            return Reading(FAILING, words, since, since, going=fault["launched"] > 0)
        if stamped is not None and now - stamped > bound_s:
            at = iso(stamped)
            return Reading(LOCK_HELD, "the queue's ticks run but none has taken its lock "
                           f"since {times.near(stamped)}: a tick or waiter holds it",
                           at, at)
    if newest.get("result") == "off" and seen_on:
        first = len(lines) - 1
        while first > 0 and lines[first - 1].get("result") == "off":
            first -= 1
        at = str(lines[first].get("at"))
        anchor = next((str(line.get("at")) for line in reversed(lines[:first])
                       if line.get("result") == "ran"), at)
        return Reading(SWITCHED_OFF, f"the queue was switched off (queue.enabled) at "
                       f"{times.near(epoch(at))}; nothing new launches", at, anchor)
    return None


def read_holder(env: Mapping[str, str] | None, now: float) -> tuple[int | None, Holder | None]:
    """The pid in the queue's lock file, and that process as a `Holder` while it lives
    (None when there is no pid, it is gone, or it can't be read). A live process that
    started after the lock file was last written can't be the holder that wrote its
    pid (the pid was written when the lock was taken), so it reads as gone: the pid
    a dead holder left was reused."""
    import psutil
    from moxi import proc

    from . import tick_stamp

    pid = tick_stamp.lock_holder(env)
    if pid is None:
        return None, None
    found = proc.identity(pid)
    if found is None or not proc.alive(found):
        return pid, None
    try:
        written = (tick_stamp.state_dir(env) / tick_stamp.LOCK_NAME).stat().st_mtime
    except OSError:
        written = None
    # A start time read can move by about a second (see `proc.alive`), so only a
    # start clearly after the write rules the process out.
    if written is not None and found.started > written + 1.0:
        return pid, None
    try:
        cpu = psutil.Process(pid).cpu_times()
    except psutil.Error:
        return pid, None
    return pid, Holder(pid, found.started, float(cpu.user + cpu.system), now)


def held_reading(reading: Reading, pid: int | None, holder: Holder | None,
                 before: Holder | None) -> Reading:
    """A `no-tick` or `lock-held` `reading` read against the lock's holder (the module
    docstring's The lock's holder); any other reading as it is."""
    if reading.code not in (NO_TICK, LOCK_HELD) or pid is None:
        return reading
    if holder is None:
        return replace(reading, words=f"{reading.words}; the lock's last holder, pid "
                       f"{pid}, is gone, so the lock is free")
    same = (before is not None and before.pid == holder.pid
            and abs(before.started - holder.started) < 1.0)
    if same and holder.cpu_s - before.cpu_s < HUNG_CPU_S:
        return Reading(LOCK_HELD, f"pid {holder.pid} has held the queue's lock since "
                       f"{times.near(holder.started)} and used no CPU since "
                       f"{times.near(before.seen)}: it looks hung", reading.at,
                       reading.anchor)
    at = iso(holder.started)
    return Reading(TICK_RUNNING, f"a tick has run since {times.near(holder.started)} "
                   f"and holds the queue's lock (pid {holder.pid}, alive, "
                   f"{times.duration(holder.cpu_s)} of CPU): nothing launches until it "
                   "ends", at, at)


def stop_text(reading: Reading, waiting: int | None) -> str:
    """The stop's alert: that the queue has stopped, or, for ticks that fail and still
    launch, that they fail at a step and the rest goes on."""
    jobs = "can't be read" if waiting is None else str(waiting)
    head = ("the queue's ticks fail at one step, and the rest goes on" if reading.going
            else "the queue has stopped")
    return (f"launcher: {head}: {reading.words}. Jobs waiting: {jobs}. "
            "Check: moxi launcher queue list")


def runs_text(stop: Stop, now: float) -> str:
    """The clear line once the queue runs again."""
    began = epoch(stop.at)
    length = times.duration(max(0.0, now - began) if began is not None else 0.0)
    if stop.going:
        return f"launcher: the queue's ticks get through again (they failed for {length})."
    return f"launcher: the queue runs again (stopped {length})."


def stop_leads(env: Mapping[str, str] | None = None) -> tuple[str, ...] | None:
    """The notify names of the queued jobs that wait or hold a lane (`waiting`,
    `continuing`, `launching`, `running`), each once, oldest job first, read from the
    launch log without the queue's lock; None when it can't be read."""
    from . import queue_store, store

    try:
        with store.reading(env=env) as conn:
            if conn is None:
                return ()
            found = queue_store.jobs(conn, ("waiting", "continuing", "launching",
                                            "running"))
    except Exception:  # noqa: BLE001 -- the stop goes to whoever else is named
        return None
    return tuple(dict.fromkeys(str(job.notify).strip() for job in found
                               if job.notify and str(job.notify).strip()))


def waiting_jobs(env: Mapping[str, str] | None = None) -> int | None:
    """How many queued jobs wait, read from the launch log without the queue's lock; None
    when it can't be read."""
    from . import queue_store, store

    try:
        with store.reading(env=env) as conn:
            if conn is None:
                return 0
            return len(queue_store.jobs(conn, ("waiting",)))
    except Exception:  # noqa: BLE001 -- the alert goes without the count
        return None


# -- the cold lead -----------------------------------------------------------------------


@dataclass(frozen=True)
class ColdLead:
    """A lead's launched session cold with work out: its lead, launch, session, its last
    request and when its cache went cold (epoch seconds), and what it has out."""

    lead: str
    request_id: str
    session_id: str
    last_request: float
    cold_at: float
    subagents: tuple[str, ...] = ()
    directs: tuple[str, ...] = ()
    holds: tuple[str, ...] = ()
    recipients: tuple[str, ...] = ()


def cold_text(found: ColdLead) -> str:
    """The alert to people who can relaunch a cold lead."""
    parts = []
    if found.subagents:
        parts.append(f"subagents {', '.join(found.subagents)}")
    if found.directs:
        parts.append(f"directs {', '.join(found.directs)}")
    if found.holds:
        parts.append(f"holds {', '.join(found.holds)}")
    return (f"launcher: {found.lead}'s session {found.session_id} went cold at "
            f"{times.clock(found.cold_at)} with work out: {'; '.join(parts)}. It can't "
            f"take this in. Relaunch it from outside: moxi launcher relaunch "
            f"{found.session_id}.")


def lead_names(rounds_api: Any) -> set[str]:
    """The leads of the open rounds, as rounds resolves each (the round's own, else its
    project's). Raises what rounds raises."""
    found = rounds_api.rounds()
    names = set()
    for item in found.get("rounds") or ():
        lead = item.get("lead") if isinstance(item, Mapping) else None
        name = lead.get("name") if isinstance(lead, Mapping) else None
        if isinstance(name, str) and name:
            names.add(name)
    return names


def is_lead(identity: str | None, scope: str | None, leads: set[str]) -> str | None:
    """The lead name a launch's comms name answers to, or None."""
    if not identity:
        return None
    for name in (f"{identity}@{scope}" if scope else None, identity):
        if name and name in leads:
            return name
    return None


def read_cold(conn: Any, row: Any, session_id: str, lead: str, *, cache: Any,
              turns: Any, comms: Any, env: Mapping[str, str], now: float,
              cold_s: float, notice_comms: Any | None = None) -> ColdLead | None:
    """The launch `row`'s session `session_id` as a cold lead with work out, or None:
    cache must read it `cold` at least `cold_s` past its expiry, and keep-warm's signal
    find work out. Writes nothing."""
    from . import catalog, keepwarm, recycle, target, waits

    clock = recycle.cache_read(cache, row, session_id, env, now=now)
    if clock is None or getattr(clock, "kind", None) != "cold":
        return None
    age = getattr(clock, "age_s", None)
    if not isinstance(age, (int, float)) or isinstance(age, bool):
        return None
    ttl = getattr(clock, "ttl_s", None)
    lifetime = float(ttl) if isinstance(ttl, (int, float)) and not isinstance(ttl, bool) \
        else 0.0
    last_request = now - float(age)
    cold_at = last_request + lifetime
    if now - cold_at < cold_s:
        return None
    try:
        found = target.find(session_id, conn=conn, turns=turns, slot=False)
    except catalog.Refused:
        return None
    try:
        if not found.live or found.session is None:
            return None
        session = found.session
        sid = found.session_id or session_id
        try:
            facts = session.facts()
        except Exception:  # noqa: BLE001 -- unread facts: no run of nudges to drop by
            facts = None
        number = getattr(facts, "turn_number", None)
        sid = getattr(facts, "session_id", None) or sid
        try:
            listed = session.agents()
        except Exception:  # noqa: BLE001 -- an unread list counts no subagent
            listed = None
        nudges = keepwarm.run_of_nudges(conn, found.row.request_id, sid, number)
        signal = keepwarm.signal_now(conn, found.row, listed, nudges, sid=sid)
        if not signal.agents and comms is not None:
            reads = waits.Reads(deadline=time.monotonic() + keepwarm.ASK_JOIN_BUDGET_S,
                                comms=comms, turns=turns)
            signal = keepwarm.signal_now(conn, found.row, listed, nudges,
                                         directed=waits.directed(reads, sid), sid=sid)
        if not (signal.agents or signal.directed or signal.holds):
            return None
        from . import notices

        api = notice_comms
        recipients = notices.recipients(
            api, notices.directors(found.row), notices.policy_directors(found.row, api)) \
            if api is not None else notices.directors(found.row)
        if found.row.identity:
            recipients = notices.without_identity(api, recipients, found.row.identity,
                                                  found.row.scope)
        return ColdLead(lead=lead, request_id=found.row.request_id, session_id=sid,
                        last_request=last_request, cold_at=cold_at,
                        subagents=tuple(a.description or a.id for a in signal.agents),
                        directs=tuple(signal.directed), holds=tuple(signal.holds),
                        recipients=tuple(recipients))
    finally:
        found.close()


def cold_leads(leads: set[str], *, cache: Any, turns: Any, comms: Any,
               env: Mapping[str, str], now: float, cold_s: float,
               running: Callable[[], Sequence[Any]],
               say: Callable[[str], None], notice_comms: Any | None = None) -> list[ColdLead]:
    """Every launch running now whose comms name leads an open round, read as a cold lead
    with work out (`read_cold`)."""
    from . import catalog, store

    out: list[ColdLead] = []
    try:
        launches = [r for r in running() if r.identity]
    except Exception as exc:  # noqa: BLE001 -- the launches unread: no lead read this pass
        say(f"launcher watch: the running launches can't be read ({_words(exc)})")
        return out
    if not launches:
        return out
    try:
        with store.reading(env=env) as conn:
            if conn is None:
                return out
            for item in launches:
                row = store.get(conn, item.request_id)
                if (row is None or not item.session_id
                        or catalog.turns_by(row.harness, row.target) == "none"):
                    continue
                lead = is_lead(row.identity, row.scope, leads)
                if lead is None:
                    continue
                try:
                    found = read_cold(conn, row, item.session_id, lead, cache=cache,
                                      turns=turns, comms=comms, env=env, now=now,
                                      cold_s=cold_s, notice_comms=notice_comms)
                except Exception as exc:  # noqa: BLE001 -- one launch unread: the rest go on
                    say(f"launcher watch: launch {item.request_id} can't be read "
                        f"({_words(exc)})")
                    continue
                if found is not None:
                    out.append(found)
    except Exception as exc:  # noqa: BLE001 -- the launch log unread: no lead read
        say(f"launcher watch: the launch log can't be read ({_words(exc)})")
    return out


# -- telling -----------------------------------------------------------------------------


@dataclass(frozen=True)
class Comms:
    """comms' teller and the newest interface the watch uses."""

    api: Any
    level: int


def comms_of() -> Comms | None:
    """comms' teller at the newest interface 7 through 4 it offers; None without."""
    from moxi import modules

    if not modules.available("comms"):
        return None
    for level in (OPERATOR_INTERFACE, HEADS_UP_INTERFACE, OWNER_INTERFACE,
                  TELLER_INTERFACE):
        found = modules.load("comms", interface=level)
        if found.ok and found.api is not None:
            return Comms(found.api, level)
    return None


def _optional(module: str, interface: int) -> Any | None:
    from moxi import modules

    if not modules.available(module):
        return None
    found = modules.load(module, interface=interface)
    return found.api if found.ok else None


@dataclass(frozen=True)
class Told:
    """One tell a pass made, or in a dry run would make: its key, names, whether the
    queue owner was asked, its text and how it ended (`sent`, `trying`, `nobody`,
    `refused`, `not-sent`, `would-tell`, or the teller's own word)."""

    key: tuple[str, ...]
    to: tuple[str, ...]
    owner: bool
    text: str
    state: str

    def as_dict(self) -> dict[str, Any]:
        return {"key": list(self.key), "to": list(self.to), "owner": self.owner,
                "text": self.text, "state": self.state}


def tell(comms: Comms | None, key: tuple[str, ...], text: str, *, to: Sequence[str],
         owner: bool, heads_up: str | None = None, dry_run: bool,
         say: Callable[[str], None]) -> Told | None:
    """Tell `text` under `key` to the names `to`, and to the queue owner with `owner`
    where comms offers its route, with `heads_up` where comms offers it. None when the
    tell raised before its key was kept, so the next pass tells it again."""
    names = tuple(dict.fromkeys(to))
    to_owner = owner and comms is not None and comms.level >= OWNER_INTERFACE
    who = ", ".join([*names, *(["the queue owner"] if owner and (
        comms is None or to_owner) else [])]) or "nobody"
    if comms is None:
        say(f"would tell {who}, but comms is not available: {text}")
        return Told(key, names, owner, text, "not-sent")
    if not names and not to_owner:
        say(f"nobody to tell (no name, and comms has no queue owner route): {text}")
        return Told(key, names, owner, text, "nobody")
    if dry_run and comms.level < OWNER_INTERFACE:
        say(f"would tell {who}: {text}")
        return Told(key, names, owner, text, "would-tell")
    options: dict[str, Any] = {"split": True, "retry_reserved": True}
    if to_owner:
        options["to_queue_owner"] = True
    if heads_up and comms.level >= HEADS_UP_INTERFACE:
        options["heads_up"] = heads_up
    if dry_run:
        options["dry_run"] = True
    try:
        told = comms.api.tell(MODULE, SENDER, key, list(names), text, **options)
    except ValueError as exc:
        say(f"comms refused the tell to {who}: {exc}")
        return Told(key, names, owner, text, "refused")
    except Exception as exc:  # noqa: BLE001 -- nothing kept: the next pass tells it
        say(f"comms could not take the tell to {who}: {_words(exc)}")
        return None
    for line in told.lines():
        say(line)
    state = "would-tell" if dry_run else str(getattr(told, "state", "") or "sent")
    return Told(key, names, owner, text, state)


# -- a pass ------------------------------------------------------------------------------


@dataclass(frozen=True)
class Watched:
    """What a pass found: whether it acted (`enabled`), on the queue (`queue_checked`,
    `watch.queue_stop`) and on the leads (`leads_checked`, `watch.enabled`), where its
    settings came from
    (`config`, `copied`, or None when it had none), the stop reading now (None for
    none), the open stop and cold spells after the pass, what it told of them and of
    unknown models (in a dry run, what it would tell, unread keep-warm caches included;
    a live pass's unread spells are in the launch log), why its cold-lead half
    failed (`cold_failed`, None when it didn't), which makes the pass exit non-zero, the
    models it found with estimated marks (`estimated`) and what usage's price fetch for
    them did (`fetched`, its answer's `as_dict`; None when none ran)."""

    enabled: bool
    source: str | None
    reading: Reading | None = None
    stop: Stop | None = None
    cold: tuple[Spell, ...] = ()
    told: tuple[Told, ...] = ()
    cold_failed: str | None = None
    estimated: tuple[str, ...] = ()
    fetched: Mapping[str, Any] | None = None
    queue_checked: bool = False
    leads_checked: bool = False

    @property
    def exit_code(self) -> int:
        """The pass's exit: an error when its cold-lead half failed, else OK."""
        return codes.OK if self.cold_failed is None else codes.ERROR

    def data(self) -> dict[str, Any]:
        """The pass as `--json` prints it."""
        queue = {"reading": None if self.reading is None else self.reading.code,
                 "at": None if self.reading is None else self.reading.at,
                 "told": self.stop is not None and self.stop.told}
        return {"enabled": self.enabled, "queue_checked": self.queue_checked,
                "leads_checked": self.leads_checked, "settings": self.source,
                "queue": queue,
                "cold": [{"lead": s.lead, "session": s.session_id, "since": s.since,
                          "told": s.told} for s in self.cold],
                "tells": [t.as_dict() for t in self.told], "cold_failed": self.cold_failed,
                "estimated": list(self.estimated),
                "fetched": None if self.fetched is None else dict(self.fetched)}


def run(*, dry_run: bool = False, now: float | None = None,
        env: Mapping[str, str] | None = None, comms: Any = LOOK, rounds_api: Any = LOOK,
        cache: Any = LOOK, turns: Any = LOOK, directing: Any = LOOK, usage: Any = LOOK,
        running: Callable[[], Sequence[Any]] | None = None,
        say: Callable[[str], None] = print) -> Watched:
    """One pass. A dry run reads what a pass reads and says what it would tell; it
    writes, sends and locks nothing. Raises `WatchBusy` when another pass holds the
    lock. `comms` is a `Comms` (None: none; a bare API is comms at interface 7);
    `rounds_api`, `cache`, `turns` and `usage` are those modules' APIs (None: none);
    `directing` is comms' API for the directed join, as keep-warm reads it; `running`
    lists the launches running now. Each is found as installed when left out. Once the
    lock is let go, a pass that isn't a dry run has usage fetch the prices of the models
    it found with estimated marks (`fetch_unknown`)."""
    options = {"now": now, "env": env, "comms": comms, "rounds_api": rounds_api,
               "cache": cache, "turns": turns, "directing": directing, "usage": usage,
               "running": running, "say": say}
    with pass_deadline.exit_after(PASS_TIMEOUT_S, COMMAND, exit_code=codes.ERROR):
        if dry_run:
            return _pass(dry_run=True, **options)
        try:
            with files.lock(lock_path(env), timeout_s=0):
                found = _pass(dry_run=False, **options)
        except files.LockTimeout as exc:
            raise WatchBusy(exc.holder) from None
        fetched = fetch_unknown(found.estimated, usage=usage, env=env, say=say)
        return found if fetched is None else replace(found, fetched=fetched)


def fetch_unknown(models: Sequence[str], *, usage: Any = LOOK,
                  env: Mapping[str, str] | None = None,
                  say: Callable[[str], None] = print) -> Mapping[str, Any] | None:
    """Have usage fetch the price table for `models` (`fetch_unknown_prices`, interface
    22; `usage` is its API, None for none). Says one line when usage fetched, failed or
    refused, and gives its answer's `as_dict`; None when nothing was asked: no model, or
    no usage at interface 22. Raises nothing."""
    if not models:
        return None
    try:
        found = _optional("usage", FETCH_USAGE_INTERFACE) if usage is LOOK else usage
        call = getattr(found, "fetch_unknown_prices", None)
        if call is None:
            return None
        answer = call(list(models), env=env)
    except Exception as exc:  # noqa: BLE001 -- the next pass asks again
        say(f"launcher watch: usage's price fetch failed ({_words(exc)})")
        return {"state": "failed", "reason": _words(exc)}
    if str(getattr(answer, "state", "")) not in QUIET_FETCHES:
        say(f"launcher watch: {answer.text()}")
    return dict(answer.as_dict())


def _pass(*, dry_run: bool, now: float | None, env: Mapping[str, str] | None, comms: Any,
          rounds_api: Any, cache: Any, turns: Any, directing: Any, usage: Any,
          running: Callable[[], Sequence[Any]] | None,
          say: Callable[[str], None]) -> Watched:
    from moxi.config import ConfigError

    now = time.time() if now is None else float(now)
    try:
        record = read_record(env)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        say(f"launcher watch: {path(env)} doesn't read ({exc}); the watch starts over")
        record = Record()
    settings_driven = True
    try:
        current, source = read_settings(env), "config"
    except (ConfigError, OSError) as exc:
        if (record.settings is None
                or (not record.settings.enabled and not record.settings.queue_stop
                    and record.settings.relaunch_stuck != "restart")):
            say(f"launcher watch: the launcher's config can't be read ({exc}), and the "
                "queue-stop and cold-lead checks and stuck-session restart were not on "
                "at its last good read: only unread keep-warm caches checked")
            current, source, settings_driven = record.settings or Settings(), None, False
        else:
            say(f"launcher watch: the launcher's config can't be read ({exc}); acting on "
                "the settings read last")
            current, source = record.settings, "copied"
    if source == "config":
        record = replace(record, settings=current)
    found_comms = comms_of() if comms is LOOK else comms
    if found_comms is not None and not isinstance(found_comms, Comms):
        found_comms = Comms(found_comms, OPERATOR_INTERFACE)
    if current.relaunch_stuck == "restart" and not dry_run:
        _run_outside(current, now=now, env=env, comms=found_comms, cache=cache, say=say)
    notice_comms = found_comms.api if isinstance(found_comms, Comms) else found_comms
    told: list[Told] = []
    _keep_warm(current, env=env, comms=notice_comms, cache=cache, dry_run=dry_run,
               told=told, say=say)
    reads = _Reads(usage, env)
    if found_comms is not None and not dry_run:
        for prefix, recheck in ((UNKNOWN_KEY, _numbers_came_in), (SAFETY_KEY, _back_under)):
            try:
                found_comms.api.retry_told(
                    MODULE, prefix=(prefix,),
                    recheck=lambda kept, _fields, recheck=recheck: recheck(reads, kept))
            except Exception:  # noqa: BLE001 -- the teller's record unread: next pass
                pass
    estimated: list[str] = []
    _unknown_models(current, comms=found_comms, estimates=reads, dry_run=dry_run,
                    told=told, estimated=estimated, say=say)
    found_models = tuple(dict.fromkeys(estimated))
    _safety_limits(current, comms=found_comms, reads=reads, dry_run=dry_run, told=told,
                   say=say)
    if not settings_driven:
        return Watched(enabled=False, source=None, stop=record.stop, cold=record.cold,
                       told=tuple(told), estimated=found_models)
    if not current.enabled and not current.queue_stop:
        if not dry_run:
            _write_record(record, env)
        return Watched(enabled=False, source=source, stop=record.stop, cold=record.cold,
                       told=tuple(told), estimated=found_models)
    if found_comms is not None and not dry_run:
        prefixes = (*((STOP_KEY, RUNS_KEY) if current.queue_stop else ()),
                    *((COLD_KEY,) if current.enabled else ()))
        for prefix in prefixes:
            try:
                found_comms.api.retry_told(MODULE, prefix=(prefix,))
            except Exception:  # noqa: BLE001 -- the teller's record unread: next pass
                pass
    reading = None
    if current.queue_stop:
        record, reading = _queue(record, current, now=now, env=env, comms=found_comms,
                                 config_broken=source == "copied", dry_run=dry_run,
                                 told=told, say=say)
    cold_failed = None
    if current.enabled:
        try:
            record = _cold(record, current, now=now, env=env, comms=found_comms,
                           rounds_api=rounds_api, cache=cache, turns=turns,
                           directing=directing, running=running, dry_run=dry_run,
                           told=told, say=say)
        except Exception as exc:  # noqa: BLE001 -- the cold half failed: the queue's stands
            cold_failed = _words(exc)
            say(f"launcher watch: the cold leads can't be read ({cold_failed})")
    if not dry_run:
        _write_record(record, env)
    return Watched(enabled=True, source=source, reading=reading, stop=record.stop,
                   cold=record.cold, told=tuple(told), cold_failed=cold_failed,
                   estimated=found_models, queue_checked=current.queue_stop,
                   leads_checked=current.enabled)


def _keep_warm(current: Settings, *, env: Mapping[str, str] | None, comms: Any,
               cache: Any, dry_run: bool, told: list[Told],
               say: Callable[[str], None]) -> None:
    """Read and keep the unread-cache spell of every live keep-warm launch. Each session
    is read at the time of its own read, so a request made while the pass runs is not a
    future stamp. A dry run says each tell it would make and adds it to `told`."""
    from . import catalog, keepwarm, live, recycle, store

    settings = {"relaunch.fallback": current.relaunch_fallback,
                "relaunch.stuck": current.relaunch_stuck}
    options = {"comms": keepwarm.LOOK if comms is LOOK else comms, "settings": settings}
    read_env = dict(os.environ if env is None else env)
    try:
        conn = store.connect(create=False, env=env)
    except store.NoLaunchLog:
        return
    try:
        for row in live.live(conn):
            session_id = row.newest_session_id
            if (not session_id or not keepwarm.launch_on(row)
                    or not catalog.traits(row.harness).cache):
                continue
            word = code = reason = None
            try:
                clock = recycle.cache_read(recycle.LOOK if cache is LOOK else cache, row,
                                           session_id, read_env, now=time.time(),
                                           strict=True, store=recycle.LOOK)
            except recycle.CacheUnloadable as exc:
                word = code = "cache-unloadable"
                reason = str(exc)
            except Exception as exc:  # noqa: BLE001 -- one unread launch leaves the rest
                say(f"launcher watch: launch {row.request_id}'s cache can't be read "
                    f"({_words(exc)})")
                continue
            else:
                if str(getattr(clock, "kind", None) or "unknown") == "unknown":
                    word = "unknown"
                    code = str(getattr(clock, "code", None) or word)
                    reason = str(getattr(clock, "reason", None) or
                                 "the session's cache is unknown, with no age and lifetime "
                                 "to time a nudge by")
            if not dry_run:
                keepwarm.unread(conn, row, session_id, word, code, reason, **options)
            elif word is not None:
                for each in keepwarm.unread_tells(conn, row, session_id, word, code,
                                                  reason, **options):
                    told.append(_would_tell(each, say))
    except Exception as exc:  # noqa: BLE001 -- the pass's other checks still run
        say(f"launcher watch: the keep-warm launches can't be read ({_words(exc)})")
    finally:
        conn.close()


def _would_tell(each: Any, say: Callable[[str], None]) -> Told:
    """Say one `keepwarm.UnreadTell` of a dry run, and give it as a `Told`."""
    who = ", ".join(each.to) or "the operator"
    lacks = "" if each.sendable else ", but comms is not available"
    say(f"would tell {who}{lacks}: {each.text}")
    return Told(each.key, each.to, owner=False, text=each.text,
                state="would-tell" if each.sendable else "not-sent")


def unknown_text(row: Any, session_id: str, model: str, words: str) -> str:
    """The tell of a launch whose session runs on a model usage's price table lacks;
    `words` are usage's own for what its marks go by and how the real numbers get in."""
    slot = f" in slot {row.slot}" if row.slot else ""
    return (f"Moxi launcher: launch {row.request_id}{slot} (session {session_id}) runs on "
            f"{model}, which usage's price table lacks. Its context marks are {words}.")


class _Reads:
    """The live launches, and what usage says of each one's newest session, as one pass
    reads them: the models it gives estimated marks for and its context against the
    safety limit. Each on its first use, a launch's at most once, a read that failed
    included."""

    def __init__(self, usage: Any, env: Mapping[str, str] | None) -> None:
        self._usage, self._env = usage, env
        self._safety: Any = LOOK if usage is LOOK else (
            usage if usage is not None and hasattr(usage, "session_safety") else None)
        self._rows: list[Any] | None = None
        self._read: dict[str, tuple[list[Any], Exception | None]] = {}
        self._safe: dict[str, tuple[Any, Exception | None]] = {}

    def usage(self) -> Any | None:
        """usage's API at the interface with `session_estimates`, or None without it."""
        if self._usage is LOOK:
            self._usage = _optional("usage", USAGE_INTERFACE)
        return self._usage

    def rows(self) -> list[Any]:
        """The live launches, none without a launch log. Raises when they can't be read."""
        from . import live, store

        if self._rows is None:
            try:
                conn = store.connect(create=False, env=self._env)
            except store.NoLaunchLog:
                self._rows = []
                return self._rows
            try:
                self._rows = live.live(conn)
            finally:
                conn.close()
        return self._rows

    def of(self, row: Any) -> list[Any]:
        """usage's estimates for `row`'s newest session, read under the launch's own
        environment and harness. Raises what the read raised."""
        from . import api

        if row.request_id not in self._read:
            try:
                self._read[row.request_id] = (list(self.usage().session_estimates(
                    row.newest_session_id, harness=row.harness,
                    env=api.launch_env(row))), None)
            except Exception as exc:  # noqa: BLE001 -- kept, and raised to each caller
                self._read[row.request_id] = ([], exc)
        found, failed = self._read[row.request_id]
        if failed is not None:
            raise failed
        return found

    def safety_usage(self) -> Any | None:
        """usage's API at the interface with `session_safety`, or None without it."""
        if self._safety is LOOK:
            from . import catalog

            self._safety = _optional("usage", catalog.SAFETY_USAGE_INTERFACE)
        return self._safety

    def safety_of(self, row: Any) -> Any | None:
        """usage's `session_safety` of `row`'s newest session, read under the launch's
        own environment, whose stamp names the limit, and its harness; None when the
        launch has no safety stamp. Raises what the read raised."""
        from . import api

        if row.request_id not in self._safe:
            try:
                self._safe[row.request_id] = (self.safety_usage().session_safety(
                    row.newest_session_id, harness=row.harness,
                    env=api.launch_env(row)), None)
            except Exception as exc:  # noqa: BLE001 -- kept, and raised to each caller
                self._safe[row.request_id] = (None, exc)
        found, failed = self._safe[row.request_id]
        if failed is not None:
            raise failed
        return found

    def job_of(self, row: Any) -> Any | None:
        """The queued job whose current or any earlier run `row` is, else None, as it is
        when the launch log can't be read."""
        from . import queue_store, store

        try:
            conn = store.connect(create=False, env=self._env)
        except Exception:  # noqa: BLE001 -- a job log that can't be read: no job found
            return None
        try:
            return queue_store.of_request(conn, row.request_id)
        except Exception:  # noqa: BLE001 -- as above
            return None
        finally:
            conn.close()


def _numbers_came_in(estimates: _Reads, kept: Any) -> str | None:
    """comms' recheck of a kept unknown-model tell: why it is no longer owed when usage no
    longer lists its model for the session it names, else None, which sends it. What
    can't be known sends it too: no usage, a launch not live or on another session now,
    a read that raises. Raises nothing, so the other kept tells are tried."""
    try:
        _head, request_id, model = kept.key
        if estimates.usage() is None:
            return None
        row = next((r for r in estimates.rows() if r.request_id == request_id), None)
        if (row is None or not row.newest_session_id
                or f"(session {row.newest_session_id})" not in kept.text
                or any(str(each.model) == model for each in estimates.of(row))):
            return None
    except Exception:  # noqa: BLE001 -- not known: a late tell is better than none
        return None
    return f"usage no longer estimates the marks of {model}"


def _unknown_models(current: Settings, *, comms: Comms | None, estimates: _Reads,
                    dry_run: bool, told: list[Told], estimated: list[str],
                    say: Callable[[str], None]) -> None:
    """Tell, once per launch and model, the models with estimated marks that usage told
    each live launch's newest session of: to keep-warm's recipients of the launch, else
    the operator's comms copy without a ring. Without comms a live pass tells and keeps
    nothing. A dry run says each tell comms' teller doesn't hold and adds it to `told`.
    Every such model, told now or before, is added to `estimated`."""
    if estimates.usage() is None:
        return
    try:
        from . import keepwarm

        rows = estimates.rows()
    except Exception as exc:  # noqa: BLE001 -- the pass's other checks still run
        say(f"launcher watch: the launches' estimated models can't be read ({_words(exc)})")
        return
    settings = {"relaunch.fallback": current.relaunch_fallback}
    notice_api = None if comms is None else comms.api
    for row in rows:
        session_id = row.newest_session_id
        if not session_id:
            continue
        try:
            found = estimates.of(row)
            recipients = tuple(keepwarm.unread_recipients(row, notice_api, settings)) \
                if found else ()
        except Exception as exc:  # noqa: BLE001 -- one unread launch leaves the rest
            say(f"launcher watch: launch {row.request_id}'s estimated models can't be "
                f"read ({_words(exc)})")
            continue
        for estimate in found:
            model = str(estimate.model)
            estimated.append(model)
            key = (UNKNOWN_KEY, row.request_id, model)
            if comms is not None and _held(comms, key):
                continue
            body = unknown_text(row, session_id, model, str(estimate.words))
            line = (f"Moxi launcher: launch {row.request_id} runs on {model}, which "
                    "usage's price table lacks; details in comms")
            done = _tell_lead(comms, key, body, recipients, operator_line=line,
                              dry_run=dry_run, say=say)
            if done is not None:
                told.append(done)


def _held(comms: Comms, key: tuple[str, ...]) -> bool:
    """Whether comms' teller holds `key`; a record that can't be read holds nothing."""
    try:
        return bool(comms.api.told_records(MODULE, key=key))
    except Exception:  # noqa: BLE001 -- an unread record: the tell is tried
        return False


def _tell_lead(comms: Comms | None, key: tuple[str, ...], body: str,
               recipients: tuple[str, ...], *, operator_line: str, dry_run: bool,
               say: Callable[[str], None]) -> Told | None:
    """One tell of a launch to whoever leads it (an unknown model, a context past its
    safety limit): to `recipients`, else the operator's copy, unrung, with
    `operator_line` as its ring line (cut to 120 characters). None when nothing was sent
    or kept."""
    who = ", ".join(recipients) or "the operator"
    copies = comms is not None and comms.level >= OPERATOR_INTERFACE
    if dry_run:
        if comms is None:
            say(f"would tell {who}, but comms is not available: {body}")
            return Told(key, recipients, owner=False, text=body, state="not-sent")
        if not recipients and not copies:
            say(f"nobody to tell (no director, and comms offers no operator copy): {body}")
            return Told(key, recipients, owner=False, text=body, state="nobody")
        say(f"would tell {who}: {body}")
        return Told(key, recipients, owner=False, text=body, state="would-tell")
    if comms is None:
        return None
    if not recipients and not copies:
        return Told(key, recipients, owner=False, text=body, state="nobody")
    try:
        if recipients:
            sent = comms.api.tell(MODULE, SENDER, key, list(recipients), body, split=True,
                                  retry_reserved=True)
            state = str(getattr(sent, "state", "") or "sent")
        else:
            line = " ".join(operator_line.split())
            sent = comms.api.tell_operator(MODULE, SENDER, key, body, line[:120],
                                           ring=False)
            state = str(getattr(sent, "copy_state", None) or "sent")
    except Exception as exc:  # noqa: BLE001 -- nothing kept: the next pass tells it
        say(f"comms could not take the tell to {who}: {_words(exc)}")
        return None
    if recipients:
        for said in getattr(sent, "lines", lambda: ())():
            say(said)
    return Told(key, recipients, owner=False, text=body, state=state)


def safety_text(row: Any, session_id: str, found: Any) -> str:
    """The tell of a launch whose session is past its safety limit plus 10, from usage's
    reading of it (`session_safety`): how full it is, on which window (with
    usage's words for a borrowed or assumed one), and whether the session itself was told in
    this rise."""
    slot = f" in slot {row.slot}" if row.slot else ""
    words = f" ({found.words})" if found.words else ""
    if found.told is True:
        told_percent = found.told_percent
        last = ("The session itself was told." if told_percent is None
                else f"The session itself was told at {told_percent}%.")
    elif found.told is False:
        last = "The session itself has not been told yet."
    else:
        last = "Whether the session was told can't be read."
    return (f"Moxi launcher: launch {row.request_id}{slot} (session {session_id}) is at "
            f"{int(found.percent)}% of its {found.window:,}-token context window{words}, "
            f"past this machine's safety limit of {found.limit_percent}% plus "
            f"{found.lead_percent - found.limit_percent}. {last}")


def safety_recipients(row: Any, job: Any | None, api: Any | None,
                      settings: Mapping[str, Any],
                      say: Callable[[str], None]) -> tuple[str, ...]:
    """Who leads a launch past its safety limit: for a queued run (`job`, the job whose
    run it is), the name its job notifies alone, as `lead.notified` judges it; for any
    other launch, and for a job whose name is empty, the run itself or no comms name (one
    line said), keep-warm's recipients (`keepwarm.unread_recipients`): its directors, the
    policy's, then `relaunch.fallback`."""
    from . import keepwarm, lead

    name = str(getattr(job, "notify", None) or "").strip() if job is not None else ""
    if name:
        found, why = lead.notified(api, name, row.identity or None, row.scope)
        if why == lead.ITSELF:
            say(f"launcher watch: launch {row.request_id}'s job {job.job_id} notifies the "
                "run itself; its directors are told of its context")
        elif why == lead.NOT_A_NAME:
            say(f"launcher watch: launch {row.request_id}'s job {job.job_id} notifies "
                f"{name!r}, which is no comms name; its directors are told of its context")
        elif found is not None:
            return (found,)
    return tuple(keepwarm.unread_recipients(row, api, settings))


def _back_under(reads: _Reads, kept: Any) -> str | None:
    """comms' recheck of a kept context-safety tell: why it is no longer owed when usage
    reads the session it names under the limit plus 10 again, or on another
    rise, else None, which sends it. What can't be read sends it too: no usage at the
    safety's interface, a launch not live or on another session now, a read that raises
    or can't size the session. Raises nothing, so the other kept tells are tried."""
    try:
        _head, request_id, session_id, rise = kept.key
        if reads.safety_usage() is None:
            return None
        row = next((r for r in reads.rows() if r.request_id == request_id), None)
        if row is None or row.newest_session_id != session_id:
            return None
        found = reads.safety_of(row)
        if found is None:
            return None
        if not found.is_past_lead:
            if found.reason is not None:
                return None
            return f"session {session_id} is under {found.lead_percent}% again"
        if (found.rise or UNREAD_RISE) != rise:
            return f"session {session_id} is on another rise"
    except Exception:  # noqa: BLE001 -- not known: a late tell is better than none
        return None
    return None


def _safety_limits(current: Settings, *, comms: Comms | None, reads: _Reads,
                   dry_run: bool, told: list[Told], say: Callable[[str], None]) -> None:
    """Tell, once per launch, session and rise, whoever leads each live launch whose
    newest session usage reads at or past its safety limit plus 10
    (`safety_recipients`), else the operator's comms copy without a ring. A launch with
    no safety stamp is not told; one usage can't read is one line said, and nothing is
    kept. Without comms a live pass tells and keeps nothing. A dry run says each tell
    comms' teller doesn't hold and adds it to `told`."""
    if reads.safety_usage() is None:
        return
    try:
        rows = reads.rows()
    except Exception as exc:  # noqa: BLE001 -- the pass's other checks still run
        say(f"launcher watch: the launches' context can't be read ({_words(exc)})")
        return
    settings = {"relaunch.fallback": current.relaunch_fallback}
    api = None if comms is None else comms.api
    for row in rows:
        session_id = row.newest_session_id
        if not session_id:
            continue
        try:
            found = reads.safety_of(row)
        except Exception as exc:  # noqa: BLE001 -- one unread launch leaves the rest
            say(f"launcher watch: launch {row.request_id}'s context can't be read "
                f"({_words(exc)})")
            continue
        if found is None:
            continue
        if not found.is_past_lead:
            if found.reason is not None:
                say(f"launcher watch: launch {row.request_id}'s context can't be read "
                    f"({found.reason})")
            continue
        key = (SAFETY_KEY, row.request_id, session_id, str(found.rise or UNREAD_RISE))
        if comms is not None and _held(comms, key):
            continue
        try:
            recipients = safety_recipients(row, reads.job_of(row), api, settings, say)
        except Exception as exc:  # noqa: BLE001 -- one unread launch leaves the rest
            say(f"launcher watch: launch {row.request_id}'s lead can't be read "
                f"({_words(exc)})")
            continue
        line = (f"Moxi launcher: launch {row.request_id} is past its context safety "
                "limit; details in comms")
        done = _tell_lead(comms, key, safety_text(row, session_id, found), recipients,
                          operator_line=line, dry_run=dry_run, say=say)
        if done is not None:
            told.append(done)


def _run_outside(current: Settings, *, now: float, env: Mapping[str, str] | None,
                 comms: Comms | None, cache: Any,
                 say: Callable[[str], None]) -> None:
    """Run the stuck-session repair half of a watch pass."""
    from . import job, outside, store

    try:
        conn = store.connect(create=False, env=env)
    except store.NoLaunchLog:
        return
    try:
        outside.watch_runs(
            conn, cache=job.LOOK if cache is LOOK else cache,
            comms=None if comms is None else comms.api,
            current={"relaunch.stuck": current.relaunch_stuck,
                     "relaunch.fallback": current.relaunch_fallback},
            env=env, now=now)
    except Exception as exc:  # noqa: BLE001 -- the ordinary watch pass still runs
        say(f"launcher watch: the stuck-session check failed ({_words(exc)})")
    finally:
        conn.close()


def _queue(record: Record, current: Settings, *, now: float,
           env: Mapping[str, str] | None, comms: Comms | None, config_broken: bool,
           dry_run: bool, told: list[Told],
           say: Callable[[str], None]) -> tuple[Record, Reading | None]:
    """The queue's part of a pass: read the stop, tell it or its end."""
    from moxi import units

    from . import tick_stamp

    try:
        lines = units.last_runs(MODULE, "queue", RUN_LINES)
    except Exception as exc:  # noqa: BLE001 -- unread lines read as none
        say(f"launcher watch: the queue's run lines can't be read ({_words(exc)})")
        lines = []
    if lines and lines[-1].get("result") == "ran":
        record = replace(record, queue_seen_on=True)
    reading = stop_reading(lines, tick_stamp.read_stamp(env), now=now,
                           stop_minutes=current.queue_stop_minutes,
                           failed_runs=current.queue_failed_runs,
                           seen_on=record.queue_seen_on, config_broken=config_broken)
    try:
        pid, holder = read_holder(env, now)
    except Exception as exc:  # noqa: BLE001 -- an unread holder leaves the reading
        say(f"launcher watch: the queue lock's holder can't be read ({_words(exc)})")
        pid, holder = None, None
    if reading is not None:
        reading = held_reading(reading, pid, holder, record.holder)
    record = replace(record, holder=holder)
    stop = record.stop
    if reading is not None:
        if stop is not None and stop.code == TICK_RUNNING and reading.code != TICK_RUNNING:
            stop = None
        if stop is None:
            stop = Stop(reading.code, reading.anchor, reading.at, reading.words,
                        going=reading.going)
        if not stop.told:
            names, owner = stop_names(current, comms, env)
            done = tell(comms, stop.key, stop_text(reading, waiting_jobs(env)), to=names,
                        owner=owner, dry_run=dry_run, say=say)
            if done is not None:
                told.append(done)
                stop = replace(stop, told=True, to=names, owner=owner)
        return replace(record, stop=stop), reading
    if stop is not None and stop.told and lines and lines[-1].get("result") == PAUSED:
        # Held by a pause, the queue doesn't run again: the told stop stays open.
        return record, None
    if stop is not None:
        if stop.told:
            names, owner = ((stop.to, stop.owner) if stop.to is not None
                            else (current.queue_stop_to, True))
            done = tell(comms, (RUNS_KEY, stop.code, stop.anchor), runs_text(stop, now),
                        to=names, owner=owner, dry_run=dry_run, say=say)
            if done is None:
                return record, None
            told.append(done)
        return replace(record, stop=None), None
    return record, None


def owner_named(comms: Comms | None) -> bool | None:
    """Whether comms names a queue owner: False below its owner interface or with
    `policy.queue_owner` empty; None when it can't be told (no comms, no `queue_owner`,
    or it raised), which is taken as named, so the owner is asked as before."""
    if comms is None:
        return None
    if comms.level < OWNER_INTERFACE:
        return False
    read = getattr(comms.api, "queue_owner", None)
    if read is None:
        return None
    try:
        return bool(str(read() or "").strip())
    except Exception:  # noqa: BLE001 -- unread: the teller resolves the owner itself
        return None


def stop_names(current: Settings, comms: Comms | None,
               env: Mapping[str, str] | None) -> tuple[tuple[str, ...], bool]:
    """Who hears of a queue stop: the names and whether the queue owner is asked. The
    queue owner with `watch.queue_stop_to`; with neither set, the notify names of the
    jobs that wait or hold a lane (`stop_leads`), each once, and with none of those
    nobody."""
    names = current.queue_stop_to
    if names or owner_named(comms) is not False:
        return names, True
    return stop_leads(env) or (), False


def _cold(record: Record, current: Settings, *, now: float,
          env: Mapping[str, str] | None, comms: Comms | None, rounds_api: Any,
          cache: Any, turns: Any, directing: Any,
          running: Callable[[], Sequence[Any]] | None, dry_run: bool, told: list[Told],
          say: Callable[[str], None]) -> Record:
    """The cold-lead part of a pass: tell each lead cold with work out, once a spell."""
    from . import api, first, joiner, recycle

    found_rounds = _optional("rounds", ROUNDS_INTERFACE) if rounds_api is LOOK \
        else rounds_api
    if found_rounds is None:
        return replace(record, cold=())
    try:
        leads = lead_names(found_rounds)
    except Exception as exc:  # noqa: BLE001 -- rounds unread: the spells are kept
        say(f"launcher watch: the open rounds can't be read ({_words(exc)})")
        return record
    found_turns = first.turns_api(quiet=True) if turns is LOOK else turns
    joined = joiner.comms_api() if directing is LOOK else directing
    notice_api = comms.api if comms is not None else None
    found = cold_leads(leads, cache=recycle.LOOK if cache is LOOK else cache,
                       turns=found_turns, comms=joined,
                       env=dict(os.environ if env is None else env), now=now,
                       cold_s=current.cold_notice_minutes * 60.0,
                       running=running or api.running, say=say,
                       notice_comms=notice_api)
    before = {(s.request_id, s.session_id, s.last_request): s for s in record.cold}
    spells: list[Spell] = []
    for lead in found:
        stamp = iso(lead.last_request)
        spell = before.get((lead.request_id, lead.session_id, stamp)) or Spell(
            lead=lead.lead, request_id=lead.request_id, session_id=lead.session_id,
            last_request=stamp, since=iso(lead.cold_at))
        if not spell.told:
            recipients = list(lead.recipients)
            fallback = current.relaunch_fallback.strip()
            if fallback and fallback not in recipients:
                recipients.append(fallback)
            body = cold_text(lead)
            done = tell(comms, spell.key, body, to=recipients, owner=False,
                        heads_up=COLD_SUBJECT, dry_run=dry_run, say=say)
            if (not recipients and comms is not None
                    and comms.level >= OPERATOR_INTERFACE and not dry_run):
                try:
                    line = (f"Moxi launcher: {lead.lead} went cold with work out; "
                            "details in your comms mail")
                    operator = comms.api.tell_operator(
                        MODULE, SENDER, spell.key, body, line[:120],
                        ring=current.relaunch_stuck != "off")
                except Exception as exc:  # noqa: BLE001 -- the next pass retries the key
                    say(f"comms could not take the operator tell: {_words(exc)}")
                    done = None
                else:
                    state = str(getattr(operator, "copy_state", None) or "sent")
                    done = Told(spell.key, (), owner=False, text=body, state=state)
            if done is not None:
                told.append(done)
                spell = replace(spell, told=True)
        spells.append(spell)
    return replace(record, cold=tuple(spells))


def _words(exc: BaseException) -> str:
    return str(exc) or type(exc).__name__


# -- lines -------------------------------------------------------------------------------


def lines(found: Watched) -> list[str]:
    """A pass in words, one line each for the queue and each cold spell."""
    if not found.enabled:
        why = ("the launcher's config can't be read and the watch has no settings to act "
               "on" if found.source is None else "watch.queue_stop and watch.enabled are "
               "off")
        return [f"the queue and the leads were not checked: {why}"]
    out = []
    if found.source == "copied":
        out.append("acting on the settings read last: the launcher's config can't be read")
    if not found.queue_checked:
        out.append("queue: not checked (watch.queue_stop is off)")
    elif found.reading is None:
        out.append("queue: runs")
    else:
        told = "; told" if found.stop is not None and found.stop.told else ""
        state = "ticks fail" if found.reading.going else "stopped"
        out.append(f"queue: {state} ({found.reading.code}): {found.reading.words}{told}")
    if not found.leads_checked:
        out.append("leads: not checked (watch.enabled is off)")
    for spell in found.cold:
        told = "; told" if spell.told else ""
        out.append(f"{spell.lead}: session {spell.session_id} cold since "
                   f"{times.near(epoch(spell.since))} with work out{told}")
    return out


def main(argv: Sequence[str] | None = None) -> int:
    """`moxi-launcher-watch`: one pass of the watch."""
    parser = argparse.ArgumentParser(
        prog=COMMAND,
        description="Read whether the queue has stopped, whether a round's lead went "
                    "cold with work out, whether keep-warm can't read a session's "
                    "cache, whether a launch runs on a model usage can't price, and "
                    "whether a launch's session is 10 points past this machine's safety "
                    "limit on context, and tell each once. An unread keep-warm cache is "
                    "recorded on its first pass and told on the next pass of that spell. "
                    "The last three are told with watch.enabled on or off. With usage's "
                    "prices.fetch_unknown on, usage then fetches the price table for a "
                    "model it can't price, at most once a day.")
    parser.add_argument("--dry-run", action="store_true",
                        help="read and print what would be told; write and send nothing")
    args = parser.parse_args(argv)
    try:
        found = run(dry_run=args.dry_run)
    except WatchBusy as exc:
        print(f"{COMMAND}: {exc}", flush=True)
        return exc.exit_code
    for line in lines(found):
        print(line)
    sys.stdout.flush()
    return found.exit_code


__all__ = [
    "COLD_KEY",
    "COMMAND",
    "Comms",
    "ColdLead",
    "EVERY",
    "FAILING",
    "LOCK_HELD",
    "NO_TICK",
    "READINGS",
    "RUNS_KEY",
    "Reading",
    "Record",
    "SAFETY_KEY",
    "SENDER",
    "STOP_KEY",
    "SWITCHED_OFF",
    "Settings",
    "Spell",
    "Stop",
    "Told",
    "UNKNOWN_KEY",
    "WatchBusy",
    "Watched",
    "cold_leads",
    "cold_text",
    "comms_of",
    "declared",
    "failed_ticks",
    "fetch_unknown",
    "is_lead",
    "lead_names",
    "lines",
    "lock_path",
    "main",
    "owner_named",
    "path",
    "read_cold",
    "read_record",
    "read_settings",
    "run",
    "runs_text",
    "safety_recipients",
    "safety_text",
    "settings_of",
    "stamp_fault",
    "stop_leads",
    "stop_names",
    "stop_reading",
    "stop_text",
    "tell",
    "unknown_text",
    "waiting_jobs",
]
